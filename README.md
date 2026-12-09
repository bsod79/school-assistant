# 📚 School Assistant — il registro elettronico dentro Home Assistant

<div align="center">

**Compiti, voti, orario e comunicazioni da Argo DidUP e ClasseViva (Spaggiari),**
**per uno o più figli, nelle dashboard di Home Assistant e via mail o notifica.**

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5?logo=home-assistant&logoColor=white)](https://hacs.xyz/)
[![Licenza](https://img.shields.io/badge/Licenza-MIT-green.svg)](LICENSE)

</div>

> ⚠️ **Progetto non ufficiale.** School Assistant non è affiliato né approvato da Argo Software S.r.l. o da Gruppo Spaggiari Parma S.p.A. Argo, DidUP, ScuolaNext e ClasseViva sono marchi dei rispettivi proprietari. Leggi le [Avvertenze](#️-avvertenze-importanti) prima di usarlo.

---

## 💡 Cosa fa

School Assistant legge il registro elettronico al posto tuo e porta i dati di ogni figlio in Home Assistant:

- 🧩 **Card per le dashboard**: compiti da spuntare, verifiche in programma, andamento dei voti, orario, comunicazioni, assenze, argomenti delle lezioni e una vista «Famiglia» con tutti i figli insieme. Le metti dove vuoi: una dashboard per figlio, una pagina dedicata o la dashboard di casa.
- 📅 **Entità native**: un **calendario** e una **lista di cose da fare** con i compiti di ogni figlio, più i sensori (compiti di oggi/domani/prossimi giorni, media, ultimo voto, assenze, comunicazioni, note).
- ✉️ **Compiti via mail** (o Telegram, o app di HA): un servizio restituisce il riepilogo già formattato in testo e HTML; un blueprint pronto lo manda ogni sera.
- 🔔 **Notifiche delle novità**: nuovo compito, voto, assenza, nota, comunicazione o promemoria lanciano un evento di Home Assistant; un blueprint le trasforma in notifiche.
- 👨‍👩‍👧‍👦 **Più figli e più registri**: un account genitore con più figli li trova tutti da solo; puoi aggiungere account diversi (es. un figlio su Argo e uno su ClasseViva).

| Registro | Stato |
|---|---|
| **Argo DidUP Famiglia** | ✅ compiti, voti, assenze, note, bacheca, promemoria, lezioni |
| **ClasseViva (Spaggiari)** | ✅ compiti (agenda), voti, assenze, note, bacheca, promemoria, lezioni |

Il codice è organizzato per **provider**: aggiungere un altro registro significa scrivere un solo file in `custom_components/school_assistant/providers/`.

---

## 🚀 Installazione

### Con HACS (consigliato)

1. In HACS: menu ⋮ → **Repository personalizzati** → URL `https://github.com/bsod79/school-assistant`, tipo **Integrazione**.
2. Cerca **School Assistant**, installa e **riavvia Home Assistant**.
3. **Impostazioni → Dispositivi e servizi → Aggiungi integrazione → School Assistant**.

### Manuale

Copia la cartella `custom_components/school_assistant` dentro `config/custom_components/` e riavvia Home Assistant.

Serve Home Assistant **2025.8** o successivo. Funziona con tutte le installazioni (OS, Supervised, Container, Core).

---

## ⚙️ Configurazione

Tutto dall'interfaccia, niente YAML:

1. Scegli il registro (Argo o ClasseViva).
2. Inserisci le credenziali **del genitore** (per Argo anche il codice scuola, quello dell'app DidUP Famiglia, es. `SG12345`).
3. I figli collegati all'account vengono trovati automaticamente: ognuno diventa un **dispositivo** con le sue entità.

Dalle **Opzioni** dell'integrazione puoi cambiare:

| Opzione | Predefinito | Note |
|---|---|---|
| Intervallo di aggiornamento | 30 min | Non scendere troppo: con Argo un accesso può disconnettere l'app sul telefono |
| Soglia di sufficienza | 6 | Colora i voti e le medie |
| Giorni per «compiti prossimi» | 3 | Da dopodomani in avanti |
| Figli da seguire | tutti | Solo se l'account ne ha più di uno |

Se la password cambia, Home Assistant ti chiede di inserire quella nuova.

---

## 🏠 Entità per ogni figlio

Gli id seguono il nome del figlio, es. per «Marco Rossi»:

| Entità | Stato | Attributi utili |
|---|---|---|
| `calendar.marco_rossi_compiti` | prossimo evento | compiti (giorno di consegna) e promemoria |
| `todo.marco_rossi_compiti` | compiti da fare | spunta i compiti fatti, anche dalla card |
| `sensor.marco_rossi_compiti_oggi` | compiti + verifiche | `lista`, `verifiche`, `promemoria` |
| `sensor.marco_rossi_compiti_domani` | compiti + verifiche | `data`, `giorno_di_scuola`, `lista`, `verifiche`, `promemoria`, `testo` |
| `sensor.marco_rossi_compiti_prossimi_giorni` | compiti + verifiche | `da`, `a`, `lista`, `verifiche`, `promemoria`, `testo` |
| `sensor.marco_rossi_prossima_verifica` | data | `materia`, `testo`, `giorni_mancanti`, `prossime` |
| `sensor.marco_rossi_media_voti` | media | `per_materia` — lo storico di HA mostra l'andamento |
| `sensor.marco_rossi_ultimo_voto` | voto | `materia`, `data`, `numero`, `sotto_soglia` |
| `sensor.marco_rossi_assenze` | assenze | `ritardi`, `uscite`, `da_giustificare` |
| `sensor.marco_rossi_comunicazioni_nuove` | da leggere | `ultime` |
| `sensor.marco_rossi_note` | numero | |
| `sensor.marco_rossi_registro` | ultimo aggiornamento | tutti i dati per la card |

---

## 🧩 Card per le dashboard

La card si registra da sola: in una dashboard **Aggiungi scheda → School Assistant** e scegli figlio e vista dall'editor, oppure in YAML:

```yaml
type: custom:school-assistant-card
entity: sensor.marco_rossi_registro
vista: compiti        # riepilogo | compiti | verifiche | voti | orario | comunicazioni | assenze | lezioni | famiglia
giorni: 7             # solo per la vista compiti
```

Esempio di **dashboard di un figlio**:

```yaml
views:
  - title: Marco
    type: sections
    sections:
      - cards:
          - { type: custom:school-assistant-card, entity: sensor.marco_rossi_registro, vista: riepilogo }
          - { type: custom:school-assistant-card, entity: sensor.marco_rossi_registro, vista: compiti }
      - cards:
          - { type: custom:school-assistant-card, entity: sensor.marco_rossi_registro, vista: voti }
          - { type: custom:school-assistant-card, entity: sensor.marco_rossi_registro, vista: orario }
      - cards:
          - { type: custom:school-assistant-card, entity: sensor.marco_rossi_registro, vista: comunicazioni }
```

La vista **famiglia** non richiede `entity` e mostra tutti i figli: compiti di domani, media e ultimo voto.

```yaml
type: custom:school-assistant-card
vista: famiglia
```

Calendario e lista dei compiti funzionano anche con le card standard di Home Assistant (*Calendario*, *Lista di cose da fare*).

---

## ✉️ Compiti via mail

All'avvio School Assistant installa due blueprint in `config/blueprints/automation/school_assistant/`:

- **School Assistant — Compiti via mail**: ogni sera all'orario scelto manda i compiti per domani (o per il prossimo giorno di scuola, o per la settimana). Modalità `auto` / `solo con compiti` / `sempre`, versione HTML per la mail, orario delle lezioni facoltativo.
- **School Assistant — Notifica novità dal registro**: una notifica per ogni compito, voto (anche solo sotto una soglia), assenza, nota, comunicazione o promemoria nuovi.

Per la mail serve l'integrazione [SMTP](https://www.home-assistant.io/integrations/smtp/), che crea un servizio `notify.<nome>`. Gli stessi blueprint funzionano con `notify.telegram` o con l'app (`notify.mobile_app_…`).

Per un'automazione su misura usa il servizio **`school_assistant.riepilogo`**, che restituisce testo e HTML già pronti:

```yaml
actions:
  - action: school_assistant.riepilogo
    data:
      periodo: prossimo_giorno_di_scuola   # oggi | domani | prossimo_giorno_di_scuola | settimana | prossimi_giorni
      includi_orario: true
    response_variable: riepilogo
  - if: "{{ riepilogo.numero > 0 }}"
    then:
      - action: notify.smtp
        data:
          title: "{{ riepilogo.titolo }}"
          message: "{{ riepilogo.testo }}"
          data:
            html: "{{ riepilogo.html }}"
```

Senza `alunno` il riepilogo comprende tutti i figli; la risposta contiene anche il dettaglio per figlio (`riepilogo.alunni`).

### Eventi

| Evento | Quando |
|---|---|
| `school_assistant_nuovo_compito` | compito nuovo con consegna da oggi in poi |
| `school_assistant_nuova_verifica` | verifica, interrogazione o prova in programma |
| `school_assistant_nuovo_voto` | voto nuovo |
| `school_assistant_nuova_assenza` | assenza, ritardo o uscita |
| `school_assistant_nuova_nota` | nota disciplinare o annotazione |
| `school_assistant_nuova_comunicazione` | circolare o comunicazione in bacheca |
| `school_assistant_nuovo_promemoria` | promemoria del docente |

Ogni evento porta `alunno`, `device_id`, `titolo` e `messaggio` (testo pronto per una notifica) e tutti i campi dell'elemento (`materia`, `testo`, `valore`, `data`…). Al primo aggiornamento non partono eventi, per non ricevere centinaia di notifiche per i dati già presenti.

---

## 🔁 Dall'add-on CompitAPP

School Assistant nasce dall'add-on [CompitAPP](https://github.com/elbarto8383/CompitAPP) ma è un'**integrazione**: niente pagina web separata né bot Telegram integrato, ma card, entità native e notifiche tramite le automazioni di Home Assistant.

- **Disinstalla o ferma l'add-on CompitAPP** prima di configurare l'integrazione: due programmi collegati allo stesso account Argo si disconnetterebbero a vicenda.
- I sensori cambiano nome: da `sensor.compitapp_<nome>_compiti_domani` a `sensor.<nome_cognome>_compiti_domani`. Gli attributi `lista` e `testo` restano uguali: aggiorna gli id nelle automazioni.
- Le notifiche Telegram si ottengono con il blueprint «Notifica novità» e l'integrazione [Telegram](https://www.home-assistant.io/integrations/telegram_bot/) di Home Assistant.
- Lo storico locale riparte da zero: al primo avvio l'integrazione legge tutto l'anno scolastico dal registro.

---

## 🔒 Sicurezza e privacy

- **Dove finiscono i dati**: solo nel tuo Home Assistant (`config/.storage/school_assistant.*`). L'autore non ha server e non riceve nulla.
- **Cosa esce dalla rete**: le richieste ai server del registro (Argo o Spaggiari) e, se le configuri tu, le notifiche (mail, Telegram…), che contengono dati scolastici dei ragazzi.
- **Credenziali**: salvate nella configurazione dell'integrazione di Home Assistant, come per le altre integrazioni. Proteggi l'accesso a Home Assistant e ai suoi backup.
- **Solo lettura**: School Assistant non scrive niente sul registro (non giustifica assenze né conferma circolari). La spunta «fatto» dei compiti resta in Home Assistant.

---

## ⚠️ Avvertenze importanti

- **Uso non ufficiale.** Né Argo né Spaggiari offrono un'interfaccia pubblica per le famiglie: School Assistant usa la stessa via di accesso delle app e dei portali web ufficiali. Può smettere di funzionare senza preavviso se cambia.
- **Condizioni d'uso.** Usa **solo le tue credenziali**, per il tuo account. Leggi le condizioni del registro e, nel dubbio, chiedi alla segreteria. **Lo usi a tua responsabilità.**
- **Dati di minori.** Uso personale e familiare. Non condividere schermate, log con dati o credenziali in pubblico (nemmeno nelle issue).
- **Nessuna garanzia.** Software fornito «così com'è» (vedi [LICENSE](LICENSE)). Non sostituisce le comunicazioni ufficiali della scuola.
- **Una sola sessione (Argo).** Argo può consentire una sola sessione attiva per le stesse credenziali: se l'app sul telefono si disconnette spesso, aumenta l'intervallo di aggiornamento.

---

## ❓ FAQ

**L'orario è vuoto o incompleto**
→ Nessuno dei due registri fornisce un orario settimanale affidabile: School Assistant lo ricostruisce dalle lezioni registrate. Si completa durante la prima settimana di scuola.

**Verifiche e interrogazioni: da dove arrivano?**
→ Né ClasseViva né Argo hanno un tipo «verifica»: i docenti le scrivono come annotazione in agenda (ClasseViva) o come promemoria (Argo). School Assistant le riconosce dal testo (verifica, compito in classe, interrogazione, prova, test, simulazione) e ne fa delle **verifiche** 🎯, separate da compiti e promemoria. Se un registro un giorno le segnalerà esplicitamente, il suo provider le passerà direttamente. Quando il registro non indica la materia, la si ricava dal docente se nelle lezioni registrate insegna una sola materia. Un'annotazione che non nomina la verifica (es. «cap. 5 da ripassare») resta un promemoria 📌: compare nella mail, ma non nel conteggio.

**Con ClasseViva alcuni compiti finiscono tra i promemoria**
→ ClasseViva distingue i «compiti» dalle «annotazioni» dell'agenda: se il docente scrive i compiti come annotazione, compaiono tra i promemoria (nel calendario con 📌).

**Un dato del registro non compare: come capisco cosa è arrivato?**
→ Due strumenti, dalla pagina **Impostazioni → Dispositivi e servizi → School Assistant**:
- **⋮ → Scarica diagnostica**: un file JSON con, per ogni figlio, quanti elementi sono arrivati per tipo, compiti e promemoria delle prossime due settimane, eventuali errori e un riassunto dell'ultima risposta del registro (per ClasseViva le voci dell'agenda con il loro codice: `AGHW` compiti, `AGNT` annotazione). Password, token, nomi di alunni e docenti sono oscurati; i testi dei compiti no, rileggilo prima di condividerlo.
- **⋮ → Abilita registrazione di debug**: dal prossimo aggiornamento il log di Home Assistant riporta cosa risponde il registro e come viene classificato. Per forzare un aggiornamento usa l'azione `school_assistant.aggiorna`. Quando disattivi il debug, HA scarica il log.

**Una parte dei dati non si aggiorna**
→ Se il registro non risponde restano visibili gli ultimi dati letti; la card mostra l'errore e l'ora dell'ultimo aggiornamento riuscito. Con ClasseViva, se una sola sezione (es. le lezioni) non risponde, le altre si aggiornano lo stesso e nel log compare un avviso con la sezione mancante.

**Posso usare la card senza i blueprint, o viceversa?**
→ Sì, sono indipendenti. Anche gli eventi e il servizio di riepilogo si usano da soli.

---

## 🛠️ Sviluppo

```bash
pip install -r requirements_test.txt
pytest
```

I test simulano i registri (nessun accesso reale) e coprono parser Argo e ClasseViva, archivio e rilevamento novità, entità, eventi, servizi e flussi di configurazione. Per aggiungere un registro: sottoclasse di `Provider` in `providers/`, registrata in `providers/__init__.py`.

Bug e richieste: [Issue su GitHub](https://github.com/bsod79/school-assistant/issues). Prima di aprire una issue **togli** dai log username, password e dati dei ragazzi.

---

<div align="center">

Fatto con ❤️ per i genitori italiani — nato da [CompitAPP](https://github.com/elbarto8383/CompitAPP) di [@elbarto8383](https://github.com/elbarto8383)

</div>
