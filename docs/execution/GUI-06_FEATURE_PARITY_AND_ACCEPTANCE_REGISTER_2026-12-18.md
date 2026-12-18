# GUI-06 — Registro funzionale, parità e criteri di accettazione

**Data:** 18 dicembre 2026  
**Stato:** baseline funzionale consolidata; inventario statico delle famiglie di funzionalità; non è certificazione runtime.  
**Autorità:** `MASTER_EXECUTION_LEDGER.md`. Documento complementare alla specifica `GUI-06_FUNCTIONAL_UX_SPEC_2026-12-18.md`, all'audit workflow del 17-12 e alla review contratti QA-OP-01.  
**Branch:** `gui-06/qa-op-01-recovery`

## 1. Decisione di chiusura della definizione UX

La definizione funzionale di prodotto per GUI-06 è fissata per la baseline corrente. Non si aggiungono workspace, motori o percorsi paralleli. Si mantiene una sola GUI con quattro ambienti e due livelli progressivi:

- **Rack:** punto operativo e punto d'ingresso per Musica/Film-TV.
- **Config:** configurazioni, profili, componenti e ciclo staged/validate/apply/rollback secondo il dominio.
- **AudioLab:** monitoraggio e laboratorio, con separazione esplicita tra offline, Sandbox e runtime.
- **System:** hardware, CPU/Scheduler, runtime, sicurezza e diagnostica.
- **Base:** percorso guidato orientato al risultato, con poche decisioni e spiegazioni in linguaggio comune.
- **Advanced:** accesso a tutte le capacità tecniche esistenti, senza duplicare o alterare i contratti.

La baseline è definita; **la parità puntuale di ogni controllo dinamico e la qualifica di alcune funzioni backend restano gate tecnici aperti**. Non dichiarare GUI-06 completata o autorizzare refactor distruttivi sulla sola base di questo documento.

## 2. Modello di prodotto e personas

### 2.1 Audiofilo / Musica
Risultato: riproduzione musicale coerente con sorgente, dispositivo e capacità dichiarate, con controllo tecnico completo in Advanced.

Base: selezione Musica, sorgente/uscita, profilo compatibile, catena Input → DSP → Output, stato reale e prossimo passo.  
Advanced: PCM, DSD/DoP, conversioni, EQ, FIR/CAF, modulazione, ASRC, gain, dither, precisione, monitor e diagnostica ove previsti dai contratti.

Non promettere bit-perfect, qualità superiore o formato negoziato se il backend non fornisce la prova. Un formato richiesto non è un formato aperto, negoziato o riprodotto.

### 2.2 Cinefilo / Film-TV
Risultato: percorso multicanale coerente con sorgente, decoder, topologia, endpoint e capacità realmente dichiarate.

Base: selezione Film/TV, inventario, proposta compatibile, riepilogo canali assegnati/non assegnati, eventuale downmix esplicito, validazione e verifica esito.  
Advanced: mapper, matrici, assegnazioni, Patchbay, Room Stage, multi-DAC e parametri esposti dai contratti.

Non inventare layout, canali, capacità o sincronizzazione. Se la capacità è ignota/insufficiente, bloccare Apply e spiegare l'alternativa.

### 2.3 Generalista
Deve poter scegliere Musica o Film/TV, comprendere cosa è stato rilevato e cosa viene proposto, confermare le sole azioni con effetti reali e capire se l'obiettivo è stato raggiunto. Non deve essere obbligato a conoscere sample format, matrici, crossover, bus o scheduler.

## 3. Catalogo delle famiglie funzionali e collocazione UX

Le righe seguenti coprono le famiglie principali emerse dall'inventario statico e dalla matrice DOM/handler già presente nell'audit. Non sostituiscono il censimento di ogni singolo controllo dinamico e payload.

| ID funzionale | Funzione / comportamento da preservare | Base | Advanced | Vincolo / evidenza necessaria |
|---|---|---|---|---|
| UX-ENTRY-01 | Intento Musica / Film-TV e ritorno a Rack | Sì, ingresso unico | Scorciatoie contestuali | Non creare due applicazioni o due modelli di stato |
| RACK-CHAIN-01 | Catena Input → DSP → Output e profilo attivo | Sintesi leggibile | Dettaglio moduli e stato | Mostrare solo dati con fonte e stato noti |
| RACK-ENGINE-01 | Start/Stop Engine | Solo quando applicabile e sicuro | Diagnostica lifecycle | Una sola coppia globale; Sandbox non avvia Engine reale |
| IO-INVENTORY-01 | Inventario capture/playback e capability | Riepilogo e scelta guidata | Dettaglio endpoint/formati/canali | Rilevato ≠ selezionato ≠ aperto ≠ negoziato |
| IO-STAGE-01 | Selezione endpoint e conservazione dirty/staged | Flusso guidato | Dettaglio e refresh | Refresh non deve cancellare modifiche non applicate |
| PATCH-PHYS-01 | Patchbay fisica | Stato sintetico se necessario | Completa in Rack Advanced | Distinta da ALSA e Sandbox routing |
| PATCH-ALSA-01 | Routing endpoint ALSA e Apply dedicato | Wizard solo se supportato | Controllo endpoint/apply | Apply con precondizioni, stop/apply/start e rollback dove previsti |
| PATCH-SBX-01 | Routing DSP Sandbox | Etichetta Offline/Sandbox | Grafo e parametri | Non deve mai apparire come routing fisico o Engine reale |
| MC-MAP-01 | Mapper, formati, canali, assegnazioni 1:1/distribuite | Proposta e riepilogo | Matrici e mapping granulari | Capability-driven; fail-closed; nessun Apply se incompleto |
| MC-DOWNMIX-01 | Downmix verso destinazione inferiore | Proposta spiegata | Matrice/policy dettagliata | Mai applicare perdita canali senza consenso e validazione |
| MC-ROOM-01 | Room Stage e ispezione diffusori | Sintesi solo se utile al percorso | Vista stanza, zone, binding | Modello locale non equivale a calibrazione o DSP live |
| MC-XOVER-01 | Crossover indipendente per canale | Solo stato/non disponibile finché non operativo | Frequenza, pendenza, tipo, destinazione, bypass | Backend schema, validazione, apply/readback e test per canale |
| MC-CAL-01 | Calibrazione ambientale e filtri per canale | Procedura guidata solo quando supportata | Misure, PEQ/FIR, provenienza e confronto | Distinguere misura acustica, valori manuali, calcolo offline e filtro runtime |
| MC-BUS-01 | Bus logici e topologie evolute | Riepilogo compatibilità | Bus→endpoint, canali, formato, clock domain | Schema Engine/HAL, validazione e test routing reali |
| MC-DRIFT-01 | Clock, drift, sincronizzazione e latenza | Stato sintetico solo con misura | Fonte, unità, finestra, accuratezza, correzione | Distinguere nominale/stimato/misurato/corretto; recovery multi-clock |
| CFG-DSP-01 | Configurazione DSP e pipeline PCM/DSD | Preset e spiegazione effetti | Tutti i campi tecnici esistenti | Non rimuovere campi, validazioni o valori staged |
| CFG-APPLY-01 | Staged, validazione, apply e rollback DSP/Engine | Riepilogo e conferma | Dettaglio payload/esito | DSP config apply ≠ Engine apply; ACK richiesto |
| CFG-PROFILE-01 | Profili e configurazioni salvate | Selezione e compatibilità | Gestione avanzata | Import/export/migrazione solo se API supportate; no perdita silenziosa |
| CFG-COMP-01 | Component Manager e pacchetti | Non obbligatorio | Gestione, provenienza e autorizzazioni | Allowlist, token, quarantine e verifica integrità |
| LIVE-CTRL-01 | Controlli live /control | Solo controlli contestuali e sicuri | Dettaglio parametri | Separati da staged/apply; ACK runtime; Sandbox li rifiuta |
| LAB-MON-01 | VU, metriche, Analyzer, Phase 5 | Monitor essenziale | Analyzer e strumenti completi | Metriche reali solo con fonte; N/D se non esposte |
| LAB-SBX-01 | Sandbox WAV e strumenti offline | Avvio prova guidato | Parametri e risultati completi | Offline/file-based non è callback realtime o playback hardware |
| VDL-01 | Virtual DAC Lab, job, render/export, candidate | Accesso sintetico facoltativo | Designer/worker/job queue/log/quarantine/provenance | Nessuna promozione automatica; mantenere lifecycle e provenienza |
| QA-OBS-01 | Test Observer e campagne | Risultato leggibile | Dettaglio scenario/evidenza | Test simulati e reali identificati separatamente |
| SYS-READY-01 | Readiness, stato API/Engine/runtime | Stato comprensibile | Diagnostica sorgente e dettagli | API health ≠ Engine running |
| SYS-HW-01 | Hardware Advisor, device, HAL e capability | Raccomandazione leggibile | Inventario e limiti | Host capability ≠ qualifica hardware |
| SYS-CPU-01 | CPU topology e Scheduler | Nessun controllo specialistico | Validate/save/apply/rollback | Dominio System, broker e rollback dedicati; vietato in Sandbox |
| SYS-SAFETY-01 | Safety Interlock e operazioni privilegiate | Avvisi e conferme | Dettagli tecnici | Non eliminare protezioni per ridurre click |
| SYS-RECOVERY-01 | Errori, log, recovery e diagnostica | Causa, impatto, prossimo passo | Log e prove complete | Dichiarare cosa è rimasto invariato e se retry è sicuro |
| STATE-TRUTH-01 | Stati Rilevato/Selezionato/Proposto/Staged/Validato/Applicato/Live/Misurato/Simulato/Non disponibile | Linguaggio semplice | Provenienza e dettagli | Vietato comprimere gli stati in un unico badge "Attivo" |
| STORAGE-01 | Preferenze UI, selezioni, dirty state e storage VDL/device | Conservazione automatica | Ispezione e ripristino ove previsto | Migrazioni versionate; non cancellare stato staged su cambio modalità |

## 4. Flussi utente canonici e criteri di uscita

| ID | Persona e flusso | Condizione di successo osservabile | Condizione fail-closed |
|---|---|---|---|
| F0 | Generalista: primo avvio/readiness | Intent scelto, inventario mostrato, proposta spiegata, stato e prossimo passo comprensibili | Dati mancanti dichiarati; nessuna capability inventata |
| F1 | Audiofilo: Musica/Stereo | Profilo compatibile, catena leggibile, configurazione staged/apply distinta, runtime confermato solo da Engine | Formato incompatibile o Engine offline non presentati come riproduzione |
| F2 | Cinefilo: Film-TV/Multicanale | Topologia compatibile, ogni canale assegnato o esplicitamente non assegnato, routing validato e stato verificato | Nessun Apply con capacità insufficiente/ignota o mapping incompleto |
| F3 | Tutte le persone: modifica/apply/rollback | Differenze leggibili, validazione, apply nel dominio corretto, esito/rollback confermati | Nessun successo dedotto dal click o da API healthy |
| F4 | Audiofilo/tecnico: AudioLab offline | Job completato, input/output, provenienza, stato offline e report consultabili | Nessun effetto implicito sul profilo/runtime |
| F5 | Generalista: fault/recovery | Causa, impatto, stato conservato, azione sicura e verifica dopo recovery | No retry non idempotente automatico; non perdere staged senza spiegazione |
| J1 | Cinefilo: una uscita HDMI multicanale | Layout solo entro capacità dichiarata; staged distinto da runtime | Capacità sconosciuta o incoerente → blocco leggibile |
| J2 | Cinefilo: più DAC stereo | Distribuzione senza duplicare slot/canali e solo su endpoint dichiarati | Collisione/clock domain non supportato → no Apply |
| J3 | Cinefilo: capacità insufficiente/ignota | Spiegazione e alternativa supportata | Nessun layout inventato o apply |
| J4 | Cinefilo: destinazione forzata 2.1/2.2 | Preferenza preservata su successo; invariata su fallimento/annullamento | Nessun reset silenzioso a "same" |
| J5 | Audiofilo: Musica/Stereo e controlli DSP | Percorso stereo invariato, scena MC non intrusiva, Sandbox isolata | Nessuna chiamata live in Sandbox |
| J6 | Generalista: fault, refresh, cambio device, reload | Messaggio leggibile, staged/dirty e selezioni coerenti | Nessuna perdita silenziosa; nessun apply dopo rifiuto |

## 5. Contratti di stato e persistenza

Gli stati sono distinti e ogni elemento UI deve poter dichiarare fonte, tempo/aggiornamento e dominio:

- Rilevato: inventario/capability restituiti.
- Selezionato: scelta utente.
- Proposto: suggerimento non salvato.
- Staged: modifica pendente salvata.
- Validato: payload validato dal servizio competente.
- Applicato: apply confermato dal servizio competente.
- Live/Running: runtime conferma l'esecuzione.
- Misurato: telemetria/misura con fonte, unità e timestamp.
- Simulato/Offline: mock, Sandbox o job offline identificato.
- Non disponibile/Sconosciuto: dato non esposto o non verificabile.

Storage da preservare e includere nel censimento di regressione: `chronaura-ui-mode`, `chronaura-vu-enabled`, chiavi UI/tab VDL, `chronaura_external_devices_v1`, selezione endpoint e dirty/staged state. Le chiavi esatte di VDL e gli usi dinamici devono essere ricavati dal codice prima di modificare o migrare lo storage; non dedurre nomi mancanti.

## 6. Regole di automazione e consenso

1. Read-only discovery e raccolta capability possono essere automatici.
2. La proposta può essere automatica soltanto da capability attendibili e schema validato.
3. Il downmix/fallback che modifica l'esperienza o perde canali deve essere spiegato e confermato.
4. Save/stage può essere semplificato, ma deve restare distinguibile da Apply.
5. Apply con effetti runtime richiede riepilogo, precondizioni, interlock e conferma adeguata.
6. Controlli live non idempotenti non vengono ritentati automaticamente.
7. CPU Scheduler mantiene il proprio ciclo validate/save/apply/rollback e non viene unito al DSP apply.
8. Operazioni privilegiate/componenti mantengono token, allowlist, quarantine e provenienza.
9. In caso di errore, la UI comunica cosa è successo, cosa è rimasto invariato, cosa fare e se è sicuro riprovare.

## 7. Responsive, accessibilità e comportamento visuale

- Breakpoint da verificare su desktop, tablet e touch; non assumere che la sola larghezza desktop sia sufficiente.
- Quattro workspace restano stabili; navigazione secondaria contestuale e non duplicata.
- Base mostra una sola azione primaria per il passo corrente; Advanced espone pannelli e parametri granulari.
- Nessun controllo essenziale deve dipendere solo da hover; focus visibile, label esplicite e target touch adeguati.
- Stati, errori e conferme devono essere leggibili senza affidarsi solo al colore.
- La direzione visiva approvata resta grafite/antracite, ciano/blu controllati, contrasto e gerarchia sobri. I concept Figma sono riferimenti editabili, non prove di runtime o responsive.
- Evitare animazioni decorative che competono con stato/telemetria; ogni indicatore animato deve avere una semantica documentata.

## 8. Gate di parità e metodo per completare l'inventario puntuale

Ogni controllo statico o generato dinamicamente deve avere una riga con:
`feature ID → workspace/pagina → Base/Advanced → DOM selector/ID → handler → endpoint/schema/payload → storage → stati → errori → test → evidenza`.

Per chiudere il censimento:
1. Estrarre tutti gli ID/controlli da `studio/index.html` e markup generato da JS.
2. Inventariare listener e handler in `studio/assets/js/**/*.js`.
3. Collegare ogni chiamata API a route/controller/schema in `studio/server.py` e `studio/controllers/`.
4. Collegare storage, dirty state, job lifecycle e persistenza.
5. Collegare test esistenti; eseguire suite sul branch.
6. Marcare esplicitamente ogni controllo senza handler, API o test; non eliminarlo per supposizione.
7. Per ogni ricollocazione, eseguire test di regressione e confronto DOM/handler/payload/storage prima/dopo.

**Gate di parità:** 100% delle funzioni esistenti deve avere destinazione Base/Advanced o motivazione documentata. Il registro qui presente è un catalogo di famiglie, non pretende di aver già soddisfatto questo gate puntuale.

## 9. Criteri di accettazione della GUI-06

- [ ] Tutte le funzioni esistenti censite, incluse quelle create dinamicamente.
- [ ] Nessuna funzione, validazione, interlock, endpoint, payload o storage perso.
- [ ] Tutti i controlli hanno handler e risultato verificabile oppure sono dichiarati informativi/non disponibili.
- [ ] F0–F5 e J1–J6 completati nel browser con mock API deterministici e stato mock asserito.
- [ ] Persona Audiofilo, Cinefilo e Generalista osservate con esiti, errori, recuperi e conteggio step/click.
- [ ] One-Touch testato con destinazione forzata 2.1/2.2 su successo, fallimento e annullamento.
- [ ] DSP Apply, Engine Apply, CPU Apply/Rollback e live controls verificati separatamente.
- [ ] Patchbay fisica, routing ALSA e routing Sandbox verificati separatamente.
- [ ] Responsive desktop/tablet/touch e accessibilità verificati.
- [ ] Contract Guardian completa review statica dei contratti e delle modifiche.
- [ ] Nessuna simulazione/telemetria presentata come hardware o runtime reale.
- [ ] Project Controller approva le eventuali rimozioni solo con prova di ridondanza e parità.
- [ ] Solo dopo tutti i gate: refactor runtime incrementale; PR review e merge separati.

## 10. Stato tecnico: implementato, da verificare, non definibile senza backend

| Area | Stato da usare | Cosa non si può ancora dichiarare |
|---|---|---|
| Intenti, quattro workspace, Base/Advanced | Presente nel frontend; contratti parzialmente coperti | UX finale approvata/validata su tutte le viewport |
| DSP e staged/apply | UI/API presenti in più percorsi | Ogni algoritmo DSP realmente operativo nel motore target |
| Mapper MC e assegnazioni | Predisposizioni UI/modello e validazione blocco MC | Routing multicanale live su qualsiasi topologia |
| Room Stage | Modello/interazione locale | Calibrazione acustica, crossover o PEQ/FIR live |
| Virtual DAC Lab | Controller/job offline e UI | Promozione automatica o runtime realtime |
| Audio Monitor | UI e consumo metriche disponibili | Misure quando la fonte/telemetria non è esposta |
| CPU Scheduler | Contratto dedicato con validate/apply/rollback | Qualifica prestazionale su host non provati |
| MC-XOVER-01 / MC-CAL-01 / MC-BUS-01 / MC-DRIFT-01 | Requisiti definiti, backend-dependent | Operatività live senza schema, telemetria e prove |
| Hardware/ALSA/multi-clock | Capability e percorsi parziali | Supporto universale senza qualifica per dispositivo/host |

## 11. Stato e prossime attività obbligatorie

- La definizione UX/funzionale di baseline è fissata da questo registro e dalla specifica funzionale.
- L'audit workflow del 17-12 resta baseline delle principali famiglie; non è un inventario puntuale esaustivo.
- QA-OP-01 ha CI automatizzata verde nel branch recovery (run 50257515895); i test attuali non equivalgono a J1–J6 completi nel browser.
- Il browser test corrente è uno smoke test: navigazione, intent Musica/Film-TV, Base/Advanced e visibilità Patchbay; non esegue ancora i sei viaggi completi.
- La review Contract Guardian del 17-12 è statica e con riserve; non è una review indipendente successiva al recovery.
- Nessun codice operativo GUI/Engine/DSP/API è modificato da questa specifica.
- PR #1 resta Draft e branch isolato; nessun merge su `main`.

**Prossimo lavoro tecnico:** completare il censimento puntuale di DOM/JS/API/storage/test e ampliare Playwright ai viaggi J1–J6; chiudere la review indipendente; quindi iniziare il refactor incrementale Rack Base senza perdere funzioni.


## 12. Inventario statico sorgenti — checkpoint 18-12-2026

Ricognizione automatizzata del markup e dei moduli principali sul branch recovery, senza esecuzione dell'applicazione:

| Sorgente | SHA letto | Risultato |
|---|---|---|
| `studio/index.html` | `7dda177cfe9970d36ad2e4e2dacfdbd3db723004` | 574 attributi `id`, 574 ID univoci, nessun duplicato nel markup statico; quattro pannelli top-level `overview/dsp/lab/system` |
| `studio/assets/js/studio.js` | `a751670d141201157f4564240d85f05563ed2896` | 223 selettori ID letterali individuati dall'estrazione preliminare; il numero non rappresenta una mappa handler completa |
| `studio/assets/js/endpoint_model.js` | `26c63e720784db8128de4f95d81bf84bbed72d81` | modello condiviso endpoint |
| `studio/assets/js/player_home.js` | `c68c858ef61c34589bd552369296a801546838f0` | Home/Rack e intenti, controlli presentazionali |
| `studio/assets/js/channel_mapper.js` | `749fffae52930b06f28676bdde155babeb5c3353` | mapper MC, assegnazioni e stato locale |
| `studio/assets/js/multichannel/room_stage.js` | `559a4e84f658ab630992046610f831d86e27b226` | Room Stage locale; quattro famiglie MC restano needs-verification |
| `studio/assets/js/hud.js` | `28cf1569f5b2c82a234b0f8fdc8dbc62e4182991` | HUD e messaggi condivisi |
| `studio/assets/js/physical_patchbay.js` | `e32b9793bcbfbc08ad4a3f7f3b23e37b6b345c98` | Patchbay fisica/endpoint e ciclo apply dedicato |
| `studio/server.py` | letto sul branch recovery | 50 route literal `/api/v1/*` individuate |

### Route backend individuate per dominio

- **Readiness e stato:** `health`, `simulation`, `capabilities`, `devices`, `patchbay`, `status`, `telemetry`.
- **Configurazione e profili:** `config`, `profiles`, `config/staged`, `config/apply`.
- **DSP/controlli live e analisi:** `control`, `analyzer`, `analyzer/mode`.
- **Componenti e sicurezza:** `components`, `components/import`, `components/select`, `components/upload`, `components/import-official`, `components/qualify`, `components/promote`, `safety`.
- **Patchbay e routing:** `physical-patchbay/ports`, `physical-patchbay/connections`, `physical-patchbay/validate`, `patchbay/staged`, `patchbay/apply`, `patchbay/stop`.
- **Engine e CPU:** `engine/start`, `engine/stop`, `engine/restart`, `cpu-scheduler/validate`, `cpu-scheduler/apply`, `cpu-scheduler/rollback`.
- **Multicanale:** `mc-listener`.
- **AudioLab/qualifica:** `phase5`, `phase5/run`, `test-observer`, `benchmark`, `benchmark/run`, `hardware/target`, `developer/status`, `developer/hardware-target/capture`.
- **Virtual DAC Lab:** `virtual-dac-lab/health`, `virtual-dac-lab/jobs`, `virtual-dac-lab/candidates`, `virtual-dac-lab/sources`, `virtual-dac-lab/sources/upload`.

I percorsi sopra sono i 50 route literal individuati nel file server (i nomi riportati sono relativi al prefisso `/api/v1/`). La presenza di una route non dimostra che ogni azione sia disponibile in ogni ambiente o che il runtime/hardware sia qualificato.

### Limiti dell'estrazione

- I 574 ID sono quelli del markup statico; componenti e righe generati a runtime possono creare controlli ulteriori.
- La ricerca dei selettori literal non cattura accessi tramite variabili, dataset, delega eventi, template string o binding indiretti.
- Le route vanno ancora collegate una per una a controller, metodo, schema/payload, storage, handler UI e test.
- Nessun test UI, runtime o hardware è stato eseguito da questa ricognizione.

**Esito:** inventario statico iniziale più preciso, ma il gate di parità puntuale resta aperto. Non dichiarare 574 controlli mappati: sono 574 ID censiti nel solo HTML statico.
