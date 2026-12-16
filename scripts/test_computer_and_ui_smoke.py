#!/usr/bin/env python3
"""Recommended End-to-End Multi-Device (Windows · Mac/Freefall · Apple iPhone) & UI/UX Smoke Test.

Runs isolated, non-destructive verification covering:
  1. Multi-device bridge: Windows 11, macOS + Freefall UI (dry_run + Mode C gate), Apple iPhone Shortcuts webhook/poll,
     emergency stop panic gate, and zero-false-positive NLU routing.
  2. Companion local agent (`site_agent/ceo_computer_agent.py`): capability detection, dry-run smoke test,
     and safe sandboxed `save_file` path sanitization.
  3. Frontend & UX standardization: Google Fonts (`Inter` + `JetBrains Mono`), bold/highlight tokens (`.lj-hi`, `.lj-kbd`),
     updated `?v=20261216a` widget cache-busters, Safari iOS compatibility (no JS regex lookbehind), and Limestone contrast.
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SERVER = os.path.join(ROOT, "server")
AGENT_DIR = os.path.join(ROOT, "site_agent")
for p in (SERVER, AGENT_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)


def test_cross_device_bridge_smoke():
    import computer_control_bridge as ccb

    with tempfile.TemporaryDirectory(prefix="lj_smoke_bridge_") as td:
        iso_db = os.path.join(td, "smoke_suite.db")
        os.environ["MC_DB_PATH"] = iso_db

        sm = ccb.run_smoke_test(include_live_probe=True, db_path=iso_db)
        assert sm["ok"] is True, f"Smoke test failed: {sm}"
        assert sm["passed"] == sm["total"] == 4
        assert sm["matrix"]["windows"] is True
        assert sm["matrix"]["macos_freefall"] is True
        assert sm["matrix"]["apple_iphone"] is True
        assert sm["matrix"]["security_mode_c"] is True

        # Verify iPhone webhook authentication & live routing
        ios = ccb.pair_iphone_shortcut("iPhone CEO Smoke", shortcut_name="El Jefecito CEO", db_path=iso_db)
        bad_wh = ccb.handle_iphone_shortcut_webhook(ios["machine_id"], "ljm_wrong", "hola", db_path=iso_db)
        assert bad_wh["ok"] is False

        ok_wh = ccb.handle_iphone_shortcut_webhook(ios["machine_id"], ios["machine_token"], "estado de mis tareas hoy", db_path=iso_db)
        assert ok_wh["ok"] is True and ok_wh.get("spoken_text")

        # Verify natural smoke test + emergency stop voice commands
        sm_cmd = ccb.execute_natural_command("Corre smoke test de dispositivos en mi Mac", requested_via="voice", lang="es", db_path=iso_db)
        assert sm_cmd["ok"] is True and sm_cmd["action"] == "computer_smoke_test"

        est = ccb.execute_natural_command("Freno de emergencia dispositivos", requested_via="voice", lang="es", db_path=iso_db)
        assert est["ok"] is True and est["action"] == "computer_emergency_stop"
        print("PASS: test_cross_device_bridge_smoke")


def test_local_companion_agent_dry_run_and_sandbox():
    import ceo_computer_agent as agent

    ok_sm, rep = agent.run_local_smoke_test(server_url="", dry_run=True)
    assert ok_sm is True, f"Local agent smoke test failed: {rep}"
    assert rep["dry_run"] is True
    caps = rep["capabilities"]
    assert caps["platform_family"] in ("windows", "macos", "linux")
    assert "desktop_ui_task" in caps["actions"]

    # Path traversal guard on save_file
    tmp_name = f"smoke_check_{os.getpid()}.txt"
    ok_sv, out_sv, _ = agent.execute_command({
        "action_type": "save_file",
        "params": {"filename": f"../../{tmp_name}", "content": "La Jefatura Smoke Test"},
    })
    expected_path = (Path.home() / "Desktop" / "LaJefatura" / tmp_name).resolve()
    try:
        assert ok_sv is True, out_sv
        assert expected_path.is_file()
    finally:
        if expected_path.is_file():
            expected_path.unlink()
    print("PASS: test_local_companion_agent_dry_run_and_sandbox")


def test_frontend_ui_ux_standardization_and_ios_safety():
    demo_html = Path(ROOT, "mock", "demo.html").read_text(encoding="utf-8")
    conectar_html = Path(ROOT, "mock", "conectar.html").read_text(encoding="utf-8")
    demo_server = Path(ROOT, "scripts", "demo_server.py").read_text(encoding="utf-8")

    # Fonts & standardized highlights in demo.html + conectar.html
    for doc, label in ((demo_html, "demo.html"), (conectar_html, "conectar.html")):
        assert "fonts.googleapis.com" in doc and "Inter" in doc and "JetBrains+Mono" in doc, f"Missing fonts in {label}"
        assert ".lj-hi" in doc, f"Missing .lj-hi highlight class in {label}"

    # Cache-busters bumped across all core widgets
    for wname in (
        "lajefatura-widget.js?v=20261216a",
        "ceo-splash-3d.js?v=20261216a",
        "spark-copilot.js?v=20261216a",
        "clean-workspace-ui.js?v=20261216b",
        "yellow-note-and-web-skill.js?v=20261216a",
    ):
        assert wname in demo_html, f"Expected bumped cache-buster {wname} in demo.html"

    # Light-theme contrast check on conectar.html (no orphaned dark neon #34d399/#7dd3fc text on limestone cream)
    assert "#34d399" not in conectar_html and "#7dd3fc" not in conectar_html
    assert "Correr Smoke Test" in conectar_html and "Atajo Apple iPhone" in conectar_html

    # Widget JS checks: zero iOS Safari lookbehind regexes (`(?<!`) and standardized responsive + highlights
    widget_paths = [
        Path(ROOT, "widgets", "lajefatura-widget.js"),
        Path(ROOT, "widgets", "spark-copilot.js"),
        Path(ROOT, "widgets", "ceo-splash-3d.js"),
        Path(ROOT, "widgets", "clean-workspace-ui.js"),
        Path(ROOT, "widgets", "yellow-note-and-web-skill.js"),
    ]
    for wp in widget_paths:
        txt = wp.read_text(encoding="utf-8")
        assert "(?<!" not in txt, f"Safari <16.4 unsafe negative lookbehind in {wp.name}"

    cw_txt = widget_paths[3].read_text(encoding="utf-8")
    assert "ljDevSmokeBtn" in cw_txt and "ljDevIosPairBtn" in cw_txt and "minmax(min(100%" in cw_txt

    # Backend routes wired cleanly
    for route in (
        "/api/computer/smoke_test",
        "/api/computer/iphone_pair",
        "/api/computer/iphone_webhook",
        "/api/computer/iphone_poll",
        "/api/computer/emergency_stop",
    ):
        assert route in demo_server, f"Missing route {route} in demo_server.py"
    print("PASS: test_frontend_ui_ux_standardization_and_ios_safety")


def run_all():
    test_cross_device_bridge_smoke()
    test_local_companion_agent_dry_run_and_sandbox()
    test_frontend_ui_ux_standardization_and_ios_safety()
    print("ALL CROSS-DEVICE & UI/UX SMOKE TESTS PASSED (3/3)")


if __name__ == "__main__":
    run_all()
