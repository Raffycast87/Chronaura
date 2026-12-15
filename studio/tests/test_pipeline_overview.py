from pathlib import Path
import sys

STUDIO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDIO_ROOT))

from pipeline_overview import pipeline_catalog


def test_pcm_and_dsd_order_keep_dither_out_of_dsd():
    catalog = pipeline_catalog()

    assert catalog["orders"]["pcm_dsp"] == ["input", "ring_buffer", "eq", "fir", "asrc", "gain", "dither", "quantizer", "output"]
    assert catalog["orders"]["pcm_to_dsd"] == ["input", "ring_buffer", "eq", "fir", "asrc", "gain", "halfband", "mod", "dop", "output"]
    assert "dither" not in catalog["orders"]["pcm_to_dsd"]
    assert "quantizer" not in catalog["orders"]["pcm_to_dsd"]
    assert set(catalog["bypassed"]["pcm_to_dsd"]) >= {"dither", "quantizer"}
    assert catalog["dither_position"] == "after-gain-before-final-pcm-quantizer"
    assert catalog["dither_pcm_only"] is True
    assert catalog["noise_reduction_implemented"] is False  # runtime Engine remains off
    assert catalog["components"]["noise_reduction"] == "not-implemented"
    assert catalog["noise_reduction_sandbox_prototype"] is True
    assert catalog["components"]["dither"] == "implemented"
    assert catalog["components"]["quantizer"] == "implemented"


def test_direct_to_dsd_excludes_fir_chain_but_keeps_modulator():
    catalog = pipeline_catalog()

    assert catalog["orders"]["direct_to_dsd"] == ["input", "ring_buffer", "direct", "halfband", "mod", "dop", "output"]
    assert {"eq", "fir", "asrc", "gain", "dither", "quantizer"}.issubset(set(catalog["bypassed"]["direct_to_dsd"]))
    assert "mod" not in catalog["bypassed"]["direct_to_dsd"]
    assert "halfband" not in catalog["bypassed"]["direct_to_dsd"]


def test_direct_paths_exclude_dsp_and_pcm_stages_after_dsd():
    catalog = pipeline_catalog()

    expected_direct_orders = {
        "direct_bypass": ["input", "ring_buffer", "direct", "output"],
        "pcm_direct": ["input", "pcm_direct", "output"],
    }
    for mode, expected in expected_direct_orders.items():
        assert catalog["orders"][mode] == expected
        assert {"eq", "fir", "asrc", "gain", "dither", "quantizer", "mod"}.issubset(set(catalog["bypassed"][mode]))
    assert "pcm" not in catalog["orders"]["pcm_to_dsd"]
    assert catalog["orders"]["direct_bypass"] == ["input", "ring_buffer", "direct", "output"]


def test_pcm_direct_and_clock_compensation_are_not_claimed_as_runtime():
    catalog = pipeline_catalog()

    assert catalog["components"]["pcm_direct"] == "sandbox-only"
    assert catalog["components"]["pcm_direct_clock_compensation"] == "not-implemented"
    assert catalog["pcm_direct_runtime"] is False
    assert catalog["clock_compensation_runtime"] is False


def test_overview_renders_catalog_profiles_and_refreshes_for_staged_changes():
    ui = (STUDIO_ROOT / "assets" / "js" / "studio.js").read_text(encoding="utf-8")
    render_config = ui.split("function renderConfig(c){", 1)[1].split("\nfunction endpointOptions", 1)[0]
    dirty_update = ui.split("function markDspDirty(){", 1)[1].split("\n", 1)[0]

    assert "profileName(kind,id)" in ui
    assert "profileState(" in ui
    assert "cache.profiles?.pipeline" in ui
    assert "renderOverview();" in render_config
    assert "renderOverview();" in dirty_update
    assert "Anteprima locale non salvata" in ui
    assert "Sandbox · profili e formati simulati" in ui


def test_dsp_ui_distinguishes_dither_from_noise_reduction_and_exposes_auto_headroom():
    html = (STUDIO_ROOT / "index.html").read_text(encoding="utf-8")
    js = (STUDIO_ROOT / "assets" / "js" / "studio.js").read_text(encoding="utf-8")
    assert 'id="dither-select"' in html and 'value="tpdf_ns2"' in html
    assert 'id="eq-auto-select"' in html and 'id="live-eq-auto"' in html
    assert "Dither del quantizzatore PCM" in html
    assert "Noise Reduction indipendente" in html
    assert "Prototipo MMSE log · Sandbox offline, runtime non integrato" in js
    assert "NR TPDF" not in html + js


def test_advisor_presents_dsd256_geometry_gate():
    ui = (STUDIO_ROOT / "assets" / "js" / "studio.js").read_text(encoding="utf-8")
    assert "a.dsd_fir_geometry||s.dsd_fir_geometry" in ui
    assert "DSD256 · geometria FIR" in ui
    assert "352800/705600 Hz" in ui
