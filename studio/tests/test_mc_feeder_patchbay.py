"""MC-FEED-01 + MC-PATCH-01 offline contracts (no HW, no ffmpeg)."""
import struct, sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from codec_decode_worker import DecodeRing
from mc_feeder import (ASRC_RATIO_MAX, ASRC_RATIO_MIN, AsrcPiController,
                       McFeeder, channel_mask, compact_order)
from mc_patchbay import SCHEMA, validate_mc_graph
from multichannel import render_mc_config_line, validate_mc_block

GEO51 = {"codec": "ac3", "channels": 6, "sample_rate": 48000,
         "channel_names": ("FL", "FR", "C", "LFE", "SL", "SR")}


def _pcm(frames, channels, value=0.25):
    return struct.pack(f"<{frames * channels}f",
                       *([value] * frames * channels))


def test_mask_and_compact_order():
    assert channel_mask(("FL", "FR", "C", "LFE", "SL", "SR")) == \
        (1 << 0) | (1 << 1) | (1 << 2) | (1 << 3) | (1 << 6) | (1 << 7)
    assert compact_order(("SR", "FL", "C")) == (0, 2, 7)
    with pytest.raises(ValueError):
        channel_mask(("BOGUS",))


def test_feeder_blocks_generation_and_underrun():
    f = McFeeder(block_frames=4)
    assert f.next_block() is None
    assert f.push_decoded(_pcm(8, 6), GEO51)
    b = f.next_block()
    assert not b.underrun and b.frames == 4 and b.header.generation_id == 1
    assert b.header.channel_count == 6
    b2 = f.next_block()
    assert not b2.underrun and b2.header.generation_id == 1
    u = f.next_block()
    assert u.underrun and u.pcm_f32le == bytes(len(u.pcm_f32le))
    assert u.header.channel_mask == b.header.channel_mask
    assert f.underrun_blocks == 1


def test_feeder_geometry_change_bumps_generation():
    f = McFeeder(block_frames=2)
    f.push_decoded(_pcm(2, 6), GEO51)
    geo2 = dict(GEO51, channels=2, channel_names=("FL", "FR"))
    f.push_decoded(_pcm(2, 2), geo2)
    assert f.geometry_changes == 2
    b = f.next_block()
    assert b.header.generation_id == 2 and b.header.channel_count == 2


def test_feeder_rejects_misaligned_and_overflow_failclosed():
    f = McFeeder(block_frames=4)
    with pytest.raises(ValueError):
        f.push_decoded(b"\x00\x00", GEO51)
    small = McFeeder(ring=DecodeRing(capacity_bytes=64), block_frames=4)
    assert not small.push_decoded(_pcm(16, 6), GEO51)
    assert small.next_block() is None


def test_asrc_pi_bounded_and_slew_limited():
    pi = AsrcPiController()
    assert pi.update(0.5) == 1.0
    r = 1.0
    for _ in range(4000):
        r = pi.update(1.0)
    assert ASRC_RATIO_MIN <= r <= ASRC_RATIO_MAX and r > 1.0
    pi.reset()
    assert pi.ratio == 1.0
    for _ in range(4000):
        r = pi.update(0.0)
    assert r < 1.0 and r >= ASRC_RATIO_MIN


def _mc_norm():
    norm, err = validate_mc_block({
        "channels": 6, "layout": "2.2", "topology": "matrix",
        "output_channels": 4,
        "matrix_high": [[1, 0, 0, 0, 0, 0], [0, 1, 0, 0, 0, 0],
                        [0, 0, 0, 1, 0, 0], [0, 0, 0, 1, 0, 0]],
        "matrix_low": [[0] * 6 for _ in range(4)],
        "playback_endpoint": "hw:CARD=MCDEV,DEV=0",
        "output_assignment": {0: 0, 1: 1, 2: 2, 3: 3},
    })
    assert err is None, err
    return norm


def _inventory():
    return {"cards": [{"id": 1, "endpoints": [
        {"id": "hw:CARD=MCDEV,DEV=0", "directions": ["playback"],
         "channels": 4, "sample_rates": [48000], "sample_formats": ["S32_LE"]},
        {"id": "hw:CARD=SB,DEV=1", "directions": ["capture"],
         "channels": 2, "sample_rates": [48000], "sample_formats": ["S16_LE"]},
    ]}]}


def _graph():
    return {"schema": SCHEMA,
            "source": {"endpoint_id": "hw:CARD=SB,DEV=1",
                       "kind": "BITSTREAM_CONTAINER", "channels": 2,
                       "sample_rate": 48000, "sample_format": "S16_LE"},
            "dsp": {"block": "chronaura-mc-dsp", "enabled": True},
            "destination": {"channels": 4, "sample_rate": 48000,
                            "sample_format": "S32_LE",
                            "channel_names": ["FL", "FR", "LFE1", "LFE2"],
                            "assignment": {
                                "FL": {"endpoint_id": "hw:CARD=MCDEV,DEV=0", "slot": 0},
                                "FR": {"endpoint_id": "hw:CARD=MCDEV,DEV=0", "slot": 1},
                                "LFE1": {"endpoint_id": "hw:CARD=MCDEV,DEV=0", "slot": 2},
                                "LFE2": {"endpoint_id": "hw:CARD=MCDEV,DEV=0", "slot": 3}},
                            "muted": []},
            "conversions": []}


def test_mc_graph_valid_and_route():
    res = validate_mc_graph(_graph(), _inventory(), _mc_norm())
    assert res["valid"], res["errors"]
    assert res["route"] is not None and res["runtime_applied"] is False


def test_mc_graph_bitstream_container_must_be_2ch():
    g = _graph(); g["source"]["channels"] = 6
    res = validate_mc_graph(g, _inventory(), _mc_norm())
    assert not res["valid"]
    assert any("BITSTREAM_CONTAINER" in e for e in res["errors"])


def test_mc_graph_unassigned_and_duplicate_slot_blocked():
    g = _graph(); del g["destination"]["assignment"]["LFE2"]
    res = validate_mc_graph(g, _inventory(), _mc_norm())
    assert not res["valid"] and any("LFE2" in e for e in res["errors"])
    g = _graph()
    g["destination"]["assignment"]["LFE2"] = {
        "endpoint_id": "hw:CARD=MCDEV,DEV=0", "slot": 0}
    res = validate_mc_graph(g, _inventory(), _mc_norm())
    assert not res["valid"] and any("duplicato" in e for e in res["errors"])
    g = _graph()
    del g["destination"]["assignment"]["LFE2"]
    g["destination"]["muted"] = ["LFE2"]
    res = validate_mc_graph(g, _inventory(), _mc_norm())
    assert res["valid"], res["errors"]


def test_mc_block_assignment_pairing_and_render():
    norm = _mc_norm()
    line = render_mc_config_line(norm)
    assert "playback_endpoint=hw:CARD=MCDEV,DEV=0" in line
    assert "oa0=0" in line and "oa3=3" in line
    bad, err = validate_mc_block({
        "channels": 6, "topology": "identity",
        "playback_endpoint": "hw:CARD=MCDEV,DEV=0"})
    assert bad is None and "insieme" in err
    bad, err = validate_mc_block({
        "channels": 6, "topology": "identity",
        "playback_endpoint": "hw:CARD=MCDEV,DEV=0",
        "output_assignment": {0: 1, 1: 1}})
    assert bad is None and "duplicati" in err


def test_stereo_block_unchanged_by_patch_keys():
    norm, err = validate_mc_block({"channels": 6, "topology": "identity"})
    assert err is None
    assert norm["playback_endpoint"] is None
    assert "oa" not in render_mc_config_line(norm)


# --- MC-ENG-02: multi-device follower sync ---------------------------------

DEV_A = "hw:CARD=MCDEV,DEV=0"
DEV_B = "hw:CARD=OTHER,DEV=0"


def _mc_norm_multi():
    norm, err = validate_mc_block({
        "channels": 6, "layout": "2.2", "topology": "matrix",
        "output_channels": 4,
        "matrix_high": [[1, 0, 0, 0, 0, 0], [0, 1, 0, 0, 0, 0],
                        [0, 0, 0, 1, 0, 0], [0, 0, 0, 1, 0, 0]],
        "matrix_low": [[0] * 6 for _ in range(4)],
        "playback_devices": [DEV_A, DEV_B],
        "output_assignment": {
            0: {"endpoint": DEV_A, "slot": 0},
            1: {"endpoint": DEV_A, "slot": 1},
            2: {"endpoint": DEV_B, "slot": 0},
            3: {"endpoint": DEV_B, "slot": 1},
        },
    })
    assert err is None, err
    return norm


def _inventory_dual():
    return {"cards": [
        {"id": 1, "endpoints": [
            {"id": DEV_A, "directions": ["playback"], "channels": 2,
             "sample_rates": [48000], "sample_formats": ["S32_LE"]}]},
        {"id": 2, "endpoints": [
            {"id": DEV_B, "directions": ["playback"], "channels": 2,
             "sample_rates": [48000], "sample_formats": ["S32_LE"]},
            {"id": "hw:CARD=SB,DEV=1", "directions": ["capture"],
             "channels": 2, "sample_rates": [48000],
             "sample_formats": ["S16_LE"]}]},
    ]}


def _graph_dual(sync=None):
    dest = {"channels": 4, "sample_rate": 48000, "sample_format": "S32_LE",
            "channel_names": ["FL", "FR", "LFE1", "LFE2"],
            "assignment": {
                "FL": {"endpoint_id": DEV_A, "slot": 0},
                "FR": {"endpoint_id": DEV_A, "slot": 1},
                "LFE1": {"endpoint_id": DEV_B, "slot": 0},
                "LFE2": {"endpoint_id": DEV_B, "slot": 1}},
            "muted": []}
    if sync is not None:
        dest["sync"] = sync
    return {"schema": SCHEMA,
            "source": {"endpoint_id": "hw:CARD=SB,DEV=1",
                       "kind": "BITSTREAM_CONTAINER", "channels": 2,
                       "sample_rate": 48000, "sample_format": "S16_LE"},
            "dsp": {"block": "chronaura-mc-dsp", "enabled": True},
            "destination": dest, "conversions": []}


def test_mc_eng02_multi_block_render_and_guardian():
    norm = _mc_norm_multi()
    line = render_mc_config_line(norm)
    assert f"playback_devices={DEV_A}|{DEV_B}" in line
    assert "oa0=0.0" in line and "oa2=1.0" in line and "oa3=1.1" in line
    assert "playback_endpoint=" not in line
    from multichannel import mc_required_playback_format
    fmt = mc_required_playback_format(norm, 48000)
    assert fmt["channels_by_device"] == [2, 2]
    assert fmt["kind"] == "mc-pcm-multi"


def test_mc_eng02_both_binding_forms_rejected():
    bad, err = validate_mc_block({
        "channels": 6, "topology": "identity",
        "playback_endpoint": DEV_A, "playback_devices": [DEV_A, DEV_B],
        "output_assignment": {0: 0}})
    assert bad is None and "alternativi" in err


def test_mc_eng02_dual_slot_collision_rejected():
    bad, err = validate_mc_block({
        "channels": 6, "layout": "2.2", "topology": "matrix",
        "output_channels": 4,
        "matrix_high": [[1, 0, 0, 0, 0, 0]] * 4,
        "matrix_low": [[0] * 6 for _ in range(4)],
        "playback_devices": [DEV_A, DEV_B],
        "output_assignment": {
            0: {"endpoint": DEV_B, "slot": 1},
            1: {"endpoint": DEV_B, "slot": 1}}})
    assert bad is None and "duplicati" in err


def test_mc_eng02_patchbay_split_requires_declared_sync():
    res = validate_mc_graph(_graph_dual(), _inventory_dual(), _mc_norm_multi())
    assert not res["valid"]
    assert any("sync" in e for e in res["errors"])


def test_mc_eng02_patchbay_split_asrc_follower_plan():
    res = validate_mc_graph(_graph_dual("asrc_follower"),
                            _inventory_dual(), _mc_norm_multi())
    assert res["valid"], res["errors"]
    assert res["device_plan"] == [
        {"endpoint_id": DEV_A, "channels": 2, "slots": [0, 1]},
        {"endpoint_id": DEV_B, "channels": 2, "slots": [0, 1]}]
    assert res["clock_plan"]["master_endpoint"] == DEV_A
    assert res["clock_plan"]["followers"] == [DEV_B]
    assert res["clock_plan"]["fault_policy"] == "isolated-silence-realign"
    assert res["runtime_applied"] is False  # never faked applied


def test_mc_eng02_patchbay_single_device_unchanged():
    res = validate_mc_graph(_graph(), _inventory(), _mc_norm())
    assert res["valid"], res["errors"]
    assert res["clock_plan"]["mode"] == "single_clock"
    assert res["clock_plan"]["followers"] == []

