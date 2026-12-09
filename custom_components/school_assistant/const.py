"""Costanti dell'integrazione School Assistant."""
from __future__ import annotations

DOMAIN = "school_assistant"

CONF_PROVIDER = "provider"
CONF_CODICE_SCUOLA = "codice_scuola"
CONF_ALUNNI = "alunni"

OPT_INTERVALLO = "intervallo_minuti"
OPT_SOGLIA = "soglia_voto"
OPT_GIORNI_PROSSIMI = "giorni_prossimi"
OPT_ALUNNI_ATTIVI = "alunni_attivi"

DEFAULT_INTERVALLO = 30
DEFAULT_SOGLIA = 6.0
DEFAULT_GIORNI_PROSSIMI = 3

# Evento Home Assistant per ogni tipo di novità
EVENTI = {
    "compiti": "school_assistant_nuovo_compito",
    "verifiche": "school_assistant_nuova_verifica",
    "voti": "school_assistant_nuovo_voto",
    "assenze": "school_assistant_nuova_assenza",
    "note": "school_assistant_nuova_nota",
    "comunicazioni": "school_assistant_nuova_comunicazione",
    "promemoria": "school_assistant_nuovo_promemoria",
}

URL_CARD = "/school_assistant/school-assistant-card.js"
