"""Sensori per ogni alunno: compiti, voti, assenze, comunicazioni e un sensore 'Registro'
con tutti i dati per la card School Assistant."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from homeassistant.components.sensor import (SensorDeviceClass, SensorEntity,
                                             SensorEntityDescription, SensorStateClass)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import SchoolAssistantConfigEntry
from .archivio import DatiAlunno
from .const import (DEFAULT_GIORNI_PROSSIMI, DEFAULT_SOGLIA, DOMAIN, OPT_GIORNI_PROSSIMI,
                    OPT_SOGLIA)
from .entity import SchoolAssistantEntity
from .testo import data_ita, riepilogo_compiti

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class Contesto:
    oggi: date
    soglia: float
    giorni_prossimi: int


@dataclass(frozen=True, kw_only=True)
class SchoolAssistantSensorDescription(SensorEntityDescription):
    valore: Callable[[DatiAlunno, Contesto], Any]
    attributi: Callable[[DatiAlunno, Contesto], dict[str, Any]] | None = None


def _lista_compiti(compiti) -> list[dict[str, str]]:
    return [{"data": c.data.isoformat(), "data_ita": data_ita(c.data), "materia": c.materia,
             "testo": c.testo} for c in compiti]


def _lista_annotazioni(elementi) -> list[dict[str, Any]]:
    """Verifiche o promemoria come lista di dict."""
    return [{"data": p.data.isoformat(), "data_ita": data_ita(p.data), "materia": p.materia,
             "testo": p.testo, "docente": p.docente} for p in elementi]


def _da_preparare(d: DatiAlunno, dal: date, al: date) -> int:
    """Compiti più verifiche del periodo: quello che c'è da preparare."""
    return len(d.compiti_tra(dal, al)) + len(d.verifiche_tra(dal, al))


def _domani_periodo(c: Contesto) -> tuple[date, date]:
    giorno = c.oggi + timedelta(days=1)
    return giorno, giorno


def _prossimi_periodo(c: Contesto) -> tuple[date, date]:
    """Da dopodomani per N giorni (domani resta nel sensore dedicato)."""
    dal = c.oggi + timedelta(days=2)
    return dal, dal + timedelta(days=c.giorni_prossimi - 1)


def _attr_periodo(d: DatiAlunno, c: Contesto, dal: date, al: date) -> dict[str, Any]:
    compiti = d.compiti_tra(dal, al)
    verifiche = d.verifiche_tra(dal, al)
    promemoria = d.promemoria_tra(dal, al)
    r = riepilogo_compiti(d.alunno.nome, compiti, dal, al, c.oggi, d.fatti,
                          promemoria=promemoria, verifiche=verifiche)
    return {"lista": _lista_compiti(compiti),
            "verifiche": _lista_annotazioni(verifiche),
            "promemoria": _lista_annotazioni(promemoria),
            "testo": r["testo"]}


def _prossima_verifica(d: DatiAlunno, c: Contesto):
    prossime = d.prossime_verifiche(c.oggi)
    return prossime[0] if prossime else None


def _attr_prossima_verifica(d: DatiAlunno, c: Contesto) -> dict[str, Any]:
    prossime = d.prossime_verifiche(c.oggi)
    if not prossime:
        return {"prossime": []}
    v = prossime[0]
    return {"materia": v.materia, "testo": v.testo, "docente": v.docente,
            "giorni_mancanti": (v.data - c.oggi).days, "prossime": _lista_annotazioni(prossime[:10])}


def _attr_oggi(d: DatiAlunno, c: Contesto) -> dict[str, Any]:
    attr = _attr_periodo(d, c, c.oggi, c.oggi)
    attr.pop("testo")
    return attr


def _attr_domani(d: DatiAlunno, c: Contesto) -> dict[str, Any]:
    giorno, _ = _domani_periodo(c)
    return {"data": giorno.isoformat(), "giorno_di_scuola": d.giorno_di_scuola(giorno),
            **_attr_periodo(d, c, giorno, giorno)}


def _attr_prossimi(d: DatiAlunno, c: Contesto) -> dict[str, Any]:
    dal, al = _prossimi_periodo(c)
    return {"giorni": c.giorni_prossimi, "da": dal.isoformat(), "a": al.isoformat(),
            **_attr_periodo(d, c, dal, al)}


def _ultimo_voto(d: DatiAlunno):
    return d.voti[0] if d.voti else None


def _attr_ultimo_voto(d: DatiAlunno, c: Contesto) -> dict[str, Any]:
    v = _ultimo_voto(d)
    if not v:
        return {}
    return {"materia": v.materia, "data": v.data.isoformat(), "numero": v.numero, "tipo": v.tipo,
            "descrizione": v.descrizione, "sotto_soglia": v.numero is not None and v.numero < c.soglia}


def _attr_assenze(d: DatiAlunno, c: Contesto) -> dict[str, Any]:
    conta = {"assenze": 0, "ritardi": 0, "uscite": 0}
    for a in d.assenze:
        chiave = {"assenza": "assenze", "ritardo": "ritardi", "uscita": "uscite"}.get(a.tipo)
        if chiave:
            conta[chiave] += 1
    return {**conta, "da_giustificare": sum(1 for a in d.assenze if not a.giustificata)}


def _comunicazioni_nuove(d: DatiAlunno, c: Contesto):
    if any(x.letta is not None for x in d.comunicazioni):
        return [x for x in d.comunicazioni if x.letta is False]
    return [x for x in d.comunicazioni if x.data >= c.oggi - timedelta(days=7)]


SENSORI: tuple[SchoolAssistantSensorDescription, ...] = (
    SchoolAssistantSensorDescription(
        key="compiti_oggi", state_class=SensorStateClass.MEASUREMENT,
        valore=lambda d, c: _da_preparare(d, c.oggi, c.oggi), attributi=_attr_oggi,
    ),
    SchoolAssistantSensorDescription(
        key="compiti_domani", state_class=SensorStateClass.MEASUREMENT,
        valore=lambda d, c: _da_preparare(d, *_domani_periodo(c)), attributi=_attr_domani,
    ),
    SchoolAssistantSensorDescription(
        key="compiti_prossimi", state_class=SensorStateClass.MEASUREMENT,
        valore=lambda d, c: _da_preparare(d, *_prossimi_periodo(c)), attributi=_attr_prossimi,
    ),
    SchoolAssistantSensorDescription(
        key="prossima_verifica", device_class=SensorDeviceClass.DATE,
        valore=lambda d, c: v.data if (v := _prossima_verifica(d, c)) else None,
        attributi=_attr_prossima_verifica,
    ),
    SchoolAssistantSensorDescription(
        key="media_voti", state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=2,
        valore=lambda d, c: d.media(),
        attributi=lambda d, c: {"per_materia": d.medie_per_materia(), "numero_voti": len(d.voti)},
    ),
    SchoolAssistantSensorDescription(
        key="ultimo_voto",
        valore=lambda d, c: _ultimo_voto(d).valore if _ultimo_voto(d) else None,
        attributi=_attr_ultimo_voto,
    ),
    SchoolAssistantSensorDescription(
        key="assenze", state_class=SensorStateClass.TOTAL,
        valore=lambda d, c: sum(1 for a in d.assenze if a.tipo == "assenza"),
        attributi=_attr_assenze,
    ),
    SchoolAssistantSensorDescription(
        key="comunicazioni", state_class=SensorStateClass.MEASUREMENT,
        valore=lambda d, c: len(_comunicazioni_nuove(d, c)),
        attributi=lambda d, c: {"ultime": [
            {"data": x.data.isoformat(), "titolo": x.titolo, "categoria": x.categoria}
            for x in d.comunicazioni[:5]]},
    ),
    SchoolAssistantSensorDescription(
        key="note", state_class=SensorStateClass.TOTAL,
        valore=lambda d, c: len(d.note),
    ),
)


async def async_setup_entry(hass: HomeAssistant, entry: SchoolAssistantConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    entita: list[SensorEntity] = []
    for alunno in coordinator.alunni_attivi:
        entita.extend(SchoolAssistantSensor(coordinator, alunno, desc) for desc in SENSORI)
        entita.append(RegistroSensor(coordinator, alunno))
    async_add_entities(entita)


class _Base(SchoolAssistantEntity, SensorEntity):
    def _contesto(self) -> Contesto:
        opz = self.coordinator.config_entry.options
        return Contesto(
            oggi=dt_util.now().date(),
            soglia=float(opz.get(OPT_SOGLIA, DEFAULT_SOGLIA)),
            giorni_prossimi=int(opz.get(OPT_GIORNI_PROSSIMI, DEFAULT_GIORNI_PROSSIMI)),
        )


class SchoolAssistantSensor(_Base):
    entity_description: SchoolAssistantSensorDescription
    _unrecorded_attributes = frozenset({"lista", "testo", "ultime", "per_materia", "verifiche",
                                        "promemoria", "prossime"})

    def __init__(self, coordinator, alunno, description: SchoolAssistantSensorDescription) -> None:
        super().__init__(coordinator, alunno, description.key)
        self.entity_description = description

    @property
    def native_value(self):
        d = self.dati
        return self.entity_description.valore(d, self._contesto()) if d else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        d = self.dati
        if not d or not self.entity_description.attributi:
            return None
        return self.entity_description.attributi(d, self._contesto())


_ATTR_CARD = ("compiti", "voti", "medie", "orario", "comunicazioni", "assenze", "note",
              "verifiche", "promemoria", "lezioni", "media", "soglia", "alunno", "todo_entity",
              "calendar_entity", "capacita", "errore", "school_assistant_card")


class RegistroSensor(_Base):
    """Stato = ultimo aggiornamento; attributi = i dati che usa la card School Assistant."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _unrecorded_attributes = frozenset(_ATTR_CARD)

    def __init__(self, coordinator, alunno) -> None:
        super().__init__(coordinator, alunno, "registro")

    @property
    def native_value(self):
        d = self.dati
        return d.ultimo_sync if d else None

    def _entita(self, dominio: str) -> str | None:
        uid = f"{self.coordinator.config_entry.entry_id}_{self.alunno.id}_compiti"
        return er.async_get(self.hass).async_get_entity_id(dominio, DOMAIN, uid)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        d = self.dati
        if not d:
            return None
        c = self._contesto()
        a = d.alunno
        compiti = [x for x in d.compiti if c.oggi - timedelta(days=7) <= x.data <= c.oggi + timedelta(days=60)]
        return {
            "school_assistant_card": True,
            "alunno": {"nome": a.nome, "cognome": a.cognome, "classe": a.classe, "scuola": a.scuola,
                       "registro": self.coordinator.provider.nome},
            "capacita": sorted(self.coordinator.provider.capacita),
            "todo_entity": self._entita("todo"),
            "calendar_entity": self._entita("calendar"),
            "soglia": c.soglia,
            "media": d.media(),
            "medie": d.medie_per_materia(),
            "compiti": [{"id": x.chiave, "data": x.data.isoformat(), "materia": x.materia,
                         "testo": x.testo, "fatto": d.e_fatto(x)} for x in compiti],
            "voti": [{"data": v.data.isoformat(), "materia": v.materia, "valore": v.valore,
                      "numero": v.numero, "tipo": v.tipo, "descrizione": v.descrizione,
                      "fa_media": v.fa_media} for v in d.voti],
            "orario": d.orario,
            "comunicazioni": [{"data": x.data.isoformat(), "titolo": x.titolo, "testo": x.testo[:600],
                               "mittente": x.mittente, "categoria": x.categoria, "url": x.url,
                               "allegati": x.allegati, "letta": x.letta} for x in d.comunicazioni[:30]],
            "assenze": [{"data": x.data.isoformat(), "tipo": x.tipo, "giustificata": x.giustificata,
                         "descrizione": x.descrizione} for x in d.assenze],
            "note": [{"data": x.data.isoformat(), "testo": x.testo, "docente": x.docente,
                      "categoria": x.categoria} for x in d.note[:20]],
            "verifiche": _lista_annotazioni(d.prossime_verifiche(c.oggi)[:20]),
            "promemoria": _lista_annotazioni([x for x in d.promemoria if x.data >= c.oggi][:20]),
            "lezioni": [{"data": x.data.isoformat(), "ora": x.ora, "materia": x.materia,
                         "argomento": x.argomento}
                        for x in sorted(d.lezioni, key=lambda l: (l.data, l.ora), reverse=True)
                        if x.argomento][:30],
            "errore": self.coordinator.errori.get(a.id),
        }
