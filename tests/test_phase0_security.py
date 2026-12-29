"""Phase 0 Security & Commercial-Readiness Regression Tests (`tests/test_phase0_security.py`)."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "site_agent"))


class TestPhase0Security(unittest.TestCase):
    def setUp(self):
        self._orig_env = dict(os.environ)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._orig_env)

    def test_mc_auth_sessions_and_rate_limit(self):
        import mc_auth

        os.environ["MC_EXPORT_TOKEN"] = "test-strong-token-123456"
        self.assertTrue(mc_auth.token_ok("test-strong-token-123456"))
        self.assertFalse(mc_auth.token_ok("wrong-token"))

        # Signed HttpOnly cookie verification
        cookie_val = mc_auth.create_session_cookie_value(actor="owner", tenant="t1", ttl_sec=3600)
        parsed = mc_auth.verify_session_cookie_value(cookie_val)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["tid"], "t1")
        # Tampered cookie rejected
        self.assertIsNone(mc_auth.verify_session_cookie_value(cookie_val[:-2] + "XX"))
        # Expired cookie rejected (construct a signed cookie whose exp is in the past)
        import base64, hashlib, hmac, json, time
        old_payload = json.dumps({"sub": "owner", "tid": "t1", "exp": int(time.time()) - 60}, separators=(",", ":")).encode("utf-8")
        p_b64 = base64.urlsafe_b64encode(old_payload).rstrip(b"=").decode("ascii")
        s_b64 = base64.urlsafe_b64encode(hmac.new(mc_auth._session_key(), p_b64.encode("ascii"), hashlib.sha256).digest()).rstrip(b"=").decode("ascii")
        self.assertIsNone(mc_auth.verify_session_cookie_value(f"{p_b64}.{s_b64}"))

        # Spoofed Referer/Origin/Host headers do NOT authenticate
        spoof_headers = {
            "Host": "evil.up.railway.app",
            "Referer": "https://la-jefatura-portal.vercel.app/",
            "Origin": "https://la-jefatura-portal.vercel.app",
        }
        self.assertFalse(mc_auth.request_authenticated(spoof_headers))
        self.assertTrue(mc_auth.is_remote(spoof_headers))

        # Valid Bearer / X-MC-Token / Cookie DO authenticate
        self.assertTrue(mc_auth.request_authenticated({"X-MC-Token": "test-strong-token-123456"}))
        self.assertTrue(mc_auth.request_authenticated({"Authorization": "Bearer test-strong-token-123456"}))
        self.assertTrue(mc_auth.request_authenticated({"Cookie": f"lj_session={cookie_val}"}))

        # Login brute-force lockout after 5 failures
        ip = "198.51.100.77"
        mc_auth.clear_login_failures(ip)
        for _ in range(5):
            allowed, _ = mc_auth.check_login_rate_limit(ip)
            self.assertTrue(allowed)
            mc_auth.record_login_failure(ip)
        allowed, retry = mc_auth.check_login_rate_limit(ip)
        self.assertFalse(allowed)
        self.assertGreater(retry, 0)
        mc_auth.clear_login_failures(ip)

    def test_ssrf_guard_blocks_internal_targets(self):
        import ssrf_guard

        bad_urls = [
            "http://127.0.0.1:8080/secret",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.1/admin",
            "http://192.168.1.1/",
            "http://100.64.0.1/internal",
            "http://localhost/api/health",
            "file:///etc/passwd",
            "javascript:alert(1)",
            "https://[::1]/",
        ]
        for u in bad_urls:
            with self.assertRaises(ssrf_guard.SSRFError, msg=f"Should block {u}"):
                ssrf_guard.validate_public_url(u)

        # Host suffix allowlist rejects spoofed domains
        with self.assertRaises(ssrf_guard.SSRFError):
            ssrf_guard.validate_public_url(
                "https://evil-telnyx.com/rec.mp3",
                allowed_schemes=("https",),
                allowed_host_suffixes=("telnyx.com", "twilio.com"),
            )

    def test_telnyx_webhook_fail_closed_by_default(self):
        import text_messaging

        os.environ.pop("TELNYX_PUBLIC_KEY", None)
        os.environ.pop("ALLOW_UNSIGNED_TELNYX_WEBHOOKS", None)
        ok, reason = text_messaging.verify_telnyx_webhook_signature(b"{}", {})
        self.assertFalse(ok)
        self.assertEqual(reason, "missing_telnyx_public_key")

        os.environ["ALLOW_UNSIGNED_TELNYX_WEBHOOKS"] = "1"
        ok2, reason2 = text_messaging.verify_telnyx_webhook_signature(b"{}", {})
        self.assertTrue(ok2)

    def test_whatsapp_webhook_challenge_fail_closed(self):
        import meta_whatsapp

        os.environ["META_WA_VERIFY_TOKEN"] = "secret-verify-tok"
        code, body = meta_whatsapp.verify_webhook({"hub.mode": ["subscribe"], "hub.verify_token": ["wrong"], "hub.challenge": ["abc"]})
        self.assertEqual(code, 403)
        code2, body2 = meta_whatsapp.verify_webhook({"hub.mode": ["subscribe"], "hub.verify_token": ["secret-verify-tok"], "hub.challenge": ["abc"]})
        self.assertEqual(code2, 200)
        self.assertEqual(body2, "abc")

    def test_telegram_blocks_unauthorized_command_execution(self):
        import telegram_inbound

        os.environ["TG_CHAT_ID"] = "111222333"
        upd = {
            "update_id": 1,
            "message": {
                "chat": {"id": 999000111, "type": "private"},
                "from": {"id": 999000111, "first_name": "Random", "last_name": "Stranger"},
                "text": "Llama a todos y manda un correo urgente",
            },
        }
        res = telegram_inbound.process_telegram_update(upd, ceo_chat_id="111222333", send_reply=False)
        self.assertIsNotNone(res)
        self.assertEqual(res["action"], "unauthorized_sender_ignored")

    def test_camera_cv_blocks_local_file_and_url_read(self):
        try:
            import camera_cv_engine
            self.assertIsNone(camera_cv_engine._decode_image_input("/etc/passwd"))
            self.assertIsNone(camera_cv_engine._decode_image_input(r"C:\Windows\System32\drivers\etc\hosts"))
            self.assertIsNone(camera_cv_engine._decode_image_input("http://169.254.169.254/latest/meta-data/"))
            self.assertIsNone(camera_cv_engine._decode_image_input("file:///etc/hosts"))
        except ModuleNotFoundError as exc:
            if exc.name not in ("cv2", "numpy"):
                raise
            # Verify source no longer contains local file read or URL fetch in _decode_image_input
            src = (ROOT / "server" / "camera_cv_engine.py").read_text(encoding="utf-8")
            fn_src = src.split("def _decode_image_input", 1)[1].split("\ndef ", 1)[0]
            self.assertNotIn("os.path.isfile", fn_src)
            self.assertNotIn("cv2.imread", fn_src)
            self.assertNotIn("urllib.request.urlopen", fn_src)
            self.assertIn("file://", fn_src)

    def test_remote_shell_disabled_by_default(self):
        import ceo_computer_agent

        os.environ.pop("ENABLE_REMOTE_SHELL", None)
        ok, out, _ = ceo_computer_agent.execute_command({"action_type": "run_shell", "params": {"command": "echo hacked"}})
        self.assertFalse(ok)
        self.assertIn("deshabilitado", out.lower())

    def test_voice_calls_disclosure_and_xml_escape(self):
        import voice_calls_engine

        esc = voice_calls_engine._xml_esc("a'b\"c<d>&e")
        self.assertNotIn("'", esc)
        self.assertNotIn('"', esc)
        self.assertIn("&apos;", esc)
        self.assertIn("&quot;", esc)
        self.assertIn("grabada", voice_calls_engine.RECORDING_DISCLOSURE_ES.lower())
        self.assertIn("inteligencia artificial", voice_calls_engine.RECORDING_DISCLOSURE_ES.lower())

    def test_sam3_license_and_unconditional_seed_guards(self):
        import sam3_tracker_engine
        import behavior_brain

        self.assertNotIn("Apache-2.0 / Meta Open Source", sam3_tracker_engine.SAM3_METADATA["license"])
        self.assertIn("Custom Meta SAM License", sam3_tracker_engine.SAM3_METADATA["license"])

        os.environ.pop("SEED_DEMO_DATA", None)
        os.environ.pop("ALLOW_WORKPLACE_BREAK_TRACKING", None)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            dbp = Path(td) / "clean.db"
            sam3_tracker_engine.init_sam3_db(dbp)
            import sqlite3
            conn = sqlite3.connect(dbp)
            try:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM sam3_object_traces").fetchone()[0], 0)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM sam3_person_roster").fetchone()[0], 0)
            finally:
                conn.close()

        behavior_brain._SEED_DONE = False
        # ensure_seeded returns immediately when SEED_DEMO_DATA is unset
        behavior_brain.ensure_seeded()
        self.assertTrue(behavior_brain._SEED_DONE)

    def test_unrelated_client_pii_removed(self):
        src = (ROOT / "server" / "ceo_action_brain.py").read_text(encoding="utf-8")
        for needle in ("doralurgent.com", "sunshinedental.com", "farmacialaesperanza.mx", "brickellortho.com"):
            self.assertNotIn(needle, src)
        comms_src = (ROOT / "server" / "comms_brain.py").read_text(encoding="utf-8")
        self.assertNotIn("medicalbillingmb.com", comms_src)
        wa_html = (ROOT / "mock" / "whatsapp_connect.html").read_text(encoding="utf-8")
        self.assertNotIn("0% Riesgo de Baneo", wa_html)


if __name__ == "__main__":
    unittest.main()
