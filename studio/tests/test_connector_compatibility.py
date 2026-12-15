from connector_compatibility import check_connection, list_audio_ports


def test_optical_out_to_optical_in_is_compatible():
    result = check_connection("xfi:rear:optical-out", "e30:rear:optical-in")
    assert result["status"] == "COMPATIBLE"
    assert result["compatible"] is True


def test_rca_line_out_to_rca_line_in_is_compatible():
    result = check_connection("e30:rear:rca-out", "xfi:rear:line-in")
    assert result["compatible"] is True


def test_optical_to_coax_is_rejected():
    result = check_connection("xfi:rear:optical-out", "e30:rear:coax-in")
    assert result["status"] == "INCOMPATIBLE"
    assert not result["compatible"]


def test_analog_to_digital_is_rejected():
    result = check_connection("e30:rear:rca-out", "e30:rear:optical-in")
    assert result["status"] == "INCOMPATIBLE"


def test_wrong_direction_is_rejected():
    result = check_connection("e30:rear:optical-in", "xfi:rear:optical-out")
    assert result["status"] == "INCOMPATIBLE"


def test_unknown_port_fails_closed():
    result = check_connection("usb:host:out", "e30:rear:optical-in")
    assert result["status"] == "UNKNOWN"
    assert not result["compatible"]


def test_registry_excludes_power_and_includes_usb_data():
    data = list_audio_ports()
    ports = [port for device in data["devices"] for panel in device["panels"].values() for port in panel]
    flattened = " ".join(port["label"] for port in ports).upper()
    assert all("DC 5V" not in label.upper() for label in [p["label"] for p in ports])
    ids = {p["id"] for p in ports}
    assert {"xfi:rear:usb", "e30:rear:usb"}.issubset(ids)
    assert "OPTICAL" in flattened


def test_physical_connections_persist_and_restore_atomically(tmp_path):
    from connector_compatibility import save_connections, load_saved_connections
    path = tmp_path / "physical-patchbay.json"
    cables = [
        {"source_port_id": "xfi:rear:optical-out", "destination_port_id": "e30:rear:optical-in"},
        {"source_port_id": "e30:rear:rca-out", "destination_port_id": "xfi:rear:line-in"},
    ]
    assert save_connections(path, cables) == cables
    assert load_saved_connections(path) == cables


def test_physical_connections_reject_incompatible_and_duplicate_ports(tmp_path):
    from connector_compatibility import save_connections, load_saved_connections
    path = tmp_path / "physical-patchbay.json"
    invalid = [{"source_port_id": "xfi:rear:optical-out", "destination_port_id": "e30:rear:coax-in"}]
    try:
        save_connections(path, invalid)
    except ValueError:
        pass
    else:
        raise AssertionError("incompatible physical cable must be rejected")
    duplicate = [
        {"source_port_id": "xfi:rear:optical-out", "destination_port_id": "e30:rear:optical-in"},
        {"source_port_id": "xfi:rear:optical-out", "destination_port_id": "e30:rear:coax-in"},
    ]
    try:
        save_connections(path, duplicate)
    except ValueError:
        pass
    else:
        raise AssertionError("source port fan-out must be rejected")
    assert load_saved_connections(path) == []


def test_patchbay_frontend_uses_one_graph_for_base_and_advanced():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    js = (root / "assets/js/physical_patchbay.js").read_text(encoding="utf-8")
    html = (root / "index.html").read_text(encoding="utf-8")
    assert "syncSimpleFromGraph" in js
    assert "state.connections.forEach((c,i)=>drawCable(c,{index:i}))" in js
    assert "state.pendingConnection" in js
    assert "updatePendingFromSimple" in js
    assert 'id="physical-simple-summary"' in html
    assert "Verifica e salva collegamento" in html
    assert "Entrambe le modalità leggono e modificano lo stesso grafo salvato" in html
