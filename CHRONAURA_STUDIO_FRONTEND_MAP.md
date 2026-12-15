# ChronAura Studio — Mappa completa frontend / backend

> Analisi in sola lettura di `studio/index.html`, `studio/assets/js/studio.js`,
> `player_home.js`, `channel_mapper.js`, `endpoint_model.js`,
> `physical_patchbay.js` e route dichiarate in `studio/server.py` (`/api/v1/*`).
> Legenda stati controllo: **staged** = salvato in configurazione, applicato solo
> a Engine fermo/riavvio · **live/runtime** = `POST /control` con ACK · **locale** = solo browser, nessun backend.

## 0. Architettura di navigazione e trasporto

| Workspace | Pagine | Titoli UI |
|---|---|---|
| Rack | `overview`, `devices` | Panoramica, Patchbay & I/O |
| Config | `dsp`, `profiles`, `components` | DSP Engine, Profili, Component Manager |
| AudioLab | `lab`, `virtual`, `tests` | Audio Lab, Virtual DAC Lab, Test & Qualifica |
| System | `system`, `advisor` | Sistema, Hardware Advisor |

- Sidebar: 4 pulsanti workspace; sottopagine come tab contestuali `#workspace-tabs` (solo se ≥2 visibili nel gruppo).
- **Modalità Base/Advanced** (`[data-mode]`, persistita in `localStorage["chronaura-ui-mode"]`): in Base le pagine/pannelli `.advanced-only` sono nascosti (CSS) e bloccati anche via JS (`activatePage`); tornando in Base da una pagina Advanced si ricade su `overview`.
- **Polling `refresh()`** (`studio.js`): `GET /health` → in parallelo `GET /simulation, /capabilities, /profiles, /status, /telemetry, /config, /devices, /patchbay, /phase5` + `GET /components` + `GET /advisor`+`/safety`. Guardie anti-overlap e flag *dirty* che impediscono al refresh di sovrascrivere form locali non salvati.
- Altri polling: Sandbox engine ogni 500 ms se attivo; Analyzer, Test Observer, VDL solo con pagina visibile; benchmark CPU con retry programmati.

### Chrome globale — Header + Sidebar (sempre presente)
- **Input:** `simulation-toggle` (Sandbox on/off); `status-badge` (apre telemetria → System); toggle Base/Advanced (duplicato sidebar/header); `mobile-menu`/`mobile-nav-close`/`nav-backdrop` (chiusura con Esc/resize); link certificato `/studio-ca.crt`.
- **Output:** `api-pill` (NON RAGGIUNGIBILE / API ONLINE·ENGINE OFFLINE / ENGINE CONNESSO / DATI PARZIALI), `status-badge-detail` (stato·DSP·XRUN), `platform-pill`, `simulation-pill`, `crumb`; sidebar: `side-dot`, `side-state`, `side-note`.
- **Condizioni:** in Sandbox `engine-start-top`, `engine-stop-top`, `engine-apply` disabilitati; opzione `pcm_direct` abilitata solo in Sandbox.
- **Endpoint:** `POST /simulation` (toggle); stato da `GET /health`, `/status`, `/telemetry`.

---

## 1. Rack

### 1.1 Panoramica (`page-overview`) — Player Home

**Pannello Profilo DSP / trasporto Engine**
- **Input:** `engine-start-top`/`engine-stop-top` (runtime); `rack-multichannel-toggle` Stereo/Multicanale (locale: `ChronauraChannelMapper.setFormat('5.1'|'stereo')`, `body[data-processing-mode]`); `home-preset` select mirror di `#path-mode` (`direct` Unprocessed, `fir` PCM DSP, `dsd` PCM → DSD, `pcm_direct` disabled fuori Sandbox; **staged**); `home-dsp-toggle` DSP ON/OFF (alterna `direct`↔`fir`, staged); `home-open-dsp-editor` → Config/DSP.
- **Output:** `home-active-profile` (“Profilo attivo: ⟨modo⟩ · FIR ⟨filtro⟩ · EQ ⟨eq⟩ [· Mod ⟨modulatore⟩]”).
- **Endpoint:** `POST /engine/start|stop` (bloccati in Sandbox); il preset non chiama il backend finché non si salva lo staged in DSP.

**Pannello Percorso del segnale**
- **Input:** nodi catena cliccabili (`#chain`, `#chain-bypassed`).
- **Output:** `chain-state`, `chain-quality`, `nodeinfo`; catena da `/status` (rate/stato PCM in, FIR o “Direct · nessun FIR”, modulatore/modo uscita, rate/formato out) o sola configurazione workspace se Engine non collegato.
- **Endpoint:** `GET /status`.

### 1.2 Patchbay & I/O (`page-devices`) — visibile in Base, blocco Advanced interno

**Ingresso — periferica di acquisizione**
- **Input:** `capture-endpoint-select` (opzioni da `/devices`, incl. `VIRTUALE` in Sandbox; **staged**, marca `captureDeviceDirty` + modello endpoint condiviso); `save-capture-device`.
- **Output:** `input-device`, `capture-device-state`, `capture-device-message`; Advanced-only: `input-backend`, `input-dev`, `input-lock` (“non esposto dal backend”).
- **Condizioni:** label/nota cambiano in Sandbox (`capture-endpoint-label`, `simulation-input-note`).
- **Endpoint:** `PUT /config/staged {capture_endpoint}`; inventario `GET /devices`.

**Ingresso — formato acquisito**
- **Output:** `input-rate`, `input-format`, `input-channels`, `input-errors` (XRUN/timeout/overflow). Solo con Engine connesso, da `GET /status`.

**Uscita — periferica di riproduzione** (speculare)
- **Input:** `playback-endpoint-select`; `save-playback-device` (staged).
- **Output:** `output-device`, `playback-device-state`, `playback-device-message`; Advanced-only: `output-dev`, `output-mode-config`.
- **Condizioni:** label/nota Sandbox (`playback-endpoint-label`, `simulation-output-note`).
- **Endpoint:** `PUT /config/staged {playback_endpoint}`.

**Uscita — formato negoziato**
- **Output:** `output-rate`, `output-format`, `output-channels`, `output-errors` (XRUN/underrun), da `GET /status`.

**(Advanced-only) Diagnostica schede ALSA**
- **Input:** `devices-refresh` “Aggiorna enumerazione” (anche in Base) → `refresh()`.
- **Output:** `devices-count` (n° schede, `scan_status`, timestamp), `devices-scan-mode`, `devices-pcm-probe` (“Nessun PCM aperto”/Sandbox), `devices-note`, griglia `devices-list` (per scheda: driver ALSA/WASAPI/USB, identità stabile e forza, USB VID:PID, endpoint e direzioni).
- **Endpoint:** `GET /devices` (read-only, mai apre PCM).

**(Advanced-only) Collegamenti (cavi) · Porte audio fisiche**
- **Input:** `physical-mode-simple` “Vista elenco” / `physical-mode-advanced` “Vista cavi” (Base=elenco, Advanced=cavi; stesso grafo persistito). Elenco: `physical-source` (OUT), `physical-destination` (IN), `physical-check` “Verifica e salva collegamento” (anteprima finché non confermata). Cavi: hotspot porte (XFI HD SB1240 rear/front, Topping E30, schede sistema, dispositivi esterni in `localStorage chronaura_external_devices_v1`), drag&drop OUT→IN, click su cavo = rimozione, `physical-clear`; form “+ Aggiungi dispositivo esterno” (nome, direzione, connettore RCA/TOSLINK/coax/XLR/HDMI) e “+ Porta”; Port Inspector: Ruolo DSP (`unassigned|capture|playback|monitor`) e per `xfi:rear:line-in` Ingresso (`line|phono`) — **solo locali, non inviati al backend**.
- **Output:** `physical-result` (COMPATIBLE/INCOMPATIBLE + motivo), `physical-simple-summary` (n° collegamenti; Base mostra l'ultimo), `physical-inspector` (device/pannello/direzione/connettore/protocollo/dominio/stato CAPABILITY ≠ negoziato); cavi SVG colorati per connettore (tratteggiato = anteprima).
- **Endpoint:** `GET /api/v1/physical-patchbay/ports`, `GET|POST /api/v1/physical-patchbay/connections`, `POST /api/v1/physical-patchbay/validate`. Blocco ext/sys validato solo lato UI.

**(Advanced-only) Percorso hardware · Routing ALSA reale**
- **Input:** tile endpoint Capture/Playback (click o drag&drop Capture→Playback); select `rack-capture`, `rack-playback` (mirror modello condiviso); `rack-refresh`; `rack-stage` “Valida e salva collegamento” (**staged**); `rack-apply` “Applica al motore reale” (**runtime**: `confirm()` → stop Engine → apply config → start Engine).
- **Output:** `rack-capture-info`/`rack-playback-info` (driver, card, PCM device, direzioni; rate/formati “da verificare con negoziazione”), `rack-route-summary` (ACTIVE solo se entrambi i PCM aperti dal runtime), `rack-status`.
- **Condizioni:** in Sandbox stage/apply disabilitati; modificare una selezione invalida lo staging finché non si ri-salva. Solo endpoint reali (mai simulati).
- **Endpoint:** inventario condiviso da `GET /devices`; `PUT /config/staged {capture_endpoint, playback_endpoint}`; `POST /engine/stop`, `POST /config/apply`, `POST /engine/start`.

**(Advanced-only) Prova senza hardware · Routing DSP interno (Sandbox)**
- **Input:** `patchbay-source`, `patchbay-destination` (endpoint simulati); `patchbay-rate` (44100/48000/88200/96000/176400/192000); `patchbay-save`, `patchbay-apply`, `patchbay-stop`.
- **Output:** `patchbay-state`, `patchbay-validation`, `patchbay-runtime-state`.
- **Condizioni:** Apply/Stop solo se `simulation===true` (e grafo valido/runtime attivo). Grafo fisso stereo S32_LE, blocco `chronaura-dsp`.
- **Endpoint:** `GET /patchbay`; `PUT /patchbay/staged {graph}`; `POST /patchbay/apply`, `POST /patchbay/stop`.

---

## 2. Config

### 2.1 DSP Engine (`page-dsp`) — Base + campi Advanced

**Pannello DSP per zona · Multicanale (predisposizione)**
- **Input:** per Slot Logico: Ritardo `channel-delay-{slot}` (0–50 ms, step 0,1, locale), Livello `channel-level-{slot}` (−24…+12 dB, step 0,5, locale).
- **Condizioni:** slot dipendono dal formato Channel Mapper (stereo = solo Frontale). Nessun invio al backend.

**Pannello Configurazione DSP (form `dsp-form`, STAGED)** — ogni modifica marca `dspFormDirty`; scrittura solo al submit.
- `path-mode` Modalità operativa: `direct` Direct Bypass·PCM, `pcm_direct` PCM Direct·Sandbox (disabled fuori Sandbox), `fir` PCM DSP, `dsd` PCM → DSD.
- In `fir-only`: Base → `eq-select`, `filter-select`, `gain-input` (−60…0 dB); Advanced → `output-mode` (`pcm|dsd256`), `pcm-format` (`16:16|16:24|16:32|24:24|24:32|32:32`), `dither-select` (`off|tpdf|hp_tpdf|tpdf_ns1|tpdf_ns2|hp_tpdf_ns1|hp_tpdf_ns2`), `drift-select` ASRC FIR (`true|false`), `eq-auto-select` auto-headroom (`true|false`). `mod-select` solo in `dsd`.
- Solo Direct (`direct-only`): `direct-eq` (memorizzata, ignorata in Direct); Advanced: `direct-asrc`, `direct-clock-monitor`, `capture-rate` (44100/48000/88200/96000/176400/192000).
- Solo PCM Direct (`pcm-direct-only`, simulati): `pcm-direct-rate` (44100/48000/96000), `pcm-direct-bits` (16/24/32).
- Pulsanti: submit “Salva configurazione staged”; `refresh-config` “Ricarica valori”.
- **Output:** `staged-msg`, `path-note`, `eq-base-state`, `fir-base-state`, `mod-base-state`, `dither-base-state`.
- **Condizioni:** classi `fir-only/direct-only/pcm-direct-only` secondo `path-mode`; in Direct output forzato PCM; dither escluso da Direct e PCM→DSD; opzioni FIR/EQ/Modulatori da `GET /profiles` (+ componenti runtime-eligible).
- **Endpoint:** `PUT /config/staged` (payload per percorso); lettura `GET /config`.

**Pannello A/B durante la riproduzione (Advanced-only, LIVE)**
- **Input:** `live-eq` (`off|on`), `live-filter` (pari oversampling), `live-gain` (−24…0 dB), `live-dither` (7 modalità), `live-eq-auto` (`on|off`); pulsanti `apply-live-eq/filter/gain/dither/eq-auto`.
- **Output:** `live-msg` con esito ACK per `seq` (`pendingLiveControl` vs `control.last_ack` in `/status`).
- **Condizioni:** solo Engine collegato; rifiutati in Sandbox; cambio ×8↔×16 richiede riavvio ALSA.
- **Endpoint:** `POST /control {cmd: eq|filter|gain_db|dither|eq_auto, value}`; refresh a 200/450/800/1300/2000 ms per l'ACK.

**Pannello Master Volume (`master-bar`)**
- **Input:** `master-volume` slider −24…0 dB (step 0,5), `master-mute` (Mute/Unmute = −24 dB con memoria ultimo valore), `master-panic` (mute −24 dB + Stop Engine).
- **Output:** `master-volume-value`, `master-bar-message`.
- **Meccanismo:** stesso canale canonico `#live-gain` (mirror bidirezionale); in Sandbox l'invio live è rifiutato.
- **Endpoint:** indiretto `POST /control {cmd:'gain_db'}` e `POST /engine/stop`.

**Pannello Scena canali · Convergenza matrice (mock UI) + Smistamento multicanale**
- **Input:** `scene-format` “Convergi a” (`stereo|2.1|3.0|3.1|4.0|4.1|5.1|7.1`; scrive il modello locale `ChronauraChannelMapper.setFormat()`, unica fonte di verità, sincronizza anche `channel-format`); `scene-dolby` “Formato compresso” (abilitato come intento, solo locale): `none`, Dolby (DD 5.1, DDP 5.1, DDP+Atmos, TrueHD 5.1/7.1/Atmos), DTS (5.1 core, ES 6.1, HD HR/MA, DTS:X), legacy matrice (DD-EX, Dolby Surround, Pro Logic II), TV/OTT pacchettizzati (AAC DVB, AC-4/MPEG-H ATSC 3.0, AAC/DD+ DASH-HLS, LPCM HDMI, PCM AES3, FLAC MC), file audiophile (DSD DSF MC, MQA MC); `scene-scan` “Scanner formato” **disabilitato**. Dettaglio `#channel-mapper-details`: `channel-format` (stessi formati), `channel-matrix-mode` (`auto|direct|upmix`), `channel-decoder` **disabilitato** (`auto-detect|pcm|dolby-dts`), `channel-dolby` **disabilitato** (mirror di `scene-dolby`), per-slot select scheda `channel-slot-{id}` (1-a-1: scheda già usata da altro slot disabilitata) + “Test Suono” **disabilitato**.
- **Output:** `scene-state` (IN ATTESA·STEREO/N-D / MULTICANALE·MOCK UI), canvas `scene-map` (punti FL/FR/C/SL/SR/Lrs/Rrs/LFE dai picchi uscita; dati reali oggi solo FL/FR), `scene-baricentro` (% energetici, LFE escluso), `scene-targets`, `scene-plan`, `scene-dolby-note`, `scene-scan-note`, `scene-multichannel-light-note` (policy VM42: mixing/volume per canale/crossover/EQ leggero; esclusi FIR lunghi, upsampling, DSD/DoP, limiter pesanti), `channel-input-stream-badge` (sempre “Nessun segnale · 0 canali”), `channel-matrix-plan`, `channel-mapper-summary`, `channel-mapper-message`.
- **Condizioni:** scena attiva solo con traccia rilevata >2 canali (`inputStream.detected && channels>2`, mai vera oggi) → altrimenti “IN ATTESA DI TRACCIA MULTICANALE”, baricentro N/D. Nessun coefficiente/backend.
- **Endpoint:** nessuno (`/api/v1/scene` inesistente per contratto).

**(Advanced-only) Pannelli Stadio FIR / PCM → DSD (telemetria configurazione)**
- **Output:** `dsp-filter-config`, `dsp-filter-size` (oversampling × tap/fase = totale), `dsp-filter-delay`, `dsp-filter-stop`; `dsp-eq-config`, `dsp-eq-state`; `dsp-output-mode`, `dsp-profile` (modulatore), `dsp-headroom` (dB effettivi), `dsp-sample-integrity`, `dsp-clock-integrity` (+drift ppm se monitor attivo); riga fissa “Direct Path: PCM S16_LE · senza FIR/DSD”.
- **Condizioni:** da `GET /status` (fallback configurazione); in Direct modulatore = “Nessun modulatore”.

### 2.2 Profili (`page-profiles`, Advanced-only)
- **Input:** nessuno (sola lettura; le liste alimentano i select DSP).
- **Output:** `profile-filters` (FIR/CAF), `profile-eq`, `profile-modulators`, `profile-other` — nome, provenienza/stato (candidato Lab, importato in quarantena, caricabile runtime, runtime-eligible).
- **Endpoint:** `GET /profiles`.

### 2.3 Component Manager (`page-components`, Advanced-only)

**Candidati dal Virtual DAC Lab + Componenti importati**
- **Input:** “Importa” per riga candidato; “Seleziona” (**staged**) per riga importata runtime-eligible; `components-refresh`.
- **Output:** `components-available` (FIR: oversampling/tap/validation/target; EQ: n° bande; Modulatori: topologia; tag RUNTIME/LAB), `components-imported` (validazione, qualification_state, SHA-256; tag RUNTIME/QUARANTENA), `components-message`.
- **Endpoint:** `GET /components`; `POST /components/import {kind, candidate_id}`; `POST /components/select {kind, id}`.

**Importa dal PC di controllo**
- **Input:** `component-upload-kind` (`filter|eq`), `component-upload-file` (`.zip`/`.chronaurapkg`, ≤5 MB), `component-upload-button`.
- **Output:** `component-upload-message` (SHA-256, esito quarantena).
- **Endpoint:** `POST /components/upload` (ZIP) oppure `POST /components/import-official` (`.chronaurapkg` firmato); payload base64.

**Developer Mode (proprietario)**
- **Input:** `developer-token` (password, solo RAM pagina, header `X-ChronAura-Developer-Token`); `developer-capture`; qualifica: `developer-qualify-kind` (CAF/CAEQ), `developer-qualify-id`, `developer-report-file` (JSON) → `developer-qualify`; promozione: `developer-promote-kind`, `developer-promote-id` → `developer-promote`.
- **Output:** `developer-target-state` (label + fingerprint troncato), `developer-message`.
- **Condizioni:** se Developer Mode non configurato sul servizio, avviso dedicato; cattura solo sul device di destinazione.
- **Endpoint:** `POST /developer/hardware-target/capture`, `POST /components/qualify`, `POST /components/promote` (con token).

**Operazioni (card finale)**
- **Output:** `components-message` (riepilogo esiti; in Sandbox: blocco totale, nessun comando all'Engine).
- **Endpoint:** nessuno diretto (stato via `GET /components`).

---

## 3. AudioLab

### 3.1 Audio Lab (`page-lab`) — Base

**VU-Meter per canale**
- **Input:** `vu-enable`, `vu-disable` (preferenza in `localStorage["chronaura-vu-enabled"]`).
- **Output:** canvas `vu-left`/`vu-right` (verde = picco IN pre-DSP, arancione = picco OUT post-DSP, scala −60…0 dBFS), readout `vu-left-in/out`, `vu-right-in/out`, `vu-state`, `vu-note`.
- **Condizioni:** `#vu-panel` nascosto se VU off; rendering solo con Lab visibile; nessun tap SCOPE richiesto.
- **Endpoint:** picchi da `GET /status` (`capture/playback.measured.peak_dbfs`).

**Signal Path Analyzer**
- **Input:** `analyzer-enable` “Attiva SCOPE”, `analyzer-disable`; `scope-channel` (`l|r`).
- **Output:** `analyzer-state`, `analyzer-note`, `analyzer-message`; canvas `scope-overlay` (IN tratteggiata vs OUT), `scope-input-meta`, `scope-output-meta`, `scope-output-note`, `scope-sequence`, `scope-drops`, `scope-residual` (“non calcolato · allineamento non implementato”).
- **Condizioni:** tap spento = meta N/D; in Sandbox comandi rifiutati; uscita DoP256 → solo ingresso con nota.
- **Endpoint:** `GET /analyzer`; `POST /analyzer/mode {mode:'scope'|'off'}`.

**Fase 5 · Qualifica DSP Sandbox**
- **Input:** `phase5-run`, `phase5-refresh`.
- **Output:** `phase5-overall`, `phase5-report-list`, `<pre id="phase5-detail">` JSON (campaign, summary risorse/DSD/playback/headroom, report_paths), `phase5-message`.
- **Condizioni:** Run solo in Sandbox e se campagna non running.
- **Endpoint:** `GET /phase5`; `POST /phase5/run`.

**Misure runtime disponibili**
- **Output:** `lab-input-peak`, `lab-output-peak` (JSON/canale), `lab-clips`, `lab-drift` (ppm). Richiede Engine connesso. `GET /status`.

**Configurazione condivisa**
- **Output:** `lab-config-state`, `lab-config-eq`, `lab-config-fir`, `lab-config-mod`, `lab-config-nr` (fisso “Prototipo Sandbox offline”). `GET /config` + `/profiles`.

**Strumenti offline**
- **Output statico:** FFT/spettro, risposta impulsiva, THD+N = “Da integrare”; analogiche = “Richiedono ADC esterno”. Nessuna interazione.

**Engine Sandbox · sessione WAV (`<details id="home-sandbox-details">`)**
- **Input:** `sandbox-wav-path` (default `sources/inbox/input.wav`), `sandbox-filter-id`, `sandbox-headroom` (0–24 dB), `sandbox-eq` (`off|amir`); pulsanti `sandbox-engine-start/load/play/pause/stop/restart/route`.
- **Output:** `sandbox-engine-state`, `sandbox-transport-state` (engine·transport·clock·%), `sandbox-render-state`, `sandbox-dsp-state`, `sandbox-pcm-sink-state` (frame/blocchi/peak/RMS), `sandbox-engine-message`, `<audio id="sandbox-audio-preview">` (anteprima browser, non DAC).
- **Condizioni:** visibile solo con Sandbox ON; abilitazioni per running/caricato/transport; Play sincrono nel gesto click per autoplay.
- **Endpoint:** `GET /simulation/engine`; `POST /simulation/engine/{start,load,play,pause,stop,restart,route}`; render da `GET /api/v1/virtual-dac-lab/renders/{filename}`.

### 3.2 Virtual DAC Lab (`page-virtual`, Advanced-only)
Worker offline separato; **rifiuta i job se Engine attivo o stato indeterminabile**; risultati sempre in quarantena, mai attivati automaticamente. Parametri form persistiti in `localStorage["chronaura-vdl-ui-state-rev-s"]`, tab attiva in `["chronaura-vdl-active-tab-rev-s"]`.

**Pannelli fissi: Worker offline / Catalogo dei risultati**
- **Input:** `vdl-refresh`; azioni per riga job (Log, Scarica WAV/ZIP, anteprima, **Annulla** se running/queued/cancelling), per candidato (**Valida**, Scarica ZIP, **Usa in Component Manager** per FIR/EQ → Components), per fonte registrata (azioni sorgente).
- **Output:** `vdl-worker-state`, `vdl-engine-state` (“ATTIVO · JOB BLOCCATI”/fermo), `vdl-active-jobs`, `vdl-workspace`, `vdl-worker-note`; conteggi `vdl-count-fir/eq/mod/other`; liste `vdl-job-list` (kind, job_id, state, created_at, errore, candidate_id), `vdl-candidate-list` (primi 40: nome, kind, id, validazione, `runtime_eligible`), `vdl-source-list` (filename, source_id, editore, SHA-256, stato; inbox: nome, byte).
- **Endpoint:** `GET /virtual-dac-lab/{health,jobs,candidates,sources}`; `POST /virtual-dac-lab/jobs/{id}/cancel`; download `GET …/jobs/{id}/log`, `GET …/renders/{file}`, `GET …/exports/{file}`.

**Tab “Progettazione” — FIR Designer · CAF**
- **Input:** `vdl-fir-preset` (personalizzato, `x8_ref` ×8/128 tap/lineare/140 dB, `x16_high` ×16/256 tap/minima/160 dB); `vdl-fir-os` (`8|16|4` sperimentale); `vdl-fir-taps` (64/128/256/512); `vdl-fir-rate` (44100/48000); `vdl-fir-phase` (`linear|minimum`); `vdl-fir-atten` 80–180 dB; `vdl-fir-stop` 60–160 dB; `vdl-fir-name`; `vdl-fir-submit`.
- **Output:** `vdl-fir-message`.

**Tab Progettazione — EQ Designer (magnitude-only) + Editor parametrico manuale**
- **Input:** `vdl-eq-measurement`, `vdl-eq-target` (textarea Hz/dB); `vdl-eq-rate` (44100/48000/96000/192000); `vdl-eq-bands` (4/6/8/12); `vdl-eq-submit`. Editor manuale: `vdl-eq-manual-name`, `vdl-eq-manual-rate` (44100–192000), bande dinamiche (max 12): Attiva (checkbox), Tipo (`peaking|highpass|highshelf`), Frequenza 10–20000 Hz, Gain −12…+12 dB (disabilitato se highpass), Q 0.25–8, Rimuovi; `vdl-eq-add-band`, `vdl-eq-manual-submit` (default 3 bande: 80 Hz/0/0.8, 1000 Hz/0/1.0, 8000 Hz/0/0.7).
- **Output:** `vdl-eq-message`, `vdl-eq-manual-message`.

**Tab Progettazione — Modulator Designer (specifica non eseguibile)**
- **Input:** `vdl-mod-label`; `vdl-mod-topology` (`error-feedback|cascade-mash|adaptive|ntf-iir|custom`); `vdl-mod-order` 1–9; `vdl-mod-rates` (`both` = ×8+×16, `8`, `16`); `vdl-mod-coeffs` (JSON array opzionale); `vdl-mod-notes`; `vdl-mod-submit`.
- **Output:** `vdl-mod-message` (errore se JSON non valido).

**Tab “Banco test”**
- Stimulus/Dither: `vdl-dither-type` (`tpdf|rectangular|none`), `vdl-dither-samples` 1000–500000, `vdl-dither-seed` 0–4294967295, `vdl-dither-submit` (RAW offline, non runtime).
- Virtual Renderer Python: `vdl-render-input`, `vdl-render-candidate`, `vdl-render-headroom` 0–24 dB, `vdl-render-submit`.
- Virtual Renderer C++: stessi input + `vdl-cpp-eq` (`off|amir`), `vdl-cpp-bits` (16/24/32), `vdl-cpp-dither` (stesse 7 modalità), `vdl-render-cpp-submit`.
- Validazione: `vdl-validate-id`, `vdl-validate-submit`.
- **Output:** `vdl-dither-message`, `vdl-render-message`, `vdl-validate-message`.

**Tab “Sorgenti e misure”**
- Registra fonte: `vdl-source-path`, `vdl-source-url`, `vdl-source-publisher`, `vdl-source-author`, `vdl-source-notes`, `vdl-source-register`.
- Upload inbox: `vdl-source-file` (max 10 MB, WAV verificato, payload base64), `vdl-source-upload`.
- Digitalizza curva: `vdl-digitize-source`, `vdl-digitize-box` (4 int px), `vdl-digitize-rgb` (3 int), `vdl-digitize-xmin/xmax/ymin/ymax`, `vdl-digitize-scale`, `vdl-digitize-tolerance`, `vdl-digitize-submit`.
- **Output:** `vdl-source-message`, `vdl-source-upload-message`, `vdl-digitize-message`; liste in `vdl-source-list`.

**Tab “E30 e DAC”**
- Audit E30: `vdl-e30-rate` (sample rate uscita), `vdl-e30-submit`.
- Compensazione E30: `vdl-e30-csv`, `vdl-e30-meta` (JSON), `vdl-e30-boost` (max boost dB), `vdl-e30-taps`, `vdl-e30-comp-submit`.
- **Output:** `vdl-e30-message`, `vdl-e30-comp-message`.

**Condizioni/endpoint VDL (tutte le tab):** pagina Advanced-only; job rifiutati se Engine attivo/stato indeterminabile. Tutti i submit → `POST /virtual-dac-lab/jobs {kind, payload}` con kind: `fir.design`, `eq.design`, `eq.manual`, `modulator.spec`, `dither.stimulus`, `render.wav`, `render.cpp.wav`, `validation.run`, `e30.audit`, `e30.compensation`, `reference.register`, `reference.digitize`; upload → `POST /virtual-dac-lab/sources/upload`.

### 3.3 Test & Qualifica (`page-tests`, Base, sola lettura)
- **Input:** nessuno (non avvia/ferma test).
- **Output:** metriche `test-active-count`, `test-last-state`, `test-last-name`, `test-reported-pass`, `test-open-count`; `test-observer-state`, `test-active-runs`, `test-recent-runs` (max 12, fase/caso corrente e progressi), `test-catalog` (tabella Test/Area·livello/Stato più recente/Evidenza: PASS riportato vs osservato, NOT_RUN, NOT_IMPLEMENTED, PARTIAL), `test-evidence-source`, `test-observer-updated`, `test-observer-error`.
- **Endpoint:** `GET /test-observer` all'ingresso pagina.

---

## 4. System

### 4.1 Sistema (`page-system`, Base)

**Metriche Engine/Ingresso/FIR/CPU (`#home-metrics-details`, chiusa di default)**
- **Output:** `metric-engine`/`metric-engine-foot` (stato, PID, versione), `metric-input`/`metric-input-foot` (rate kHz negoziato, formato, canali), `metric-filter`/`metric-filter-foot` (nome, oversampling), `metric-cpu`/`metric-cpu-foot` (CPU host totale %).
- **Condizioni:** senza status Engine → “Non collegato / N/D”.
- **Endpoint:** `GET /status`, `GET /telemetry`.

**Configurazione corrente**
- **Output:** `overview-mode-state`, `overview-input`, `overview-output`, `overview-mode`, `overview-filter`, `overview-dither`, `overview-modulator`, `overview-eq`, `overview-rates`, righe solo PCM-Direct `overview-pcm-input/requested/output/match`, `overview-processing`, `overview-source-state` (distingue workspace vs runtime).
- **Endpoint:** `GET /config` + `/status`.

**Telemetria DSP, Clock/Buffer & Workspace (`#home-telemetry-details`)**
- **Output:** `telemetry-state`, `dsp-load`, `dsp-gap`, `host-cpu`, `xrun-count`, `timing-block-budget`, `timing-dsp` (medio/max), `timing-dsd`, `timing-audio`, `timing-deadlines`, `timing-window`; clock/buffer: `clock-source`, `clock-destination`, `fifo-fill`, `clock-drift` (ppm), `asrc-ratio`, `clock-errors`, `clock-sync-mode` (CPU per-thread statica N/D in card; valore reale in `thread-load-telemetry` sotto); stato workspace: 3 eventi statici (Studio 2.3 RC, controlli live, VDL offline).
- **Endpoint:** `GET /telemetry`, `GET /status` (timing).

**Piattaforma / ISA CPU**
- **Output:** `system-os`, `system-cpu`, `system-arch`, `system-threads`, `system-audio-inventory`, `isa-sse2/sse41/sse42/avx/avx2/fma` (Presente/Assente/N/D).
- **Endpoint:** `GET /capabilities`.

**CPU & Scheduler (placement)**
- **Output:** `thread-scheduler-state`, `thread-topology`, `thread-capture`, `thread-dsp`, `thread-control` (pianificata/effettiva, affinity, policy richiesta→effettiva, priorità, TID, errori), `thread-isolation`, `thread-load-telemetry` (per-core/per-thread; “Non misurato nel Sandbox”), `thread-placement-note`.
- **Input (Advanced-only):** `cpu-capture`, `cpu-dsp`, `cpu-control` (Auto / Nessuna −1 / CPU consentite); `cpu-capture-priority`, `cpu-dsp-priority` (0–99); `cpu-scheduler-validate/save/apply/rollback`.
- **Condizioni:** in Sandbox controlli disabilitati; Apply solo se staged presente, valido, `applicable` ed Engine fermo (non avvia); Rollback solo se `cpu_rollback_state==="available"`. Modifiche marcano `cpuSchedulerFormDirty`.
- **Endpoint:** `POST /cpu-scheduler/validate|apply|rollback`; save → `PUT /config/staged`; placement da `GET /status`.

**Roadmap desktop / Configurazione Engine (Advanced-only)**
- Roadmap: testo statico futuro.
- `engine-apply` “Applica configurazione staged a motore fermo” → `POST /config/apply`; output `engine-apply-msg`. Disabilitato in Sandbox; non avvia l'Engine.

### 4.2 Hardware Advisor (`page-advisor`, Advanced-only)

**Metriche + Safety**
- **Input:** `advisor-refresh` “Esegui verifica”.
- **Output:** `advisor-overall`, `advisor-config-evaluation` (fonte simulator/staged/applied/configured + stato + data salvataggio), `safety-state`, `safety-can-start`, `safety-pill`, `advisor-cpu`, `advisor-isa`, `advisor-memory` (MemAvailable GB), `advisor-checks` (regole + controllo “DSD256 · geometria FIR” PASS/BLOCK/N/A), `safety-blockers`, `safety-warnings`.
- **Condizioni:** in Sandbox safety = SIMULAZIONE; Start Engine disabilitato finché `can_start` falso.
- **Endpoint:** `GET /advisor` + `GET /safety`.

**Benchmark CPU sul target**
- **Input:** `cpu-benchmark-run`, `cpu-benchmark-refresh`.
- **Output:** `cpu-benchmark-state`, `cpu-bench-p99`, `cpu-bench-deadline`, `cpu-bench-cycles`, `cpu-bench-counter`, `cpu-bench-simd`, `cpu-bench-isa`, `cpu-bench-duration`, `cpu-bench-runs`, `<pre id="cpu-benchmark-detail">` JSON, `cpu-benchmark-message`.
- **Condizioni:** Run disabilitato durante esecuzione; screening SSE2 a priorità minima, non RT/ALSA/XRUN.
- **Endpoint:** `GET /benchmark`; `POST /benchmark/run`; al completamento aggiorna Advisor.

**Dispositivi audio e interfacce digitali**
- **Output:** `<pre id="advisor-audio">` — su Windows: WASAPI/ASIO, “PCM aperto: NO”, qualifica NOT RUN; su Linux: /dev/snd, ALSA cards/PCM, aplay/arecord -l, I2C, I2S/ASoC, AES3, transport evidence JSON.
- **Endpoint:** `GET /advisor`.

---

## 5. Riepilogo Stati Globali

| Stato | Rappresentazione | Effetto cross-pagina |
|---|---|---|
| Connessione API | `apiReachable`, `side-*/api-pill/status-badge` | Pill/dot ovunque; se non raggiungibile tutto resta N/D |
| Engine connesso | `status.connected` (`GET /status`) | Telemetria runtime, VU, Analyzer dati, chain, controlli live; Start abilitato solo se Safety `can_start` |
| Sandbox/Simulazione | `simulationInfo.enabled` (`GET /simulation`), `body.simulation-mode` | Blocca Engine reale, live control, CPU scheduler, applying staged; abilita `pcm_direct`, routing virtuale, trasporto Sandbox, Phase5 run, endpoint virtuali; VDL comunque inibito se Engine attivo |
| Modalità UI | `body.base-mode/advanced-mode`, `localStorage chronaura-ui-mode` | Nasconde pagine/pannelli Advanced-only e tab contestuali; `setUiMode` sincronizza `ChronauraPhysicalPatchbay.setMode(simple|advanced)` |
| Workspace/pagina attiva | `pageWorkspace`, `#workspace-tabs`, `#crumb`, `activatePage()` | Determina polling pigri: Analyzer, Benchmark, Test Observer, VDL |
| Cache dati | `cache.{config,status,telemetry,capabilities,profiles,components,advisor,safety,devices,patchbay}` in memoria | Alimenta render incrociati (Components→Profiles→Config; Advisor→Start button) |
| Config staged | `GET /config {configured,staged}` + dirty flags `dspFormDirty`, `cpuSchedulerFormDirty`, `capture/playbackDeviceDirty` | Il refresh non sovrascrive form dirty; apply richiede Engine fermo e poi avvio esplicito |
| Endpoint selezionati | `ChronauraEndpoints {inventory, selection, configured, dirty}` (modello unico) | Sincronizza Rack Ingresso/Uscita, Player Home quick select, Routing ALSA; dirty = selezione ≠ configured |
| Profilo/percorso attivo | select canonici `#path-mode,#filter-select,#eq-select,#mod-select` (mirror `#home-preset/#home-dsp-toggle`) | Aggiorna `home-active-profile`, overview, cataloghi Profili; opzioni FIR/EQ da `/profiles` e componenti runtime-eligible |
| Modalità elaborate canali | `ChronauraChannelMapper.model {format, assignments, zones, inputStream, matrixMode, decoder, dolbyFormat}` + `body[data-processing-mode/format]` | Unica fonte formato Stereo/2.1/3.0/3.1/4.0/4.1/5.1/7.1 per Channel Mapper, Scena, zone DSP, toggle Rack; **nessun backend** (`inputStream` sempre inattivo, coefficienti assenti) |
| Live pending | `pendingLiveControl {sequence,cmd}` vs `control.last_ack.seq` | Mostra ACK/FAIL dei comandi `POST /control` |
| Preferenze locali browser | VU on/off, tab VDL attiva, parametri form VDL, dispositivi esterni patchbay fisica | Persistono tra ricaricamenti; nessuna incidenza su Engine/backend |
| Scheduler CPU staged | chiavi `cpu_capture/dsp/control`, `rt_capture/rt_dsp`, `cpu_rollback_state` in `config.staged` | Apply/rollback separati; placement effettivo da `/status.engine.startup.thread_placement` |

> Nota di chiusura: nessuna modifica è stata apportata ai sorgenti frontend/backend; la mappa deriva esclusivamente da lettura statica del frontend e delle route dichiarate nel backend.

