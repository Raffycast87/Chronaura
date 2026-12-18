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


## 10. Registro completo dei 574 ID statici

Classificazione automatica del tag HTML, pagina di appartenenza (sezione `page-*` più vicina), attributo `type`, presenza della classe `advanced-only` e riferimenti letterali nei cinque moduli JS ispezionati. I riferimenti sono indicativi e non equivalgono a prova di binding o copertura test; gli ID senza riferimento JS possono essere contenitori, output, hook CSS o controlli gestiti da binding generici/delegati.

| ID | Pagina | Elemento | Tipo | Classe UX | Riferimenti JS |
|---|---|---|---|---|---|
| `studio-sidebar` | `global` | `aside` | — / contenitore/stato | non marcato | — |
| `mobile-nav-close` | `global` | `button` | button / controllo | non marcato | `studio.js:1641`, `studio.js:1645` |
| `nav` | `global` | `nav` | — / contenitore/stato | non marcato | — |
| `side-dot` | `global` | `span` | — / contenitore/stato | non marcato | `studio.js:27`, `studio.js:30` |
| `side-state` | `global` | `span` | — / contenitore/stato | non marcato | `studio.js:30` |
| `side-note` | `global` | `small` | — / contenitore/stato | non marcato | `studio.js:30`, `studio.js:146`, `studio.js:1378`, `studio.js:1402` |
| `nav-backdrop` | `global` | `button` | button / controllo | non marcato | `studio.js:1638`, `studio.js:1646` |
| `mobile-menu` | `global` | `button` | button / controllo | non marcato | `studio.js:1636`, `studio.js:1644` |
| `crumb` | `global` | `b` | — / contenitore/stato | non marcato | `studio.js:1653` |
| `hud-bell` | `global` | `button` | button / controllo | non marcato | — |
| `hud-count` | `global` | `span` | — / contenitore/stato | non marcato | — |
| `simulation-toggle` | `global` | `button` | button / controllo | non marcato | `studio.js:37`, `studio.js:138`, `studio.js:1471` |
| `simulation-pill` | `global` | `span` | — / contenitore/stato | non marcato | `studio.js:37` |
| `status-badge` | `global` | `button` | button / controllo | non marcato | `player_home.js:274` |
| `status-badge-dot` | `global` | `span` | — / contenitore/stato | non marcato | `studio.js:27`, `studio.js:30` |
| `api-pill` | `global` | `span` | — / contenitore/stato | non marcato | `studio.js:30`, `studio.js:1402`, `player_home.js:16`, `player_home.js:326` |
| `status-badge-detail` | `global` | `span` | — / contenitore/stato | non marcato | `player_home.js:12` |
| `platform-pill` | `global` | `span` | — / contenitore/stato | non marcato | `studio.js:800` |
| `modes` | `global` | `div` | — / contenitore/stato | non marcato | — |
| `hud-region` | `global` | `div` | — / contenitore/stato | non marcato | — |
| `workspace-tabs` | `global` | `nav` | — / contenitore/stato | non marcato | `studio.js:1651` |
| `page-overview` | `global` | `section` | — / contenitore/stato | non marcato | — |
| `player-home` | `page-overview` | `div` | — / contenitore/stato | non marcato | — |
| `listening-intent` | `page-overview` | `div` | — / contenitore/stato | non marcato | — |
| `intent-music` | `page-overview` | `button` | button / controllo | non marcato | `player_home.js:109`, `player_home.js:324` |
| `intent-film` | `page-overview` | `button` | button / controllo | non marcato | `player_home.js:109`, `player_home.js:325` |
| `intent-note` | `page-overview` | `span` | — / contenitore/stato | non marcato | — |
| `engine-stop-top` | `page-overview` | `button` | button / controllo | non marcato | `studio.js:40`, `studio.js:1240`, `studio.js:1479`, `player_home.js:311` |
| `engine-start-top` | `page-overview` | `button` | button / controllo | non marcato | `studio.js:40`, `studio.js:1239`, `studio.js:1479` |
| `rack-multichannel-toggle` | `page-overview` | `button` | button / controllo | non marcato | `player_home.js:96`, `player_home.js:320` |
| `home-preset` | `page-overview` | `select` | — / controllo | non marcato | `player_home.js:22`, `player_home.js:286` |
| `home-dsp-toggle` | `page-overview` | `button` | button / controllo | non marcato | `player_home.js:22`, `player_home.js:287` |
| `home-open-dsp-editor` | `page-overview` | `button` | button / controllo | non marcato | `player_home.js:289` |
| `home-mod-state` | `page-overview` | `span` | — / contenitore/stato | non marcato | `player_home.js:38` |
| `home-active-profile` | `page-overview` | `div` | — / contenitore/stato | non marcato | `player_home.js:31` |
| `home-mc-profile` | `page-overview` | `div` | — / contenitore/stato | non marcato | `player_home.js:119` |
| `home-next-steps` | `page-overview` | `div` | — / contenitore/stato | non marcato | — |
| `home-sandbox-badge` | `page-overview` | `span` | — / contenitore/stato | non marcato | — |
| `home-next-steps-list` | `page-overview` | `ol` | — / contenitore/stato | non marcato | — |
| `home-next-steps-hint` | `page-overview` | `p` | — / contenitore/stato | non marcato | — |
| `chain-state` | `page-overview` | `span` | — / contenitore/stato | non marcato | `studio.js:551`, `studio.js:552`, `studio.js:673`, `studio.js:703` |
| `chain` | `page-overview` | `div` | — / contenitore/stato | non marcato | `studio.js:440`, `studio.js:1660` |
| `chain-bypassed` | `page-overview` | `div` | — / contenitore/stato | non marcato | `studio.js:440`, `studio.js:1660` |
| `nodeinfo` | `page-overview` | `span` | — / contenitore/stato | non marcato | `studio.js:461`, `studio.js:462`, `studio.js:463`, `studio.js:464` |
| `chain-quality` | `page-overview` | `span` | — / contenitore/stato | non marcato | `studio.js:551`, `studio.js:552`, `studio.js:673`, `studio.js:703` |
| `page-dsp` | `page-overview` | `section` | — / contenitore/stato | non marcato | — |
| `dsp-config-card` | `page-dsp` | `div` | — / contenitore/stato | non marcato | — |
| `dsp-form` | `page-dsp` | `form` | — / form | non marcato | `studio.js:247`, `studio.js:1260`, `studio.js:1429`, `studio.js:1441` |
| `path-mode` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:35`, `studio.js:227`, `studio.js:241`, `studio.js:253` |
| `eq-select` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:199`, `studio.js:202`, `studio.js:255`, `studio.js:337` |
| `eq-base-state` | `page-dsp` | `small` | — / contenitore/stato | non marcato | `studio.js:294` |
| `filter-select` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:208`, `studio.js:210`, `studio.js:211`, `studio.js:232` |
| `fir-base-state` | `page-dsp` | `small` | — / contenitore/stato | non marcato | `studio.js:295` |
| `mod-select` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:195`, `studio.js:233`, `studio.js:234`, `studio.js:277` |
| `mod-base-state` | `page-dsp` | `small` | — / contenitore/stato | non marcato | `studio.js:236`, `studio.js:280` |
| `output-mode` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:219`, `studio.js:225`, `studio.js:228`, `studio.js:229` |
| `pcm-format` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:266`, `studio.js:1411`, `studio.js:1417` |
| `dither-select` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:241`, `studio.js:268`, `studio.js:1417` |
| `dither-base-state` | `page-dsp` | `small` | — / contenitore/stato | non marcato | `studio.js:237` |
| `gain-input` | `page-dsp` | `input` | number / controllo | non marcato | `studio.js:256`, `studio.js:1417` |
| `drift-select` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:257`, `studio.js:1417` |
| `eq-auto-select` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:270`, `studio.js:1417` |
| `direct-eq` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:199`, `studio.js:202`, `studio.js:230`, `studio.js:258` |
| `direct-asrc` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:231`, `studio.js:259`, `studio.js:1418`, `studio.js:1419` |
| `direct-clock-monitor` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:260`, `studio.js:1418`, `studio.js:1419` |
| `capture-rate` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:261`, `studio.js:709`, `studio.js:1418`, `studio.js:1419` |
| `capture-rate-negotiated` | `page-dsp` | `small` | — / contenitore/stato | non marcato | `studio.js:709` |
| `pcm-direct-rate` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:262`, `studio.js:1420` |
| `pcm-direct-bits` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:263`, `studio.js:1420` |
| `path-note` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `studio.js:235` |
| `dsp-save-staged-only` | `page-dsp` | `button` | button / controllo | Advanced-only | `studio.js:1259`, `studio.js:1435` |
| `refresh-config` | `page-dsp` | `button` | button / controllo | non marcato | `studio.js:1440` |
| `staged-msg` | `page-dsp` | `span` | — / contenitore/stato | non marcato | `studio.js:143`, `studio.js:146`, `studio.js:296`, `studio.js:297` |
| `live-eq` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:272`, `studio.js:675`, `studio.js:1452` |
| `live-filter` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:209`, `studio.js:675`, `studio.js:1453` |
| `live-gain` | `page-dsp` | `input` | number / controllo | non marcato | `studio.js:273`, `studio.js:675`, `studio.js:1454`, `player_home.js:247` |
| `live-dither` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:269`, `studio.js:675`, `studio.js:1455` |
| `live-eq-auto` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:271`, `studio.js:675`, `studio.js:1456` |
| `apply-live-eq` | `page-dsp` | `button` | button / controllo | non marcato | `studio.js:1452` |
| `apply-live-filter` | `page-dsp` | `button` | button / controllo | non marcato | `studio.js:1453` |
| `apply-live-gain` | `page-dsp` | `button` | button / controllo | non marcato | `studio.js:1454`, `player_home.js:247`, `player_home.js:257` |
| `apply-live-dither` | `page-dsp` | `button` | button / controllo | non marcato | `studio.js:241`, `studio.js:1455` |
| `apply-live-eq-auto` | `page-dsp` | `button` | button / controllo | non marcato | `studio.js:1456` |
| `live-msg` | `page-dsp` | `span` | — / contenitore/stato | non marcato | `studio.js:676`, `studio.js:1451` |
| `master-bar` | `page-dsp` | `div` | — / contenitore/stato | non marcato | — |
| `master-mute` | `page-dsp` | `button` | button / controllo | non marcato | `player_home.js:300`, `player_home.js:302`, `player_home.js:309` |
| `master-volume` | `page-dsp` | `input` | range / controllo | non marcato | `player_home.js:252`, `player_home.js:262`, `player_home.js:299` |
| `master-volume-value` | `page-dsp` | `output` | — / output | non marcato | `player_home.js:252`, `player_home.js:262` |
| `master-panic` | `page-dsp` | `button` | button / controllo | non marcato | `player_home.js:307` |
| `master-bar-message` | `page-dsp` | `span` | — / contenitore/stato | non marcato | `player_home.js:252`, `player_home.js:312` |
| `scene-card` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `room_stage.js:15` |
| `scene-state` | `page-dsp` | `span` | — / contenitore/stato | non marcato | `studio.js:884` |
| `scene-setup-steps` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:864` |
| `mc-standard` | `page-dsp` | `div` | — / contenitore/stato | non marcato | — |
| `mc-standard-detected` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:1145` |
| `mc-standard-proposed` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:1145` |
| `mc-standard-go` | `page-dsp` | `button` | button / controllo | non marcato | `channel_mapper.js:1229` |
| `mc-standard-hint` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:1145` |
| `mc-onetouch` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:724` |
| `mc-onetouch-go` | `page-dsp` | `button` | button / controllo | non marcato | `channel_mapper.js:1228` |
| `mc-onetouch-state` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:724`, `channel_mapper.js:728` |
| `mc-advanced` | `page-dsp` | `details` | — / contenitore/stato | non marcato | `channel_mapper.js:724`, `channel_mapper.js:729`, `channel_mapper.js:1125`, `channel_mapper.js:1177` |
| `mc-wizard` | `page-dsp` | `div` | — / contenitore/stato | non marcato | — |
| `mc-wizard-mode` | `page-dsp` | `select` | — / controllo | non marcato | `channel_mapper.js:1175`, `channel_mapper.js:1225` |
| `mc-wizard-nav` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:1175` |
| `mc-wizard-back` | `page-dsp` | `button` | button / controllo | non marcato | `channel_mapper.js:1227` |
| `mc-wizard-step-label` | `page-dsp` | `span` | — / contenitore/stato | non marcato | `channel_mapper.js:1189` |
| `mc-wizard-next` | `page-dsp` | `button` | button / controllo | non marcato | `channel_mapper.js:1226` |
| `mc-wizard-note` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:1175`, `channel_mapper.js:1202` |
| `mc-wizard-summary` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:1186` |
| `scene-target-note` | `page-dsp` | `span` | — / contenitore/stato | non marcato | `studio.js:885` |
| `channel-mapper-details` | `page-dsp` | `details` | — / contenitore/stato | non marcato | — |
| `channel-mapper-summary` | `page-dsp` | `span` | — / contenitore/stato | non marcato | `channel_mapper.js:895` |
| `channel-mapper-card` | `page-dsp` | `div` | — / contenitore/stato | non marcato | — |
| `channel-format` | `page-dsp` | `select` | — / controllo | non marcato | `player_home.js:87`, `channel_mapper.js:283`, `channel_mapper.js:319`, `channel_mapper.js:797` |
| `channel-output-format` | `page-dsp` | `select` | — / controllo | non marcato | `channel_mapper.js:1087`, `channel_mapper.js:1220`, `room_stage.js:288` |
| `channel-input-stream-badge` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:890`, `channel_mapper.js:1154` |
| `channel-matrix-mode` | `page-dsp` | `select` | — / controllo | non marcato | `channel_mapper.js:904`, `channel_mapper.js:1219` |
| `channel-decoder` | `page-dsp` | `select` | — / controllo | non marcato | `channel_mapper.js:1221` |
| `channel-dolby` | `page-dsp` | `select` | — / controllo | non marcato | `channel_mapper.js:1043`, `channel_mapper.js:1223` |
| `channel-matrix-plan` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:893` |
| `channel-mapper-slots` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:410` |
| `channel-patchbay` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:313`, `channel_mapper.js:651`, `channel_mapper.js:1156` |
| `channel-patchbay-mode` | `page-dsp` | `select` | — / controllo | non marcato | `channel_mapper.js:357`, `channel_mapper.js:1233` |
| `channel-patchbay-functions` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:361` |
| `patchbay-sel-front` | `page-dsp` | `select` | — / controllo | non marcato | — |
| `patchbay-sel-center` | `page-dsp` | `select` | — / controllo | non marcato | — |
| `patchbay-sel-lfe` | `page-dsp` | `select` | — / controllo | non marcato | — |
| `patchbay-sel-surround` | `page-dsp` | `select` | — / controllo | non marcato | — |
| `patchbay-sel-rear` | `page-dsp` | `select` | — / controllo | non marcato | — |
| `channel-patchbay-assign-all` | `page-dsp` | `button` | button / controllo | non marcato | `channel_mapper.js:1234` |
| `channel-patchbay-assign-distributed` | `page-dsp` | `button` | button / controllo | non marcato | `channel_mapper.js:1235` |
| `channel-patchbay-grid` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:535`, `room_stage.js:66`, `room_stage.js:291` |
| `patchbay-master-note` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:880` |
| `channel-patchbay-state` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:313`, `channel_mapper.js:375`, `channel_mapper.js:538`, `channel_mapper.js:618` |
| `patchbay-mc-detail-note` | `page-dsp` | `div` | — / contenitore/stato | non marcato | — |
| `channel-mapper-message` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:402`, `channel_mapper.js:429`, `channel_mapper.js:630`, `channel_mapper.js:706` |
| `scene-format` | `page-dsp` | `select` | — / controllo | non marcato | `studio.js:868`, `studio.js:872`, `studio.js:1486`, `player_home.js:87` |
| `scene-dolby` | `page-dsp` | `select` | — / controllo | non marcato | `channel_mapper.js:1043`, `channel_mapper.js:1222` |
| `scene-targets` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `studio.js:873` |
| `scene-dolby-note` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:1044` |
| `scene-capacity-note` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `player_home.js:220`, `channel_mapper.js:295`, `channel_mapper.js:320`, `channel_mapper.js:786` |
| `scene-stereo-guide` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:297` |
| `scene-scan-note` | `page-dsp` | `span` | — / contenitore/stato | non marcato | `channel_mapper.js:999` |
| `scene-scan` | `page-dsp` | `button` | — / controllo | non marcato | `channel_mapper.js:1001`, `channel_mapper.js:1224` |
| `scene-multichannel-light-note` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:1036` |
| `mc-room` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `room_stage.js:15` |
| `mc-view-base` | `page-dsp` | `button` | button / controllo | non marcato | `room_stage.js:222`, `room_stage.js:245` |
| `mc-view-advanced` | `page-dsp` | `button` | button / controllo | non marcato | `room_stage.js:222`, `room_stage.js:246` |
| `mc-room-stage-wrap` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `room_stage.js:221` |
| `mc-room-stage` | `page-dsp` | `svg` | — / contenitore/stato | non marcato | `room_stage.js:99`, `room_stage.js:286` |
| `mc-room-state` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `room_stage.js:152` |
| `mc-speaker-inspector` | `page-dsp` | `div` | — / contenitore/stato | non marcato | — |
| `mc-inspector-title` | `page-dsp` | `h2` | — / contenitore/stato | non marcato | `room_stage.js:36` |
| `mc-inspector-note` | `page-dsp` | `p` | — / contenitore/stato | non marcato | `room_stage.js:36` |
| `mc-inspector-body` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `room_stage.js:36` |
| `mc-advanced-studio` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `room_stage.js:221`, `room_stage.js:268` |
| `mc-back-to-room` | `page-dsp` | `button` | button / controllo | non marcato | `room_stage.js:247` |
| `mc-adv-tab-dac` | `page-dsp` | `button` | button / controllo | non marcato | — |
| `mc-adv-tab-matrix` | `page-dsp` | `button` | button / controllo | non marcato | — |
| `mc-adv-tab-xover` | `page-dsp` | `button` | button / controllo | non marcato | — |
| `mc-adv-tab-strips` | `page-dsp` | `button` | button / controllo | non marcato | — |
| `mc-adv-tab-agents` | `page-dsp` | `button` | button / controllo | non marcato | — |
| `mc-adv-panel-dac` | `page-dsp` | `div` | — / contenitore/stato | non marcato | — |
| `mc-dac-sync-state` | `page-dsp` | `div` | — / contenitore/stato | non marcato | — |
| `mc-dac-cards` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `room_stage.js:159` |
| `mc-adv-panel-matrix` | `page-dsp` | `div` | — / contenitore/stato | non marcato | — |
| `mc-adv-panel-xover` | `page-dsp` | `div` | — / contenitore/stato | non marcato | — |
| `mc-xover-state` | `page-dsp` | `div` | — / contenitore/stato | non marcato | — |
| `mc-xover-curve` | `page-dsp` | `svg` | — / contenitore/stato | non marcato | `room_stage.js:212` |
| `mc-adv-panel-strips` | `page-dsp` | `div` | — / contenitore/stato | non marcato | — |
| `mc-strips-state` | `page-dsp` | `div` | — / contenitore/stato | non marcato | — |
| `mc-channel-strips` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `room_stage.js:186`, `room_stage.js:236` |
| `mc-adv-panel-agents` | `page-dsp` | `div` | — / contenitore/stato | non marcato | — |
| `scene-baricentro` | `page-dsp` | `small` | — / contenitore/stato | non marcato | `studio.js:918`, `studio.js:953`, `studio.js:954` |
| `scene-map` | `page-dsp` | `canvas` | — / contenitore/stato | non marcato | `studio.js:905` |
| `scene-plan` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `studio.js:919`, `studio.js:957` |
| `scene-save-note` | `page-dsp` | `div` | — / contenitore/stato | non marcato | — |
| `channel-zone-dsp-card` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:1157` |
| `channel-zone-dsp` | `page-dsp` | `div` | — / contenitore/stato | non marcato | `channel_mapper.js:461` |
| `page-devices` | `page-dsp` | `section` | — / contenitore/stato | non marcato | — |
| `devices-refresh` | `page-devices` | `button` | button / controllo | non marcato | `studio.js:1464` |
| `patchbay-input` | `page-devices` | `div` | — / contenitore/stato | non marcato | — |
| `simulation-input-note` | `page-devices` | `p` | — / contenitore/stato | non marcato | `studio.js:46` |
| `capture-endpoint-label` | `page-devices` | `label` | — / contenitore/stato | non marcato | `studio.js:43` |
| `capture-endpoint-select` | `page-devices` | `select` | — / controllo | non marcato | `studio.js:555`, `studio.js:588`, `studio.js:605`, `studio.js:1442` |
| `input-device` | `page-devices` | `b` | — / contenitore/stato | non marcato | `studio.js:283` |
| `input-backend` | `page-devices` | `span` | — / contenitore/stato | non marcato | `studio.js:285` |
| `input-dev` | `page-devices` | `span` | — / contenitore/stato | non marcato | `studio.js:284` |
| `input-lock` | `page-devices` | `b` | — / contenitore/stato | non marcato | `studio.js:286` |
| `capture-device-state` | `page-devices` | `b` | — / contenitore/stato | non marcato | `studio.js:584`, `studio.js:1442`, `player_home.js:60`, `player_home.js:326` |
| `save-capture-device` | `page-devices` | `button` | button / controllo | non marcato | `studio.js:1259`, `studio.js:1447`, `player_home.js:291` |
| `save-capture-device-staged` | `page-devices` | `button` | button / controllo | Advanced-only | `studio.js:1259`, `studio.js:1449` |
| `capture-device-message` | `page-devices` | `span` | — / contenitore/stato | non marcato | `studio.js:589`, `studio.js:606` |
| `input-rate` | `page-devices` | `b` | — / contenitore/stato | non marcato | `studio.js:704` |
| `input-format` | `page-devices` | `b` | — / contenitore/stato | non marcato | `studio.js:704` |
| `input-channels` | `page-devices` | `b` | — / contenitore/stato | non marcato | `studio.js:704` |
| `input-errors` | `page-devices` | `b` | — / contenitore/stato | non marcato | `studio.js:704` |
| `patchbay-output` | `page-devices` | `div` | — / contenitore/stato | non marcato | — |
| `simulation-output-note` | `page-devices` | `p` | — / contenitore/stato | non marcato | `studio.js:46` |
| `playback-endpoint-label` | `page-devices` | `label` | — / contenitore/stato | non marcato | `studio.js:43` |
| `playback-endpoint-select` | `page-devices` | `select` | — / controllo | non marcato | `studio.js:555`, `studio.js:588`, `studio.js:605`, `studio.js:1444` |
| `output-device` | `page-devices` | `b` | — / contenitore/stato | non marcato | `studio.js:287` |
| `output-dev` | `page-devices` | `span` | — / contenitore/stato | non marcato | `studio.js:288` |
| `output-mode-config` | `page-devices` | `span` | — / contenitore/stato | non marcato | `studio.js:289` |
| `playback-device-state` | `page-devices` | `b` | — / contenitore/stato | non marcato | `studio.js:585`, `studio.js:1444`, `player_home.js:60`, `player_home.js:326` |
| `save-playback-device` | `page-devices` | `button` | button / controllo | non marcato | `studio.js:1259`, `studio.js:1448`, `player_home.js:189`, `player_home.js:291` |
| `save-playback-device-staged` | `page-devices` | `button` | button / controllo | Advanced-only | `studio.js:1259`, `studio.js:1450` |
| `playback-device-message` | `page-devices` | `span` | — / contenitore/stato | non marcato | `studio.js:589`, `studio.js:606` |
| `patchbay-sync-note` | `page-devices` | `p` | — / contenitore/stato | non marcato | — |
| `output-rate` | `page-devices` | `b` | — / contenitore/stato | non marcato | `studio.js:711` |
| `output-format` | `page-devices` | `b` | — / contenitore/stato | non marcato | `studio.js:711` |
| `output-channels` | `page-devices` | `b` | — / contenitore/stato | non marcato | `studio.js:711` |
| `output-errors` | `page-devices` | `b` | — / contenitore/stato | non marcato | `studio.js:711` |
| `patchbay-advanced` | `page-devices` | `div` | — / contenitore/stato | Advanced-only | — |
| `devices-diag-details` | `page-devices` | `details` | — / contenitore/stato | non marcato | — |
| `devices-count` | `page-devices` | `div` | — / contenitore/stato | non marcato | `studio.js:670`, `studio.js:1389` |
| `devices-scan-mode` | `page-devices` | `div` | — / contenitore/stato | non marcato | `studio.js:670` |
| `devices-pcm-probe` | `page-devices` | `div` | — / contenitore/stato | non marcato | `studio.js:670` |
| `devices-note` | `page-devices` | `div` | — / contenitore/stato | non marcato | `studio.js:670`, `studio.js:1390` |
| `devices-list` | `page-devices` | `div` | — / contenitore/stato | non marcato | `studio.js:670`, `studio.js:1388` |
| `physical-patchbay` | `page-devices` | `div` | — / contenitore/stato | non marcato | — |
| `physical-mode-simple` | `page-devices` | `button` | button / controllo | non marcato | `physical_patchbay.js:417`, `physical_patchbay.js:418`, `physical_patchbay.js:573` |
| `physical-mode-advanced` | `page-devices` | `button` | button / controllo | non marcato | `physical_patchbay.js:417`, `physical_patchbay.js:418`, `physical_patchbay.js:574` |
| `physical-simple` | `page-devices` | `div` | — / contenitore/stato | non marcato | `physical_patchbay.js:416` |
| `physical-source` | `page-devices` | `select` | — / controllo | non marcato | `physical_patchbay.js:134`, `physical_patchbay.js:151`, `physical_patchbay.js:364`, `physical_patchbay.js:576` |
| `physical-destination` | `page-devices` | `select` | — / controllo | non marcato | `physical_patchbay.js:134`, `physical_patchbay.js:152`, `physical_patchbay.js:364`, `physical_patchbay.js:577` |
| `physical-check` | `page-devices` | `button` | button / controllo | non marcato | `physical_patchbay.js:575` |
| `physical-simple-summary` | `page-devices` | `p` | — / contenitore/stato | non marcato | `physical_patchbay.js:144` |
| `physical-advanced` | `page-devices` | `div` | — / contenitore/stato | non marcato | `physical_patchbay.js:416` |
| `physical-clear` | `page-devices` | `button` | button / controllo | non marcato | `physical_patchbay.js:578` |
| `physical-device-board` | `page-devices` | `div` | — / contenitore/stato | non marcato | `physical_patchbay.js:266`, `physical_patchbay.js:333`, `physical_patchbay.js:580` |
| `patchbay-tech-details` | `page-devices` | `details` | — / contenitore/stato | non marcato | — |
| `alsa-routing-panel` | `page-devices` | `section` | — / contenitore/stato | non marcato | — |
| `rack-ports-board` | `page-devices` | `div` | — / contenitore/stato | non marcato | `physical_patchbay.js:456` |
| `rack-capture` | `page-devices` | `select` | — / controllo | non marcato | `physical_patchbay.js:446`, `physical_patchbay.js:467`, `physical_patchbay.js:474`, `physical_patchbay.js:498` |
| `rack-capture-info` | `page-devices` | `small` | — / contenitore/stato | non marcato | — |
| `rack-playback` | `page-devices` | `select` | — / controllo | non marcato | `physical_patchbay.js:446`, `physical_patchbay.js:467`, `physical_patchbay.js:474`, `physical_patchbay.js:499` |
| `rack-playback-info` | `page-devices` | `small` | — / contenitore/stato | non marcato | — |
| `rack-route-summary` | `page-devices` | `div` | — / contenitore/stato | non marcato | `physical_patchbay.js:505`, `physical_patchbay.js:506`, `physical_patchbay.js:520`, `physical_patchbay.js:552` |
| `rack-refresh` | `page-devices` | `button` | button / controllo | non marcato | `physical_patchbay.js:546` |
| `rack-stage` | `page-devices` | `button` | button / controllo | Advanced-only | `studio.js:1259`, `physical_patchbay.js:507`, `physical_patchbay.js:547` |
| `rack-apply` | `page-devices` | `button` | button / controllo | non marcato | `studio.js:1259`, `physical_patchbay.js:508`, `physical_patchbay.js:518`, `physical_patchbay.js:536` |
| `rack-status` | `page-devices` | `div` | — / contenitore/stato | non marcato | `physical_patchbay.js:424`, `physical_patchbay.js:529` |
| `physical-result` | `page-devices` | `div` | — / contenitore/stato | non marcato | `physical_patchbay.js:18` |
| `physical-inspector` | `page-devices` | `div` | — / contenitore/stato | non marcato | `physical_patchbay.js:18` |
| `sandbox-routing-details` | `page-devices` | `details` | — / contenitore/stato | non marcato | — |
| `patchbay-card` | `page-devices` | `div` | — / contenitore/stato | non marcato | — |
| `patchbay-source` | `page-devices` | `select` | — / controllo | non marcato | `studio.js:669`, `studio.js:1462` |
| `patchbay-destination` | `page-devices` | `select` | — / controllo | non marcato | `studio.js:669`, `studio.js:1462` |
| `patchbay-rate` | `page-devices` | `select` | — / controllo | non marcato | `studio.js:669`, `studio.js:1462` |
| `patchbay-state` | `page-devices` | `b` | — / contenitore/stato | non marcato | `studio.js:669`, `studio.js:1462` |
| `patchbay-validation` | `page-devices` | `div` | — / contenitore/stato | non marcato | `studio.js:669`, `studio.js:1462` |
| `patchbay-save` | `page-devices` | `button` | button / controllo | non marcato | `studio.js:1462` |
| `patchbay-apply` | `page-devices` | `button` | button / controllo | non marcato | `studio.js:669`, `studio.js:1463` |
| `patchbay-stop` | `page-devices` | `button` | button / controllo | non marcato | `studio.js:669`, `studio.js:1463` |
| `patchbay-runtime-state` | `page-devices` | `p` | — / contenitore/stato | non marcato | `studio.js:669`, `studio.js:1463` |
| `page-profiles` | `page-devices` | `section` | — / contenitore/stato | Advanced-only | — |
| `profile-filters` | `page-profiles` | `div` | — / contenitore/stato | non marcato | `studio.js:191` |
| `profile-eq` | `page-profiles` | `div` | — / contenitore/stato | non marcato | `studio.js:191` |
| `profile-modulators` | `page-profiles` | `div` | — / contenitore/stato | non marcato | `studio.js:191` |
| `profile-other` | `page-profiles` | `div` | — / contenitore/stato | non marcato | `studio.js:191` |
| `page-components` | `page-profiles` | `section` | — / contenitore/stato | Advanced-only | — |
| `components-refresh` | `page-components` | `button` | — / controllo | non marcato | `studio.js:1462` |
| `components-available` | `page-components` | `div` | — / contenitore/stato | non marcato | `studio.js:1198` |
| `components-imported` | `page-components` | `div` | — / contenitore/stato | non marcato | `studio.js:1198` |
| `component-upload-kind` | `page-components` | `select` | — / controllo | non marcato | `studio.js:1458`, `studio.js:1544` |
| `component-upload-file` | `page-components` | `input` | file / controllo | non marcato | `studio.js:1458` |
| `component-upload-button` | `page-components` | `button` | button / controllo | non marcato | `studio.js:1458` |
| `component-upload-message` | `page-components` | `span` | — / contenitore/stato | non marcato | `studio.js:1458` |
| `developer-token` | `page-components` | `input` | password / controllo | non marcato | `studio.js:24` |
| `developer-target-state` | `page-components` | `div` | — / contenitore/stato | non marcato | `studio.js:1198` |
| `developer-capture` | `page-components` | `button` | button / controllo | non marcato | `studio.js:1459` |
| `developer-message` | `page-components` | `span` | — / contenitore/stato | non marcato | `studio.js:1198`, `studio.js:1459`, `studio.js:1460`, `studio.js:1461` |
| `developer-qualify-kind` | `page-components` | `select` | — / controllo | non marcato | `studio.js:1460` |
| `developer-qualify-id` | `page-components` | `input` | — / controllo | non marcato | `studio.js:1460` |
| `developer-report-file` | `page-components` | `input` | file / controllo | non marcato | `studio.js:1460` |
| `developer-qualify` | `page-components` | `button` | button / controllo | non marcato | `studio.js:1460` |
| `developer-promote-kind` | `page-components` | `select` | — / controllo | non marcato | `studio.js:1461` |
| `developer-promote-id` | `page-components` | `input` | — / controllo | non marcato | `studio.js:1461` |
| `developer-promote` | `page-components` | `button` | button / controllo | non marcato | `studio.js:1461` |
| `components-message` | `page-components` | `p` | — / contenitore/stato | non marcato | `studio.js:1198`, `studio.js:1200`, `studio.js:1202`, `studio.js:1257` |
| `page-advisor` | `page-components` | `section` | — / contenitore/stato | Advanced-only | — |
| `advisor-refresh` | `page-advisor` | `button` | — / controllo | non marcato | `studio.js:1462` |
| `advisor-config-evaluation` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1205` |
| `advisor-overall` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1204`, `studio.js:1256` |
| `safety-state` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1217` |
| `safety-can-start` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1218` |
| `advisor-cpu` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1219` |
| `advisor-isa` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1221` |
| `advisor-memory` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1222` |
| `advisor-checks` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1230` |
| `safety-pill` | `page-advisor` | `span` | — / contenitore/stato | non marcato | `studio.js:1234` |
| `safety-blockers` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1232` |
| `safety-warnings` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1233` |
| `cpu-benchmark-card` | `page-advisor` | `div` | — / contenitore/stato | non marcato | — |
| `cpu-benchmark-state` | `page-advisor` | `span` | — / contenitore/stato | non marcato | `studio.js:1244` |
| `cpu-benchmark-run` | `page-advisor` | `button` | button / controllo | non marcato | `studio.js:1251`, `studio.js:1255`, `studio.js:1465` |
| `cpu-benchmark-refresh` | `page-advisor` | `button` | button / controllo | non marcato | `studio.js:1465` |
| `cpu-bench-p99` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1245` |
| `cpu-bench-deadline` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1246` |
| `cpu-bench-cycles` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1247` |
| `cpu-bench-counter` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1247` |
| `cpu-bench-simd` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1248` |
| `cpu-bench-isa` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1248` |
| `cpu-bench-duration` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1249` |
| `cpu-bench-runs` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1249` |
| `cpu-benchmark-detail` | `page-advisor` | `pre` | — / contenitore/stato | non marcato | `studio.js:1250` |
| `cpu-benchmark-message` | `page-advisor` | `div` | — / contenitore/stato | non marcato | `studio.js:1252`, `studio.js:1254`, `studio.js:1255` |
| `advisor-audio` | `page-advisor` | `pre` | — / contenitore/stato | non marcato | `studio.js:1236` |
| `page-lab` | `page-advisor` | `section` | — / contenitore/stato | non marcato | `studio.js:1072`, `studio.js:1173`, `player_home.js:8` |
| `vu-state` | `page-lab` | `span` | — / contenitore/stato | non marcato | `studio.js:827` |
| `vu-note` | `page-lab` | `span` | — / contenitore/stato | non marcato | `studio.js:828` |
| `vu-enable` | `page-lab` | `button` | — / controllo | non marcato | `studio.js:825`, `studio.js:1491` |
| `vu-disable` | `page-lab` | `button` | — / controllo | non marcato | `studio.js:825`, `studio.js:1492` |
| `vu-panel` | `page-lab` | `div` | — / contenitore/stato | non marcato | `studio.js:824` |
| `vu-stereo-meters` | `page-lab` | `div` | — / contenitore/stato | non marcato | — |
| `vu-left` | `page-lab` | `canvas` | — / contenitore/stato | non marcato | `studio.js:1062` |
| `vu-left-in` | `page-lab` | `small` | — / contenitore/stato | non marcato | `studio.js:830`, `studio.js:1026` |
| `vu-left-out` | `page-lab` | `small` | — / contenitore/stato | non marcato | `studio.js:830`, `studio.js:1026` |
| `vu-right` | `page-lab` | `canvas` | — / contenitore/stato | non marcato | `studio.js:1063` |
| `vu-right-in` | `page-lab` | `small` | — / contenitore/stato | non marcato | `studio.js:830`, `studio.js:1027` |
| `vu-right-out` | `page-lab` | `small` | — / contenitore/stato | non marcato | `studio.js:830`, `studio.js:1027` |
| `vu-mc-meters` | `page-lab` | `div` | — / contenitore/stato | non marcato | `studio.js:985` |
| `vu-output-note` | `page-lab` | `div` | — / contenitore/stato | non marcato | — |
| `analyzer-card` | `page-lab` | `div` | — / contenitore/stato | non marcato | — |
| `analyzer-state` | `page-lab` | `span` | — / contenitore/stato | non marcato | `studio.js:1178` |
| `analyzer-note` | `page-lab` | `span` | — / contenitore/stato | non marcato | `studio.js:1180`, `studio.js:1181`, `studio.js:1182`, `studio.js:1193` |
| `scope-channel` | `page-lab` | `select` | — / controllo | non marcato | `studio.js:1099`, `studio.js:1482` |
| `scope-zoom` | `page-lab` | `select` | — / controllo | non marcato | `studio.js:1124`, `studio.js:1483` |
| `analyzer-enable` | `page-lab` | `button` | — / controllo | non marcato | `studio.js:1179`, `studio.js:1480` |
| `analyzer-disable` | `page-lab` | `button` | — / controllo | non marcato | `studio.js:1179`, `studio.js:1481` |
| `scope-input-meta` | `page-lab` | `small` | — / contenitore/stato | non marcato | `studio.js:1180`, `studio.js:1181`, `studio.js:1183`, `studio.js:1193` |
| `scope-output-meta` | `page-lab` | `small` | — / contenitore/stato | non marcato | `studio.js:1180`, `studio.js:1181`, `studio.js:1184`, `studio.js:1193` |
| `scope-overlay` | `page-lab` | `canvas` | — / contenitore/stato | non marcato | `studio.js:1171`, `studio.js:1180`, `studio.js:1181`, `studio.js:1188` |
| `scope-output-note` | `page-lab` | `div` | — / contenitore/stato | non marcato | `studio.js:1180`, `studio.js:1181`, `studio.js:1189`, `studio.js:1191` |
| `scope-sequence` | `page-lab` | `span` | — / contenitore/stato | non marcato | `studio.js:1180`, `studio.js:1181`, `studio.js:1192`, `studio.js:1193` |
| `scope-drops` | `page-lab` | `span` | — / contenitore/stato | non marcato | `studio.js:1180`, `studio.js:1181`, `studio.js:1192`, `studio.js:1193` |
| `scope-residual` | `page-lab` | `span` | — / contenitore/stato | non marcato | `studio.js:1180`, `studio.js:1181`, `studio.js:1192`, `studio.js:1193` |
| `phase5-qualification-card` | `page-lab` | `div` | — / contenitore/stato | non marcato | — |
| `phase5-overall` | `page-lab` | `span` | — / contenitore/stato | non marcato | `studio.js:623` |
| `phase5-run` | `page-lab` | `button` | button / controllo | non marcato | `studio.js:632`, `studio.js:637`, `studio.js:1463` |
| `phase5-refresh` | `page-lab` | `button` | button / controllo | non marcato | `studio.js:1463` |
| `phase5-report-list` | `page-lab` | `div` | — / contenitore/stato | non marcato | `studio.js:623` |
| `phase5-detail` | `page-lab` | `pre` | — / contenitore/stato | non marcato | `studio.js:623` |
| `phase5-message` | `page-lab` | `div` | — / contenitore/stato | non marcato | `studio.js:634`, `studio.js:636`, `studio.js:637` |
| `lab-input-peak` | `page-lab` | `b` | — / contenitore/stato | non marcato | `studio.js:714` |
| `lab-output-peak` | `page-lab` | `b` | — / contenitore/stato | non marcato | `studio.js:714` |
| `lab-clips` | `page-lab` | `b` | — / contenitore/stato | non marcato | `studio.js:714` |
| `lab-drift` | `page-lab` | `b` | — / contenitore/stato | non marcato | `studio.js:714` |
| `lab-config-state` | `page-lab` | `span` | — / contenitore/stato | non marcato | `studio.js:546` |
| `lab-config-eq` | `page-lab` | `b` | — / contenitore/stato | non marcato | `studio.js:547` |
| `lab-config-fir` | `page-lab` | `b` | — / contenitore/stato | non marcato | `studio.js:548` |
| `lab-config-mod` | `page-lab` | `b` | — / contenitore/stato | non marcato | `studio.js:549` |
| `lab-config-nr` | `page-lab` | `b` | — / contenitore/stato | non marcato | `studio.js:550` |
| `home-sandbox-details` | `page-lab` | `details` | — / contenitore/stato | non marcato | — |
| `sandbox-transport-card` | `page-lab` | `div` | — / contenitore/stato | non marcato | `studio.js:641` |
| `sandbox-engine-state` | `page-lab` | `span` | — / contenitore/stato | non marcato | `studio.js:642` |
| `sandbox-wav-path` | `page-lab` | `input` | — / controllo | non marcato | `studio.js:1473` |
| `sandbox-filter-id` | `page-lab` | `input` | — / controllo | non marcato | `studio.js:1473` |
| `sandbox-headroom` | `page-lab` | `input` | number / controllo | non marcato | `studio.js:1473` |
| `sandbox-eq` | `page-lab` | `select` | — / controllo | non marcato | `studio.js:1473` |
| `sandbox-engine-start` | `page-lab` | `button` | — / controllo | non marcato | `studio.js:657`, `studio.js:1472` |
| `sandbox-engine-load` | `page-lab` | `button` | — / controllo | non marcato | `studio.js:652`, `studio.js:1473` |
| `sandbox-engine-play` | `page-lab` | `button` | — / controllo | non marcato | `studio.js:652`, `studio.js:653`, `studio.js:655`, `studio.js:1474` |
| `sandbox-engine-pause` | `page-lab` | `button` | — / controllo | non marcato | `studio.js:652`, `studio.js:654`, `studio.js:1475` |
| `sandbox-engine-stop` | `page-lab` | `button` | — / controllo | non marcato | `studio.js:656`, `studio.js:1476` |
| `sandbox-engine-restart` | `page-lab` | `button` | — / controllo | non marcato | `studio.js:658`, `studio.js:1477` |
| `sandbox-engine-route` | `page-lab` | `button` | — / controllo | non marcato | `studio.js:652`, `studio.js:1478` |
| `sandbox-transport-state` | `page-lab` | `b` | — / contenitore/stato | non marcato | `studio.js:644` |
| `sandbox-render-state` | `page-lab` | `b` | — / contenitore/stato | non marcato | `studio.js:645` |
| `sandbox-dsp-state` | `page-lab` | `b` | — / contenitore/stato | non marcato | `studio.js:646` |
| `sandbox-pcm-sink-state` | `page-lab` | `b` | — / contenitore/stato | non marcato | `studio.js:647` |
| `sandbox-audio-preview` | `page-lab` | `audio` | — / audio | non marcato | `studio.js:649`, `studio.js:663` |
| `sandbox-engine-message` | `page-lab` | `small` | — / contenitore/stato | non marcato | `studio.js:648`, `studio.js:660`, `studio.js:663` |
| `page-system` | `page-lab` | `section` | — / contenitore/stato | non marcato | — |
| `home-metrics-details` | `page-system` | `details` | — / contenitore/stato | non marcato | — |
| `metric-engine` | `page-system` | `div` | — / contenitore/stato | non marcato | `studio.js:673`, `studio.js:700` |
| `metric-engine-foot` | `page-system` | `div` | — / contenitore/stato | non marcato | `studio.js:673`, `studio.js:700` |
| `metric-input` | `page-system` | `div` | — / contenitore/stato | non marcato | `studio.js:673`, `studio.js:701` |
| `metric-input-foot` | `page-system` | `div` | — / contenitore/stato | non marcato | `studio.js:673`, `studio.js:701` |
| `metric-filter` | `page-system` | `div` | — / contenitore/stato | non marcato | `studio.js:213`, `studio.js:292`, `studio.js:702` |
| `metric-filter-foot` | `page-system` | `div` | — / contenitore/stato | non marcato | `studio.js:213`, `studio.js:702` |
| `metric-cpu` | `page-system` | `div` | — / contenitore/stato | non marcato | `studio.js:716` |
| `metric-cpu-foot` | `page-system` | `div` | — / contenitore/stato | non marcato | `studio.js:716` |
| `overview-mode-state` | `page-system` | `span` | — / contenitore/stato | non marcato | `studio.js:542` |
| `overview-input` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:505` |
| `overview-output` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:505` |
| `overview-mode` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:507` |
| `overview-filter` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:514` |
| `overview-dither` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:527` |
| `overview-modulator` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:528` |
| `overview-eq` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:515` |
| `overview-rates` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:530` |
| `overview-pcm-input` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:534`, `studio.js:540` |
| `overview-pcm-requested` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:535`, `studio.js:540` |
| `overview-pcm-output` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:536`, `studio.js:540` |
| `overview-pcm-match` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:539`, `studio.js:540` |
| `overview-processing` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:541` |
| `overview-source-state` | `page-system` | `small` | — / contenitore/stato | non marcato | `studio.js:543` |
| `dsp-filter-config` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:213`, `studio.js:712` |
| `dsp-filter-size` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:213`, `studio.js:712` |
| `dsp-filter-delay` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:213`, `studio.js:712` |
| `dsp-filter-stop` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:213` |
| `dsp-eq-config` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:293`, `studio.js:712` |
| `dsp-eq-state` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:293`, `studio.js:712` |
| `dsp-output-mode` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:290`, `studio.js:712` |
| `dsp-profile` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:291`, `studio.js:712` |
| `dsp-headroom` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:712` |
| `dsp-sample-integrity` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:712` |
| `dsp-clock-integrity` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:712` |
| `home-telemetry-details` | `page-system` | `details` | — / contenitore/stato | non marcato | `player_home.js:7`, `player_home.js:274` |
| `telemetry-state` | `page-system` | `span` | — / contenitore/stato | non marcato | `studio.js:716` |
| `dsp-load` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:716`, `player_home.js:14`, `player_home.js:326` |
| `dsp-gap` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:716` |
| `host-cpu` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:716`, `player_home.js:13`, `player_home.js:326` |
| `xrun-count` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:716`, `player_home.js:15`, `player_home.js:326` |
| `timing-block-budget` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:713` |
| `timing-dsp` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:713` |
| `timing-dsd` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:713` |
| `timing-audio` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:713` |
| `timing-deadlines` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:713` |
| `timing-window` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:713` |
| `clock-source` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:471`, `studio.js:477`, `studio.js:483`, `studio.js:487` |
| `clock-destination` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:471`, `studio.js:477`, `studio.js:483`, `studio.js:487` |
| `fifo-fill` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:472`, `studio.js:478`, `studio.js:484`, `studio.js:488` |
| `clock-drift` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:472`, `studio.js:478`, `studio.js:484`, `studio.js:489` |
| `asrc-ratio` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:473`, `studio.js:479`, `studio.js:484`, `studio.js:490` |
| `clock-errors` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:473`, `studio.js:479`, `studio.js:484`, `studio.js:492` |
| `clock-sync-mode` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:474`, `studio.js:480`, `studio.js:484`, `studio.js:493` |
| `system-os` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:798` |
| `system-cpu` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:798` |
| `system-arch` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:798` |
| `system-threads` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:798` |
| `system-audio-inventory` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:800` |
| `isa-sse2` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:800` |
| `isa-sse41` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:800` |
| `isa-sse42` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:800` |
| `isa-avx` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:800` |
| `isa-avx2` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:800` |
| `isa-fma` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:800` |
| `thread-scheduler-state` | `page-system` | `span` | — / contenitore/stato | non marcato | `studio.js:673`, `studio.js:680` |
| `thread-topology` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:673`, `studio.js:681` |
| `thread-capture` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:673`, `studio.js:694` |
| `thread-dsp` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:673`, `studio.js:695` |
| `thread-control` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:673`, `studio.js:696` |
| `thread-isolation` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:673`, `studio.js:697` |
| `thread-load-telemetry` | `page-system` | `b` | — / contenitore/stato | non marcato | `studio.js:673`, `studio.js:698`, `studio.js:720` |
| `thread-placement-note` | `page-system` | `p` | — / contenitore/stato | non marcato | `studio.js:673`, `studio.js:699` |
| `cpu-capture` | `page-system` | `select` | — / controllo | non marcato | `studio.js:730`, `studio.js:745`, `studio.js:753`, `studio.js:1470` |
| `cpu-dsp` | `page-system` | `select` | — / controllo | non marcato | `studio.js:730`, `studio.js:745`, `studio.js:753`, `studio.js:1470` |
| `cpu-control` | `page-system` | `select` | — / controllo | non marcato | `studio.js:730`, `studio.js:745`, `studio.js:753`, `studio.js:1470` |
| `cpu-capture-priority` | `page-system` | `input` | number / controllo | non marcato | `studio.js:741`, `studio.js:745`, `studio.js:754`, `studio.js:1470` |
| `cpu-dsp-priority` | `page-system` | `input` | number / controllo | non marcato | `studio.js:742`, `studio.js:745`, `studio.js:754`, `studio.js:1470` |
| `cpu-scheduler-validate` | `page-system` | `button` | button / controllo | non marcato | `studio.js:745`, `studio.js:1466` |
| `cpu-scheduler-save` | `page-system` | `button` | button / controllo | non marcato | `studio.js:745`, `studio.js:1467` |
| `cpu-scheduler-apply` | `page-system` | `button` | button / controllo | non marcato | `studio.js:745`, `studio.js:748`, `studio.js:1468` |
| `cpu-scheduler-rollback` | `page-system` | `button` | button / controllo | non marcato | `studio.js:749`, `studio.js:1469` |
| `cpu-scheduler-message` | `page-system` | `span` | — / contenitore/stato | non marcato | `studio.js:761`, `studio.js:766`, `studio.js:774`, `studio.js:775` |
| `engine-config-apply` | `page-system` | `div` | — / contenitore/stato | Advanced-only | — |
| `engine-apply` | `page-system` | `button` | button / controllo | non marcato | `studio.js:40`, `studio.js:1240`, `studio.js:1259`, `studio.js:1479` |
| `engine-apply-msg` | `page-system` | `span` | — / contenitore/stato | non marcato | `studio.js:1364` |
| `page-tests` | `page-system` | `section` | — / contenitore/stato | non marcato | — |
| `test-active-count` | `page-tests` | `div` | — / contenitore/stato | non marcato | `studio.js:117` |
| `test-last-state` | `page-tests` | `div` | — / contenitore/stato | non marcato | `studio.js:119` |
| `test-last-name` | `page-tests` | `div` | — / contenitore/stato | non marcato | `studio.js:120` |
| `test-reported-pass` | `page-tests` | `div` | — / contenitore/stato | non marcato | `studio.js:121` |
| `test-open-count` | `page-tests` | `div` | — / contenitore/stato | non marcato | `studio.js:122` |
| `test-observer-state` | `page-tests` | `span` | — / contenitore/stato | non marcato | `studio.js:123`, `studio.js:135` |
| `test-active-runs` | `page-tests` | `div` | — / contenitore/stato | non marcato | `studio.js:125` |
| `test-recent-runs` | `page-tests` | `div` | — / contenitore/stato | non marcato | `studio.js:126` |
| `test-evidence-source` | `page-tests` | `span` | — / contenitore/stato | non marcato | `studio.js:124` |
| `test-catalog` | `page-tests` | `div` | — / contenitore/stato | non marcato | `studio.js:83` |
| `test-observer-updated` | `page-tests` | `p` | — / contenitore/stato | non marcato | `studio.js:131` |
| `test-observer-error` | `page-tests` | `div` | — / contenitore/stato | non marcato | `studio.js:128`, `studio.js:135` |
| `page-virtual` | `page-tests` | `section` | — / contenitore/stato | Advanced-only | `studio.js:1559` |
| `vdl-worker-state` | `page-virtual` | `b` | — / contenitore/stato | non marcato | `studio.js:1506`, `studio.js:1510` |
| `vdl-engine-state` | `page-virtual` | `b` | — / contenitore/stato | non marcato | `studio.js:1506` |
| `vdl-active-jobs` | `page-virtual` | `b` | — / contenitore/stato | non marcato | `studio.js:1506` |
| `vdl-workspace` | `page-virtual` | `b` | — / contenitore/stato | non marcato | `studio.js:1506` |
| `vdl-refresh` | `page-virtual` | `button` | — / controllo | non marcato | `studio.js:1611` |
| `vdl-worker-note` | `page-virtual` | `p` | — / contenitore/stato | non marcato | `studio.js:1509`, `studio.js:1510`, `studio.js:1515`, `studio.js:1532` |
| `vdl-count-fir` | `page-virtual` | `b` | — / contenitore/stato | non marcato | `studio.js:1507` |
| `vdl-count-eq` | `page-virtual` | `b` | — / contenitore/stato | non marcato | `studio.js:1507` |
| `vdl-count-mod` | `page-virtual` | `b` | — / contenitore/stato | non marcato | `studio.js:1507` |
| `vdl-count-other` | `page-virtual` | `b` | — / contenitore/stato | non marcato | `studio.js:1507` |
| `vdl-tab-design` | `page-virtual` | `button` | button / controllo | non marcato | — |
| `vdl-tab-bench` | `page-virtual` | `button` | button / controllo | non marcato | — |
| `vdl-tab-reference` | `page-virtual` | `button` | button / controllo | non marcato | — |
| `vdl-tab-dac` | `page-virtual` | `button` | button / controllo | non marcato | — |
| `vdl-panel-design` | `page-virtual` | `div` | — / contenitore/stato | non marcato | — |
| `vdl-fir-preset` | `page-virtual` | `select` | — / controllo | non marcato | `studio.js:1612` |
| `vdl-fir-os` | `page-virtual` | `select` | — / controllo | non marcato | `studio.js:1614`, `studio.js:1615`, `studio.js:1617` |
| `vdl-fir-taps` | `page-virtual` | `select` | — / controllo | non marcato | `studio.js:1614`, `studio.js:1615`, `studio.js:1617` |
| `vdl-fir-rate` | `page-virtual` | `select` | — / controllo | non marcato | `studio.js:1614`, `studio.js:1615`, `studio.js:1617` |
| `vdl-fir-phase` | `page-virtual` | `select` | — / controllo | non marcato | `studio.js:1614`, `studio.js:1615`, `studio.js:1617` |
| `vdl-fir-atten` | `page-virtual` | `input` | number / controllo | non marcato | `studio.js:1614`, `studio.js:1615`, `studio.js:1617` |
| `vdl-fir-stop` | `page-virtual` | `input` | number / controllo | non marcato | `studio.js:1614`, `studio.js:1615`, `studio.js:1617` |
| `vdl-fir-name` | `page-virtual` | `input` | — / controllo | non marcato | `studio.js:1614`, `studio.js:1615`, `studio.js:1617` |
| `vdl-fir-submit` | `page-virtual` | `button` | — / controllo | non marcato | `studio.js:1617` |
| `vdl-fir-message` | `page-virtual` | `span` | — / contenitore/stato | non marcato | `studio.js:1617` |
| `vdl-eq-measurement` | `page-virtual` | `textarea` | — / controllo | non marcato | `studio.js:1618` |
| `vdl-eq-target` | `page-virtual` | `textarea` | — / controllo | non marcato | `studio.js:1618` |
| `vdl-eq-rate` | `page-virtual` | `select` | — / controllo | non marcato | `studio.js:1618` |
| `vdl-eq-bands` | `page-virtual` | `select` | — / controllo | non marcato | `studio.js:1618` |
| `vdl-eq-submit` | `page-virtual` | `button` | — / controllo | non marcato | `studio.js:1618` |
| `vdl-eq-message` | `page-virtual` | `span` | — / contenitore/stato | non marcato | `studio.js:1618` |
| `vdl-eq-manual-name` | `page-virtual` | `input` | — / controllo | non marcato | `studio.js:1603` |
| `vdl-eq-manual-rate` | `page-virtual` | `select` | — / controllo | non marcato | `studio.js:1603` |
| `vdl-eq-manual-bands` | `page-virtual` | `div` | — / contenitore/stato | non marcato | `studio.js:1577`, `studio.js:1594`, `studio.js:1599` |
| `vdl-eq-add-band` | `page-virtual` | `button` | button / controllo | non marcato | `studio.js:1601` |
| `vdl-eq-manual-submit` | `page-virtual` | `button` | button / controllo | non marcato | `studio.js:1602` |
| `vdl-eq-manual-message` | `page-virtual` | `span` | — / contenitore/stato | non marcato | `studio.js:1577`, `studio.js:1604`, `studio.js:1605`, `studio.js:1606` |
| `vdl-mod-label` | `page-virtual` | `input` | — / controllo | non marcato | `studio.js:1619` |
| `vdl-mod-topology` | `page-virtual` | `select` | — / controllo | non marcato | `studio.js:1619` |
| `vdl-mod-order` | `page-virtual` | `input` | number / controllo | non marcato | `studio.js:1619` |
| `vdl-mod-rates` | `page-virtual` | `select` | — / controllo | non marcato | `studio.js:1619` |
| `vdl-mod-coeffs` | `page-virtual` | `input` | — / controllo | non marcato | `studio.js:1619` |
| `vdl-mod-notes` | `page-virtual` | `textarea` | — / controllo | non marcato | `studio.js:1619` |
| `vdl-mod-submit` | `page-virtual` | `button` | — / controllo | non marcato | `studio.js:1619` |
| `vdl-mod-message` | `page-virtual` | `span` | — / contenitore/stato | non marcato | `studio.js:1619` |
| `vdl-panel-bench` | `page-virtual` | `div` | — / contenitore/stato | non marcato | — |
| `vdl-dither-type` | `page-virtual` | `select` | — / controllo | non marcato | `studio.js:1620` |
| `vdl-dither-samples` | `page-virtual` | `input` | number / controllo | non marcato | `studio.js:1620` |
| `vdl-dither-seed` | `page-virtual` | `input` | number / controllo | non marcato | `studio.js:1620` |
| `vdl-dither-submit` | `page-virtual` | `button` | — / controllo | non marcato | `studio.js:1620` |
| `vdl-dither-message` | `page-virtual` | `span` | — / contenitore/stato | non marcato | `studio.js:1620` |
| `vdl-render-input` | `page-virtual` | `input` | — / controllo | non marcato | `studio.js:1625`, `studio.js:1626` |
| `vdl-render-candidate` | `page-virtual` | `input` | — / controllo | non marcato | `studio.js:1625`, `studio.js:1626` |
| `vdl-render-headroom` | `page-virtual` | `input` | number / controllo | non marcato | `studio.js:1625`, `studio.js:1626` |
| `vdl-cpp-eq` | `page-virtual` | `select` | — / controllo | non marcato | `studio.js:1626` |
| `vdl-cpp-bits` | `page-virtual` | `select` | — / controllo | non marcato | `studio.js:1626` |
| `vdl-cpp-dither` | `page-virtual` | `select` | — / controllo | non marcato | `studio.js:1626` |
| `vdl-render-submit` | `page-virtual` | `button` | — / controllo | non marcato | `studio.js:1625` |
| `vdl-render-cpp-submit` | `page-virtual` | `button` | — / controllo | non marcato | `studio.js:1626` |
| `vdl-render-message` | `page-virtual` | `span` | — / contenitore/stato | non marcato | `studio.js:1625`, `studio.js:1626` |
| `vdl-validate-id` | `page-virtual` | `input` | — / controllo | non marcato | `studio.js:1627` |
| `vdl-validate-submit` | `page-virtual` | `button` | — / controllo | non marcato | `studio.js:1627` |
| `vdl-validate-message` | `page-virtual` | `span` | — / contenitore/stato | non marcato | `studio.js:1627` |
| `vdl-panel-reference` | `page-virtual` | `div` | — / contenitore/stato | non marcato | — |
| `vdl-source-file` | `page-virtual` | `input` | file / controllo | non marcato | `studio.js:1623` |
| `vdl-source-upload` | `page-virtual` | `button` | — / controllo | non marcato | `studio.js:1623` |
| `vdl-source-upload-message` | `page-virtual` | `span` | — / contenitore/stato | non marcato | `studio.js:1623` |
| `vdl-source-path` | `page-virtual` | `input` | — / controllo | non marcato | `studio.js:1622`, `studio.js:1623` |
| `vdl-source-url` | `page-virtual` | `input` | — / controllo | non marcato | `studio.js:1622` |
| `vdl-source-publisher` | `page-virtual` | `input` | — / controllo | non marcato | `studio.js:1622` |
| `vdl-source-author` | `page-virtual` | `input` | — / controllo | non marcato | `studio.js:1622` |
| `vdl-source-notes` | `page-virtual` | `input` | — / controllo | non marcato | `studio.js:1622` |
| `vdl-source-register` | `page-virtual` | `button` | — / controllo | non marcato | `studio.js:1622` |
| `vdl-source-message` | `page-virtual` | `span` | — / contenitore/stato | non marcato | `studio.js:1622` |
| `vdl-source-list` | `page-virtual` | `div` | — / contenitore/stato | non marcato | `studio.js:1555` |
| `vdl-digitize-source` | `page-virtual` | `input` | — / controllo | non marcato | `studio.js:1624` |
| `vdl-digitize-box` | `page-virtual` | `input` | — / controllo | non marcato | `studio.js:1624` |
| `vdl-digitize-rgb` | `page-virtual` | `input` | — / controllo | non marcato | `studio.js:1624` |
| `vdl-digitize-xmin` | `page-virtual` | `input` | number / controllo | non marcato | `studio.js:1624` |
| `vdl-digitize-xmax` | `page-virtual` | `input` | number / controllo | non marcato | `studio.js:1624` |
| `vdl-digitize-ymin` | `page-virtual` | `input` | number / controllo | non marcato | `studio.js:1624` |
| `vdl-digitize-ymax` | `page-virtual` | `input` | number / controllo | non marcato | `studio.js:1624` |
| `vdl-digitize-scale` | `page-virtual` | `select` | — / controllo | non marcato | `studio.js:1624` |
| `vdl-digitize-tolerance` | `page-virtual` | `input` | number / controllo | non marcato | `studio.js:1624` |
| `vdl-digitize-submit` | `page-virtual` | `button` | — / controllo | non marcato | `studio.js:1624` |
| `vdl-digitize-message` | `page-virtual` | `span` | — / contenitore/stato | non marcato | `studio.js:1624` |
| `vdl-panel-dac` | `page-virtual` | `div` | — / contenitore/stato | non marcato | — |
| `vdl-e30-rate` | `page-virtual` | `select` | — / controllo | non marcato | `studio.js:1621` |
| `vdl-e30-submit` | `page-virtual` | `button` | — / controllo | non marcato | `studio.js:1621` |
| `vdl-e30-message` | `page-virtual` | `span` | — / contenitore/stato | non marcato | `studio.js:1621` |
| `vdl-e30-csv` | `page-virtual` | `input` | — / controllo | non marcato | `studio.js:1628` |
| `vdl-e30-meta` | `page-virtual` | `input` | — / controllo | non marcato | `studio.js:1628` |
| `vdl-e30-boost` | `page-virtual` | `input` | number / controllo | non marcato | `studio.js:1628` |
| `vdl-e30-taps` | `page-virtual` | `input` | number / controllo | non marcato | `studio.js:1628` |
| `vdl-e30-comp-submit` | `page-virtual` | `button` | — / controllo | non marcato | `studio.js:1628` |
| `vdl-e30-comp-message` | `page-virtual` | `span` | — / contenitore/stato | non marcato | `studio.js:1628` |
| `vdl-job-list` | `page-virtual` | `div` | — / contenitore/stato | non marcato | `studio.js:1513` |
| `vdl-candidate-list` | `page-virtual` | `div` | — / contenitore/stato | non marcato | `studio.js:1518` |

### Distribuzione per tag

- button: 97
- select: 68
- input: 44
- textarea: 3
- form: 1
- output: 1
- contenitori, status, link, media e struttura: gli altri ID.

**Interattivi statici censiti:** 212 tra button/select/input/textarea. La presenza di un controllo non dimostra che sia visibile in Base, abilitato, collegato a un endpoint o applicabile nel contesto corrente. La classe `advanced-only` è presente direttamente su 10 ID radice/controlli; la visibilità effettiva dipende anche da classi ereditate, modalità processing, stato e CSS.

### Limiti del registro
- I riferimenti JS sono grep statico per ID, non call graph.
- Gli handler delegati su `[data-page]`, `[data-goto]`, `[data-mode]`, `[data-vdl-tab]` e i nodi creati dinamicamente richiedono test browser per ricostruire l'interazione effettiva.
- Le linee sono relative alla baseline `main` letta il 18-12-2026; vanno aggiornate se i sorgenti cambiano.
- La matrice per ogni controllo deve ancora associare schema payload, precondizioni, errori e test; non si dichiara G1 chiuso.
