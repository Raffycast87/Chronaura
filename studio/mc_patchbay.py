"""Virtual Patchbay multicanale (MC-PATCH-01), ramo additivo.

Stereo PATCH-01 intoccato; questo schema vive solo nel payload ``mc``:
schema chronaura-patchbay-mc/1, source {endpoint_id, kind
BITSTREAM_CONTAINER|PCM_DIRECT, channels, sample_rate, sample_format},
dsp {block chronaura-mc-dsp, enabled}, destination {channels,
sample_rate, sample_format, channel_names[], assignment
{name:{endpoint_id,slot}}, muted[]}, conversions [].

Fail-closed (dottrina Guardian pre-STOP): conteggi canali dal blocco
mc validato (mai inventati); contenitore S/PDIF sempre 2ch (geometria
decodificata = misura, MC-FEED-01); ogni canale logico assegnato a
esattamente uno slot fisico o dichiarato muted; duplicati/slot fuori
capacita'/formato-rate non dichiarati = errori. MC-ENG-02: split su piu'
endpoint playback consentito SOLO con `destination.sync` dichiarato
(same_clock/asrc_follower): device[0] e' master clock, gli altri sono
follower ASRC; senza sync dichiarato lo split resta errore fail-closed.
"""
from __future__ import annotations
from typing import Any

SCHEMA = "chronaura-patchbay-mc/1"
SOURCE_KINDS = ("BITSTREAM_CONTAINER", "PCM_DIRECT")


def _endpoint_index(inventory):
    result = {}
    for card in inventory.get("cards", []):
        for ep in card.get("endpoints", []):
            result[str(ep.get("id"))] = {**ep, "card": card}
    return result


def _valid_int(v, lo, hi) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi


def validate_mc_graph(graph, inventory, mc_norm) -> dict:
    """Valida grafo MC contro inventario + blocco mc normalized."""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(graph, dict) or graph.get("schema") != SCHEMA:
        return {"valid": False, "errors": ["schema Patchbay MC non valido"],
                "warnings": [], "route": None}
    source = graph.get("source"); dsp = graph.get("dsp"); dest = graph.get("destination")
    if not all(isinstance(x, dict) for x in (source, dsp, dest)):
        return {"valid": False, "errors": ["source, dsp e destination devono essere oggetti"],
                "warnings": [], "route": None}
    if dsp.get("block") != "chronaura-mc-dsp" or dsp.get("enabled") is not True:
        errors.append("il percorso MC richiede un solo blocco chronaura-mc-dsp abilitato")
    if graph.get("conversions") != []:
        errors.append("conversione non dichiarata nel grafo MC: esplicitare o rimuovere")
    if source.get("kind") not in SOURCE_KINDS:
        errors.append(f"source.kind non ammesso: {source.get('kind')!r}")
    src_ch = int(mc_norm.get("channels") or 0)
    if mc_norm.get("topology") == "matrix" and mc_norm.get("output_channels"):
        dst_ch = int(mc_norm["output_channels"])
    elif mc_norm.get("topology") == "downmix_stereo":
        dst_ch = 2
    else:
        dst_ch = src_ch
    if source.get("kind") == "BITSTREAM_CONTAINER" and source.get("channels") != 2:
        errors.append("sorgente BITSTREAM_CONTAINER: contenitore S/PDIF sempre 2ch; "
                      "geometria decodificata decisa dalla misura (MC-FEED-01)")
    if source.get("channels") not in (2, src_ch):
        errors.append("source.channels incoerente col blocco mc validato")
    if dest.get("channels") != dst_ch:
        errors.append(f"destination.channels={dest.get('channels')} incoerente "
                      f"con mc validato (attesi {dst_ch})")
    for label, node in (("sorgente", source), ("destinazione", dest)):
        if not _valid_int(node.get("sample_rate"), 8000, 192000):
            errors.append(f"{label}: sample_rate fuori intervallo 8000..192000")
    if source.get("sample_rate") != dest.get("sample_rate"):
        errors.append("clock sorgente/destinazione differenti: ASRC non "
                      "rappresentato nel grafo MC (MC-FEED-01)")
    _validate_assignment(dest, dst_ch, inventory, errors)
    if inventory.get("simulation"):
        warnings.append("validazione su endpoint simulati: nessun device reale aperto")
    result = {"valid": not errors, "errors": errors, "warnings": warnings,
              "route": {"source": source, "dsp": dsp, "destination": dest}
              if not errors else None,
              "runtime_applied": False, "engine_graph_swap": "not_implemented"}
    if not errors:
        # MC-ENG-02: piano per-device derivato dal grafo validato (mai
        # inventato). Master = device del canale logico 0; gli altri sono
        # follower ASRC (o same_clock se dichiarato). Il grafo resta
        # runtime_applied=False finche' il feeder/engine non e' cablato.
        plan, plan_errors = _device_plan(dest, inventory)
        if plan_errors:
            result["valid"] = False
            result["errors"] = errors + plan_errors
            result["route"] = None
        else:
            result["device_plan"] = plan
            result["clock_plan"] = {
                "master_endpoint": plan[0]["endpoint_id"] if plan else None,
                "mode": dest.get("sync") or "single_clock",
                "followers": [p["endpoint_id"] for p in plan[1:]],
                "fault_policy": "isolated-silence-realign",
            }
    return result


def _device_plan(dest, inventory) -> tuple[list, list]:
    """Per-device channel counts from the validated assignment (MC-ENG-02)."""
    endpoints = _endpoint_index(inventory)
    assignment = dest.get("assignment") or {}
    order: list[str] = []
    channels_of: dict[str, list[int]] = {}
    for name, entry in assignment.items():
        ep_id = str(entry.get("endpoint_id"))
        if ep_id not in channels_of:
            channels_of[ep_id] = []
            order.append(ep_id)
        channels_of[ep_id].append(int(entry.get("slot")))
    plan, errors = [], []
    for ep_id in order:
        ep = endpoints.get(ep_id) or {}
        cap = ep.get("channels") or ep.get("max_channels")
        count = max(channels_of[ep_id]) + 1 if channels_of[ep_id] else 0
        if isinstance(cap, int) and count > cap:
            errors.append(f"device plan {ep_id}: {count} canali oltre capacita {cap}")
            continue
        plan.append({"endpoint_id": ep_id, "channels": count,
                     "slots": sorted(channels_of[ep_id])})
    return plan, errors


def _validate_assignment(dest, dst_ch, inventory, errors) -> None:
    """Copertura logica->fisica: ogni canale assegnato o muted."""
    assignment = dest.get("assignment")
    if not isinstance(assignment, dict):
        errors.append("destination.assignment mancante: ogni canale logico "
                      "deve essere assegnato a {endpoint_id, slot} o muted")
        return
    names = dest.get("channel_names")
    if not isinstance(names, list) or len(names) != dst_ch:
        errors.append("destination.channel_names deve elencare i dst_ch canali logici")
        return
    muted = dest.get("muted") or []
    if not isinstance(muted, list):
        errors.append("destination.muted deve essere una lista di nomi canale")
        muted = []
    endpoints = _endpoint_index(inventory)
    used: set[tuple[str, int]] = set()
    playback_ids: set[str] = set()
    for name in names:
        entry = assignment.get(name)
        if entry is None:
            if name in muted:
                continue
            errors.append(f"canale {name}: non assegnato e non muted (fail-closed)")
            continue
        if not isinstance(entry, dict):
            errors.append(f"assegnazione {name}: deve essere oggetto {{endpoint_id, slot}}")
            continue
        ep_id, slot = str(entry.get("endpoint_id")), entry.get("slot")
        if not _valid_int(slot, 0, 63):
            errors.append(f"assegnazione {name}: slot non valido")
            continue
        if (ep_id, slot) in used:
            errors.append(f"slot duplicato {ep_id}@{slot} ({name})")
        used.add((ep_id, slot))
        playback_ids.add(ep_id)
        ep = endpoints.get(ep_id)
        if ep is None:
            errors.append(f"assegnazione {name}: endpoint {ep_id} assente dall'inventario")
            continue
        if "playback" not in ep.get("directions", []):
            errors.append(f"assegnazione {name}: {ep_id} non supporta playback")
        cap = ep.get("channels") or ep.get("max_channels")
        if isinstance(cap, int) and slot >= cap:
            errors.append(f"assegnazione {name}: slot {slot} oltre capacita {cap} di {ep_id}")
        if dest.get("sample_format") not in (ep.get("sample_formats") or [dest.get("sample_format")]):
            errors.append(f"assegnazione {name}: formato non dichiarato dall'endpoint")
        if dest.get("sample_rate") not in (ep.get("sample_rates") or [dest.get("sample_rate")]):
            errors.append(f"assegnazione {name}: sample rate non dichiarato dall'endpoint")
    if len(playback_ids) > 1:
        # MC-ENG-02: split multi-device ammesso solo con strategia di
        # sincronismo dichiarata. same_clock = word-clock/clock esterno
        # condiviso (evidenza dell'operatore); asrc_follower = master
        # (primo endpoint assegnato) + follower ASRC con fault isolato.
        # Senza dichiarazione esplicita resta fail-closed pre-STOP.
        sync = dest.get("sync")
        if sync not in ("same_clock", "asrc_follower"):
            errors.append("split multi-device MC-ENG-02: destination.sync "
                          "non dichiarato (ammessi: same_clock, "
                          "asrc_follower); mai presunto dal nome device")


__all__ = ["SCHEMA", "SOURCE_KINDS", "validate_mc_graph"]
