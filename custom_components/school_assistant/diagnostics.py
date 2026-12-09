"""Diagnostica scaricabile dalla pagina dell'integrazione (⋮ → Scarica diagnostica).

Serve a capire cosa arriva dal registro e come viene classificato: per ogni alunno i
conteggi, compiti e promemoria delle prossime due settimane e un riassunto dell'ultima
risposta del registro. Credenziali, token e dati anagrafici sono oscurati.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from . import SchoolAssistantConfigEntry
from .modelli import TIPI

DA_OSCURARE = {CONF_USERNAME, CONF_PASSWORD, "token", "nome", "cognome", "scuola", "docente", "autore"}
GIORNI = 14


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SchoolAssistantConfigEntry
) -> dict[str, Any]:
    coord = entry.runtime_data
    oggi = dt_util.now().date()
    fine = oggi + timedelta(days=GIORNI)
    alunni = []
    for i, alunno in enumerate(coord.alunni, start=1):
        dati = (coord.data or {}).get(alunno.id)
        voce: dict[str, Any] = {
            "alunno": f"alunno {i}",
            "classe": alunno.classe,
            "attivo": alunno in coord.alunni_attivi,
            "errore": coord.errori.get(alunno.id),
            "ultima_risposta_registro": coord.provider.diagnostica.get(alunno.id),
        }
        if dati is not None:
            voce |= {
                "ultimo_aggiornamento": dati.ultimo_sync.isoformat() if dati.ultimo_sync else None,
                "conteggi": {tipo: len(getattr(dati, tipo)) for tipo in TIPI},
                f"compiti_prossimi_{GIORNI}_giorni": [
                    c.a_dict() for c in dati.compiti_tra(oggi, fine)],
                f"verifiche_prossimi_{GIORNI}_giorni": [
                    v.a_dict() for v in dati.verifiche_tra(oggi, fine)],
                f"promemoria_prossimi_{GIORNI}_giorni": [
                    p.a_dict() for p in dati.promemoria_tra(oggi, fine)],
            }
        alunni.append(voce)
    return {
        "provider": coord.provider.id,
        "configurazione": async_redact_data(
            {"data": {k: v for k, v in entry.data.items() if k != "alunni"}, "options": dict(entry.options)},
            DA_OSCURARE),
        "ultimo_aggiornamento_riuscito": coord.last_update_success,
        "alunni": async_redact_data(alunni, DA_OSCURARE),
    }
