# GUI-06 — Review Contract Guardian e QA-OP-01
**Data:** 17 dicembre 2026  
**Perimetro:** review statica dei contratti e verifica di disponibilità dell'harness; nessuna esecuzione runtime/browser.  
**Baseline:** commit/file SHA correnti letti da `main`; vedi tabella sorgenti in fondo.

## 1. Esito sintetico

| Gate | Esito | Motivazione |
|---|---|---|
| Contract Guardian — review statica | **CON RISERVE / PARZIALMENTE TRACCIATO** | I principali contratti MC, CPU Scheduler, VDL e routing hanno fail-closed e domini separati; la matrice GUI non copre ancora tutte le sottoazioni/campi. È emersa una questione da chiarire sul comportamento One-Touch quando esiste una destinazione forzata. |
| QA-OP-01 — Operatore Simulato | **BLOCCATO** | Il profilo richiede `tests/operator_simulator_agent.py`, ma il percorso restituisce 404 sul branch `main`; il test statico `test_workspace_navigation_contract.py` lo legge direttamente. Senza il file non si può eseguire il run richiesto né considerare completa la suite. |
| Refactor GUI-06 | **NON AUTORIZZATO DAL GATE TECNICO** | Non iniziare spostamenti/rimozioni di controlli finché la matrice dinamica e il QA comportamentale non sono completati. Nessun sorgente operativo modificato in questa review. |

## 2. Contract Guardian — verifiche e invarianti

### 2.1 Multicanale — contratto Python
Sorgente `studio/multichannel.py`, funzione `validate_mc_block`:
- `channels` è richiesto, intero non-bool e limitato al range MC dichiarato (3..8); il valore 2 è esplicitamente rifiutato perché appartiene al motore stereo.
- `layout` deve appartenere agli enum consentiti e deve essere coerente con il numero di canali, salvo la topologia `matrix` con `output_channels` esplicito.
- `bass_management` e `downmix_stereo` richiedono 6 canali sorgente secondo il contratto attuale.
- `matrix_high` e `matrix_low` sono validate per dimensione rispetto a output e input; gli indici assegnazione sono validati.
- `sample_rate`, quando presente, è intero non-bool nel range 8000..192000; crossover deve restare sotto 0,45 × sample rate.
- `config_apply.py` chiama il validatore prima di persistere il blocco staged; un errore ritorna 400 prima della persistenza.

**Valutazione:** il frontend deve continuare a trattare il mapper come proposta/staging e non come prova di runtime. Il payload MC è additivo e il percorso stereo `mc=null` deve restare byte-identico, come già richiesto dai contratti.

### 2.2 One-Touch / Standard — punto da verificare prima di consolidare
In `channel_mapper.js:727+`, `oneTouchGo()`:
- ripristina `model.outputFormat` a `same` se l'utente aveva selezionato una destinazione forzata;
- sceglie un layout in base alla capacità dichiarata;
- prova assegnazione 1:1 e poi distribuita;
- dichiara che il runtime Engine non è applicato e richiede il salvataggio/apply successivo.

**Rischio UX/stato:** l'azione automatica modifica una preferenza di destinazione già selezionata prima di sapere se l'assegnazione riuscirà. Non è provato che sia un difetto, perché il reset può essere una scelta intenzionale del flusso One-Touch; tuttavia deve essere esplicitato nel riepilogo o deve essere preservato/ripristinato in caso di fallimento. QA-OP-01 deve testare almeno: destinazione forzata 2.1/2.2 già scelta → One-Touch → successo, rifiuto per capacità, annullamento/ritorno; confrontare modello prima/dopo. Nessuna correzione applicata.

### 2.3 Capacità e autoscan
- `runAutoscan()` riusa inventory e input stream, sceglie solo layout proposti dal piano e passa da `setFormat()`.
- `setFormat()` applica il gate sulla capacità fisica dichiarata quando conosciuta.
- `mcStagedBlock()` produce il blocco staged solo per formati/topologie ammesse; stereo restituisce `null`.
- Il backend esegue nuovamente la validazione del blocco MC prima della persistenza.
- `multichannelLightPlan()` si dichiara `mock-ui`, `active:false`; operazioni consentite/escluse sono policy di presentazione, non funzionalità runtime.

**Valutazione:** mantenere la doppia validazione UI/backend e le etichette di capacità dichiarata, predisposizione e runtime. Non presentare la policy light come DSP attivo.

### 2.4 Room Stage e funzioni per-canale
`room_stage.js` non effettua chiamate di rete. I controlli livello/ritardo modificano l'oggetto zona del mapper in memoria; il testo li qualifica come predisposizione. Crossover, PEQ/FIR per-canale e clock drift sono dichiarati `needs-verification`.

**Valutazione:** in GUI-06 queste funzioni devono rimanere visibili in Advanced solo con etichetta precisa “modello locale / non applicato” finché non esistono endpoint e readback Engine. Non devono essere contate come DSP per-canale operativo.

### 2.5 CPU Scheduler, Apply e routing
- `config_apply.py` rifiuta validate/apply/rollback CPU nel Sandbox; apply richiede configurazione valida e applicabile; le operazioni native usano helper dedicato.
- CPU Scheduler resta un ciclo distinto da DSP staged/apply e dai controlli live.
- Patchbay fisica, endpoint ALSA e routing DSP Sandbox hanno controller/route e semantiche distinte.
- `studio.js` blocca Start/Stop Engine e controlli live quando `simulationInfo.enabled`; il Sandbox non deve essere promosso a runtime reale.

**Valutazione:** confermata la decisione di non unificare le azioni sotto un generico “Apply”. La GUI può semplificare l'accesso, non i contratti.

### 2.6 Virtual DAC Lab
Il controller VDL:
- accetta upload con nome/estensione allowlist, base64 validato e limite 10 MB;
- rifiuta collisioni di nome nella inbox;
- invia i job al servizio offline e traduce input invalidi in 400 e worker busy/condizioni runtime in 409;
- espone job, log, render, export, candidates e sources distinti.

**Valutazione:** la nuova GUI deve preservare quarantena, job lifecycle, cancellazione, log, render/export e provenance; non ridurre il VDL a un semplice pulsante “genera filtro”. La matrice puntuale dei singoli form e payload resta da completare.

## 3. QA-OP-01 — blocker concreto dell'harness

Il profilo `.clinerules/07-operatore-simulato.md` indica come harness `tests/operator_simulator_agent.py`. Ho verificato il percorso sul branch `main`: GitHub restituisce 404. Anche `studio/tests/test_workspace_navigation_contract.py` lo apre con `Path(... / "tests" / "operator_simulator_agent.py").read_text()` e lo usa per verificare U14–U18 e i viaggi J1–J6.

Conseguenze:
1. Il run QA-OP-01 non è eseguibile dal repository così come risulta esposto ora.
2. La suite `test_workspace_navigation_contract.py` è destinata a fallire quando raggiunge il primo test che legge il file assente (FileNotFoundError), anche se i contratti precedenti passano.
3. I precedenti report QA citati nel Ledger non sostituiscono il file harness mancante né un run sul commit corrente.

**Azione bloccante:** recuperare il simulatore dalla cronologia/backup attendibile o ricostruirlo con una nuova revisione tracciata, mantenendo gli ID U14–U29 e J1–J6 già referenziati. Prima di dichiarare PASS: controllare che tutti i riferimenti del test puntino a un harness esistente; eseguire AST/py_compile; eseguire i test statici; poi run Playwright/Chrome con API mockate in `ENV_SANDBOX_VIRTUAL`, doppia persona audiofilo/cinefilo e persona comune. Non eseguire ALSA, Engine reale, hardware o VM42.

## 4. Piano QA da eseguire dopo ripristino harness

| ID scenario | Persona | Caso | Risultato osservabile richiesto |
|---|---|---|---|
| J1 | cinephile | Film/TV, singola uscita HDMI multicanale dichiarata | Layout proposto entro capacità; binding e staged distinti da runtime. |
| J2 | cinephile | Più DAC stereo dichiarati | Distribuzione solo su device/canali dichiarati; slot non duplicati. |
| J3 | cinephile | Capacità insufficiente o ignota | Rifiuto comprensibile; nessun layout inventato; accesso Advanced. |
| J4 | cinephile | Destinazione forzata 2.1/2.2 | Matrice e output channels coerenti; nessuna perdita silenziosa della scelta. |
| J5 | audiophile | Musica/Stereo, DSP preset e live controls | Scena MC nascosta; percorso stereo invariato; Sandbox non invia controlli reali. |
| J6 | common | errore API, refresh, cambio device, reload e recovery | Messaggio comprensibile; staged/dirty e selezioni non perse. |
| U-ONE-TOUCH | cinephile | Destinazione forzata già scelta prima di One-Touch | Confermare comportamento del reset `outputFormat='same'` su successo/fallimento/annullamento. |
| U-APPLY | common | staged, DSP apply, Engine apply, CPU apply/rollback | L'utente distingue cosa è salvato, applicato, live e simulato. |
| U-VDL | audiophile | generazione, errore worker, cancel, quarantena, export | Ogni job mantiene stato, provenienza e separazione offline. |

Misurare step/click, scelte ripetute, errori, recuperi, comprensione dello stato e perdita di dati. PASS solo con esito UI + stato mock verificato.

## 5. Sorgenti e revisioni esaminate

| File | SHA |
|---|---|
| `studio/assets/js/channel_mapper.js` | `749fffae52930b06f28676bdde155babeb5c3353` |
| `studio/assets/js/multichannel/room_stage.js` | `559a4e84f658ab630992046610f831d86e27b226` |
| `studio/multichannel.py` | `692f92f85d24b048fdd5b565159450202525d52b` |
| `studio/controllers/config_apply.py` | `ed53e216c1fdb1ee426f10f710b7526a3b138d3d` |
| `studio/controllers/virtual_dac_lab.py` | letto da main; controller API offline |
| `studio/server.py` | `f81bec960f277b4a88a645cf28c08564531a3777` |
| `studio/tests/test_workspace_navigation_contract.py` | `1ba55d6fffaf3f111bc0b645cbc8f5808a462c55` |
| `.clinerules/05-contract-guardian.md` | `a4b282cdb66365d147a6b3a0ff754e3ae211bd4f` |
| `.clinerules/07-operatore-simulato.md` | `76a2c6a2eaaefd14810745c7f2e02d49f84bdc22` |

**Limite:** review statica da sorgenti GitHub; nessun comando pytest, py_compile, Node, browser o API è stato eseguito in questo ambiente. Non è un certificato di sicurezza né un PASS di integrazione.
