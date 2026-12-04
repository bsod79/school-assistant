"""Test dei provider a livello HTTP (risposte dei registri simulate)."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.test_util.aiohttp import (AiohttpClientMocker,
                                                                      AiohttpClientMockResponse)
from yarl import URL

from custom_components.school_assistant.providers import ErroreAutenticazione, ErroreConnessione
from custom_components.school_assistant.providers import argo as modulo_argo
from custom_components.school_assistant.providers.argo import ENDPOINT_APP, ArgoProvider
from custom_components.school_assistant.providers.argo import ENDPOINT_FAMIGLIA as ENDPOINT
from custom_components.school_assistant.providers.classeviva import BASE, ClasseVivaProvider

SCADENZA = (datetime.now() + timedelta(hours=1)).isoformat()


async def test_classeviva_genitore_con_due_figli(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    login_url = BASE + "auth/login"

    async def login(method, url, data):
        corpo = data if isinstance(data, dict) else json.loads(data)
        assert corpo["uid"] == "genitore" and corpo["pass"] == "pw"
        if corpo["ident"] is None:
            risposta = {"requestedAction": "choose", "choices": [
                {"cid": "1", "ident": "S1111111X", "name": "ROSSI MARCO", "school": "IC Verdi"},
                {"cid": "2", "ident": "S2222222Y", "name": "ROSSI GIULIA", "school": "IC Verdi"}]}
        else:
            risposta = {"ident": corpo["ident"], "token": f"tok-{corpo['ident']}", "expire": SCADENZA}
        return AiohttpClientMockResponse("post", URL(login_url), json=risposta)

    aioclient_mock.post(login_url, side_effect=login)
    aioclient_mock.get(BASE + "students/1111111/card", json={"card": {"firstName": "MARCO", "lastName": "ROSSI"}})
    aioclient_mock.get(BASE + "students/2222222/card", status=500)
    aioclient_mock.get(BASE + "students/1111111/grades", json={"grades": [
        {"evtId": 1, "evtDate": "2026-11-20", "subjectDesc": "MATEMATICA", "displayValue": "8", "decimalValue": 8}]})
    for percorso in ("absences/details", "notes/all", "noticeboard"):
        aioclient_mock.get(BASE + f"students/1111111/{percorso}", json={})
    oggi = date.today()
    f = lambda d: d.strftime("%Y%m%d")  # noqa: E731
    aioclient_mock.get(BASE + f"students/1111111/agenda/all/{f(oggi - timedelta(days=30))}/{f(oggi + timedelta(days=90))}",
                       json={"agenda": [{"evtId": 5, "evtCode": "AGHW", "evtDatetimeBegin": f"{oggi.isoformat()}T08:00:00+01:00",
                                         "notes": "Pag. 12", "subjectDesc": "ITALIANO"}]})
    aioclient_mock.get(BASE + f"students/1111111/lessons/{f(oggi - timedelta(days=28))}/{f(oggi)}", status=404)

    provider = ClasseVivaProvider(async_get_clientsession(hass), {"username": "genitore", "password": "pw"})
    alunni = await provider.login()
    assert [(a.id, a.nome, a.cognome) for a in alunni] == [
        ("S1111111X", "Marco", "Rossi"), ("S2222222Y", "Giulia", "Rossi")]

    snap = await provider.scarica(alunni[0], None)   # le lezioni non disponibili non bloccano il resto
    assert [(v.materia, v.numero) for v in snap.voti] == [("MATEMATICA", 8)]
    assert [c.testo for c in snap.compiti] == ["Pag. 12"]

    # Ogni figlio usa il proprio token
    token_usati = {h.get("Z-Auth-Token") for m, u, d, h in aioclient_mock.mock_calls if h and "Z-Auth-Token" in h}
    assert token_usati == {"tok-S1111111X", "tok-S2222222Y"}



async def test_classeviva_credenziali_errate(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(BASE + "auth/login", status=422, json={"error": "422/wrong credentials"})
    provider = ClasseVivaProvider(async_get_clientsession(hass), {"username": "x", "password": "y"})
    with pytest.raises(ErroreAutenticazione):
        await provider.login()


async def test_argo_due_profili_e_sessione_scaduta(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(ENDPOINT + "login", json={"data": [
        {"token": "t1", "codMin": "SG1", "username": "gen", "opzioni": [{"chiave": "VOTI_GIUDIZI", "valore": True}]},
        {"token": "t2", "codMin": "SG1", "username": "gen"}]})

    profili = iter([1, 2, 1, 2])   # due login: un profilo per figlio ogni volta

    async def profilo(method, url, data):
        pk = next(profili)
        return AiohttpClientMockResponse("get", URL(ENDPOINT + "profilo"), json={"data": {
            "alunno": {"nome": ["MARCO", "GIULIA"][pk - 1], "cognome": "ROSSI", "pk": pk},
            "scheda": {"classe": {"desDenominazione": "1", "desSezione": "A"}, "scuola": {"descrizione": "IC"}},
            "anno": {"dataInizio": "2026-09-14"}}})

    aioclient_mock.get(ENDPOINT + "profilo", side_effect=profilo)
    chiamate = []

    async def dashboard(method, url, data):
        chiamate.append(data)
        if len(chiamate) == 1:   # la prima risposta è vuota: sessione scaduta → nuovo login
            return AiohttpClientMockResponse("post", URL(ENDPOINT + "dashboard/dashboard"), text="")
        return AiohttpClientMockResponse("post", URL(ENDPOINT + "dashboard/dashboard"), json={"data": {"dati": [{
            "registro": [{"pk": 9, "datGiorno": "2026-12-01", "ora": 1, "materia": "STORIA",
                          "compiti": [{"compito": "Cap. 2", "dataConsegna": "2026-12-03"}]}]}]}})

    aioclient_mock.post(ENDPOINT + "dashboard/dashboard", side_effect=dashboard)

    provider = ArgoProvider(async_get_clientsession(hass),
                            {"codice_scuola": "sg1", "username": "gen", "password": "pw"})
    with patch.object(ArgoProvider, "_oauth", AsyncMock()) as oauth:
        async def finto_oauth():
            provider._access_token = "acc"
            provider._scadenza = datetime.now() + timedelta(hours=1)
        oauth.side_effect = finto_oauth
        alunni = await provider.login()
        assert len(alunni) == 2 and alunni[0].classe == "1A" and alunni[0].extra["inizio_anno"] == "2026-09-14"
        snap = await provider.scarica(alunni[0], None)
        assert oauth.await_count == 2

    assert [c.testo for c in snap.compiti] == ["Cap. 2"]
    # Primo aggiornamento: tutto l'anno scolastico, con le opzioni del profilo
    assert chiamate[-1]["dataultimoaggiornamento"] == "2026-09-14 00:00:00"
    assert json.loads(chiamate[-1]["opzioni"]) == {"VOTI_GIUDIZI": True}
    intestazioni = [h for m, u, d, h in aioclient_mock.mock_calls if str(u).endswith("dashboard/dashboard")]
    assert intestazioni[-1]["x-auth-token"] == "t1" and intestazioni[-1]["x-cod-min"] == "SG1"
    # Si parla con il portale web «Famiglia», con le sue intestazioni
    assert intestazioni[-1]["argo-client-version"] == "4.1.0" and intestazioni[-1]["os-type"] == "WEB"
    assert all(str(u).startswith(ENDPOINT) for m, u, d, h in aioclient_mock.mock_calls)


def _finto_oauth(provider: ArgoProvider):
    async def oauth():
        provider._access_token = "acc"
        provider._scadenza = datetime.now() + timedelta(hours=1)
    return patch.object(ArgoProvider, "_oauth", AsyncMock(side_effect=oauth))


async def test_argo_portale_503_ripiega_sull_indirizzo_dell_app(hass: HomeAssistant,
                                                                aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(ENDPOINT + "login", status=503, text="<title>Service Temporarily Unavailable</title>")
    aioclient_mock.post(ENDPOINT_APP + "login", json={"data": [{"token": "t1", "codMin": "SG1"}]})
    aioclient_mock.get(ENDPOINT_APP + "profilo", status=404)
    provider = ArgoProvider(async_get_clientsession(hass), {"codice_scuola": "sg1", "username": "u", "password": "p"})
    with _finto_oauth(provider), patch.object(modulo_argo, "PAUSA_RIPROVA", 0):
        alunni = await provider.login()
    # Il 503 del portale viene riprovato una volta, poi si passa all'indirizzo dell'app con il suo corpo
    chiamate = [(str(u), d) for m, u, d, h in aioclient_mock.mock_calls if str(u).endswith("login")]
    assert [u for u, d in chiamate] == [ENDPOINT + "login", ENDPOINT + "login", ENDPOINT_APP + "login"]
    assert "clientID" in chiamate[-1][1]
    # Senza i dati del profilo l'alunno c'è comunque, con un nome generico
    assert [a.nome for a in alunni] == ["Figlio 1"]
    assert provider._endpoint == ENDPOINT_APP


async def test_argo_nessun_indirizzo_risponde_e_si_aspetta_prima_di_riprovare(
        hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(ENDPOINT + "login", status=503, text="<title>Service Temporarily Unavailable</title>")
    aioclient_mock.post(ENDPOINT_APP + "login", status=503, text="")
    provider = ArgoProvider(async_get_clientsession(hass), {"codice_scuola": "sg1", "username": "u", "password": "p"})
    with _finto_oauth(provider) as oauth, patch.object(modulo_argo, "PAUSA_RIPROVA", 0):
        with pytest.raises(ErroreConnessione, match="HTTP 503.*Service Temporarily Unavailable"):
            await provider.login()
        chiamate = aioclient_mock.call_count
        with pytest.raises(ErroreConnessione, match="nuovo tentativo di accesso tra 5 minuti"):
            await provider.login()
    assert aioclient_mock.call_count == chiamate and oauth.await_count == 1


class _Risposta:
    def __init__(self, url: str, stato: int = 200, location: str | None = None, testo: str = "") -> None:
        self.url, self.status, self._testo = URL(url), stato, testo
        self.headers = {"Location": location} if location else {}

    async def text(self) -> str:
        return self._testo

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args) -> None:
        return None


class _Sessione:
    def __init__(self, risposte: dict[str, _Risposta]) -> None:
        self.risposte, self.visitati = risposte, []

    def get(self, url, allow_redirects=True):
        self.visitati.append(str(url))
        return self.risposte[str(url)]


async def test_argo_login_segue_la_pagina_intermedia() -> None:
    sso = "https://www.portaleargo.it/auth/sso/fine"
    s = _Sessione({
        "https://auth.portaleargo.it/oauth2/auth?login_verifier=v": _Risposta(
            "https://auth.portaleargo.it/oauth2/auth?login_verifier=v", 302, location=sso),
        sso: _Risposta(sso, testo='<h1>Accesso completato</h1><a class="btn" href="'
                       'it.argosoft.didup.famiglia.new://login-callback?code=ABC.123&amp;state=S">Continua</a>'),
    })
    codice = await modulo_argo._segui_fino_al_codice(s, "https://auth.portaleargo.it/oauth2/auth?login_verifier=v")
    assert codice == "ABC.123" and len(s.visitati) == 2


async def test_argo_login_pagina_che_non_si_sa_seguire() -> None:
    sso = "https://www.portaleargo.it/auth/sso/fine"
    s = _Sessione({sso: _Risposta(sso, testo="<title>Manutenzione</title><p>Torniamo presto</p>")})
    with pytest.raises(ErroreConnessione, match="Manutenzione"):
        await modulo_argo._segui_fino_al_codice(s, sso)


async def test_argo_login_rifiutato_dal_server_di_autorizzazione() -> None:
    with pytest.raises(ErroreAutenticazione, match="access_denied"):
        await modulo_argo._segui_fino_al_codice(_Sessione({}), "https://auth.portaleargo.it/x?error=access_denied")
