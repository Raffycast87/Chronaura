# GUI-06 — Audit iniziale dei workflow e viste UX
**Data:** 17 dicembre 2026  
**Stato:** baseline statica iniziale — non è ancora la matrice finale di feature parity  
**Fonte di controllo:** `MASTER_EXECUTION_LEDGER.md`, GUI-06.  
**Prototipo:** Figma `ChronAura — GUI-06 Rack Base Prototype` (file aperto nel progetto).

## 1. Perimetro e metodo
Questa ricognizione deriva dalla lettura dei sorgenti e dei contratti GitHub. Non è un test d'uso e non dimostra che ogni funzione sia operativa su Engine/hardware. Le classi descrivono il ruolo UX proposto, non lo stato tecnico:
- **ESSENZIALE** — necessario al percorso Base.
- **SICUREZZA/VALIDAZIONE** — protezione o verifica che resta obbligatoria.
- **AUTOMATIZZABILE** — il sistema può precompilare/proporre solo con capability attendibili.
- **ACCORPABILE** — presentabile in un unico passaggio senza cambiare contratti.
- **AVANZATO/OPZIONALE** — resta disponibile in Advanced.
- **BLOCCATO DA DIPENDENZA** — richiede capability, runtime, dati o qualifica non disponibili.

Nessun elemento viene classificato come RIDONDANTE in questa baseline: occorre dimostrare che non aggiunge una protezione, uno stato o una funzione.

## 2. Struttura attuale accertata
La GUI usa quattro workspace principali, con pagine secondarie generate dinamicamente:
- **Rack:** `overview`, `devices` (inventario I/O, selezione, cavi, routing ALSA e routing Sandbox).
- **Config:** `dsp`, `profiles`, `components`.
- **AudioLab:** `lab`, `virtual`, `tests`.
- **System:** `system`, `advisor`.

Le pagine `profiles`, `components`, `advisor`, `virtual` sono filtrate dalla modalità Advanced quando marcate `advanced-only`. Il passaggio Base/Advanced è persistito in `localStorage`; se si torna a Base mentre è aperta una pagina Advanced-only, la GUI torna a Rack. Le schede secondarie vengono ricostruite in base alla workspace e alla modalità.

### Inventario per workspace

| Workspace | Contenuti attuali rilevati | Collocazione UX proposta |
|---|---|---|
| Rack / overview | Intento Musica/Film-TV; Start/Stop Engine; Stereo/Multicanale; preset DSP; DSP ON/OFF; personalizzazione; profilo attivo; checklist prossimo passo; catena segnale. | Base: obiettivo, stato veritiero, catena Input→DSP→Output e una sola azione primaria contestuale. Advanced: stato dettagliato e scorciatoie tecniche. |
| Rack / devices | Inventario capture/playback, selezione periferiche, capacità/formati, board dispositivi, collegamenti cavi, routing ALSA reale, routing DSP interno Sandbox, Patchbay fisica e staging/apply. | Base: rileva e propone input/output compatibili, mostra differenze e richiede conferma quando cambia il routing. Advanced: Patchbay, porte, assegnazioni, dettagli ALSA/Sandbox. |
| Config / dsp | Percorsi Direct PCM, Direct 1:1→DSD256, PCM DSP, PCM→DSD e PCM Direct solo Sandbox; EQ, FIR/CAF, modulatore, gain, ASRC, headroom, formato/precisione PCM, dither, clock monitor e frequenza Direct attesa; A/B live; master mute/volume/panic; scena multicanale e DSP per zona. | Base: percorso consigliato, profilo, sintesi di applicabilità e azione Seleziona e Applica. Advanced: tutti i parametri, controlli live e dettagli. Le funzioni non applicabili al percorso restano conservate ma non vengono presentate come attive. |
| Config / profiles | Cataloghi FIR/CAF, EQ e modulatori, profili e categorie. | Advanced e scelta contestuale dal percorso Base; non duplicare il catalogo in più schermate. |
| Config / components | Import/upload, quarantena, componenti importati, Developer Mode, cattura target, qualifica e promozione ufficiale. | Advanced; separare chiaramente candidato, quarantena, qualifica e promozione. |
| Rack / multicanale (in Config DSP) | Scena, rilevamento sorgente, percorso Standard, One-Touch & Go, modalità wizard guidata/libera, layout, matrice, decoder e formati compressi predisposti, patchbay per canale/funzione, assegnazione automatica/distribuita, DSP per zona e room stage. | Base: un percorso guidato coerente che riutilizza le capability rilevate e prepara la proposta. Advanced: matrice, mapping, assegnazioni, zone, scena e dettagli stanza. Non presentare funzioni predisposte/mock come runtime attivo. |
| AudioLab / lab | VU meter input/output, Signal Path Analyzer, Fase 5 DSP Sandbox, misure runtime, configurazione condivisa, strumenti offline e sessione WAV Sandbox. | Base: monitor runtime se Engine connesso e prova file offline chiaramente separata. Advanced: analyzer, canali, zoom, campagne e parametri. |
| AudioLab / virtual | Virtual DAC Lab avanzato: FIR Designer, EQ Designer/manuale, specifiche modulatori, Stimulus/Dither, renderer Python/C++, validation bench, registro fonti, curve digitizer, E30 audit/compensazione, job queue e candidati in quarantena. | Advanced; mantenere offline, provenance, quarantena e separazione dal runtime. Accesso contestuale dal Component Manager senza doppiare il workflow. |
| AudioLab / tests | Test observer, esecuzioni attive/recenti, catalogo e report/evidenze. | Base: esito leggibile e prossimo passo; Advanced: ID test, log, report, scope, NOT RUN e dettagli di qualifica. |
| System / system | Configurazione corrente, stadi DSP, telemetria, clock/buffer, stato workspace, piattaforma, ISA CPU, CPU & Scheduler, roadmap desktop e configurazione Engine. | Base: stato sintetico e azione Verifica compatibilità. Advanced: diagnostica e configurazioni granulari. |
| System / advisor | Hardware Advisor, verifiche compatibilità, Safety Interlock, benchmark CPU, dispositivi e interfacce digitali. | Base: prerequisiti e motivi dei blocchi. Advanced: dettagli tecnici e benchmark. Interlock invariati. |

## 3. Flussi utente — sequenza attuale ricostruita

### F0 — Primo avvio / readiness
1. Aprire Studio e raggiungere API — **ESSENZIALE**.
2. Se richiesto, gestire il certificato CA LAN — **SICUREZZA/VALIDAZIONE**.
3. Leggere health, capabilities, status e inventario dispositivi — **AUTOMATIZZABILE** (read-only).
4. Leggere Advisor e Safety, distinguendo API raggiungibile da Engine connesso — **SICUREZZA/VALIDAZIONE**.
5. Mostrare checklist e prossimo passo; non avviare se il preflight blocca — **ESSENZIALE / SICUREZZA**.
6. Start Engine esplicito quando autorizzato — **ESSENZIALE / SICUREZZA**.

**Proposta Base:** un preflight iniziale unico che riutilizza health/capabilities/devices/advisor/safety già caricati; presentare un riepilogo e un solo prossimo passo. Il certificato resta un prerequisito separato quando serve; Start resta esplicito e protetto.

### F1 — Ascolto Musica / Stereo
1. Selezionare Musica in Rack — **ESSENZIALE**.
2. Verificare/sele­zionare modalità Stereo — **ESSENZIALE**, automatizzabile solo se la preferenza è già nota e la sorgente/capability non impongono altro.
3. Rilevare o scegliere input/output da Rack → Devices — **AUTOMATIZZABILE + CONFERMA** se c'è una sola proposta valida; altrimenti scelta utente.
4. Scegliere preset / DSP ON-OFF — **ESSENZIALE** (semplificabile con proposta predefinita).
5. Personalizzare parametri in Config solo se necessario — **AVANZATO/OPZIONALE**.
6. Validare e Seleziona e Applica — **SICUREZZA/VALIDAZIONE**.
7. Avviare Engine esplicitamente se fermo e consentito — **SICUREZZA/VALIDAZIONE**.

**Proposta Base:** obiettivo → dispositivi/capability → profilo suggerito → riepilogo → conferma/apply → stato Engine. Evitare di chiedere due volte la stessa periferica o modalità.

### F2 — Film/TV / Multicanale
1. Selezionare Film/TV — **ESSENZIALE**.
2. Rilevare sorgente e uscite/canali dichiarati — **AUTOMATIZZABILE** solo su dati presenti.
3. Scegliere percorso Standard oppure One-Touch & Go — **ACCORPABILE** in un unico comando contestuale; mantenere entrambi gli intenti funzionali finché la parità non è provata.
4. Preparare layout compatibile e assegnare canali — **AUTOMATIZZABILE** entro le capacità dichiarate.
5. Se la proposta non basta, aprire Advanced con motivo e valori conservati — **BLOCCATO DA DIPENDENZA / AVANZATO**.
6. Usare wizard guidato o modalità libera, matrice, destinazioni e Patchbay per canale — **AVANZATO/OPZIONALE**.
7. Validare e salvare/applicare con azione esplicita — **SICUREZZA/VALIDAZIONE**.
8. Distinguere configurazione preparata da runtime multicanale realmente applicato — **SICUREZZA/VALIDAZIONE / BLOCCATO DA DIPENDENZA**.

**Nota:** i controlli Standard e One-Touch attuali dichiarano che preparano la configurazione ma richiedono un successivo salvataggio; non vanno descritti come applicazione runtime automatica. Parte della scena/mapping è UI/model locale o predisposizione e non equivale a runtime multicanale qualificato.

### F3 — Cambiare configurazione / Apply / Rollback
1. Modificare i campi DSP; i valori non applicabili possono restare conservati — **ESSENZIALE**.
2. Seleziona e Applica (PUT staged → eventuale STOP → POST apply → eventuale START se era attivo/richiesto) — **SICUREZZA/VALIDAZIONE**.
3. In alternativa usare Solo staged in Advanced — **AVANZATO/OPZIONALE**.
4. Per il Control Plane Engine esiste anche Apply staged dedicato — **AVANZATO/OPZIONALE**.
5. Controllare messaggi e stato dopo esito positivo/errore — **ESSENZIALE**.
6. CPU Scheduler ha un ciclo separato validate → save → apply → rollback — **SICUREZZA/VALIDAZIONE**.

**Ipotesi di semplificazione:** esporre in Base un solo percorso “Rivedi e applica” con riepilogo e conferma; mantenere staged-only, apply Engine dedicato e rollback CPU in Advanced. Prima di accorpare le azioni va provata la loro differenza di scope e payload; non dichiararle ridondanti.

### F4 — AudioLab / prova offline
1. Aprire AudioLab e scegliere il percorso Sandbox — **ESSENZIALE**.
2. Selezionare WAV e candidato FIR/CAF, parametri render — **ESSENZIALE**.
3. Avviare sessione virtuale, load, play/pause/stop/restart e route Sandbox — **ESSENZIALE per il test offline**.
4. Leggere risultato, render WAV, job e validazione — **ESSENZIALE**.
5. Aprire Virtual DAC Lab per generazione/analisi candidati — **AVANZATO/OPZIONALE**.

**Proposta Base:** “Prova un file” con sorgente, percorso suggerito e un riepilogo prima del render; trasporto e dettagli job in un pannello di risultato. Mantenere visibile l'etichetta Sandbox e la separazione da dispositivi reali.

### F5 — Diagnostica / recupero
1. Leggere health/status e Advisor/Safety — **ESSENZIALE / SICUREZZA**.
2. Aggiornare inventario periferiche — **AUTOMATIZZABILE**.
3. Se problema CPU, aprire benchmark e CPU Scheduler — **AVANZATO/OPZIONALE**.
4. Validare/salvare/applicare o rollback CPU con Engine fermo e broker — **SICUREZZA/VALIDAZIONE**.
5. Consultare test, log ed evidenze — **AVANZATO/OPZIONALE**.

**Proposta Base:** un unico centro “Cosa non va / cosa fare ora” che aggrega cause già note e link alla diagnostica corretta. Nessuna azione automatica su CPU, routing o Engine senza le conferme e i gate esistenti.

## 4. Candidati di semplificazione (non approvati come rimozioni)
| Area | Candidato | Classe | Salvaguardia richiesta |
|---|---|---|---|
| Rack | Unificare intent, formato e proposta in un riepilogo contestuale | ACCORPABILE | Conservare valori, toggle, stati e API; confronto Stereo/MC. |
| Rack / MC | Presentare Standard e One-Touch come un solo ingresso guidato, mantenendo la logica equivalente | ACCORPABILE | Testare capacità insufficiente, assegnazione su una/multiple schede, fallback Advanced e stato staged. |
| Rack / Devices | Riutilizzare inventario e selezioni tra wizard e Patchbay | AUTOMATIZZABILE | Non confondere inventario, selezione, staged, apertura ALSA e routing Sandbox. |
| Config | Base mostra solo proposta, percorso e stato; Advanced contiene parametri | AVANZATO/OPZIONALE | Tutti gli ID e payload restano raggiungibili; stored ≠ processed. |
| Config | Riunire messaggi staged/apply e prossimo passo | ACCORPABILE | Non fondere apply DSP, apply Engine e apply CPU se i contratti differiscono. |
| AudioLab | Unificare accesso a test WAV, risultato e anteprima | ACCORPABILE | Offline/renderer C++/Sandbox restano esplicitamente separati dal runtime. |
| AudioLab | Portare strumenti VDL dietro un unico ingresso Advanced | AVANZATO/OPZIONALE | Nessun job, candidate, provenance, export o quarantena perso. |
| System | Sintetizzare Advisor, Safety e stato readiness in un riepilogo | ACCORPABILE | Blocchi e cause originali restano leggibili; nessun bypass. |
| Tutte | Ridurre ripetizione di rilevamento e richieste già soddisfatte | AUTOMATIZZABILE | Cache/stato fresco, invalidazione su cambio device e refresh esplicito; non riusare dati scaduti. |

## 5. Matrice di parità — baseline per famiglia
La matrice puntuale ID/controllo → nuova posizione → binding/payload/API/storage → stati/errori → test è ancora da completare. Questa baseline fissa i gruppi da non perdere:
- Rack: `player-home`, intent, engine start/stop, processing-mode toggle, preset/DSP toggle, chain, HUD/next steps, endpoint model, capture/playback, physical patchbay, ALSA routing, Sandbox routing.
- Config: `dsp-form`, `path-mode`, EQ/FIR/modulator/gain/ASRC/headroom/quantizer/dither/Direct monitor, live controls, master bar, multichannel scene, channel mapper, room stage, profiles, components, import/qualify/promote.
- AudioLab: VU input/output, Analyzer, Phase 5, runtime metrics, shared config, offline tools, Sandbox engine transport, Virtual DAC Lab designer/bench/reference/DAC/jobs/candidates, test observer.
- System: overview telemetry, platform/ISA, CPU Scheduler validate/save/apply/rollback, Engine config, Hardware Advisor, Safety Interlock, benchmark, devices/interfaces, tests/evidence.

## 6. Nuove viste Figma GUI-06
Aggiunte tre tavole editabili native, coerenti con il prototipo Rack Base:
- `ChronAura Config — Base + Advanced` — node `8:2`
- `ChronAura AudioLab — Base + Advanced` — node `8:79`
- `ChronAura System — Base + Advanced` — node `8:143`

File Figma: `ChronAura — GUI-06 Rack Base Prototype`, key `5I3vvSOMNIsB7MlG4pTTAl`. Le tavole sono concept statici e non sono collegate ai binding o ai flussi interattivi del software. I testi di stato sono placeholder esplicitamente N/D/da verificare, non telemetria reale.

## 7. Limiti e prossime attività
- Ricognizione statica, non audit osservato con Operatore Simulato.
- Non è stata eseguita una nuova suite di test per questo audit.
- Non è stato modificato codice GUI operativo, backend, API, payload o hardware.
- La matrice puntuale di parità deve essere completata con i singoli ID DOM, handler, endpoint, payload, storage, condizioni di errore e test.
- Prossimo gate: review Contract Guardian + Operatore Simulato; poi completare flussi/step parity e ottenere approvazione prima di qualsiasi refactor operativo.


## 8. Matrice di parità — collegamento DOM → handler → contratto → test

Questa sezione rende tracciabile la baseline ai controlli reali. Gli ID sono letti dal markup di `studio/index.html`; gli handler da JS effettivamente servito; le rotte dal contratto `studio/CONTROL_API.md` e dalla suite `test_workspace_navigation_contract.py`. Dove il controllo usa solo stato client-side o una funzione di modulo, è dichiarato. I test elencati sono **copertura presente nel repository**, non test eseguiti in questo checkpoint.

| Funzione / collocazione target | ID DOM / controlli principali | Handler / modulo | API / contratto / stato | Copertura test presente |
|---|---|---|---|---|
| Rack — intento Musica/Film-TV | `intent-music`, `intent-film`, `listening-intent` | `player_home.js`: `setProcessingMode(false/true)` | Aggiorna processing mode nel control plane/config; riusa il modello DSP esistente, non crea un nuovo endpoint UI. | `test_listening_intent_standard_entry_contract` |
| Rack — preset e toggle DSP | `home-preset`, `home-dsp-toggle`, `home-open-dsp-editor` | `player_home.js`: `setPreset`, `gotoPage('dsp')` | Scrittura configurazione staged tramite `PUT /api/v1/config/staged`; apply separato. | `test_player_home_reuses_existing_bindings_without_new_controls`, test Rack Direct/DSD |
| Rack — Start/Stop Engine | `engine-start-top`, `engine-stop-top` | `studio.js`: `engineAction('start'/'stop')` | `POST /api/v1/engine/start`, `POST /api/v1/engine/stop`; comandi espliciti, distinti da API health. Sandbox li blocca con 409. | `test_real_engine_start_stop_have_one_global_control_pair` |
| Rack — stato catena / prossimo passo | `home-active-profile`, `home-next-steps`, `home-next-steps-list`, `chain`, `chain-state`, `chain-quality` | `player_home.js` + renderer status in `studio.js` | Dati da config/status/advisor/safety; non deve inferire un Engine online da API raggiungibile. | Copertura distribuita in test di navigazione, readiness e identità; nessun singolo test end-to-end di usabilità |
| Rack — inventario e selezione I/O | `devices-refresh`, `capture-endpoint-select`, `playback-endpoint-select`, `save-capture-device`, `save-playback-device` | `studio.js`: refresh e `saveDeviceSelection`; modello condiviso `ChronauraEndpoints` | `GET /api/v1/devices` read-only; `PUT /api/v1/config/staged`; selezione, staged, PCM aperto e negoziazione sono stati diversi. | `test_capture_playback_views_share_endpoint_model_and_keep_alsa_apply_explicit`; `test_devices_inventory_snapshot_is_shared_with_alsa_routing_without_clearing_stage` |
| Rack Advanced — Patchbay fisica | `physical-mode-simple`, `physical-mode-advanced`, `physical-source`, `physical-destination`, `physical-check`, `physical-clear` | `physical_patchbay.js`: `checkSimple`, validazione e gestione connessioni | `GET /api/v1/physical-patchbay/ports`, `GET /api/v1/physical-patchbay/connections`, `POST /api/v1/physical-patchbay/validate`, `PUT /api/v1/physical-patchbay/connections`. | `test_patchbay_is_advanced_only_and_stays_inside_rack`; test contract route/patchbay |
| Rack Advanced — selezione endpoint e ALSA apply | `rack-refresh`, `rack-capture`, `rack-playback`, `rack-stage`, `rack-apply` | `physical_patchbay.js`: `refreshRack`, `stageRack`, `applyRack` | `GET /api/v1/devices`; `PUT /api/v1/config/staged`; apply esegue STOP → `POST /api/v1/config/apply` → START quando il motore era attivo e il flusso lo richiede. | `test_devices_inventory_snapshot_is_shared_with_alsa_routing_without_clearing_stage`; test sequenza stop/apply/start |
| Rack Advanced — routing DSP Sandbox | `patchbay-save`, `patchbay-apply`, `patchbay-stop` | `studio.js`: handler patchbay; stato Sandbox distinto | `PUT /api/v1/patchbay/staged`, `POST /api/v1/patchbay/apply`, `POST /api/v1/patchbay/stop`; non equivale a Patchbay fisica/ALSA. | test dichiarazione route, distinzione Sandbox e Patchbay |
| Config — form DSP e profili | `dsp-form`, `path-mode`, `eq-select`, `filter-select`, `mod-select`, `output-mode`, `pcm-format`, `dither-select`, `gain-input`, `drift-select`, `eq-auto-select` | `studio.js`: `buildDspPayload`, submit form, `markDspDirty`, visibilità path-aware | `GET /api/v1/config`, `GET /api/v1/profiles`, `PUT /api/v1/config/staged`; `POST /api/v1/config/apply` solo separatamente. I campi non applicabili possono restare conservati. | `test_config_path_aware_field_visibility_outranks_advanced_rule`; test Direct/DSD chain |
| Config — staged-only / refresh | `dsp-save-staged-only`, `refresh-config`, `staged-msg` | `studio.js`: staged-only handler e refresh con protezione dirty | `PUT /api/v1/config/staged`; salva staged senza applicare. | `test_declared_routes_registry_has_no_duplicates_and_lists_component_uploads` e test di config staged |
| Config — controlli live e master | `apply-live-eq`, `apply-live-filter`, `apply-live-gain`, `apply-live-dither`, `apply-live-eq-auto`, `master-mute`, `master-volume`, `master-panic` | `studio.js`: `sendLiveControl`; `player_home.js`: `applyMasterGain`, mute/panic | `POST /api/v1/control`; ACK Engine richiesto; disabilitato nel Sandbox. Sono controlli live, non staged config. | Test di route/control e test di guardia Sandbox; copertura UX dedicata da completare |
| Config Advanced — CPU Scheduler | `cpu-capture`, `cpu-dsp`, `cpu-control`, priorità, `cpu-scheduler-validate/save/apply/rollback` | `studio.js`: `validateCpuScheduler`, `saveCpuScheduler`, `applyCpuScheduler`, `rollbackCpuScheduler` | `POST /api/v1/cpu-scheduler/validate`, `POST /api/v1/cpu-scheduler/apply`, `POST /api/v1/cpu-scheduler/rollback`; save staged distinto. CPU-only, Engine fermo, broker e snapshot rollback. | `test_cpu_scheduler_controls_are_advanced_only_in_system_workspace`; test API/CPU scheduler |
| Config Advanced — Component Manager | `component-upload-kind/file/button`, `developer-capture`, `developer-qualify`, `developer-promote` | `studio.js`: upload/import e Developer Mode handlers | `POST /api/v1/components/import`, `/components/select`, `/components/qualify`, `/components/promote`; token developer per operazioni privilegiate. | `test_official_component_package_is_selectable_and_uses_verified_import_route`; route registry test |
| Config — Multicanale wizard e one-touch | `mc-wizard-mode`, `mc-wizard-next/back`, `mc-standard-go`, `mc-onetouch-go`, `scene-scan` | `channel_mapper.js`: `mcWizardGo`, `oneTouchGo`, `renderStandardPath`, `runAutoscan` | Autoscan legge `GET /api/v1/mc-listener`; il mapper non effettua fetch diretto. Standard e One-Touch preparano lo stato; non attestano apply runtime. | `test_mc_standard_path_plain_language_contract`; `test_auto_detect_and_dynamic_matrix_predisposition_is_inactive_without_backend_routes`; `test_listening_intent_standard_entry_contract` |
| Config Advanced — channel mapper / matrix / format | `channel-format`, `channel-output-format`, `channel-matrix-mode`, `channel-decoder`, `channel-patchbay-assign-all/distributed`, `channel-patchbay-grid` | `channel_mapper.js`: `setFormat`, `setMatrixMode`, `setOutputFormat`, `setDecoder`, assign modes | Stato mapper client-side + capacità endpoint dichiarate da inventory; capacità non nota non diventa canale inventato. | `test_channel_mapper_predisposition_reuses_canonical_playback_inventory`; `test_forced_stereo_destination_downmix_contract_mc_route01` |
| Config Advanced — Room Stage / per-channel | `mc-room-stage`, `mc-speaker-inspector`, `mc-view-base/advanced`, tab DAC/matrix/xover/strips/agents | `room_stage.js`: `renderRoomStage`, `renderRoomInspector`, `renderAdvancedStudio` | Binding Patchbay MC locale/staged; non espone da solo runtime PEQ/FIR per canale, crossover live o drift live. `MC-CAL-01`, `MC-XOVER-01`, `MC-DRIFT-01` restano needs-verification. | `test_mc_room_stage_dec12_click_to_inspect_contract` |
| AudioLab — VU e Analyzer | `vu-enable/disable`, `scope-channel`, `scope-zoom`, `analyzer-enable/disable` | `studio.js`: `setVuEnabled`, `setAnalyzerMode`, `redrawAnalyzerFromCache` | Metriche input/output da runtime telemetry; `POST /api/v1/analyzer/mode`; nessuna metrica sintetica. | `test_lab_vu_meters_reuse_existing_peak_metrics`; `test_lazy_analyzer_gate_is_present` |
| AudioLab — Phase 5 | `phase5-run`, `phase5-refresh`, `phase5-report-list` | `studio.js`: run/refresh Phase 5 | `POST /api/v1/phase5/run`, feed report/status. | Route registry test; copertura specifica di interazione da completare |
| AudioLab — Sandbox WAV engine | `sandbox-engine-start/load/play/pause/stop/restart/route`, path WAV, candidate, headroom, EQ | `studio.js`: `sandboxEngineAction` | `GET /api/v1/simulation/engine`; `POST /api/v1/simulation/engine/{start,load,play,pause,stop,restart,route}`; renderer C++ file-based + preview browser, non callback realtime né device OS. | Route registry test; test Sandbox session/transport in suite generale |
| AudioLab Advanced — Virtual DAC Lab | `vdl-fir-submit`, `vdl-eq-submit`, `vdl-mod-submit`, `vdl-dither-submit`, `vdl-render-submit`, `vdl-render-cpp-submit`, `vdl-validate-submit`, `vdl-source-upload/register`, `vdl-digitize-submit`, `vdl-e30-submit/comp-submit` | `studio.js`: `vdlSubmit`, form-specific handlers, `persistVdlUiState` | `/api/v1/virtual-dac-lab/*`; parametri UI persistiti in localStorage; job/candidate/source restano separati e candidati in quarantena finché non qualificati/promossi. | Route registry test; component import test; VDL-specific functional test coverage da mappare |
| AudioLab Advanced — Test Observer | `test-active-runs`, `test-recent-runs`, `test-catalog`, `test-evidence-source` | feed renderer in `studio.js` | `GET /api/v1/test-observer` e fonti di evidenza. | Route registry test; QA observer coverage da completare |
| System — readiness/telemetry | `home-metrics-details`, `metric-engine/input/filter/cpu`, `overview-*`, `home-telemetry-details`, `telemetry-state` | `studio.js`: refresh e render status/telemetry | `GET /api/v1/health`, `/simulation`, `/capabilities`, `/status`, `/telemetry`, `/config`, `/advisor`, `/safety`. API healthy ≠ Engine online. | test route registry; workspace nav contract |
| System Advanced — Hardware Advisor / benchmark | `advisor-refresh`, `safety-state`, `safety-can-start`, `cpu-benchmark-run/refresh` | `studio.js`: `refreshAdvisor`, `startCpuBenchmark`, `refreshCpuBenchmark` | `GET /api/v1/advisor`, `/safety`, `/capabilities`; `POST /api/v1/benchmark/run`; preflight non sostituisce runtime. | `test_studio_server_declares_required_workspace_routes`; `test_workspace_page_registry_matches_reverse_mapping` |
| System Advanced — Engine config apply | `engine-config-apply`, `engine-apply`, `engine-apply-msg` | `studio.js`: `applyStaged` | `POST /api/v1/config/apply` solo Engine fermo; distinto da CPU Scheduler Apply e dai controlli live. | `test_engine_config_apply_is_advanced_only_in_system_workspace` |
| Navigazione / modalità Base-Advanced | workspace tabs, `data-goto`, `mobile-menu`, `mobile-nav-close`, `nav-backdrop` | `studio.js`: `renderWorkspaceTabs`, `activatePage`, `setUiMode` | Modalità salvata in `localStorage: chronaura-ui-mode`; VDL conserva stato UI e tab; VU conserva preferenza. Fallback a Rack quando la pagina diventa Advanced-only. | `test_all_four_workspaces_have_existing_unique_panels`, `test_workspace_page_registry_matches_reverse_mapping`, `test_mode_switch_updates_controls_and_falls_back_to_rack_base`, `test_workspace_tabs_are_labeled_and_link_to_their_panels` |

### 8.1 Differenze semantiche da non fondere
1. **Config DSP Apply**: `PUT /config/staged` salva la configurazione; `POST /config/apply` la applica tramite broker con Engine fermo.
2. **Engine Apply**: azione di control plane esposta in System Advanced, usa lo stesso endpoint config/apply ma un diverso punto d'ingresso/contesto di controllo. Prima di accorpare va verificato se la semantica UI e le precondizioni sono identiche; l'endpoint non è un motivo sufficiente per eliminarne uno.
3. **CPU Scheduler Apply/Rollback**: endpoint e payload dedicati, broker CPU-only, Engine fermo, snapshot separato. Non è intercambiabile con DSP Apply.
4. **Patchbay fisica**: persiste connessioni di porte fisiche. **ALSA endpoint apply**: selezione/staging capture/playback e applicazione controllata config/Engine. **Patchbay DSP Sandbox**: grafo virtuale isolato. Non accorpare i tre percorsi sotto un'unica azione senza mantenere chiaramente il tipo di routing.
5. **Live controls**: `POST /control` con ACK runtime; non equivalgono a modifiche staged né a un apply.

### 8.2 Storage e stato da preservare
- `localStorage: chronaura-ui-mode` — modalità Base/Advanced.
- `localStorage: chronaura-vu-enabled` — preferenza VU.
- `localStorage: chronaura-vdl-active-tab-rev-s` e chiave VDL UI state — tab e parametri UI Virtual DAC Lab.
- `localStorage: chronaura_external_devices_v1` — device esterni Patchbay.
- Stato dirty/selection degli endpoint nel modello `ChronauraEndpoints`; il refresh non deve cancellare staged o selezioni utente.
- Stato Sandbox, config staged reale, config staged simulata, config applicata, runtime status e risultati di job sono domini distinti; non collassarli in un singolo stato "attivo".

### 8.3 Copertura e limiti della matrice
- La matrice mappa le principali famiglie di funzioni e i controlli dominanti; non è ancora una lista esaustiva di ogni singolo input interno a VDL, ogni campo della matrice multicanale e ogni sottoazione generata dinamicamente.
- La suite `test_workspace_navigation_contract.py` contiene contratti di navigazione, route, visibilità, routing e alcuni controlli MC/AudioLab. Non è una prova osservata con operatore umano e non dimostra tutte le azioni end-to-end.
- Nessun test è stato eseguito in questo checkpoint. La matrice è una mappa statica da usare per il prossimo audit dei contratti e dei test.
- Nessuna funzione è stata classificata come RIDONDANTE e nessun codice operativo è stato modificato.
