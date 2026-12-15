from patchbay import DEFAULT_GRAPH, SCHEMA, validate_graph, save_graph, load_graph
from virtual_audio import virtual_inventory


def test_default_graph_validates_against_simulated_endpoints():
    result = validate_graph(DEFAULT_GRAPH, virtual_inventory())
    assert result["valid"] is True
    assert result["runtime_applied"] is False
    assert result["warnings"]


def test_rejects_capture_endpoint_as_destination():
    graph = {**DEFAULT_GRAPH, "destination": {**DEFAULT_GRAPH["destination"], "endpoint_id": "sim:input:xfi-hd-optical"}}
    result = validate_graph(graph, virtual_inventory())
    assert not result["valid"]
    assert any("playback" in x for x in result["errors"])


def test_rejects_implicit_rate_conversion():
    graph = {**DEFAULT_GRAPH, "destination": {**DEFAULT_GRAPH["destination"], "sample_rate": 48000}}
    result = validate_graph(graph, virtual_inventory())
    assert not result["valid"]
    assert any("ASRC" in x for x in result["errors"])


def test_rejects_fanout_or_extra_conversion_nodes():
    graph = {**DEFAULT_GRAPH, "conversions": ["hidden-resampler"]}
    result = validate_graph(graph, virtual_inventory())
    assert not result["valid"]


def test_rejects_non_stereo_base_graph():
    graph = {**DEFAULT_GRAPH, "source": {**DEFAULT_GRAPH["source"], "channels": 8}}
    result = validate_graph(graph, virtual_inventory())
    assert not result["valid"]


def test_graph_atomic_persistence_roundtrip(tmp_path):
    path = tmp_path / "patchbay.json"
    save_graph(path, DEFAULT_GRAPH)
    assert load_graph(path) == DEFAULT_GRAPH


def test_unknown_schema_fails_closed(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('{"schema":"other"}', encoding="utf-8")
    assert load_graph(path)["schema"] == SCHEMA


def test_virtual_runtime_apply_and_stop_are_isolated(tmp_path):
    from patchbay import apply_virtual_graph, load_runtime, stop_virtual_graph
    inventory = virtual_inventory()
    validation = validate_graph(DEFAULT_GRAPH, inventory)
    path = tmp_path / "virtual-runtime.json"
    applied = apply_virtual_graph(path, DEFAULT_GRAPH, validation)
    assert applied["active"] is True
    assert applied["mode"] == "virtual-applied"
    assert applied["graph"] == DEFAULT_GRAPH
    assert load_runtime(path)["revision"] == 1
    stopped = stop_virtual_graph(path)
    assert stopped["active"] is False
    assert stopped["graph"] is None
    assert stopped["revision"] == 2
    assert load_runtime(path)["active"] is False


def test_virtual_runtime_refuses_invalid_graph(tmp_path):
    from patchbay import apply_virtual_graph, load_runtime
    path = tmp_path / "virtual-runtime.json"
    invalid = {"valid": False, "route": None}
    try:
        apply_virtual_graph(path, DEFAULT_GRAPH, invalid)
    except ValueError:
        pass
    else:
        raise AssertionError("invalid graph must fail closed")
    assert load_runtime(path)["active"] is False
