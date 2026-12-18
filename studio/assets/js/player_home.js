'use strict';
/* Player Home (GUI-01 minimal layout): presentation only, no new DSP/routing state.
   Every control mirrors existing DOM bindings and delegates to existing handlers. */
(function (global) {
  const byId = id => document.getElementById(id);
  let bound = false, lastNonMuteGain = -6, syncingMaster = false;
  const telemetryOpen = () => !!byId('home-telemetry-details')?.open;
  const analyzerVisible = () => {
    const panel = byId('page-lab'), card = byId('analyzer-card');
    return !!panel?.classList.contains('show') && !!card &&
      global.getComputedStyle(card).display !== 'none' && card.getClientRects().length > 0;
  };
  global.ChronauraLazyUI = { telemetryVisible: telemetryOpen, analyzerVisible };

  function syncBadge() {
    const detail = byId('status-badge-detail'); if (!detail) return;
    const cpu = byId('host-cpu')?.textContent?.trim() || 'N/D';
    const load = byId('dsp-load')?.textContent?.trim() || 'N/D';
    const xrun = byId('xrun-count')?.textContent?.trim() || 'N/D';
    const pill = byId('api-pill')?.textContent || '';
    const state = pill.includes('ENGINE CONNESSO') ? 'Sistema OK' : pill.includes('NON RAGGIUNGIBILE') ? 'API non raggiungibile' : 'API online · Engine off';
    detail.textContent = `${state} · DSP ${cpu !== 'N/D' ? cpu : load} · XRUN ${xrun}`;
  }

  function syncPreset() {
    const mode = byId('path-mode'), preset = byId('home-preset'), toggle = byId('home-dsp-toggle');
    if (!mode) return;
    const value = mode.value || 'fir';
    const advanced = document.body.classList.contains('advanced-mode');
    if (preset) {
      for (const option of preset.options) {
        const label = option.dataset[advanced ? 'advancedLabel' : 'baseLabel'];
        if (label) option.textContent = label;
      }
      preset.value = value;
      if (value === 'pcm_direct' && preset.selectedOptions?.[0]?.disabled) preset.value = 'fir';
    }
    const dspOn = !['direct', 'direct_dsd'].includes(value);
    if (toggle) {
      toggle.textContent = advanced ? (dspOn ? 'DSP ON' : 'DSP OFF') : (dspOn ? 'Elaborazione attiva' : 'Elaborazione diretta');
      toggle.setAttribute('aria-pressed', String(dspOn));
      toggle.classList.toggle('primary', dspOn);
    }
    const profile = byId('home-active-profile'); if (!profile) return;
    const text = id => byId(id)?.selectedOptions?.[0]?.textContent?.trim() || 'N/D';
    const modeLabel = preset?.selectedOptions?.[0]?.textContent?.trim() || value;
    const isDsdPath = value === 'dsd' || value === 'direct_dsd';
    // TST-109: the modulator select lives only in Config (#mod-select
    // canonical). Rack keeps a read-only status line reflecting that choice;
    // no modulator control is offered here.
    const modState = byId('home-mod-state');
    if (modState) modState.textContent = value === 'direct_dsd'
      ? `Modulatore: ${text('mod-select')} · 1:1 senza FIR/CAF (rate nativi 44100/88200/176400 Hz) · scelta in Config`
      : value === 'dsd' ? `Modulatore: ${text('mod-select')} · scelta in Config`
      : value === 'direct' ? 'Modulatore: non applicabile (percorso Direct PCM) · eventuale modulatore si sceglie in Config'
      : 'Modulatore: non applicabile al percorso corrente';
    profile.textContent = advanced
      ? `Profilo attivo: ${modeLabel} · FIR ${text('filter-select')} · EQ ${text('eq-select')}${isDsdPath ? ` · Mod ${text('mod-select')}` : ''}`
      : `Percorso selezionato: ${modeLabel}`;
  }

  function syncQuickRoutes() {
    for (const [quickId, canonicalId] of [['home-quick-input', 'capture-endpoint-select'], ['home-quick-output', 'playback-endpoint-select']]) {
      const quick = byId(quickId), canonical = byId(canonicalId); if (!quick || !canonical) continue;
      const signature = [...canonical.options].map(o => `${o.value}\u001f${o.textContent}`).join('\u001e');
      if (quick.dataset.signature !== signature) {
        quick.replaceChildren();
        for (const opt of canonical.options) { const c = document.createElement('option'); c.value = opt.value; c.textContent = opt.textContent; quick.append(c); }
        quick.dataset.signature = signature;
      }
      if (document.activeElement !== quick) quick.value = canonical.value;
      quick.disabled = canonical.disabled;
    }
    const summary = byId('home-route-summary');
    if (summary) summary.textContent = `Ingresso: ${byId('capture-device-state')?.textContent?.trim() || 'N/D'} · Uscita: ${byId('playback-device-state')?.textContent?.trim() || 'N/D'}`;
  }

  function markDirty() {
    const msg = byId('staged-msg');
    if (msg && !msg.textContent.includes('non salvate')) msg.textContent = 'Modifiche locali non salvate. Il refresh automatico non le sovrascriverà.';
  }
  function setPreset(value) {
    const mode = byId('path-mode'); if (!mode) return;
    mode.value = value; mode.dispatchEvent(new Event('change', { bubbles: true }));
    markDirty(); syncPreset();
  }
  // TST-109: no setModulator on Rack — the canonical modulator select is
  // #mod-select in Config only. Rack shows status (syncPreset) but never
  // changes the modulator.
  // U13c-fix: studio.js keeps `simulationInfo` as a module-scoped `let`, so
  // `global.simulationInfo` is undefined in production and the old try/catch
  // never fell through to the body class. Sandbox detection must OR both
  // facts (window flag when present, body.simulation-mode set by
  // renderSimulation) — never one alone.
  function inSandbox() {
    try { if (global.simulationInfo && global.simulationInfo.enabled) return true; } catch (_) {}
    return document.body?.classList.contains('simulation-mode') || false;
  }

  // Rack master switch Stereo <-> Multichannel: presentation-only intent over the
  // existing single source of truth (ChronauraChannelMapper). It drives the model
  // format (which already syncs #channel-format / #scene-format, slots and DSP
  // zones in every page) and body[data-processing-mode], so CSS can fade the
  // multichannel-only surfaces site-wide. No DSP/route/backend state is touched.
  const PROCESSING_MODES = { stereo: 'stereo', multi: 'multichannel' };
  function currentMultFmt() {
    const f = global.ChronauraChannelMapper?.state?.().format || 'stereo';
    return f === 'stereo' ? 'stereo' : f;
  }
  function syncProcessingModeToggle() {
    const btn = byId('rack-multichannel-toggle'); if (!btn) return;
    const fmt = currentMultFmt();
    const multi = fmt !== 'stereo';
    btn.setAttribute('aria-pressed', String(multi));
    // GUI-05: il pulsante Rack dichiara la sola modalita' di processing.
    // Il formato concreto (5.1, 7.1, ...) resta nel modello e in
    // body[data-processing-format], ma non e' un limite generale del
    // multicanale ne' un valore negoziato con l'hardware.
    btn.textContent = multi ? 'Multicanale' : 'Stereo';
    btn.classList.toggle('primary', multi);
    // STANDARD intent (§4): Musica = Stereo engine path, Film e TV = MC path.
    // Presentation intent only: both delegate to setProcessingMode below, so
    // capacity gate U11/U13, autoscan and Freeze 2.0 stay exactly as qualified.
    const intentMusic = byId('intent-music'), intentFilm = byId('intent-film');
    intentMusic?.setAttribute('aria-pressed', String(!multi));
    intentFilm?.setAttribute('aria-pressed', String(multi));
    intentMusic?.classList.toggle('primary', !multi);
    intentFilm?.classList.toggle('primary', multi);
    document.body.dataset.processingMode = multi ? PROCESSING_MODES.multi : PROCESSING_MODES.stereo;
    document.body.dataset.processingFormat = fmt;
    // GUI-05/U7: in multicanale il blocco preset stereo e' nascosto da CSS
    // (.stereo-dsp-surface); questo sommario dichiara solo il formato del
    // modello, senza millantare preset/FIR/EQ/modulatore stereo ne runtime.
    const mcSummary = byId('home-mc-profile');
    if (mcSummary) {
      const outFmt = global.ChronauraChannelMapper?.state?.().outputFormat;
      mcSummary.textContent = `Profilo multicanale: ${fmt}${outFmt && outFmt !== 'same' ? ` · destinazione ${outFmt}` : ''} · runtime Engine non ancora applicato`;
    }
  }
  // MC-GUI-01/U13: the Rack switch must never look dead. Historically it
  // called setFormat('5.1') unconditionally; since the U11 physical-capacity
  // gate, that call is (correctly) rejected on a stereo-only card, so the
  // click appeared to do nothing. Now pick 5.1 when it fits, otherwise the
  // largest multichannel layout within the declared physical capacity; if
  // no multichannel layout fits, stay in Stereo and say so explicitly (HUD
  // + capacity note) instead of failing silently.
  function largestMultichannelFormat(mapper) {
    const order = mapper.FORMAT_ORDER || ['stereo', '2.1', '2.2', '3.0', '3.1', '3.2', '4.0', '4.1', '4.2', '5.0', '5.1', '5.2', '6.1', '7.0', '7.1'];
    const cap = mapper.physicalCapacity ? mapper.physicalCapacity() : { known: false, channels: null };
    const fits = f => !cap.known || (mapper.layoutChannelCount(f) || 99) <= cap.channels;
    const candidates = ['5.1', ...[...order].reverse().filter(f => f !== 'stereo' && f !== '5.1')];
    return { format: candidates.find(fits) || null, cap };
  }
  // MC-GUI-01/U13c (Sandbox only): the physical-capacity gate stays hard for
  // real devices, but in the virtual test bench the simulated multichannel
  // output must be reachable from the Rack toggle itself. Find (never guess)
  // an already-declared simulated playback endpoint with >=3 channels:
  // simulated flag / sim: prefix are the machine facts, capacity comes from
  // channel_counts/channels of the read-only inventory, never the device name.
  function sandboxEndpointCapacity(item) {
    const ep = item?.ep || item || {};
    const counts = ep.channel_counts || ep.channelCounts || null;
    const nums = (Array.isArray(counts) && counts.length ? counts : [ep.channels ?? ep.max_channels ?? ep.maxChannels])
      .filter(v => Number.isInteger(v) && v > 0);
    return nums.length ? Math.max(...nums) : null;
  }
  function findSandboxMultichannelEndpoint() {
    if (!inSandbox()) return null;
    const model = global.ChronauraEndpoints;
    if (!model || typeof model.normalize !== 'function') return null;
    let items = [];
    try { items = model.normalize('playback', { includeSimulated: true }) || []; } catch (_) { return null; }
    const candidates = items
      .filter(item => item && item.id && (item.simulated || item.ep?.simulated || item.card?.simulated || String(item.id).startsWith('sim:')))
      .map(item => ({ id: item.id, channels: sandboxEndpointCapacity(item) }))
      .filter(item => item.channels != null && item.channels >= 3)
      .sort((a, b) => b.channels - a.channels);
    const canonical = byId('playback-endpoint-select');
    if (!canonical) return candidates[0] || null;
    // The endpoint must actually be an option of the canonical select
    // (studio.js populates it via endpointOptions/includeSimulated).
    return candidates.find(item => [...canonical.options].some(o => o.value === item.id)) || null;
  }
  function trySandboxMultichannel(mapper, endpoint) {
    const canonical = byId('playback-endpoint-select');
    if (!canonical || !endpoint?.id) return false;
    if (![...canonical.options].some(o => o.value === endpoint.id)) return false;
    canonical.value = endpoint.id;
    canonical.dispatchEvent(new Event('change', { bubbles: true }));
    try { global.ChronauraEndpoints?.setSelection?.('playback', endpoint.id); } catch (_) {}
    // U13c-fix: re-derive physical capacity NOW from the new selection; do
    // not depend on the next 3 s poll (renderDeviceSelectors would otherwise
    // restore the configured stereo value before the gate re-reads capacity).
    try { mapper.refreshFormatConstraints?.(); } catch (_) {}
    try { global.ChronauraHud?.clear?.('rack-mc-capacity'); } catch (_) {}
    // U13d-fix: called from within setProcessingModeInner (guard held) AND
    // from the HUD action (guard free): enter via Inner directly, otherwise
    // the anti-reentrancy guard would swallow this very call and the
    // one-click Sandbox switch could never succeed.
    setProcessingModeInner(mapper, true);
    const entered = currentMultFmt() !== 'stereo';
    // Persist the virtual selection through the canonical staged-save handler
    // (Sandbox-only endpoint; outside Sandbox this helper is never offered).
    try { byId('save-playback-device')?.click(); } catch (_) {}
    if (!entered) {
      // Never declare success on a failed sandbox switch: say so explicitly.
      try {
        global.ChronauraHud?.setPersistent('rack-mc-capacity', {
          severity: 'warn', title: 'Uscita virtuale multicanale non applicata',
          hint: `Selezione Sandbox impostata su ${endpoint.id} ma il Multicanale non è entrato (capacità ancora insufficiente o persistenza rifiutata). Resti in Stereo 2.0; controlla Uscita in Patchbay & I/O.`,
        });
      } catch (_) {}
    }
    return entered;
  }
  let enteringProcessingMode = false; // U13d: trySandboxMultichannel re-enters setProcessingMode(true); guard the recursion.
  function setProcessingMode(multi) {
    const mapper = global.ChronauraChannelMapper; if (!mapper) return;
    if (enteringProcessingMode) return; enteringProcessingMode = true;
    try { setProcessingModeInner(mapper, multi); } finally { enteringProcessingMode = false; }
  }
  function setProcessingModeInner(mapper, multi) {
    if (multi) {
      if (currentMultFmt() === 'stereo') {
        const { format, cap } = largestMultichannelFormat(mapper);
        if (!format) {
          // U13d (difetto utente 14-12-2026, Sandbox live: «clicco nella pagina
          // rack stereo e non switcha in multichannel»): in Sandbox, se esiste
          // gia' un endpoint simulato >=3ch dichiarato, il suo tentativo va
          // fatto AL CLICK (un click solo), non come secondo click dentro
          // l'HUD di fallimento. Fuori Sandbox questo ramo non cambia mai.
          const directSandboxEp = findSandboxMultichannelEndpoint();
          if (directSandboxEp && trySandboxMultichannel(mapper, directSandboxEp)) return;
          const msg = `Multicanale non selezionabile: la scheda playback dichiarata ha solo ${cap.channels} canali fisici (serve una scheda ≥3 canali, o un secondo device assegnato nel Virtual Patchbay MC). Resti in Stereo 2.0.`;
          const note = byId('scene-capacity-note');
          if (note) note.textContent = msg;
          // U13c: offer the sandbox-only escape hatch only when a declared
          // simulated >=3ch endpoint actually exists; outside Sandbox (or
          // without one) the hard U11/U13 block is exactly as before.
          const sandboxEp = findSandboxMultichannelEndpoint();
          const hint = sandboxEp
            ? `${msg} In Sandbox puoi provare l’uscita virtuale multicanale (${sandboxEp.id}, ${sandboxEp.channels} canali dichiarati): nessun device reale viene toccato.`
            : msg;
          if (note && sandboxEp) note.textContent = hint;
          try {
            const hudOpts = { severity: 'warn', title: 'Multicanale bloccato dalla capacità fisica', hint: hint, detail: 'Gate MC-GUI-01/U11-U13: nessun layout oltre i canali fisici dichiarati dall\'inventario viene mai dedotto dal nome della scheda.' };
            if (sandboxEp) hudOpts.action = { label: 'Prova l’uscita virtuale multicanale', fn: () => trySandboxMultichannel(mapper, sandboxEp) };
            global.ChronauraHud?.setPersistent('rack-mc-capacity', hudOpts);
          } catch (_) {}
          syncProcessingModeToggle();
          return;
        }
        mapper.setFormat(format);
      }
    } else {
      mapper.setFormat('stereo');
    }
    syncProcessingModeToggle();
  }

  // Master Volume = dedicated bottom-bar binding over the existing live gain_db channel.
  // It writes the canonical #live-gain and clicks the canonical #apply-live-gain handler
  // (sendLiveControl('gain_db', ...)); no new backend route/state is introduced.
  function applyMasterGain(valueDb) {
    const gain = Number(valueDb); if (!Number.isFinite(gain)) return false;
    if (gain > -24) lastNonMuteGain = gain;
    const slider = byId('master-volume'), live = byId('live-gain'), out = byId('master-volume-value'), msg = byId('master-bar-message');
    if (slider) slider.value = String(gain);
    if (out) out.textContent = `${gain.toFixed(1)} dB`;
    if (live) live.value = String(gain);
    if (msg) msg.textContent = inSandbox() ? 'Master Volume: live disabilitato nel Sandbox.' : 'Master Volume: invio al motore…';
    byId('apply-live-gain')?.click();
    return true;
  }
  function syncMasterFromLive() {
    if (syncingMaster) return;
    const live = byId('live-gain'), slider = byId('master-volume'), out = byId('master-volume-value');
    if (!live || !slider) return;
    const value = Number(live.value); if (!Number.isFinite(value)) return;
    syncingMaster = true;
    slider.value = String(Math.max(-24, Math.min(0, value)));
    if (out) out.textContent = `${Number(slider.value).toFixed(1)} dB`;
    if (value > -24) lastNonMuteGain = Number(slider.value);
    syncingMaster = false;
  }

  function bind() {
    if (bound) return; bound = true;
    const badge = byId('status-badge'), details = byId('home-telemetry-details');
    badge?.addEventListener('click', () => {
      if (!details) return;
      details.open = !details.open;
      badge.setAttribute('aria-expanded', String(details.open));
      if (details.open) {
        // Telemetry now lives in System: opening from the Rack header navigates there.
        gotoPage('system');
        details.querySelector('summary')?.focus?.();
      }
    });
    details?.addEventListener('toggle', ev => badge?.setAttribute('aria-expanded', String(ev.target.open)));
    byId('home-preset')?.addEventListener('change', ev => setPreset(ev.target.value));
    byId('home-dsp-toggle')?.addEventListener('click', () => setPreset(['direct', 'direct_dsd'].includes(byId('path-mode')?.value) ? 'fir' : 'direct'));
    const gotoPage = page => (typeof global.activatePage === 'function' ? global.activatePage(page) : document.querySelector(`[data-page="${page}"]`)?.click());
    byId('home-open-dsp-editor')?.addEventListener('click', () => gotoPage('dsp'));
    // The global mode handler is registered first; refresh the Rack labels after mode changes.
    document.querySelectorAll('[data-mode]').forEach(button => button.addEventListener('click', () => {
      syncPreset();
      syncProcessingModeToggle();
    }));
    byId('home-open-routing')?.addEventListener('click', () => gotoPage('devices'));
    for (const [quickId, canonicalId, saveId] of [['home-quick-input', 'capture-endpoint-select', 'save-capture-device'], ['home-quick-output', 'playback-endpoint-select', 'save-playback-device']]) {
      byId(quickId)?.addEventListener('change', ev => {
        const canonical = byId(canonicalId); if (!canonical) return;
        canonical.value = ev.target.value;
        canonical.dispatchEvent(new Event('change', { bubbles: true }));
        byId(saveId)?.click();
      });
    }
    const master = byId('master-volume');
    master?.addEventListener('input', ev => { if (Number(ev.target.value) > -24) byId('master-mute')?.setAttribute('aria-pressed', 'false'); applyMasterGain(ev.target.value); });
    master?.addEventListener('change', ev => applyMasterGain(ev.target.value));
    byId('master-mute')?.addEventListener('click', ev => {
      const btn = ev.currentTarget, muted = btn.getAttribute('aria-pressed') !== 'true';
      btn.setAttribute('aria-pressed', String(muted));
      if (muted) { applyMasterGain(-24); btn.textContent = 'Unmute'; } else { applyMasterGain(lastNonMuteGain); btn.textContent = 'Mute'; }
    });
    byId('master-panic')?.addEventListener('click', () => {
      applyMasterGain(-24);
      const mute = byId('master-mute');
      mute?.setAttribute('aria-pressed', 'true'); if (mute) mute.textContent = 'Unmute';
      byId('engine-stop-top')?.click();
      const msg = byId('master-bar-message'); if (msg) msg.textContent = 'Panic: mute live + Stop Engine richiesti.';
    });
    byId('live-gain')?.addEventListener('input', syncMasterFromLive);
    byId('live-gain')?.addEventListener('change', syncMasterFromLive);
    // Rack switch Stereo <-> Multicanale: toggles the model.format over the single source of truth.
    // The body data-processing-mode attribute drives CSS fade-out/in on multichannel-only surfaces
    // (Scene card, DSP zone card, VU/Analyzer) so it updates site-wide without re-rendering everything.
    const observer = new MutationObserver(() => { syncBadge(); syncPreset(); syncQuickRoutes(); syncMasterFromLive(); });
    document.getElementById('rack-multichannel-toggle').addEventListener('click', () => {
      const multi = document.body.dataset.processingMode === 'multichannel';
      setProcessingMode(!multi);
    });
    byId('intent-music')?.addEventListener('click', () => setProcessingMode(false));
    byId('intent-film')?.addEventListener('click', () => setProcessingMode(true));
    for (const id of ['host-cpu', 'dsp-load', 'xrun-count', 'api-pill', 'path-mode', 'filter-select', 'eq-select', 'mod-select', 'capture-endpoint-select', 'playback-endpoint-select', 'capture-device-state', 'playback-device-state', 'live-gain']) {
      const el = byId(id);
      if (el) observer.observe(el, { childList: true, characterData: true, subtree: true, attributes: true, attributeFilter: ['value', 'disabled'] });
    }
    syncBadge(); syncPreset(); syncQuickRoutes(); syncMasterFromLive(); syncProcessingModeToggle();
  }

  global.ChronauraPlayerHome = { bind, syncBadge, syncPreset, syncQuickRoutes, syncMasterFromLive, applyMasterGain, syncProcessingModeToggle, setProcessingMode, findSandboxMultichannelEndpoint, trySandboxMultichannel };
})(typeof window !== 'undefined' ? window : globalThis);
