# GUI-06 — Inventario statico controlli, handler e API Studio

**Data:** 18 dicembre 2026  
**Baseline:** branch `main` al momento della lettura; documento di censimento, non modifica runtime.  
**Relazione:** completa `GUI-06_FUNCTIONAL_UX_SPEC_2026-12-18.md`, sezione G1.  
**Sorgenti:** `studio/index.html`, `studio/server.py`, `studio/assets/js/studio.js`, `player_home.js`, `channel_mapper.js`, `physical_patchbay.js`, `multichannel/room_stage.js`, `studio/controllers/virtual_dac_lab.py`, `studio/controllers/config_apply.py`.

## 1. Conteggio baseline

- **574 ID DOM statici univoci** in `studio/index.html`.
- **553 ID** ricondotti alle dieci sezioni pagina elencate sotto.
- **21 ID globali** fuori dalle sezioni pagina.
- **50 path API letterali** rilevati in `studio/server.py`.
- Questo censimento non include i nodi creati dinamicamente a runtime né gli ID/attributi costruiti con template string. Questi sono elencati separatamente al §4.
- Il numero di ID è una baseline di markup, non il numero di funzioni: alcuni ID sono output/status, altri controlli, alcuni contenitori.

## 2. Inventario ID per pagina

### page-overview — 24 ID

`page-overview`, `player-home`, `listening-intent`, `intent-music`, `intent-film`, `intent-note`, `engine-stop-top`, `engine-start-top`, `rack-multichannel-toggle`, `home-preset`, `home-dsp-toggle`, `home-open-dsp-editor`, `home-mod-state`, `home-active-profile`, `home-mc-profile`, `home-next-steps`, `home-sandbox-badge`, `home-next-steps-list`, `home-next-steps-hint`, `chain-state`, `chain`, `chain-bypassed`, `nodeinfo`, `chain-quality`

### page-dsp — 135 ID

`page-dsp`, `dsp-config-card`, `dsp-form`, `path-mode`, `eq-select`, `eq-base-state`, `filter-select`, `fir-base-state`, `mod-select`, `mod-base-state`, `output-mode`, `pcm-format`, `dither-select`, `dither-base-state`, `gain-input`, `drift-select`, `eq-auto-select`, `direct-eq`, `direct-asrc`, `direct-clock-monitor`, `capture-rate`, `capture-rate-negotiated`, `pcm-direct-rate`, `pcm-direct-bits`, `path-note`, `dsp-save-staged-only`, `refresh-config`, `staged-msg`, `live-eq`, `live-filter`, `live-gain`, `live-dither`, `live-eq-auto`, `apply-live-eq`, `apply-live-filter`, `apply-live-gain`, `apply-live-dither`, `apply-live-eq-auto`, `live-msg`, `master-bar`, `master-mute`, `master-volume`, `master-volume-value`, `master-panic`, `master-bar-message`, `scene-card`, `scene-state`, `scene-setup-steps`, `mc-standard`, `mc-standard-detected`, `mc-standard-proposed`, `mc-standard-go`, `mc-standard-hint`, `mc-onetouch`, `mc-onetouch-go`, `mc-onetouch-state`, `mc-advanced`, `mc-wizard`, `mc-wizard-mode`, `mc-wizard-nav`, `mc-wizard-back`, `mc-wizard-step-label`, `mc-wizard-next`, `mc-wizard-note`, `mc-wizard-summary`, `scene-target-note`, `channel-mapper-details`, `channel-mapper-summary`, `channel-mapper-card`, `channel-format`, `channel-output-format`, `channel-input-stream-badge`, `channel-matrix-mode`, `channel-decoder`, `channel-dolby`, `channel-matrix-plan`, `channel-mapper-slots`, `channel-patchbay`, `channel-patchbay-mode`, `channel-patchbay-functions`, `patchbay-sel-front`, `patchbay-sel-center`, `patchbay-sel-lfe`, `patchbay-sel-surround`, `patchbay-sel-rear`, `channel-patchbay-assign-all`, `channel-patchbay-assign-distributed`, `channel-patchbay-grid`, `patchbay-master-note`, `channel-patchbay-state`, `patchbay-mc-detail-note`, `channel-mapper-message`, `scene-format`, `scene-dolby`, `scene-targets`, `scene-dolby-note`, `scene-capacity-note`, `scene-stereo-guide`, `scene-scan-note`, `scene-scan`, `scene-multichannel-light-note`, `mc-room`, `mc-view-base`, `mc-view-advanced`, `mc-room-stage-wrap`, `mc-room-stage`, `mc-room-state`, `mc-speaker-inspector`, `mc-inspector-title`, `mc-inspector-note`, `mc-inspector-body`, `mc-advanced-studio`, `mc-back-to-room`, `mc-adv-tab-dac`, `mc-adv-tab-matrix`, `mc-adv-tab-xover`, `mc-adv-tab-strips`, `mc-adv-tab-agents`, `mc-adv-panel-dac`, `mc-dac-sync-state`, `mc-dac-cards`, `mc-adv-panel-matrix`, `mc-adv-panel-xover`, `mc-xover-state`, `mc-xover-curve`, `mc-adv-panel-strips`, `mc-strips-state`, `mc-channel-strips`, `mc-adv-panel-agents`, `scene-baricentro`, `scene-map`, `scene-plan`, `scene-save-note`, `channel-zone-dsp-card`, `channel-zone-dsp`

### page-devices — 77 ID

`page-devices`, `devices-refresh`, `patchbay-input`, `simulation-input-note`, `capture-endpoint-label`, `capture-endpoint-select`, `input-device`, `input-backend`, `input-dev`, `input-lock`, `capture-device-state`, `save-capture-device`, `save-capture-device-staged`, `capture-device-message`, `input-rate`, `input-format`, `input-channels`, `input-errors`, `patchbay-output`, `simulation-output-note`, `playback-endpoint-label`, `playback-endpoint-select`, `output-device`, `output-dev`, `output-mode-config`, `playback-device-state`, `save-playback-device`, `save-playback-device-staged`, `playback-device-message`, `patchbay-sync-note`, `output-rate`, `output-format`, `output-channels`, `output-errors`, `patchbay-advanced`, `devices-diag-details`, `devices-count`, `devices-scan-mode`, `devices-pcm-probe`, `devices-note`, `devices-list`, `physical-patchbay`, `physical-mode-simple`, `physical-mode-advanced`, `physical-simple`, `physical-source`, `physical-destination`, `physical-check`, `physical-simple-summary`, `physical-advanced`, `physical-clear`, `physical-device-board`, `patchbay-tech-details`, `alsa-routing-panel`, `rack-ports-board`, `rack-capture`, `rack-capture-info`, `rack-playback`, `rack-playback-info`, `rack-route-summary`, `rack-refresh`, `rack-stage`, `rack-apply`, `rack-status`, `physical-result`, `physical-inspector`, `sandbox-routing-details`, `patchbay-card`, `patchbay-source`, `patchbay-destination`, `patchbay-rate`, `patchbay-state`, `patchbay-validation`, `patchbay-save`, `patchbay-apply`, `patchbay-stop`, `patchbay-runtime-state`

### page-profiles — 5 ID

`page-profiles`, `profile-filters`, `profile-eq`, `profile-modulators`, `profile-other`

### page-components — 20 ID

`page-components`, `components-refresh`, `components-available`, `components-imported`, `component-upload-kind`, `component-upload-file`, `component-upload-button`, `component-upload-message`, `developer-token`, `developer-target-state`, `developer-capture`, `developer-message`, `developer-qualify-kind`, `developer-qualify-id`, `developer-report-file`, `developer-qualify`, `developer-promote-kind`, `developer-promote-id`, `developer-promote`, `components-message`

### page-advisor — 28 ID

`page-advisor`, `advisor-refresh`, `advisor-config-evaluation`, `advisor-overall`, `safety-state`, `safety-can-start`, `advisor-cpu`, `advisor-isa`, `advisor-memory`, `advisor-checks`, `safety-pill`, `safety-blockers`, `safety-warnings`, `cpu-benchmark-card`, `cpu-benchmark-state`, `cpu-benchmark-run`, `cpu-benchmark-refresh`, `cpu-bench-p99`, `cpu-bench-deadline`, `cpu-bench-cycles`, `cpu-bench-counter`, `cpu-bench-simd`, `cpu-bench-isa`, `cpu-bench-duration`, `cpu-bench-runs`, `cpu-benchmark-detail`, `cpu-benchmark-message`, `advisor-audio`

### page-lab — 65 ID

`page-lab`, `vu-state`, `vu-note`, `vu-enable`, `vu-disable`, `vu-panel`, `vu-stereo-meters`, `vu-left`, `vu-left-in`, `vu-left-out`, `vu-right`, `vu-right-in`, `vu-right-out`, `vu-mc-meters`, `vu-output-note`, `analyzer-card`, `analyzer-state`, `analyzer-note`, `scope-channel`, `scope-zoom`, `analyzer-enable`, `analyzer-disable`, `scope-input-meta`, `scope-output-meta`, `scope-overlay`, `scope-output-note`, `scope-sequence`, `scope-drops`, `scope-residual`, `phase5-qualification-card`, `phase5-overall`, `phase5-run`, `phase5-refresh`, `phase5-report-list`, `phase5-detail`, `phase5-message`, `lab-input-peak`, `lab-output-peak`, `lab-clips`, `lab-drift`, `lab-config-state`, `lab-config-eq`, `lab-config-fir`, `lab-config-mod`, `lab-config-nr`, `home-sandbox-details`, `sandbox-transport-card`, `sandbox-engine-state`, `sandbox-wav-path`, `sandbox-filter-id`, `sandbox-headroom`, `sandbox-eq`, `sandbox-engine-start`, `sandbox-engine-load`, `sandbox-engine-play`, `sandbox-engine-pause`, `sandbox-engine-stop`, `sandbox-engine-restart`, `sandbox-engine-route`, `sandbox-transport-state`, `sandbox-render-state`, `sandbox-dsp-state`, `sandbox-pcm-sink-state`, `sandbox-audio-preview`, `sandbox-engine-message`

### page-system — 87 ID

`page-system`, `home-metrics-details`, `metric-engine`, `metric-engine-foot`, `metric-input`, `metric-input-foot`, `metric-filter`, `metric-filter-foot`, `metric-cpu`, `metric-cpu-foot`, `overview-mode-state`, `overview-input`, `overview-output`, `overview-mode`, `overview-filter`, `overview-dither`, `overview-modulator`, `overview-eq`, `overview-rates`, `overview-pcm-input`, `overview-pcm-requested`, `overview-pcm-output`, `overview-pcm-match`, `overview-processing`, `overview-source-state`, `dsp-filter-config`, `dsp-filter-size`, `dsp-filter-delay`, `dsp-filter-stop`, `dsp-eq-config`, `dsp-eq-state`, `dsp-output-mode`, `dsp-profile`, `dsp-headroom`, `dsp-sample-integrity`, `dsp-clock-integrity`, `home-telemetry-details`, `telemetry-state`, `dsp-load`, `dsp-gap`, `host-cpu`, `xrun-count`, `timing-block-budget`, `timing-dsp`, `timing-dsd`, `timing-audio`, `timing-deadlines`, `timing-window`, `clock-source`, `clock-destination`, `fifo-fill`, `clock-drift`, `asrc-ratio`, `clock-errors`, `clock-sync-mode`, `system-os`, `system-cpu`, `system-arch`, `system-threads`, `system-audio-inventory`, `isa-sse2`, `isa-sse41`, `isa-sse42`, `isa-avx`, `isa-avx2`, `isa-fma`, `thread-scheduler-state`, `thread-topology`, `thread-capture`, `thread-dsp`, `thread-control`, `thread-isolation`, `thread-load-telemetry`, `thread-placement-note`, `cpu-capture`, `cpu-dsp`, `cpu-control`, `cpu-capture-priority`, `cpu-dsp-priority`, `cpu-scheduler-validate`, `cpu-scheduler-save`, `cpu-scheduler-apply`, `cpu-scheduler-rollback`, `cpu-scheduler-message`, `engine-config-apply`, `engine-apply`, `engine-apply-msg`

### page-tests — 13 ID

`page-tests`, `test-active-count`, `test-last-state`, `test-last-name`, `test-reported-pass`, `test-open-count`, `test-observer-state`, `test-active-runs`, `test-recent-runs`, `test-evidence-source`, `test-catalog`, `test-observer-updated`, `test-observer-error`

### page-virtual — 99 ID

`page-virtual`, `vdl-worker-state`, `vdl-engine-state`, `vdl-active-jobs`, `vdl-workspace`, `vdl-refresh`, `vdl-worker-note`, `vdl-count-fir`, `vdl-count-eq`, `vdl-count-mod`, `vdl-count-other`, `vdl-tab-design`, `vdl-tab-bench`, `vdl-tab-reference`, `vdl-tab-dac`, `vdl-panel-design`, `vdl-fir-preset`, `vdl-fir-os`, `vdl-fir-taps`, `vdl-fir-rate`, `vdl-fir-phase`, `vdl-fir-atten`, `vdl-fir-stop`, `vdl-fir-name`, `vdl-fir-submit`, `vdl-fir-message`, `vdl-eq-measurement`, `vdl-eq-target`, `vdl-eq-rate`, `vdl-eq-bands`, `vdl-eq-submit`, `vdl-eq-message`, `vdl-eq-manual-name`, `vdl-eq-manual-rate`, `vdl-eq-manual-bands`, `vdl-eq-add-band`, `vdl-eq-manual-submit`, `vdl-eq-manual-message`, `vdl-mod-label`, `vdl-mod-topology`, `vdl-mod-order`, `vdl-mod-rates`, `vdl-mod-coeffs`, `vdl-mod-notes`, `vdl-mod-submit`, `vdl-mod-message`, `vdl-panel-bench`, `vdl-dither-type`, `vdl-dither-samples`, `vdl-dither-seed`, `vdl-dither-submit`, `vdl-dither-message`, `vdl-render-input`, `vdl-render-candidate`, `vdl-render-headroom`, `vdl-cpp-eq`, `vdl-cpp-bits`, `vdl-cpp-dither`, `vdl-render-submit`, `vdl-render-cpp-submit`, `vdl-render-message`, `vdl-validate-id`, `vdl-validate-submit`, `vdl-validate-message`, `vdl-panel-reference`, `vdl-source-file`, `vdl-source-upload`, `vdl-source-upload-message`, `vdl-source-path`, `vdl-source-url`, `vdl-source-publisher`, `vdl-source-author`, `vdl-source-notes`, `vdl-source-register`, `vdl-source-message`, `vdl-source-list`, `vdl-digitize-source`, `vdl-digitize-box`, `vdl-digitize-rgb`, `vdl-digitize-xmin`, `vdl-digitize-xmax`, `vdl-digitize-ymin`, `vdl-digitize-ymax`, `vdl-digitize-scale`, `vdl-digitize-tolerance`, `vdl-digitize-submit`, `vdl-digitize-message`, `vdl-panel-dac`, `vdl-e30-rate`, `vdl-e30-submit`, `vdl-e30-message`, `vdl-e30-csv`, `vdl-e30-meta`, `vdl-e30-boost`, `vdl-e30-taps`, `vdl-e30-comp-submit`, `vdl-e30-comp-message`, `vdl-job-list`, `vdl-candidate-list`

### ID globali — 21

`studio-sidebar`, `mobile-nav-close`, `nav`, `side-dot`, `side-state`, `side-note`, `nav-backdrop`, `mobile-menu`, `crumb`, `hud-bell`, `hud-count`, `simulation-toggle`, `simulation-pill`, `status-badge`, `status-badge-dot`, `api-pill`, `status-badge-detail`, `platform-pill`, `modes`, `hud-region`, `workspace-tabs`

## 3. API rilevate in server.py

L'elenco è la baseline dei path letterali nel dispatcher server; per metodi, payload, status code e precondizioni fare riferimento al dispatcher/controller e a `studio/CONTROL_API.md`. I path con suffisso dinamico sono pattern, non endpoint indipendenti.

- `/api/v1/advisor`
- `/api/v1/analyzer`
- `/api/v1/analyzer/mode`
- `/api/v1/benchmark`
- `/api/v1/benchmark/run`
- `/api/v1/capabilities`
- `/api/v1/components`
- `/api/v1/components/import`
- `/api/v1/components/import-official`
- `/api/v1/components/promote`
- `/api/v1/components/qualify`
- `/api/v1/components/select`
- `/api/v1/components/upload`
- `/api/v1/config`
- `/api/v1/config/apply`
- `/api/v1/config/staged`
- `/api/v1/control`
- `/api/v1/cpu-scheduler/apply`
- `/api/v1/cpu-scheduler/rollback`
- `/api/v1/cpu-scheduler/validate`
- `/api/v1/developer/hardware-target/capture`
- `/api/v1/developer/status`
- `/api/v1/devices`
- `/api/v1/engine/restart`
- `/api/v1/engine/start`
- `/api/v1/engine/stop`
- `/api/v1/hardware/target`
- `/api/v1/health`
- `/api/v1/mc-listener`
- `/api/v1/patchbay`
- `/api/v1/patchbay/apply`
- `/api/v1/patchbay/staged`
- `/api/v1/patchbay/stop`
- `/api/v1/phase5`
- `/api/v1/phase5/run`
- `/api/v1/physical-patchbay/connections`
- `/api/v1/physical-patchbay/ports`
- `/api/v1/physical-patchbay/validate`
- `/api/v1/profiles`
- `/api/v1/safety`
- `/api/v1/simulation`
- `/api/v1/simulation/engine/`
- `/api/v1/status`
- `/api/v1/telemetry`
- `/api/v1/test-observer`
- `/api/v1/virtual-dac-lab/candidates`
- `/api/v1/virtual-dac-lab/health`
- `/api/v1/virtual-dac-lab/jobs`
- `/api/v1/virtual-dac-lab/sources`
- `/api/v1/virtual-dac-lab/sources/upload`

### Controller VDL — sottoroute esplicite

- GET health, jobs, candidates, sources.
- GET `/jobs/{job_id}`, `/jobs/{job_id}/log`.
- GET `/renders/{filename}`, `/exports/{filename}`.
- POST `/sources/upload`, `/jobs`, `/jobs/{job_id}/cancel`.
- Job submit restituisce 202; upload valido 201; input invalido 400; worker occupato/conflitto 409; risorse assenti 404. Upload sorgenti resta inbox-only/quarantena; job/candidate/render/export restano entità distinte.

### Controller configurazione/Engine/CPU

- `/config/staged` per staged; `/config/apply` per applicazione configurazione.
- `/cpu-scheduler/validate`, `/cpu-scheduler/apply`, `/cpu-scheduler/rollback` per il ciclo CPU dedicato.
- `/engine/start`, `/engine/stop`, `/engine/restart` per lifecycle Engine.
- Non accorpare queste azioni nella UI sotto un generico Apply.

## 4. Controlli dinamici non enumerabili dal solo HTML statico

| Area | Generazione/handler osservati | Requisito di parità |
|---|---|---|
| Player Home | `ChronauraPlayerHome.bind`, `setProcessingMode`, `setPreset`, quick routes, master gain/mute/panic | intenti, preset, stato e controlli master non perdono binding |
| Channel Mapper | `ChronauraChannelMapper.bind`; render dinamico slot, endpoint, assegnazioni, funzioni e zone | capability canoniche, slot univoci, stato incompleto fail-closed |
| MC wizard | `mcWizardGo`, `oneTouchGo`, `renderStandardPath`, `runAutoscan` | wizard solo in MC; proposta/staged distinta da apply; destinazione forzata preservata o dichiarata |
| Room Stage | SVG speaker/zone objects, inspector, sliders e tab Advanced | modello locale chiaramente distinto da readback/runtime |
| Patchbay fisica | nodi porta/cavo, drag/drop, inspector, aggiunta/rimozione dispositivi e connessioni | persistenza e mapping accessibili anche senza drag/drop; tastiera/focus |
| Rack endpoints | tiles e selettori capture/playback creati da inventory | refresh non distruttivo e staged/selection preservati |
| Virtual DAC Lab | job rows, cancel, log/download/preview, manual EQ bands, tabs e candidate actions | job lifecycle, provenance, quarantine, render/export e cancel |
| Test Observer / Phase5 | righe recenti/attive e report generati dal feed | nessun risultato dedotto dal solo contatore o label |
| Pipeline graph | nodi cliccabili generati in base alla catena | selezione accessibile, dettagli coerenti con il modello |

## 5. Mappa dei moduli principali

| Modulo | Responsabilità/handler principali | Pagine/famiglie |
|---|---|---|
| `studio.js` | orchestrazione API, refresh, rendering, config, live controls, Engine, CPU Scheduler, Analyzer/VU, Phase5, VDL, Test Observer, nav Base/Advanced | tutte le workspace |
| `player_home.js` | intenti, preset, stato catena, master gain/mute/panic, quick routes, modalità Stereo/MC | Rack |
| `channel_mapper.js` | formati/layout, matrice, decoder, wizard, One-Touch/Standard, autoscan, Patchbay MC, assegnazioni, zone | Rack Advanced / Config MC |
| `physical_patchbay.js` | porte fisiche, connessioni, drag/drop, inspector, Rack stage/apply, device esterni | Rack Advanced |
| `room_stage.js` | rappresentazione stanza, speaker inspector, zone, pannelli DAC/matrix/xover/strips/agents | Rack Advanced |
| `virtual_dac_lab.py` | GET/POST VDL, upload, job, cancel, log, render, export, candidates, sources | AudioLab Advanced |
| `config_apply.py` | staged, validazione/apply configurazione, CPU Scheduler e lifecycle protetto | Config/System |

## 6. Event binding espliciti rilevati

### `studio.js`

- DSP: `path-mode`, `output-mode`, `pcm-format`, `dsp-form`, `dsp-save-staged-only`, `refresh-config`.
- Endpoint: capture/playback select, blur, save, save staged-only.
- Live: EQ, filter, gain, dither, EQ-auto.
- Components: upload, hardware-target capture, qualify, promote, refresh.
- Patchbay DSP: save staged, apply, stop.
- AudioLab: Phase5 run/refresh, Sandbox Engine start/load/play/pause/stop/restart/route, VU, Analyzer.
- System: Advisor, devices refresh, CPU benchmark, CPU validate/save/apply/rollback, Engine start/stop/apply.
- Navigation: mobile menu, page/goto, mode Base/Advanced, workspace tabs, pipeline node selection.
- VDL: FIR, EQ, modulator, dither, E30 audit/compensation, reference register/upload/digitize, render native/C++, validation, job cancel, manual EQ bands, tabs e form persistence.

### `player_home.js`

Intenti Musica/Film-TV; preset DSP; DSP toggle; accesso editor DSP e routing; master gain/mute/panic; quick route; modalità multicanale.

### `channel_mapper.js`

Format/matrix/output/decoder/Dolby; autoscan; wizard mode/next/back; One-Touch/Standard; Patchbay mode, assign-all/distributed, playback inventory refresh; selettori e slider generati dinamicamente.

### `physical_patchbay.js`

Port click, drag/drop, drop connections, create/delete device/port/connection, rack refresh/stage/apply, capture/playback changes, simple/advanced mode, validate/clear. Il drag/drop non può essere l'unica modalità d'interazione.

### `room_stage.js`

Speaker click/double-click/keyboard; inspector; slider zone; Base/Advanced view; tab DAC/matrix/xover/strips/agents; refresh su cambio formato.

## 7. Storage UI osservato

- `chronaura-ui-mode`
- `chronaura-vdl-active-tab-rev-s`
- `chronaura-vu-enabled`
- `chronaura_external_devices_v1`

La matrice di parità deve inoltre conservare lo stato dirty e la selezione endpoint gestiti dal modello `ChronauraEndpoints`, lo stato staged e le preferenze/parametri VDL persistiti. Verificare chiavi aggiuntive in moduli e test prima di ogni migrazione; non rinominare storage senza schema/versione e test.

## 8. Gap residui di G1 — dichiarati, non occultati

1. Il markup statico ha 574 ID; per completare G1 va classificato ciascun ID come input/azione/output/status/container e collegato alla funzione/contratto specifico. L'elenco qui sopra consente il censimento, ma non attribuisce a ogni singolo ID un payload.
2. Va verificata la corrispondenza tra ogni path API, metodo HTTP, schema payload, status/errori, auth/safety e test dedicato. L'elenco dei path non sostituisce la review dei controller.
3. I controlli dinamici devono essere catturati da snapshot browser per ogni stato: Base/Advanced, Stereo/MC, VDL tab, job states, Patchbay, error states e responsive.
4. Le route server non devono essere inferite solo da stringhe JS: il dispatcher e i controller sono la fonte normativa.
5. Il documento è ricognizione statica da `main`; nessuna suite è stata eseguita per produrlo. Nessuna funzione è dichiarata PASS o ridondante.

## 9. Regola per chiudere G1

G1 si chiude soltanto quando una matrice machine-readable o tabellare contiene per ogni controllo attivo: `dom_id`, tipo (input/action/output/status/container), workspace/pagina, modalità Base/Advanced, handler/modulo, metodo+endpoint o motivo dell'assenza API, payload/schema, storage, precondizioni, errori, test e prova browser. Ogni controllo generato dinamicamente deve avere una factory/selector identificabile e almeno un test di stato. La lista di ID di questo documento è l'inventario iniziale, non la prova che tale matrice completa sia già chiusa.
