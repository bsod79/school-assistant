# Changelog — School Assistant

## 1.2.0

- **Le verifiche sono un tipo a sé**, separato da compiti e promemoria. Né ClasseViva né Argo le segnalano: si riconoscono dal testo dell'annotazione o del promemoria; un provider che le riceve dal registro le passa direttamente. Le voci di tipo compiti restano compiti, le altre annotazioni restano promemoria.
- **Nuovo sensore «Prossima verifica»** (data, con materia, testo, giorni mancanti e le prossime 10) e **nuovo evento** `school_assistant_nuova_verifica`, selezionabile nel blueprint «Notifica novità».
- **Card**: nuova vista `verifiche`; nel riepilogo le verifiche dei prossimi 7 giorni hanno una sezione propria.
- **Materia dal docente**: quando il registro non indica la materia di una verifica o di un promemoria (ClasseViva per le annotazioni), la si ricava dalle lezioni del docente, se insegna una sola materia.
- Il servizio `riepilogo` restituisce verifiche e promemoria in liste separate (`verifiche`, `promemoria`).
- Le verifiche salvate dalla 1.1 come promemoria vengono convertite al primo avvio, senza notifiche doppie.

## 1.1.0

- **Verifiche riconosciute.** I docenti scrivono verifiche e interrogazioni come annotazione in agenda (ClasseViva) o come promemoria (Argo), non come compiti: finivano solo nel calendario e i sensori dei compiti segnavano 0. Ora School Assistant riconosce dal testo verifiche, compiti in classe, interrogazioni, prove e test (🎯) e li conta nei sensori dei compiti, con il nuovo attributo `verifiche`. Il calendario e la card (riepilogo, compiti, famiglia) li mostrano con la materia.
- **Promemoria nella mail.** Il servizio `school_assistant.riepilogo` e l'attributo `testo` dei sensori includono verifiche e promemoria del periodo, dopo i compiti. `numero` conta anche questi, così la mail «solo con compiti» parte anche quando domani c'è solo una verifica.
- **Diagnostica**: dalla pagina dell'integrazione ⋮ → *Scarica diagnostica* produce un file con conteggi, compiti e promemoria delle prossime due settimane, errori e un riassunto dell'ultima risposta del registro (per ClasseViva le voci dell'agenda con il loro codice). Credenziali e nomi oscurati.
- **Log di debug** con cosa risponde il registro e come viene classificato (⋮ → *Abilita registrazione di debug*).

## 1.0.0

Prima versione di School Assistant, integrazione di Home Assistant (installabile da HACS) nata dall'add-on [CompitAPP](https://github.com/elbarto8383/CompitAPP) di @elbarto8383.

- **Due registri**: Argo DidUP Famiglia e **ClasseViva (Spaggiari)**, con un'architettura a provider per aggiungerne altri.
- **Più figli per account**: i figli collegati all'account genitore vengono trovati automaticamente; ognuno è un dispositivo con le sue entità. Si possono aggiungere più account, anche di registri diversi.
- **Configurazione dall'interfaccia**, opzioni modificabili e nuova richiesta della password quando il registro la rifiuta.
- **Entità native**: calendario e lista di cose da fare dei compiti (spuntabili), sensori di compiti, media, ultimo voto, assenze, comunicazioni e note.
- **Card per le dashboard** `custom:school-assistant-card`: riepilogo, compiti, andamento voti, orario, comunicazioni, assenze, argomenti delle lezioni e vista famiglia. Tema chiaro e scuro.
- **Mail dei compiti**: servizio `school_assistant.riepilogo` con testo e HTML pronti e blueprint per l'invio serale.
- **Eventi** per ogni novità (compiti, voti, assenze, note, comunicazioni, promemoria) e blueprint per le notifiche.
- **Argo, API del portale web «Famiglia»**: dal 17 novembre 2026 l'indirizzo dell'app DiDUP (`/appfamiglia/api/rest/`) risponde 503 a chi non è l'app ufficiale. School Assistant usa `didattica.portaleargo.it/famiglia/api/` con le intestazioni del portale; l'indirizzo dell'app resta come ultima possibilità. Un 503 passeggero viene riprovato una volta e dopo un login non riuscito si aspettano 5 minuti prima di riprovare.
- **Argo, pagina intermedia del login**: da fine ottobre 2026, dopo le credenziali, Argo mostra «Accesso completato… Continua» invece del reindirizzamento; il login la segue.
- Corretti i difetti dell'add-on CompitAPP: compiti con testo lungo notificati di nuovo a ogni aggiornamento, circolari non mostrate al secondo figlio della stessa scuola, voti come «7+» o «6½» esclusi dalle medie.
- Con Argo il primo aggiornamento legge l'intero anno scolastico, poi solo le variazioni (comprese le cancellazioni).
