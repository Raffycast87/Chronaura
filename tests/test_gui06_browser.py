"""Browser acceptance for the final GUI-06 Base/Advanced workspace shell.

All control-plane calls are intercepted with deterministic in-memory responses.
The test never starts the Engine or touches ALSA/physical audio devices.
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


def test_gui06_guided_base_and_four_workspaces():
    port = _free_port()
    server = subprocess.Popen(
        [sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1", "--directory", str(STUDIO)],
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
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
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
            assert page.locator("#crumb").inner_text() == "Rack"
            assert page.locator("body").evaluate("(el) => el.classList.contains('base-mode')")

            # Base: plain-language entry and no duplicate processing-mode control.
            assert page.locator("#rack-multichannel-toggle").evaluate("(el) => getComputedStyle(el).display === 'none'")
            assert page.locator("#home-preset option:checked").inner_text() == "PCM elaborato"
            assert page.locator("#home-dsp-toggle").inner_text() == "Elaborazione attiva"
            assert page.locator("#intent-music").is_visible()
            assert page.locator("#intent-film").is_visible()

            page.locator("#intent-film").click()
            assert page.locator("body").get_attribute("data-processing-mode") == "multichannel"
            page.locator("#intent-music").click()
            assert page.locator("body").get_attribute("data-processing-mode") == "stereo"

            # Advanced: expert labels and explicit stereo/multichannel switch return.
            page.locator("#modes button[data-mode='advanced']").click()
            assert page.locator("body").evaluate("(el) => el.classList.contains('advanced-mode')")
            assert page.locator("#rack-multichannel-toggle").is_visible()
            assert page.locator("#home-preset option:checked").inner_text() == "PCM DSP"
            assert page.locator("#home-dsp-toggle").inner_text() == "DSP ON"

            # AudioLab Base keeps the essential live meters; technical analysis,
            # qualification campaigns and the offline transport stay in Advanced.
            page.locator("#nav [data-page='lab']").click()
            assert page.locator("#analyzer-card").is_visible()
            page.locator("#modes button[data-mode='base']").click()
            assert page.locator("#vu-panel").is_visible()
            assert page.locator("#analyzer-card").evaluate("(el) => getComputedStyle(el).display === 'none'")
            assert page.evaluate("window.ChronauraLazyUI.analyzerVisible()") is False
            assert page.locator("#phase5-qualification-card").evaluate("(el) => getComputedStyle(el).display === 'none'")
            assert page.locator("#home-sandbox-details").evaluate("(el) => getComputedStyle(el).display === 'none'")
            page.locator("#modes button[data-mode='advanced']").click()
            assert page.locator("#analyzer-card").is_visible()
            assert page.evaluate("window.ChronauraLazyUI.analyzerVisible()") is True
            assert page.locator("#phase5-qualification-card").is_visible()
            assert page.locator("#home-sandbox-details").is_visible()

            # System Base is a concise status view; host/CPU/telemetry detail is Advanced.
            page.locator("#nav [data-page='system']").click()
            assert page.locator("#overview-mode-state").is_visible()
            assert page.locator("#home-metrics-details").evaluate("(el) => getComputedStyle(el).display === 'block'")
            page.locator("#modes button[data-mode='base']").click()
            assert page.locator("#overview-mode-state").is_visible()
            assert page.locator("#home-metrics-details").evaluate("(el) => getComputedStyle(el).display === 'none'")
            assert page.locator("#home-telemetry-details").is_visible()
            assert not page.locator("#home-telemetry-details").evaluate("(el) => el.open")
            page.locator("#status-badge").click()
            assert page.locator("#crumb").inner_text() == "System"
            assert page.locator("#home-telemetry-details").evaluate("(el) => el.open")
            assert page.locator(".cpu-placement").evaluate("(el) => getComputedStyle(el).display === 'none'")
            page.locator("#modes button[data-mode='advanced']").click()
            assert page.locator("#home-metrics-details").evaluate("(el) => getComputedStyle(el).display === 'block'")
            assert page.locator(".cpu-placement").is_visible()

            # The four main environments have consistent names and reachable panels.
            for page_id, label in [
                ("dsp", "Config"),
                ("lab", "AudioLab"),
                ("system", "System"),
                ("overview", "Rack"),
            ]:
                page.locator(f"#nav [data-page='{page_id}']").click()
                assert page.locator("#crumb").inner_text() == label

            # Returning to Base restores the guided labels and keeps the same UI.
            page.locator("#modes button[data-mode='base']").click()
            page.locator("#nav [data-page='overview']").click()
            assert page.locator("#home-preset option:checked").inner_text() == "PCM elaborato"
            assert page.locator("#home-dsp-toggle").inner_text() == "Elaborazione attiva"
            assert page.locator("#rack-multichannel-toggle").evaluate("(el) => getComputedStyle(el).display === 'none'")

            assert api_requests, "Expected mocked control-plane requests"
            assert all("/api/v1/" in url for url in api_requests)
            assert not page_errors, "Browser JavaScript errors: " + " | ".join(page_errors)

            # Touch viewport: four-item bottom navigation and Rack controls stay
            # inside the viewport without horizontal scrolling.
            mobile = browser.new_page(
                viewport={"width": 390, "height": 844},
                is_mobile=True,
                has_touch=True,
            )
            mobile.set_default_timeout(8_000)
            mobile.route("**/api/v1/**", mock_api)
            mobile.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded")
            mobile.locator("#workspace-tabs").wait_for(state="visible")
            assert mobile.locator("#mobile-menu").is_visible()
            assert not mobile.locator(".side").is_visible()
            mobile.locator("#mobile-menu").click()
            assert mobile.locator(".side").is_visible()
            nav_box = mobile.locator(".side").bounding_box()
            assert nav_box and nav_box["x"] >= 0 and nav_box["x"] + nav_box["width"] <= 390
            mobile.locator("#mobile-nav-close").click()
            assert not mobile.locator(".side").is_visible()
            assert mobile.locator("#intent-music").is_visible()
            assert mobile.locator("#intent-film").is_visible()
            assert mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            mobile.close()
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=5)
