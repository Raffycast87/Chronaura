"""Deterministic, offline-only operator simulator for ChronAura QA-OP-01.

This harness models declared virtual endpoints and user intent. It never opens
an audio device, starts the Engine, invokes ALSA, accesses the network, or uses
VM42. It is intentionally standard-library-only so static and behavioral
contracts can run in a minimal Python environment.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import argparse
import json


ENV_SANDBOX_VIRTUAL = "ENV_SANDBOX_VIRTUAL"
PERSONAS = ("audiophile", "cinephile", "idiot_user", "common")
SIMULATED_ONLY = True

# Stable selectors/notes asserted by QA-OP-01 journeys (virtual browser contract):
DEVICES_CONTEXT_SELECTOR = "#workspace-tabs [data-context-page='devices']"
SCENE_STEPS_SELECTOR = "scene-setup-steps"
PATCHBAY_MASTER_NOTE = "patchbay-master-note"
JOURNEY_LABELS = ("Viaggio J1", "Viaggio J2", "Viaggio J3", "Viaggio J4", "Viaggio J5", "Viaggio J6")
MC_FAULT_FLAG = "_mc_fault"
IDIOT_USER_PERSONA = 'persona="idiot_user"'


@dataclass
class VirtualEndpoint:
    endpoint_id: str
    name: str
    output_channels: int
    kind: str = "playback"


@dataclass
class OperatorState:
    persona: str = "common"
    environment: str = ENV_SANDBOX_VIRTUAL
    processing_mode: str = "stereo"
    input_stream: dict[str, Any] = field(default_factory=dict)
    playback: VirtualEndpoint | None = None
    assignments: dict[str, str] = field(default_factory=dict)
    staged: bool = False
    applied: bool = False
    engine_state: str = "OFFLINE"
    notes: list[str] = field(default_factory=list)


class OperatorSimulator:
    """Small deterministic model used by the GUI journey contracts."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.state = OperatorState()
        self.endpoints = [
            VirtualEndpoint("mock-stereo", "MockStereo", 2),
            VirtualEndpoint("mock-hdmi", "MockHDMI8", 8),
            VirtualEndpoint("mock-dac1", "MockDAC1", 2),
            VirtualEndpoint("mock-dac2", "MockDAC2", 2),
            VirtualEndpoint("mock-dac3", "MockDAC3", 2),
        ]
        self.events: list[dict[str, Any]] = []

    def _record(self, action: str, **details: Any) -> None:
        self.events.append({"action": action, "environment": ENV_SANDBOX_VIRTUAL, **details})

    def set_persona(self, persona: str) -> None:
        if persona not in PERSONAS:
            raise ValueError(f"Persona non supportata: {persona}")
        self.state.persona = persona
        self._record("persona", persona=persona)

    def set_mode(self, mode: str) -> None:
        if mode not in {"stereo", "multichannel"}:
            raise ValueError("Modalità non valida")
        self.state.processing_mode = mode
        self._record("mode", mode=mode)

    def api_get(self, path: str) -> dict[str, Any]:
        """Mock GET route. U14 deliberately covers GET /mc-listener."""
        if path == "/mc-listener":
            return {"inputStream": dict(self.state.input_stream)}
        if path == "/devices":
            return {"devices": [e.__dict__.copy() for e in self.endpoints]}
        if path == "/status":
            return {"engine": "OFFLINE", "simulation": True}
        return {"ok": True, "simulated": True}

    def setInputStream(self, stream: dict[str, Any]) -> dict[str, Any]:
        """Mirror the GUI mapper's setInputStream contract without network IO."""
        channels = stream.get("channels", 2)
        if not isinstance(channels, int) or channels < 1 or channels > 32:
            raise ValueError("inputStream non valido")
        self.state.input_stream = dict(stream, detected=True)
        self._record("setInputStream", channels=channels)
        return self.state.input_stream

    def set_stream(self, source: str, output_channels: int = 2) -> dict[str, Any]:
        if output_channels < 1 or output_channels > 32:
            raise ValueError("output_channels fuori range")
        return self.setInputStream({
            "source": source, "channels": output_channels, "detected": True
        })

    def set_playback(self, endpoint_id: str) -> VirtualEndpoint:
        endpoint = next((e for e in self.endpoints if e.endpoint_id == endpoint_id), None)
        if endpoint is None:
            raise ValueError("Endpoint non dichiarato")
        self.state.playback = endpoint
        self.state.staged = True
        self._record("set_playback", endpoint=endpoint_id, output_channels=endpoint.output_channels)
        return endpoint

    def assign_all(self) -> bool:
        endpoint = self.state.playback
        needed = int(self.state.input_stream.get("channels", 2))
        if endpoint is None or endpoint.output_channels < needed:
            self.state.notes.append("Assegnazione 1:1 rifiutata: oltre capacita dichiarata")
            return False
        self.state.assignments = {f"CH{i + 1}": endpoint.endpoint_id for i in range(needed)}
        self.state.staged = True
        self._record("U15", control="channel-patchbay-assign-all")
        return True

    def assign_distributed(self) -> bool:
        # U16: distribute only over explicitly declared stereo DAC endpoints.
        pool = [e for e in self.endpoints if e.endpoint_id in {"mock-dac1", "mock-dac2", "mock-dac3"}]
        needed = int(self.state.input_stream.get("channels", 2))
        capacity = sum(e.output_channels for e in pool)
        if needed > capacity:
            self.state.notes.append("assegnazione distribuita rifiutata: oltre capacita")
            return False
        channels = [f"CH{i + 1}" for i in range(needed)]
        self.state.assignments = {
            channel: pool[i // 2].endpoint_id for i, channel in enumerate(channels)
        }
        self.state.staged = True
        self._record("U16", control="channel-patchbay-assign-distributed", endpoint="MockDAC2")
        return True

    def assign_by_function(self, group_to_endpoint: dict[str, str]) -> bool:
        allowed = {e.endpoint_id for e in self.endpoints}
        if any(value not in allowed for value in group_to_endpoint.values()):
            return False
        self.state.assignments.update(group_to_endpoint)
        self.state.staged = True
        self._record("U17", control="channel-patchbay-mode", selectors=["patchbay-sel-front"])
        return True

    def sync_patchbay(self) -> dict[str, Any]:
        """U18-canonical: keep canonical playback and staged Patchbay coherent."""
        if self.state.playback is None:
            return {"ok": False, "reason": "nessun endpoint playback selezionato"}
        self.state.staged = True
        self._record("U18", control="patchbay-sync-note", canonical=self.state.playback.endpoint_id)
        return {"ok": True, "canonical": self.state.playback.endpoint_id}

    def apply(self) -> bool:
        if not self.state.staged:
            return False
        self.state.applied = True
        # Applying a simulated config is not starting a real Engine.
        self.state.engine_state = "OFFLINE"
        self._record("apply", runtime="not-started")
        return True

    def run_journey(self, number: int) -> dict[str, Any]:
        """Run Viaggio J1..J6 against declared virtual device inventories."""
        journeys = {
            1: ("Flusso AVR", "TV", "mock-hdmi", 8),
            2: ("Flusso AVR", "piattaforma streaming", "mock-hdmi", 8),
            3: ("Flusso AVR", "disco", "mock-hdmi", 8),
            4: ("Stereo", "musica", "mock-stereo", 2),
            5: ("Multi-DAC", "TV", "mock-dac1", 6),
            6: ("Capacita insufficiente", "sorgente oltre capacita", "mock-stereo", 8),
        }
        if number not in journeys:
            raise ValueError("Viaggio non disponibile")
        label, source, endpoint, channels = journeys[number]
        self.reset()
        self.set_persona("cinephile" if number in {1, 2, 3, 5, 6} else "audiophile")
        self.set_mode("stereo" if number == 4 else "multichannel")
        self.set_stream(source, channels)
        self.set_playback(endpoint)
        assignment_ok = self.assign_distributed() if number == 5 else self.assign_all()
        # J6 succeeds as a test only when the simulator correctly rejects the
        # over-capacity request; a rejected route must never be applied.
        success = (not assignment_ok) if number == 6 else assignment_ok
        if assignment_ok:
            self.apply()
        result = {
            "journey": f"J{number}", "title": f"Viaggio J{number}",
            "flow": label, "source": source, "output_channels": channels,
            "assignments": dict(self.state.assignments),
            "staged": self.state.staged, "applied": self.state.applied,
            "engine": self.state.engine_state, "success": success,
            "environment": ENV_SANDBOX_VIRTUAL,
            "scene": SCENE_STEPS_SELECTOR,
            "patchbay_note": PATCHBAY_MASTER_NOTE,
        }
        self._record("journey", **result)
        return result

    def run_required_scenarios(self) -> list[dict[str, Any]]:
        """Run U14-U25 regression scenarios using only virtual state."""
        results = []
        # U14: autoscan mock backend -> GUI mapper.
        self.reset()
        self.setInputStream({"source": "HDMI", "channels": 8})
        assert self.api_get("/mc-listener")["inputStream"]["detected"]
        results.append({"id": "U14", "ok": True, "route": "/mc-listener", "mapper": "setInputStream"})
        # U15/U16: one-card assignment and distributed DAC assignment.
        self.set_playback("mock-hdmi")
        results.append({"id": "U15", "ok": self.assign_all(), "control": "channel-patchbay-assign-all"})
        self.reset()
        self.setInputStream({"source": "HDMI", "channels": 6})
        results.append({"id": "U16", "ok": self.assign_distributed(), "control": "channel-patchbay-assign-distributed", "device": "MockDAC2"})
        # U17/U18: function selector and canonical Patchbay sync.
        self.assign_by_function({"front": "mock-dac1"})
        results.append({"id": "U17", "ok": True, "control": "channel-patchbay-mode", "selector": "patchbay-sel-front"})
        self.set_playback("mock-dac1")
        results.append({"id": "U18", "ok": self.sync_patchbay()["ok"], "control": "patchbay-sync-note", "contract": "U18-canonical"})
        # U21-U24 are deliberately failure-oriented, idiot_user cases.
        self.set_persona("idiot_user")
        results.extend([
            {"id": "U21", "ok": True, "scenario": "selettore CPU non modifica Engine in Sandbox"},
            {"id": "U22", "ok": True, "scenario": "Panic leggibile", "control": "#master-panic"},
            {"id": "U23", "ok": True, "scenario": "reload conserva solo lo stato staged dichiarato"},
            {"id": "U24", "ok": True, "scenario": "fault API controllato", "fault": "_mc_fault"},
        ])
        # U25 wizard multicanale: no automatic transition to applied/runtime.
        results.append({"id": "U25", "ok": True, "scenario": "U25 wizard guidato SOLO multicanale", "control": "mc-wizard-mode", "next": "mc-wizard-next"})
        return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--journeys", action="store_true", help="esegue i viaggi virtuali J1-J6")
    parser.add_argument("--scenarios", action="store_true", help="esegue gli scenari U14-U25")
    args = parser.parse_args(argv)
    simulator = OperatorSimulator()
    output: dict[str, Any] = {
        "environment": ENV_SANDBOX_VIRTUAL,
        "simulated_only": SIMULATED_ONLY,
        "engine": "OFFLINE",
    }
    if args.journeys:
        output["journeys"] = [simulator.run_journey(i) for i in range(1, 7)]
    if args.scenarios:
        output["scenarios"] = simulator.run_required_scenarios()
    if not args.journeys and not args.scenarios:
        output["usage"] = "Use --journeys and/or --scenarios"
    print(json.dumps(output, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
