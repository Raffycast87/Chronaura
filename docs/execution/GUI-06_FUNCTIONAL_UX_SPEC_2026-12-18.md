# GUI-06 — Specifica funzionale e UX consolidata

**Data:** 18 dicembre 2026  
**Stato:** SPECIFICA BASELINE — pronta per review e tracciamento; non equivale a implementazione o qualifica runtime.  
**Autorità:** subordinata al `MASTER_EXECUTION_LEDGER.md`; integra, non sostituisce, l'audit `GUI-06_WORKFLOW_AUDIT_2026-12-17.md` e la review `GUI-06_CONTRACT_QA_REVIEW_2026-12-17.md`.

## 1. Scopo e decisione architetturale

ChronAura deve presentare un solo prodotto e una sola GUI, organizzata nei quattro ambienti **Rack, Config, AudioLab, System**. Ogni ambiente ha una modalità **Base** e una modalità **Advanced**:

- **Base**: percorso guidato orientato al risultato, linguaggio non tecnico, poche decisioni e automazione delle scelte sicure sulla base di capability realmente rilevate.
- **Advanced**: accesso progressivo a tutti i controlli tecnici esistenti, ai parametri granulari e agli strumenti diagnostici.
- Il cambio Base/Advanced non deve perdere valori staged, selezioni, contesto o stato dirty.
- Non si crea una seconda GUI, non si duplica la navigazione e non si rimuove una capacità per semplificare la presentazione.

**Regola fondamentale:** la complessità deve essere gestita dal motore e dai servizi; l'interfaccia deve esporre all'utente solo le decisioni che gli competono. La semplificazione non può aggirare validazione, Safety Interlock, consenso per azioni live, apply esplicito, rollback o recovery.

## 2. Profili d'uso e risultati attesi

I profili sono intenti di configurazione, non prodotti o motori separati. Entrambi utilizzano lo stesso Engine, lo stesso modello di dispositivi e gli stessi quattro ambienti.

### 2.1 Audiofilo — intento Musica

**Risultato atteso:** riproduzione musicale coerente con sorgente, capacità dei dispositivi e configurazione selezionata, con controllo tecnico completo disponibile senza imporlo nel percorso Base.

- Rack Base: sorgente, dispositivo di uscita, profilo attivo, catena Input → DSP → Output, stato reale e prossimo passo.
- Config Base: proposta compatibile e riepilogo delle trasformazioni effettivamente abilitate; nessuna scelta di formato o filtro non supportata.
- Advanced: PCM/DSD/DoP, modalità di conversione, EQ, FIR/CAF, modulazione, ASRC, gain, dither, precisione e parametri presenti nei contratti.
- AudioLab: ascolto/test offline, misure e analyzer; distinguere sempre file-based Sandbox, telemetria runtime e dati non disponibili.
- System: stato dispositivi, Engine, CPU, scheduler, sicurezza e diagnostica.

**Accettazione:** l'utente può selezionare Musica, vedere una proposta supportata, comprenderne gli effetti, confermare l'eventuale apply richiesto e distinguere chiaramente configurazione proposta, staged, applicata e riproduzione effettiva.

### 2.2 Cinefilo — intento Film/TV

**Risultato atteso:** configurazione multicanale coerente con sorgente, topologia e capacità effettivamente disponibili; nessuna assegnazione o uscita inventata.

- Rack Base: sorgente Film/TV, inventario disponibile, layout compatibile, stato dei canali e riepilogo del percorso.
- Config Base: proposta automatica della topologia supportata, assegnazioni verificabili, gestione esplicita di downmix o capacità insufficienti.
- Advanced: channel mapper, matrici, decoder, assegnazioni, Patchbay, Room Stage, multi-DAC e parametri multicanale esposti dai contratti.
- AudioLab: strumenti offline e misure; nessuna calibrazione simulata presentata come misurazione acustica.
- System: capability hardware, stato dei device, clock/telemetria realmente esposti, diagnostica e recovery.

**Accettazione:** l'utente può ottenere una proposta di routing solo a partire da capability note; ogni canale non assegnabile è evidenziato; il sistema non dichiara pronto un percorso che non è stato validato e applicato.

### 2.3 Utente generalista

**Risultato atteso:** scegliere Musica o Film/TV, lasciare che ChronAura rilevi ciò che può rilevare, leggere una proposta comprensibile e confermare solo le azioni che hanno effetti reali.

**Accettazione:** il percorso Base non richiede conoscenze su sample format, matrici, filtri, bus o scheduler; se una scelta tecnica è indispensabile, viene spiegata in linguaggio semplice e accompagnata da una motivazione.

## 3. Modello comune degli stati

Gli stati seguenti non sono sinonimi e non possono essere compressi in un unico badge "Attivo":

1. **Rilevato** — dispositivo/capability restituito dall'inventario.
2. **Selezionato** — scelta utente corrente.
3. **Proposto** — configurazione suggerita, non ancora salvata.
4. **Staged** — configurazione salvata come modifica pendente.
5. **Validato** — controlli backend superati per quel payload e contesto.
6. **Applicato** — operazione di apply confermata dal servizio responsabile.
7. **Live/Running** — runtime conferma che il percorso è in esecuzione.
8. **Misurato** — valore proveniente da una misura/telemetria identificata.
9. **Simulato/Offline** — risultato isolato della Sandbox o di un job offline.
10. **Non disponibile/Sconosciuto** — dato o capacità non esposti; non sostituire con valori inventati.

Ogni indicatore visibile deve riportare lo stato semanticamente corretto. API raggiungibile non significa Engine online; selezione endpoint non significa device aperto/negoziato; staged non significa applicato; Room Stage non significa DSP multicanale live.

## 4. Specifica delle quattro workspace

### 4.1 Rack — ambiente operativo principale

**Base**
- Un solo punto d'ingresso per intent Musica e Film/TV.
- Sequenza leggibile Input → DSP → Output.
- Stato sorgente, dispositivo, profilo e Engine con provenienza dello stato.
- Proposta/risultato e un prossimo passo contestuale.
- Scelta Stereo/Multicanale mostrata solo quando applicabile e sostenuta dalle capability.
- Start/Stop solo quando il contratto e le condizioni di sicurezza lo consentono; mai confondere Sandbox e Engine reale.

**Advanced**
- Inventario I/O e dettagli endpoint.
- Patchbay fisica, routing ALSA e routing DSP Sandbox in sezioni distinte e nominate.
- Channel mapper, matrici, assegnazioni, Room Stage e multi-DAC quando supportati.
- Stato staged e diagnostica dei percorsi.

**Criteri:** una sola coppia globale di controlli Engine Start/Stop; nessun apply implicito; refresh inventario non cancella selezioni/staged; Patchbay avanzata resta dentro Rack e non diventa una workspace duplicata.

### 4.2 Config — configurazione e profili

**Base**
- Mostrare configurazione corrente, proposta e modifiche pendenti in modo distinto.
- Spiegare in termini d'ascolto l'effetto delle opzioni principali.
- Raggruppare le impostazioni per percorso applicabile; nascondere solo controlli non applicabili al percorso, non funzioni conservate.
- Riepilogo prima di apply e risultato successivo.

**Advanced**
- Tutti i campi DSP/PCM/DSD/DoP, filtri, EQ, FIR/CAF, modulazione, ASRC, gain, dither e precisione già previsti.
- Profili e Component Manager.
- Multicanale avanzato.
- CPU Scheduler resta nel contesto System Advanced, anche se mantiene i propri endpoint e ciclo di vita.

**Semantiche da preservare:** DSP staged/save, DSP/Engine config apply, CPU Scheduler validate/save/apply/rollback e controlli live `/control` sono operazioni diverse. Il fatto che condividano concetti o endpoint non autorizza a fonderle.

### 4.3 AudioLab — laboratorio, non percorso obbligatorio d'ascolto

**Base**
- Accesso semplice a monitor e strumenti essenziali disponibili.
- Etichetta esplicita Offline/Sandbox/Runtime per ogni attività.
- Risultati, stato job ed errori in linguaggio comprensibile.

**Advanced**
- Virtual DAC Lab, upload e registrazione sorgenti, job queue, render, validate, candidate, quarantine, provenance e strumenti di qualifica/promozione secondo i contratti.
- Analyzer, VU/scope, Phase 5, Sandbox WAV, Test Observer e campagne offline.
- Nessun candidato VDL viene promosso automaticamente nel runtime.

**Criteri:** un job offline non viene descritto come riproduzione realtime; un VU mostra metriche reali solo se ricevute; l'assenza di metriche è dichiarata; file e candidati mantengono provenienza e quarantena.

### 4.4 System — salute, hardware e controllo

**Base**
- Stato sintetico: pronto, attenzione, non disponibile o offline.
- Spiegazione del problema e dell'eventuale azione richiesta.
- Nessun parametro CPU o hardware specialistico obbligatorio.

**Advanced**
- Hardware Advisor, inventario/capability, CPU topology e Scheduler, runtime, safety, log, benchmark e diagnostica.
- Apply/Rollback dello Scheduler separati da DSP/Engine.
- Informazioni su clock, drift e latenza solo se realmente misurate o fornite dal backend con provenienza.

**Criteri:** un preflight non equivale a runtime; un benchmark non è una misura continua; nessun controllo privilegiante viene eseguito senza autorizzazione, broker e precondizioni.

## 5. Specifica funzionale multicanale

La topologia è capability-driven. I layout 2.1, 5.1, 7.1 o altri sono selezionabili solo se sorgente, decoder, matrice, endpoint e dispositivi dichiarano una combinazione compatibile. Layout non disponibili possono essere mostrati come non supportati, mai come pronti.

### MC-ROUTE — assegnazione e downmix
- Validare numero e identità dei canali, indici, dimensioni matrice e destinazioni.
- Supportare assegnazione 1:1 e modalità distribuite solo se le uscite reali sono dichiarate.
- Downmix verso destinazione inferiore solo con matrice/policy esplicita e validata.
- Capacità ignota o insufficiente produce un blocco leggibile e nessun Apply.
- Conservare la destinazione forzata scelta dall'utente dopo successo; su fallimento/annullamento non sovrascriverla con un default.

### MC-XOVER-01 — crossover per canale
**Definizione richiesta:** modello per canale con frequenza, pendenza, tipo di filtro, destinazione e stato di bypass; validazione dei range e delle combinazioni; riepilogo dei canali interessati.  
**Dipendenza:** backend/Engine deve esporre schema, capability e applicazione effettiva.  
**Stato:** needs-verification; la UI/Room Stage non dimostra l'elaborazione live.  
**Accettazione futura:** valori per canale persistiti, validati, applicati e letti indietro dal runtime; test per limiti, canali mancanti, rollback e bypass.

### MC-CAL-01 — calibrazione per canale
**Definizione richiesta:** distinguere misure acustiche, valori inseriti manualmente, PEQ e FIR calcolati offline e filtri effettivamente caricati. Conservare sorgente, data, canale, versione, sample rate e provenienza della misura.  
**Dipendenza:** percorso di acquisizione/microfono, formato misure, algoritmo, schema backend e applicazione runtime devono essere specificati prima di dichiarare la calibrazione operativa.  
**Stato:** needs-verification; non presumere un microfono o una misura acustica disponibile.  
**Accettazione futura:** calibrazione ripetibile, confronto prima/dopo con dati misurati, validazione dei filtri, rollback e conferma runtime per ogni canale.

### MC-BUS-01 — bus e topologie evolute
**Definizione richiesta:** modello esplicito di bus logici, mapping bus→endpoint, numero canali, formato, sample rate, clock domain e policy di sincronizzazione.  
**Dipendenza:** contratti Engine/HAL e limiti hardware.  
**Stato:** needs-verification; nessuna topologia avanzata viene promessa in base al solo disegno UI.  
**Accettazione futura:** schema dichiarativo, validazione completa, test di routing, assenza di collisioni e prova runtime con dispositivi supportati.

### MC-DRIFT-01 — clock, drift e latenza
**Definizione richiesta:** distinguere clock nominale, stima, misura, drift osservato e correzione ASRC; timestamp, unità, finestra, accuratezza e fonte devono essere visibili.  
**Dipendenza:** telemetria sincronizzata e algoritmo/runtime realmente esposti.  
**Stato:** needs-verification; Room Stage non è un misuratore.  
**Accettazione futura:** misura ripetibile multi-device, soglie documentate, gestione perdita sync, allarme, recovery e test di stabilità/endurance.

## 6. Profili, persistenza e ripristino

Un profilo deve contenere almeno: identificativo/versione, intento Musica/Film-TV, topologia, riferimenti ai device (non identificatori instabili senza risoluzione), configurazione DSP/MC, capability richieste, versione schema, provenienza e timestamp.

- Salvare, duplicare, rinominare, esportare/importare e ripristinare solo dove i contratti lo supportano.
- Prima di applicare un profilo, verificare compatibilità con hardware/capability correnti.
- Profilo incompatibile: mostrare differenze e proporre un adattamento; non modificare in silenzio.
- Un profilo non deve contenere segreti o credenziali.
- La selezione di un profilo non equivale ad Apply.
- Il rollback deve ripristinare l'ultima configurazione valida secondo il dominio interessato, non cancellare indistintamente tutti gli stati.

**Nota:** le operazioni non ancora supportate da API/backend sono requisiti da pianificare, non funzioni da simulare nella GUI.

## 7. Automazione, conferme e sicurezza

| Operazione | Comportamento Base | Regola |
|---|---|---|
| Rilevamento dispositivi/capability | Automatico e read-only | Riutilizzare snapshot; non inventare capacità |
| Proposta configurazione | Automatica | Solo combinazioni validate e compatibili |
| Scelta di fallback/downmix | Proporre e spiegare | Non applicare in silenzio una perdita di canali |
| Salvataggio staged | Può essere semplificato | Dichiarare che non è apply |
| Apply configurazione | Conferma riepilogata | Rispetta Engine fermo, broker e interlock |
| Controllo live | Esplicito e contestuale | Richiede ACK/runtime; Sandbox lo rifiuta |
| CPU Scheduler | Advanced/System | Validazione, broker, snapshot e rollback dedicati |
| Operazione privilegiata/componenti | Advanced | Token, allowlist, quarantine e autorizzazioni |
| Errore/recovery | Guidato | Non ripetere automaticamente azioni non idempotenti |

Non rimuovere conferme di sicurezza, interlock, validazioni, consenso live o rollback. Ridurre le conferme ripetitive solo se la stessa operazione, payload e precondizione sono già coperti da un contratto idempotente verificato.

## 8. Errori, indisponibilità e recovery

Ogni errore deve rispondere a quattro domande: **che cosa è successo; che cosa è rimasto invariato; che cosa può fare l'utente; se è sicuro riprovare**.

Classi minime:
- dispositivo assente/disconnesso;
- capability non dichiarata o insufficiente;
- formato/topologia incompatibile;
- validazione fallita;
- apply rifiutato o parzialmente fallito;
- Engine offline/improvvisamente terminato;
- timeout/fault API;
- perdita clock/sync (solo quando rilevata);
- storage/profilo non leggibile;
- Sandbox/job fallito.

Dopo errore: mantenere staged e selezioni quando sicuro, non dichiarare apply riuscito senza ACK, evitare retry automatico di azioni non idempotenti, offrire refresh/recovery controllato e registrare evidenza diagnostica.

## 9. Percorsi Base di riferimento

### F0 — primo avvio
1. Apri Rack e scegli Musica o Film/TV.
2. ChronAura legge health, capability e inventario dispositivi.
3. Mostra cosa è stato rilevato e cosa resta sconosciuto.
4. Propone il percorso compatibile più semplice.
5. L'utente verifica il riepilogo e conferma l'eventuale azione con effetti.
6. ChronAura mostra l'esito reale e il prossimo passo, oppure una spiegazione del blocco.

### F1 — Musica/Stereo
Intent Musica → sorgente/dispositivo rilevati → proposta profilo compatibile → riepilogo DSP e uscita → conferma/apply richiesto → stato runtime. I parametri tecnici restano in Advanced.

### F2 — Film-TV/Multicanale
Intent Film/TV → rilevamento sorgente e uscite → proposta topologia solo da capability note → riepilogo canali assegnati/non assegnati e downmix eventuale → validazione → conferma/apply → verifica runtime. Se capability insufficiente, fail-closed con alternativa spiegata.

### F3 — modifica configurazione
Modifica → dirty state → validazione → staged → riepilogo differenze → apply esplicito quando richiesto → conferma del servizio → eventuale rollback. Non confondere salvataggio staged con apply.

### F4 — AudioLab offline
Selezione strumento → input/file e parametri → job offline → stato/provenienza → risultato e report. Nessun effetto implicito sul profilo runtime.

### F5 — diagnostica/recovery
Problema rilevato → stato e fonte → impatto su audio/configurazione → azione sicura disponibile → conferma se necessaria → recovery → verifica del nuovo stato.

## 10. Matrice di accettazione GUI-06

GUI-06 non può essere chiusa con una sola review estetica. Per ogni controllo/funzione deve esistere una riga di tracciabilità:
`feature ID → workspace/pagina → Base/Advanced → DOM ID → handler → API/schema/payload → storage → stati → errori → test → evidenza`.

Gate minimi:
1. **Parità:** 100% delle funzioni esistenti mappate; nessuna funzione senza destinazione o motivazione.
2. **Contratti:** payload, endpoint, storage, validazioni, interlock e semantiche staged/apply/live invariati o modificati con decisione e test.
3. **Percorsi:** F0–F5, J1–J6 e scenari persona completati in browser con API mock controllate; mock chiaramente identificati.
4. **Usabilità:** misurare step, click, decisioni, ripetizioni, errori e recovery per utente generalista, audiofilo e cinefilo.
5. **Responsive:** desktop, tablet e touch; navigazione e controlli accessibili.
6. **Regressione:** test contratti, API, browser e storage per ogni famiglia ricollocata.
7. **Verità runtime:** nessun mock/Sandbox dichiarato Engine reale; nessuna misura dichiarata senza fonte.
8. **Review:** Contract Guardian verifica contratti/sicurezza; Operatore Simulato esegue i viaggi; Project Controller approva le eventuali rimozioni.
9. **Promozione:** solo dopo i gate si implementa il refactor runtime e si valuta il passaggio a release/merge.

## 11. Decisioni già fissate e punti ancora dipendenti da evidenza

**Decisioni fissate dalla specifica**
- Quattro workspace e un'unica GUI.
- Base guidata e Advanced progressiva.
- Intent Musica e Film/TV come ingresso principale.
- Capability-driven, fail-closed e nessuna telemetria inventata.
- Nessuna perdita di feature; nessuna automazione di apply live senza consenso.
- AudioLab separa esperimenti offline da runtime.
- Patchbay fisica, ALSA routing e DSP Sandbox routing restano distinti.
- DSP apply, Engine apply, CPU apply/rollback e live controls restano semanticamente distinti.

**Non decidibili senza contratti, implementazione o prove**
- Valori/range e algoritmi definitivi crossover e calibrazione.
- Topologie e numero massimo di bus/canali supportati per hardware.
- Precisione, accuratezza e frequenza di campionamento delle misure clock/drift/latenza.
- Supporto effettivo multi-clock/multi-DAC per ogni combinazione device.
- Formati e codec realmente negoziabili su ogni host.
- Export/import e migrazione profili dove API non sono ancora presenti.
- Qualunque misura acustica senza sorgente di misura e percorso di acquisizione verificati.

Questi elementi restano requisiti con stato `NEEDS-VERIFICATION` o `BACKEND-DEPENDENT`, non promesse di prodotto.

## 12. Stato del lavoro e prossime attività

- Questa consegna definisce la baseline funzionale/UX e i criteri di accettazione.
- Non modifica markup, CSS, JS, API, DSP o Engine di produzione.
- Non dichiara MC-XOVER-01, MC-CAL-01, MC-BUS-01 o MC-DRIFT-01 implementati.
- QA-OP-01 ha una CI automatizzata passata, ma resta aperta per browser journeys completi J1–J6 e review indipendente.
- La matrice puntuale audit resta da completare per ogni controllo dinamico VDL/MC e per la verifica di tutte le righe feature→handler→API→test.
- Prossimo gate GUI-06: completare la matrice esaustiva e la review; poi implementare incrementalmente Rack Base e i flussi Base senza cambiare contratti o eliminare funzioni.
