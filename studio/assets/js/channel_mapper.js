'use strict';
/* Simple Channel Mapper predisposition (future multichannel routing).
   Data model: Logical Slots grouped by format, 1-to-1 card assignment per
   slot, per-zone delay/level; cards mirror the canonical
   #playback-endpoint-select inventory. GUI-05/U9 (MC-PATCH-01): the
   Patchbay MC grid binds each logical output CHANNEL (canonical name) to
   {endpoint, slot} or explicit muted; a complete binding crosses into the
   staged `mc` block (output_assignment + playback_endpoint/playback_devices,
   MC-ENG-02) — runtime stays declared not applied, no device is opened. */
(function (global) {
  const byId = id => document.getElementById(id);
  const FORMATS = {
    stereo: [{ id: 'front', label: 'Coppia Frontale (L/R)', channels: 2 }],
    '2.1': [
      { id: 'front', label: 'Coppia Frontale (L/R)', channels: 2 },
      { id: 'sub', label: 'Subwoofer (LFE)', channels: 1 },
    ],
    '2.2': [
      { id: 'front', label: 'Coppia Frontale (L/R)', channels: 2 },
      { id: 'sub', label: 'Subwoofer (LFE1)', channels: 1 },
      { id: 'sub2', label: 'Subwoofer (LFE2)', channels: 1 },
    ],
    '3.0': [
      { id: 'front', label: 'Coppia Frontale (L/R)', channels: 2 },
      { id: 'center', label: 'Centrale (C)', channels: 1 },
    ],
    '3.1': [
      { id: 'front', label: 'Coppia Frontale (L/R)', channels: 2 },
      { id: 'center', label: 'Centrale (C)', channels: 1 },
      { id: 'sub', label: 'Subwoofer (LFE)', channels: 1 },
    ],
    '3.2': [
      { id: 'front', label: 'Coppia Frontale (L/R)', channels: 2 },
      { id: 'center', label: 'Centrale (C)', channels: 1 },
      { id: 'sub', label: 'Subwoofer (LFE1)', channels: 1 },
      { id: 'sub2', label: 'Subwoofer (LFE2)', channels: 1 },
    ],
    '4.0': [
      { id: 'front', label: 'Coppia Frontale (L/R)', channels: 2 },
      { id: 'surround', label: 'Coppia Surround (Ls/Rs)', channels: 2 },
    ],
    '4.1': [
      { id: 'front', label: 'Coppia Frontale (L/R)', channels: 2 },
      { id: 'surround', label: 'Coppia Surround (Ls/Rs)', channels: 2 },
      { id: 'sub', label: 'Subwoofer (LFE)', channels: 1 },
    ],
    '4.2': [
      { id: 'front', label: 'Coppia Frontale (L/R)', channels: 2 },
      { id: 'surround', label: 'Coppia Surround (Ls/Rs)', channels: 2 },
      { id: 'sub', label: 'Subwoofer (LFE1)', channels: 1 },
      { id: 'sub2', label: 'Subwoofer (LFE2)', channels: 1 },
    ],
    '5.0': [
      { id: 'front', label: 'Coppia Frontale (L/R)', channels: 2 },
      { id: 'center_sub', label: 'Centrale (C)', channels: 1 },
      { id: 'surround', label: 'Coppia Surround (Ls/Rs)', channels: 2 },
    ],
    '5.2': [
      { id: 'front', label: 'Coppia Frontale (L/R)', channels: 2 },
      { id: 'center_sub', label: 'Centrale & Sub (C/LFE1/LFE2)', channels: 3 },
      { id: 'surround', label: 'Coppia Surround (Ls/Rs)', channels: 2 },
    ],
    '6.1': [
      { id: 'front', label: 'Coppia Frontale (L/R)', channels: 2 },
      { id: 'center_sub', label: 'Centrale & Sub (C/LFE)', channels: 2 },
      { id: 'surround', label: 'Coppia Surround (Ls/Rs)', channels: 2 },
      { id: 'rear_center', label: 'Posteriore Centrale (Cs)', channels: 1 },
    ],
    '7.0': [
      { id: 'front', label: 'Coppia Frontale (L/R)', channels: 2 },
      { id: 'center_sub', label: 'Centrale (C)', channels: 1 },
      { id: 'surround', label: 'Coppia Surround (Ls/Rs)', channels: 2 },
      { id: 'rear', label: 'Coppia Posteriore (Lrs/Rrs)', channels: 2 },
    ],
    '5.1': [
      { id: 'front', label: 'Coppia Frontale (L/R)', channels: 2 },
      { id: 'center_sub', label: 'Centrale & Sub (C/LFE)', channels: 2 },
      { id: 'surround', label: 'Coppia Surround (Ls/Rs)', channels: 2 },
    ],
    '7.1': [
      { id: 'front', label: 'Coppia Frontale (L/R)', channels: 2 },
      { id: 'center_sub', label: 'Centrale & Sub (C/LFE)', channels: 2 },
      { id: 'surround', label: 'Coppia Surround (Ls/Rs)', channels: 2 },
      { id: 'rear', label: 'Coppia Posteriore (Lrs/Rrs)', channels: 2 },
    ],
  };
  let bound = false;
  // Auto-Detect: the backend publishes the detected geometry here
  // (mc_input_listener.build_input_stream via GET /api/v1/mc-listener):
  // IEC 61937 essence probe first, then concrete capture-stream geometry,
  // then a Sandbox-declared simulated geometry. `detected` is true only
  // with that evidence; without it this stays the honest no-signal state.
  const INACTIVE_INPUT = { detected: false, codec: 'none', label: 'Nessun segnale', channels: 0, sampleRateHz: null };
  const MATRIX_MODES = ['auto', 'direct', 'upmix'];
  const OUTPUT_FORMATS = ['same', '2.0', '2.1', '2.2'];
  // Canonical channel names per layout (mirror mc_router._BASE_NAMES):
  // identity/downmix is by NAME, never by slot order or container guess.
  const BASE_NAMES = { 1: ['C'], 2: ['FL', 'FR'], 3: ['FL', 'FR', 'C'], 4: ['FL', 'FR', 'SL', 'SR'], 5: ['FL', 'FR', 'C', 'SL', 'SR'], 6: ['FL', 'FR', 'C', 'SL', 'SR', 'Cs'], 7: ['FL', 'FR', 'C', 'SL', 'SR', 'Lrs', 'Rrs'] };
  function layoutChannelNames(layout) {
    if (typeof layout !== 'string' || !layout.includes('.')) return null;
    const parts = layout.split('.');
    if (parts.length !== 2) return null;
    const base = Number(parts[0]), subs = Number(parts[1]);
    if (!BASE_NAMES[base] || String(base) !== parts[0] || String(subs) !== parts[1] || subs < 0 || subs > 2 || base + subs > 8) return null;
    const names = [...BASE_NAMES[base]];
    if (subs === 1) names.push('LFE'); else if (subs === 2) names.push('LFE1', 'LFE2');
    return names;
  }
  // MC-ROUTE-01 stereo downmix (mirror mc_router.build_routing without
  // crossover/bass management, then x0.55 declared norm): Lo/Ro folds by
  // name, discrete LFE at 1.0, then x0.55. Null fail-closed (no FL/FR).
  function stereoDownmixMatrix(sourceLayout) {
    const src = layoutChannelNames(sourceLayout);
    if (!src) return null;
    const pos = Object.fromEntries(src.map((n, i) => [n, i]));
    if (!('FL' in pos) || !('FR' in pos)) return null;
    const side = 1 / Math.sqrt(2), norm = 0.55;
    const rowL = new Array(src.length).fill(0), rowR = new Array(src.length).fill(0);
    rowL[pos.FL] += 1; rowR[pos.FR] += 1;
    if ('C' in pos) { rowL[pos.C] += side; rowR[pos.C] += side; }
    if ('SL' in pos) rowL[pos.SL] += side;
    if ('SR' in pos) rowR[pos.SR] += side;
    if ('Lrs' in pos) rowL[pos.Lrs] += side;
    if ('Rrs' in pos) rowR[pos.Rrs] += side;
    if ('Cs' in pos) { rowL[pos.Cs] += side; rowR[pos.Cs] += side; }
    for (const n of src) if (n.startsWith('LFE')) { rowL[pos[n]] += 1; rowR[pos[n]] += 1; }
    const scale = row => row.map(v => v * norm);
    return { matrix_high: [scale(rowL), scale(rowR)], matrix_low: [new Array(src.length).fill(0), new Array(src.length).fill(0)] };
  }
  // U19 (MC-ROUTE-01, domanda utente 14-12-2026 «convergere a 2.0/2.1/2.2 da
  // origine 5.1»): destinazione forzata 2.1/2.2 speculare a
  // mc_router.build_routing SENZA bass management (nessun crossover qui:
  // full-band, matrix_low nulla). Mains presentes 1:1 per nome; C/SL/SR
  // assenti dalla destinazione ripiegati -3 dB (side) in FL/FR; LFE discreto
  // sorgente distribuito sui sub destinazione (1 sub => 1.0, 2 sub =>
  // 1/sqrt(2) per specchio _build_core sub_weight su sorgente a 1 sub;
  // sorgente a 2 sub => 1/n_sub_dst per coppia, come il router). Nessuna
  // norma 0.55: quella e' solo del downmix stereo 2.0 dichiarato.
  // Fail-closed null: sorgente/destinazione non supportate, FL/FR assenti,
  // canali senza destinazione dichiarata (Cs/Lrs/Rrs verso 2.x), o
  // destinazione gia' mono/stereo-source. La destinazione e' DISTINCTA dal
  // formato carico: la griglia Patchbay MC assegna i canali DESTINAZIONE.
  function forcedDestinationMatrix(sourceLayout, targetLayout) {
    const src = layoutChannelNames(sourceLayout);
    const dst = layoutChannelNames(targetLayout);
    if (!src || !dst || src.length < 3) return null;
    if (targetLayout === '2.0') return stereoDownmixMatrix(sourceLayout);
    if (!['2.1', '2.2'].includes(targetLayout)) return null;
    const isSub = n => n === 'LFE' || n === 'LFE1' || n === 'LFE2';
    const pos = Object.fromEntries(src.map((n, i) => [n, i]));
    const dpos = Object.fromEntries(dst.map((n, i) => [n, i]));
    if (!('FL' in pos) || !('FR' in pos) || !('FL' in dpos) || !('FR' in dpos)) return null;
    const srcSubs = src.filter(isSub), dstSubs = dst.filter(isSub);
    if (!dstSubs.length) return null;
    const dropped = src.filter(n => !(n in dpos) && !isSub(n));
    if (dropped.some(n => !['C', 'SL', 'SR'].includes(n))) return null;
    const side = 1 / Math.sqrt(2);
    const hi = dst.map(() => new Array(src.length).fill(0));
    for (const name of dst) {
      if (!isSub(name) && name in pos) hi[dpos[name]][pos[name]] = 1.0;
    }
    if (dropped.includes('C')) { hi[dpos.FL][pos.C] += side; hi[dpos.FR][pos.C] += side; }
    if (dropped.includes('SL')) hi[dpos.FL][pos.SL] += side;
    if (dropped.includes('SR')) hi[dpos.FR][pos.SR] += side;
    const wSub = srcSubs.length === 1
      ? (dstSubs.length <= 1 ? 1.0 : 1 / Math.sqrt(dstSubs.length))
      : 1 / Math.max(dstSubs.length, 1);
    for (const sName of srcSubs) for (const dName of dstSubs) hi[dpos[dName]][pos[sName]] += wSub;
    for (const row of hi) for (const v of row) {
      if (!Number.isFinite(v) || Math.abs(v) > 4) return null;
    }
    return { matrix_high: hi, matrix_low: dst.map(() => new Array(src.length).fill(0)) };
  }
  const DECODERS = ['auto-detect', 'pcm', 'dolby-dts'];
  // Predisposed Dolby input formats ChronAura COULD accept (mock UI only):
  // nothing is decoded, probed or negotiated today. `transports` declares the
  // minimum physical carrier — lossy bitstreams fit optical (TOSLINK) and HDMI,
  // while Dolby Digital Plus + Atmos and TrueHD carry only over HDMI.
  const DOLBY_FORMATS = {
    none: { label: 'Nessuno · PCM stereo', codec: 'PCM', baseChannels: 2, transports: ['ottica', 'hdmi'] },
    'dd-5.1': { label: 'Dolby Digital 5.1 (AC-3)', codec: 'Dolby Digital (AC-3)', baseChannels: 6, transports: ['ottica', 'hdmi'] },
    'ddp-5.1': { label: 'Dolby Digital Plus 5.1 (E-AC-3)', codec: 'Dolby Digital Plus (E-AC-3)', baseChannels: 6, transports: ['ottica', 'hdmi'] },
    'ddp-atmos': { label: 'Dolby Digital Plus + Atmos', codec: 'Dolby Digital Plus + Atmos (E-AC-3 JOC)', baseChannels: 6, transports: ['hdmi'], objects: true },
    'truehd-5.1': { label: 'Dolby TrueHD 5.1', codec: 'Dolby TrueHD', baseChannels: 6, transports: ['hdmi'] },
    'truehd-7.1': { label: 'Dolby TrueHD 7.1', codec: 'Dolby TrueHD', baseChannels: 8, transports: ['hdmi'] },
    'truehd-atmos': { label: 'Dolby TrueHD + Atmos', codec: 'Dolby TrueHD + Atmos', baseChannels: 8, transports: ['hdmi'], objects: true },
    // DTS classic core bitstreams: fit optical (S/PDIF) and HDMI like AC-3.
    'dts-5.1': { label: 'DTS 5.1 (core)', codec: 'DTS', baseChannels: 6, transports: ['ottica', 'hdmi'] },
    'dts-es': { label: 'DTS-ES Discrete 6.1', codec: 'DTS-ES Discrete', baseChannels: 7, transports: ['ottica', 'hdmi'] },
    'dts-hd-hr': { label: 'DTS-HD High Resolution 7.1', codec: 'DTS-HD High Resolution', baseChannels: 8, transports: ['hdmi'] },
    'dts-hd-ma': { label: 'DTS-HD Master Audio 7.1', codec: 'DTS-HD Master Audio', baseChannels: 8, transports: ['hdmi'] },
    'dts-x': { label: 'DTS:X', codec: 'DTS:X', baseChannels: 8, transports: ['hdmi'], objects: true },
    // Legacy matrix formats: the rear/surround information is matrix-encoded,
    // not discrete channels — flagged `matrix:true` so nothing overclaims.
    'dd-ex': { label: 'Dolby Digital EX 5.1 (matrice posteriore)', codec: 'Dolby Digital EX', baseChannels: 6, transports: ['ottica', 'hdmi'], matrix: true },
    'dolby-surround': { label: 'Dolby Surround / Pro Logic (matrice stereo)', codec: 'Dolby Surround (Pro Logic)', baseChannels: 2, transports: ['ottica', 'hdmi'], matrix: true },
    'prologic2': { label: 'Dolby Pro Logic II (matrice stereo)', codec: 'Dolby Pro Logic II', baseChannels: 2, transports: ['ottica', 'hdmi'], matrix: true },
    // TV / broadcast / OTT and packetised/file-carried formats. Here the
    // `packaging` matters as much as the codec: on TV the essence travels
    // inside MPEG-TS (DVB / ATSC 1.0 / ISDB-T), ROUTE/MMTP (ATSC 3.0) or
    // DASH/HLS segments — a transmitter/streamer demuxes it before any sink
    // sees PCM. Transports therefore stay physical-carrier honest: AAC/AC-4/
    // MPEG-H reach an ottica/HDMI sink only after the TV/player decodes them.
    'aac-dvb': { label: 'AAC / HE-AAC 5.1 · DVB-T/T2/S/S2, ISDB-T', codec: 'AAC / HE-AAC (MPEG-4 LATM/ADTS)', baseChannels: 6, transports: ['hdmi'], packaging: 'MPEG-TS (DVB / ISDB-T)' },
    'ac4-atsc3': { label: 'AC-4 5.1 · ATSC 3.0', codec: 'AC-4', baseChannels: 6, transports: ['hdmi'], objects: true, packaging: 'ROUTE/MMTP (ATSC 3.0)' },
    'mpegh-atsc3': { label: 'MPEG-H Audio · ATSC 3.0', codec: 'MPEG-H Audio', baseChannels: 6, transports: ['hdmi'], objects: true, packaging: 'ROUTE/MMTP (ATSC 3.0)' },
    'aac-ott': { label: 'AAC / HE-AAC · DASH/HLS streaming', codec: 'AAC / HE-AAC', baseChannels: 6, transports: ['hdmi'], packaging: 'DASH / HLS segmenti' },
    'ddp-ott': { label: 'Dolby Digital Plus · DASH/HLS streaming', codec: 'Dolby Digital Plus (E-AC-3)', baseChannels: 6, transports: ['hdmi'], packaging: 'DASH / HLS segmenti' },
    'lpcm-hdmi': { label: 'LPCM multicanale 5.1/7.1 · HDMI', codec: 'LPCM', baseChannels: 8, transports: ['hdmi'], packaging: 'HDMI audio (non compresso)' },
    'pcm-aes3': { label: 'PCM lineare stereo · AES3/S/PDIF', codec: 'PCM lineare', baseChannels: 2, transports: ['ottica', 'hdmi'], packaging: 'AES3/S-SPDIF IEC 60958' },
    'flac-mc': { label: 'FLAC multicanale · file/player', codec: 'FLAC', baseChannels: 8, transports: ['hdmi'], packaging: 'File (player, non bitstream)' },
    // Audiophile file essences, multichannel edition: DSD in DSF and MQA
    // arrive from a file/player, never as optical bitstreams. They reach an
    // HDMI sink only after the player decodes/unfolds them (native DSD/DoP or
    // LPCM depending on the sink); the UI route stays HDMI-only and honest.
    'dsd-dsf-mc': { label: 'DSD multicanale · DSF (DSD64/128/256)', codec: 'DSD (DSF multicanale)', baseChannels: 6, transports: ['hdmi'], packaging: 'File DSF (player, non bitstream)' },
    'mqa-mc': { label: 'MQA multicanale · file/streaming', codec: 'MQA', baseChannels: 6, transports: ['hdmi'], packaging: 'File/streaming MQA (player, non bitstream)' },
  };
  // The catalog now spans Dolby, DTS and legacy matrix formats; the historical
  // name is kept as an alias so existing consumers keep working.
  const CODEC_FORMATS = DOLBY_FORMATS;
  const model = {
    format: 'stereo', assignments: {}, patchbay: {}, zones: {},
    inputStream: { ...INACTIVE_INPUT },
    matrixMode: 'auto',
    outputFormat: 'same',
    decoder: 'auto-detect',
    dolbyFormat: 'none',
  };
  const slots = () => FORMATS[model.format] || FORMATS.stereo;
  const ensureZone = id => (model.zones[id] ||= { delayMs: 0, levelDb: 0 });
  // MC-GUI-01 capacity gate: "Convergi a" can never exceed the physical
  // channels the assigned playback endpoints actually declare
  // (channel_counts/channels from the read-only inventory, never the device
  // NAME — Guardian rule). Unknown capacity => needs-verification note, no
  // invented channels, layouts stay selectable only within proven capacity.
  const FORMAT_ORDER = ['stereo', '2.1', '2.2', '3.0', '3.1', '3.2', '4.0', '4.1', '4.2', '5.0', '5.1', '5.2', '6.1', '7.0', '7.1'];
  function layoutChannelCount(format) {
    const slotsFor = FORMATS[format];
    return slotsFor ? slotsFor.reduce((n, s) => n + s.channels, 0) : null;
  }
  function endpointCapacity(ep) {
    const counts = (ep && (ep.channel_counts || ep.channelCounts)) || null;
    const nums = (Array.isArray(counts) && counts.length ? counts : [ep && (ep.channels ?? ep.max_channels ?? ep.maxChannels)])
      .filter(v => Number.isInteger(v) && v > 0);
    return nums.length ? Math.max(...nums) : null;
  }
  function physicalCapacity() {
    const modelEp = global.ChronauraEndpoints;
    const inventory = (modelEp && (modelEp.state?.inventory || (typeof modelEp.inventory === 'function' ? modelEp.inventory() : null))) || null;
    const byId = {};
    for (const card of (inventory?.cards || [])) for (const ep of (card.endpoints || [])) {
      if (!(ep.directions || []).includes('playback')) continue;
      const cap = endpointCapacity(ep);
      if (cap != null) byId[ep.id] = cap;
    }
    // Devices actually bound in the Virtual Patchbay define the usable pool
    // (SUM of distinct declared devices), EXCEPT when the canonical Routing
    // selection points OUTSIDE that binding: the user explicitly picked a
    // different output card, so the stale binding (e.g. a previous 8ch HDMI
    // setup) must not keep declaring its channels — capacity then follows
    // the declared canonical card alone (regressions U14b/U15b: after Routing
    // selects a stereo-only card, detected-6ch autoscan and 1:1 assignment
    // must see 2 declared channels, not the old HDMI's 8). When the canonical
    // card IS one of the bound devices (the usual U18-synced master, incl.
    // multi-DAC distributed bindings) the bound pool sum stands unchanged.
    const bound = [...new Set(Object.values(model.patchbay || {})
      .filter(v => v && v !== 'muted').map(v => v.endpoint))];
    const canonicalId = document.getElementById('playback-endpoint-select')?.value;
    const poolIds = (canonicalId && !bound.includes(canonicalId) ? [canonicalId] : bound.slice())
      .filter(id => byId[id] != null);
    const pool = poolIds.map(id => byId[id]);
    if (!pool.length) return { known: false, channels: null, devices: [] };
    return { known: true, channels: pool.reduce((n, c) => n + c, 0), devices: poolIds.slice() };
  }
  function capacityNoteText() {
    const cap = physicalCapacity();
    if (!cap.known) return 'Capacità fisica: non dichiarata dall\u2019inventario (needs-verification) — nessun layout viene dedotto dal nome della scheda; collega/aggiorna l\u2019inventario device per abilitare il vincolo canali fisici.';
    return `Capacità fisica playback dichiarata: ${cap.channels} canali (${cap.devices.join(', ')}). «Convergi a» è limitato a ${cap.channels} canali: oltre servono una scheda con più canali o un secondo device assegnato nel Virtual Patchbay MC.`;
  }
  function refreshFormatConstraints() {
    const cap = physicalCapacity();
    for (const selId of ['scene-format', 'channel-format']) {
      const sel = document.getElementById(selId); if (!sel) continue;
      for (const opt of sel.options) {
        const need = layoutChannelCount(opt.value);
        opt.disabled = !!(cap.known && need != null && need > cap.channels);
        opt.title = opt.disabled ? `Serve scheda ≥${need} canali (capacità fisica attuale: ${cap.channels})` : '';
        if (opt.dataset.baseLabel === undefined) opt.dataset.baseLabel = opt.textContent;
        opt.textContent = opt.disabled
          ? `${opt.dataset.baseLabel.replace(/\\s*\\(serve scheda ≥\\d+ canali\\)$/, '')} (serve scheda ≥${need} canali)`
          : opt.dataset.baseLabel;
      }
    }
    const note = document.getElementById('scene-capacity-note');
    if (note) note.textContent = capacityNoteText();
    const guide = document.getElementById('scene-stereo-guide');
    if (guide) guide.textContent = physicalCapacity().known
      ? `Traccia stereo 2.0: resta sul motore stereo (2.0 diretto). Con ${physicalCapacity().channels} canali fisici puoi convergere fino a ${physicalCapacity().channels} canali — 2.1/2.2 (sub) solo se il sub è fisicamente presente, oltre solo con «Modalità Matrice = Forza Surround (Upmix)» dichiarato, mai automatico.`
      : 'Traccia stereo 2.0: resta sul motore stereo (2.0 diretto). Per salire di layout servono canali fisici dichiarati dall\u2019inventario; upmix oltre il 2.0 solo se dichiarato esplicitamente in Modalità Matrice.';
    if (cap.known) {
      // U19: with a forced destination (2.0/2.1/2.2) physical capacity is
      // judged on the DESTINATION channel count, not the loaded source:
      // converging 5.1 -> 2.2 must keep the 5.1 source declared (the matrix
      // folds it) instead of shrinking the source to the fallback layout.
      const effectiveLayout = model.outputFormat !== 'same' ? model.outputFormat : model.format;
      const need = layoutChannelCount(effectiveLayout);
      // Mid-assignment guard (run 20261214T145707Z U9 FATAL): physicalCapacity
      // counts only BOUND devices, so the first row assigned to a small
      // (stereo) DAC collapses the pool below the loaded layout. While the
      // patchbay binding is still incomplete the user is mid-edit: never
      // shrink the loaded format then (the grid would vanish mid-assignment);
      // the incomplete coverage stays declared in #channel-patchbay-state.
      const _names = outputChannelNames();
      const _incomplete = !!(_names && _names.length && !patchbayBinding(_names));
      if (need != null && need > cap.channels && !_incomplete) {
        const fallback = [...FORMAT_ORDER].reverse().find(f => (layoutChannelCount(f) || 99) <= cap.channels) || 'stereo';
        model.format = fallback;
        for (const selId of ['scene-format', 'channel-format']) { const el = document.getElementById(selId); if (el) el.value = fallback; }
        const msg = document.getElementById('scene-capacity-note');
        if (msg) msg.textContent += ` Layout ${need > cap.channels ? 'precedente' : ''} oltre capacità ridotto a ${fallback.toUpperCase()} (massimo raggiungibile con la scheda attuale).`;
        // Coherence fix (U26 run 20261214T145322Z): a capacity-driven fallback
        // changes the loaded format, so the DOM must follow in the same tick —
        // otherwise slots/patchbay render the old layout while the model holds
        // the fallback (a poll-time shrink made grid rows vanish mid-edit).
        renderSlots(); renderZones(); renderPatchbay();
      }
    }
    return cap;
  }
  function cardOptions() {
    const canonical = byId('playback-endpoint-select');
    const opts = [{ value: '', label: '— Nessuna scheda —' }];
    if (canonical) for (const o of canonical.options) if (o.value) opts.push({ value: o.value, label: o.textContent });
    return opts;
  }
  // U17 (QA-OP-01, scelta utente 14-12-2026 "forse servirebbero entrambe le
  // modalita' con un selettore sia in automatico che per-funzione"): oltre
  // alla modalita' AUTOMATICO (U15/U16: scheda Routing canonica + ordine
  // inventario), la Patchbay MC offre la modalita' PER FUNZIONE: l'utente
  // indica esplicitamente una scheda playback per gruppo di diffusori
  // (FL/FR, C, LFE, SL/SR, BL/BR) e "Assegna per funzione" piazza i canali
  // di ogni gruppo in slot in sequenza su quella scheda (riempie gli slot
  // liberi se la stessa scheda serve piu' gruppi). Le scelte vengono SOLO
  // dalle option enumerate in Routing (cardOptions), mai dedotte dal nome;
  // gruppo presente in formato ma senza scheda selezionata, o capacita'
  // nota insufficiente => rifiuto dichiarato, modello intatto (fail-closed,
  // gate U11 invariato). Nessun device aperto: predisposizione staged.
  const PATCHBAY_GROUPS = [
    { id: 'front', label: 'FL/FR', channels: ['FL', 'FR'] },
    { id: 'center', label: 'Centrale (C)', channels: ['C'] },
    { id: 'lfe', label: 'Sub (LFE)', channels: ['LFE', 'LFE1', 'LFE2'] },
    { id: 'surround', label: 'Surround (SL/SR)', channels: ['SL', 'SR'] },
    { id: 'rear', label: 'Posteriori (BL/BR Lrs/Rrs)', channels: ['BL', 'BR', 'Lrs', 'Rrs', 'Cs'] },
  ];
  function patchbayAssignMode() {
    const sel = byId('channel-patchbay-mode');
    return sel && sel.value === 'per-function' ? 'per-function' : 'auto';
  }
  function renderFunctionSelectors() {
    const host = byId('channel-patchbay-functions'); if (!host) return;
    const perFunction = patchbayAssignMode() === 'per-function';
    host.hidden = !perFunction;
    if (!perFunction) return;
    const cards = cardOptions().filter(c => c.value);
    for (const g of PATCHBAY_GROUPS) {
      const sel = byId(`patchbay-sel-${g.id}`); if (!sel) continue;
      const prev = sel.value || '';
      sel.replaceChildren(new Option('— Scegli scheda —', ''));
      for (const c of cards) sel.add(new Option(c.label, c.value));
      sel.value = [...sel.options].some(o => o.value === prev) ? prev : '';
    }
  }
  function assignByFunctionPatchbay() {
    const stateEl = byId('channel-patchbay-state');
    const refuse = why => { if (stateEl) stateEl.textContent = `Patchbay MC: assegnazione per funzione rifiutata — ${why}`; return null; };
    const names = outputChannelNames();
    if (!names || !names.length) return refuse('formato stereo: nessun canale MC da assegnare (resta il motore stereo).');
    if (names.length > 8) return refuse('oltre 8 canali logici (slot HW 0..7).');
    const caps = declaredCapacities();
    const plan = []; const usedSlots = {};
    const missing = [];
    for (const g of PATCHBAY_GROUPS) {
      const groupNames = names.filter(n => g.channels.includes(n));
      if (!groupNames.length) continue;
      const ep = byId(`patchbay-sel-${g.id}`)?.value || '';
      if (!ep) { missing.push(`${g.label} (canali ${groupNames.join('/')})`); continue; }
      const cap = caps[ep];
      for (const name of groupNames) {
        const used = usedSlots[ep] || (usedSlots[ep] = new Set());
        let slot = 0; while (used.has(slot)) slot++;
        if (slot > 7 || (cap != null && slot >= cap)) return refuse(`la scheda ${ep} ha ${cap != null ? `${cap} canali` : 'slot esauriti'}: non bastano per il gruppo ${g.label}.`);
        used.add(slot);
        plan.push([name, { endpoint: ep, slot }]);
      }
    }
    if (missing.length) return refuse(`nessuna scheda indicata per: ${missing.join('; ')}. Selezionala sopra (modalità Per funzione) o passa a Automatico.`);
    if (!plan.length) return refuse('nessun gruppo da assegnare per il formato corrente.');
    for (const [name, entry] of plan) model.patchbay[name] = entry;
    renderPatchbay();
    const binding = patchbayBinding(names);
    const msg = byId('channel-mapper-message');
    if (msg) msg.textContent = binding
      ? `Assegnazione per funzione completata: ${names.length} canali secondo i gruppi indicati — predisposizione locale, runtime Engine non ancora applicato.`
      : 'Assegnazione per funzione applicata ma binding non valido: controlla la griglia.';
    return binding;
  }
  const usedByOthers = (slotId, ep) => Object.entries(model.assignments).some(([id, v]) => id !== slotId && v && v === ep);
  function renderSlots() {
    const host = byId('channel-mapper-slots'); if (!host) return;
    const cards = cardOptions();
    host.replaceChildren();
    for (const slot of slots()) {
      ensureZone(slot.id);
      const row = document.createElement('div'); row.className = 'channel-slot';
      const title = document.createElement('div'); title.className = 'channel-slot-title';
      title.textContent = `${slot.label} · ${slot.channels} canale/i`;
      const select = document.createElement('select');
      select.id = `channel-slot-${slot.id}`;
      select.setAttribute('aria-label', `Scheda per ${slot.label}`);
      for (const c of cards) {
        const o = document.createElement('option'); o.value = c.value; o.textContent = c.label;
        o.disabled = !!c.value && usedByOthers(slot.id, c.value); // 1-to-1: one card per slot
        select.append(o);
      }
      select.value = model.assignments[slot.id] || '';
      select.addEventListener('change', ev => {
        model.assignments[slot.id] = ev.target.value;
        const msg = byId('channel-mapper-message');
        if (msg) msg.textContent = `${slot.label}: ${ev.target.value ? 'scheda assegnata' : 'assegnazione rimossa'} (predisposizione locale, nessun invio al backend).`;
        renderSlots(); renderZones();
      });
      const test = document.createElement('button');
      test.type = 'button'; test.className = 'btn'; test.textContent = 'Test Suono';
      test.disabled = true; // enabled only by the future JACK backend (per-slot test tone)
      test.title = 'Disponibile con il futuro backend multicanale (auto-routing JACK/USB)';
      test.dataset.slotTest = slot.id;
      row.append(title, select, test);
      host.append(row);
    }
  }
  function slider(kind, slot, zone) {
    // GUI-05/U8: ogni slider ha etichetta visiva breve (Ritardo/Livello) +
    // output a valore; aria-label estesa e id invariati (contratti intatti).
    const cfg = kind === 'delay'
      ? { min: '0', max: '50', step: '0.1', value: zone.delayMs, id: `channel-delay-${slot.id}`, label: `Ritardo ${slot.label} (ms)`, short: 'Ritardo', fmt: v => `${v.toFixed(1)} ms`, apply: v => { zone.delayMs = v; } }
      : { min: '-24', max: '12', step: '0.5', value: zone.levelDb, id: `channel-level-${slot.id}`, label: `Livello ${slot.label} (dB)`, short: 'Livello', fmt: v => `${v.toFixed(1)} dB`, apply: v => { zone.levelDb = v; } };
    const input = document.createElement('input');
    input.type = 'range'; input.min = cfg.min; input.max = cfg.max; input.step = cfg.step;
    input.value = String(cfg.value); input.id = cfg.id;
    input.setAttribute('aria-label', cfg.label);
    const out = document.createElement('output'); out.textContent = cfg.fmt(Number(cfg.value));
    input.addEventListener('input', ev => { cfg.apply(Number(ev.target.value)); out.textContent = cfg.fmt(Number(ev.target.value)); });
    const visible = document.createElement('label');
    visible.textContent = cfg.short; visible.htmlFor = cfg.id;
    const wrap = document.createElement('div'); wrap.className = 'channel-zone-control';
    wrap.append(visible, input, out);
    return wrap;
  }
  function renderZones() {
    const host = byId('channel-zone-dsp'); if (!host) return;
    host.replaceChildren();
    // GUI-05/U8: intestazione di colonna Zona | Ritardo (ms) | Livello (dB).
    const head = document.createElement('div'); head.className = 'channel-zone channel-zone-head';
    for (const txt of ['Zona', 'Ritardo (ms)', 'Livello (dB)']) {
      const cell = document.createElement('div'); cell.textContent = txt; head.append(cell);
    }
    host.append(head);
    for (const slot of slots()) {
      const zone = ensureZone(slot.id);
      const row = document.createElement('div'); row.className = 'channel-zone';
      const title = document.createElement('div'); title.className = 'channel-slot-title';
      title.textContent = slot.label;
      row.append(title, slider('delay', slot, zone), slider('level', slot, zone));
      host.append(row);
    }
  }
  // GUI-05/U9 (MC-PATCH-01/MC-ENG-02): Patchbay MC logica->fisica. Ogni
  // canale logico di uscita (nome canonico) e' assegnato a {endpoint, slot}
  // oppure dichiarato muted. Il binding entra nel blocco staged `mc` SOLO
  // con copertura completa (specchio fail-closed di validate_mc_block):
  // un solo device -> playback_endpoint + {idx: slot}; piu' device ->
  // playback_devices[] (indice 0 = master) + {idx: {endpoint, slot}}.
  // Copertura incompleta => nessun binding (blocco storico invariato).
  function outputChannelNames() {
    if (model.outputFormat !== 'same') return layoutChannelNames(model.outputFormat);
    return layoutChannelNames(model.format);
  }
  function patchbayBinding(names) {
    if (!names || !names.length) return null;
    const devices = [], assignment = {}; let assigned = 0;
    for (let i = 0; i < names.length; i++) {
      const entry = model.patchbay[names[i]];
      if (entry === 'muted') continue;
      if (!entry || !entry.endpoint || !Number.isInteger(entry.slot) || entry.slot < 0 || entry.slot > 7) return null;
      assigned++; assignment[i] = entry;
      if (!devices.includes(entry.endpoint)) devices.push(entry.endpoint);
    }
    if (!assigned || devices.length < 1 || devices.length > 8) return null;
    const used = new Set();
    for (const idx of Object.keys(assignment)) {
      const k = `${assignment[idx].endpoint}#${assignment[idx].slot}`;
      if (used.has(k)) return null; used.add(k);
    }
    if (devices.length === 1) {
      const legacy = {};
      for (const idx of Object.keys(assignment)) legacy[idx] = assignment[idx].slot;
      return { playback_endpoint: devices[0], output_assignment: legacy };
    }
    const multi = {};
    for (const idx of Object.keys(assignment)) multi[idx] = { endpoint: assignment[idx].endpoint, slot: assignment[idx].slot };
    return { playback_devices: devices, output_assignment: multi };
  }
  // U18 (QA-OP-01, difetto utente 14-12-2026): corrispondenza bidirezionale
  // Patchbay MC <-> Routing. Un binding completo ha una scheda master
  // (singola, o prima di playback_devices): il selettore canonico Routing
  // (#playback-endpoint-select, stessa superficie della Patchbay & I/O) la
  // rispecchia, cosi' Config e Patchbay non possono divergere. Solo
  // selezione/valore: nessun dispositivo aperto, nessuna applicazione.
  // Binding incompleto => nessun riallineamento (nessun binding staged).
  function syncCanonicalPlaybackFromPatchbay() {
    const names = outputChannelNames();
    const binding = names ? patchbayBinding(names) : null;
    if (!binding) return false;
    const master = binding.playback_endpoint || (binding.playback_devices || [])[0];
    const canonical = byId('playback-endpoint-select');
    if (!master || !canonical) return false;
    if (![...canonical.options].some(o => o.value === master)) return false;
    if (canonical.value === master) return false;
    canonical.value = master;
    canonical.dispatchEvent(new Event('change', { bubbles: true }));
    return true;
  }
  function renderPatchbay() {
    const host = byId('channel-patchbay-grid'); if (!host) return;
    const names = outputChannelNames();
    host.replaceChildren();
    const stateEl = byId('channel-patchbay-state');
    if (!names) {
      if (stateEl) stateEl.textContent = model.outputFormat !== 'same'
        ? `Patchbay MC: destinazione forzata ${model.outputFormat} senza formato carico multicanale da cui convergere - nessun canale logico (resta il motore stereo).`
        : 'Patchbay MC: formato stereo (2.0): nessun canale MC da assegnare, il motore stereo qualificato possiede l\'uscita.';
      renderStandardPath();
      return;
    }
    const head = document.createElement('div'); head.className = 'channel-patchbay-row channel-patchbay-head';
    for (const txt of ['Canale logico', 'Uscita playback (scheda)', 'Slot HW', 'Stato']) {
      const cell = document.createElement('div'); cell.textContent = txt; head.append(cell);
    }
    host.append(head);
    const cards = cardOptions().filter(c => c.value);
    if (cards.length) {
      const valid = new Set(cards.map(c => c.value));
      for (const [name, entry] of Object.entries(model.patchbay))
        if (entry !== 'muted' && !valid.has(entry.endpoint)) delete model.patchbay[name];
    }
    for (const name of names) {
      const entry = model.patchbay[name];
      const muted = entry === 'muted';
      const row = document.createElement('div'); row.className = 'channel-patchbay-row';
      const title = document.createElement('div'); title.className = 'channel-slot-title'; title.textContent = name;
      const epSel = document.createElement('select');
      epSel.id = `channel-patchbay-ep-${name}`;
      epSel.setAttribute('aria-label', `Uscita playback per ${name}`);
      epSel.add(new Option('— Non assegnato —', ''));
      for (const c of cards) epSel.add(new Option(c.label, c.value));
      epSel.add(new Option('Muted (dichiarato)', '__muted__'));
      epSel.value = muted ? '__muted__' : (entry?.endpoint || '');
      const slotSel = document.createElement('select');
      slotSel.id = `channel-patchbay-slot-${name}`;
      slotSel.setAttribute('aria-label', `Slot HW per ${name}`);
      slotSel.disabled = !entry || muted;
      for (let s = 0; s <= 7; s++) {
        const opt = new Option(`slot ${s}`, String(s));
        opt.disabled = Object.entries(model.patchbay).some(([n, e]) =>
          n !== name && e && e !== 'muted' && e.endpoint === epSel.value && e.slot === s);
        slotSel.add(opt);
      }
      slotSel.value = String(entry && entry !== 'muted' ? entry.slot : 0);
      const status = document.createElement('div'); status.className = 'mutedline';
      status.textContent = muted ? 'muted (dichiarato)' : (entry ? `${entry.endpoint} · slot ${entry.slot}` : 'non assegnato');
      epSel.addEventListener('change', ev => {
        if (ev.target.value === '__muted__') model.patchbay[name] = 'muted';
        else if (ev.target.value) model.patchbay[name] = { endpoint: ev.target.value, slot: model.patchbay[name] && model.patchbay[name] !== 'muted' ? model.patchbay[name].slot : 0 };
        else delete model.patchbay[name];
        renderPatchbay();
      });
      slotSel.addEventListener('change', ev => {
        const cur = model.patchbay[name];
        if (cur && cur !== 'muted') { cur.slot = Number(ev.target.value); renderPatchbay(); }
      });
      row.append(title, epSel, slotSel, status);
      host.append(row);
    }
    if (stateEl) {
      const binding = patchbayBinding(names);
      stateEl.textContent = binding
        ? (binding.playback_devices
          ? `Patchbay MC: copertura completa su ${binding.playback_devices.length} device (master = ${binding.playback_devices[0]}); il binding entra nel blocco mc staged — runtime Engine non ancora applicato.`
          : `Patchbay MC: copertura completa su 1 device (${binding.playback_endpoint}); il binding entra nel blocco mc staged — runtime Engine non ancora applicato.`)
        : `Patchbay MC: copertura incompleta (${names.length} canali logici): assegna ogni canale a una scheda+slot o dichiaralo muted; finché manca, nessun binding viene staged.`;
    }
    syncCanonicalPlaybackFromPatchbay(); // U18: canonical Routing select mirrors the MC binding master
    refreshFormatConstraints(); // bound devices may raise/lower physical capacity
    renderFunctionSelectors(); // U17: keep per-function card lists in sync with the enumerated inventory
    renderSetupSteps(); // AVR flow: declared step state follows the binding
    if (mcWizard.guided) renderMcWizard(); // U25: wizard summary/gate follow the binding
    renderMasterNote(); // AVR flow: declared master card follows Routing selection
    renderStandardPath(); // STANDARD: binding state follows the assignment
  }
  // U15 (QA-OP-01, utonto-proof come VLC/Plex/JRiver): 1-click 1:1 assignment
  // of every logical channel, in order, to slots 0,1,2,... of the playback
  // device already selected in Routing (canonical #playback-endpoint-select).
  // Fail-closed: no canonical device / stereo format / known capacity below
  // the logical channel count / >8 channels => explicit refusal, model intact.
  // The per-row grid stays editable afterwards for multi-device cases.
  function assignAllPatchbay() {
    const stateEl = byId('channel-patchbay-state');
    const names = outputChannelNames();
    const ep = byId('playback-endpoint-select')?.value || '';
    const refuse = why => { if (stateEl) stateEl.textContent = `Patchbay MC: assegnazione 1:1 rifiutata — ${why}`; return null; };
    if (!names || !names.length) return refuse('formato stereo: nessun canale MC da assegnare (resta il motore stereo).');
    if (!ep) return refuse('nessuna scheda di uscita selezionata in Routing → Uscita.');
    if (names.length > 8) return refuse('oltre 8 canali logici (slot HW 0..7).');
    const cap = physicalCapacity();
    if (cap.known && cap.channels < names.length) return refuse(`la scheda dichiara ${cap.channels} canali, ne servono ${names.length} (serve scheda ≥${names.length} canali).`);
    names.forEach((name, i) => { model.patchbay[name] = { endpoint: ep, slot: i }; });
    renderPatchbay();
    const binding = patchbayBinding(names);
    const msg = byId('channel-mapper-message');
    if (msg) msg.textContent = binding
      ? `Assegnazione 1:1 completata: ${names.length} canali su ${ep} (slot 0..${names.length - 1}) — predisposizione locale, runtime Engine non ancora applicato.`
      : 'Assegnazione 1:1 applicata ma binding non valido: controlla la griglia.';
    return binding;
  }
  // U16 (QA-OP-01, domanda utente 14-12-2026 "se ho vari DAC stereo invece
  // di un multicanale, come li assegno?"): 1-click DISTRIBUTED assignment
  // across several declared playback devices (e.g. three stereo DACs for a
  // 5.1: FL/FR -> DAC1 slot 0/1, C/SL -> DAC2 slot 0/1, SR/LFE -> DAC3 0/1).
  // Devices/capacities come ONLY from the declared inventory options
  // (#playback-endpoint-select / ChronauraEndpoints), never from device
  // names; unknown-capacity devices are skipped (never assumed stereo).
  // Bootstrap: with no MC format loaded yet (the capacity gate would block
  // selecting one from a single stereo DAC), the target layout is the
  // largest MC layout fitting the summed declared capacity of the <=2ch
  // (stereo DAC) pool; the patchbay is populated first so physicalCapacity()
  // then sums the bound devices and setFormat() passes on its own merits
  // (gate U11 unchanged, never weakened). With an MC format already loaded
  // the current logical channels are distributed. Fail-closed: stereo
  // pool too small / no declared capacities / >8 logical channels or
  // devices => explicit refusal in #channel-patchbay-state, model intact.
  // Result crosses as playback_devices[] + {idx:{endpoint,slot}} (U9).
  function declaredCapacities() {
    const modelEp = global.ChronauraEndpoints;
    const inventory = (modelEp && (modelEp.state?.inventory || (typeof modelEp.inventory === 'function' ? modelEp.inventory() : null))) || null;
    const caps = {};
    for (const card of (inventory?.cards || [])) for (const ep of (card.endpoints || [])) {
      if (!(ep.directions || []).includes('playback')) continue;
      const cap = endpointCapacity(ep);
      if (cap != null) caps[ep.id] = cap;
    }
    return caps;
  }
  function assignDistributedPatchbay() {
    const stateEl = byId('channel-patchbay-state');
    const refuse = why => { if (stateEl) stateEl.textContent = `Patchbay MC: assegnazione distribuita rifiutata — ${why}`; return null; };
    const caps = declaredCapacities();
    const optionIds = cardOptions().filter(c => c.value).map(c => c.value);
    // Canonical (Routing) device first, then the others in inventory order.
    const canonical = byId('playback-endpoint-select')?.value || '';
    const ordered = [...new Set([canonical, ...optionIds].filter(id => id && caps[id] != null))];
    let names = outputChannelNames();
    let targetLayout = model.outputFormat === '2.0' ? null : model.format;
    if (!names || !names.length || model.format === 'stereo') {
      // Bootstrap from the stereo-DAC pool only (declared <=2ch devices).
      const stereoPool = ordered.reduce((n, id) => n + (caps[id] <= 2 ? caps[id] : 0), 0);
      targetLayout = [...FORMAT_ORDER].reverse().find(f => f !== 'stereo' && (layoutChannelCount(f) || 99) <= stereoPool) || null;
      if (!targetLayout) return refuse(stereoPool > 0
        ? `i DAC stereo dichiarati sommano ${stereoPool} canali: nessun layout MC raggiungibile (servono almeno 3 canali su più DAC stereo, o una scheda multicanale con «Assegna tutto (1:1)»).`
        : 'nessuna capacità playback dichiarata dall\'inventario (needs-verification): nessun DAC viene dedotto dal nome della scheda.');
      names = layoutChannelNames(targetLayout);
    }
    if (!names || !names.length) return refuse('formato stereo: nessun canale MC da assegnare (resta il motore stereo).');
    if (names.length > 8) return refuse('oltre 8 canali logici (slot HW 0..7).');
    const totalCap = ordered.reduce((n, id) => n + Math.min(caps[id], 8), 0);
    if (totalCap < names.length) return refuse(`i device dichiarati sommano ${totalCap} canali, ne servono ${names.length}: aggiungi un altro DAC (stereo o multicanale) all'inventario.`);
    // Sequential fill: exhaust each device's declared slots before moving on.
    // Bootstrap from stereo (no MC format loaded) distributes ONLY over the
    // declared <=2ch pool that sized the target layout (U16): an 8ch HDMI
    // left in the inventory must not absorb the tail channels of a
    // multi-stereo-DAC 5.1 setup. An MC format already loaded keeps the
    // full declared inventory order (canonical first).
    const fillOrder = (!names || model.format === 'stereo')
      ? ordered.filter(id => caps[id] <= 2)
      : ordered;
    const plan = []; let devIdx = 0, slot = 0;
    for (const name of names) {
      while (devIdx < fillOrder.length && slot >= Math.min(caps[fillOrder[devIdx]], 8)) { devIdx++; slot = 0; }
      if (devIdx >= fillOrder.length || devIdx >= 8) return refuse('device dichiarati insufficienti per la copertura completa.');
      plan.push([name, { endpoint: fillOrder[devIdx], slot }]); slot++;
    }
    for (const [name, entry] of plan) model.patchbay[name] = entry;
    if (targetLayout && targetLayout !== model.format) setFormat(targetLayout); // bound pool now sums declared caps: U11 gate passes by itself
    else renderPatchbay();
    const binding = patchbayBinding(names);
    const msg = byId('channel-mapper-message');
    if (msg) msg.textContent = binding
      ? `Assegnazione distribuita completata: ${names.length} canali su ${(binding.playback_devices || [binding.playback_endpoint]).length} device in sequenza — predisposizione locale, runtime Engine non ancora applicato.`
      : 'Assegnazione distribuita applicata ma binding non valido: controlla la griglia.';
    return binding;
  }
  // One-Touch & Go (MC-GUI-01, scelta utente 14-12-2026 "troppo confusionario
  // il multicanale, voglio un modo one-touch"): ONE click drives the whole
  // declared setup sequence on the existing model — no new state, no new
  // payload fields, no parallel path. 1) reset destination to 'same' (the
  // forced destination stays an explicit advanced choice, U19); 2) enter the
  // largest reachable MC layout within the DECLARED physical capacity (5.1
  // preferred, the U11 gate inside setFormat still hard-blocks anything
  // beyond capacity); 3) assign everything automatically: 1:1 on the Routing
  // card first (assignAllPatchbay), then distributed over the declared DAC
  // pool (assignDistributedPatchbay, which can also bootstrap the layout).
  // Fail-closed like every step it composes: if nothing can be completed
  // (stereo-only device, no declared capacities, no canonical card) it says
  // WHY in #mc-onetouch-state, opens #mc-advanced (manual Patchbay) and
  // stages nothing invented. Success still declares "runtime Engine non
  // ancora applicato" (GUI predisposition never poses as applied runtime).
  function oneTouchGo() {
    const stateEl = byId('mc-onetouch-state');
    const adv = byId('mc-advanced');
    const say = msg => { if (stateEl) stateEl.textContent = msg; };
    const openAdvanced = () => { if (adv) adv.open = true; };
    // 1) destination back to same: One-Touch never stages a forced matrix.
    if (model.outputFormat !== 'same') setOutputFormat('same');
    // 2) enter Multichannel with the largest layout the declared capacity
    //    allows (5.1 first, like the Rack toggle); setFormat hard-gates U11.
    if (model.format === 'stereo') {
      const cap = physicalCapacity();
      const fits = f => !cap.known || (layoutChannelCount(f) || 99) <= cap.channels;
      const candidates = ['5.1', ...[...FORMAT_ORDER].reverse().filter(f => f !== 'stereo' && f !== '5.1')];
      const target = candidates.find(fits) || null;
      if (!target) {
        // No MC layout fits the single declared device: the distributed
        // assignment may still bootstrap one from the declared DAC pool.
        const binding = assignDistributedPatchbay();
        if (!binding) {
          say(`One-Touch non completato: questo device dichiara ${cap.known ? cap.channels : '?'} canali, insufficienti per un layout multicanale — e nessun pool di DAC dichiarati basta a distribuire. Apri le Avanzate qui sotto (Patchbay MC) o aggiungi un secondo device in Patchbay & I/O: nessun layout viene inventato.`);
          openAdvanced();
          return null;
        }
        say(`One-Touch completato: layout ${model.format} distribuito sui device dichiarati — runtime Engine non ancora applicato (salva con «Salva DSP» o «Seleziona e Applica uscita»).`);
        return binding;
      }
      setFormat(target);
      if (model.format === 'stereo') {
        say(`One-Touch non completato: il layout ${target.toUpperCase()} è stato rifiutato dal gate di capacità (U11) — apri le Avanzate e assegna a mano, nessun layout forzato.`);
        openAdvanced();
        return null;
      }
    }
    // 3a) full 1:1 assignment on the canonical Routing card.
    let binding = assignAllPatchbay();
    if (binding) {
      say(`One-Touch completato: ${model.format.toUpperCase()} assegnato 1:1 alla scheda di uscita — runtime Engine non ancora applicato (salva con «Salva DSP» o «Seleziona e Applica uscita»).`);
      return binding;
    }
    // 3b) declared multi-DAC distribution (model now holds an MC format).
    binding = assignDistributedPatchbay();
    if (binding) {
      say(`One-Touch completato: ${model.format.toUpperCase()} distribuito sui device dichiarati — runtime Engine non ancora applicato (salva con «Salva DSP» o «Seleziona e Applica uscita»).`);
      return binding;
    }
    // Fail-closed: the last refusal reason stays visible in the Patchbay
    // state; One-Touch adds the human summary and opens manual controls.
    const pbState = byId('channel-patchbay-state')?.textContent || '';
    say(`One-Touch non completato: ${pbState || 'assegnazione automatica rifiutata (nessuna scheda/canali dichiarati sufficienti)'} — apri le Avanzate qui sotto per assegnare a mano canale per canale; nulla è stato inventato.`);
    openAdvanced();
    return null;
  }
  function setFormat(format) {
    if (!FORMATS[format]) return;
    // MC-GUI-01 capacity gate (hard block): a layout beyond the declared
    // physical channels is never accepted, by UI or by API call.
    const cap = physicalCapacity();
    const need = layoutChannelCount(format);
    if (cap.known && need != null && need > cap.channels) {
      const note = byId('scene-capacity-note');
      if (note) note.textContent = `Layout ${format.toUpperCase()} (${need} canali) non selezionabile: capacità fisica attuale ${cap.channels} canali. Serve una scheda ≥${need} canali o un secondo device nel Virtual Patchbay MC.`;
      refreshFormatConstraints();
      return;
    }
    model.format = format;
    const keep = {};
    for (const s of slots()) { keep[s.id] = model.assignments[s.id] || ''; ensureZone(s.id); }
    model.assignments = keep;
    // Single source of truth: every format selector (Channel Mapper and the
    // Audio Lab Scene convergence selector) mirrors this same model value.
    for (const id of ['channel-format', 'scene-format']) { const el = byId(id); if (el && el.value !== format) el.value = format; }
    renderSlots(); renderZones(); renderDetection(); renderPatchbay();
    try { global.dispatchEvent(new CustomEvent('chronaura-format-change', { detail: { format } })); } catch {}
  }
  function inputLabel() {
    const i = model.inputStream;
    const rate = i.sampleRateHz ? `${i.sampleRateHz} Hz` : 'N/D';
    return `Sorgente: ${i.label} · ${i.channels} canali · sample rate ${rate}`;
  }
  // Intent plan + REAL coefficients where the staged contract declares
  // them (MC-GUI-01, 14-12-2026): same premises as mcStagedBlock() below —
  // forced destination uses forcedDestinationMatrix/stereoDownmixMatrix
  // (mirror studio/mc_router.py, MC-ROUTE-01/U19), 'same' on a declared MC
  // format is the identity matrix. Generic upmix expansions are NOT
  // invented: coefficients=null with an explicit reason (fail-closed).
  // Pure derived state: no new storage, no new payload fields.
  function matrixCoefficients() {
    const f = model.format;
    if (f === 'stereo') return { kind: 'stereo-engine', matrix: null, reason: 'formato stereo: la matrice 2.0 identity è del motore stereo congelato (nessun coefficiente inventato)' };
    if (model.outputFormat !== 'same') {
      const mat = forcedDestinationMatrix(f, model.outputFormat);
      const srcNames = layoutChannelNames(f);
      const dstNames = outputChannelNames();
      if (!mat || !srcNames || !dstNames) return { kind: 'forced', matrix: null, reason: `destinazione forzata ${model.outputFormat} non dichiarabile dal formato ${f} (fail-closed)` };
      return { kind: 'forced-matrix', sourceNames: srcNames, destNames: dstNames, matrix: mat.matrix_high, reason: `matrice ${f} → ${model.outputFormat} (specchio mc_router, ${dstNames.length}x${srcNames.length}, senza bass-management)` };
    }
    const names = layoutChannelNames(f);
    const n = names ? names.length : 0;
    if (!names || n < 3 || n > 8) return { kind: 'identity', matrix: null, reason: `nessun layout multicanale dichiarato per ${f}` };
    const ident = names.map((_, i) => names.map((__, j) => (i === j ? 1 : 0)));
    return { kind: 'identity', sourceNames: names, destNames: names, matrix: ident, reason: `passthrough discreto ${f}: identità ${n}x${n}` };
  }
  function matrixPlan() {
    const inCh = Number(model.inputStream.channels) || 0;
    const outSlots = slots().map(s => s.id);
    const outCh = slots().reduce((n, s) => n + s.channels, 0);
    let action = 'passthrough', note = 'Canali invariati.';
    if (!model.inputStream.detected || inCh === 0) { action = 'idle'; note = 'Nessun segnale rilevato: matrice in attesa (predisposizione).'; }
    else if (model.matrixMode === 'direct') { action = 'passthrough'; note = 'Solo i canali presenti nel segnale originale, nessuna espansione.'; }
    else if (model.matrixMode === 'upmix') { action = inCh < outCh ? 'upmix' : 'passthrough'; note = 'Espansione della sorgente su tutti gli slot configurati.'; }
    else { action = inCh > outCh ? 'downmix' : inCh < outCh ? 'upmix' : 'passthrough'; note = 'Adattamento automatico agli slot di uscita attivi.'; }
    return { matrixMode: model.matrixMode, decoder: model.decoder, inputChannels: inCh, outputChannels: outCh, outputSlots: outSlots, action, note, coefficients: matrixCoefficients() };
  }
  // AVR-style setup flow (MC-GUI-01, 14-12-2026): the Scene card presents the
  // MC setup as four numbered steps like an AVR menu (Input -> Speakers ->
  // Outputs -> Levels/Distance). Pure derived state from the existing model:
  // nothing new is stored, nothing cross to the staged contract. The step bar
  // only declares where the user is in the flow and what is still missing.
  function setupSteps() {
    const names = outputChannelNames();
    const binding = names ? patchbayBinding(names) : null;
    const zonesSet = slots().some(s => { const z = ensureZone(s.id); return z.delayMs !== 0 || z.levelDb !== 0; });
    return {
      capability: 'avr-setup-flow',
      steps: [
        { id: 'input', label: '1 · Sorgente', done: !!model.inputStream.detected,
          detail: model.inputStream.detected ? `${model.inputStream.channels}ch rilevati` : 'nessun segnale (autoscan in ascolto)' },
        { id: 'speakers', label: '2 · Speaker setup', done: model.format !== 'stereo',
          detail: model.format === 'stereo' ? 'formato stereo: motore stereo' : (model.outputFormat !== 'same' ? `${model.format} → ${model.outputFormat}` : model.format) },
        { id: 'outputs', label: '3 · Uscite fisiche', done: !!binding,
          detail: binding ? 'copertura completa' : (names ? 'copertura incompleta' : 'n/d in stereo') },
        { id: 'levels', label: '4 · Livelli / distanze', done: zonesSet,
          detail: zonesSet ? 'zone regolate' : 'zone a zero (opzionale)' },
      ],
    };
  }
  function renderSetupSteps() {
    const host = byId('scene-setup-steps'); if (!host) return;
    const plan = setupSteps();
    host.replaceChildren();
    for (const s of plan.steps) {
      const pill = document.createElement('span');
      pill.className = `avr-step-pill${s.done ? ' avr-step-done' : ''}`;
      pill.setAttribute('data-step', s.id);
      pill.textContent = `${s.done ? '✓ ' : '○ '}${s.label}: ${s.detail}`;
      host.append(pill);
    }
  }
  // Declared physical master (read-only mirror): the canonical Routing select
  // stays the single device selector (U18); here the Scene only declares which
  // device the 1:1 assignment will use, so the user never has to change pages
  // just to discover it. No second selector, no new state.
  function renderMasterNote() {
    const el = byId('patchbay-master-note'); if (!el) return;
    const sel = byId('playback-endpoint-select');
    const ep = sel?.value || '';
    const opt = ep ? [...sel.options].find(o => o.value === ep) : null;
    el.textContent = ep
      ? `Scheda master corrente (Routing → Uscita): ${opt ? opt.textContent : ep} — «Assegna tutto (1:1)» usa questa scheda; la scelta del dispositivo resta in Patchbay & I/O, qui è solo dichiarata.`
      : 'Scheda master corrente: nessuna — seleziona l’uscita in Patchbay & I/O → Periferica di riproduzione (qui non viene dedotta dal nome scheda).';
  }
  function renderDetection() {
    const text = inputLabel();
    for (const id of ['channel-input-stream-badge', 'home-input-stream-badge']) {
      const el = byId(id); if (el) el.textContent = text;
    }
    const planEl = byId('channel-matrix-plan');
    if (planEl) { const p = matrixPlan(); planEl.textContent = `Matrice ${p.matrixMode} · ${p.action} (${p.inputChannels} → ${p.outputChannels} canali): ${p.note}`; }
    const summaryEl = byId('channel-mapper-summary');
    if (summaryEl) { const f = model.format === 'stereo' ? 'Stereo 2.0' : model.format; const modeLbl = model.matrixMode === 'auto' ? 'Auto' : model.matrixMode === 'direct' ? 'Diretto' : 'Forza Surround'; summaryEl.textContent = `${f} · ${modeLbl} · ${model.inputStream.label}`; }
    renderMultichannelLightPolicy();
    renderSetupSteps();
    renderStandardPath(); // STANDARD: plain-language detected/proposed summary
  }
  function setMatrixMode(mode) {
    if (!MATRIX_MODES.includes(mode)) return;
    model.matrixMode = mode;
    const sel = byId('channel-matrix-mode'); if (sel) sel.value = mode;
    renderDetection();
  }
  function setDecoder(decoder) {
    // Predisposition only: value is stored for the future backend, UI stays disabled.
    if (!DECODERS.includes(decoder)) return;
    model.decoder = decoder;
    renderDetection();
  }
  // Predisposed Dolby intent plan (mock UI): declares what COULD be accepted on
  // optical/HDMI and on how many base channels it would decode. No probe, no
  // decoder, no negotiation happens here — the future backend owns all of it.
  function dolbyPlan() {
    const f = DOLBY_FORMATS[model.dolbyFormat] || DOLBY_FORMATS.none;
    const transports = f.transports.map(t => t === 'hdmi' ? 'HDMI' : 'ottica').join(' / ');
    return {
      id: model.dolbyFormat, codec: f.codec, baseChannels: f.baseChannels,
      transports: [...f.transports], objects: !!f.objects, matrix: !!f.matrix,
      packaging: f.packaging || 'bitstream IEC 61937', detected: false,
      note: `${f.label} · canali base ${f.baseChannels}${f.objects ? ' + oggetti' : ''}${f.matrix ? ' (matrice, non canali discreti)' : ''} · trasporto ${transports} · pacchettizzazione ${f.packaging || 'bitstream'} · predisposizione locale, nessun decoder/negoziazione attivo.`,
    };
  }
  // Predisposed input-format scanner (mock UI): declares which future probes
  // WOULD identify the incoming essence (S/PDIF/HDMI bitstream header, MPEG-TS,
  // ROUTE/MMTP, DASH/HLS manifest/segments, file container). No probe runs
  // today — the backend must publish detected codec/channels/rate before the
  // button is ever enabled; until then the format stays a manual selection.
  // Autoscan (MC-GUI-01): active predisposition scan. It re-reads the
  // read-only inventory + any detected input geometry and re-derives the
  // declared compressed format and the load format — it also runs on every
  // inventory/device/format change, so a source-type switch is picked up
  // without manual re-selection. It never invents a signal: with no detected
  // input it declares the PCM-stereo fallback honestly and keeps any manual
  // compressed-format intent only when it fits the physical capacity.
  // Backend-published detected geometry (MC-GUI-01/MC-DEC-01): strict,
  // fail-closed validation of the /api/v1/mc-listener `inputStream`
  // contract. Anything malformed or out of range is NEVER accepted as a
  // detection (last valid state kept); a clean undetected payload resets
  // to the honest no-signal state. On a real geometry change the existing
  // autoscan predisposition re-derives the layout within physical
  // capacity (setFormat hard gate still applies, never weakened).
  function setInputStream(stream) {
    const prevKey = `${model.inputStream.detected}|${model.inputStream.channels}`;
    if (!stream || typeof stream !== 'object') return null;
    const ch = Number(stream.channels);
    const rate = stream.sampleRateHz == null ? null : Number(stream.sampleRateHz);
    const wellFormed = typeof stream.detected === 'boolean'
      && typeof stream.codec === 'string' && stream.codec.length > 0 && stream.codec.length <= 32
      && typeof stream.label === 'string' && stream.label.length > 0 && stream.label.length <= 160
      && (rate === null || (Number.isFinite(rate) && rate >= 8000 && rate <= 192000));
    if (!wellFormed) return null;
    if (stream.detected) {
      if (!Number.isInteger(ch) || ch < 2 || ch > 8) return null;
      if (rate !== null && !Number.isFinite(rate)) return null;
      model.inputStream = {
        detected: true, codec: stream.codec, label: stream.label,
        channels: ch, sampleRateHz: rate,
        ...(typeof stream.layout === 'string' && layoutChannelCount(stream.layout) === ch ? { layout: stream.layout } : {}),
        ...(typeof stream.source === 'string' && stream.source ? { source: stream.source } : {}),
      };
    } else {
      if (ch !== 0) return null;
      model.inputStream = { ...INACTIVE_INPUT, label: stream.label || INACTIVE_INPUT.label };
    }
    renderDetection();
    const changed = `${model.inputStream.detected}|${model.inputStream.channels}` !== prevKey;
    // Anche senza cambio chiave (es. stessa sorgente rilevata dopo un cambio
    // scheda/capacita'): l'autoscan va rieseguito, altrimenti la nota resta
    // ancorata alla vecchia capacita' fisica dichiarata (regressione U14b).
    if (changed || model.inputStream.detected) { renderScanner(); runAutoscan(); }
    return scannerPlan();
  }
  function scannerPlan() {
    const probes = [...new Set(Object.values(DOLBY_FORMATS).map(f => f.packaging || 'bitstream IEC 61937'))];
    const cap = physicalCapacity();
    const detected = !!model.inputStream.detected;
    const inCh = Number(model.inputStream.channels) || 0;
    // Canonical detected layout wins (backend-declared, e.g. 6ch -> '5.1');
    // only then fall back to the first FORMAT_ORDER layout with that count.
    const declared = layoutChannelCount(model.inputStream.layout) === inCh ? model.inputStream.layout : null;
    const proposed = detected && inCh > 0
      ? (declared || FORMAT_ORDER.find(f => layoutChannelCount(f) === inCh) || null)
      : 'stereo';
    const fits = proposed ? (!cap.known || (layoutChannelCount(proposed) || 99) <= cap.channels) : false;
    return {
      capability: 'autoscan-ui', active: true, detected,
      probes, physicalCapacity: cap,
      proposedFormat: fits ? proposed : null,
      note: detected
        ? `Autoscan: sorgente rilevata ${inCh} canali (${model.inputStream.codec}${model.inputStream.source ? ' · ' + model.inputStream.source : ''}) · proposto ${fits ? proposed.toUpperCase() : 'oltre capacità fisica — nessun layout forzato'} · capacità fisica ${cap.known ? cap.channels + ' canali' : 'needs-verification'} · backend probe attivo; nessun decoder applica la geometria senza Guardian.`
        : `Autoscan: nessun segnale rilevato dal backend (probe essenza/capture in ascolto) · fallback dichiarato PCM stereo 2.0 · capacità fisica ${cap.known ? cap.channels + ' canali' : 'needs-verification'} · si riaggiorna a ogni cambio device/formato sorgente.`,
    };
  }
  function renderScanner() {
    const plan = scannerPlan();
    const note = byId('scene-scan-note');
    if (note) note.textContent = plan.note;
    const btn = byId('scene-scan');
    if (btn) btn.disabled = false; // autoscan predisposition: re-reads inventory+input, invents nothing
    return plan;
  }
  function runAutoscan() {
    refreshFormatConstraints();
    const plan = scannerPlan();
    if (plan.detected && plan.proposedFormat && plan.proposedFormat !== model.format) setFormat(plan.proposedFormat);
    else if (!plan.detected && model.inputStream.channels === 0 && model.dolbyFormat === 'none' && model.format !== 'stereo') {
      const cap = physicalCapacity();
      if (!cap.known || (layoutChannelCount(model.format) || 99) > cap.channels) setFormat('stereo');
    }
    renderScanner();
    return plan;
  }
  // Lightweight multichannel policy for VM42 (mock UI / intent only): the
  // audiophile stereo chain must NOT be replicated on every extra channel.
  // Future multichannel processing is limited to matrix mixing/downmix/upmix,
  // per-channel/per-slot volume, crossover/bass management and light EQ.
  // Long per-channel FIR/CAF, upsampling, DSD/DoP modulation, heavy limiter
  // and heavy DSP analysis stay excluded. No coefficients or backend calls.
  function multichannelLightPlan() {
    const plan = matrixPlan();
    const multichannelDetected = model.inputStream.detected === true && Number(model.inputStream.channels) > 2;
    return {
      capability: 'mock-ui', policy: 'light-multichannel', target: 'VM42', active: false, multichannelDetected,
      allowedOperations: ['matrix-mixing-downmix-upmix', 'per-channel-volume', 'crossover-bass-management', 'light-eq'],
      excludedOperations: ['per-channel-long-fir', 'upsampling', 'dsd-dop-modulation', 'heavy-limiter', 'heavy-analysis'],
      inputChannels: plan.inputChannels, outputChannels: plan.outputChannels,
      outputSlots: plan.outputSlots, matrixMode: plan.matrixMode, action: plan.action,
      note: `Multicanale leggero (VM42): solo miscelazione ${plan.action}, volume per canale/slot, crossover/bass management ed EQ leggero; escluse FIR lunghi per-canale, upsampling, DSD/DoP, limiter pesanti e analisi DSP pesanti. Predisposizione locale, nessun coefficiente/backend attivo.`,
    };
  }
  function renderMultichannelLightPolicy() {
    const plan = multichannelLightPlan();
    const note = byId('scene-multichannel-light-note');
    if (note) note.textContent = plan.note;
    return plan;
  }
  function setDolbyFormat(id) {
    if (!DOLBY_FORMATS[id]) return;
    model.dolbyFormat = id;
    for (const elId of ['scene-dolby', 'channel-dolby']) { const el = byId(elId); if (el && el.value !== id) el.value = id; }
    const note = byId('scene-dolby-note');
    if (note) note.textContent = `Formato compresso in ingresso: ${dolbyPlan().note}`;
    renderScanner();
    try { global.dispatchEvent(new CustomEvent('chronaura-dolby-change', { detail: { dolbyFormat: id } })); } catch {}
  }
  // MC-GUI-01: the validated staged 'mc' block consumed by the Control
  // Plane (studio/multichannel.py). Stereo returns null so the stereo
  // payload stays byte-identical. Zone delay/level are per-slot mock DSP;
  // they are NOT mapped to per-channel engine delays (slot order != ALSA
  // channel order), so only format/topology cross to the staged contract.
  // 5.1 can use bass_management (discrete LFE in the 6-channel stream);
  // every other MC format is identity passthrough at device channels.
  function mcStagedBlock() {
    const f = model.format;
    // MC-ROUTE-01/U19: forced destination ('2.0' Lo/Ro, '2.1'/'2.2' con sub)
    // with a multichannel loaded format stages the explicit matrix
    // (topology=matrix, output_channels = destination channels); with a
    // stereo loaded format nothing is invented (stereo engine owns 2.0).
    // 'same' keeps the historical behavior.
    if (model.outputFormat !== 'same') {
      const mat = forcedDestinationMatrix(f, model.outputFormat);
      if (!mat) return null;
      const srcNames = layoutChannelNames(f);
      const dstNames = outputChannelNames();
      if (!srcNames || srcNames.length < 3 || !dstNames) return null;
      if (dstNames.length >= srcNames.length && model.outputFormat !== '2.0') return null;
      const block = { channels: srcNames.length, layout: model.outputFormat, topology: 'matrix', output_channels: dstNames.length, matrix_high: mat.matrix_high, matrix_low: mat.matrix_low };
      const binding = patchbayBinding(dstNames);
      if (binding) Object.assign(block, binding);
      return block;
    }
    if (f === 'stereo') return null;
    const channels = slots().reduce((n, s) => n + s.channels, 0);
    if (channels < 3 || channels > 8 || !['2.1', '2.2', '3.0', '3.1', '3.2', '4.0', '4.1', '4.2', '5.0', '5.1', '5.2', '6.1', '7.0', '7.1'].includes(f)) return null;
    const block = { channels, layout: f, topology: f === '5.1' ? 'bass_management' : 'identity' };
    if (block.topology === 'bass_management') block.crossover_hz = 80;
    const binding = patchbayBinding(outputChannelNames());
    if (binding) Object.assign(block, binding);
    return block;
  }
  function setOutputFormat(value) {
    if (!OUTPUT_FORMATS.includes(value)) return;
    model.outputFormat = value;
    const sel = byId('channel-output-format'); if (sel) sel.value = value;
    renderDetection(); renderPatchbay();
  }
  function state() {
    return {
      format: model.format,
      inputStream: { ...model.inputStream },
      matrixMode: model.matrixMode,
      decoder: model.decoder,
      outputFormat: model.outputFormat,
      dolbyFormat: model.dolbyFormat,
      dolbyPlan: dolbyPlan(),
      patchbay: Object.fromEntries(Object.entries(model.patchbay).map(([name, entry]) =>
        [name, entry === 'muted' ? 'muted' : { endpoint: entry.endpoint, slot: entry.slot }])),
      patchbayBinding: patchbayBinding(outputChannelNames()),
      scannerPlan: scannerPlan(),
      multichannelLightPlan: multichannelLightPlan(),
      matrixPlan: matrixPlan(),
      slots: slots().map(s => ({
        id: s.id, label: s.label, channels: s.channels,
        endpointId: model.assignments[s.id] || '',
        delayMs: ensureZone(s.id).delayMs, levelDb: ensureZone(s.id).levelDb,
      })),
    };
  }
  // U25 (MC-GUI-01, 14-12-2026): wizard GUIDATO solo multicanale, soft
  // (scroll/focus al blocco + outline) invece che hard (nascondere il DOM),
  // cosi' i render esistenti restano intatti. Stato effimero di pagina
  // (niente storage/payload): il gate Avanti deriva da setupSteps() U20:
  // speakers richiede un formato MC impostato, outputs il binding completo;
  // input e levels non bloccano. In Stereo la card e' nascosta (U12).
  // STANDARD listening path (MC-GUI-01, UX Transformation): plain-language
  // summary of the EXISTING autoscan/setup state for a non-technical user.
  // Pure derived view over scannerPlan()/setupSteps()/mcStagedBlock(): no new
  // storage, payload fields or endpoint. It never declares the system ready:
  // detected/proposed/assigned are stated separately and the runtime stays
  // "non ancora applicato" until the existing save/apply flow runs. The single
  // button reuses oneTouchGo() (never a parallel assignment path); on refusal
  // oneTouchGo already opens #mc-advanced with the reason.
  function standardPathPlan() {
    const plan = scannerPlan();
    const steps = Object.fromEntries(setupSteps().steps.map(s => [s.id, s]));
    const block = mcStagedBlock();
    const cap = plan.physicalCapacity;
    const detectedText = plan.detected
      ? `Rilevato: ${model.inputStream.label} · ${plan.detectedChannels ?? model.inputStream.channels} canali` + (model.inputStream.sampleRateHz ? ` · ${model.inputStream.sampleRateHz} Hz` : '')
      : 'Rilevato: nessun segnale ancora — accendi TV o sorgente e attendi il rilevamento automatico.';
    let proposedText;
    if (!plan.detected) proposedText = 'Uscite: in attesa del segnale rilevato e delle uscite dichiarate.';
    else if (plan.proposedFormat) proposedText = `Proposta: ${String(plan.proposedFormat).toUpperCase()} entro le uscite dichiarate (${cap.known ? cap.channels + ' canali' : 'capacità needs-verification'})${steps.outputs?.done ? ' · uscite assegnate, da salvare' : ' · uscite da assegnare'}.`;
    else proposedText = `Proposta: la sorgente supera le uscite dichiarate${cap.known ? ` (${cap.channels} canali)` : ' (capacità needs-verification)'} — nessun layout viene inventato: apri le Avanzate per scegliere una destinazione entro capacità.`;
    if (model.outputFormat !== 'same') proposedText += ` Destinazione forzata ${model.outputFormat.toUpperCase()} dichiarata nelle Avanzate.`;
    const hint = block
      ? 'Assegnazione staged pronta da salvare con «Salva DSP» (o «Seleziona e Applica uscita»). Runtime Engine multicanale non ancora applicato finché il salvataggio e il motore MC qualificato non lo confermano.'
      : 'Runtime Engine multicanale non ancora applicato: completa l’assegnazione (bottone qui o Avanzate) e salva; nessuna riproduzione viene dichiarata attiva da questa pagina.';
    return { detectedText, proposedText, hint, readyToSave: !!block };
  }
  function renderStandardPath() {
    const det = byId('mc-standard-detected'), prop = byId('mc-standard-proposed'), hint = byId('mc-standard-hint');
    if (!det || !prop || !hint) return null;
    const plan = standardPathPlan();
    det.textContent = plan.detectedText;
    prop.textContent = plan.proposedText;
    hint.textContent = plan.hint;
    return plan;
  }
  const MC_WIZARD_STEPS = [
    { id: 'input', label: 'Passo 1 di 4 · Sorgente', anchor: 'channel-input-stream-badge' },
    { id: 'speakers', label: 'Passo 2 di 4 · Speaker setup', anchor: 'channel-format' },
    { id: 'outputs', label: 'Passo 3 di 4 · Uscite fisiche', anchor: 'channel-patchbay' },
    { id: 'levels', label: 'Passo 4 di 4 · Livelli / distanze', anchor: 'channel-zone-dsp-card' },
  ];
  let mcWizard = { guided: false, index: 0 };
  function mcWizardBlockReason(stepId) {
    const done = Object.fromEntries(setupSteps().steps.map(s => [s.id, s.done]));
    if (stepId === 'speakers' && !done.speakers) return 'Speaker setup incompleto: imposta un formato multicanale (oltre lo stereo) entro la capacità fisica dichiarata — i layout oltre capacità restano disabilitati (U11).';
    if (stepId === 'outputs' && !done.outputs) return 'Uscite fisiche incomplete: assegna ogni canale logico a scheda+slot o dichiaralo muted nella Patchbay MC — finché la copertura è incompleta nessun binding viene staged.';
    return null;
  }
  function mcWizardSummary() {
    const block = mcStagedBlock();
    if (!block) return 'Riepilogo wizard: nessun blocco mc staged (formato stereo o binding incompleto) — il salvataggio resta quello stereo invariato.';
    const devs = block.playback_devices || (block.playback_endpoint ? [block.playback_endpoint] : []);
    return `Riepilogo wizard: layout ${block.layout} · ${block.channels} canali in ingresso → ${block.output_channels || block.channels} in uscita · topologia ${block.topology}` +
      (devs.length ? ` · uscite su ${devs.length} device (master = ${devs[0]})` : ' · binding non ancora completo') +
      ' — runtime Engine multicanale non ancora applicato.';
  }
  function renderMcWizard() {
    const nav = byId('mc-wizard-nav'), mode = byId('mc-wizard-mode'), note = byId('mc-wizard-note');
    if (!nav || !mode) return;
    // One-Touch & Go: the guided wizard lives inside #mc-advanced; keep it
    // open while guided so the step anchors stay reachable (closed otherwise).
    const adv = byId('mc-advanced');
    if (adv && mcWizard.guided && document.body?.dataset?.processingMode === 'multichannel') adv.open = true;
    const guided = mcWizard.guided && document.body?.dataset?.processingMode === 'multichannel';
    nav.hidden = !guided;
    mode.value = mcWizard.guided ? 'guided' : 'free';
    document.body.classList.toggle('mc-wizard-on', guided);
    document.querySelectorAll('.mc-wizard-current').forEach(el => el.classList.remove('mc-wizard-current'));
    const summary = byId('mc-wizard-summary');
    if (!guided) { if (summary) summary.textContent = ''; return; }
    const step = MC_WIZARD_STEPS[Math.min(mcWizard.index, MC_WIZARD_STEPS.length - 1)];
    const label = byId('mc-wizard-step-label');
    if (label) label.textContent = step.label;
    if (summary) summary.textContent = mcWizardSummary();
    const reason = mcWizardBlockReason(step.id);
    if (note) note.textContent = reason || '';
    const el = byId(step.anchor);
    if (el) { el.classList.add('mc-wizard-current'); el.scrollIntoView({ behavior: 'smooth', block: 'center' }); }
    let host = el;
    while (host && host.tagName !== 'DETAILS') host = host.parentElement;
    if (host) host.open = true;
  }
  function mcWizardGo(delta) {
    const step = MC_WIZARD_STEPS[Math.min(mcWizard.index, MC_WIZARD_STEPS.length - 1)];
    const note = byId('mc-wizard-note');
    if (delta > 0) {
      const reason = mcWizardBlockReason(step.id);
      if (reason) { if (note) note.textContent = reason; return; }
    }
    mcWizard.index = Math.max(0, Math.min(MC_WIZARD_STEPS.length - 1, mcWizard.index + delta));
    renderMcWizard();
  }
  function setMcWizardMode(mode) {
    if (!['free', 'guided'].includes(mode)) return;
    mcWizard.guided = mode === 'guided';
    if (mcWizard.guided) mcWizard.index = 0;
    renderMcWizard();
  }
  function bind() {
    if (bound) return; bound = true;
    byId('channel-format')?.addEventListener('change', ev => setFormat(ev.target.value));
    byId('channel-matrix-mode')?.addEventListener('change', ev => setMatrixMode(ev.target.value));
    byId('channel-output-format')?.addEventListener('change', ev => setOutputFormat(ev.target.value));
    byId('channel-decoder')?.addEventListener('change', ev => setDecoder(ev.target.value));
    byId('scene-dolby')?.addEventListener('change', ev => setDolbyFormat(ev.target.value));
    byId('channel-dolby')?.addEventListener('change', ev => setDolbyFormat(ev.target.value));
    byId('scene-scan')?.addEventListener('click', () => runAutoscan());
    byId('mc-wizard-mode')?.addEventListener('change', ev => setMcWizardMode(ev.target.value));
    byId('mc-wizard-next')?.addEventListener('click', () => mcWizardGo(1));
    byId('mc-wizard-back')?.addEventListener('click', () => mcWizardGo(-1));
    byId('mc-onetouch-go')?.addEventListener('click', () => oneTouchGo());
    byId('mc-standard-go')?.addEventListener('click', () => { oneTouchGo(); renderStandardPath(); });
    // U17: il selettore globale smista i due pulsanti esistenti — in
    // per-funzione entrambi assegnano per gruppo (stessa azione dichiarata);
    // in automatico restano 1:1 scheda singola (U15) / distribuito (U16).
    byId('channel-patchbay-mode')?.addEventListener('change', () => renderFunctionSelectors());
    byId('channel-patchbay-assign-all')?.addEventListener('click', () => patchbayAssignMode() === 'per-function' ? assignByFunctionPatchbay() : assignAllPatchbay());
    byId('channel-patchbay-assign-distributed')?.addEventListener('click', () => patchbayAssignMode() === 'per-function' ? assignByFunctionPatchbay() : assignDistributedPatchbay());
    byId('playback-endpoint-select')?.addEventListener('change', () => runAutoscan());
    setDolbyFormat(model.dolbyFormat);
    refreshFormatConstraints(); renderScanner();
    const canonical = byId('playback-endpoint-select');
    if (canonical) new MutationObserver(() => { renderSlots(); renderPatchbay(); refreshFormatConstraints(); renderScanner(); renderMasterNote(); }).observe(canonical, { childList: true, attributes: true, attributeFilter: ['disabled'] });
    renderSlots(); renderZones(); renderDetection(); renderPatchbay(); renderMasterNote();
  }
  // MC-GUI-01 DEC-12 (isolamento freeze 2.0): la stanza isometrica vive in
  // assets/js/multichannel/room_stage.js, fuori da questo file condiviso.
  // Qui resta solo zoneForChannel come shim pubblico additivo (riferimento
  // live alla zona del modello per inspector/strip isolati); nessuna logica
  // stereo/MC esistente viene modificata.
  function zoneForChannel(name) {
    for (const s of slots()) {
      if ((name === 'FL' || name === 'FR') && s.id === 'front') return ensureZone(s.id);
      if (name === 'C' && ['center','center_sub'].includes(s.id)) return ensureZone(s.id);
      if (String(name).startsWith('LFE')) {
        if (name === 'LFE2' ? s.id === 'sub2' : (s.id === 'sub' || s.id === 'center_sub')) return ensureZone(s.id);
      }
      if ((name === 'SL' || name === 'SR') && s.id === 'surround') return ensureZone(s.id);
      if (name === 'Cs' && s.id === 'rear_center') return ensureZone(s.id);
      if ((name === 'Lrs' || name === 'Rrs') && s.id === 'rear') return ensureZone(s.id);
    }
    return null;
  }
  // (renderRoomStage/renderRoomInspector/renderAdvancedStudio/setMcRoomView/
  // initRoomStage: traslocati in assets/js/multichannel/room_stage.js)
  // renderAdvancedStudio/setMcRoomView/initRoomStage: vedi nota sopra
  // (traslocati in assets/js/multichannel/room_stage.js).
  global.ChronauraChannelMapper = { FORMATS, FORMAT_ORDER, MATRIX_MODES, DECODERS, OUTPUT_FORMATS, DOLBY_FORMATS, CODEC_FORMATS, bind, setFormat, setMatrixMode, setDecoder, setOutputFormat, setDolbyFormat, dolbyPlan, setInputStream, scannerPlan, renderScanner, runAutoscan, refreshFormatConstraints, physicalCapacity, layoutChannelCount, multichannelLightPlan, renderMultichannelLightPolicy, renderSlots, renderZones, renderDetection, renderPatchbay, assignAllPatchbay, assignDistributedPatchbay, assignByFunctionPatchbay, oneTouchGo, renderFunctionSelectors, patchbayAssignMode, PATCHBAY_GROUPS, syncCanonicalPlaybackFromPatchbay, declaredCapacities, setMcWizardMode, mcWizardBlockReason, mcWizardSummary, MC_WIZARD_STEPS, outputChannelNames, patchbayBinding, matrixPlan, state, mcStagedBlock, stereoDownmixMatrix, forcedDestinationMatrix, setupSteps, zoneForChannel, standardPathPlan, renderStandardPath };
})(typeof window !== 'undefined' ? window : globalThis);
