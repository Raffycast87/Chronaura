'use strict';
/* MC-GUI-01 DEC-12 — Interactive Isometric Room + Hybrid Drill-Down
   (Vista Base stanza / Vista Avanzata Pro Multi-DAC), ISOLATO in
   studio/assets/js/multichannel/ per il freeze della sezione 2.0:
   questo modulo e' fuori dal perimetro Musica/Audiophile e consuma
   SOLO l'API pubblica di ChronauraChannelMapper (channel_mapper.js):
   state(), outputChannelNames(), patchbayBinding(),
   physicalCapacity(), declaredCapacities(), DOLBY_FORMATS,
   zoneForChannel() (shim additivo: riferimento zona live),
   renderZones(). Nessun campo contratto nuovo: slope crossover
   per-canale, PEQ/FIR live, height 7.1.4 e drift live restano
   needs-verification (MC-XOVER-01 / MC-CAL-01 / MC-BUS-01 /
   MC-DRIFT-01, Ledger DEC-12) e la UI li dichiara, mai li inventa.
   Solo presentazione sullo stato esistente del mapper; in Stereo
   #mc-room e' nascosto insieme a #scene-card (U12). */
(function (global) {
  const byId = id => document.getElementById(id);
  const mapper = () => global.ChronauraChannelMapper || null;
  const st = () => (mapper()?.state?.() || {});
  const outputNames = () => mapper()?.outputChannelNames?.() || null;
  const bindingOf = names => mapper()?.patchbayBinding?.(names) || null;
  const svgEl = (tag, attrs, text) => {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, v);
    if (text != null) el.textContent = text;
    return el;
  };
  const ROOM_POS = { FL: [118, 92], FR: [522, 92], C: [320, 72], LFE: [492, 258], LFE1: [452, 252], LFE2: [540, 266], SL: [86, 218], SR: [554, 218], Cs: [320, 286], Lrs: [196, 318], Rrs: [444, 318] };
  const roomColor = n => (n || '').startsWith('LFE') ? '#F59E0B' : (['SL', 'SR', 'Cs', 'Lrs', 'Rrs'].includes(n) ? '#10B981' : '#38BDF8');
  let roomSelection = null;
  function zoneForChannel(name) {
    const m = mapper();
    return (m && typeof m.zoneForChannel === 'function') ? m.zoneForChannel(name) : null;
  }
  function renderRoomInspector() {
    const body = byId('mc-inspector-body'), title = byId('mc-inspector-title'), note = byId('mc-inspector-note');
    if (!body || !title) return;
    body.replaceChildren();
    const mkRow = (k, v) => {
      const r = document.createElement('div'); r.className = 'mc-inspector-row';
      const a = document.createElement('span'); a.textContent = k;
      const b = document.createElement('b'); b.textContent = v;
      r.append(a, b); body.append(r);
    };
    if (!roomSelection) {
      if (note) note.textContent = 'Clicca una cassa nella stanza (o TV/Rack/Divano): assegnazione reale, zona esistente e limiti DEC-12.';
      return;
    }
    const snap = st();
    const names = outputNames() || [];
    const patchbay = snap.patchbay || {};
    if (roomSelection.kind === 'speaker') {
      const ch = roomSelection.channel, entry = patchbay[ch], zone = zoneForChannel(ch);
      title.textContent = `Canale ${ch}`;
      if (note) note.textContent = 'Binding Patchbay MC esistente; trim/delay = predisposizione di zona locale.';
      mkRow('Stato binding', entry === 'muted' ? 'MUTE dichiarato' : (entry ? `${entry.endpoint} · slot ${entry.slot}` : 'non assegnato — completa la griglia Patchbay MC'));
      mkRow('Zona delay', zone ? `${zone.delayMs.toFixed(1)} ms` : 'N/D');
      mkRow('Zona livello', zone ? `${zone.levelDb.toFixed(1)} dB` : 'N/D');
      mkRow('Crossover per-canale', 'needs-verification · MC-XOVER-01');
      mkRow('PEQ / FIR canale', 'needs-verification · MC-CAL-01');
      mkRow('Test Tone / Solo / Fase', 'non disponibili finche il backend MC non li espone');
      const go = document.createElement('button'); go.type = 'button'; go.className = 'btn primary';
      go.textContent = entry ? 'Vai alla riga Patchbay MC' : `Assegna ${ch} in Patchbay MC`;
      go.addEventListener('click', () => {
        const sel = byId(`channel-patchbay-ep-${ch}`);
        const target = sel || byId('channel-patchbay-grid');
        if (target) { target.scrollIntoView({ behavior: 'smooth', block: 'center' }); if (sel) sel.focus(); }
      });
      body.append(go);
      const adv = document.createElement('button'); adv.type = 'button'; adv.className = 'btn';
      adv.textContent = 'Apri in Studio Pro →';
      adv.addEventListener('click', () => openAdvancedOnChannel(ch));
      body.append(adv);
    } else if (roomSelection.kind === 'dac') {
      title.textContent = 'Rack Multi-DAC';
      if (note) note.textContent = 'Inventario playback + binding esistenti; drift/latenza live non pubblicati (MC-DRIFT-01).';
      mkRow('Binding staged', bindingOf(names) ? 'completo (blocco mc)' : 'incompleto/none');
      mkRow('Canali logici', names.length ? names.join(', ') : 'nessuno (stereo)');
      const cap = mapper()?.physicalCapacity?.() || { known: false };
      mkRow('Capacita fisica', cap.known ? `${cap.channels} canali (${cap.devices.join(', ')})` : 'non dichiarata (needs-verification)');
      mkRow('Clock drift / latenza', 'needs-verification · MC-DRIFT-01');
    } else if (roomSelection.kind === 'tv') {
      title.textContent = 'Sorgente / TV';
      const s = snap.inputStream || {};
      if (note) note.textContent = 'Geometria dal feed /mc-listener esistente, mai dedotta dal contenitore.';
      mkRow('Stato', s.detected ? `rilevato · ${s.codec} · ${s.channels}ch` : 'nessun segnale');
      mkRow('Etichetta', s.label || 'N/D');
      mkRow('Sample rate', s.sampleRateHz ? `${s.sampleRateHz} Hz` : 'N/D');
      const dolby = mapper()?.DOLBY_FORMATS || {};
      mkRow('Formato dichiarato', dolby[snap.dolbyFormat]?.label || snap.dolbyFormat || 'N/D');
    } else {
      title.textContent = 'Sweet Spot';
      if (note) note.textContent = 'Calibrazione futura separata MC-CAL-01, mai automatica su altre geometrie.';
      mkRow('Layout corrente', snap.outputFormat && snap.outputFormat !== 'same' ? `${snap.format} → ${snap.outputFormat}` : (snap.format || 'N/D'));
      mkRow('RoomEQ / target curve', 'needs-verification · MC-CAL-01');
    }
  }
  function renderRoomStage() {
    const svg = byId('mc-room-stage'); if (!svg) return;
    svg.replaceChildren();
    const names = outputNames() || [];
    const patchbay = st().patchbay || {};
    const addObj = (id, label, draw) => {
      const g = svgEl('g', { class: 'mc-room-obj', tabindex: '0', role: 'button', 'aria-label': label,
        'data-room-kind': id.kind, 'data-room-channel': id.channel || '',
        'data-selected': roomSelection && roomSelection.kind === id.kind && roomSelection.channel === id.channel ? '1' : '0' });
      g.appendChild(draw());
      const open = () => { roomSelection = id; renderRoomStage(); renderRoomInspector(); };
      g.addEventListener('click', open);
      g.addEventListener('dblclick', () => { if (id.kind === 'speaker') openAdvancedOnChannel(id.channel); });
      g.addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); open(); } });
      svg.appendChild(g);
    };
    svg.appendChild(svgEl('polygon', { points: '70,300 320,180 570,300 320,420', fill: '#111622', stroke: '#1E293B' }));
    svg.appendChild(svgEl('polygon', { points: '70,300 70,120 320,10 570,120 570,300 320,180', fill: 'none', stroke: '#1E293B' }));
    addObj({ kind: 'tv' }, 'Sorgente TV', () => {
      const g = svgEl('g', {});
      g.appendChild(svgEl('rect', { x: 250, y: 38, width: 140, height: 58, rx: 6, fill: '#0B0E14', stroke: '#38BDF8', class: 'mc-room-focus', 'stroke-width': 2 }));
      g.appendChild(svgEl('text', { x: 320, y: 73, 'text-anchor': 'middle', fill: '#38BDF8', 'font-size': 13 }, 'TV · SORGENTE'));
      return g;
    });
    for (const ch of names) {
      const [x, y] = ROOM_POS[ch] || [320, 340];
      const entry = patchbay[ch], muted = entry === 'muted', unassigned = !entry;
      const color = roomColor(ch);
      addObj({ kind: 'speaker', channel: ch }, `Canale ${ch}${unassigned ? ', non assegnato' : muted ? ', muted' : ''}`, () => {
        const g = svgEl('g', {});
        if (roomSelection && roomSelection.channel === ch)
          g.appendChild(svgEl('line', { x1: x, y1: y, x2: 320, y2: 225, stroke: color, 'stroke-width': 2, opacity: .75 }));
        g.appendChild(svgEl('rect', { x: x - 24, y: y - 30, width: 48, height: 60, rx: 8,
          fill: muted ? '#1a2233' : '#111622', stroke: color, 'stroke-width': 2.4,
          class: 'mc-room-focus' + (unassigned ? ' mc-room-unassigned' : '') }));
        g.appendChild(svgEl('circle', { cx: x, cy: y - 8, r: 10, fill: 'none', stroke: color, 'stroke-width': 2 }));
        g.appendChild(svgEl('circle', { cx: x, cy: y + 14, r: 6, fill: 'none', stroke: color, 'stroke-width': 2 }));
        g.appendChild(svgEl('text', { x, y: y + 46, 'text-anchor': 'middle', fill: color, 'font-size': 13, 'font-weight': 700 },
          muted ? `${ch} · MUTE` : unassigned ? `${ch} · !` : ch));
        return g;
      });
    }
    addObj({ kind: 'sofa' }, 'Sweet Spot', () => {
      const g = svgEl('g', {});
      g.appendChild(svgEl('rect', { x: 262, y: 196, width: 116, height: 52, rx: 12, fill: '#111622', stroke: '#8ea3bd', class: 'mc-room-focus', 'stroke-width': 1.6 }));
      g.appendChild(svgEl('text', { x: 320, y: 228, 'text-anchor': 'middle', fill: '#cfe3f5', 'font-size': 12 }, 'SWEET SPOT'));
      return g;
    });
    addObj({ kind: 'dac' }, 'Rack multi-DAC', () => {
      const g = svgEl('g', {});
      g.appendChild(svgEl('rect', { x: 270, y: 132, width: 100, height: 44, rx: 7, fill: '#111622', stroke: '#F59E0B', class: 'mc-room-focus', 'stroke-width': 2 }));
      g.appendChild(svgEl('text', { x: 320, y: 159, 'text-anchor': 'middle', fill: '#F59E0B', 'font-size': 12, 'font-weight': 700 }, 'MULTI-DAC'));
      return g;
    });
    const stateEl = byId('mc-room-state');
    if (stateEl) stateEl.textContent = names.length
      ? `Stanza: ${names.join(' · ')} — tratteggiata = non assegnata (clicca per assegnarla). ${bindingOf(names) ? 'Binding completo staged.' : 'Binding incompleto: completa la Patchbay MC.'} Runtime Engine non ancora applicato.`
      : 'Stanza: formato stereo — nessun canale MC (motore stereo).';
    renderRoomInspector();
  }
  function renderAdvancedStudio() {
    const dacHost = byId('mc-dac-cards');
    if (dacHost) {
      dacHost.replaceChildren();
      const m = mapper();
      const caps = m?.declaredCapacities?.() || {};
      const binding = bindingOf(outputNames() || []);
      const used = new Map();
      for (const [ch, e] of Object.entries(st().patchbay || {})) {
        if (!e || e === 'muted') continue;
        if (!used.has(e.endpoint)) used.set(e.endpoint, []);
        used.get(e.endpoint).push(`${ch}→slot ${e.slot}`);
      }
      const ids = [...new Set([...Object.keys(caps), ...(binding ? (binding.playback_devices || [binding.playback_endpoint]) : [])])].filter(Boolean);
      for (const ep of ids) {
        const c = document.createElement('div'); c.className = 'mc-dac-card';
        const h = document.createElement('b'); h.textContent = ep; c.append(h);
        for (const [k, v] of [['Canali dichiarati', caps[ep] != null ? String(caps[ep]) : 'needs-verification'],
            ['Canali assegnati', (used.get(ep) || []).join(', ') || 'nessuno'],
            ['Clock drift / latenza', 'needs-verification · MC-DRIFT-01']]) {
          const r = document.createElement('div'); r.className = 'mc-inspector-row';
          const a = document.createElement('span'); a.textContent = k;
          const b = document.createElement('b'); b.textContent = v; r.append(a, b); c.append(r);
        }
        dacHost.append(c);
      }
      if (!ids.length) { const p = document.createElement('div'); p.className = 'mutedline'; p.textContent = 'Nessun device playback dichiarato dall’inventario.'; dacHost.append(p); }
    }
    const stripHost = byId('mc-channel-strips');
    if (stripHost) {
      stripHost.replaceChildren();
      for (const ch of (outputNames() || [])) {
        const zone = zoneForChannel(ch), entry = (st().patchbay || {})[ch];
        const c = document.createElement('div'); c.className = 'mc-strip';
        const h = document.createElement('b'); h.textContent = `Canale ${ch}`; c.append(h);
        const stEl = document.createElement('div'); stEl.className = 'mutedline';
        stEl.textContent = entry === 'muted' ? 'MUTE dichiarato' : entry ? `${entry.endpoint} · slot ${entry.slot}` : 'non assegnato';
        c.append(stEl);
        if (zone) {
          const mk = (label, val, min, max, step, apply) => {
            const lab = document.createElement('label'); lab.className = 'mutedline'; lab.textContent = label;
            const inp = document.createElement('input'); inp.type = 'range'; inp.min = String(min); inp.max = String(max); inp.step = String(step); inp.value = String(val);
            inp.setAttribute('aria-label', `${label} ${ch}`);
            inp.addEventListener('input', ev => { apply(Number(ev.target.value)); mapper()?.renderZones?.(); });
            c.append(lab, inp);
          };
          mk('Livello zona (dB, predisposizione)', zone.levelDb, -24, 12, 0.5, v => { zone.levelDb = v; });
          mk('Ritardo zona (ms, predisposizione)', zone.delayMs, 0, 50, 0.1, v => { zone.delayMs = v; });
        } else {
          const p = document.createElement('div'); p.className = 'mutedline'; p.textContent = 'Nessuna zona nel layout corrente.'; c.append(p);
        }
        stripHost.append(c);
      }
    }
    const xo = byId('mc-xover-curve');
    if (xo) {
      xo.replaceChildren();
      xo.appendChild(svgEl('text', { x: 20, y: 30, fill: '#8ea3bd', 'font-size': 12 }, 'Nessuna curva per-canale contrattualizzata (MC-XOVER-01): grafico intenzionalmente vuoto.'));
      xo.appendChild(svgEl('line', { x1: 40, y1: 180, x2: 600, y2: 180, stroke: '#1E293B' }));
      xo.appendChild(svgEl('line', { x1: 40, y1: 30, x2: 40, y2: 180, stroke: '#1E293B' }));
    }
  }
  function setMcRoomView(advanced) {
    const base = byId('mc-room-stage-wrap'), adv = byId('mc-advanced-studio');
    const bB = byId('mc-view-base'), bA = byId('mc-view-advanced');
    if (base) base.hidden = !!advanced;
    if (adv) adv.hidden = !advanced;
    if (bB) { bB.setAttribute('aria-selected', String(!advanced)); bB.classList.toggle('primary', !advanced); }
    if (bA) { bA.setAttribute('aria-selected', String(!!advanced)); bA.classList.toggle('primary', !!advanced); }
    if (advanced) renderAdvancedStudio(); else renderRoomStage();
  }
  // Drill-down ibrido: switch a Vista Avanzata + tab richiesto (default
  // Channel Strips per un diffusore) e scroll alla strip del canale.
  function openAdvancedOnChannel(channel, tab) {
    setMcRoomView(true);
    const btn = byId(`mc-adv-tab-${tab || 'strips'}`);
    if (btn) btn.click();
    if (channel) {
      const stripHost = byId('mc-channel-strips');
      const cards = stripHost ? [...stripHost.querySelectorAll('.mc-strip')] : [];
      const card = cards.find(c => (c.querySelector('b')?.textContent || '').includes(channel));
      if (card) card.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }
  let roomBound = false;
  function initRoomStage() {
    if (roomBound) return; roomBound = true;
    byId('mc-view-base')?.addEventListener('click', () => setMcRoomView(false));
    byId('mc-view-advanced')?.addEventListener('click', () => setMcRoomView(true));
    byId('mc-back-to-room')?.addEventListener('click', () => setMcRoomView(false));
    const tabs = ['dac', 'matrix', 'xover', 'strips', 'agents'];
    for (const t of tabs) byId(`mc-adv-tab-${t}`)?.addEventListener('click', () => {
      for (const u of tabs) {
        const on = u === t;
        const btn = byId(`mc-adv-tab-${u}`), panel = byId(`mc-adv-panel-${u}`);
        if (btn) { btn.setAttribute('aria-selected', String(on)); btn.classList.toggle('primary', on); }
        if (panel) panel.hidden = !on;
      }
      if (t === 'dac' || t === 'strips' || t === 'xover') renderAdvancedStudio();
    });
    renderRoomStage();
  }
  // Refresh su cambi di binding/formato altrove: osserva stato dichiarato
  // e griglia Patchbay, mai duplica stato. Debounce 60 ms.
  let refreshTimer = null;
  function scheduleRefresh() {
    if (refreshTimer) return;
    refreshTimer = setTimeout(() => {
      refreshTimer = null;
      renderRoomStage();
      if (!byId('mc-advanced-studio')?.hidden) renderAdvancedStudio();
    }, 60);
  }
  global.ChronauraMcRoom = { renderRoomStage, renderRoomInspector, renderAdvancedStudio, setMcRoomView, openAdvancedOnChannel, initRoomStage, roomSelection: () => roomSelection, scheduleRefresh };
  // Compat: consumatori storici che leggono ChronauraChannelMapper
  // .renderRoomStage continuano a funzionare (wrapper, nessun duplicato).
  const legacy = () => {
    const m = mapper();
    if (m && !m._mcRoomCompat) {
      m._mcRoomCompat = true;
      m.renderRoomStage = renderRoomStage;
      m.renderRoomInspector = renderRoomInspector;
      m.renderAdvancedStudio = renderAdvancedStudio;
      m.setMcRoomView = setMcRoomView;
    }
  };
  function boot() {
    legacy();
    if (!byId('mc-room-stage')) return;
    initRoomStage();
    for (const id of ['channel-format', 'scene-format', 'channel-output-format', 'playback-endpoint-select'])
      byId(id)?.addEventListener('change', scheduleRefresh);
    try { global.addEventListener('chronaura-format-change', scheduleRefresh); } catch {}
    const grid = byId('channel-patchbay-grid');
    if (grid) new MutationObserver(scheduleRefresh).observe(grid, { childList: true, subtree: true });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot, { once: true });
  else boot();

})(typeof window !== 'undefined' ? window : globalThis);
