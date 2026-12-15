"""Static contracts for the GUI-03 HUD helper (blocco/avviso/info globale).

Pattern identico a test_workspace_navigation_contract.py: verifica markup,
modulo hud.js, CSS e agganci additivi in studio.js/physical_patchbay.js.
Nessun endpoint nuovo: l'HUD consuma solo Safety/simulation/health gia' esposti.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HTML = (ROOT / "studio/index.html").read_text(encoding="utf-8")
JS = (ROOT / "studio/assets/js/studio.js").read_text(encoding="utf-8")
PATCHBAY_JS = (ROOT / "studio/assets/js/physical_patchbay.js").read_text(encoding="utf-8")
HUD_JS = (ROOT / "studio/assets/js/hud.js").read_text(encoding="utf-8")
SERVER = (ROOT / "studio/server.py").read_text(encoding="utf-8")
CSS = (ROOT / "studio/assets/css/studio.css").read_text(encoding="utf-8")
SW = (ROOT / "studio/sw.js").read_text(encoding="utf-8-sig")


def test_hud_markup_is_global_and_single():
    assert len(re.findall(r'\bid="hud-region"', HTML)) == 1
    assert len(re.findall(r'\bid="hud-bell"', HTML)) == 1
    assert len(re.findall(r'\bid="hud-count"', HTML)) == 1
    assert HTML.index("</header>") < HTML.index('id="hud-region"') < HTML.index('id="page-overview"')
    assert 'aria-controls="hud-region"' in HTML
    assert len(re.findall(r"hud\.js\?v=([A-Za-z0-9_.%-]+)", HTML)) == 1
    hud_ver = re.search(r"hud\.js\?v=([A-Za-z0-9_.%-]+)", HTML).group(1)
    assert f"hud.js?v={hud_ver}" in SW
    # Server static whitelist must serve the module (live 404 found in QA).
    assert '"/assets/js/hud.js": ("assets/js/hud.js"' in SERVER


def test_hud_module_fail_closed_severities_and_history():
    assert "globalThis.ChronauraHud" in HUD_JS
    for token in (
        "notify: notify", "setPersistent: setPersistent", "clear: clear",
        "syncSafety", "syncSimulation", "syncApiReachable", "syncPartial",
        "renderChecklist", "worstSeverity",
        "severity !== 'block'", "dismissable",
        "role', card.severity === 'block' ? 'alert' : 'status'",
        "chronaura-hud-change", "chronaura-hud-retry",
        "unhandledrejection", "hud-demo",
    ):
        assert token in HUD_JS, token
    # Blocker cards are NOT dismissable: close button only when dismissable.
    assert "if (card.dismissable) {" in HUD_JS
    assert "dismissable: severity !== 'block'" in HUD_JS
    # No new backend surface invented by the HUD.
    assert "/api/v1/hud" not in HTML + JS + HUD_JS + PATCHBAY_JS
    assert "fetch(" not in HUD_JS


def test_hud_css_severity_rules_present():
    for token in (".hud-region{", ".hud-card{", ".hud-block{", ".hud-warn{",
                  ".hud-info{", "#hud-bell[data-severity=block]",
                  "#hud-bell[data-severity=warn]", ".home-next-steps{"):
        assert token in CSS, token


def test_hud_wired_into_existing_api_and_refresh_paths():
    # Additive hooks only: the original throw contracts stay untouched.
    assert "hudNotify('block','api-error-'+path,'Operazione rifiutata'" in JS
    assert "window.ChronauraHud?.syncSafety(s,simulationInfo.enabled===true);cache.safety=s;hudChecklist();" in JS
    # GUI-03 opzione 3: in Sandbox i blocker Safety sono INFO (backend invariato).
    assert "function syncSafety(input, simulation)" in HUD_JS
    # GUI-03 rifinitura 1+2: testi semplici e promemoria unico compatto in Sandbox.
    assert "safety-sandbox-note" in HUD_JS
    assert "Prova virtuale: il motore reale è fermo (di proposito)" in HUD_JS
    assert "🎮 Prova virtuale attiva (Sandbox)" in HUD_JS
    # GUI-03 rifinitura 3+4: checklist guidata e badge Sandbox nel Rack.
    assert "👉 Ora fai questo:" in HUD_JS
    assert "home-sandbox-badge" in HUD_JS
    assert "window.ChronauraHud?.syncSimulation(enabled);hudChecklist();" in JS
    assert "window.ChronauraHud?.syncApiReachable(false,e.message)" in JS
    assert "window.ChronauraHud?.syncApiReachable(true)" in JS
    assert "window.ChronauraHud?.syncPartial(failures);hudChecklist();" in JS
    assert "window.addEventListener('chronaura-hud-retry',()=>{refresh();});" in JS
    assert 'globalThis.ChronauraHud?.setPersistent("api-error-" + path' in PATCHBAY_JS


def test_hud_checklist_reuses_existing_state_without_new_controls():
    for control_id in ("home-next-steps", "home-next-steps-list", "home-next-steps-hint",
                       "home-sandbox-badge"):
        assert len(re.findall(rf'\bid="{control_id}"', HTML)) == 1
    # Checklist lives inside the existing Rack player-home block.
    assert HTML.index('id="player-home"') < HTML.index('id="home-next-steps"') < HTML.index('id="page-dsp"')
    for token in ("Server Studio raggiungibile", "Safety: avvio consentito", "Engine collegato"):
        assert token in HTML
    # No duplicated canonical controls were introduced by HUD/checklist.
    for canonical_id in ("path-mode", "live-gain", "engine-start-top", "engine-stop-top"):
        assert len(re.findall(rf'\bid="{canonical_id}"', HTML)) == 1, canonical_id
