'use strict';
/*
 * ChronAura shared endpoint model (GUI-002 consolidation).
 *
 * Single source of truth for the Capture/Playback endpoint selection and the
 * "unapplied staged change" (dirty) flag shared by every endpoint view:
 *   - Rack / Ingresso  (studio.js  #capture-endpoint-select)
 *   - Rack / Uscita    (studio.js  #playback-endpoint-select)
 *   - Rack / Patchbay & I/O / Routing ALSA (physical_patchbay.js #rack-capture/#rack-playback)
 *
 * The model owns only interactive state (selection + dirty) and one endpoint
 * normalization. It never opens a device, never applies configuration and never
 * touches the Engine: Apply/Rollback/Safety Interlock stay in their controllers.
 */
(function (global) {
  const state = {
    inventory: null,
    selection: { capture: '', playback: '' },
    dirty: { capture: false, playback: false },
    configured: { capture: '', playback: '' },
  };
  const listeners = new Set();

  function notify() {
    for (const fn of listeners) {
      try { fn(state); } catch (_) { /* a broken listener must not break the others */ }
    }
  }

  function subscribe(fn) {
    if (typeof fn !== 'function') return () => {};
    listeners.add(fn);
    return () => listeners.delete(fn);
  }

  // The one endpoint enumeration used by every view. `includeSimulated` keeps the
  // Sandbox Input/Output virtual endpoints visible while the ALSA routing panel
  // stays real-only, without duplicating the traversal logic.
  function normalize(direction, options) {
    const inv = state.inventory || {};
    const includeSimulated = !!(options && options.includeSimulated);
    const result = [];
    for (const card of (inv.cards || [])) {
      for (const ep of (card.endpoints || [])) {
        if (card.selectable === false || ep.selectable === false) continue;
        if (!(ep.directions || []).includes(direction)) continue;
        const simulated = !!(card.simulated || ep.simulated || String(ep.id || '').startsWith('sim:'));
        if (simulated && !includeSimulated) continue;
        const usb = card.usb ? ` · USB ${card.vid || ''}:${card.pid || ''}` : '';
        const label = includeSimulated
          ? `${card.name || card.id} · ${ep.description} · ${ep.id}${usb}${simulated ? ' · VIRTUALE' : ''}`
          : `${card.name || card.id} · ${ep.id} · ${direction.toUpperCase()}`;
        result.push({ id: ep.id, label, card, ep, simulated });
      }
    }
    return result;
  }

  // Passive update (no notify): inventory is refreshed on every poll and each view
  // re-renders on its own cycle; only selection/dirty changes notify subscribers.
  function setInventory(inventory) {
    state.inventory = inventory || null;
  }

  // Passive update used while rendering (does not notify, avoids render loops).
  function setConfigured(direction, id) {
    if (direction !== 'capture' && direction !== 'playback') return;
    state.configured[direction] = id || '';
    if (!state.dirty[direction]) state.selection[direction] = state.configured[direction];
  }

  function setSelection(direction, id) {
    if (direction !== 'capture' && direction !== 'playback') return;
    state.selection[direction] = id || '';
    state.dirty[direction] = state.selection[direction] !== state.configured[direction];
    notify();
  }

  function clearDirty(direction) {
    if (direction !== 'capture' && direction !== 'playback') return;
    state.dirty[direction] = false;
    notify();
  }

  function selection(direction) { return state.selection[direction] || ''; }
  function dirty(direction) { return !!state.dirty[direction]; }
  function configured(direction) { return state.configured[direction] || ''; }

  global.ChronauraEndpoints = {
    state, subscribe, notify, normalize,
    setInventory, setConfigured, setSelection, clearDirty,
    selection, dirty, configured,
  };
})(typeof window !== 'undefined' ? window : globalThis);