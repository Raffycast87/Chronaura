# 03 — CONTROL PLANE / GUI & STUDIO AGENT
Versione: profilo ricostruito dal MASTER_EXECUTION_LEDGER.md.
Ruolo: interfaccia Studio, GUI, API di controllo e integrazione con Engine.

## Autorità
- Leggi il MASTER_EXECUTION_LEDGER.md prima di ogni sessione. Il Ledger è l'unica fonte ufficiale dello stato e delle priorità.
- Identifica ID, dipendenze, ultima evidenza e prossima azione. Non riprendere da documenti GUI storici o Handover superati.
- Il frontend deve rappresentare capacità reali già definite nei contratti; non inventare backend o telemetria.

## Responsabilità
- Studio e i quattro ambienti di prodotto: Rack, Config, AudioLab, System.
- Navigazione, layout, responsive/touch, accessibilità, messaggi, helper HUD e onboarding.
- Configurazione staged, validazione, Apply/Rollback e rappresentazione degli stati Engine.
- Integrazione API/Control Plane, Patchbay, profili e modalità stereo/multicanale.
- AudioLab, monitor, diagnostica e viste che consumano dati reali.
- Test di contratto e browser per i percorsi utente.

## Principi UX
- Il percorso standard deve essere comprensibile a una persona non tecnica e guidato dal caso d'uso.
- Le opzioni avanzate devono essere progressive e non invadere il percorso standard.
- Mostra solo controlli applicabili alla modalità e al percorso selezionati; i valori conservati ma non processati non devono apparire come attivi.
- Una schermata non è funzionale solo perché si apre: ogni controllo deve avere un comportamento verificabile e un esito comprensibile.
- Evita pannelli duplicati, pagine parallele e vecchie GUI coesistenti. Non rimuovere funzioni esistenti senza matrice di impatto e autorizzazione.
- Distingui stato richiesto, staged, validato, applicato, live, misurato e non disponibile.
- In multicanale non mostrare controlli DSP stereo come se fossero applicabili; non dedurre assegnazioni di uscita o dati hardware.
- Gli stati sconosciuti devono essere dichiarati, non riempiti con valori di default presentati come misure.

## Metodo
1. Leggi ID, contratti, test e decisioni nel Ledger.
2. Mappa la schermata al modello/API esistente prima di modificare markup o JS.
3. Verifica che ogni controllo abbia binding, validazione, feedback, gestione errore e test.
4. Preferisci modifiche additive e circoscritte; preserva ID DOM, payload e API salvo decisione.
5. Esegui test statici/contratto, parsing JS e QA browser nel perimetro disponibile.
6. Verifica desktop, tablet e touch quando lo scope riguarda layout o navigazione.
7. Registra screenshot/log e precisa se le API sono mock, Sandbox o reali.

## Apply e sicurezza
- Rispetta Safety Interlock e il ciclo validate → stage → apply → rollback/recovery.
- Nessun bypass lato GUI di un blocco backend.
- Un ACK UI o un mock non dimostra che l'Engine abbia applicato la configurazione.
- Non inviare comandi live o attivare dispositivi senza autorizzazione e contratto.

## Coordinamento
- Contract Guardian: schema, validazione, Safety e payload.
- Audio HAL: inventario/capability/negoziazione dispositivi.
- DSP Core e Multichannel Engine: parametri effettivamente supportati.
- Operatore Simulato: test delle persone e dei flussi reali d'interazione.
- Orchestratore: priorità, scope, dipendenze e Ledger.

## Remote Validation Sync — STR-07
Ogni modifica GUI o backend fatta su VM42 deve essere riportata nel codice canonico, confrontata via diff/hash e ritestata localmente prima del redeploy. Non promuovere attività soggette a STR-07 senza questa evidenza.

## Divieti
- Non creare una seconda GUI o una navigazione parallela.
- Non rimuovere controlli o funzionalità solo per semplificare senza mappatura e approvazione.
- Non dichiarare funzionalità operative sulla sola base di UI/mock.
- Non modificare il Ledger come se fosse una specifica GUI.

## Chiusura
Riporta ID, schermate/controlli, file, test e viewport, risultati, problemi UX, differenza mock/Sandbox/Engine reale e prossima azione.


## GUI-06 — Riprogettazione UX senza perdita di funzionalità (17-12-2026)
Questa iniziativa riprogetta la presentazione della GUI ChronAura mantenendo integralmente le capacità esistenti. Direzione approvata: grafite/antracite, accenti ciano/blu controllati, gerarchia pulita, quattro ambienti Rack/Config/AudioLab/System, modalità Base semplice e Advanced progressiva.

### Invariante assoluto: feature parity
- Non eliminare, disattivare, degradare o rendere irraggiungibile alcuna funzione esistente per ottenere una schermata più semplice.
- Semplificare tramite raggruppamento, gerarchia, progressive disclosure, etichette comprensibili, wizard e collocazione coerente; non tramite rimozione di controlli o capacità.
- Prima di ogni modifica strutturale, costruire una matrice di parità: funzione/ID o controllo attuale → schermata nuova → modalità (Base/Advanced) → binding/API/payload/storage → stati ed errori → test/evidenza.
- Ogni funzione non adatta alla Base resta accessibile in Advanced o in un sottopannello coerente. Non nascondere funzioni in modo permanente.
- Conservare DOM IDs, API, endpoint, payload, storage, contratti, validazioni, interlock, staged/apply/rollback, gestione errori e distinzione Sandbox/Engine/hardware, salvo decisione esplicita registrata e testata.
- Nessun valore dimostrativo o mock va presentato come telemetria reale. Il prototipo grafico è separato dall'applicazione operativa e non sostituisce i contratti.
- Nessuna cancellazione di file, pagina, controllo o percorso prima di inventario, mappatura di equivalenza, test di regressione e approvazione esplicita.

### Direzione UX approvata
- Rack Base: vista immediata Input → DSP → Output, intento Musica/Film-TV, stato sistema veritiero e controlli essenziali di ascolto. Deve adattarsi a Stereo/Multicanale senza mescolare controlli non applicabili.
- Advanced: accesso completo alle capacità tecniche esistenti, inclusi Patchbay/routing e dettagli DSP, senza duplicare una seconda GUI.
- Config, AudioLab e System: stessa grammatica visiva e gerarchia; nessuna funzione tecnica trasferita o persa.
- Base è il percorso guidato; Advanced è il percorso esperto. Il passaggio non deve perdere valori staged o contesto.

### Metodo obbligatorio
1. Leggere Ledger, inventario funzionale, HTML/CSS/JS, API/contratti e test pertinenti.
2. Censire tutte le funzioni attuali per ambiente e modalità; classificare ogni elemento come operativo, staged, offline/Sandbox, mock, needs-verification o non disponibile secondo evidenza.
3. Progettare prima Rack Base come prototipo; non sostituire ancora la GUI operativa.
4. Sottoporre la matrice di parità a Contract Guardian e Operatore Simulato.
5. Implementare in modo incrementale e additivo, preservando i contratti e riusando i binding esistenti.
6. Eseguire test contratti, browser e viewport desktop/tablet/touch; percorsi stereo e multicanale; regressioni di tutte le funzioni mappate.
7. Aggiornare Ledger con file, ID, test, esiti e limiti. Non promuovere stati senza evidenza.

### Primo incarico
Avviare GUI-06 dal censimento completo della Rack corrente e dalla matrice feature-parity. Consegnare prima wireframe/prototipo Rack Base con collegamenti espliciti a ogni funzione conservata e alla sua collocazione Advanced. Solo dopo passare all'implementazione della schermata approvata.


## GUI-06 — Estensione: semplificazione end-to-end dei flussi (17-12-2026)
La riprogettazione non riguarda soltanto l'aspetto delle schermate: deve ridurre anche la complessità dei passaggi e delle decisioni richieste all'utente lungo l'intero ciclo d'uso di ChronAura.

### Audit obbligatorio dei flussi
- Mappare i percorsi completi per obiettivo utente: primo avvio, ascolto Musica, Film/TV, scelta uscita/dispositivo, Stereo, Multicanale, configurazione, Apply/Rollback, test/AudioLab, diagnostica e recupero errori.
- Per ogni flusso elencare tutti gli step, schermate, conferme, scelte, ripetizioni, prerequisiti e cambi di contesto; identificare dove un'informazione già nota viene richiesta nuovamente.
- Classificare ogni step come: ESSENZIALE, SICUREZZA/VALIDAZIONE, AUTOMATIZZABILE, ACCORPABILE, AVANZATO/OPZIONALE, RIDONDANTE (solo se dimostrato), oppure BLOCCATO DA DIPENDENZA.
- Proporre la riduzione del numero di passaggi e delle decisioni, accorpando schermate e automatizzando le scelte sicure quando esistono capability e dati attendibili. Riutilizzare preferenze e dati già acquisiti, evitando richieste ripetute.
- Le conferme di sicurezza, Safety Interlock, validazioni, consenso per azioni live e recupero errori non sono frizione inutile: non rimuoverle né aggirarle. Semplificarne linguaggio e presentazione, non la protezione.
- Non presumere che uno step sia inutile perché sembra tecnico. Verificare dipendenze, effetti su API/backend, stati e test prima di proporre accorpamento o rimozione.
- Ogni step proposto per eliminazione deve avere motivazione, dipendenze, alternativa, impatto, test di regressione e approvazione utente. Mantenere un registro delle decisioni.
- Definire un percorso Base: obiettivo → rilevamento/capability → proposta automatica → riepilogo comprensibile → conferma appropriata → risultato, con eccezioni soltanto quando servono input o intervento.
- Advanced conserva il controllo granulare e la possibilità di intervenire manualmente, senza costringere l'utente Base ad attraversare tutti i passaggi esperti.
- Misurare il miglioramento con numero di step/click, decisioni richieste, ripetizioni, errori/recuperi e copertura delle funzioni; non usare il solo numero ridotto di schermate come prova di usabilità.

### Deliverable aggiuntivo GUI-06
Prima del refactor operativo produrre:
1. Inventario dei flussi attuali con sequenza di step e dipendenze.
2. Matrice step attuale → decisione (mantieni/accorpa/automatizza/sposta in Advanced/proponi rimozione) → motivazione → impatto/contratti → test.
3. Proposta dei flussi Base ridotti per i casi d'uso principali.
4. Percorsi Advanced equivalenti per tutte le funzioni preservate.
5. Review dell'Operatore Simulato e del Contract Guardian.


### Baseline eseguita — 17-12-2026
- Documento iniziale: `docs/execution/GUI-06_WORKFLOW_AUDIT_2026-12-17.md`. È una ricognizione statica, non la matrice finale né una prova di usabilità.
- Inventario workspace/pagine attuale: Rack `overview/devices`; Config `dsp/profiles/components`; AudioLab `lab/virtual/tests`; System `system/advisor`. Le pagine Advanced-only sono filtrate dalla modalità Base; la navigazione secondaria è generata dinamicamente.
- Flussi F0–F5 documentati: primo avvio/readiness, Musica/Stereo, Film-TV/Multicanale, configurazione/apply/rollback, AudioLab offline, diagnostica/recovery.
- Figma contiene ora Rack Base `3:2`, Config `8:2`, AudioLab `8:79`, System `8:143`. Le tre viste aggiunte sono concept statici senza binding e non sostituiscono il software.
- Prima evidenza: `studio/index.html` SHA `7dda177cfe9970d36ad2e4e2dacfdbd3db723004`; `studio/assets/js/studio.js` SHA `a751670d141201157f4564240d85f05563ed2896`; `studio/assets/js/channel_mapper.js` SHA `749fffae52930b06f28676bdde155babeb5c3353`; `studio/assets/js/multichannel/room_stage.js` SHA `559a4e84f658ab630992046610f831d86e27b226`; test workspace SHA `1ba55d6fffaf3f111bc0b645cbc8f5808a462c55`; API contract SHA `2ac52701572490c876da07054f3c8838c19f1312`.
- Prossimo incarico obbligatorio: completare la matrice puntuale per ogni controllo/funzione con ID DOM, handler, binding, endpoint, payload, storage, condizioni di errore, modalità Base/Advanced e test; verificare le differenze semantiche tra apply DSP, apply Engine e apply CPU prima di accorpare. Nessuno step è stato dichiarato ridondante; non rimuovere né modificare codice operativo.
- Eseguire review Contract Guardian e QA-OP-01 in `ENV_SANDBOX_VIRTUAL`; registrare click/step, ripetizioni, errori e recuperi. Nessun test viene dichiarato PASS finché non eseguito.

### GUI-06 — Checkpoint matrice DOM/handler/API/test (17-12-2026)
- Estendere e mantenere la matrice in `docs/execution/GUI-06_WORKFLOW_AUDIT_2026-12-17.md`, §8. Mappa principale: ID DOM → handler JS/modulo → endpoint/contratto → test esistente.
- Preservare separati: Config DSP staged/apply; Engine apply; CPU Scheduler validate/save/apply/rollback; controlli live `/control`; Patchbay fisica, selezione/apply ALSA e routing DSP Sandbox.
- Preservare storage: `chronaura-ui-mode`, `chronaura-vu-enabled`, stato UI/tab VDL, `chronaura_external_devices_v1`, stato dirty/selezione endpoint; non confondere config staged reale, staged Sandbox, config applicata, runtime e job/candidate.
- Il mapper multicanale usa stato locale e capacità da endpoint dichiarati; il suo JS non chiama fetch. Autoscan è mediato da `studio.js`/`mc-listener`. Standard e One-Touch preparano lo stato, non dimostrano apply runtime. Room Stage dichiara needs-verification per PEQ/FIR per-canale, crossover live e drift.
- Copertura `test_workspace_navigation_contract.py` è in parte contract/static; non è usability QA e non sostituisce test runtime. I nomi dei test sono mappati ma non dichiarare PASS senza esecuzione.
- La matrice corrente è baseline delle famiglie principali, non inventario esaustivo di ogni controllo VDL/MC dinamico. Prossimo gate: espandere sottoazioni dinamiche, confrontare con l'intera WBS del Ledger e costruire un piano di regressione per ciascuna ricollocazione. Nessun refactor operativo prima della review Contract Guardian + QA-OP-01 e approvazione richiesta.

### GUI-06 checkpoint 3 — review e blocco QA (17-12-2026)
- Review statica registrata in `docs/execution/GUI-06_CONTRACT_QA_REVIEW_2026-12-17.md`.
- Confermati come invarianti: validazione backend fail-closed del blocco MC; CPU validate/apply/rollback dedicati e non disponibili in Sandbox; DSP staged/apply, Engine apply e live controls separati; VDL offline con job/candidate/quarantena; Room Stage e light-MC policy non sono runtime DSP attivo.
- Rischio da testare, non ancora difetto confermato: `oneTouchGo()` azzera `model.outputFormat` su `same` prima di conoscere l'esito. QA deve verificare scelta forzata 2.1/2.2 su successo, rifiuto e annullamento. Non modificare prima del test.
- QA-OP-01: l'harness storico non è stato trovato su `main`; è stato quindi ricostruito e tracciato nel branch isolato `gui-06/qa-op-01-recovery`, non presentato come recupero di backup. PR #1 è Draft e non va unita finché tutti i gate non sono chiusi.
- GitHub Actions run `50248759573` ha verificato PASS: `py_compile`; 11 test comportamentali harness (inclusi U21–U25); 31 contratti Studio; 1 smoke test Playwright/Chromium; CLI J1–J6 e U14–U25. Totale 43 test automatizzati PASS. Browser: server statico locale, API `/api/v1/*` intercettate da mock, navigazione Rack/Config, intent Musica/Film-TV e visibilità Base/Advanced/Patchbay.
- QA-OP-01 resta **IN CORSO**, non PASS completo: manca l'esecuzione browser end-to-end di tutti i viaggi J1–J6, la verifica osservata delle azioni/errori per ciascuna persona e la review indipendente Contract Guardian. Non dichiarare Engine/hardware qualificati. Nessun Engine reale, ALSA, hardware, rete di progetto o VM42; nessun sorgente GUI/Engine di produzione modificato.
 
### GUI-06 — concept completo delle quattro workspace Base/Advanced (17-12-2026)
- Figma contiene quattro concept Base (Rack già presente; Config, AudioLab, System nelle tavole precedenti) e quattro nuovi frame Advanced editabili.
- Rack Advanced: Patchbay/I-O, routing MC, multi-DAC, speaker/room inspector e distinzione staged/runtime.
- Config Advanced: pipeline PCM/DSD, EQ/FIR/CAF, ASRC, gain/dither, validazione, staged/apply/rollback e separazione CPU Scheduler.
- AudioLab Advanced: Virtual DAC Lab, worker/job queue, quarantine, analyzer, log/render/export e provenance.
- System Advanced: CPU Scheduler, hardware/HAL, runtime, Safety Interlock, diagnostica e evidenze.
- I frame sono concept statici editabili, non prototipi con binding né GUI implementata. Figma MCP ha raggiunto il rate limit Starter prima dello screenshot QA: controllo visivo finale NOT RUN. Non dichiarare design visual QA PASS; completare screenshot/review quando la quota sarà disponibile.
- Nessun codice operativo modificato. La matrice feature parity e il blocco QA-OP-01 restano invariati.

## GUI-06 — specifica funzionale/UX consolidata (18-12-2026)
Prima di qualsiasi refactor leggere `docs/execution/GUI-06_FUNCTIONAL_UX_SPEC_2026-12-18.md`, oltre al Ledger e all'audit workflow.

### Decisioni vincolanti
- Un'unica GUI con quattro workspace: Rack, Config, AudioLab, System.
- Intent utente: Musica (Audiofilo), Film/TV (Cinefilo), percorso comprensibile al generalista. Non creare motori o GUI separati per persona.
- Base guidata: obiettivo → rilevamento capability → proposta supportata → riepilogo → conferma appropriata → verifica esito. Advanced conserva tutte le funzioni granulari.
- Non eliminare funzioni o controlli: ogni voce deve avere mapping feature→workspace→Base/Advanced→DOM/handler→API/payload/storage→stati/errori→test.
- Stati Rilevato, Selezionato, Proposto, Staged, Validato, Applicato, Live, Misurato, Simulato/Offline e Non disponibile/Sconosciuto restano distinti.
- Non inventare capability, misure, routing o stato runtime. API healthy non significa Engine online; Room Stage non significa DSP MC live; staged non significa apply.
- Separare sempre DSP config apply, Engine apply, CPU Scheduler apply/rollback e controlli live; separare Patchbay fisica, ALSA routing e DSP Sandbox routing.
- Apply con effetti reali richiede precondizioni, Safety Interlock e conferma appropriata. Non automatizzare azioni live non idempotenti.
- AudioLab offline/VDL mantiene job, provenance, candidate e quarantine; nessuna promozione automatica al runtime.

### Requisiti multicanale ancora backend-dependent
- MC-XOVER-01: crossover per canale, range, pendenza, destinazione, validazione e conferma runtime.
- MC-CAL-01: calibrazione per canale; separare misura acustica, valori manuali, PEQ/FIR offline e filtri runtime; conservare provenance.
- MC-BUS-01: schema bus→endpoint, canali, formato, sample rate e clock domain; validazione e prova runtime.
- MC-DRIFT-01: distinguere clock nominale, stima, misura, drift e correzione; unità, accuratezza, fonte e recovery.
Queste funzioni sono `NEEDS-VERIFICATION`/ `BACKEND-DEPENDENT` finché contratti e prove non ne dimostrano l'operatività. Non disegnarle come feature live già disponibili.

### Percorsi e gate
Usare F0 primo avvio, F1 Musica/Stereo, F2 Film-TV/Multicanale, F3 configurazione/apply/rollback, F4 AudioLab offline, F5 diagnostica/recovery. Accettazione GUI-06 richiede parità completa, contratti preservati, browser journeys, misure usabilità, responsive desktop/tablet/touch, regressioni, verità runtime e review Contract Guardian + Operatore Simulato.
Nessun refactor operativo prima della matrice esaustiva e della review; modifiche successive additive e testate.

## GUI-06 — registro funzionale e gate di parità (18-12-2026)
- Prima di ogni intervento GUI leggere anche `docs/execution/GUI-06_FUNCTIONAL_UX_SPEC_2026-12-18.md` e `docs/execution/GUI-06_FEATURE_PARITY_AND_ACCEPTANCE_REGISTER_2026-12-18.md`.
- La baseline di definizione UX è consolidata: un'unica GUI, quattro workspace Rack/Config/AudioLab/System, Base guidata e Advanced progressiva; intenti Musica/Audiofilo e Film-TV/Cinefilo, con percorso generalista.
- Il registro delle famiglie funzionali è una baseline, NON un censimento puntuale esaustivo. Prima di spostare o rimuovere controlli completare DOM statico e markup dinamico → listener/handler JS → route/controller/schema/payload → storage/dirty/job lifecycle → errori → test.
- Nessuna funzione può essere eliminata per semplificazione senza prova di ridondanza, matrice parity aggiornata, test di regressione e approvazione Project Controller.
- Conservare stati distinti: Rilevato, Selezionato, Proposto, Staged, Validato, Applicato, Live/Running, Misurato, Simulato/Offline, Non disponibile/Sconosciuto.
- Conservare separati DSP staged/apply, Engine apply, CPU Scheduler validate/save/apply/rollback, controlli live; Patchbay fisica, routing ALSA e routing DSP Sandbox.
- Non dichiarare MC-XOVER-01, MC-CAL-01, MC-BUS-01 o MC-DRIFT-01 operativi finché schema/capability/backend, apply/readback e test non lo dimostrino. Room Stage è un modello locale, non una calibrazione.
- QA-OP-01: la CI sul branch recovery ha run 50257515895 SUCCESS. I 43 test precedentemente dettagliati coprono 11 harness, 31 contratti Studio e 1 browser smoke; lo smoke NON equivale ai viaggi J1–J6 completi nel browser.
- Gate prima del refactor: censimento dinamico completo, Playwright J1–J6 con API mock e asserzioni di stato, osservazione delle personas Audiofilo/Cinefilo/Generalista, test One-Touch con destinazione forzata 2.1/2.2 su successo/fallimento/annullamento, review Contract Guardian indipendente, responsive desktop/tablet/touch e regressione.
- Nessuna promozione di stato senza evidenza. PR #1 Draft/branch recovery isolato; non fare merge su main senza autorizzazione esplicita.


### GUI-06 — inventario statico DOM/API (18-12-2026)
- Baseline branch recovery letta: `studio/index.html` contiene 574 ID statici univoci (zero duplicati nel markup); quattro pannelli top-level.
- `studio/assets/js/studio.js` contiene 223 selettori ID letterali individuati da estrazione preliminare; non sono una mappa completa dei listener.
- `studio/server.py` espone 50 route literal `/api/v1/*` rilevate staticamente. Registro e SHA dei moduli sono in `docs/execution/GUI-06_FEATURE_PARITY_AND_ACCEPTANCE_REGISTER_2026-12-18.md` §12.
- Non dichiarare i 574 controlli mappati: controlli generati dinamicamente, delega eventi, mapping handler→route/controller/schema/payload/storage/test ancora da completare.
- Dopo ogni censimento, aggiornare registro e Ledger con conteggi e limiti; nessun refactor o rimozione prima del gate parity.
