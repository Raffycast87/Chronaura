"""Static contracts for the four ChronAura Studio workspaces."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HTML = (ROOT / "studio/index.html").read_text(encoding="utf-8")
JS = (ROOT / "studio/assets/js/studio.js").read_text(encoding="utf-8")
CSS = (ROOT / "studio/assets/css/studio.css").read_text(encoding="utf-8")
PLAYER_HOME_JS = (ROOT / "studio/assets/js/player_home.js").read_text(encoding="utf-8")
PATCHBAY_JS = (ROOT / "studio/assets/js/physical_patchbay.js").read_text(encoding="utf-8")
ENDPOINT_MODEL_JS = (ROOT / "studio/assets/js/endpoint_model.js").read_text(encoding="utf-8")
CHANNEL_MAPPER_JS = (ROOT / "studio/assets/js/channel_mapper.js").read_text(encoding="utf-8")
# DEC-12 isolation (freeze 2.0): room stage + advanced studio live OUTSIDE the
# stereo-shared channel_mapper.js/studio.css, in the MC-only assets below.
ROOM_STAGE_JS = (ROOT / "studio/assets/js/multichannel/room_stage.js").read_text(encoding="utf-8")
MULTICHANNEL_CSS = (ROOT / "studio/assets/css/multichannel.css").read_text(encoding="utf-8")


def _workspace_pages():
    match = re.search(r"const workspaceGroups=(\{.*?\});\s*const pageWorkspace=", JS)
    assert match, "workspaceGroups registry is missing"
    groups = {}
    for key, pages in re.findall(r"(rack|config|lab|system):\{label:'[^']+',pages:\[([^]]*)\]\}", match.group(1)):
        groups[key] = re.findall(r"'([^']+)'", pages)
    return groups


def test_all_four_workspaces_have_existing_unique_panels():
    groups = _workspace_pages()
    assert set(groups) == {"rack", "config", "lab", "system"}
    pages = [page for values in groups.values() for page in values]
    assert len(pages) == len(set(pages)), "a page must belong to exactly one workspace"
    panel_ids = set(re.findall(r'<section\b[^>]*\bid="page-([^"]+)"', HTML))
    assert set(pages) <= panel_ids


def test_workspace_page_registry_matches_reverse_mapping():
    match = re.search(r"const pageWorkspace=(\{[^;]+\});", JS)
    assert match, "pageWorkspace registry is missing"
    reverse = dict(re.findall(r"(\w+):'(rack|config|lab|system)'", match.group(1)))
    expected = {page: group for group, pages in _workspace_pages().items() for page in pages}
    assert reverse == expected


def test_patchbay_is_advanced_only_and_stays_inside_rack():
    # GUI-01 integration: Patchbay & I/O is visible in Base with the canonical
    # Ingresso/Uscita endpoint cards on top; diagnostic/physical patchbay/ALSA
    # routing stay Advanced-only inside #patchbay-advanced.
    groups = _workspace_pages()
    assert "devices" in groups["rack"]
    assert "input" not in groups["rack"] and "output" not in groups["rack"]
    assert 'id="page-input"' not in HTML and 'id="page-output"' not in HTML
    assert re.search(r'<section[^>]*class="panel[^"]*"[^>]*id="page-devices"', HTML)
    assert 'id="patchbay-advanced"' in HTML
    assert HTML.index('id="page-devices"') < HTML.index('id="capture-endpoint-select"') < HTML.index('id="patchbay-advanced"')
    assert HTML.index('id="playback-endpoint-select"') < HTML.index('id="patchbay-advanced"')
    assert "body.base-mode .workspace-tab.advanced-only{display:none}" in CSS
    assert "if(panel.classList.contains('advanced-only')&&document.body.classList.contains('base-mode'))return" in JS
    # Graphical physical patchbay must stay reachable inside the wrapping
    # #patchbay-advanced: the tech <details> closes BEFORE #physical-result,
    # and #physical-advanced closes AFTER result/inspector (no stray </div>).
    idx_board = HTML.index('id="physical-device-board"')
    idx_tech = HTML.index('id="patchbay-tech-details"')
    idx_tech_close = HTML.index("</details>", idx_tech)
    idx_result = HTML.index('id="physical-result"')
    idx_inspector = HTML.index('id="physical-inspector"')
    idx_advanced_close = HTML.index("</div>", idx_tech_close)
    assert idx_board < idx_tech < idx_tech_close < idx_advanced_close < idx_result < idx_inspector
    physical_js = PATCHBAY_JS  # already loaded above as studio/assets/js/physical_patchbay.js
    assert "renderAdvanced();requestAnimationFrame(renderCables)" in physical_js
    # Global Advanced must open the graphical board (no second manual click):
    # setUiMode drives the inner physical-patchbay mode via the exposed setMode.
    assert "globalThis.ChronauraPhysicalPatchbay={setMode,renderAdvanced}" in physical_js
    assert "ChronauraPhysicalPatchbay.setMode(chosen==='advanced'?'advanced':'simple')" in JS
    # Clarity pass (presentation only): cables first in Advanced via CSS order,
    # inner toggle is a view switch (not a second Advanced), three routings renamed.
    assert "#patchbay-advanced>#physical-patchbay{order:-1}" in CSS
    assert "body.advanced-mode #patchbay-advanced{display:flex!important;flex-direction:column}" in CSS
    assert 'id="physical-mode-simple"' in HTML and '>Vista elenco</button>' in HTML
    assert 'id="physical-mode-advanced"' in HTML and '>Vista cavi</button>' in HTML
    assert '>Collegamenti (cavi) · Porte audio</h2>' in HTML
    assert 'Informazioni tecniche · Diagnostica schede ALSA' in HTML
    assert 'Percorso hardware · Routing ALSA reale' in HTML
    assert 'Prova senza hardware · Routing DSP interno (Sandbox)' in HTML


def test_mode_switch_updates_controls_and_falls_back_to_rack_base():
    assert "x.setAttribute('aria-pressed',String(active))" in JS
    assert "chosen==='base'&&active?.classList.contains('advanced-only')" in JS
    assert "activatePage('overview')" in JS
    assert "document.body.classList.toggle('advanced-mode'" in JS
    assert "document.body.classList.toggle('base-mode'" in JS


def test_workspace_tabs_are_labeled_and_link_to_their_panels():
    assert re.search(r'<nav class="workspace-tabs" id="workspace-tabs" aria-label="Sezioni ambiente"', HTML)
    assert "button.setAttribute('aria-controls',panel.id)" in JS
    assert "button.setAttribute('aria-current',panel.classList.contains('show')?'page':'false')" in JS


def test_rack_overview_links_to_the_single_input_and_output_detail_views():
    overview = re.search(r'<section class="panel show" id="page-overview">(.*?)</section>', HTML, re.S)
    assert overview
    content = overview.group(1)
    # User-requested cleanup (2026-12-09): the four Welcome shortcut buttons
    # (Dettagli ingresso/uscita, Audio Lab, Configura DSP) duplicated the
    # canonical menu/workspace-tab navigation, so they were removed. Ingresso/
    # Uscita remain reachable via the Rack workspace tab 'devices' + anchors.
    for label in ("Dettagli ingresso", "Dettagli uscita", "Configura DSP"):
        assert f">{label}</button>" not in content
    assert 'data-goto="lab"' not in content and 'data-goto="dsp"' not in content
    assert 'id="input-rate"' not in content and 'id="output-rate"' not in content
    assert "document.querySelectorAll('[data-goto]').forEach(b=>b.addEventListener('click',()=>activatePage(b.dataset.goto,b.dataset.anchor||null)))" in JS


def test_real_engine_start_stop_have_one_global_control_pair():
    for action in ("start", "stop"):
        assert len(re.findall(rf'\bid="engine-{action}-top"', HTML)) == 1
        assert not re.search(rf'\bid="engine-{action}"', HTML)
        assert f"$('engine-{action}-top')?.addEventListener('click',()=>engineAction('{action}'))" in JS
        assert not re.search(rf"\$\('engine-{action}'\)", JS)
    assert 'id="engine-apply"' in HTML
    assert "$('engine-apply')?.addEventListener('click',applyStaged)" in JS
    assert 'id="sandbox-engine-start"' in HTML and "sandboxEngineAction('start')" in JS
    assert 'id="sandbox-engine-stop"' in HTML and "sandboxEngineAction('stop')" in JS


def test_engine_config_apply_is_advanced_only_in_system_workspace():
    config = re.search(r'<section[^>]*\bid="page-dsp"[^>]*>(.*?)</section>', HTML, re.S)
    system = re.search(r'<section[^>]*\bid="page-system"[^>]*>(.*?)</section>', HTML, re.S)
    assert config and system
    assert 'id="engine-apply"' not in config.group(1)
    assert re.search(r'<div class="card advanced-only" id="engine-config-apply".*?id="engine-apply"', system.group(1), re.S)
    assert 'id="engine-apply-msg"' in system.group(1)
    assert "$('engine-apply')?.addEventListener('click',applyStaged)" in JS
    # Direct-apply rewire: the Advanced button keeps its engine-stopped
    # contract (stopIfRunning:false, no auto-start) and reports on
    # #engine-apply-msg through the shared helper's messages option.
    assert "async function applyStaged(){await applyConfigImmediately(null,{messages:['engine-apply-msg'],stopIfRunning:false});}" in JS
    # GUI relocation (user, 14-12-2026): diagnostic Stadio FIR / PCM->DSD
    # cards moved from Config (#page-dsp) to System (#page-system), after
    # "Configurazione corrente" and before telemetry; ids/classes kept so
    # studio.js bindings are unchanged.
    for _did in ("dsp-filter-config", "dsp-filter-size", "dsp-filter-delay",
                 "dsp-filter-stop", "dsp-eq-config", "dsp-eq-state",
                 "dsp-output-mode", "dsp-profile", "dsp-headroom",
                 "dsp-sample-integrity", "dsp-clock-integrity"):
        assert f'id="{_did}"' in system.group(1), _did
        assert f'id="{_did}"' not in config.group(1), _did
    assert "Stadio FIR" in system.group(1) and "Stadio FIR" not in config.group(1)
    assert system.group(1).index('id="overview-mode-state"') < system.group(1).index('id="dsp-filter-config"') < system.group(1).index('id="home-telemetry-details"')
    assert HTML.count('class="grid subgrid advanced-only stereo-dsp-surface"') == 1


def test_studio_server_declares_required_workspace_routes():
    server = (ROOT / "studio/server.py").read_text(encoding="utf-8")
    # These are the endpoint families actually called by the Studio UI. Keep
    # methods separate: an endpoint implemented for POST is not a GET route.
    routes = {
        "GET": {
            "/api/v1/health", "/api/v1/simulation", "/api/v1/capabilities",
            "/api/v1/devices", "/api/v1/patchbay", "/api/v1/status",
            "/api/v1/telemetry", "/api/v1/config", "/api/v1/profiles",
            "/api/v1/analyzer", "/api/v1/components", "/api/v1/developer/status",
            "/api/v1/hardware/target", "/api/v1/advisor", "/api/v1/safety",
            "/api/v1/benchmark", "/api/v1/phase5", "/api/v1/test-observer",
            "/api/v1/virtual-dac-lab/health", "/api/v1/virtual-dac-lab/jobs",
            "/api/v1/virtual-dac-lab/candidates", "/api/v1/virtual-dac-lab/sources",
            "/api/v1/physical-patchbay/ports", "/api/v1/physical-patchbay/connections",
        },
        "PUT": {"/api/v1/simulation", "/api/v1/patchbay/staged", "/api/v1/config/staged"},
        "POST": {
            "/api/v1/benchmark/run", "/api/v1/components/import", "/api/v1/components/select",
            "/api/v1/components/qualify", "/api/v1/components/promote",
            "/api/v1/config/apply", "/api/v1/patchbay/apply", "/api/v1/patchbay/stop",
            "/api/v1/cpu-scheduler/validate", "/api/v1/cpu-scheduler/apply",
            "/api/v1/cpu-scheduler/rollback",
            "/api/v1/phase5/run", "/api/v1/developer/hardware-target/capture",
            "/api/v1/control", "/api/v1/analyzer/mode", "/api/v1/virtual-dac-lab/jobs",
            "/api/v1/virtual-dac-lab/sources/upload",
            "/api/v1/physical-patchbay/connections", "/api/v1/physical-patchbay/validate",
            "/api/v1/engine/start", "/api/v1/engine/stop", "/api/v1/engine/restart",
        },
    }
    missing = {
        method: sorted(path for path in paths if f'"{path}"' not in server and f"'{path}'" not in server)
        for method, paths in routes.items()
    }
    assert not any(missing.values()), f"UI endpoint routes missing from Studio server: {missing}"


def test_declared_routes_registry_has_no_duplicates_and_lists_component_uploads():
    server = (ROOT / "studio/server.py").read_text(encoding="utf-8")
    block = re.search(r"DECLARED_ROUTES\s*=\s*\{(.*?)\n\}", server, re.S)
    assert block, "DECLARED_ROUTES registry is missing"
    body = block.group(1)
    # Collect every quoted route string grouped by HTTP method section.
    sections = re.split(r'"(GET|PUT|POST)":\s*\{', body)
    seen = {}
    for i in range(1, len(sections), 2):
        method = sections[i]
        chunk = sections[i + 1]
        routes = re.findall(r'"(/api/v1/[^"]+)"', chunk)
        assert len(routes) == len(set(routes)), f"duplicate route in DECLARED_ROUTES {method}: {routes}"
        seen[method] = set(routes)
    # The two component upload routes handled by ComponentsController must be declared.
    for route in ("/api/v1/components/upload", "/api/v1/components/import-official"):
        assert route in seen.get("POST", set()), f"{route} missing from DECLARED_ROUTES POST"


def test_official_component_package_is_selectable_and_uses_verified_import_route():
    file_input = re.search(r'<input\b[^>]*\bid="component-upload-file"[^>]*>', HTML)
    assert file_input
    assert ".chronaurapkg" in file_input.group(0)
    assert "file.name.toLowerCase().endsWith('.chronaurapkg')?'/components/import-official':'/components/upload'" in JS
    assert "const payload=endpoint.endsWith('import-official')?{filename:file.name,data_base64:encoded}" in JS


def test_capture_playback_views_share_endpoint_model_and_keep_alsa_apply_explicit():
    assert 'src="/assets/js/endpoint_model.js' in HTML
    assert "global.ChronauraEndpoints" in ENDPOINT_MODEL_JS
    assert "function normalize(direction, options)" in ENDPOINT_MODEL_JS
    assert "state.dirty[direction] = state.selection[direction] !== state.configured[direction]" in ENDPOINT_MODEL_JS
    assert "model.normalize(direction,{includeSimulated:true})" in JS
    assert "model.normalize(direction,{includeSimulated:false})" in PATCHBAY_JS
    assert "ChronauraEndpoints?.setSelection" in PATCHBAY_JS
    assert "function invalidateRackStage(direction)" in PATCHBAY_JS
    assert "shared!==sel.value" in PATCHBAY_JS
    assert 'byId("rack-apply").disabled=true' in PATCHBAY_JS
    assert 'if(!confirm("Applicare il routing ALSA?' in PATCHBAY_JS
    assert 'await api("/api/v1/engine/stop",{},"POST")' in PATCHBAY_JS
    assert 'await api("/api/v1/config/apply",{},"POST")' in PATCHBAY_JS
    assert 'await api("/api/v1/engine/start",{},"POST")' in PATCHBAY_JS
    # Direct apply: the primary Rack action stages and applies in one click
    # through the shared Studio helper; legacy stop->apply->start remains fallback.
    assert "globalThis.ChronauraApplyConfig.applyConfigImmediately" in PATCHBAY_JS
    assert "ChronauraApplyConfig={applyConfigImmediately" in JS
    assert 'id="rack-apply" type="button">Seleziona e Applica</button>' in HTML


def test_devices_inventory_snapshot_is_shared_with_alsa_routing_without_clearing_stage():
    assert "globalThis.ChronauraRack?.consumeInventory(devices)" in JS
    assert "globalThis.ChronauraRack={consumeInventory:inventory=>refreshRack(inventory)}" in PATCHBAY_JS
    assert "async function refreshRack(sharedInventory)" in PATCHBAY_JS
    assert 'const devices=sharedInventory||await api("/api/v1/devices")' in PATCHBAY_JS
    assert "byId(\"rack-apply\").disabled=isSim" in PATCHBAY_JS
    refresh_body = re.search(r"async function refreshRack\(sharedInventory\)\{(.*?)\n\}", PATCHBAY_JS, re.S)
    assert refresh_body and "rackState.staged=false;" not in refresh_body.group(1)


def test_cpu_scheduler_controls_are_advanced_only_in_system_workspace():
    groups = _workspace_pages()
    assert "system" in groups and "system" in groups["system"]
    system = re.search(r'<section class="panel" id="page-system">(.*?)</section>', HTML, re.S)
    assert system
    content = system.group(1)
    assert '<div class="formgrid advanced-only"' in content
    for control_id in ("cpu-capture", "cpu-dsp", "cpu-control",
                       "cpu-capture-priority", "cpu-dsp-priority"):
        assert f'id="{control_id}"' in content
    assert '<div class="formactions advanced-only">' in content
    for control_id in ("cpu-scheduler-validate", "cpu-scheduler-save",
                       "cpu-scheduler-apply", "cpu-scheduler-rollback"):
        assert f'id="{control_id}"' in content
    assert 'id="thread-load-telemetry"' in content
    assert "cpu-scheduler-validate" in JS
    assert "cpu-scheduler/apply" in JS
    assert "cpu-scheduler/rollback" in JS


def test_player_home_reuses_existing_bindings_without_new_controls():
    # Single source of truth: quick controls mirror canonical selects/handlers.
    for control_id in ("status-badge", "home-preset", "home-dsp-toggle",
                       "master-volume", "master-mute", "master-panic",
                       "engine-start-top", "engine-stop-top"):
        assert len(re.findall(rf'\bid="{control_id}"', HTML)) == 1
    # Sorgente -> Uscita quick mirror removed from Rack (canonical selects stay
    # in Patchbay & I/O); Start/Stop Engine moved to the top of the DSP profile
    # card (same canonical pair/IDs/handlers), out of the global header.
    for removed_id in ("home-quick-input", "home-quick-output", "home-route-summary", "home-input-stream-badge", "home-open-routing"):
        assert f'id="{removed_id}"' not in HTML
    assert HTML.index('id="player-home"') < HTML.index('id="engine-stop-top"') < HTML.index('id="home-preset"')
    _top = HTML[HTML.index('<header class="top">'):HTML.index('</header>')]
    assert 'id="engine-start-top"' not in _top and 'id="engine-stop-top"' not in _top
    assert re.search(r'id="home-telemetry-details" class="submask submask-telemetry advanced-only"', HTML)
    # Telemetry + Configurazione corrente relocated from Rack to System (same
    # blocks/IDs/bindings); the header badge navigates to System on open.
    _sys2 = HTML[HTML.index('id="page-system"'):]
    _sys2 = _sys2[:_sys2.index('</section>')]
    assert 'id="home-telemetry-details"' in _sys2 and 'id="overview-input"' in _sys2
    assert _sys2.index('id="home-metrics-details"') < _sys2.index('id="overview-input"') < _sys2.index('id="home-telemetry-details"') < _sys2.index('Piattaforma')
    assert 'id="overview-mode-state"' not in HTML[HTML.index('id="page-overview"'):HTML.index('id="page-dsp"')]
    assert "gotoPage('system')" in PLAYER_HOME_JS
    assert re.search(r'id="page-dsp"><div class="welcome"', HTML)  # dsp panel keeps its welcome child right after the section tag
    assert "ChronauraLazyUI" in PLAYER_HOME_JS or "ChronauraPlayerHome" in PLAYER_HOME_JS
    assert "byId('path-mode')" in PLAYER_HOME_JS
    assert "byId('apply-live-gain')?.click()" in PLAYER_HOME_JS
    assert "sendLiveControl('gain_db'" in JS
    # Master Volume relocated from Home footer into Config/DSP next to the live A/B controls (same IDs/bindings).
    assert HTML.index('id="page-dsp"') < HTML.index('id="master-bar"') < HTML.index('id="page-devices"')
    assert 'id="master-bar"' not in HTML[HTML.index('id="page-overview"'):HTML.index('id="page-dsp"')]
    # No duplicate canonical controls introduced by the Player Home.
    for canonical_id in ("path-mode", "live-gain", "capture-endpoint-select", "playback-endpoint-select"):
        assert len(re.findall(rf'\bid="{canonical_id}"', HTML)) == 1, canonical_id


def test_rack_initial_dsp_profile_label_is_plain_direct_bypass():
    # GUI-01 presentation tweak: on the initial Rack tab the DSP profile
    # dropdown reads "Diretto" in Base and "Unprocessed" in Advanced (was DIRECT BYPASS, before that
    # "Direct Bypass · PCM"). Values/bindings/state are unchanged; the
    # canonical Config -> DSP #path-mode label is untouched.
    assert '<option value="direct" data-base-label="Diretto" data-advanced-label="Unprocessed">Diretto</option>' in HTML
    home_preset = re.search(r'<select[^>]*\bid="home-preset"[^>]*>(.*?)</select>', HTML, re.S)
    assert home_preset and '<option value="direct" data-base-label="Diretto" data-advanced-label="Unprocessed">Diretto</option>' in home_preset.group(1)
    assert "option.dataset[advanced ? 'advancedLabel' : 'baseLabel']" in PLAYER_HOME_JS
    assert "Elaborazione diretta" in PLAYER_HOME_JS and "DSP OFF" in PLAYER_HOME_JS
    # TST-098: Rack preset mirrors Config #path-mode 1:1 (bidirectional).
    assert 'value="direct_dsd"' in home_preset.group(1)
    assert "mode==='direct_dsd'?'direct':mode" in JS
    assert "ChronauraPlayerHome?.syncPreset?.()" in JS
    assert "value === 'dsd' || value === 'direct_dsd'" in PLAYER_HOME_JS
    assert "o==='dsd256'?'Unprocessed" in JS  # TST-101: #overview-mode 1:1 → DSD256 label
    assert "p==='direct'?'DIRECT BYPASS'" not in JS
    assert "p==='direct'?'Direct Bypass · PCM'" not in JS
    assert '<option value="direct">Direct Bypass · PCM</option>' in HTML  # only #path-mode (Config/DSP)


def test_rack_direct_dsd_chain_and_modulator_mirror():
    # TST-101/TST-109: the Rack (Panoramica) must show a valid 1:1 PCM →
    # DSD256 chain. The modulator select lives ONLY in Config (#mod-select
    # canonical); Rack keeps the read-only #home-mod-state status line and
    # offers NO modulator control (removed in TST-109 per user direction).
    assert 'id="home-mod-select"' not in HTML
    assert 'id="home-mod-state"' in HTML
    assert 'id="mod-select"' in HTML  # canonical select stays in Config
    # Pipeline overview: modulator active also for direct+dsd256, not "unused".
    assert "active:modLoaded,loaded:modLoaded" in JS
    assert "active:modLoaded&&runtimeDsp.path_mode!=='direct'" not in JS
    assert "direct||pcmDirect||!dsd?'Non utilizzato'" not in JS
    assert "pcmDirect||!dsd?'Non utilizzato'" in JS
    assert "1:1 senza FIR/EQ/ASRC" in JS
    assert "Unprocessed → DSD256 (1:1)" in JS
    # Dirty marking from Config must refresh the Rack mirror too.
    assert "ChronauraPlayerHome?.syncPreset?.()" in JS.split("function markDspDirty()")[1].split("\n", 1)[0]
    # TST-109: Rack must NOT offer a modulator control: no select mirror, no
    # setModulator, no promotion-to-direct_dsd hack from Rack. The read-only
    # status line explains the modulator is chosen in Config.
    assert "byId('home-mod-select')" not in PLAYER_HOME_JS
    assert "function setModulator(value)" not in PLAYER_HOME_JS
    assert "setModulator" not in PLAYER_HOME_JS.split("global.ChronauraPlayerHome =")[1]
    assert "eventuale modulatore si sceglie in Config" in PLAYER_HOME_JS


def test_rack_direct_dsd_modules_without_served_catalog_key():
    # TST-102: Rack signal-path modules must show for Unprocessed -> DSD256
    # like the other presets even when the served /profiles catalog predates
    # the direct_to_dsd key (VM42 TST-097: orders without direct_to_dsd).
    # renderPipeline canonicalizes raw direct_dsd/dsd values and falls back
    # to bundled orders mirroring pipeline_overview.py only if key missing.
    assert "path==='direct_dsd'" in JS and "path='direct'" in JS
    assert "path==='dsd'" in JS and "path='fir'" in JS
    assert "FALLBACK_ORDERS" in JS and "FALLBACK_BYPASSED" in JS
    assert "direct_to_dsd:['input','ring_buffer','direct','halfband','mod','dop','output']" in JS
    assert "direct_to_dsd:['eq','fir','asrc','gain','dither','quantizer']" in JS
    assert "1:1 sample-preserving verso half-band + modulatore DSD" in JS
    # Non-dirty overviewSelection canonicalizes saved direct_dsd/dsd too.
    assert "chosen('path_mode')==='direct_dsd'" in JS
    assert "raw==='direct_dsd'?'direct':raw==='dsd'?'fir':raw" in JS


def test_config_path_aware_field_visibility_outranks_advanced_rule():
    # TST-107: in Advanced mode the generic rule
    # `body.advanced-mode .field.advanced-only{display:grid!important}`
    # (specificity 0,3,1) beat `body.direct-mode .fir-only{display:none!important}`
    # (0,2,1), so FIR fields also marked advanced-only (pcm-format, dither,
    # drift/ASRC, eq-auto) remained visible in Direct/Direct-DSD while the Rack
    # pipeline excluded them. Path-aware blocks must outrank it, with the
    # modulator field as the only Direct-DSD exception.
    assert "body.advanced-mode.direct-mode .fir-only{display:none!important}" in CSS
    assert "body.advanced-mode.direct-dsd-mode .fir-only{display:none!important}" in CSS
    assert "body.advanced-mode.direct-dsd-mode .fir-only.dsd-mod-field{display:grid!important}" in CSS
    assert "body.advanced-mode.pcm-direct-mode .fir-only,body.advanced-mode.pcm-direct-mode .direct-only{display:none!important}" in CSS
    assert "body.advanced-mode:not(.direct-mode):not(.direct-dsd-mode):not(.pcm-direct-mode) .direct-only{display:none!important}" in CSS
    # GUI-04: inapplicable controls are HIDDEN, not merely disabled (values
    # stay in the DOM and in the per-path payload, unchanged).
    assert "body.advanced-mode:not(.path-dsd-out) .field.fir-only.dsd-mod-field{display:none!important}" in CSS
    assert "body.advanced-mode.path-dsd-out .field.fir-only.dsd-mod-field{display:grid!important}" in CSS
    assert "body.advanced-mode:not(.path-pcm-quantizer) .field.advanced-only.path-pcm-quantizer-field{display:none!important}" in CSS
    assert "body.advanced-mode:not(.path-output-choice) .field.advanced-only.path-output-field{display:none!important}" in CSS
    assert "body.direct-mode .field.direct-only.direct-stored-field,body.direct-dsd-mode .field.direct-only.direct-stored-field{display:none!important}" in CSS
    assert "body.direct-mode .cardhead.advanced-only.live-ab-panel,body.direct-dsd-mode .cardhead.advanced-only.live-ab-panel,body.pcm-direct-mode .cardhead.advanced-only.live-ab-panel{display:none!important}" in CSS
    assert "body.advanced-mode:not(.path-pcm-quantizer) .ldf-field,body.advanced-mode:not(.path-pcm-quantizer) .ldf-btn{display:none!important}" in CSS
    assert "document.body.classList.toggle('path-pcm-quantizer'" in JS
    assert "document.body.classList.toggle('path-dsd-out'" in JS
    assert "document.body.classList.toggle('path-output-choice'" in JS
    assert HTML.count('id="mod-select"') == 1
    for live_id in ("live-eq", "live-filter", "live-gain", "live-dither", "live-eq-auto",
                    "apply-live-eq", "apply-live-filter", "apply-live-gain", "apply-live-dither", "apply-live-eq-auto"):
        assert len(re.findall(rf'\bid="{live_id}"', HTML)) == 1, live_id


def test_bottom_centered_navigation_bar_with_svg_icons():
    # TST-104: the sidebar is a bottom-centered bar on every viewport
    # (fixed bottom, left:50%); the mobile drawer (body.mobile-nav-open)
    # still takes over as a full-height left column when opened. Nav icons
    # are inline SVG (the previous text glyphs were mojibake).
    assert ".side{position:fixed;left:50%;transform:translateX(-50%);bottom:12px" in CSS
    assert ".app{display:block;padding-bottom:96px}" in CSS
    assert ".side .brand,.side .navlabel,.side .sidefoot,.side .nav-close,.side .side-mode{display:none}" in CSS
    assert "body.mobile-nav-open .side{display:flex;position:fixed;top:0;left:0;bottom:0" in CSS
    assert "body.mobile-nav-open .side .nav-close{display:block}" in CSS
    assert "body.mobile-nav-open .side .side-mode{display:block}" in CSS
    nav = re.search(r'<nav class="nav" id="nav">(.*?)</nav>', HTML, re.S)
    assert nav
    for page in ("overview", "dsp", "lab", "system"):
        btn = re.search(rf'<button[^>]*data-page="{page}"[^>]*>(.*?)</button>', nav.group(1), re.S)
        assert btn, page
        assert '<span class="ico"><svg' in btn.group(1), page
    assert '<span class="ico">\u00e2' not in HTML  # no mojibake glyphs left


def test_service_worker_precache_matches_served_assets():
    # TST-099: the badge stayed on the static "CPU N/D" placeholder because
    # the SW precache was frozen at asset -03 (and omitted player_home.js /
    # channel_mapper.js) while index.html served -06. Keep precache == served.
    sw = (ROOT / "studio/sw.js").read_text(encoding="utf-8-sig")
    for asset in ("studio.js", "endpoint_model.js", "player_home.js",
                  "channel_mapper.js", "physical_patchbay.js", "studio.css"):
        served = re.findall(rf"{re.escape(asset)}\?v=([A-Za-z0-9_.%-]+)", HTML)
        precached = re.findall(rf"{re.escape(asset)}\?v=([A-Za-z0-9_.%-]+)", sw)
        assert served and precached, asset
        assert set(served) == set(precached), (asset, served, precached)
    assert '>Sistema OK · DSP N/D · XRUN N/D<' in HTML  # placeholder mirrors syncBadge format
    assert "Sistema OK" in PLAYER_HOME_JS


def test_channel_mapper_predisposition_reuses_canonical_playback_inventory():
    mapper = (ROOT / "studio/assets/js/channel_mapper.js").read_text(encoding="utf-8")
    for container_id in ("channel-mapper-details", "channel-mapper-slots", "channel-zone-dsp"):
        assert len(re.findall(rf'\bid="{container_id}"', HTML)) == 1
    assert 'id="page-devices"' in HTML  # full matrix stays in Advanced routing panel
    # Rack reorganized: compact welcome + Player Home first, ADVANCED note.
    # Metrics/Sandbox were then moved out of Rack: metrics to System, the
    # offline WAV Sandbox transport to Audio Lab (same blocks/IDs/bindings).
    # The multichannel submask then moved out of Rack into the Scene card in
    # Config -> DSP (same block/IDs/bindings/model), no duplicate.
    assert HTML.index("RACK · ASCOLTO") < HTML.index('id="player-home"')
    assert HTML.index('id="scene-card"') < HTML.index('id="channel-mapper-details"') < HTML.index('id="scene-format"')
    _ov = HTML[HTML.index('id="page-overview"'):HTML.index('id="page-dsp"')]
    assert 'id="channel-mapper-details"' not in _ov
    assert 'id="home-metrics-details"' not in _ov and 'id="home-sandbox-details"' not in _ov
    assert 'id="home-telemetry-details"' not in _ov and 'id="overview-input"' not in _ov
    _sys = HTML[HTML.index('id="page-system"'):]
    _sys = _sys[:_sys.index('</section>')]
    assert 'id="home-metrics-details"' in _sys and 'id="metric-engine"' in _sys and 'id="metric-filter"' in _sys and 'id="metric-cpu"' in _sys
    _lab = HTML[HTML.index('id="page-lab"'):]
    _lab = _lab[:_lab.index('</section>')]
    assert 'id="home-sandbox-details"' in _lab and 'id="sandbox-transport-card"' in _lab and 'id="sandbox-engine-start"' in _lab
    assert 'id="channel-mapper-summary"' in HTML and "channel-mapper-summary" in mapper
    assert "Vista semplice" not in HTML and "Scena in Audio Lab" not in HTML
    assert "Config → DSP (stesso modello)" in HTML
    assert "channel_mapper.js" in HTML
    assert "ChronauraChannelMapper.bind()" in JS
    # Role abstraction: slots grouped by format, never raw capture/playback ports.
    for fmt in ("stereo", "'2.1'", "'5.1'", "'7.1'"):
        assert fmt in mapper
    for slot in ("Coppia Frontale", "Centrale & Sub", "Coppia Surround", "Coppia Posteriore"):
        assert slot in mapper
    # GUI-05/U9: il binding Patchbay MC (playback_endpoint/playback_devices)
    # e' contratto lecito del blocco mc staged; resta vietato dedurre gli
    # endpoint dal selettore stereo (inventario canonico riusato qui sotto).
    assert "byId('playback-endpoint-select')" in mapper
    assert "playback_endpoint: devices[0]" in mapper and "playback_devices: devices" in mapper
    # 1-to-1 enforced locally; cards mirror the canonical playback select.
    assert "usedByOthers" in mapper
    assert "byId('playback-endpoint-select')" in mapper
    # Test tone is a predisposition: disabled until the future JACK backend exists.
    assert "test.disabled = true" in mapper
    # No network calls in the mapper itself: the existing read-only
    # /api/v1/mc-listener route is consumed by studio.js (MC-GUI-01 autoscan).
    assert "fetch(" not in mapper and "XMLHttpRequest" not in mapper


def test_auto_detect_and_dynamic_matrix_predisposition_is_inactive_without_backend_routes():
    mapper = (ROOT / "studio/assets/js/channel_mapper.js").read_text(encoding="utf-8")
    # Badges: Submask A badge (single-instance read-only text). The Home badge
    # was removed together with the Sorgente -> Uscita mirror block.
    assert len(re.findall(r'\bid="channel-input-stream-badge"', HTML)) == 1
    assert 'id="home-input-stream-badge"' not in HTML
    assert "Nessun segnale" in HTML
    # Matrix mode: exactly the three fool-proof choices, Auto selected by default.
    for mode in ('value="auto"', 'value="direct"', 'value="upmix"'):
        assert mode in HTML
    assert 'id="channel-matrix-mode"' in HTML
    # Decoder: predisposition only, disabled in markup.
    assert re.search(r'<select[^>]*\bid="channel-decoder"[^>]*\bdisabled\b', HTML)
    for dec in ('value="auto-detect"', 'value="pcm"', 'value="dolby-dts"'):
        assert dec in HTML
    # Single source of truth: detection/matrix live in ChronauraChannelMapper.state().
    for token in ("inputStream", "matrixMode", "matrixPlan", "INACTIVE_INPUT",
                  "detected: false", "channels: 0", "renderDetection"):
        assert token in mapper
    assert "state()" in mapper and "inputStream: { ...model.inputStream }" in mapper
    # Pure intent only: downmix/upmix/passthrough/idle actions, no DSP coefficients.
    for token in ("'downmix'", "'upmix'", "'passthrough'", "'idle'"):
        assert token in mapper
    # No invented routes: the mapper does no network I/O (studio.js polls the
    # existing /mc-listener endpoint); browser-side probing stays forbidden.
    assert "fetch(" not in mapper and "XMLHttpRequest" not in mapper
    assert "IEC 61937" in mapper  # documented backend probe source, not a runtime call here
    assert "function setInputStream(stream)" in mapper


def test_forced_stereo_destination_downmix_contract_mc_route01():
    # MC-ROUTE-01 GUI wiring: the operator-forced output destination is a
    # selector DISTINCT from the loaded/source format. '2.0' stages the
    # explicit Lo/Ro matrix (topology=matrix, output_channels=2) mirroring
    # mc_router (0.55 norm, -3 dB folds, LFE 1.0 pre-norm); stereo loaded
    # format stays fail-closed null (frozen stereo engine owns identity 2.0).
    assert len(re.findall(r'id="channel-output-format"', HTML)) == 1
    assert 'for="channel-output-format"' in HTML
    assert '>Come formato carico</option>' in HTML
    assert 'value="2.0"' in HTML
    assert 'value="2.1"' in HTML and 'value="2.2"' in HTML
    for token in ("const OUTPUT_FORMATS = ['same', '2.0', '2.1', '2.2']", "function stereoDownmixMatrix(sourceLayout)", "function forcedDestinationMatrix(sourceLayout, targetLayout)", "dropped.includes('C')", "dropped.includes('SL')", "dropped.includes('SR')", 'layout: model.outputFormat', "effectiveLayout",
                  "function layoutChannelNames(layout)", "const BASE_NAMES = { 1: ['C']",
                  "norm = 0.55", "topology: 'matrix', output_channels: dstNames.length", "outputFormat: 'same'",
                  "function setOutputFormat(value)", "byId('channel-output-format')",
                  "forcedDestinationMatrix, setupSteps, zoneForChannel",
                  "outputFormat: model.outputFormat", "forcedDestinationMatrix, setupSteps }"):
        assert token in CHANNEL_MAPPER_JS, token
    # JS `in` su array verifica INDICI non valori: regressione U19 (run
    # 20261214T145707Z) — i fold C/SL/SR dovevano usare .includes(), mai `in`.
    assert "'C' in dropped" not in CHANNEL_MAPPER_JS
    assert "'SL' in dropped" not in CHANNEL_MAPPER_JS
    assert "'SR' in dropped" not in CHANNEL_MAPPER_JS
    # Rack matrix node declares the forced 2.0 downmix, never generic-only.
    assert "mcCfg?.topology==='matrix'&&mcCfg?.layout==='2.0'" in JS
    assert "destinazione forzata 2.0: downmix Lo/Ro esplicito" in JS


def test_lazy_analyzer_gate_is_present():
    assert "ChronauraLazyUI.analyzerVisible()" in JS


def test_lab_vu_meters_reuse_existing_peak_metrics():
    # Analog VU meters (one per channel, overlapping IN/OUT needles) are a
    # presentation of the peak metrics already exposed by the Engine status:
    # capture/playback measured.peak_dbfs pairs [L, R], the same values shown
    # as #lab-input-peak/#lab-output-peak. No new route or telemetry source.
    for meter_id in ("vu-left", "vu-right", "vu-left-in", "vu-left-out",
                     "vu-right-in", "vu-right-out"):
        assert len(re.findall(rf'\bid="{meter_id}"', HTML)) == 1, meter_id
    assert HTML.index('id="page-lab"') < HTML.index('id="vu-left"') < HTML.index('id="scope-overlay"')
    assert "const peakIn=cap.measured?.peak_dbfs" in JS
    assert "const peakOut=play.measured?.peak_dbfs" in JS
    assert "renderVuMeters(peakIn,peakOut)" in JS
    assert "function drawVuMeter(canvasId,label,inDb,outDb)" in JS
    assert "drawVuNeedle(ctx,cx,cy,r*.97,inDb,'#57d6b1',3)" in JS
    assert "drawVuNeedle(ctx,cx,cy,r*.74,outDb,'#f6a96b',2)" in JS
    # Same visual language as the Waveform Overlay pane/legend, not a skeuomorphic
    # analog face: dark canvas #070d17, grid #1a2a40, .scope-pane/.scope-title and
    # the shared .scope-series/.scope-swatch legend for the per-channel readouts.
    assert ".vu-meters{" in CSS and ".vu-meter canvas{display:block;width:100%;height:180px;background:#070d17" in CSS
    # VU-meter e Signal Path Analyzer sono due card indipendenti: ogni toolbar
    # (e pill di stato) sta nella card del proprio strumento, sopra il pannello
    # che governa; nessuna intuizione "titolo Analyzer per i VU".
    assert ".vu-pane{margin-top:14px}" not in CSS
    assert HTML.count('class="card scope-card"') == 2
    assert 'class="card scope-card advanced-only" id="analyzer-card"' in HTML
    assert "<h2>VU-Meter per canale</h2>" in HTML
    # Scene card relocated to Config -> DSP (same block/IDs/bindings); Audio Lab
    # keeps only the two stereo tools (VU + Analyzer), in order, no scene-map.
    assert HTML.index('id="page-dsp"') < HTML.index('id="scene-card"') < HTML.index('id="page-lab"')
    assert 'id="scene-card"' not in HTML[HTML.index('id="page-lab"'):]
    assert HTML.index('id="vu-state"') < HTML.index('id="vu-panel"') < HTML.index('id="analyzer-state"') < HTML.index('id="analyzer-enable"') < HTML.index('id="scope-overlay"')
    assert "ctx.fillStyle='#070d17'" in JS and "ctx.strokeStyle='#1a2a40'" in JS
    assert "#ece0c4" not in JS and "#8a7648" not in JS and "#3a2f1c" not in JS
    # Predisposed Dolby input formats (mock UI, GUI-01): what ChronAura could
    # accept on optical TOSLINK vs HDMI. Lossy DD/DD+ 5.1 travel on both;
    # DD+ Atmos and TrueHD are HDMI-only (optical cannot carry them). The Scene
    # selector is enabled as intent; the Channel Mapper mirror stays disabled
    # until a real decoder backend exists. No probe/decoder/route is invented.
    assert HTML.count('id="scene-dolby"') == 1 and HTML.count('id="channel-dolby"') == 1
    assert re.search(r'<select[^>]*\bid="channel-dolby"[^>]*\bdisabled\b', HTML)
    assert not re.search(r'<select[^>]*\bid="scene-dolby"[^>]*\bdisabled\b', HTML)
    for dolby_id in ('value="none" selected', 'value="dd-5.1"', 'value="ddp-5.1"',
                     'value="ddp-atmos"', 'value="truehd-5.1"', 'value="truehd-7.1"',
                     'value="truehd-atmos"', 'value="dts-5.1"', 'value="dts-es"',
                     'value="dts-hd-hr"', 'value="dts-hd-ma"', 'value="dts-x"',
                     'value="dd-ex"', 'value="dolby-surround"', 'value="prologic2"'):
        assert HTML.count(dolby_id) == 2, dolby_id  # Scene + Channel Mapper mirror
    for tv_id in ('value="aac-dvb"', 'value="ac4-atsc3"', 'value="mpegh-atsc3"',
                  'value="aac-ott"', 'value="ddp-ott"', 'value="lpcm-hdmi"',
                  'value="pcm-aes3"', 'value="flac-mc"'):
        assert HTML.count(tv_id) == 2, tv_id  # Scene + Channel Mapper mirror
    for token in ("DOLBY_FORMATS", "CODEC_FORMATS", "'dd-5.1':", "'ddp-atmos':", "'truehd-atmos':",
                  "'dts-5.1':", "'dts-es':", "'dts-hd-ma':", "'dts-x':",
                  "'dd-ex':", "'dolby-surround':", "'prologic2':",
                  "'aac-dvb':", "'ac4-atsc3':", "'mpegh-atsc3':", "'aac-ott':", "'ddp-ott':",
                  "'lpcm-hdmi':", "'pcm-aes3':", "'flac-mc':",
                  "packaging:", "packaging: f.packaging",
                  "baseChannels: 6", "baseChannels: 7", "baseChannels: 8", "objects: true", "matrix:true", "matrix: !!f.matrix",
                  "function dolbyPlan()", "function setDolbyFormat(id)",
                  "chronaura-dolby-change", "dolbyPlan: dolbyPlan()"):
        assert token in CHANNEL_MAPPER_JS, token
    assert "'scene-dolby', 'channel-dolby'" in CHANNEL_MAPPER_JS
    assert "Dolby Digital Plus + Atmos" in HTML and "Dolby TrueHD + Atmos" in HTML
    assert HTML.count('label="TV / Broadcast · OTT (pacchettizzati)"') == 2  # Scene + Channel Mapper
    for audiophile_id in ('value="dsd-dsf-mc"', 'value="mqa-mc"'):
        assert HTML.count(audiophile_id) == 2, audiophile_id  # Scene + Channel Mapper mirror
    assert HTML.count('label="Audiophile file · multicanale"') == 2
    assert "DSD multicanale · DSF" in HTML and "MQA multicanale" in HTML
    for token in ("'dsd-dsf-mc':", "'mqa-mc':", "DSD (DSF multicanale)", "File DSF (player, non bitstream)",
                  "File/streaming MQA (player, non bitstream)"):
        assert token in CHANNEL_MAPPER_JS, token
    assert "AAC / HE-AAC" in HTML and "MPEG-H Audio" in HTML and "ROUTE/MMTP" in HTML
    # Input-format autoscan (MC-GUI-01): active predisposition button re-reads inventory + declared source geometry within physical capacity; no audio probe/decoder/route invented.
    assert HTML.count('id="scene-scan"') == 1 and HTML.count('id="scene-scan-note"') == 1
    assert not re.search(r'<button[^>]*\bid="scene-scan"[^>]*\bdisabled\b', HTML)
    assert "Autoscan formato" in HTML and "nessun probe audio" in HTML
    # Physical capacity gate: Convergi a never exceeds declared device channels.
    assert HTML.count('id="scene-capacity-note"') == 1 and HTML.count('id="scene-stereo-guide"') == 1
    assert "Autoscan formato" in HTML and "nessun probe audio" in HTML
    assert "/api/v1/scene" not in HTML + JS + CHANNEL_MAPPER_JS
    assert "/api/v1/matrix" not in HTML + JS + CHANNEL_MAPPER_JS
    assert "/api/v1/scan" not in HTML + JS + CHANNEL_MAPPER_JS
    # VM42 lightweight multichannel policy: mixing/volume/crossover/light EQ only.
    assert "Multicanale leggero (VM42)" in HTML and "crossover/bass management" in HTML
    for token in ("function multichannelLightPlan()", "function renderMultichannelLightPolicy()",
                  "multichannelLightPlan: multichannelLightPlan()", "policy: 'light-multichannel'",
                  "target: 'VM42'", "active: false", "'matrix-mixing-downmix-upmix'",
                  "'per-channel-volume'", "'crossover-bass-management'", "'light-eq'",
                  "'per-channel-long-fir'", "'upsampling'", "'dsd-dop-modulation'",
                  "'heavy-limiter'", "'heavy-analysis'"):
        assert token in CHANNEL_MAPPER_JS, token
    assert "multichannelDetected" in CHANNEL_MAPPER_JS
    assert "model.inputStream.detected === true && Number(model.inputStream.channels) > 2" in CHANNEL_MAPPER_JS
    for token in ("function scannerPlan()", "function renderScanner()", "scannerPlan: scannerPlan()",
                  "capability: 'autoscan-ui'", "active: true",
                  "function setInputStream(stream)", "setInputStream, scannerPlan",
                  "runAutoscan, refreshFormatConstraints, physicalCapacity",
                  "serve scheda ", "needs-verification", "btn.disabled = false"):
        assert token in CHANNEL_MAPPER_JS, token
    # MC-GUI-01 autoscan reale (MC-DEC-01): il backend pubblica la geometria
    # rilevata su GET /api/v1/mc-listener (inputStream normalizzato
    # fail-closed); studio.js la spinge nel validatore stretto del mapper a
    # ogni refresh, il mapper ri-deriva il layout entro capacita' fisica.
    assert "async function refreshInputStream()" in JS
    assert "get('/mc-listener')" in JS and "r?.inputStream" in JS
    assert "setInputStream?.(r.inputStream)" in JS
    assert "refreshInputStream();" in JS
    assert "chronaura-ui-20261214-22" in HTML and "chronaura-ui-20261218-02" in HTML
    # Regressioni U14b/U15b/U16 (run 20261214T151154Z): (a) physicalCapacity
    # segue la scheda canonica Routing se AUTOREVOLMENTE fuori dal binding
    # staged (una selezione stereo esplicita non deve ereditare gli 8ch HDMI
    # di un binding precedente), altrimenti somma il pool bound (U18/multi-DAC);
    # mai UNION dei due (8+2 finto). (b) setInputStream riesegue l'autoscan
    # anche a chiave sorgente invariata quando c'e' una sorgente rilevata.
    # (c) Bootstrap distribuito da stereo riempie SOLO il pool <=2ch dichiarato.
    assert "const poolIds = (canonicalId && !bound.includes(canonicalId) ? [canonicalId] : bound.slice())" in CHANNEL_MAPPER_JS
    assert "devices: poolIds.slice()" in CHANNEL_MAPPER_JS
    assert "if (changed || model.inputStream.detected) { renderScanner(); runAutoscan(); }" in CHANNEL_MAPPER_JS
    assert "const fillOrder = (!names || model.format === 'stereo')" in CHANNEL_MAPPER_JS
    assert "ordered.filter(id => caps[id] <= 2)" in CHANNEL_MAPPER_JS
    # QA-OP-01 U15: pulsante 1-click "Assegna tutto (1:1)" alla scheda di
    # uscita gia' selezionata (come VLC/Plex/JRiver); fail-closed senza
    # scheda/canali sufficienti, griglia manuale invariata.
    assert 'id="channel-patchbay-assign-all"' in HTML and "Assegna tutto (1:1)" in HTML
    assert "function assignAllPatchbay()" in CHANNEL_MAPPER_JS and "channel-patchbay-assign-all" in CHANNEL_MAPPER_JS
    assert "assignAllPatchbay, assignDistributedPatchbay, assignByFunctionPatchbay, oneTouchGo, renderFunctionSelectors, patchbayAssignMode, PATCHBAY_GROUPS, syncCanonicalPlaybackFromPatchbay, declaredCapacities, setMcWizardMode, mcWizardBlockReason, mcWizardSummary, MC_WIZARD_STEPS, outputChannelNames" in CHANNEL_MAPPER_JS
    assert "rifiutata" in CHANNEL_MAPPER_JS
    _sim15 = (Path(__file__).resolve().parents[2] / "tests" / "operator_simulator_agent.py").read_text(encoding="utf-8")
    assert "U15" in _sim15 and "channel-patchbay-assign-all" in _sim15
    # QA-OP-01 U16: pulsante 1-click "Assegna su più DAC stereo
    # (distribuito)" per impianti con più DAC stereo invece di un'unica
    # scheda multicanale: riempie in sequenza i device dichiarati
    # dall'inventario (mai dedotti dal nome), bootstrap del layout MC dal
    # pool stereo dichiarato entro il gate capacita' U11 (invariato),
    # rifiuto dichiarato se la capacita' totale non basta.
    assert 'id="channel-patchbay-assign-distributed"' in HTML and "Assegna su più DAC stereo (distribuito)" in HTML
    assert "function assignDistributedPatchbay()" in CHANNEL_MAPPER_JS and "channel-patchbay-assign-distributed" in CHANNEL_MAPPER_JS
    assert "function declaredCapacities()" in CHANNEL_MAPPER_JS
    assert "assignDistributedPatchbay, assignByFunctionPatchbay, oneTouchGo, renderFunctionSelectors, patchbayAssignMode, PATCHBAY_GROUPS, syncCanonicalPlaybackFromPatchbay, declaredCapacities" in CHANNEL_MAPPER_JS
    assert "assegnazione distribuita rifiutata" in CHANNEL_MAPPER_JS
    assert "U16" in _sim15 and "channel-patchbay-assign-distributed" in _sim15 and "MockDAC2" in _sim15
    assert "chronaura-ui-20261214-19" in HTML
    # harness: `#page-devices` e' una submask del workspace Rack, si entra via
    # tab contestuale, mai via nav principale (run 20261214T151154Z FATAL nav).
    assert "#workspace-tabs [data-context-page='devices']" in _sim15
    # QA-OP-01 U17: selettore globale Automatico/Per funzione in Patchbay MC.
    # Automatico = U15/U16 invariati; Per funzione mostra 5 selettori scheda
    # per gruppo (dalle option enumerate in Routing, mai dedotte dal nome)
    # e i pulsanti assegnano per gruppo in slot in sequenza; gruppo senza
    # scheda o capacita' nota insufficiente => rifiuto dichiarato (fail-closed).
    assert 'id="channel-patchbay-mode"' in HTML and ">Automatico" in HTML or "Automatico · scheda di Routing" in HTML
    assert 'id="channel-patchbay-functions"' in HTML
    for sel_id in ("patchbay-sel-front", "patchbay-sel-center", "patchbay-sel-lfe", "patchbay-sel-surround", "patchbay-sel-rear"):
        assert HTML.count(f'id="{sel_id}"') == 1, sel_id
    assert "value=\"per-function\"" in HTML
    assert "function assignByFunctionPatchbay()" in CHANNEL_MAPPER_JS and "function renderFunctionSelectors()" in CHANNEL_MAPPER_JS
    assert "function patchbayAssignMode()" in CHANNEL_MAPPER_JS and "PATCHBAY_GROUPS" in CHANNEL_MAPPER_JS
    assert "assignByFunctionPatchbay, oneTouchGo, renderFunctionSelectors, patchbayAssignMode, PATCHBAY_GROUPS, syncCanonicalPlaybackFromPatchbay, declaredCapacities" in CHANNEL_MAPPER_JS
    assert "assegnazione per funzione rifiutata" in CHANNEL_MAPPER_JS and "nessuna scheda indicata per" in CHANNEL_MAPPER_JS
    assert "patchbayAssignMode() === 'per-function' ? assignByFunctionPatchbay() : assignAllPatchbay()" in CHANNEL_MAPPER_JS
    assert "patchbayAssignMode() === 'per-function' ? assignByFunctionPatchbay() : assignDistributedPatchbay()" in CHANNEL_MAPPER_JS
    assert "renderFunctionSelectors(); // U17" in CHANNEL_MAPPER_JS
    assert "U17" in _sim15 and "channel-patchbay-mode" in _sim15 and "patchbay-sel-front" in _sim15
    # QA-OP-01 U18: corrispondenza bidirezionale Patchbay MC <-> Routing/Patchbay & I/O.
    # Il selettore playback qui sceglie il DISPOSITIVO (endpoint di root, scheda
    # master in MC); l'assegnazione scheda+slot PER CANALE vive nella griglia
    # Patchbay MC in Config. Salvare playback da Patchbay & I/O include il
    # blocco mc staged corrente (stereo nullo => payload invariato); un binding
    # MC completo riallinea il selettore canonico alla scheda master. Gate
    # capacita' fisica U11 invariato.
    assert 'id="patchbay-sync-note"' in HTML and 'id="patchbay-mc-detail-note"' in HTML
    assert "function syncCanonicalPlaybackFromPatchbay()" in CHANNEL_MAPPER_JS
    assert "syncCanonicalPlaybackFromPatchbay(); // U18" in CHANNEL_MAPPER_JS
    assert "syncCanonicalPlaybackFromPatchbay, declaredCapacities" in CHANNEL_MAPPER_JS
    # 3 occorrenze: buildDspPayload (storico, salvataggio DSP) + i 2 salvataggi playback U18
    assert JS.count("if(mcBlock)payload.mc=mcBlock;") == 3
    assert "U18" in _sim15 and "patchbay-sync-note" in _sim15 and "U18-canonical" in _sim15
    # QA-OP-01 U14 (07-operatore-simulato): regressione permanente autoscan
    # reale backend->GUI registrata anche nel simulatore (mock /mc-listener).
    _sim = (Path(__file__).resolve().parents[2] / "tests" / "operator_simulator_agent.py").read_text(encoding="utf-8")
    assert "U14" in _sim and '"/mc-listener"' in _sim and "setInputStream" in _sim
    # QA-OP-01 viaggi J1-J6 (07 riscritto 14-12-2026): l'agente percorre viaggi
    # utente completi (TV/piattaforma/disco -> sorgente rilevata -> scena ->
    # destinazione -> schede -> salvataggio) su inventari fisici dichiarati
    # (1 stereo, 1 HDMI 8ch, 3 DAC stereo), intento/esito dichiarati prima.
    for jtok in ("Viaggio J1", "Viaggio J2", "Viaggio J3", "Viaggio J4",
                 "Viaggio J5", "Viaggio J6", "def set_stream(", "def set_playback(",
                 "output_channels", "oltre capacit", "Flusso AVR",
                 "scene-setup-steps", "patchbay-master-note"):
        assert jtok in _sim, jtok
    assert "Viaggi utente obbligatori" in (
        Path(__file__).resolve().parents[2] / ".clinerules" / "07-operatore-simulato.md").read_text(encoding="utf-8")
    # QA-OP-01 fusione profilo 14-12-2026: tripla persona GUI (idiot_user
    # distinta dall'avversario chaos), Osservazione Protetta solo autorizzata,
    # checklist flussi obbligatori, U21 CPU/U22 Panic/U23 reload/U24 fault API
    # nel simulatore (persona idiot_user, ENV_SANDBOX_VIRTUAL).
    _prof07 = (Path(__file__).resolve().parents[2] / ".clinerules" / "07-operatore-simulato.md").read_text(encoding="utf-8")
    for ptok in ("Osservazione Protetta", "Flussi simulati obbligatori",
                 "Interpretazione onesta", "persona=audiophile|cinephile|idiot_user|common",
                 "U21 selettore CPU", "U22 Panic leggibile", "U23 reload",
                 "U24 fault API", "ENGINE OFFLINE improvviso"):
        assert ptok in _prof07, ptok
    for stok in ("U21", "U22", "U23", "U24", "_mc_fault", "ENV_SANDBOX_VIRTUAL",
                 'persona="idiot_user"', "#master-panic"):
        assert stok in _sim, stok
    # QA-OP-01 U25 / MC-GUI-01: wizard guidato SOLO multicanale. Selettore e
    # nav dentro #scene-card (nascosta in Stereo da U12); gate Avanti derivato
    # da setupSteps() U20 (mai dedotto), riepilogo solo-lettura da
    # mcStagedBlock(); nessun nuovo campo/payload. In Stereo il wizard non
    # deve esistere (CSS esplicito + body mode check in renderMcWizard).
    for wtok in ("mc-wizard-mode", "mc-wizard-nav", "mc-wizard-next", "mc-wizard-back",
                 "mc-wizard-note", "mc-wizard-summary", "Guidato a passi"):
        assert wtok in HTML, wtok
    for wtok in ("MC_WIZARD_STEPS", "function mcWizardBlockReason(", "function setMcWizardMode(",
                 "function mcWizardSummary(", "setMcWizardMode, mcWizardBlockReason, mcWizardSummary, MC_WIZARD_STEPS"):
        assert wtok in CHANNEL_MAPPER_JS, wtok
    assert "body[data-processing-mode='stereo'] #mc-wizard" in CSS
    assert "document.body?.dataset?.processingMode === 'multichannel'" in CHANNEL_MAPPER_JS
    assert "U25 wizard guidato SOLO multicanale" in _prof07
    for wtok in ("U25", "mc-wizard-mode", "mc-wizard-next"):
        assert wtok in _sim, wtok
    assert 'class="scope-pane vu-pane"' in HTML
    assert 'class="scope-title"><b>LIVELLO SEGNALE · INGRESSO / USCITA</b>' in HTML
    # 1 legenda overlay + 2 readout VU (uno per canale) + 1 legenda scena per lato.
    assert HTML.count('class="scope-swatch input"') == 4
    assert HTML.count('class="scope-swatch output"') == 4
    assert "vu-trigger" not in HTML and "vu-trigger" not in CSS
    # Enable/disable gate mirrors the Signal Path Analyzer toolbar pattern,
    # but is UI-only: no new route/backend state for the VU meters.
    for toggle_id in ("vu-enable", "vu-disable", "vu-state", "vu-note", "vu-panel"):
        assert len(re.findall(rf'\bid="{toggle_id}"', HTML)) == 1, toggle_id
    assert HTML.index('id="vu-enable"') < HTML.index('id="vu-panel"') < HTML.index('id="scope-overlay"')
    assert "function setVuEnabled(enabled)" in JS
    assert "$('vu-enable')?.addEventListener('click',()=>setVuEnabled(true))" in JS
    assert "$('vu-disable')?.addEventListener('click',()=>setVuEnabled(false))" in JS
    assert "if(!vuEnabled)return;" in JS
    assert "panel.hidden=!enabled" in JS
    assert "#vu-panel[hidden]{display:none!important}" in CSS
    # Scene map + per-channel waveform selector are mock-UI presentation
    # only (GUI-01): they reuse the same peak pair / stereo tap and the
    # predisposed matrixPlan(); no new route, coefficient or telemetry.
    for scene_id in ("scene-map", "scene-baricentro", "scene-plan", "scene-state", "scene-format", "scene-targets", "scope-channel", "scene-dolby", "scene-dolby-note", "channel-dolby", "scene-multichannel-light-note"):
        assert len(re.findall(rf'\bid="{scene_id}"', HTML)) == 1, scene_id
    assert "<h2>Scena canali · Convergenza matrice</h2>" in HTML
    # Signal Path Analyzer is stereo-only by user decision: the channel
    # selector offers just L/R. The Scene card instead selects the matrix
    # convergence targets (multichannel belongs only there), through the
    # same ChronauraChannelMapper model (single source of truth).
    assert 'value="l" selected' in HTML and 'value="r"' in HTML
    scope_select = re.search(r'<select[^>]*id="scope-channel"[^>]*>(.*?)</select>', HTML, re.S)
    assert scope_select, "scope-channel select missing"
    for removed in ('value="fl"', 'value="fr"', 'value="c"', 'value="lfe"',
                    'value="sl"', 'value="sr"', 'value="lrs"', 'value="rrs"'):
        assert removed not in scope_select.group(1), removed
    for fmt in ('value="stereo" selected', 'value="2.1"', 'value="3.0"',
                'value="3.1"', 'value="4.0"', 'value="4.1"',
                'value="5.1"', 'value="7.1"'):
        assert fmt in HTML, fmt
    assert "'3.0':" in CHANNEL_MAPPER_JS and "'3.1':" in CHANNEL_MAPPER_JS
    assert "'4.0':" in CHANNEL_MAPPER_JS and "'4.1':" in CHANNEL_MAPPER_JS
    assert "'channel-format', 'scene-format'" in CHANNEL_MAPPER_JS
    assert "const SCENE_TARGET_MAP={" in JS
    assert "'3.0':['fl','fr','c']" in JS and "'3.1':['fl','fr','c','lfe']" in JS
    assert "'4.0':['fl','fr','sl','sr']" in JS
    assert "'4.1':['fl','fr','sl','sr','lfe']" in JS
    assert "function sceneActiveTargets()" in JS
    assert "const active=new Set(sceneActiveTargets())" in JS
    assert "if(has&&isActive&&!sp.lfe)" in JS
    assert "$('scene-format')?.addEventListener('change'" in JS
    assert "chronaura-format-change" in JS and "chronaura-format-change" in CHANNEL_MAPPER_JS
    assert "function renderSceneMap(peakIn,peakOut)" in JS
    assert "renderSceneMap(peakIn,peakOut);" in JS
    # Scene gate: multichannel tracks only, reusing model.inputStream.
    assert "function sceneMultichannelActive()" in JS
    assert "function syncSceneActivation(active)" in JS
    assert "i.detected===true&&Number(i.channels)>2" in JS
    assert "IN ATTESA DI TRACCIA MULTICANALE" in JS
    assert "N/D · in attesa multicanale" in JS
    assert "IN ATTESA · STEREO/N-D" in HTML and "MULTICANALE · MOCK UI" in JS
    assert HTML.index('id="scene-multichannel-light-note"') > HTML.index('id="scene-scan"')
    assert "const SCENE_SPEAKERS=[" in JS and "{id:'fl',label:'FL',angle:-30,peak:0}" in JS
    assert "ChronauraChannelMapper?.matrixPlan()" in JS
    assert "mock UI" in JS.lower() or "Mock UI" in HTML
    # MC-GUI-01 scena coefficienti reali (14-12-2026): matrixPlan espone
    # coefficients specchio mc_router (forcedDestinationMatrix/identità),
    # frecce ∝ |coefficiente|, nessun coefficiente inventato (null+motivo).
    assert "function matrixCoefficients()" in CHANNEL_MAPPER_JS
    assert "forcedDestinationMatrix(f, model.outputFormat)" in CHANNEL_MAPPER_JS
    assert "coefficients: matrixCoefficients()" in CHANNEL_MAPPER_JS
    assert "function scenePlanText(plan)" in JS and "function sceneCoeffWidth(id)" in JS
    assert "set('scene-plan',scenePlanText(plan))" in JS
    assert "ctx.lineWidth=sceneCoeffWidth(sp.id)" in JS
    assert "Coefficienti non ancora pubblicati dal backend" not in JS
    assert "const SCOPE_CHANNEL_MAP={l:0,r:1};" in JS
    assert "function redrawAnalyzerFromCache()" in JS
    assert "lastAnalyzerSnapshot={ins,outs,snapshot:s}" in JS
    # TST-100: VU ballistics (500 ms poll only while AudioLab is visible) and
    # the real-time-aligned scope with pre-modulator PCM in DoP256 mode.
    assert "setInterval(refreshVuPeaks,500)" in JS
    assert "function refreshVuPeaks()" in JS and "VU_ATTACK_TAU_S=0.04" in JS and "VU_RELEASE_TAU_S=0.3" in JS
    # TST-112: second-order inertial VU ballistic (velocity-continuous fall-off)
    assert "VU_SPRING_ATTACK_HZ=22" in JS and "VU_SPRING_RELEASE_HZ=2.6" in JS
    assert "function vuStep(state,target,dt)" in JS and "let vuTargets=null,vuShown=null,vuVel=null" in JS
    assert "requestAnimationFrame(vuFrame)" in JS
    # TST-106: operator zoom on the scope axis (full snapshot by default).
    assert 'id="scope-zoom"' in HTML and "scope-zoom" in JS and "$('scope-zoom')?.addEventListener('change',()=>redrawAnalyzerFromCache())" in JS
    # TST-111: apply chain retries the Safety benchmark once on a start-time
    # 409 and polls /status connected before declaring success.
    assert "async function startEngineWithSafetyRetry(messages)" in JS
    assert "async function pollEngineConnected(attempts=15,delayMs=1000)" in JS
    assert "started=await startEngineWithSafetyRetry(messages)" in JS
    assert "reason:'engine-not-connected'" in JS
    assert "function scopeTracesMeta(snapshot,ins,outs)" in JS
    assert "modulator_input" in JS and "samples_interleaved" in JS
    assert "first_engine_frame" in JS and "filter_delay_ms" in JS
    assert "$('scope-channel')?.addEventListener('change',()=>redrawAnalyzerFromCache())" in JS
    assert ".scene-map canvas{display:block" in CSS and ".scope-channel{" in CSS
    # No invented backend surface for the mock presentation.
    assert "/api/v1/scene" not in JS and "/api/v1/matrix" not in JS


def test_gui05_multichannel_hides_stereo_dsp_and_orders_zone_before_scene():
    # GUI-05: in multichannel the whole stereo DSP surface is HIDDEN (values
    # stay in the DOM, payload unchanged); zone DSP sits immediately before
    # the Scene card; the Direct rate is "expected" vs real negotiated.
    assert "body[data-processing-mode='multichannel'] .stereo-dsp-surface" in CSS
    assert "body[data-processing-mode='stereo'] .stereo-dsp-surface" in CSS
    # MC-GUI-01/QA-OP-01 U12: Stereo (musica 2.0) e Multicanale (multi-traccia)
    # sono esperienze separate. In Stereo l'intera card Scena sparisce insieme
    # a zona/smistamento/patchbay MC; i valori restano nel DOM e il payload
    # resta invariato. In Multicanale la sola superficie stereo DSP sparisce.
    assert HTML.count('id="scene-card"') == 1
    assert "body[data-processing-mode='stereo'] #scene-card" in CSS
    assert "body[data-processing-mode='multichannel'] #scene-card" in CSS
    assert "body[data-processing-mode='stereo'] #channel-zone-dsp-card" in CSS
    assert "body[data-processing-mode='stereo'] #channel-mapper-details" in CSS
    assert 'id="dsp-config-card"' in HTML
    assert HTML.count("stereo-dsp-surface") >= 3
    # AVR-style flow (MC-GUI-01, 14-12-2026): in Config the Scene (Input ->
    # Speakers -> Outputs) now comes BEFORE the zone DSP card (Levels/Distance
    # last), like an AVR setup menu; step bar + declared master + save note.
    assert HTML.index('id="dsp-config-card"') < HTML.index('id="scene-card"') < HTML.index('id="channel-zone-dsp-card"')
    assert 'id="scene-setup-steps"' in HTML and 'class="avr-setup-flow"' in HTML
    assert 'id="patchbay-master-note"' in HTML and 'id="scene-save-note"' in HTML
    assert "function setupSteps()" in CHANNEL_MAPPER_JS and "capability: 'avr-setup-flow'" in CHANNEL_MAPPER_JS
    assert "function renderSetupSteps()" in CHANNEL_MAPPER_JS and "function renderMasterNote()" in CHANNEL_MAPPER_JS
    assert "setupSteps }" in CHANNEL_MAPPER_JS
    assert ".avr-step-pill" in CSS and ".avr-step-done" in CSS
    assert 'id="capture-rate-negotiated"' in HTML
    assert "Frequenza ingresso Direct attesa (Hz)" in HTML
    assert "capture-rate-negotiated" in JS and "ir.rate" in JS
    # GUI-05 Rack label: the toggle names the processing mode only. The
    # concrete layout (5.1, 7.1, ...) stays in the mapper model and in
    # body[data-processing-format]; it is not a generic multichannel limit.
    player_home = (ROOT / "studio" / "assets" / "js" / "player_home.js").read_text(encoding="utf-8")
    assert "btn.textContent = multi ? 'Multicanale' : 'Stereo';" in player_home
    assert "Multicanale · ${fmt}" not in player_home
    # MC-GUI-01/QA-OP-01 U13: il toggle Rack non deve mai sembrare morto.
    # Non chiama piu' setFormat('5.1') cieco (rifiutato in silenzio dal gate
    # capacita' U11 su scheda stereo): sceglie il layout MC entro capacita'
    # oppure dichiara il blocco con HUD + nota, restando in Stereo.
    assert 'id="rack-multichannel-toggle"' in HTML
    assert "mapper.setFormat('5.1')" not in player_home
    assert "function largestMultichannelFormat(mapper)" in player_home
    assert "FORMAT_ORDER" in player_home and "FORMAT_ORDER" in CHANNEL_MAPPER_JS
    assert "rack-mc-capacity" in player_home and "Multicanale non selezionabile" in player_home
    # MC-GUI-01/QA-OP-01 U13c: in Sandbox il blocco capacita' offre l'uscita
    # virtuale multicanale gia' dichiarata (mai dedotta dal nome); fuori
    # Sandbox nessuna azione, blocco duro U11/U13 identico.
    assert "findSandboxMultichannelEndpoint" in player_home and "trySandboxMultichannel" in player_home
    assert "Prova l’uscita virtuale multicanale" in player_home
    assert "if (!inSandbox()) return null;" in player_home
    assert "includeSimulated: true" in player_home
    assert "String(item.id).startsWith('sim:')" in player_home
    assert "item.channels >= 3" in player_home
    assert "canonical.value = endpoint.id" in player_home
    assert "setProcessingMode(true)" in player_home
    assert "findSandboxMultichannelEndpoint, trySandboxMultichannel" in player_home
    # U13c-fix (regressione reale 14-12-2026): studio.js tiene simulationInfo
    # come `let` di modulo (mai window.*), quindi il rilevamento Sandbox deve
    # essere OR esplicito window-flag/body.simulation-mode; un try/catch che
    # ingoia il fallback rendeva l'azione HUD invisibile in produzione.
    assert "if (global.simulationInfo && global.simulationInfo.enabled) return true;" in player_home
    assert "document.body?.classList.contains('simulation-mode')" in player_home
    assert "mapper.refreshFormatConstraints?.()" in player_home
    assert "Uscita virtuale multicanale non applicata" in player_home
    assert "chronaura-ui-20261214-06" in HTML
    # U13d-fix (run browser 20261214T143043Z): trySandboxMultichannel entra via
    # setProcessingModeInner, non via la guardia pubblica (la ingoierebbe).
    assert "setProcessingModeInner(mapper, true)" in player_home
    # U13d (difetto utente Sandbox live): toggle Rack in un click solo quando
    # esiste gia' un endpoint simulato >=3ch dichiarato; guardia anti-rientranza.
    assert "directSandboxEp && trySandboxMultichannel(mapper, directSandboxEp)" in player_home
    assert "enteringProcessingMode" in player_home and "setProcessingModeInner(mapper, multi)" in player_home
    assert "const candidates = ['5.1'," in player_home
    assert "document.body.dataset.processingFormat = fmt;" in player_home
    assert HTML.count('id="capture-rate"') == 1
    assert HTML.count('id="dsp-config-card"') == 1
    assert HTML.count('id="channel-zone-dsp-card"') == 1
    # Rack signal-path card in multichannel: MC chain, not the stereo pipeline.
    assert "mc_decode" in JS and "mc_matrix" in JS and "mc_patchbay" in JS
    assert "document.body?.dataset?.processingMode==='multichannel'" in JS
    # QA-OP-01: the toggle must re-render immediately (no 3s-poll staleness).
    assert "_lastPipelineArgs" in JS and "data-processing-mode" in JS
    # MC outputs: one node per declared playback device (or one legacy MC
    # endpoint); unassigned MC never falls back to the stereo playback DAC.
    assert "mc_output_" in JS and "playback_devices" in JS and "output_assignment" in JS
    assert "mc_outputs_unassigned" in JS
    # CPU selectors: Engine-stopped fallback from Studio host capabilities.
    assert "cache.capabilities?.cpu?.logical_cpus" in JS
    # GUI-05/U7: the Rack Player Home stereo preset block (preset select,
    # DSP toggle, Personalizza, modulator line, active profile) is part of
    # the stereo DSP surface: hidden in multichannel, values kept in DOM.
    assert 'class="player-home-label stereo-dsp-surface"' in HTML
    assert 'id="home-preset"' in HTML and 'id="home-active-profile"' in HTML
    assert 'id="home-mc-profile"' in HTML and "mc-home-summary" in HTML
    assert "body[data-processing-mode='multichannel'] .mc-home-summary" in CSS
    assert "body[data-processing-mode='stereo'] .mc-home-summary" in CSS
    assert "byId('home-mc-profile')" in player_home
    assert "runtime Engine non ancora applicato" in player_home
    # GUI-05/U8: Config MC = pannello leggibile (definitivo segnalato dall'utente
    # "appena abbozzato"): nota breve, stato sorgente raggruppato, note tecniche
    # collassate in <details class="mc-tech-notes"> CHIUSI, slider zona con
    # etichetta visiva Ritardo/Livello + intestazione colonne. Stessi ID/modello.
    assert 'class="mutedline mc-panel-note"' in HTML
    assert 'class="mc-scene-status"' in HTML and "Stato sorgente" in HTML
    assert "NESSUN SEGNALE · RUNTIME NON APPLICATO" in HTML
    assert HTML.count('class="mc-tech-notes"') == 2
    assert "<details class=\"mc-tech-notes\"><summary>Dettagli tecnici" in HTML
    assert "<details class=\"mc-tech-notes\"><summary>Come leggere la mappa" in HTML
    assert 'class="channel-zone channel-zone-head"' not in HTML  # head is runtime-rendered
    assert ".channel-zone{display:grid" in CSS and ".channel-zone-control{display:grid" in CSS
    mapper_js = (ROOT / "studio" / "assets" / "js" / "channel_mapper.js").read_text(encoding="utf-8")
    assert "channel-zone-control" in mapper_js and "short: 'Ritardo'" in mapper_js
    assert "short: 'Livello'" in mapper_js and "channel-zone-head" in mapper_js
    assert "Ritardo (ms)" in mapper_js and "Livello (dB)" in mapper_js
    # U8b: lo stato dichiarato resta visibile/completo e non viene inventato.
    assert 'id="scene-targets"' in HTML and 'id="scene-dolby-note"' in HTML
    assert 'id="scene-scan-note"' in HTML and 'id="scene-multichannel-light-note"' in HTML
    assert 'id="scene-scan"' in HTML and 'id="scene-baricentro"' in HTML
    # MC-GUI-01/QA-OP-01 U26 One-Touch & Go (scelta utente 14-12-2026 "troppo
    # confusionario il multicanale, voglio un modo one-touch"): UN pulsante
    # in testa a #scene-card guida tutta la sequenza dichiarata sul modello
    # esistente (layout raggiungibile entro capacita' U11 -> assegnazione
    # automatica 1:1 poi distribuita); rifiuto dichiarato + apertura
    # #mc-advanced (wizard U25 + Patchbay manuale + destinazione forzata
    # racchiusi, stessi ID/payload). In Stereo il blocco e' nascosto (U12);
    # nessun nuovo stato/storage/campo payload.
    assert HTML.count('id="mc-onetouch-go"') == 1 and 'id="mc-onetouch-state"' in HTML
    assert HTML.index('id="mc-onetouch-go"') < HTML.index('id="mc-advanced"') < HTML.index('id="mc-wizard"')
    assert 'id="mc-advanced"' in HTML and HTML.count('id="mc-advanced"') == 1
    assert "body[data-processing-mode='stereo'] #mc-onetouch" in CSS
    assert "function oneTouchGo()" in mapper_js
    assert "assignAllPatchbay, assignDistributedPatchbay, assignByFunctionPatchbay, oneTouchGo," in mapper_js
    assert "mc-onetouch-go" in mapper_js and "mc-onetouch-state" in mapper_js
    assert "One-Touch non completato" in mapper_js and "One-Touch completato" in mapper_js
    assert "runtime Engine non ancora applicato" in mapper_js
    assert "chronaura-ui-20261214-19" in HTML and "chronaura-ui-20261214-03" in HTML
    # GUI-05/U9 (MC-PATCH-01/MC-ENG-02): Patchbay MC logica->fisica in Config.
    # Griglia per-canale (nome canonico -> endpoint playback + slot HW, oppure
    # muted dichiarato); binding solo con copertura completa (fail-closed a
    # specchio di validate_mc_block); runtime dichiarato non applicato.
    assert 'id="channel-patchbay"' in HTML and 'id="channel-patchbay-grid"' in HTML
    assert 'id="channel-patchbay-state"' in HTML and "Patchbay MC" in HTML
    assert ".channel-patchbay-row{display:grid" in CSS
    assert "function renderPatchbay()" in mapper_js and "function patchbayBinding(names)" in mapper_js
    assert "function outputChannelNames()" in mapper_js
    assert "channel-patchbay-ep-" in mapper_js and "channel-patchbay-slot-" in mapper_js
    assert "'muted (dichiarato)'" in mapper_js or '"muted (dichiarato)"' in mapper_js
    assert "playback_endpoint: devices[0]" in mapper_js
    assert "playback_devices: devices" in mapper_js
    assert "output_assignment" in mapper_js
    assert "Object.assign(block, binding)" in mapper_js
    assert "patchbayBinding: patchbayBinding(outputChannelNames())" in mapper_js
    assert "body[data-processing-mode='stereo'] #channel-mapper-details" in CSS
    # GUI-05/U10: Audio Lab — Signal Path Analyzer e' solo stereo (tap L/R):
    # in multichannel la card sparisce e il polling si ferma; i VU diventano
    # un meter IN/OUT per canale logico (nomi da outputChannelNames() del
    # Channel Mapper, picchi per indice, mai inventati); in stereo la
    # griglia MC e la nota spariscono e i VU L/R storici restano.
    assert 'id="analyzer-card"' in HTML
    assert "body[data-processing-mode='multichannel'] #analyzer-card" in CSS
    assert "body[data-processing-mode='stereo'] .vu-mc-meters" in CSS
    assert "body[data-processing-mode='multichannel'] #vu-stereo-meters" in CSS
    assert 'id="vu-stereo-meters"' in HTML and 'id="vu-mc-meters"' in HTML
    # nesting: the MC grid is a SIBLING after the closed stereo grid, never

def test_mc_room_stage_dec12_click_to_inspect_contract():
    # DEC-12 (MC-GUI-01): Interactive Room + Inspector + Base/Advanced switch
    # inside the existing #scene-card. Presentation only over the existing
    # model: slope/PEQ/height/drift stay needs-verification, room hidden in Stereo (U12).
    for _id in ("mc-room", "mc-view-base", "mc-view-advanced", "mc-room-stage",
                "mc-room-state", "mc-speaker-inspector", "mc-inspector-title",
                "mc-inspector-body", "mc-advanced-studio", "mc-back-to-room",
                "mc-adv-tab-dac", "mc-adv-tab-matrix", "mc-adv-tab-xover",
                "mc-adv-tab-strips", "mc-adv-tab-agents", "mc-dac-cards",
                "mc-channel-strips", "mc-xover-curve"):
        assert len(re.findall(rf'\bid="{_id}"', HTML)) == 1, _id
    assert HTML.index('id="scene-card"') < HTML.index('id="mc-room"') < HTML.index('id="page-lab"')
    assert "Vista Base · Stanza" in HTML and "Vista Avanzata · Pro Multi-DAC" in HTML
    assert "Torna alla Stanza 3D" in HTML
    assert ">Multi-DAC &amp; Clock Sync</button>" in HTML
    assert ">Matrice &amp; Patchbay I/O</button>" in HTML
    assert ">Active Crossover &amp; Bass Mgmt</button>" in HTML
    assert ">Channel Strips</button>" in HTML
    assert ">7 Agenti &amp; Ledger</button>" in HTML
    for token in ("MC-XOVER-01", "MC-CAL-01", "MC-BUS-01", "MC-DRIFT-01", "needs-verification"):
        assert token in HTML, token
    for token in ("function renderRoomStage()", "function renderRoomInspector()",
                  "function renderAdvancedStudio()", "function setMcRoomView(advanced)",
                  "function initRoomStage()", "data-room-channel", "mc-room-unassigned",
                  "initRoomStage();",
                  "global.ChronauraMcRoom",
                  "renderRoomStage, renderRoomInspector, renderAdvancedStudio, setMcRoomView",
                  "function zoneForChannel(name) {", "zoneForChannel(name)"):
        assert token in ROOM_STAGE_JS, token
        assert token in ROOM_STAGE_JS, token
    assert "fetch(" not in ROOM_STAGE_JS
    # Freeze gate: la stanza non vive piu' nei file condivisi con la 2.0.
    for stale in ("function renderRoomStage(", "initRoomStage();"):
        assert stale not in CHANNEL_MAPPER_JS, stale
    assert "function zoneForChannel(name) {" in CHANNEL_MAPPER_JS
    assert ".mc-room-grid{" in MULTICHANNEL_CSS and "#mc-room-stage{" in MULTICHANNEL_CSS
    assert ".mc-room-grid{" not in CSS and "#mc-room-stage{" not in CSS
    assert "body[data-processing-mode='stereo'] #mc-room{display:none!important}" in MULTICHANNEL_CSS

    # inside it (inside #vu-stereo-meters it would vanish with the stereo
    # grid in multichannel — defect caught by the U10 simulator screenshot).
    assert HTML.index('id="vu-mc-meters"') > HTML.index('id="vu-right-out"')
    assert "mc-vu-note" in HTML and "Runtime Engine multicanale non ancora applicato" in HTML
    assert "function vuMcChannelNames()" in JS and "outputChannelNames?.()" in JS
    assert "function renderMcVuMeters(peakIn,peakOut)" in JS
    assert "renderMcVuMeters(peakIn,peakOut);" in JS
    assert "vu-mc-'+mcNames[i]" in JS and "vu-mc-'+name" in JS
    assert "if(document.body?.dataset?.processingMode==='multichannel')return;" in JS


def test_mc_standard_path_plain_language_contract():
    # UX Transformation / QA-OP-01 U28 (MC-GUI-01): STANDARD film/TV path is a
    # derived plain-language summary (detected -> proposed -> to save) over the
    # existing scannerPlan/setupSteps/mcStagedBlock model. No new payload
    # field, storage or endpoint; the button reuses oneTouchGo(); runtime is
    # never declared applied. MC-only surface inside #scene-card (U12 hides it
    # in Stereo), styles in multichannel.css (Freeze 2.0 intact).
    for _id in ("mc-standard", "mc-standard-detected", "mc-standard-proposed",
                "mc-standard-go", "mc-standard-hint"):
        assert len(re.findall(rf'\bid="{_id}"', HTML)) == 1, _id
    assert HTML.index('id="scene-setup-steps"') < HTML.index('id="mc-standard"') < HTML.index('id="mc-onetouch"')
    assert "Ascolto film &amp; TV · percorso semplice" in HTML
    assert "Preparala per me · automatico" in HTML
    assert ">STANDARD</span>" in HTML
    for token in ("function standardPathPlan() {", "function renderStandardPath() {",
                  "scannerPlan()", "setupSteps()", "mcStagedBlock()",
                  "nessun layout viene inventato", "nessuna riproduzione viene dichiarata attiva",
                  "Runtime Engine multicanale non ancora applicato",
                  "byId('mc-standard-go')?.addEventListener('click', () => { oneTouchGo(); renderStandardPath(); });",
                  "standardPathPlan, renderStandardPath }"):
        assert token in CHANNEL_MAPPER_JS, token
    assert CHANNEL_MAPPER_JS.count("renderStandardPath();") >= 3
    assert ".mc-standard{" in MULTICHANNEL_CSS
    assert "body[data-processing-mode='stereo'] #mc-standard{display:none!important}" in MULTICHANNEL_CSS
    assert "mc-standard" not in CSS
    assert "chronaura-ui-20261214-22" in HTML
    # No new contract surface: the mapper still does no network I/O.
    assert "fetch(" not in CHANNEL_MAPPER_JS


def test_product_identity_single_chronaura_contract():
    # Product Consolidation §3 (MC-GUI-01): the operative GUI presents ONE
    # product identity ("ChronAura") with no visible release/RC/prototype
    # labels. The technical version stays only in PACKAGE_VERSION.json (the
    # single canonical source, verified by test_unified_release_contracts) and
    # in diagnostics; it is NOT rewritten here and no new version is invented.
    # Explicit documented exceptions: historical Ledger/archive/test names
    # keep their RC references (they are history, not operative surfaces).
    _sw = (ROOT / "studio/sw.js").read_text(encoding="utf-8")
    _manifest = (ROOT / "studio/manifest.webmanifest").read_text(encoding="utf-8")
    assert "<title>ChronAura</title>" in HTML
    assert "ChronAura Studio" not in HTML
    assert "ChronAura Studio · Sandbox" not in HTML
    for banned in ("2.3.0-rc3", "RC3 ALPHA", "ChronAura 2.3", "2.3-rc3"):
        assert banned not in HTML, banned
        assert banned not in _sw, banned
    assert '"name": "ChronAura"' in _manifest
    assert '"short_name": "ChronAura"' in _manifest
    assert "ChronAura Studio" not in _manifest
    assert "const CACHE='chronaura-controls-85';" in _sw
    assert "chronaura-ui-20261210-16" in HTML and "chronaura-ui-20261210-16" in _sw
    # Canonical technical version untouched by the identity cleanup.
    import json as _json
    from pathlib import Path as _P
    _pkg = _json.loads((_P(__file__).resolve().parents[2] / "PACKAGE_VERSION.json").read_text(encoding="utf-8"))
    assert _pkg["version"] == "2.3.0-rc3" and _pkg["studio_version"] == "2.3.0-rc3"


def test_listening_intent_standard_entry_contract():
    # Product Consolidation §4 (MC-GUI-01/QA-OP-01 U29): Rack opens with a
    # plain-language listening goal. Both buttons delegate to the existing
    # setProcessingMode() (U11/U13 capacity gate + autoscan unchanged); Stereo
    # intent never touches DSP/catalog logic (Freeze 2.0), MC intent never
    # invents a layout beyond declared capacity.
    for _id in ("listening-intent", "intent-music", "intent-film", "intent-note"):
        assert len(re.findall(rf'\bid="{_id}"', HTML)) == 1, _id
    assert HTML.index('id="listening-intent"') < HTML.index('id="player-home-dsp"') if 'id="player-home-dsp"' in HTML else HTML.index('id="listening-intent"') < HTML.index('id="home-mc-profile"')
    assert "Scegli il tuo ascolto" in HTML
    assert ">Musica</button>" in HTML and ">Film e TV</button>" in HTML
    for token in ("byId('intent-music')?.addEventListener('click', () => setProcessingMode(false));",
                  "byId('intent-film')?.addEventListener('click', () => setProcessingMode(true));",
                  "intentMusic?.setAttribute('aria-pressed', String(!multi));",
                  "intentFilm?.setAttribute('aria-pressed', String(multi));"):
        assert token in PLAYER_HOME_JS, token
    assert "chronaura-ui-20261218-02" in HTML
