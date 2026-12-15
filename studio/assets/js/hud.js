(function () {
  'use strict';
  // GUI-03: HUD helper "utonto" — canale unico e sempre visibile per blocco/avviso/info.
  // Nessun endpoint nuovo: consuma solo stati gia' pubblicati da studio.js
  // (Safety, simulation, health) ed errori delle chiamate API.
  // Fail-closed (TST-109): un BLOCCO non e' chiudibile finche' la condizione persiste.
  // GUI-03 mitigazione Sandbox (opzione 3 utente): con simulazione attiva i blocker
  // Safety (Engine reale gia' fermo di proposito) diventano INFO; il backend Safety
  // resta fail-closed (can_start=false, Start bloccato): cambia solo la severita' HUD.
  // GUI-03 rifinitura (2026-12-13, proposte 1+2): testi semplici per non esperti e,
  // in Sandbox, i promemoria Safety si fondono in UNA card compatta chiudibile.
  var simulationOn = false;
  var lastSafety = null;
  var SEV = { block: 3, warn: 2, info: 1, ok: 0 };
  var LABEL = { block: 'BLOCCATO', warn: 'DA VERIFICARE', info: 'INFO', ok: 'OK' };
  var ICON = { block: '⛔', warn: '⚠', info: 'ℹ', ok: '✓' };
  var cards = new Map();
  var dismissed = new Set();
  var history = [];
  var seq = 0;
  function byId(id) { return document.getElementById(id); }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = String(text);
    return n;
  }
  function region() {
    var r = byId('hud-region');
    if (!r) {
      var host = document.querySelector('header.top');
      r = el('div', 'hud-region'); r.id = 'hud-region';
      r.setAttribute('aria-label', 'Avvisi e azioni necessarie');
      if (host && host.parentNode) host.parentNode.insertBefore(r, host.nextSibling);
      else document.body.appendChild(r);
    }
    return r;
  }
  function changed() {
    window.dispatchEvent(new CustomEvent('chronaura-hud-change'));
    updateBell();
  }
  function worstSeverity() {
    var worst = 'ok';
    cards.forEach(function (c) { if (SEV[c.severity] > SEV[worst]) worst = c.severity; });
    return worst;
  }
  function updateBell() {
    var bell = byId('hud-bell'), count = byId('hud-count');
    if (!count) return;
    count.textContent = String(cards.size);
    count.hidden = cards.size === 0;
    if (bell) bell.dataset.severity = worstSeverity();
  }
  function pushHistory(card) {
    history.unshift({ time: new Date().toISOString(), severity: card.severity, title: card.title });
    if (history.length > 30) history.length = 30;
    renderHistory();
  }
  function renderHistory() {
    var r = region(), box = r.querySelector('.hud-history');
    if (!box) {
      box = el('details', 'hud-history');
      box.append(el('summary', '', 'Eventi recenti'), el('div', 'hud-history-list'));
      r.appendChild(box);
    }
    if (!history.length) { box.hidden = true; return; }
    box.hidden = false;
    var list = box.querySelector('.hud-history-list');
    list.replaceChildren();
    history.slice(0, 10).forEach(function (h) {
      var row = el('div', 'hud-history-item');
      row.append(el('span', 'hud-history-sev hud-' + h.severity, LABEL[h.severity] || h.severity));
      row.append(el('span', '', h.title));
      row.append(el('span', 'mutedline', h.time.replace('T', ' ').slice(0, 19)));
      list.appendChild(row);
    });
  }
  function runAction(action) {
    if (!action) return;
    if (action.page) {
      var btn = document.querySelector('[data-page="' + action.page + '"]');
      if (btn) btn.click();
      return;
    }
    if (action.action === 'toggle-simulation') { byId('simulation-toggle')?.click(); return; }
    if (action.action === 'retry') { window.dispatchEvent(new CustomEvent('chronaura-hud-retry')); return; }
    if (typeof action.fn === 'function') action.fn();
  }
  function renderCard(card) {
    var node = el('section', 'hud-card hud-' + card.severity);
    node.dataset.hudId = card.id;
    node.setAttribute('role', card.severity === 'block' ? 'alert' : 'status');
    node.append(el('span', 'hud-icon', ICON[card.severity] || 'ℹ'));
    var main = el('div', 'hud-main');
    var head = el('div', 'hud-head');
    head.append(el('span', 'hud-sev', LABEL[card.severity] || card.severity));
    head.append(el('b', '', card.title));
    main.append(head);
    if (card.hint) main.append(el('p', 'hud-hint', card.hint));
    if (card.detail) {
      var d = el('details', 'hud-detail');
      d.append(el('summary', '', 'Dettaglio tecnico'));
      d.append(el('pre', '', card.detail));
      main.append(d);
    }
    if (card.action && card.action.label) {
      var acts = el('div', 'hud-actions');
      var b = el('button', 'btn hud-action', card.action.label);
      b.type = 'button';
      b.addEventListener('click', function () { runAction(card.action); });
      acts.append(b); main.append(acts);
    }
    node.append(main);
    if (card.dismissable) {
      var x = el('button', 'hud-dismiss', '×');
      x.type = 'button';
      x.setAttribute('aria-label', 'Chiudi avviso');
      x.addEventListener('click', function () { dismiss(card.id); });
      node.append(x);
    }
    return node;
  }
  function upsert(opts) {
    if (!opts || !opts.title) return null;
    var id = opts.id || ('hud-' + (++seq));
    var severity = SEV[opts.severity] ? opts.severity : 'info';
    if (dismissed.has(id) && severity !== 'block') return null;
    var card = {
      id: id, severity: severity, title: String(opts.title),
      hint: opts.hint || '', detail: opts.detail || '',
      action: opts.action || null,
      dismissable: severity !== 'block' && opts.dismissable !== false
    };
    var isNew = !cards.has(id);
    cards.set(id, card);
    var r = region();
    r.querySelectorAll('[data-hud-id="' + CSS.escape(id) + '"]').forEach(function (n) { n.remove(); });
    var hist = r.querySelector('.hud-history');
    r.insertBefore(renderCard(card), hist || null);
    if (isNew) pushHistory(card);
    changed();
    return card;
  }
  function notify(opts) { return upsert(opts); }
  function setPersistent(id, opts) { return upsert(Object.assign({}, opts, { id: id })); }
  function clear(id) {
    cards.delete(id); dismissed.delete(id);
    region().querySelectorAll('[data-hud-id="' + CSS.escape(id) + '"]').forEach(function (n) { n.remove(); });
    changed();
  }
  function dismiss(id) {
    dismissed.add(id); cards.delete(id);
    region().querySelectorAll('[data-hud-id="' + CSS.escape(id) + '"]').forEach(function (n) { n.remove(); });
    changed();
  }
  function keyId(prefix, text) {
    var h = 0, s = String(text);
    for (var i = 0; i < s.length; i++) h = ((h * 31) + s.charCodeAt(i)) >>> 0;
    return prefix + '-' + h.toString(16);
  }
  function syncSafety(input, simulation) {
    var blockers = (input && input.blockers) || [];
    var warnings = (input && input.warnings) || [];
    var sim = (simulation === undefined) ? simulationOn : !!simulation;
    lastSafety = input || null;
    var keep = new Set();
    if (sim) {
      // Proposta 2 (compatta): un solo promemoria INFO per tutti i motivi Safety.
      var reasons = blockers.map(function (t) { return '⛔ ' + String(t); })
        .concat(warnings.map(function (t) { return '⚠ ' + String(t); }));
      if (reasons.length) {
        keep.add('safety-sandbox-note');
        setPersistent('safety-sandbox-note', {
          severity: 'info', title: 'Prova virtuale: il motore reale è fermo (di proposito)',
          hint: 'Stai usando la Sandbox: puoi provare tutto senza toccare l\'audio vero. I controlli di sicurezza sul motore reale restano attivi e li vedi in System › Safety. Per avviare il motore vero servirà la qualifica Linux/VM42.',
          detail: 'Safety Interlock (GET /api/v1/safety): can_start=false (atteso in Sandbox)\n' + reasons.join('\n'),
          action: { label: 'Vedi i controlli di sicurezza', page: 'advisor' }
        });
        // Le vecchie card singole (eventuali) vengono ripulite qui sotto (keep).
      }
    } else {
      blockers.forEach(function (text) {
        var id = keyId('safety-blocker', text);
        keep.add(id);
        setPersistent(id, {
          severity: 'block', title: 'Avvio bloccato',
          hint: String(text),
          detail: 'Safety Interlock (GET /api/v1/safety): can_start=false.',
          action: { label: 'Vai a System › Safety', page: 'advisor' }
        });
      });
      warnings.forEach(function (text) {
        var id = keyId('safety-warning', text);
        keep.add(id);
        setPersistent(id, {
          severity: 'warn', title: 'Da verificare',
          hint: String(text),
          detail: 'Safety Interlock (GET /api/v1/safety): avviso, non blocco.',
          action: { label: 'Dettagli in System › Safety', page: 'advisor' }
        });
      });
    }
    Array.from(cards.keys()).forEach(function (id) {
      if (id.indexOf('safety-') === 0 && !keep.has(id)) clear(id);
    });
    changed();
  }
  function syncSimulation(enabled) {
    var was = simulationOn;
    simulationOn = !!enabled;
    if (enabled) setPersistent('sandbox-active', {
      severity: 'info', title: '🎮 Prova virtuale attiva (Sandbox)',
      hint: 'Stai provando senza audio vero: ingressi, uscite e DSP sono simulati. Puoi cliccare tutto in sicurezza.',
      detail: 'GET /api/v1/simulation enabled=true · engine_actions_blocked=true.',
      action: { label: 'Esci dalla prova virtuale', action: 'toggle-simulation' }
    }); else clear('sandbox-active');
    // Entrando/uscendo dalla Sandbox le card Safety cambiano severita' allo stesso
    // blocco testo (GUI-03 opzione 3): riesegui subito l'ultimo Safety noto.
    if (was !== simulationOn && lastSafety) syncSafety(lastSafety, simulationOn);
  }
  function syncApiReachable(ok, message) {
    if (!ok) setPersistent('api-unreachable', {
      severity: 'block', title: 'Studio non raggiunge il server',
      hint: 'Controlla che il servizio Studio sia in esecuzione e che rete/indirizzo siano corretti, poi riprova.',
      detail: 'Health check non riuscito: ' + (message || 'errore di rete'),
      action: { label: 'Riprova adesso', action: 'retry' }
    }); else clear('api-unreachable');
  }
  function syncPartial(failures) {
    if (failures > 0) setPersistent('api-partial', {
      severity: 'warn', title: 'Dati parziali',
      hint: failures + ' endpoint non hanno risposto: alcuni pannelli mostrano N/D.',
      detail: 'Refresh con ' + failures + ' endpoint non disponibili.',
      action: { label: 'Riprova adesso', action: 'retry' }
    }); else clear('api-partial');
  }
  function renderChecklist(state) {
    var list = byId('home-next-steps-list');
    if (!list) return;
    var safety = state.safety || null;
    var items = [
      { label: 'Server Studio raggiungibile', done: state.api === true, blocked: state.api === false },
      state.simulation
        ? { label: 'Sandbox attiva: Engine reale fermo di proposito', done: true, blocked: false }
        : { label: 'Safety: avvio consentito', done: !!(safety && safety.can_start === true), blocked: !!(safety && safety.can_start === false) },
      { label: state.simulation ? 'Uscita virtuale nel Sandbox' : 'Engine collegato', done: state.engineConnected === true && !state.simulation, blocked: false }
    ];
    list.replaceChildren();
    var next = null;
    items.forEach(function (it) {
      if (!it.done && !next) next = it;
      var li = el('li', it.done ? 'done' : (it.blocked ? 'blocked' : 'pending'),
        (it.done ? '✓ ' : (it.blocked ? '✗ ' : '○ ')) + it.label);
      list.appendChild(li);
    });
    var hint = byId('home-next-steps-hint');
    var badge = byId('home-sandbox-badge');
    if (badge) badge.hidden = !state.simulation;
    if (hint) hint.textContent = state.simulation
      ? '👉 Sei in prova virtuale: esplora liberamente, il motore vero non viene toccato. Per uscire usa “Esci dalla prova virtuale” qui sopra.'
      : (state.api === false
        ? '👉 Il server Studio non risponde: verifica che sia avviato, poi premi “Riprova adesso” sull\'avviso in alto.'
        : (next ? '👉 Ora fai questo: ' + next.label + '. Se resti bloccato, leggi il dettaglio in System › Safety.'
                : '✅ Tutto pronto: premi Start Engine quando vuoi ascoltare (volume basso al primo avvio).'));
  }
  function bindBell() {
    var bell = byId('hud-bell');
    if (!bell || bell.dataset.bound) return;
    bell.dataset.bound = '1';
    bell.addEventListener('click', function () {
      var r = region();
      r.scrollIntoView({ behavior: 'smooth', block: 'start' });
      var first = r.querySelector('.hud-card');
      if (first) { first.setAttribute('tabindex', '-1'); first.focus({ preventScroll: true }); }
    });
  }
  function demo() {
    setPersistent('demo-block', { severity: 'block', title: 'Avvio bloccato', hint: 'Esempio dimostrativo: sparisce solo quando la causa e risolta.', detail: 'Mockup GUI-03 (?hud-demo=1): nessun dato reale.', action: { label: 'Vai a System › Safety', page: 'advisor' } });
    notify({ severity: 'warn', title: 'Da verificare (esempio)', hint: 'Un avviso si puo chiudere con × e resta nello storico.' });
    notify({ severity: 'info', title: 'Sandbox virtuale attiva (esempio)', hint: 'Le info non bloccano mai il lavoro.' });
    renderChecklist({ api: true, safety: { can_start: false }, engineConnected: false, simulation: false });
  }
  window.addEventListener('error', function (e) {
    if (e && e.message) notify({ severity: 'warn', title: 'Errore imprevisto nella pagina', hint: String(e.message), detail: String(e.filename || '') + ':' + String(e.lineno || '') });
  });
  window.addEventListener('unhandledrejection', function (e) {
    var m = e && e.reason && e.reason.message ? String(e.reason.message) : 'Operazione non riuscita';
    notify({ severity: 'warn', title: 'Operazione non riuscita', hint: m });
  });
  function boot() {
    bindBell();
    if (new URLSearchParams(location.search).get('hud-demo')) demo();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
  globalThis.ChronauraHud = {
    notify: notify, setPersistent: setPersistent, clear: clear, dismiss: dismiss,
    syncSafety: syncSafety, syncSimulation: syncSimulation, syncApiReachable: syncApiReachable,
    syncPartial: syncPartial, renderChecklist: renderChecklist, worstSeverity: worstSeverity,
    getHistory: function () { return history.slice(); },
    active: function () { return Array.from(cards.values()); }
  };
})();



