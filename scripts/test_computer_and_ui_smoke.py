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
        assert sm["passed"] == sm["total"] == 5
        assert sm["matrix"]["windows"] is True
        assert sm["matrix"]["macos_freefall"] is True
        assert sm["matrix"]["apple_iphone"] is True
        assert sm["matrix"]["security_mode_c"] is True
        assert "mac_freefall_setup" in (sm.get("recommended_cli_commands") or {})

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
        "lajefatura-widget.js?v=20261220i",
        "ceo-splash-3d.js?v=20261220i",
        "spark-copilot.js?v=20261220i",
        "clean-workspace-ui.js?v=20261220i",
        "yellow-note-and-web-skill.js?v=20261216a",
    ):
        assert wname in demo_html, f"Expected bumped cache-buster {wname} in demo.html"
    assert "CUR_VER = '20261220i'" in demo_html and "__LJ_BUILD_VER" in demo_html and "/api/version" in demo_html
    assert "nexus-crm-global.ai.studio" not in demo_html and "nexus-crm-global.ai.studio" not in demo_server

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
        assert "(?<!" not in txt and "(?<=" not in txt, f"Safari <16.4 unsafe regex lookbehind in {wp.name}"

    cw_txt = widget_paths[3].read_text(encoding="utf-8")
    assert "ljDevSmokeBtn" in cw_txt and "ljDevIosPairBtn" in cw_txt and "minmax(min(100%" in cw_txt

    # Backend routes wired cleanly (including iPhone Shortcuts & Mac Freefall Setup _gate exemptions)
    for route in (
        "/api/version",
        "/api/computer/smoke_test",
        "/api/computer/mac_freefall_setup.sh",
        "/api/computer/iphone_pair",
        "/api/computer/iphone_webhook",
        "/api/computer/iphone_poll",
        "/api/computer/emergency_stop",
    ):
        assert route in demo_server, f"Missing route {route} in demo_server.py"
    assert (Path(ROOT, "scripts", "monitor_app.py")).is_file(), "Missing monitor_app.py"
    print("PASS: test_frontend_ui_ux_standardization_and_ios_safety")


def test_audit_ledger_and_freefall_agent_flags():
    from unittest import mock
    import audit_ledger
    import computer_control_bridge as ccb

    with tempfile.TemporaryDirectory(prefix="lj_audit_comp_") as td:
        iso_db = os.path.join(td, "audit_comp.db")
        inv = ccb.create_pairing_invite("Mac Audit", db_path=iso_db)
        cl = ccb.claim_pairing_code(inv["pair_code"], hostname="MacBook-M4", os_platform="Darwin 24.0 arm64", db_path=iso_db)
        cmd = ccb.execute_natural_command(
            "Usa Freefall en segundo plano en Safari para revisar reportes excluyendo 1password",
            requested_via="voice",
            lang="es",
            db_path=iso_db,
        )
        cid = cmd["command"]["cmd_id"]
        assert cmd["command"]["params"]["target_app"] == "Safari"
        assert cmd["command"]["params"]["background"] is True
        assert "com.1password.1password" in cmd["command"]["params"]["exclude_apps"]
        ccb.decide_command(cid, decision="approve", db_path=iso_db)
        ccb.agent_heartbeat_and_poll(cl["machine_id"], cl["machine_token"], db_path=iso_db)

        with mock.patch.object(ccb, "DEFAULT_DB", iso_db), mock.patch.object(audit_ledger, "log_event") as m_log:
            res = ccb.agent_report_result(
                cl["machine_id"],
                cl["machine_token"],
                cid,
                ok=True,
                output_text="Freefall ejecutado OK",
                screenshot_b64="aGVsbG8=",
                db_path=iso_db,
            )
            assert res["ok"] is True
            assert m_log.called, "Expected agent_report_result to log to audit_ledger"
            kw = m_log.call_args.kwargs
            assert kw["category"] == "computer" and kw["entity_id"] == cid and "captura" in kw["title"]
    print("PASS: test_audit_ledger_and_freefall_agent_flags")


def test_faster_voice_nexus_v2_and_followup_monitor():
    import nexus_ingest
    import spark_followup_engine as sfe

    tts_src = Path(ROOT, "server", "tts_colombia.py").read_text(encoding="utf-8")
    assert 'DEFAULT_RATE = "+30%"' in tts_src

    with tempfile.TemporaryDirectory(prefix="lj_nx_fu_", ignore_cleanup_errors=True) as td:
        iso_db = os.path.join(td, "nx_fu.db")
        os.environ["MC_DB_PATH"] = iso_db
        nexus_ingest.DB = iso_db
        sfe.DB = iso_db
        sfe._SCHEMA_READY = False

        # 1. New Task-Nexus-manager-upgraded Firestore record normalization (USD international + COP Colombia)
        r_push = nexus_ingest.push({
            "users": [{"id": "u11", "name": "Camilo Andres Torres", "role": "sales", "country": "Colombia"}],
            "leads": [
                {
                    "id": "nx-v2-intl",
                    "nombre": "Carlos",
                    "apellido": "Restrepo",
                    "empresa": "Chacore Intl",
                    "pais": "Paraguay",
                    "estado": "cotizacion",
                    "valorEstimado": 42500,
                    "assignedTo": "u11",
                    "notas": [{"content": "Enviar muestra WPC hoy"}],
                },
                {
                    "id": "nx-v2-co",
                    "nombre": "Marmolizados",
                    "empresa": "Marmolizados SAS",
                    "pais": "Colombia",
                    "categoriaOrigen": "Base Clientes UNITEC Colombia",
                    "segmentoCliente": "activo",
                    "estado": "cerrado",
                    "valorEstimado": 42000000,
                    "ventaUltimos90Dias": 21000000,
                    "carteraVencida": 4200000,
                    "assignedTo": "u11",
                },
                {
                    "id": "nx-v2-del",
                    "nombre": "Borrado",
                    "empresa": "Test",
                    "valorEstimado": 99999,
                    "deleted": True,
                },
            ]
        }, source="task-nexus-firestore-live", replace_all=True)
        assert r_push["ok"] is True and r_push["leads"] == 2
        s_nx = nexus_ingest.summary(auto_sync=False)
        assert s_nx["kpis"]["leads_activos"] == 2
        assert s_nx["kpis"]["pipeline_internacional_usd"] == 42500.0
        assert s_nx["kpis"]["ventas_90d_cop"] == 21000000.0
        assert s_nx["kpis"]["cartera_vencida_cop"] == 4200000.0
        assert s_nx["top_vendedores"][0]["nombre"] == "Camilo Andres Torres"
        assert s_nx["sync_status"]["new_repo"] == "github.com/Pablodd1/Task-Nexus-manager-upgraded"
        assert s_nx["sync_status"]["legacy_nexus_retired"] is True

        # 2. Outbound send creates followup + active reminder + pending task (only on confirmed send receipt)
        import knowledge_store
        import ceo_action_brain
        from unittest import mock as _mk
        knowledge_store.DB = iso_db
        with _mk.patch.object(
            ceo_action_brain,
            "draft_or_send_email",
            return_value={"ok": True, "sent_immediately": True, "draft_id": 99, "message": "Sent OK (simulated receipt)"},
        ):
            res_send = sfe.handle_item_action({
                "action": "approve_send",
                "kind": "email",
                "channel": "email",
                "target": "jasmelacosta@gmail.com",
                "draft_text": "Confirmar recepción de propuesta WPC Miami hoy.",
                "company": "unitec",
            })
        assert res_send["ok"] is True and res_send.get("status") == "sent"
        assert str(res_send.get("followup_id") or "").startswith("F-")
        assert str(res_send.get("reminder_id") or "").startswith("R-")
        assert str(res_send.get("followup_task_id") or "") != ""

        q = sfe.get_active_queue(include_turns=False)
        assert any(r["id"] == res_send["reminder_id"] for r in (q.get("reminders") or []))
        assert any(t["id"] == res_send["followup_task_id"] for t in (q.get("tasks") or []))

        # 3. Full executive help & spoken_summary via handle_live_turn
        lt = sfe.handle_live_turn("qué puedes hacer", channel="chat", lang="es")
        assert lt["ok"] is True and lt["action"] == "executive_help"
        assert len(lt.get("spoken_summary") or "") > 40

    # 4. Dual-engine MediaRecorder + /api/voice/transcribe silence hallucination guard
    from unittest import mock
    import base64
    import io
    import wave
    import demo_server

    w_splash = Path(ROOT, "widgets", "ceo-splash-3d.js").read_text(encoding="utf-8")
    w_widget = Path(ROOT, "widgets", "lajefatura-widget.js").read_text(encoding="utf-8")
    w_copilot = Path(ROOT, "widgets", "spark-copilot.js").read_text(encoding="utf-8")
    assert "startMediaRecorder" in w_widget and "preferAudioRecorder" in w_widget
    assert "navigator.mediaDevices.getUserMedia" in w_widget and "window.MediaRecorder" in w_widget
    assert "startSplashMediaRecorder" in w_splash and "STATE.mediaSession" in w_splash
    assert "startCopilotMediaRecorder" in w_copilot and "STATE.mediaSession" in w_copilot

    too_short = demo_server._transcribe_audio_with_gemini(base64.b64encode(b"tiny").decode("ascii"), mime_type="audio/webm;codecs=opus", lang="es")
    assert too_short["ok"] is False and too_short["error"] == "audio_too_short"

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 4000)
    b64_wav = base64.b64encode(buf.getvalue()).decode("ascii")

    class _FakeResp:
        def __init__(self, body_bytes):
            self._b = body_bytes
        def read(self):
            return self._b
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False

    with mock.patch("demo_server.llm_router._load_env_var", return_value="fake-key"), mock.patch(
        "urllib.request.urlopen",
        return_value=_FakeResp(b'{"candidates":[{"content":{"parts":[{"text":"[SILENCE]"}]}}]}'),
    ) as m_open:
        sil_res = demo_server._transcribe_audio_with_gemini(b64_wav, mime_type="audio/webm;codecs=opus", lang="es")
        assert sil_res["ok"] is True and sil_res["transcript"] == "" and sil_res.get("empty_audio") is True
        sent_req = m_open.call_args[0][0]
        assert b'"mimeType": "audio/webm"' in sent_req.data, "Expected codec suffix stripped from mimeType"

    # 5. New AQ. (Vertex AI Express Mode / Auth key) & fallback endpoint routing
    import io as _io
    import urllib.error as _uerr
    import llm_router

    assert llm_router.classify_gemini_key_format("AQ.Ab8RN6MockTestKey12345") == "vertex_express_aq"
    assert llm_router.classify_gemini_key_format("AIzaSyMockLegacyKey12345") == "legacy_aiza"
    assert llm_router.classify_gemini_key_format(r"C:\Users\jasme\some_path") == "invalid_path_or_text"

    ep_aq = llm_router.build_gemini_endpoints("gemini-2.5-flash", "AQ.Ab8MockUnitTestKey")
    assert ep_aq[0][0] == "vertex_express"
    assert ep_aq[0][1].startswith("https://aiplatform.googleapis.com/v1/publishers/google/models/gemini-2.5-flash:generateContent")
    assert ep_aq[0][2].get("x-goog-api-key") == "AQ.Ab8MockUnitTestKey"
    assert ep_aq[1][0] == "generativelanguage"

    ep_aiza = llm_router.build_gemini_endpoints("gemini-3.1-flash-lite", "AIzaMockUnitTestKey")
    assert ep_aiza[0][0] == "generativelanguage"

    call_urls = []
    def _mock_urlopen_aq(req, timeout=10.0):
        call_urls.append((req.full_url, dict(req.header_items())))
        if "aiplatform.googleapis.com" in req.full_url and len(call_urls) == 1:
            raise _uerr.HTTPError(req.full_url, 404, "Not Found", hdrs=None, fp=_io.BytesIO(b"not found"))
        return _FakeResp(b'{"candidates":[{"content":{"parts":[{"text":"OK_AQ"}]}}]}')

    llm_router._ENDPOINT_HINT_CACHE.clear()
    with mock.patch("llm_router._load_env_var", side_effect=lambda k, d="": "AQ.Ab8FallbackProbeKey99" if k == "GEMINI_API_KEY" else d), mock.patch(
        "urllib.request.urlopen", side_effect=_mock_urlopen_aq
    ):
        probe_aq = llm_router.health_probe(live_call=True)
        assert probe_aq["gemini_configured"] is True
        assert probe_aq["key_format"] == "vertex_express_aq"
        assert probe_aq["supports_aq_vertex_express"] is True
        assert probe_aq["live_probe"]["ok"] is True
        assert probe_aq["live_probe"]["reply_preview"] == "OK_AQ"
        assert any("aiplatform.googleapis.com" in u for u, _ in call_urls)
        assert any("generativelanguage.googleapis.com" in u for u, _ in call_urls)

    # 6. Email HTML sanitizer, Date header parser, honest Hotmail status & TTL refresh
    import time as _t
    import google_workspace, unitec_ingest, buildingapp_ingest
    from email.message import EmailMessage

    dirty = "[NEWSLETTER_DIGEST] <!DOCTYPE html><html><head><style>ul {margin: 0 !important;}</style></head><body><p>Hola Juan,&zwnj; cierre &amp; ventas</p></body></html>"
    cleaned = google_workspace.clean_email_preview(dirty)
    assert "<" not in cleaned and "margin" not in cleaned and "NEWSLETTER_DIGEST" not in cleaned
    assert "Hola Juan" in cleaned and "cierre & ventas" in cleaned

    # Regression checks for real leaked fragments caught in live QA (`v=20261218d`)
    assert google_workspace.clean_email_preview("li.firstListItem {margin-top: 0px !important;} li.lastListItem {margin-bottom: 0px !i") == ""
    assert google_workspace.clean_email_preview("Resumen semanal &zwnj") == "Resumen semanal"
    assert google_workspace.clean_email_preview('&lt;bod') == ""
    assert google_workspace.clean_email_preview('&lt;html xmlns="http://www.w3.org/1999/xhtml" xmlns:mso="urn:') == ""
    assert google_workspace.clean_email_preview("&amp;lt;div&amp;gt;Factura lista&amp;lt;/div&amp;gt;") == "Factura lista"
    assert google_workspace.clean_email_preview("Adjunto soporte [cid:4d8d9b4e-7954-4296-b4") == "Adjunto soporte"
    assert "AT&T" in google_workspace.clean_email_preview("Confirmación AT&T {1234}")
    assert "precio < 50" in google_workspace.clean_email_preview("Oferta precio < 50")

    em_msg = EmailMessage()
    em_msg["Date"] = "Fri, 18 Dec 2026 15:00:00 -0500"
    parsed_ts = google_workspace._parse_email_date_ts(em_msg)
    assert parsed_ts > 1797000000 and parsed_ts <= _t.time() + 1

    with mock.patch("google_workspace._load_extra_accounts", return_value={
        "hotmail": {"email_address": "j@hotmail.com", "password": "pw", "connected": True, "forwarding_to_gmail": False, "last_sync_status": "error: Hotmail IMAP: b'Basic authentication is disabled.'"},
        "hostinger": {"email_address": "ceo@example.com", "password": "pw", "connected": True, "last_sync_status": "ok"},
    }):
        ps = google_workspace.list_email_providers_status()["providers"]
        assert ps["hotmail"]["connected"] is False and ps["hotmail"]["auth_blocked"] is True
        assert ps["hostinger"]["connected"] is True and ps["hostinger"]["auth_blocked"] is False

    assert unitec_ingest.MAX_SNAPSHOT_AGE_SEC == 600.0
    assert buildingapp_ingest.MAX_SNAPSHOT_AGE_SEC == 600.0

    print("PASS: test_faster_voice_nexus_v2_and_followup_monitor")


def test_chatgpt_containment_fixes_c1_c3_h3_h4_h7():
    """Verify containment fixes from ChatGPT 7acbb3f audit (zero unintended sends, pause enforcement, no mode escalation)."""
    import io, json, sqlite3, tempfile
    from pathlib import Path
    from unittest import mock

    import alerts_pause, camera_report, comms_brain, daily_brief_pusher, text_messaging, voice_calls_engine

    # C1: Telegram exact recipient binding (no default_chat substitution, no dual-bot fan-out, reject non-numeric)
    sent_payloads = []
    class _FakeResp:
        def __init__(self, body): self._b = body
        def read(self): return self._b
        def __enter__(self): return self
        def __exit__(self, *a): pass

    def _fake_urlopen(req, timeout=10):
        sent_payloads.append((req.full_url, json.loads(req.data.decode("utf-8"))))
        return _FakeResp(json.dumps({"ok": True, "result": {"message_id": 99}}).encode("utf-8"))

    fake_env = {
        "TELEGRAM_BOT_TOKEN": "tok1",
        "TG_SECONDARY_BOT_TOKEN": "tok2",
        "TELEGRAM_CHAT_ID": "111",
        "TG_SECONDARY_CHAT_ID": "222",
    }
    with mock.patch.object(text_messaging, "_load_env_map", return_value=fake_env), \
         mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        r_exact = text_messaging._dispatch_via_telegram_bot("333", "Hola")
        assert r_exact["delivered"] is True
        assert r_exact["target_chat"] == "333" and r_exact["dispatched_chats"] == ["333"]
        assert len(sent_payloads) == 1 and sent_payloads[0][1]["chat_id"] == "333"
        assert "tok1" in sent_payloads[0][0]

        sent_payloads.clear()
        r_bad = text_messaging._dispatch_via_telegram_bot("unknown_alias", "Hola")
        assert r_bad["delivered"] is False and len(sent_payloads) == 0

    # H7: Failed SMS must persist 'failed' (never fake 'sent')
    with tempfile.TemporaryDirectory() as tmp:
        sms_db = Path(tmp) / "sms.db"
        with mock.patch.object(text_messaging, "ensure_seeded", lambda: None), \
             mock.patch.object(text_messaging, "_dispatch_via_telnyx_sms", return_value={"provider": "telnyx_sms_v2", "delivered": False, "error": "carrier_reject"}):
            res_fail = text_messaging.send_text_message("+13055550199", "Test", channel="sms", db_path=sms_db)
            assert res_fail["ok"] is False and res_fail["status"] == "failed"
            conn = sqlite3.connect(sms_db)
            st_row = conn.execute("SELECT status FROM text_messages WHERE id=?", (res_fail["id"],)).fetchone()
            conn.close()
            assert st_row and st_row[0] == "failed"

    # C3: approve_and_send must NOT silently escalate tenant mode B -> C
    with tempfile.TemporaryDirectory() as tmp:
        orig_db = comms_brain.DB
        orig_schema = comms_brain._SCHEMA_DONE
        try:
            comms_brain.DB = str(Path(tmp) / "cb.db")
            comms_brain._SCHEMA_DONE = False
            comms_brain.set_mode("t_iso", "B")
            ap_miss = comms_brain.approve_and_send(99999, approver="qa", tenant="t_iso")
            assert not ap_miss.get("ok")
            assert comms_brain.get_mode("t_iso") == "B"
        finally:
            comms_brain.DB = orig_db
            comms_brain._SCHEMA_DONE = orig_schema

    # C2 + H4 + P0-A: Pause blocks auto-push, dedupe precedes LLM, punctuation replay creates 1 task, distinct calls don't overwrite, fail-closed on errors
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        call_db = Path(tmp) / "calls.db"
        llm_calls = []
        import llm_router
        def _fake_llm(**kw):
            llm_calls.append(kw)
            return {"ok": True, "text": json.dumps({"summary": "Confirmado", "sentiment": "positive", "decision_options": ["Ok", "Agendar"]})}
        with mock.patch.object(alerts_pause, "is_auto_push_paused", return_value=True), \
             mock.patch.object(alerts_pause, "is_email_paused", return_value=True), \
             mock.patch.object(llm_router, "generate_text", side_effect=_fake_llm), \
             mock.patch.object(text_messaging, "send_text_message", side_effect=AssertionError("Must not send TG while paused!")):
            fb1 = voice_calls_engine.ingest_outbound_call_feedback(
                payload={"CallSid": "SID-A", "To": "+13055550123", "SpeechResult": "Confirmo mañana."},
                notify_ceo=True,
                db_path=call_db,
            )
            assert fb1["ok"] is True and fb1["suppressed_by_pause"] is True
            assert fb1["telegram_notified"] is False and fb1["whatsapp_notified"] is False
            assert fb1["monitored_task_id"] is not None
            assert len(llm_calls) == 1

            # Exact replay -> 0 extra LLM calls, 0 extra tasks
            fb2 = voice_calls_engine.ingest_outbound_call_feedback(
                payload={"CallSid": "SID-A", "To": "+13055550123", "SpeechResult": "Confirmo mañana."},
                notify_ceo=True,
                db_path=call_db,
            )
            assert fb2["ok"] is True and fb2.get("duplicate") is True and len(llm_calls) == 1

            # Punctuation variant -> still 0 extra LLM calls and 1 task
            fb3 = voice_calls_engine.ingest_outbound_call_feedback(
                payload={"CallSid": "SID-A", "To": "+13055550123", "SpeechResult": "Confirmo mañana!"},
                notify_ceo=True,
                db_path=call_db,
            )
            assert fb3["ok"] is True and fb3.get("duplicate") is True and len(llm_calls) == 1

            # Different call SID to same phone must create a separate row, NOT overwrite SID-A
            fb_other = voice_calls_engine.ingest_outbound_call_feedback(
                payload={"CallSid": "SID-B", "To": "+13055550123", "SpeechResult": "Otro tema."},
                notify_ceo=True,
                db_path=call_db,
            )
            assert fb_other["ok"] is True and fb_other["call_id"] != fb1["call_id"]

            conn = sqlite3.connect(call_db)
            call_cnt = conn.execute("SELECT COUNT(*) FROM voice_calls WHERE provider_call_sid IN ('SID-A', 'SID-B')").fetchone()[0]
            task_cnt = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
            dur_val = conn.execute("SELECT duration_sec FROM voice_calls WHERE id=?", (fb1["call_id"],)).fetchone()[0]
            conn.close()
            assert call_cnt == 2, f"Expected 2 distinct calls for SID-A/SID-B, got {call_cnt}"
            assert task_cnt == 2, f"Expected 1 task per distinct call (2 total), got {task_cnt}"
            assert dur_val == 0, f"Expected 0 unknown duration, got {dur_val}"

        # Pause check raising exception must fail closed across camera_report, daily_brief_pusher, daily_company_reports
        import daily_company_reports
        with mock.patch.object(alerts_pause, "is_auto_push_paused", side_effect=RuntimeError("boom")), \
             mock.patch.object(alerts_pause, "is_email_paused", side_effect=RuntimeError("boom")):
            cam_sup = camera_report.trigger_vigilant_repost(reason="test_pause_err", include_pdf=False)
            assert cam_sup["suppressed_by_pause"] is True and cam_sup["channels_sent"] == []
            em_sup = daily_company_reports._send_html_email_smtp_or_resend([], "s", "h", "", b"", "", b"", "co")
            assert em_sup.get("paused") is True and em_sup.get("sent_to") == []
            tg_sup = daily_company_reports._send_telegram_report_and_pdf("txt", "", b"")
            assert tg_sup and tg_sup[0].get("suppressed_by_pause") is True
            with mock.patch.object(daily_brief_pusher, "build_brief", return_value={"summary_text_es": "hi"}):
                br_sup = daily_brief_pusher.dispatch_brief()
                assert (br_sup.get("receipts") or {}).get("paused") is True

    # P0-C: SMS draft approval routes to SMS only, persists 'failed' on rejection, blocks double-approve
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        d_db = str(Path(tmp) / "drafts.db")
        with mock.patch.object(text_messaging, "ensure_seeded", lambda: None), \
             mock.patch.object(text_messaging, "_dispatch_via_telegram_bot", side_effect=AssertionError("SMS draft must NOT call Telegram!")), \
             mock.patch.object(text_messaging, "_dispatch_via_telnyx_sms", return_value={"provider": "telnyx_sms_v2", "delivered": False, "error": "rejected"}):
            dr = text_messaging.create_outgoing_text_draft("Juan", "Hola", to_phone="+13055550101", channel="sms", auto_send=False, db_path=d_db)
            assert dr["ok"] is True and dr["status"] == "drafted"
            ap = text_messaging.approve_text_draft(dr["id"], db_path=d_db)
            assert ap["ok"] is False and ap["status"] == "failed" and ap["channel"] == "sms"
            conn = sqlite3.connect(d_db)
            st_after = conn.execute("SELECT status FROM text_messages WHERE id=?", (dr["id"],)).fetchone()[0]
            conn.close()
            assert st_after == "failed"

    # P0-B + H3: zero CallDuration 45 fallback, zero pocketscribe.online in server & demo.html
    vce_src = Path(voice_calls_engine.__file__).read_text(encoding="utf-8")
    dbp_src = Path(daily_brief_pusher.__file__).read_text(encoding="utf-8")
    demo_html_src = (Path(__file__).resolve().parent.parent / "mock" / "demo.html").read_text(encoding="utf-8")
    assert "pocketscribe.online" not in vce_src
    assert "pocketscribe.online" not in dbp_src
    assert "pocketscribe.online" not in demo_html_src
    assert "dur_sec or 45" not in vce_src

    # C3 strict: approve_and_send in mode B and mode D return blocked_by_mode without leaving READY_TO_SEND approvals
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        orig_db, orig_schema = comms_brain.DB, comms_brain._SCHEMA_DONE
        try:
            comms_brain.DB = str(Path(tmp) / "cb2.db")
            comms_brain._SCHEMA_DONE = False
            comms_brain.set_mode("t_b", "B")
            comms_brain.ingest("gmail", "in", "a@b.com", "Necesito ayuda por favor?", msg_id="m1", thread_id="th1")
            dr2 = comms_brain.create_draft("th1", channel="gmail", tenant="t_b")
            res_b = comms_brain.approve_and_send(dr2["draft_id"], approver="qa", tenant="t_b")
            assert res_b.get("ok") is False and res_b.get("status") == "blocked_by_mode"
            assert comms_brain.get_mode("t_b") == "B"
            tl = comms_brain.draft_timeline(dr2["draft_id"])
            assert len(tl["approvals"]) == 0, f"Unexpected approval left behind: {tl['approvals']}"

            # P1-2: Mode D also leaves 0 valid approvals
            comms_brain.set_mode("t_b", "D")
            res_d = comms_brain.approve_and_send(dr2["draft_id"], approver="qa", tenant="t_b")
            assert res_d.get("ok") is False and res_d.get("status") == "blocked_by_mode"
            assert len(comms_brain.draft_timeline(dr2["draft_id"])["approvals"]) == 0
        finally:
            comms_brain.DB, comms_brain._SCHEMA_DONE = orig_db, orig_schema

    # C5: clean DB must NOT auto-seed fake voice calls without SEED_DEMO_DATA=1
    import os as _os
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        clean_db = Path(tmp) / "clean_calls.db"
        with mock.patch.dict(_os.environ, {"SEED_DEMO_DATA": ""}, clear=False):
            voice_calls_engine.init_voice_calls_db(clean_db)
            conn = sqlite3.connect(clean_db)
            assert conn.execute("SELECT COUNT(*) FROM voice_calls").fetchone()[0] == 0
            conn.close()

            # P1-1a: orphan webhook with no call_sid / call_id must NOT create task
            orph = voice_calls_engine.ingest_outbound_call_feedback(
                payload={"To": "+13055550177", "SpeechResult": "Hola"}, notify_ceo=True, db_path=clean_db
            )
            assert orph.get("unmatched") is True and orph.get("monitored_task_id") is None
            assert orph.get("twiml")

            # P1-1b: duplicate feedback with later verified duration_sec=23 updates duration cleanly
            fb_d1 = voice_calls_engine.ingest_outbound_call_feedback(
                payload={"CallSid": "SID-DUR", "To": "+13055550188", "SpeechResult": "Ok listo"}, notify_ceo=False, db_path=clean_db
            )
            fb_d2 = voice_calls_engine.ingest_outbound_call_feedback(
                payload={"CallSid": "SID-DUR", "To": "+13055550188", "SpeechResult": "Ok listo", "CallDuration": "23"}, notify_ceo=False, db_path=clean_db
            )
            assert fb_d2.get("duplicate") is True and fb_d2.get("duration_sec") == 23
            conn = sqlite3.connect(clean_db)
            assert conn.execute("SELECT duration_sec FROM voice_calls WHERE id=?", (fb_d1["call_id"],)).fetchone()[0] == 23
            conn.close()

    # P0-1: sync_telnyx_live_call_result must NOT match phone-only conversations
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        p_db = Path(tmp) / "poll.db"
        def _fake_tlx(method, path, key, payload=None):
            if "conversations?" in path:
                return {"data": [{"id": "conv-other", "metadata": {"to": "+17866575441", "call_sid": "SID-OTHER"}}]}
            if "recordings?" in path:
                return {"data": [{"id": "rec-other", "call_sid": "SID-OTHER", "download_urls": {"mp3": "https://example.com/b.mp3"}, "status": "completed"}]}
            return {"data": []}
        with mock.patch.object(voice_calls_engine, "get_telephony_status", return_value={"account_sid_or_key": "k", "auth_token_or_secret": "c"}), \
             mock.patch.object(voice_calls_engine, "_telnyx_api", side_effect=_fake_tlx):
            poll_r = voice_calls_engine.sync_telnyx_live_call_result(call_id=0, call_sid="SID-A", to_phone="+17866575441", db_path=p_db)
            assert not poll_r.get("recording_url") and not poll_r.get("recipient_answer")

    # P0-2 + P1-4: unsupported channel rejected; sent/accepted edits blocked; Telnyx SMS queued='accepted' -> finalized='delivered'
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        s_db = str(Path(tmp) / "sms_p1.db")
        with mock.patch.object(text_messaging, "ensure_seeded", lambda: None):
            bad_ch = text_messaging.send_text_message("+13055550101", "Hola", channel="whatsapp", db_path=s_db)
            assert bad_ch["ok"] is False and "unsupported_channel" in str(bad_ch.get("error"))
            with mock.patch.object(text_messaging, "_dispatch_via_telnyx_sms", return_value={"provider": "telnyx_sms_v2", "accepted": True, "delivered": False, "delivery_status": "accepted", "message_id": "TLX-MSG-1"}):
                ok_sms = text_messaging.send_text_message("+13055550101", "Hola", channel="sms", db_path=s_db)
                assert ok_sms["ok"] is True and ok_sms["status"] == "accepted" and ok_sms["delivery_confirmed"] is False
                edit_blk = text_messaging.update_text_draft(ok_sms["id"], "Tampered", db_path=s_db)
                assert edit_blk["ok"] is False and edit_blk["error"] == "cannot_edit_accepted"
                rec_fin = text_messaging.reconcile_telnyx_sms_status("TLX-MSG-1", "delivered", db_path=s_db)
                assert rec_fin["ok"] is True and rec_fin["status"] == "delivered"

    # P1-3 + P1-5 + Health SHA + H1 source/behavior checks
    ds_src = (Path(__file__).resolve().parent / "demo_server.py").read_text(encoding="utf-8")
    assert '"commit_sha": commit_sha' in ds_src and "/api/sms/telnyx_webhook" in ds_src
    assert 'webhook_base=body.get("webhook_base", "")' in ds_src
    assert 'res.get("twiml")' in ds_src
    cam_src = Path(camera_report.__file__).read_text(encoding="utf-8")
    assert "vt.get('people_tracked', 201)" not in cam_src and "vt.get('entries_total', 217)" not in cam_src
    import nexus_ingest
    ni_src = Path(nexus_ingest.__file__).read_text(encoding="utf-8")
    assert "sa_token_refresh_failed" in ni_src

    print("PASS: test_chatgpt_containment_fixes_c1_c3_h3_h4_h7")


def test_phase2_blockers_and_atomicity():
    """Verify ChatGPT a79dce6 P0/HIGH blockers + H5/H8/H11/L1 fixes in isolation."""
    import json, os, sqlite3, tempfile
    from pathlib import Path
    from unittest import mock

    import camera_report, daily_pdf, knowledge_store, nexus_ingest, text_messaging, voice_calls_engine, yellow_note_checklist

    # P0-A: SID-A must NOT match SID-AB; unresolved local query_call_id without SID quarantines cleanly
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        db = Path(tmp) / "p2_calls.db"
        def _fake_tlx(method, path, key, payload=None):
            if "conversations?" in path:
                return {"data": [{"id": "conv-ab", "call_sid": "SID-AB", "metadata": {"call_control_id": "SID-AB"}}]}
            if "recordings?" in path:
                return {"data": [{"id": "rec-ab", "call_sid": "SID-AB", "download_urls": {"mp3": "https://example.com/ab.mp3"}, "status": "completed"}]}
            return {"data": []}
        with mock.patch.dict(os.environ, {"SEED_DEMO_DATA": ""}, clear=False), \
             mock.patch.object(voice_calls_engine, "get_telephony_status", return_value={"account_sid_or_key": "k", "auth_token_or_secret": "c"}), \
             mock.patch.object(voice_calls_engine, "_telnyx_api", side_effect=_fake_tlx):
            res_poll = voice_calls_engine.sync_telnyx_live_call_result(call_id=0, call_sid="SID-A", to_phone="+17866575441", db_path=db)
            assert not res_poll.get("recording_url") and not res_poll.get("recipient_answer")
            # Unknown local query_call_id=9999 with no call_sid must quarantine with 0 tasks
            orph = voice_calls_engine.ingest_outbound_call_feedback(
                payload={"To": "+13055550177", "SpeechResult": "Hola"}, query_call_id=9999, notify_ceo=True, db_path=db
            )
            assert orph.get("unmatched") is True and orph.get("monitored_task_id") is None

    # P0-B + P0-C + P0-D: claim draft once, shared receipt writer across all 3 paths, monotonic terminal states + event dedupe + sig fail-closed
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        s_db = str(Path(tmp) / "p2_sms.db")
        send_count = []
        def _fake_sms(to_p, msg):
            send_count.append((to_p, msg))
            return {"provider": "telnyx_sms_v2", "accepted": True, "delivered": False, "delivery_status": "accepted", "message_id": f"TLX-{len(send_count)}"}
        with mock.patch.object(text_messaging, "ensure_seeded", lambda: None), \
             mock.patch.object(text_messaging, "_dispatch_via_telnyx_sms", side_effect=_fake_sms):
            # 1) Auto-sent draft writes receipt and reconciles
            auto_r = text_messaging.create_outgoing_text_draft("Juan", "Auto", to_phone="+13055550111", channel="sms", auto_send=True, db_path=s_db)
            assert auto_r["ok"] is True and auto_r["status"] == "accepted"
            rec_auto = text_messaging.reconcile_telnyx_sms_status("TLX-1", "delivered", event_id="EV-1", db_path=s_db)
            assert rec_auto["ok"] is True and rec_auto["status"] == "delivered"

            # 2) Draft approved twice -> strictly 1 send + receipt written + reconciles
            dr_r = text_messaging.create_outgoing_text_draft("Juan", "Appr", to_phone="+13055550111", channel="sms", auto_send=False, db_path=s_db)
            ap1 = text_messaging.approve_text_draft(dr_r["id"], db_path=s_db)
            ap2 = text_messaging.approve_text_draft(dr_r["id"], db_path=s_db)
            assert ap1["ok"] is True and ap1["status"] == "accepted"
            assert ap2["ok"] is False and ap2.get("duplicate") is True
            assert len(send_count) == 2

            rec_ap = text_messaging.reconcile_telnyx_sms_status("TLX-2", "delivered", event_id="EV-2", db_path=s_db)
            assert rec_ap["ok"] is True and rec_ap["status"] == "delivered"

            # 3) Late 'sent' event must NOT revert 'delivered' -> 'accepted'; duplicate event_id ignored
            stale = text_messaging.reconcile_telnyx_sms_status("TLX-2", "sent", event_id="EV-3", db_path=s_db)
            assert stale.get("ignored_stale") is True and stale["status"] == "delivered"
            dup_ev = text_messaging.reconcile_telnyx_sms_status("TLX-2", "delivered", event_id="EV-2", db_path=s_db)
            assert dup_ev.get("duplicate") is True

            # 4) Signature enforcement fails closed when TELNYX_PUBLIC_KEY is set and headers missing
            with mock.patch.dict(os.environ, {"TELNYX_PUBLIC_KEY": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="}, clear=False), \
                 mock.patch.object(text_messaging, "_load_env_map", return_value={"TELNYX_PUBLIC_KEY": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="}):
                ok_sig, reason = text_messaging.verify_telnyx_webhook_signature(b"{}", {})
                assert ok_sig is False and "missing" in reason

    # HIGH-C5: knowledge_store.ensure_demo_knowledge_seeded inserts 0 rows without SEED_DEMO_DATA=1
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        orig_kdb, orig_ks = knowledge_store.DB, getattr(knowledge_store, "_SCHEMA_DONE", False)
        try:
            knowledge_store.DB = str(Path(tmp) / "k_empty.db")
            if hasattr(knowledge_store, "_SCHEMA_DONE"):
                knowledge_store._SCHEMA_DONE = False
            with mock.patch.dict(os.environ, {"SEED_DEMO_DATA": ""}, clear=False):
                knowledge_store.ensure_demo_knowledge_seeded()
                assert len(knowledge_store.list_items("notes")) == 0
                assert len(knowledge_store.list_items("meetings")) == 0
                assert len(knowledge_store.list_items("emails")) == 0
        finally:
            knowledge_store.DB = orig_kdb
            if hasattr(knowledge_store, "_SCHEMA_DONE"):
                knowledge_store._SCHEMA_DONE = orig_ks

    # HIGH-C6 + HIGH-H1 source/behavior guards
    pdf_src = Path(daily_pdf.__file__).read_text(encoding="utf-8")
    assert '"live_signal_channels": 53' not in pdf_src
    cam_src = Path(camera_report.__file__).read_text(encoding="utf-8")
    assert 'company_name="55 CÁMARAS VIGILANT MODE"' not in cam_src
    with mock.patch.object(nexus_ingest, "NEW_NEXUS_WEB_API_KEY", ""):
        try:
            nexus_ingest._firestore_run_query("leads", bearer_token="")
            raise AssertionError("Expected RuntimeError when both bearer and key are empty")
        except RuntimeError as exc:
            assert "sa_credentials_required" in str(exc)

    # H11: Atomic approve_and_close_item rolls back closure completely if audit insert fails
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        y_db = str(Path(tmp) / "yn_atomic.db")
        c = sqlite3.connect(y_db)
        c.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, title TEXT, status TEXT, done REAL)")
        c.execute("INSERT INTO tasks (id, title, status, done) VALUES ('T1', 'Tarea Test', 'open', 0)")
        c.commit(); c.close()
        it = yellow_note_checklist.add_checklist_item("T1", "Revisar contrato", db_path=y_db)
        iid = it["items"][0]["item_id"]
        with mock.patch.object(yellow_note_checklist, "_insert_audit_in_tx", side_effect=RuntimeError("audit_disk_full")):
            fail_cl = yellow_note_checklist.approve_and_close_item(iid, actor="CEO", db_path=y_db)
            assert fail_cl["ok"] is False and "atomic_close_failed" in fail_cl["error"]
        c = sqlite3.connect(y_db)
        arch = c.execute("SELECT archived FROM task_checklists WHERE item_id=?", (iid,)).fetchone()[0]
        c.close()
        assert arch == 0, f"Expected rollback (archived=0), got {arch}"
        ok_cl = yellow_note_checklist.approve_and_close_item(iid, actor="CEO", db_path=y_db)
        assert ok_cl["ok"] is True and ok_cl.get("audit_event_id"), f"ok_cl failed: {ok_cl}"

    # H5 + H8 + L1 contracts
    ds_src = (Path(__file__).resolve().parent / "demo_server.py").read_text(encoding="utf-8")
    assert "send_response(206)" in ds_src and "Accept-Ranges" in ds_src and "self._send(202," in ds_src
    cw_src = (Path(__file__).resolve().parent.parent / "widgets" / "clean-workspace-ui.js").read_text(encoding="utf-8")
    assert "calc(100vh - 300px)" in cw_src

    print("PASS: test_phase2_blockers_and_atomicity")


def test_batch3_bd5f60c_fixes():
    """Verify all 8 Batch 3 fixes from ChatGPT bd5f60c audit with real behavior checks."""
    import sqlite3
    import threading
    import zlib
    from concurrent.futures import Future
    from unittest import mock

    import audit_ledger
    import buildingapp_ingest
    import cameras
    import ceo_action_brain
    import comms_brain
    import daily_pdf
    import demo_server
    import ga4_ingest
    import google_workspace
    import jefesito
    import nexus_ingest
    import text_messaging
    import unitec_ingest
    import voice_calls_engine
    import yellow_note_checklist

    # 1. P0 (C6): Offline PDF generation emits zero fabricated 53/55, 96.4%, or '100% Real En Vivo'
    import knowledge_store
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        pdf_db = os.path.join(td, "pdf_iso.db")
        pdf_path = os.path.join(td, "offline_ceo.pdf")
        orig_jdb, orig_kdb, orig_env_db = jefesito.DB, knowledge_store.DB, os.environ.get("MC_DB_PATH")
        try:
            jefesito.DB = pdf_db
            knowledge_store.DB = pdf_db
            os.environ["MC_DB_PATH"] = pdf_db
            with mock.patch.object(unitec_ingest, "summary", return_value={}), \
                 mock.patch.object(buildingapp_ingest, "summary", return_value={}), \
                 mock.patch.object(ga4_ingest, "fetch_live_ga4", return_value={"live": False, "property_id": "543661675"}), \
                 mock.patch.object(cameras, "status", side_effect=RuntimeError("offline")), \
                 mock.patch.object(jefesito, "get_live_weather", return_value={"miami": {"temp_f": "N/D", "temp_c": "N/D", "cond_es": "N/D", "humidity": "N/D"}, "colombia": {"temp_c": "N/D", "temp_f": "N/D", "cond_es": "N/D", "humidity": "N/D"}, "timezones": jefesito.get_south_america_timezones()}), \
                 mock.patch.object(ceo_action_brain, "list_reminders", return_value=[]), \
                 mock.patch.object(comms_brain, "needs_reply_queue", return_value=[]):
                built = daily_pdf.build(pdf_path, lang="es")
        finally:
            jefesito.DB = orig_jdb
            knowledge_store.DB = orig_kdb
            if orig_env_db is None:
                os.environ.pop("MC_DB_PATH", None)
            else:
                os.environ["MC_DB_PATH"] = orig_env_db
        import base64
        raw_bytes = Path(built).read_bytes()
        extracted_chunks = [raw_bytes.decode("latin-1", errors="ignore")]
        decoded_streams = 0
        for m in re.finditer(rb"stream\r?\n(.*?)endstream", raw_bytes, flags=re.S):
            blob = m.group(1).strip()
            try:
                if b"~>" in blob:
                    decoded = zlib.decompress(base64.a85decode(blob, adobe=True))
                else:
                    decoded = zlib.decompress(blob)
                extracted_chunks.append(decoded.decode("latin-1", errors="ignore"))
                decoded_streams += 1
            except Exception:
                pass
        assert decoded_streams >= 3, f"Expected >=3 decoded PDF streams, got {decoded_streams}"
        full_txt = "\n".join(extracted_chunks)
        for forbidden in ("53/55", "96.4%", "100% Real En Vivo", "11.04 TB", "8/8", "16/16", "29/29", "8 C\\341maras USA"):
            assert forbidden not in full_txt, f"Forbidden hardcoded text found in offline PDF: {forbidden}"
        assert "No disponible" in full_txt and "N/D" in full_txt and "Sin telemetr" in full_txt

    # 2. P0: Conflicting query_call_id vs call_sid rejected with 0 side effects
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        v_db = Path(td) / "vc_conflict.db"
        voice_calls_engine.init_voice_calls_db(v_db)
        c = sqlite3.connect(str(v_db))
        c.execute("INSERT INTO voice_calls (id, company, contact_name, to_phone, direction, objective, status, transcript_text, provider_call_sid, created_at) VALUES (1, 'unitec', 'A', '+13050000001', 'outbound', 'Test A', 'in_progress', '', 'SID-A', '2026-12-19T12:00:00Z')")
        c.execute("INSERT INTO voice_calls (id, company, contact_name, to_phone, direction, objective, status, transcript_text, provider_call_sid, created_at) VALUES (2, 'unitec', 'B', '+13050000002', 'outbound', 'Test B', 'in_progress', '', 'SID-B', '2026-12-19T12:01:00Z')")
        c.commit(); c.close()
        cf = voice_calls_engine.ingest_outbound_call_feedback(
            {
                "call_sid": "SID-B",
                "status": "completed",
                "transcript": "WRONG CALL TRANSCRIPT",
                "duration_sec": 30,
            },
            query_call_id=1,
            notify_ceo=False,
            db_path=v_db,
        )
        assert cf["ok"] is False and cf.get("conflict") is True and cf.get("unmatched") is True
        cf2 = voice_calls_engine.ingest_outbound_call_feedback(
            {
                "call_sid": "SID-UNKNOWN",
                "status": "completed",
                "transcript": "WRONG SID FOR CALL 1",
                "duration_sec": 15,
            },
            query_call_id=1,
            notify_ceo=False,
            db_path=v_db,
        )
        assert cf2["ok"] is False and cf2.get("conflict") is True and cf2.get("unmatched") is True
        c = sqlite3.connect(str(v_db))
        t1 = c.execute("SELECT transcript_text, status FROM voice_calls WHERE id=1").fetchone()
        t2 = c.execute("SELECT transcript_text, status FROM voice_calls WHERE id=2").fetchone()
        c.close()
        assert t1 == ("", "in_progress") and t2 == ("", "in_progress")

    # 3. P0: Early SMS webhook queued (not prematurely marked duplicate) + reconciled on mapping commit + REQUIRE_TELNYX_WEBHOOK_SIG=1
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        s_db = os.path.join(td, "sms_early.db")
        c = sqlite3.connect(s_db)
        c.execute(
            """CREATE TABLE IF NOT EXISTS text_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                status TEXT DEFAULT 'pending'
            )"""
        )
        c.execute("INSERT INTO text_messages (id, status) VALUES (7, 'accepted')")
        c.commit(); c.close()
        early = text_messaging.reconcile_telnyx_sms_status("TLX-EARLY", "delivered", event_id="EV-EARLY-1", db_path=s_db)
        assert early["ok"] is False and early.get("queued_pending_receipt") is True
        c = sqlite3.connect(s_db)
        try:
            eff = text_messaging._record_sms_receipt(c, "TLX-EARLY", 7, "accepted")
            c.commit()
            st_db = c.execute("SELECT status FROM text_messages WHERE id=7").fetchone()[0]
        finally:
            c.close()
        assert eff == "delivered" and st_db == "delivered"
        # Retry after commit IS now a duplicate
        dup = text_messaging.reconcile_telnyx_sms_status("TLX-EARLY", "delivered", event_id="EV-EARLY-1", db_path=s_db)
        assert dup.get("duplicate") is True
        # Fail-closed when REQUIRE_TELNYX_WEBHOOK_SIG=1 and TELNYX_PUBLIC_KEY missing
        with mock.patch.dict(os.environ, {"REQUIRE_TELNYX_WEBHOOK_SIG": "1", "TELNYX_PUBLIC_KEY": ""}, clear=False), \
             mock.patch.object(text_messaging, "_load_env_map", return_value={"REQUIRE_TELNYX_WEBHOOK_SIG": "1"}):
            ok_req, rsn_req = text_messaging.verify_telnyx_webhook_signature(b"{}", {})
            assert ok_req is False and "missing_telnyx_public_key" in rsn_req

    # 4. P1 (H1): _firestore_run_query enforces REQUIRE_NEXUS_SA=1 directly
    with mock.patch.dict(os.environ, {"REQUIRE_NEXUS_SA": "1"}, clear=False), \
         mock.patch.object(nexus_ingest, "NEW_NEXUS_WEB_API_KEY", "AIzaFakeKeyPresent"):
        try:
            nexus_ingest._firestore_run_query("leads", bearer_token="")
            raise AssertionError("Expected RuntimeError when REQUIRE_NEXUS_SA=1 without bearer token")
        except RuntimeError as exc:
            assert "sa_credentials_required" in str(exc)

    # 5. P1 (H11): Idempotent repeated close (1 audit row) + stale restore rejected + atomic restore audit row
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        h_db = os.path.join(td, "h11_idem.db")
        c = sqlite3.connect(h_db)
        c.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, title TEXT, status TEXT, done REAL)")
        c.execute("INSERT INTO tasks (id, title, status, done) VALUES ('T9', 'Test H11', 'open', 0)")
        c.commit(); c.close()
        it = yellow_note_checklist.add_checklist_item("T9", "Firmar anexo", db_path=h_db)
        iid = it["items"][0]["item_id"]
        cl1 = yellow_note_checklist.approve_and_close_item(iid, actor="CEO", db_path=h_db)
        cl2 = yellow_note_checklist.approve_and_close_item(iid, actor="CEO", db_path=h_db)
        assert cl1["ok"] is True and cl2.get("already_closed") is True
        c = sqlite3.connect(h_db)
        n_aud = c.execute("SELECT COUNT(*) FROM mc_audit_events WHERE category='approved_closed' AND entity_id=?", (iid,)).fetchone()[0]
        c.close()
        assert n_aud == 1, f"Expected 1 audit row on repeated close, got {n_aud}"
        # Restore once works & writes restore_from_audit atomically; restoring again is rejected
        r1 = audit_ledger.restore_event(cl1["audit_event_id"], db_path=h_db)
        assert r1["ok"] is True and r1.get("restore_audit_event_id")
        r2 = audit_ledger.restore_event(cl1["audit_event_id"], db_path=h_db)
        assert r2["ok"] is False and r2["error"] == "event_already_restored"
        # Re-close creates newer event E2; trying to restore old E1 is rejected as stale (even if undone reset)
        cl3 = yellow_note_checklist.approve_and_close_item(iid, actor="CEO", db_path=h_db)
        c = sqlite3.connect(h_db)
        c.execute("UPDATE mc_audit_events SET undone=0 WHERE event_id=?", (cl1["audit_event_id"],))
        c.commit(); c.close()
        r_stale = audit_ledger.restore_event(cl1["audit_event_id"], db_path=h_db)
        assert r_stale["ok"] is False and r_stale["error"] == "stale_event_superseded"
        assert r_stale["newer_event_id"] == cl3["audit_event_id"]

    # 6. P1 (H8): Failed sync does not advance last_success_ts, and pending future keeps lock held until complete
    prev_ok_ts = demo_server._SYNC_JOB_STATE.get("last_success_ts", 0.0)
    try:
        demo_server._SYNC_JOB_STATE["last_success_ts"] = 1234.0
        demo_server._record_sync_outcomes({"ok": False, "errors": ["boom"]}, {"error": "imap down"})
        assert demo_server._SYNC_JOB_STATE["last_success_ts"] == 1234.0
        assert "boom" in demo_server._SYNC_JOB_STATE["last_error_by_source"]["gmail"]
        gate = threading.Event()
        slow_fut: Future = Future()
        acquired = demo_server._EMAIL_SYNC_LOCK.acquire(blocking=False)
        assert acquired is True
        demo_server._release_sync_lock_when_done([slow_fut])
        assert demo_server._EMAIL_SYNC_LOCK.acquire(blocking=False) is False, "Lock must stay held while worker future is still pending"
        slow_fut.set_result({"ok": True})
        for _ in range(40):
            if demo_server._EMAIL_SYNC_LOCK.acquire(blocking=False):
                demo_server._EMAIL_SYNC_LOCK.release()
                gate.set()
                break
            import time as _t; _t.sleep(0.05)
        assert gate.is_set(), "Lock watcher must release lock once future completes"
    finally:
        demo_server._SYNC_JOB_STATE["last_success_ts"] = prev_ok_ts

    # 7. P1 (H5) + P0 (/api/texts/send honest status) + P1 (L1 viewport dock fitter)
    ds_src = (Path(__file__).resolve().parent / "demo_server.py").read_text(encoding="utf-8")
    assert "send_response(416)" in ds_src and "Content-Range" in ds_src and "actual_st = str(s_out.get(\"status\")" in ds_src
    cw_src = (Path(__file__).resolve().parent.parent / "widgets" / "clean-workspace-ui.js").read_text(encoding="utf-8")
    assert "fitEmailListToViewportDock" in cw_src and "dockRect.top - paneRect.top - 14" in cw_src and "align-items: start" in cw_src
    print("PASS: test_batch3_bd5f60c_fixes")


def test_batch4_5afc886_fixes():
    """Verify all 6 Batch 4 P0/P1 fixes + P2 preview leak with real producers and concurrency."""
    import base64
    import sqlite3
    import threading
    import time as _t
    import urllib.error
    import urllib.request
    import zlib
    from concurrent.futures import Future
    from unittest import mock

    import audit_ledger
    import buildingapp_ingest
    import cameras
    import ceo_action_brain
    import daily_pdf
    import demo_server
    import google_workspace
    import jefesito
    import knowledge_store
    import spark_followup_engine as sfe
    import text_messaging
    import unitec_ingest
    import yellow_note_checklist

    # P0-1: Authoritative email confirmation + explicit blank draft rejection + zero false completion/followup
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        sfe_db = os.path.join(td, "p01_sfe.db")
        orig_sfe_db, orig_ks_db, orig_env_db = sfe.DB, knowledge_store.DB, os.environ.get("MC_DB_PATH")
        orig_sfe_schema = getattr(sfe, "_SCHEMA_READY", False)
        try:
            sfe.DB = sfe_db
            knowledge_store.DB = sfe_db
            os.environ["MC_DB_PATH"] = sfe_db
            sfe._SCHEMA_READY = False
            sc = sfe._con()
            sc.execute(
                "INSERT INTO spark_items (id, kind, fingerprint, title, summary, channel, target, draft_text, company, status, created_at, updated_at) "
                "VALUES ('SP-EMAIL-1', 'email_followup', 'email:1', 'Re: Test', 'Body', 'email', 'alice@example.com', 'Borrador guardado', 'unitec', 'pending', ?, ?)",
                (_t.time(), _t.time()),
            )
            sc.commit(); sc.close()

            # 1a) Provider refusal
            with mock.patch.object(ceo_action_brain, "draft_or_send_email", return_value={"ok": False, "sent_immediately": False, "draft_id": 1, "message": "SMTP rejected"}):
                fail_res = sfe.handle_item_action({"action": "approve_send", "kind": "email", "id": "SP-EMAIL-1", "channel": "email", "target": "alice@example.com", "draft_text": "Hola Alice"})
            assert fail_res["ok"] is False and fail_res["status"] == "failed" and fail_res["action"] == "failed"
            sc = sfe._con()
            sp_st = sc.execute("SELECT status FROM spark_items WHERE id='SP-EMAIL-1'").fetchone()[0]
            fu_cnt = sc.execute("SELECT COUNT(*) FROM followups").fetchone()[0]
            sc.close()
            assert sp_st == "pending" and fu_cnt == 0, f"Refusal must not complete task or arm followup (st={sp_st}, fu={fu_cnt})"

            # 1b) Explicit blank draft_text must NOT fall back to saved row draft_text
            with mock.patch.object(ceo_action_brain, "draft_or_send_email") as m_mail:
                blank_res = sfe.handle_item_action({"action": "approve_send", "kind": "email", "id": "SP-EMAIL-1", "channel": "email", "target": "alice@example.com", "draft_text": "   "})
            assert blank_res["ok"] is False and "empty" in blank_res["error"] and not m_mail.called

            # 1c) Confirmed provider success
            with mock.patch.object(ceo_action_brain, "draft_or_send_email", return_value={"ok": True, "sent_immediately": True, "draft_id": 2, "message": "Sent OK"}):
                ok_res = sfe.handle_item_action({"action": "approve_send", "kind": "email", "id": "SP-EMAIL-1", "channel": "email", "target": "alice@example.com", "draft_text": "Confirmado hoy"})
            assert ok_res["ok"] is True and ok_res["status"] == "sent" and ok_res.get("followup_id")
            sc = sfe._con()
            sp_st2 = sc.execute("SELECT status FROM spark_items WHERE id='SP-EMAIL-1'").fetchone()[0]
            sc.close()
            assert sp_st2 == "done"
        finally:
            sfe.DB = orig_sfe_db
            knowledge_store.DB = orig_ks_db
            sfe._SCHEMA_READY = orig_sfe_schema
            if orig_env_db is None:
                os.environ.pop("MC_DB_PATH", None)
            else:
                os.environ["MC_DB_PATH"] = orig_env_db

    # P0-2: Real producers + blocked network + fresh DB + SEED_DEMO_DATA=0 (zero October baselines, zero demo events, zero fake weather)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        p_db = os.path.join(td, "p02_fresh.db")
        pdf_out = os.path.join(td, "p02_offline.pdf")
        orig = (jefesito.DB, knowledge_store.DB, unitec_ingest.DB, buildingapp_ingest.DB, os.environ.get("MC_DB_PATH"), os.environ.get("SEED_DEMO_DATA"), knowledge_store._EV_DONE, knowledge_store._EV_DB_PATH)
        orig_w_ts, orig_w_data = jefesito._WEATHER_CACHE["ts"], jefesito._WEATHER_CACHE["data"]
        try:
            jefesito.DB = knowledge_store.DB = unitec_ingest.DB = buildingapp_ingest.DB = p_db
            os.environ["MC_DB_PATH"] = p_db
            os.environ["SEED_DEMO_DATA"] = "0"
            knowledge_store._EV_DONE = False
            knowledge_store._EV_DB_PATH = ""
            jefesito._WEATHER_CACHE["ts"] = 0
            jefesito._WEATHER_CACHE["data"] = None
            with mock.patch.object(urllib.request, "urlopen", side_effect=urllib.error.URLError("blocked")), \
                 mock.patch.object(unitec_ingest, "_sync_firestore_escalations", return_value=None), \
                 mock.patch.object(cameras, "status", side_effect=RuntimeError("offline")):
                assert len(knowledge_store.list_events()) == 0, "Fresh DB with SEED_DEMO_DATA=0 must yield 0 events"
                built = daily_pdf.build(pdf_out, lang="es")
            raw_b = Path(built).read_bytes()
            chunks = []
            for m in re.finditer(rb"stream\r?\n(.*?)endstream", raw_b, flags=re.S):
                blob = m.group(1).strip()
                try:
                    chunks.append(zlib.decompress(base64.a85decode(blob, adobe=True) if b"~>" in blob else blob).decode("latin-1", errors="ignore"))
                except Exception:
                    pass
            assert len(chunks) >= 3
            txt = "\n".join(chunks)
            pdf_text = " ".join(re.findall(r"\(([^()]*(?:\\.[^()]*)*)\)\s*Tj", txt))
            # Check raw text stream operators (so PDF layout coords like `130.5 cm` never false-positive)
            for banned in ("4,665", "4665", "98.7%", "130", "81\\260F", "23\\260C", "21\\260C", "Despachado autom", "Snapshot verificado", "53/55", "96.4%"):
                assert banned not in pdf_text, f"Banned preset/false string in fresh offline PDF text: {banned}"
            assert "No disponible" in pdf_text and "N/D" in pdf_text and ("PAUSADOS" in txt or "PAUSADO" in txt or "Env\\355os" in txt)
        finally:
            jefesito.DB, knowledge_store.DB, unitec_ingest.DB, buildingapp_ingest.DB, env_db, env_sd, knowledge_store._EV_DONE, knowledge_store._EV_DB_PATH = orig
            jefesito._WEATHER_CACHE["ts"], jefesito._WEATHER_CACHE["data"] = orig_w_ts, orig_w_data
            if env_db is None: os.environ.pop("MC_DB_PATH", None)
            else: os.environ["MC_DB_PATH"] = env_db
            if env_sd is None: os.environ.pop("SEED_DEMO_DATA", None)
            else: os.environ["SEED_DEMO_DATA"] = env_sd

    # P0-3: SMS early failure/delivered across ALL 3 send paths + 10x concurrent BEGIN IMMEDIATE race test
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        s_db = os.path.join(td, "p03_sms.db")
        orig_tm_seed = getattr(text_messaging, "ensure_seeded", None)
        with mock.patch.object(text_messaging, "ensure_seeded", return_value=None):
            # Path A: create_outgoing_text_draft(auto_send=True) with early failure
            text_messaging.reconcile_telnyx_sms_status("TLX-E-FAIL-1", "delivery_failed", event_id="EV-EF-1", db_path=s_db)
            with mock.patch.object(text_messaging, "_dispatch_via_telnyx_sms", return_value={"accepted": True, "delivered": False, "message_id": "TLX-E-FAIL-1"}):
                r_auto = text_messaging.create_outgoing_text_draft("Juan", "Hola", to_phone="+13055550101", channel="sms", auto_send=True, db_path=s_db)
            assert r_auto["ok"] is False and r_auto["status"] == "failed" and r_auto["delivery_confirmed"] is False

            # Path B: send_text_message with early failure AND early delivered
            text_messaging.reconcile_telnyx_sms_status("TLX-E-FAIL-2", "failed", event_id="EV-EF-2", db_path=s_db)
            with mock.patch.object(text_messaging, "_dispatch_via_telnyx_sms", return_value={"accepted": True, "delivered": False, "message_id": "TLX-E-FAIL-2"}):
                r_dir_f = text_messaging.send_text_message("+13055550101", "Hola 2", channel="sms", db_path=s_db)
            assert r_dir_f["ok"] is False and r_dir_f["status"] == "failed" and r_dir_f["delivery_confirmed"] is False

            text_messaging.reconcile_telnyx_sms_status("TLX-E-OK-2", "delivered", event_id="EV-EO-2", db_path=s_db)
            with mock.patch.object(text_messaging, "_dispatch_via_telnyx_sms", return_value={"accepted": True, "delivered": False, "message_id": "TLX-E-OK-2"}):
                r_dir_ok = text_messaging.send_text_message("+13055550101", "Hola ok", channel="sms", db_path=s_db)
            assert r_dir_ok["ok"] is True and r_dir_ok["status"] == "delivered" and r_dir_ok["delivery_confirmed"] is True

            # Path C: approve_text_draft with early failure (inbound must NOT become 'replied')
            d_in = sqlite3.connect(s_db)
            d_in.execute("INSERT INTO text_messages (company, channel, direction, contact_name, contact_phone, chat_type, message_text, ai_draft_reply, status, ts) VALUES ('unitec', 'sms', 'in', 'Ana', '+13055550102', 'direct', 'Info?', 'Te envío info', 'drafted', ?)", (_t.time(),))
            in_id = d_in.execute("SELECT last_insert_rowid()").fetchone()[0]
            d_in.commit(); d_in.close()
            text_messaging.reconcile_telnyx_sms_status("TLX-E-FAIL-3", "undelivered", event_id="EV-EF-3", db_path=s_db)
            with mock.patch.object(text_messaging, "_dispatch_via_telnyx_sms", return_value={"accepted": True, "delivered": False, "message_id": "TLX-E-FAIL-3"}):
                r_app_f = text_messaging.approve_text_draft(in_id, db_path=s_db)
            assert r_app_f["ok"] is False and r_app_f["status"] == "failed" and r_app_f["delivery_confirmed"] is False
            chk = sqlite3.connect(s_db)
            in_st = chk.execute("SELECT status FROM text_messages WHERE id=?", (in_id,)).fetchone()[0]
            chk.close()
            assert in_st == "failed", f"Inbound message must be 'failed' after early failure, got {in_st}"

            # Controlled 10x concurrent race: webhook vs _record_sms_receipt
            for i in range(10):
                mid = f"TLX-RACE-{i}"
                c_r = sqlite3.connect(s_db)
                c_r.execute("INSERT INTO text_messages (company, channel, direction, contact_name, contact_phone, chat_type, message_text, ai_draft_reply, status, ts) VALUES ('unitec', 'sms', 'out', 'Race', '+13055550199', 'direct', 'Hi', '', 'accepted', ?)", (_t.time(),))
                tid = c_r.execute("SELECT last_insert_rowid()").fetchone()[0]
                c_r.commit(); c_r.close()
                bar = threading.Barrier(2)
                def _wh():
                    bar.wait()
                    text_messaging.reconcile_telnyx_sms_status(mid, "delivered", event_id=f"EV-RACE-{i}", db_path=s_db)
                def _snd():
                    bar.wait()
                    cs = text_messaging._db(s_db)
                    try:
                        text_messaging._ensure_sms_tables(cs)
                        cs.execute("BEGIN IMMEDIATE")
                        text_messaging._record_sms_receipt(cs, mid, tid, "accepted")
                        cs.commit()
                    finally:
                        cs.close()
                t1, t2 = threading.Thread(target=_wh), threading.Thread(target=_snd)
                t1.start(); t2.start(); t1.join(); t2.join()
                c_r = sqlite3.connect(s_db)
                pend = c_r.execute("SELECT COUNT(*) FROM sms_pending_webhook_events WHERE provider_msg_id=?", (mid,)).fetchone()[0]
                st_m = c_r.execute("SELECT status FROM text_messages WHERE id=?", (tid,)).fetchone()[0]
                st_r = c_r.execute("SELECT status FROM sms_provider_receipts WHERE provider_msg_id=?", (mid,)).fetchone()[0]
                c_r.close()
                assert pend == 0 and st_m == "delivered" and st_r == "delivered", f"Race failed iter {i}: pend={pend} m={st_m} r={st_r}"

    # P1-2: H8 waiting_credentials and empty extra dict must NOT advance success timestamps
    prev_ok = demo_server._SYNC_JOB_STATE["last_success_ts"]
    prev_ex = demo_server._SYNC_JOB_STATE["last_success_by_source"]["extra"]
    try:
        demo_server._SYNC_JOB_STATE["last_success_ts"] = 555.0
        demo_server._SYNC_JOB_STATE["last_success_by_source"]["extra"] = 666.0
        demo_server._record_sync_outcomes({"ok": True, "status": "waiting_credentials", "errors": []}, {})
        assert demo_server._SYNC_JOB_STATE["last_success_ts"] == 555.0
        assert demo_server._SYNC_JOB_STATE["last_success_by_source"]["extra"] == 666.0
    finally:
        demo_server._SYNC_JOB_STATE["last_success_ts"] = prev_ok
        demo_server._SYNC_JOB_STATE["last_success_by_source"]["extra"] = prev_ex

    # P1-3: H11 child restore rejected when parent closed newer; valid parent restore clears done=0 & preserves prior child states
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        h_db = os.path.join(td, "p13_h11.db")
        c = sqlite3.connect(h_db)
        c.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, title TEXT, status TEXT, done REAL)")
        c.execute("INSERT INTO tasks (id, title, status, done) VALUES ('TP', 'Parent Task', 'open', 0)")
        c.commit(); c.close()
        a1 = yellow_note_checklist.add_checklist_item("TP", "Child 1", db_path=h_db)
        c1_id = a1["items"][0]["item_id"]
        a2 = yellow_note_checklist.add_checklist_item("TP", "Child 2", db_path=h_db)
        c2_id = [x["item_id"] for x in a2["items"] if x["item_id"] != c1_id][0]
        cl_c1 = yellow_note_checklist.approve_and_close_item(c1_id, actor="CEO", db_path=h_db)
        cl_tp = yellow_note_checklist.approve_and_close_task("TP", actor="CEO", db_path=h_db)
        c = sqlite3.connect(h_db)
        done_ts = c.execute("SELECT done FROM tasks WHERE id='TP'").fetchone()[0]
        c.close()
        assert done_ts > 0
        # Trying to restore child C1 after parent TP closed must fail cleanly with zero writes
        r_child_stale = audit_ledger.restore_event(cl_c1["audit_event_id"], db_path=h_db)
        assert r_child_stale["ok"] is False and r_child_stale["error"] == "parent_task_closed_newer"
        c = sqlite3.connect(h_db)
        p_st, p_done = c.execute("SELECT status, done FROM tasks WHERE id='TP'").fetchone()
        c.close()
        assert p_st == "done" and p_done == done_ts
        # Valid parent restore clears done=0, reopens C2, and keeps previously closed C1 archived=1
        r_par = audit_ledger.restore_event(cl_tp["audit_event_id"], db_path=h_db)
        assert r_par["ok"] is True
        c = sqlite3.connect(h_db)
        p_st2, p_done2 = c.execute("SELECT status, done FROM tasks WHERE id='TP'").fetchone()
        c1_arch = c.execute("SELECT archived FROM task_checklists WHERE item_id=?", (c1_id,)).fetchone()[0]
        c2_arch = c.execute("SELECT archived FROM task_checklists WHERE item_id=?", (c2_id,)).fetchone()[0]
        c.close()
        assert p_st2 == "pending" and p_done2 == 0 and c1_arch == 1 and c2_arch == 0

    # P1-1 + P0-1 frontend contracts & P2 Zillow preview leak cleanup
    cw_src = Path(ROOT, "widgets", "clean-workspace-ui.js").read_text(encoding="utf-8")
    assert "selectedEmailKey" in cw_src and "emailDraftEdits" in cw_src and "replyBox.oninput" in cw_src
    assert ") || {}).value || sel.draft" not in cw_src
    zillow_clean = google_workspace.clean_email_preview("table, td, tr, div, font, 96 Your home estimate is ready")
    assert "table, td" not in zillow_clean and "Your home estimate is ready" in zillow_clean
    print("PASS: test_batch4_5afc886_fixes")


def run_all():
    test_cross_device_bridge_smoke()
    test_local_companion_agent_dry_run_and_sandbox()
    test_frontend_ui_ux_standardization_and_ios_safety()
    test_audit_ledger_and_freefall_agent_flags()
    test_faster_voice_nexus_v2_and_followup_monitor()
    test_chatgpt_containment_fixes_c1_c3_h3_h4_h7()
    test_phase2_blockers_and_atomicity()
    test_batch3_bd5f60c_fixes()
    test_batch4_5afc886_fixes()
    print("ALL CROSS-DEVICE & UI/UX SMOKE TESTS PASSED (9/9)")


if __name__ == "__main__":
    run_all()
