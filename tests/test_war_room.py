"""Executive War Room & Muse Auto-Close Smoke + RBAC Security Tests (`tests/test_war_room.py`)."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "scripts"))


class TestWarRoomAndMuse(unittest.TestCase):
    def setUp(self):
        self._orig_env = dict(os.environ)
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = str(Path(self._tmp.name) / "wr_test.db")
        os.environ["MC_DB_PATH"] = self.db_path
        os.environ["MC_EXPORT_TOKEN"] = "ceo-master-secret-999"
        os.environ["OUTBOUND_EMAIL_ALERTS_PAUSED"] = "1"
        os.environ["OUTBOUND_AUTO_ALERTS_PAUSED"] = "1"

        import war_room_engine as wre
        import yellow_note_checklist as ync
        import unified_life_os as ulos
        import audit_ledger as al

        wre.init_db(self.db_path)
        ync._con(self.db_path).close()
        ulos._con(self.db_path).close()
        al._con(self.db_path).close()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._orig_env)
        self._tmp.cleanup()

    def test_schema_has_tenant_id_on_all_war_room_tables(self):
        conn = sqlite3.connect(self.db_path)
        try:
            for tbl in ("war_rooms", "room_invites", "board_stickies", "room_messages", "room_sessions"):
                cols = {r[1] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
                self.assertIn("tenant_id", cols, f"Missing tenant_id on {tbl}")
        finally:
            conn.close()

    def test_invite_rbac_and_revocation(self):
        import war_room_engine as wre
        import mc_auth

        r1 = wre.create_room("Sala A", db_path=self.db_path)
        r2 = wre.create_room("Sala B", db_path=self.db_path)
        self.assertTrue(r1["ok"] and r2["ok"])

        inv = wre.create_invite(r1["room_id"], "Carlos Méndez", role="staff", db_path=self.db_path)
        self.assertTrue(inv["ok"])
        self.assertIn("?invite=", inv["invite_url"])

        # Wrong room rejected
        self.assertFalse(wre.redeem_invite(r2["room_id"], inv["token"], db_path=self.db_path)["ok"])
        # Wrong token rejected
        self.assertFalse(wre.redeem_invite(r1["room_id"], "bad-token", db_path=self.db_path)["ok"])
        # Right room + token succeeds
        red = wre.redeem_invite(r1["room_id"], inv["token"], db_path=self.db_path)
        self.assertTrue(red["ok"])
        self.assertEqual(red["staff_name"], "Carlos Méndez")

        # Room cookie does NOT authenticate CEO request_authenticated()
        rc = mc_auth.create_room_session_cookie_value(r1["room_id"], red["invite_id"], red["staff_name"], "staff")
        self.assertFalse(mc_auth.request_authenticated({"Cookie": f"lj_room_session={rc}"}))
        parsed = mc_auth.get_room_session({"Cookie": f"lj_room_session={rc}"})
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["rid"], r1["room_id"])

        # Revocation takes effect immediately
        self.assertTrue(wre.verify_invite_active(r1["room_id"], red["invite_id"], db_path=self.db_path))
        wre.revoke_invite(r1["room_id"], red["invite_id"], db_path=self.db_path)
        self.assertFalse(wre.verify_invite_active(r1["room_id"], red["invite_id"], db_path=self.db_path))

    def test_miro_board_promote_and_muse_autoclose_to_memory(self):
        import war_room_engine as wre
        import unified_life_os as ulos

        room = wre.create_room("Operaciones Miami", auto_checkmark=True, db_path=self.db_path)
        rid = room["room_id"]

        s1 = wre.upsert_sticky(rid, "Enviar factura proveedor WPC", kind="idea", pos_x=80, pos_y=90, author_name="Carlos", author_role="staff", db_path=self.db_path)
        s2 = wre.upsert_sticky(rid, "Revisar cotización puertas", kind="action", pos_x=300, pos_y=90, author_name="CEO", author_role="ceo", db_path=self.db_path)
        self.assertTrue(s1["ok"] and s2["ok"])
        sid1 = s1["sticky"]["sticky_id"]
        sid2 = s2["sticky"]["sticky_id"]

        mv = wre.move_sticky(rid, sid1, 210, 140, db_path=self.db_path)
        self.assertTrue(mv["ok"] and mv["pos_x"] == 210)
        vt = wre.vote_sticky(rid, sid1, "Juan", db_path=self.db_path)
        self.assertIn("Juan", vt["votes"])

        # Delta sync returns only newer items
        delta = wre.get_room_state(rid, since_seq=s1["seq"], viewer_role="ceo", db_path=self.db_path)
        self.assertTrue(delta["is_delta"])
        self.assertTrue(any(x["sticky_id"] == sid1 for x in delta["stickies"]))

        # Promote both stickies to Yellow Note tasks
        p1 = wre.promote_sticky_to_task(rid, sid1, assigned_to="Carlos", channel="war_room", is_urgent=True, db_path=self.db_path)
        p2 = wre.promote_sticky_to_task(rid, sid2, assigned_to="Diana", channel="telegram", db_path=self.db_path)
        self.assertTrue(p1["ok"] and p2["ok"])
        self.assertTrue(p1["followup_id"].startswith("F-"))

        # Blocked reply does NOT auto-close
        blk = wre.evaluate_and_record_staff_answer(rid, p2["item_id"], "Diana", "Todavía no, está bloqueado por aduana", db_path=self.db_path)
        self.assertEqual(blk["classification"]["signal"], "blocked")
        self.assertFalse(blk["auto_closed"])

        # Completed reply DOES auto-close, stop follow-up, memorize, and point to next priority (Diana's blocked item!)
        done = wre.evaluate_and_record_staff_answer(rid, p1["item_id"], "Carlos", "Listo, ya envié la factura confirmada", db_path=self.db_path)
        self.assertEqual(done["classification"]["signal"], "completed")
        self.assertTrue(done["auto_closed"])
        self.assertTrue(done["memorized"])
        self.assertTrue(done["followup_closed"])
        self.assertEqual(done["muse_pulse"]["counts"]["blocked"], 1)
        self.assertEqual(done["muse_pulse"]["next_priority_item"]["item_id"], p2["item_id"])

        # Verify permanent executive_memory recorded the completed task
        mem = ulos.recall(space="business", query="factura", db_path=self.db_path)
        self.assertTrue(any("factura" in str(m.get("content", "")).lower() for m in mem))

        # Verify follow-up was closed & AUTO-CHASE=OFF
        conn = sqlite3.connect(self.db_path)
        try:
            row = conn.execute("SELECT status, notes FROM followups WHERE id=?", (p1["followup_id"],)).fetchone()
            self.assertEqual(row[0], "replied")
            self.assertIn("AUTO-CHASE=OFF", row[1])
        finally:
            conn.close()

    def test_call_consent_recording_transcription_and_dispatch(self):
        import war_room_engine as wre
        import unified_life_os as ulos

        room = wre.create_room("Reunión Semanal", db_path=self.db_path)
        rid = room["room_id"]

        # Must fail closed without consent
        no_con = wre.start_call_session(rid, mode="video", started_by="CEO", consent_accepted=False, db_path=self.db_path)
        self.assertFalse(no_con["ok"])
        self.assertEqual(no_con["error"], "consent_required")

        # Succeeds with consent
        ses = wre.start_call_session(rid, mode="video", started_by="CEO", consent_accepted=True, db_path=self.db_path)
        self.assertTrue(ses["ok"])
        sid = ses["session_id"]

        # Recording upload
        up = wre.save_recording_upload(rid, sid, b"WEBM_FAKE_HEADER_BYTES_1234567890", mime_type="video/webm", duration_sec=42, db_path=self.db_path)
        self.assertTrue(up["ok"])
        self.assertTrue(up["recording_url"].startswith(f"/api/rooms/{rid}/recordings/"))

        # Clean up uploaded test file afterward
        rec_file = Path(wre.RECORDINGS_ROOT) / rid / up["recording_file"]
        try:
            # Oversized upload rejected
            big = wre.save_recording_upload(rid, sid, b"0" * (wre.MAX_RECORDING_BYTES + 10), db_path=self.db_path)
            self.assertFalse(big["ok"])

            # Transcript extraction (deterministic fallback works even without live Gemini call)
            tr = "Decidimos lanzar la campaña el lunes. Carlos va a enviar el presupuesto urgente por WhatsApp. Diana debe confirmar la entrega en bodega."
            proc = wre.process_session_recording(rid, sid, transcript_override=tr, db_path=self.db_path)
            self.assertTrue(proc["ok"])
            self.assertEqual(proc["status"], "ready_for_approval")
            self.assertGreaterEqual(len(proc["tasks"]), 1)

            # Mode C dispatch (no email sent since recipient_emails=[] in unit test)
            disp = wre.approve_and_dispatch_session(rid, sid, send_email=False, send_texts=False, db_path=self.db_path)
            self.assertTrue(disp["ok"])
            self.assertEqual(disp["status"], "dispatched")
            self.assertTrue(disp["memorized"])
            self.assertGreaterEqual(len(disp["created_tasks"]), 1)

            mem = ulos.recall(space="business", query="Reunión", db_path=self.db_path)
            self.assertTrue(len(mem) >= 1)
        finally:
            if rec_file.exists():
                rec_file.unlink()
            if rec_file.parent.exists() and not any(rec_file.parent.iterdir()):
                rec_file.parent.rmdir()

    def test_http_rbac_smoke(self):
        import types
        if "edge_tts" not in sys.modules:
            sys.modules["edge_tts"] = types.ModuleType("edge_tts")
        if "reportlab" not in sys.modules:
            rl = types.ModuleType("reportlab")
            sys.modules["reportlab"] = rl
        orig_argv = list(sys.argv)
        sys.argv = ["demo_server.py", "0"]
        try:
            import demo_server
        finally:
            sys.argv = orig_argv
        import war_room_engine as wre

        room_a = wre.create_room("HTTP Sala A", db_path=self.db_path)
        room_b = wre.create_room("HTTP Sala B", db_path=self.db_path)
        inv = wre.create_invite(room_a["room_id"], "Laura Staff", db_path=self.db_path)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), demo_server.Handler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            def req(method, path, headers=None, data=None):
                hdrs = dict(headers or {})
                r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=hdrs, method=method)
                try:
                    with urllib.request.urlopen(r, timeout=10) as resp:
                        return resp.status, dict(resp.headers), resp.read().decode("utf-8", errors="replace")
                except urllib.error.HTTPError as he:
                    return he.code, dict(he.headers), he.read().decode("utf-8", errors="replace")

            # 1. Room HTML & JS widget serve 200
            st_html, _, body_html = req("GET", f"/room/{room_a['room_id']}")
            self.assertEqual(st_html, 200)
            self.assertIn("war-room-ui.js", body_html)
            st_js, _, body_js = req("GET", "/widgets/war-room-ui.js")
            self.assertEqual(st_js, 200)
            self.assertIn("renderMuse", body_js)

            # 2. Unauthenticated /api/rooms -> 401
            st_unauth, _, _ = req("GET", "/api/rooms")
            self.assertEqual(st_unauth, 401)

            # 3. Redeem staff invite -> gets HttpOnly lj_room_session cookie
            st_red, hdrs_red, _ = req(
                "POST",
                "/api/rooms/invite/redeem",
                {"Content-Type": "application/json"},
                json.dumps({"room_id": room_a["room_id"], "invite": inv["token"]}).encode("utf-8"),
            )
            self.assertEqual(st_red, 200)
            set_cookie = hdrs_red.get("Set-Cookie") or hdrs_red.get("set-cookie") or ""
            self.assertIn("lj_room_session=", set_cookie)
            self.assertIn("HttpOnly", set_cookie)
            cookie_hdr = {"Cookie": set_cookie.split(";", 1)[0]}

            # 4. Staff CAN read Sala A state & add sticky
            st_ok, _, body_ok = req("GET", f"/api/rooms/{room_a['room_id']}/state", cookie_hdr)
            self.assertEqual(st_ok, 200)
            self.assertEqual(json.loads(body_ok)["viewer"]["role"], "staff")
            st_stk, _, _ = req(
                "POST",
                f"/api/rooms/{room_a['room_id']}/stickies",
                {**cookie_hdr, "Content-Type": "application/json"},
                json.dumps({"text": "Idea desde staff"}).encode("utf-8"),
            )
            self.assertEqual(st_stk, 200)

            # 5. Staff CANNOT access Sala B, CEO /api/rooms, /api/calls/list, or create invites -> 403!
            self.assertEqual(req("GET", f"/api/rooms/{room_b['room_id']}/state", cookie_hdr)[0], 403)
            self.assertEqual(req("GET", "/api/rooms", cookie_hdr)[0], 403)
            self.assertEqual(req("GET", "/api/calls/list", cookie_hdr)[0], 403)
            self.assertEqual(
                req(
                    "POST",
                    f"/api/rooms/{room_a['room_id']}/invites",
                    {**cookie_hdr, "Content-Type": "application/json"},
                    json.dumps({"staff_name": "Evil"}).encode("utf-8"),
                )[0],
                403,
            )

            # 6. CEO token CAN access /api/rooms
            ceo_hdr = {"X-MC-Token": "ceo-master-secret-999"}
            self.assertEqual(req("GET", "/api/rooms", ceo_hdr)[0], 200)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
