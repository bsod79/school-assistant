"""Provider Argo DidUP Famiglia (portaleargo.it).

Login OAuth2 con PKCE come l'app ufficiale; poi un profilo per ogni figlio collegato
all'account. La dashboard restituisce le variazioni dalla data indicata: al primo
aggiornamento si chiede tutto l'anno scolastico, poi solo le novità (l'archivio conserva
il resto). Le righe con `operazione == 'D'` sono cancellazioni.

Dal 17 novembre 2026 l'indirizzo dell'app (`/appfamiglia/api/rest/`) risponde 503 a chi non
è l'app ufficiale: si usa l'API del portale web «Famiglia», che ha gli stessi percorsi e lo
stesso token, con le intestazioni che manda il portale. L'indirizzo dell'app resta come
ultima possibilità. Da fine ottobre 2026, dopo le credenziali, Argo mostra una pagina
«Accesso completato… Continua» al posto dell'ultimo reindirizzamento: va letta.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import html
import json
import logging
import re
import secrets
import time
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urljoin, urlsplit

import aiohttp
from yarl import URL

from ..modelli import (Alunno, Assenza, Comunicazione, Compito, Lezione, Nota, Promemoria,
                       Snapshot, Verifica, Voto, a_data, e_verifica, parse_voto)
from .base import TIMEOUT, ErroreAutenticazione, ErroreConnessione, ErroreProvider, Provider

_LOGGER = logging.getLogger(__name__)

ENDPOINT_FAMIGLIA = "https://didattica.portaleargo.it/famiglia/api/"
ENDPOINT_APP = "https://www.portaleargo.it/appfamiglia/api/rest/"
ENDPOINTS = (ENDPOINT_FAMIGLIA, ENDPOINT_APP)
ARGO_CLIENT_VERSION = "4.1.0"   # versione di didUP Famiglia Web dichiarata dal portale
AUTH_URL = "https://auth.portaleargo.it/oauth2/auth"
LOGIN_URL = "https://www.portaleargo.it/auth/sso/login"
TOKEN_URL = "https://auth.portaleargo.it/oauth2/token"
REDIRECT_URI = "it.argosoft.didup.famiglia.new://login-callback"
CLIENT_ID = "72fd6dea-d0ab-4bb9-8eaa-3ac24c84886c"
SCOPE = "openid offline profile user.roles argo"
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

PAUSA_RIPROVA = 2              # secondi prima di ripetere una richiesta dopo un 5xx passeggero
PAUSA_DOPO_LOGIN_FALLITO = 300  # dopo un login non riuscito non si riprova prima di 5 minuti
MAX_PASSAGGI = 15

_RE_CHALLENGE = re.compile(r"login_challenge=([0-9a-f]+)")
_RE_CODE = re.compile(r"[?&#]code=([0-9a-zA-Z._\-]+)")
_RE_SCHEMA_APP = re.compile(r"""[A-Za-z][A-Za-z0-9+.\-]*://login-callback\?[^"'\s<>\\]+""")
_RE_META_REFRESH = re.compile(
    r"""<meta[^>]+http-equiv\s*=\s*["']?refresh["']?[^>]*content\s*=\s*["'][^"']*?url\s*=\s*([^"'>\s]+)""", re.I)
_RE_JS_LOCATION = re.compile(
    r"""(?:location(?:\.href)?\s*=\s*|location\.(?:replace|assign)\(\s*)["']([^"']+)["']""", re.I)
_RE_ANCORA = re.compile(r"""<a\b[^>]*\bhref\s*=\s*["']([^"']+)["'][^>]*>(.*?)</a>""", re.I | re.S)

# Opzioni della dashboard (usate se il login non ne restituisce)
OPZIONI_DASHBOARD = {
    "ARGOMENTI_LEZIONE": True, "ASSENZE_PER_DATA": True, "COMPITI_ASSEGNATI": True,
    "NOTE_DISCIPLINARI": True, "ORARIO_SCOLASTICO": True, "PROMEMORIA_CLASSE": True,
    "VALUTAZIONI_GIORNALIERE": True, "VALUTAZIONI_PERIODICHE": True, "VOTI_GIUDIZI": True,
    "IGNORA_OPZIONE_VOTI_DOCENTI": True, "GIUSTIFICAZIONI_ASSENZE": True, "DOCENTI_CLASSE": True,
}

_TIPO_ASSENZA = {"A": "assenza", "I": "ritardo", "R": "ritardo", "U": "uscita", "E": "uscita"}
_TIPO_VOTO = {"S": "scritto", "O": "orale", "P": "pratico", "N": "orale"}


class ArgoProvider(Provider):
    id = "argo"
    nome = "Argo DidUP Famiglia"
    campi_extra = ("codice_scuola",)

    def __init__(self, sessione: aiohttp.ClientSession, credenziali: dict[str, Any]) -> None:
        super().__init__(sessione, credenziali)
        self._access_token: str | None = None
        self._scadenza: datetime | None = None
        self._profili: dict[str, dict[str, Any]] = {}
        self._endpoint = ENDPOINT_FAMIGLIA
        self._login_fallito: float | None = None

    @property
    def codice_scuola(self) -> str:
        return str(self._credenziali.get("codice_scuola", "")).strip().upper()

    # ── autenticazione ───────────────────────────────────────────────────────
    async def _oauth(self) -> None:
        verifier = secrets.token_hex(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        params = {
            "redirect_uri": REDIRECT_URI, "client_id": CLIENT_ID, "response_type": "code",
            "prompt": "login", "state": secrets.token_urlsafe(32), "scope": SCOPE,
            "code_challenge": challenge, "code_challenge_method": "S256",
        }
        # Sessione dedicata: il flusso OAuth ha bisogno dei cookie, che non vanno condivisi
        async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(), timeout=TIMEOUT,
                                         headers={"User-Agent": USER_AGENT}) as s:
            try:
                async with s.get(AUTH_URL, params=params) as r:
                    urls = [str(h.url) for h in r.history] + [str(r.url)]
                m = next((m for u in urls if (m := _RE_CHALLENGE.search(u))), None)
                if not m:
                    raise ErroreConnessione("Argo: login_challenge non trovato")
                dati = {
                    "challenge": m.group(1), "client_id": CLIENT_ID, "prefill": "true",
                    "famiglia_customer_code": self.codice_scuola, "username": self.username,
                    "password": self.password, "login": "true",
                }
                async with s.post(LOGIN_URL, data=dati, allow_redirects=False) as r:
                    location = r.headers.get("Location")
                    base = str(r.url)
                if not location:
                    raise ErroreAutenticazione("Argo: codice scuola, utente o password errati")
                codice = await _segui_fino_al_codice(s, urljoin(base, location))
                async with s.post(TOKEN_URL, data={
                    "code": codice, "grant_type": "authorization_code",
                    "redirect_uri": REDIRECT_URI, "code_verifier": verifier, "client_id": CLIENT_ID,
                }) as r:
                    token = await r.json(content_type=None)
            except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                raise ErroreConnessione(f"Argo non raggiungibile: {type(err).__name__}") from err
        if not isinstance(token, dict) or "access_token" not in token:
            motivo = token.get("error") if isinstance(token, dict) else "risposta inattesa"
            raise ErroreAutenticazione(f"Argo ha rifiutato lo scambio del codice ({motivo})")
        self._access_token = token["access_token"]
        self._scadenza = datetime.now() + timedelta(seconds=int(token.get("expires_in", 3600)) - 120)

    async def login(self) -> list[Alunno]:
        # Dopo un login non riuscito per un problema di Argo non si riprova subito: ogni figlio e ogni
        # aggiornamento ne farebbe uno, e tante richieste a un Argo che già rifiuta non aiutano.
        if self._login_fallito is not None:
            attesa = self._login_fallito + PAUSA_DOPO_LOGIN_FALLITO - time.monotonic()
            if attesa > 0:
                raise ErroreConnessione(f"Argo: nuovo tentativo di accesso tra {int(attesa // 60) + 1} minuti")
        try:
            alunni = await self._login()
        except ErroreConnessione:
            self._login_fallito = time.monotonic()
            raise
        self._login_fallito = None
        return alunni

    async def _login(self) -> list[Alunno]:
        await self._oauth()
        profili = await self._profili_account()

        self._profili = {}
        alunni: list[Alunno] = []
        for i, prof in enumerate(profili):
            if not isinstance(prof, dict) or prof.get("profiloDisabilitato"):
                continue
            prof = {**prof, "codMin": prof.get("codMin") or self.codice_scuola}
            try:
                info = (await self._richiesta("GET", "profilo", prof, riprova=False)).get("data") or {}
            except ErroreProvider as err:
                _LOGGER.warning("Argo: dati del profilo %s non disponibili (%s): nome e classe potrebbero mancare",
                                i + 1, err)
                info = {}
            alunno = alunno_da_profilo(prof, info, i)
            opzioni = prof.get("opzioni")
            if isinstance(opzioni, list) and opzioni:
                opzioni = {o.get("chiave"): o.get("valore") for o in opzioni if o.get("chiave")}
            self._profili[alunno.id] = {
                **prof,
                "opzioni_dashboard": opzioni if isinstance(opzioni, dict) and opzioni else OPZIONI_DASHBOARD,
                "inizio_anno": alunno.extra.get("inizio_anno"),
            }
            alunni.append(alunno)
        if not alunni:
            raise ErroreAutenticazione("Argo: nessun profilo attivo associato all'account")
        return alunni

    async def _profili_account(self) -> list[dict[str, Any]]:
        """Profili dell'account (uno per figlio), chiesti prima all'indirizzo che ha risposto l'ultima
        volta e poi agli altri noti. Un 5xx sul primo indirizzo si riprova una volta."""
        ordine = [self._endpoint, *(e for e in ENDPOINTS if e != self._endpoint)]
        errori: list[str] = []
        for posizione, base in enumerate(ordine):
            for tentativo in ((1, 2) if posizione == 0 else (1,)):
                try:
                    stato, corpo, testo = await self._grezza("POST", base + "login", None, _corpo_login(base))
                except ErroreConnessione as err:
                    errori.append(f"{_percorso(base)}: {err}")
                    break
                profili = corpo.get("data") if isinstance(corpo, dict) else None
                if isinstance(profili, list) and profili and isinstance(profili[0], dict) and profili[0].get("token"):
                    if base != self._endpoint:
                        _LOGGER.info("Argo ora risponde su %s", _percorso(base))
                        self._endpoint = base
                    return profili
                if stato in (401, 403):
                    raise ErroreAutenticazione(f"Argo: accesso negato ({stato})")
                errori.append(f"{_percorso(base)}: {_descrivi(stato, testo)}")
                if 500 <= stato < 600 and tentativo == 1 and posizione == 0:
                    await asyncio.sleep(PAUSA_RIPROVA)
                    continue
                break
        raise ErroreConnessione("Argo non ha restituito i profili dopo il login (" + " | ".join(errori) + ")")

    # ── richieste ────────────────────────────────────────────────────────────
    def _headers(self, profilo: dict[str, Any] | None) -> dict[str, str]:
        """Intestazioni come le manda il portale web «Famiglia»."""
        h = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Authorization": f"Bearer {self._access_token}",
            "argo-client-version": ARGO_CLIENT_VERSION,
            "os-type": "WEB",
        }
        if profilo:
            h["x-auth-token"] = str(profilo.get("token", ""))
            h["x-cod-min"] = str(profilo.get("codMin", self.codice_scuola))
        return h

    async def _grezza(self, metodo: str, url: str, profilo: dict[str, Any] | None,
                      corpo_json: dict | None) -> tuple[int, Any, str]:
        """Stato, corpo JSON (None se vuoto o non JSON) e testo della risposta."""
        try:
            async with self._sessione.request(metodo, url, json=corpo_json,
                                              headers=self._headers(profilo), timeout=TIMEOUT) as r:
                stato = r.status
                testo = await r.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise ErroreConnessione(f"Argo non raggiungibile: {type(err).__name__}") from err
        try:
            corpo = json.loads(testo) if testo.strip() else None
        except ValueError:
            corpo = None
        return stato, corpo, testo

    async def _richiesta(self, metodo: str, percorso: str, profilo: dict[str, Any] | None,
                         corpo_json: dict | None = None, riprova: bool = True) -> dict[str, Any]:
        stato, corpo, testo = await self._grezza(metodo, self._endpoint + percorso, profilo, corpo_json)
        if 500 <= stato < 600 and riprova:
            await asyncio.sleep(PAUSA_RIPROVA)
            stato, corpo, testo = await self._grezza(metodo, self._endpoint + percorso, profilo, corpo_json)

        scaduta = stato in (401, 403) or (stato < 400 and not corpo)
        if scaduta:
            if riprova and profilo is not None:
                _LOGGER.debug("Argo: sessione scaduta su %s, nuovo login", percorso)
                await self.login()
                nuovo = self._profili.get(profilo.get("_alunno_id", ""))
                return await self._richiesta(metodo, percorso, nuovo or profilo, corpo_json, riprova=False)
            if stato in (401, 403):
                raise ErroreAutenticazione(f"Argo: accesso negato ({stato})")
            raise ErroreConnessione(f"Argo: risposta non valida da {percorso}")
        if stato >= 400:
            raise ErroreConnessione(f"Argo: errore da {percorso} ({_descrivi(stato, testo)})")
        if not isinstance(corpo, dict):
            raise ErroreConnessione(f"Argo: risposta inattesa da {percorso}")
        return corpo

    async def scarica(self, alunno: Alunno, ultimo_sync: datetime | None) -> Snapshot:
        if not self._profili or not self._access_token or (self._scadenza and datetime.now() >= self._scadenza):
            await self.login()
        profilo = self._profili.get(alunno.id)
        if profilo is None:
            raise ErroreProvider(f"Argo: l'alunno {alunno.nome_completo} non è più collegato all'account")
        profilo["_alunno_id"] = alunno.id

        if ultimo_sync:
            dal = datetime.combine(ultimo_sync.date() - timedelta(days=1), datetime.min.time())
        else:
            inizio = a_data(profilo.get("inizio_anno")) or _inizio_anno(date.today())
            dal = datetime.combine(inizio, datetime.min.time())
        risposta = await self._richiesta("POST", "dashboard/dashboard", profilo, {
            "dataultimoaggiornamento": dal.strftime("%Y-%m-%d %H:%M:%S"),
            "opzioni": json.dumps(profilo["opzioni_dashboard"]),
        })
        dati = (risposta.get("data") or {}).get("dati") or []
        conteggi: dict[str, int] = {}
        for sezione in dati:
            for chiave, valore in sezione.items():
                if isinstance(valore, list):
                    conteggi[chiave] = conteggi.get(chiave, 0) + len(valore)
        riassunto = {"indirizzo": _percorso(self._endpoint), "dal": dal.isoformat(), "elementi": conteggi}
        self.diagnostica[alunno.id] = riassunto
        _LOGGER.debug("Argo, risposta per %s: %s", alunno.nome, riassunto)
        return analizza_dashboard(alunno, dati)


# ── login: pagina intermedia e messaggi senza dati sensibili ────────────────
async def _segui_fino_al_codice(s: aiohttp.ClientSession, loc: str) -> str:
    """Segue i reindirizzamenti dopo le credenziali fino al codice di autorizzazione, leggendo
    anche la pagina intermedia «Accesso completato… Continua»."""
    visitati: set[str] = set()
    for _ in range(MAX_PASSAGGI):
        if m := _RE_CODE.search(loc):
            return m.group(1)
        if errore := parse_qs(urlsplit(loc).query).get("error"):
            raise ErroreAutenticazione(f"Argo ha rifiutato l'accesso ({errore[0]})")
        if not loc.startswith(("http://", "https://")):
            raise ErroreConnessione(f"Argo: reindirizzamento inatteso verso {_sicuro(loc)}")
        if loc in visitati:
            raise ErroreConnessione(f"Argo: il login gira in tondo su {_sicuro(loc)}")
        visitati.add(loc)
        async with s.get(URL(loc, encoded=True), allow_redirects=False) as r:
            stato, base = r.status, str(r.url)
            prossimo = r.headers.get("Location")
            testo = "" if prossimo else await r.text()
        if prossimo:
            loc = urljoin(base, prossimo)
            continue
        trovato = prossimo_indirizzo(testo, base)
        if trovato is None:
            raise ErroreConnessione(f"Argo: pagina del login che non so seguire ({_descrivi(stato, testo)})")
        loc = trovato
    raise ErroreConnessione("Argo: troppi passaggi senza ricevere il codice di autorizzazione")


def prossimo_indirizzo(testo: str, base: str) -> str | None:
    """Dove la pagina intermedia manda l'app: indirizzo dell'app con il codice, meta refresh,
    location=... in uno script, oppure il link «Continua». None se non c'è niente da seguire."""
    t = html.unescape(testo or "")
    for a, b in (("\\/", "/"), ("\\u0026", "&"), ("\\u003d", "="), ("\\x26", "&"), ("\\x3d", "=")):
        t = t.replace(a, b)
    candidati = [m.group(0) for m in _RE_SCHEMA_APP.finditer(t)]
    candidati += [urljoin(base, m.group(1)) for m in _RE_META_REFRESH.finditer(t)]
    candidati += [urljoin(base, m.group(1)) for m in _RE_JS_LOCATION.finditer(t)]
    for href, etichetta in _RE_ANCORA.findall(t):
        if "login-callback" in href or re.search(r"continu|prosegui|torna|app",
                                                 re.sub(r"<[^>]+>", " ", etichetta), re.I):
            candidati.append(urljoin(base, href))
    candidati = list(dict.fromkeys(candidati))
    return (next((c for c in candidati if _RE_CODE.search(c)), None)
            or next((c for c in candidati if c.startswith(("http://", "https://"))), None))


def _corpo_login(base: str) -> dict[str, str]:
    """Il portale web chiede i profili con un corpo vuoto; l'app con un identificativo del dispositivo."""
    if base == ENDPOINT_APP:
        return {"clientID": secrets.token_urlsafe(64), "lista-x-auth-token": "[]",
                "x-auth-token-corrente": "null", "lista-opzioni-notifiche": "{}"}
    return {}


def _percorso(base: str) -> str:
    p = urlsplit(base)
    return f"{p.netloc}{p.path}"


def _sicuro(url: str) -> str:
    """Indirizzo senza valori: host, percorso e NOMI dei parametri (mai codici o token)."""
    p = urlsplit(url or "")
    nomi = ",".join(sorted(parse_qs(p.query).keys()))
    base = f"{p.scheme}://{p.netloc}{p.path}" if p.scheme else (url or "")[:80]
    return base + (f" [parametri: {nomi}]" if nomi else "")


def _descrivi(stato: int, testo: str) -> str:
    """Stato, titolo e inizio della pagina ricevuta, per i messaggi di errore."""
    m = re.search(r"<title[^>]*>(.*?)</title>", testo or "", re.I | re.S)
    titolo = re.sub(r"\s+", " ", m.group(1)).strip()[:80] if m else ""
    pulito = re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", testo or "", flags=re.S | re.I)
    pulito = re.sub(r"\s+", " ", html.unescape(pulito)).strip()[:140]
    return f"HTTP {stato}" + (f", «{titolo}»" if titolo else "") + (f": {pulito}" if pulito and not titolo else "")

def _inizio_anno(oggi: date) -> date:
    return date(oggi.year if oggi.month >= 9 else oggi.year - 1, 9, 1)


def _primo(d: dict[str, Any], *chiavi: str, default: Any = "") -> Any:
    for k in chiavi:
        v = d.get(k)
        if v not in (None, ""):
            return v
    return default


def _docente(v: Any) -> str:
    return re.sub(r"^\(?\s*(prof\.?(ssa)?\s+)?|\)\s*$", "", str(v or ""), flags=re.I).strip()


def alunno_da_profilo(login: dict[str, Any], profilo: dict[str, Any], indice: int) -> Alunno:
    """Alunno da un elemento della risposta di login e dalla risposta di `profilo`."""
    a = profilo.get("alunno") or login.get("alunno") or {}
    scheda = profilo.get("scheda") or {}
    classe = scheda.get("classe") or {}
    scuola = scheda.get("scuola") or {}
    cod_min = str(login.get("codMin", "")).upper()
    pk = a.get("pk")
    alunno_id = f"{cod_min}:{pk}" if pk else f"{cod_min}:{login.get('username', '')}:{indice}"
    nome = (a.get("nome") or "").strip().title()
    cognome = (a.get("cognome") or "").strip().title()
    if not nome:
        nome = (a.get("nominativo") or "").strip().title() or f"Figlio {indice + 1}"
    return Alunno(
        id=alunno_id,
        nome=nome,
        cognome=cognome,
        classe=f"{classe.get('desDenominazione', '')}{classe.get('desSezione', '')}".strip(),
        scuola=(scuola.get("descrizione") or "").strip(),
        extra={"inizio_anno": (profilo.get("anno") or {}).get("dataInizio")},
    )


def analizza_dashboard(alunno: Alunno, dati: list[dict[str, Any]]) -> Snapshot:
    """Converte `data.dati` della dashboard Argo in uno Snapshot."""
    snap = Snapshot(alunno=alunno)

    def cancellato(riga: dict, prefisso: str) -> bool:
        if riga.get("operazione") == "D":
            if riga.get("pk"):
                snap.rimossi.add(f"{prefisso}:{riga['pk']}")
            return True
        return False

    def uid(riga: dict, prefisso: str) -> str | None:
        return f"{prefisso}:{riga['pk']}" if riga.get("pk") else None

    for sez in dati:
        for r in sez.get("registro") or []:
            if cancellato(r, "reg"):
                continue
            giorno = a_data(r.get("datGiorno"))
            materia = (r.get("materia") or "").strip()
            docente = _docente(r.get("docente"))
            ora = r.get("ora")
            if giorno and materia and isinstance(ora, int):
                snap.lezioni.append(Lezione(data=giorno, ora=ora, materia=materia, docente=docente,
                                            argomento=(r.get("attivita") or "").strip()))
            for i, c in enumerate(r.get("compiti") or []):
                consegna = a_data(c.get("dataConsegna"))
                testo = (c.get("compito") or "").strip()
                if consegna and testo:
                    base = uid(r, "reg")
                    snap.compiti.append(Compito(
                        data=consegna, materia=materia or "Compito", testo=testo,
                        assegnato_il=giorno, docente=docente,
                        uid=f"{base}#{i}" if base else None,
                    ))

        for v in (sez.get("voti") or []) + (sez.get("votiGiornalieri") or []):
            if cancellato(v, "voto"):
                continue
            giorno = a_data(_primo(v, "datGiorno", "data"))
            materia = (_primo(v, "desMateria", "materia")).strip()
            numero_api = _primo(v, "valore", "decValore", "decVoto", default=None)
            valore = str(_primo(v, "codCodice", "codVoto", default=numero_api if numero_api is not None else "")).strip()
            if not giorno or not materia or not valore:
                continue
            numero = numero_api if isinstance(numero_api, (int, float)) and 0 < numero_api <= 10 else parse_voto(valore)
            snap.voti.append(Voto(
                data=giorno, materia=materia, valore=valore, numero=numero,
                tipo=_TIPO_VOTO.get(str(v.get("codTipo", "")).upper(), ""),
                descrizione=str(_primo(v, "descrizioneProva", "desCommento")).strip(),
                docente=_docente(v.get("docente")), uid=uid(v, "voto"),
            ))

        for a in (sez.get("appello") or []) + (sez.get("assenze") or []):
            if cancellato(a, "app"):
                continue
            tipo = _TIPO_ASSENZA.get(str(_primo(a, "codEvento")).upper())
            giorno = a_data(_primo(a, "data", "datAssenza", "datGiorno"))
            if not tipo or not giorno:
                continue
            giust = _primo(a, "giustificata", "flgGiustificata", default=None)
            if isinstance(giust, str):
                giustificata = giust.upper() == "S"
            elif isinstance(giust, bool):
                giustificata = giust
            else:
                giustificata = not a.get("daGiustificare", False)
            snap.assenze.append(Assenza(
                data=giorno, tipo=tipo, giustificata=giustificata,
                descrizione=str(_primo(a, "descrizione", "desAssenza", "nota")).strip(),
                uid=uid(a, "app"),
            ))

        for n in sez.get("noteDisciplinari") or []:
            if cancellato(n, "nota"):
                continue
            giorno = a_data(_primo(n, "datNota", "data", "datEvento"))
            testo = str(_primo(n, "desNota", "nota", "testo", "descrizione")).strip()
            if giorno and testo:
                snap.note.append(Nota(data=giorno, testo=testo, docente=_docente(n.get("docente")),
                                      categoria="disciplinare", uid=uid(n, "nota")))

        for b in sez.get("bacheca") or []:
            if cancellato(b, "bac"):
                continue
            giorno = a_data(_primo(b, "data", "datPubblicazione", "datEvento"))
            messaggio = str(_primo(b, "desMessaggio", "messaggio")).strip()
            titolo = str(_primo(b, "desOggetto", "oggetto")).strip() or messaggio.split("\n")[0][:120]
            if not giorno or not titolo:
                continue
            allegati = [str(_primo(x, "descrizioneFile", "nomeFile")) for x in b.get("listaAllegati") or []]
            snap.comunicazioni.append(Comunicazione(
                data=giorno, titolo=titolo, testo=messaggio if messaggio != titolo else "",
                mittente=str(_primo(b, "desMittente", "autore")).strip(),
                categoria=str(b.get("categoria") or "").strip(), url=str(b.get("url") or ""),
                allegati=[x for x in allegati if x],
                letta=bool(b.get("isPresaVisione")) if "isPresaVisione" in b else None,
                uid=f"bac:{b['pk']}" if b.get("pk") else (str(b["uid"]) if b.get("uid") else None),
            ))

        for b in sez.get("bachecaAlunno") or []:
            if cancellato(b, "baca"):
                continue
            giorno = a_data(_primo(b, "data", "datEvento"))
            titolo = str(_primo(b, "desOggetto", "messaggio", "nomeFile")).strip()
            if giorno and titolo:
                snap.comunicazioni.append(Comunicazione(
                    data=giorno, titolo=titolo[:200], testo=titolo if len(titolo) > 200 else "",
                    categoria="Alunno",
                    allegati=[b["nomeFile"]] if b.get("nomeFile") else [],
                    letta=bool(b.get("isPresaVisione")) if "isPresaVisione" in b else None,
                    uid=uid(b, "baca"),
                ))

        for p in sez.get("promemoria") or []:
            if cancellato(p, "prom"):
                continue
            giorno = a_data(_primo(p, "datGiorno", "data"))
            testo = str(_primo(p, "desAnnotazioni", "testo")).strip()
            if not (giorno and testo):
                continue
            docente = _docente(p.get("docente"))
            # Argo non distingue le verifiche dagli altri promemoria: si riconoscono dal testo
            if e_verifica(testo):
                snap.verifiche.append(Verifica(data=giorno, testo=testo, docente=docente, uid=uid(p, "prom")))
            else:
                snap.promemoria.append(Promemoria(data=giorno, testo=testo, docente=docente, uid=uid(p, "prom")))
    return snap
