"""Browser smoke test for ChronAura Studio in an isolated virtual environment.

A local static server serves the checked-out Studio assets. Every /api/v1
request is intercepted and answered from an in-memory mock; no Studio backend,
Engine, ALSA, network service, or physical audio device is contacted.
"""
from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
STUDIO = ROOT / "studio"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_studio_base_advanced_navigation_and_listening_intent():
    port = _free_port()
    server = subprocess.Popen(
        [
            sys.executable, "-m", "http.server", str(port),
            "--bind", "127.0.0.1", "--directory", str(STUDIO),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if server.poll() is not None:
                raise RuntimeError("Studio static server exited before readiness")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.1)
        else:
            raise TimeoutError("Studio static server did not become ready")

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page()
            page.set_default_timeout(8_000)
            page_errors: list[str] = []
            api_requests: list[str] = []
            page.on("pageerror", lambda error: page_errors.append(str(error)))

            def mock_api(route):
                api_requests.append(route.request.url)
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({
                        "ok": True,
                        "simulation": True,
                        "engine": "OFFLINE",
                        "devices": [],
                    }),
                )

            page.route("**/api/v1/**", mock_api)
            page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded")
            page.locator("#workspace-tabs").wait_for(state="visible")
            assert page.title() == "ChronAura"
            assert page.locator("body").evaluate("(el) => el.classList.contains('base-mode')")

            # Base mode uses plain-language Rack controls and removes the duplicate
            # Stereo/Multichannel switch; the listening intent remains the single entry.
            assert page.locator("#rack-multichannel-toggle").evaluate("(el) => getComputedStyle(el).display === 'none'")
            assert page.locator("#home-preset option:checked").inner_text() == "Diretto"
            assert page.locator("#home-dsp-toggle").inner_text() == "Elaborazione diretta"
            assert page.locator("#intent-music").is_visible()
            assert page.locator("#intent-film").is_visible()

            # Advanced restores the technical labels and the explicit processing switch.
            page.locator("#modes button[data-mode='advanced']").click()
            assert page.locator("#rack-multichannel-toggle").is_visible()
            assert page.locator("#home-preset option:checked").inner_text() == "Unprocessed"
            assert page.locator("#home-dsp-toggle").inner_text() == "DSP OFF"
            page.locator("#modes button[data-mode='base']").click()
            assert page.locator("#home-preset option:checked").inner_text() == "PCM elaborato"
            assert page.locator("#home-dsp-toggle").inner_text() == "Elaborazione attiva"

            # Listening intent changes only the presentation mode in the GUI.
            page.locator("#intent-film").click()
            assert page.locator("body").get_attribute("data-processing-mode") == "multichannel"
            page.locator("#intent-music").click()
            assert page.locator("body").get_attribute("data-processing-mode") == "stereo"

            # Advanced exposes the contextual Patchbay; Base closes the
            # technical surface again without removing the endpoint workspace.
            page.locator("#modes button[data-mode='advanced']").click()
            assert page.locator("body").evaluate("(el) => el.classList.contains('advanced-mode')")
            page.locator("#workspace-tabs [data-context-page='devices']").click()
            page.locator("#patchbay-advanced").wait_for(state="visible")
            page.locator("#modes button[data-mode='base']").click()
            assert page.locator("body").evaluate("(el) => el.classList.contains('base-mode')")
            assert page.locator("#patchbay-advanced").evaluate("(el) => getComputedStyle(el).display === 'none'")

            # All control-plane calls remained intercepted by the virtual mock.
            assert api_requests, "Expected the Studio to request its API snapshot"
            assert all("/api/v1/" in url for url in api_requests)
            assert not page_errors, "Browser JavaScript errors: " + " | ".join(page_errors)
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=5)
