#!/usr/bin/env python3
"""Isolated E2E verification for Unified CEO Brain, All-Pending Roll-Up, In-Place Updates, Memory & Audit Log."""
from __future__ import annotations

import os
import sys
import tempfile
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SERVER = os.path.join(ROOT, "server")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)


def run_tests():
    with tempfile.TemporaryDirectory(prefix="lj_unified_brain_") as td:
        iso_db = os.path.join(td, "unified_test.db")
        os.environ["MC_DB_PATH"] = iso_db
        os.environ["GEMINI_API_KEY"] = ""  # verify 100% deterministic offline accuracy too

        import alerts_pause
        import computer_control_bridge as ccb
        import knowledge_store as ks
        import spark_followup_engine as sfe
        import tts_colombia
        import unified_life_os as uos
        import yellow_note_checklist as ync

        # Reset DB paths cleanly to isolated temp DB
        sfe.DB = iso_db
        ks.DB = iso_db

        # 1. TTS speech normalizer
        spoken_es = tts_colombia._clean_for_speech("⚡ Cámaras: 53/55 activas · Pipeline $94,000 USD #CMD-AB12 en https://la-jefatura-portal.vercel.app", lang="es")
        assert "53 de 55" in spoken_es
        assert "94000 dólares" in spoken_es
        assert "https://" not in spoken_es
        assert "CMD-AB12" not in spoken_es
        spoken_en = tts_colombia._clean_for_speech("Cameras 53/55 online ($12,500 USD)", lang="en")
        assert "53 of 55" in spoken_en and "12500 dollars" in spoken_en
        print("PASS: test_tts_natural_prosody")

        # 2. Seed all pending buckets & verify unified get_active_queue + all_pending turn
        ev = ks.add_event("Junta VIP Brickell Penthouse", date="2026-12-15", time_="10:00", duration=30, company="unitec")
        tk = ks.add_task("Revisar factura aduana", company="espacios", due="2026-12-15")
        ync.add_checklist_item("PINNED-MASTER", "Llamar a Mateo por WPC", channel_tag="call", contact="Mateo", db_path=iso_db)
        pt = uos.add_personal_task("Renovar pasaporte", category="personal", db_path=iso_db)
        c = sfe._con()
        c.execute(
            "INSERT INTO followups(id, who, what, deadline, company, status, notes, created_at) VALUES(?,?,?,?,?,?,?,?)",
            ("F-OPEN1", "Carlos", "Enviar guía de despacho", "2026-12-15 12:00", "espacios", "open", "[AUTO-CHASE=ON]", 1.0),
        )
        c.execute(
            "INSERT INTO reminders(id, title, trigger_time, category, company, status, recurrence, created_at) VALUES(?,?,?,?,?,?,?,?)",
            ("R-TEST1", "Pagar seguro flota", "2026-12-15 15:00", "ceo", "all", "active", "once", 1.0),
        )
        c.commit()
        c.close()
        ccb.execute_natural_command("Ejecuta comando en mi PC: dir", requested_via="chat", db_path=iso_db)

        q = sfe.get_active_queue(include_turns=True)
        cnt = q["counts"]
        assert cnt["calendar"] >= 1
        assert cnt["tasks"] >= 1
        assert cnt["yellow_note_items"] >= 1
        assert cnt["personal_tasks"] >= 1
        assert cnt["followups"] >= 1
        assert cnt["reminders"] >= 1
        assert cnt["computer_pending"] >= 1

        pending_res = sfe.handle_live_turn("Tráeme todas mis tareas, citas, recordatorios y pendientes", channel="chat", lang="es")
        assert pending_res["ok"] is True and pending_res["action"] == "list_queue"
        assert pending_res["ui"].get("refresh_workspace") is True
        assert any(c.get("kind") == "yellow_note" for c in pending_res["cards"])
        assert any(c.get("can_edit") for c in pending_res["cards"])
        print("PASS: test_all_pending_unified_rollup")

        # 3. In-place reschedule / edit (zero duplicate events!)
        before_cnt = len(ks.list_events())
        upd_turn = sfe.handle_live_turn("Mueve la cita Brickell Penthouse para el 2026-12-16 a las 4:30 pm", channel="voice", lang="es")
        assert upd_turn["ok"] is True and upd_turn["action"] == "update_item" and upd_turn["matched"] is True
        after_events = ks.list_events()
        assert len(after_events) == before_cnt, "Reschedule must update in place, not create a duplicate event!"
        updated_ev = [e for e in after_events if e["id"] == ev["id"]][0]
        assert updated_ev["date"] == "2026-12-16" and updated_ev["time"] == "16:30"
        assert upd_turn["ui"].get("open_workspace_view") == "tab:tasks_cal"
        print("PASS: test_inplace_reschedule_zero_duplicates")

        # 4. Save memory + edit memory in place
        mem_turn = sfe.handle_live_turn("Remember that Mateo prefers WhatsApp or calls after 2pm", channel="voice", lang="en")
        assert mem_turn["ok"] is True and mem_turn["action"] == "memory_saved"
        mem_id = mem_turn["cards"][0]["id"]
        upd_mem = sfe.handle_item_action({"action": "update", "kind": "memory", "id": mem_id, "title": "Mateo prefers calls after 3pm"})
        assert upd_mem["ok"] is True and upd_mem["title"] == "Mateo prefers calls after 3pm"
        recalled = uos.recall(query="3pm", space="all", db_path=iso_db)
        assert len(recalled) >= 1 and "3pm" in recalled[0]["content"]
        print("PASS: test_memory_save_and_inplace_edit")

        # 5. Web research deterministic guard
        with mock.patch("web_research_skill.research_and_answer", return_value={
            "ok": True,
            "research_id": "WEB-123",
            "answer": "Resultado web verificado de ejemplo.",
            "sources": [{"title": "Official Docs", "url": "https://example.com/docs", "snippet": "Verified info"}],
        }) as m_web:
            web_turn = sfe.handle_live_turn("Check online latest WPC import tariffs in Florida", channel="voice", lang="en")
            assert m_web.called
            assert web_turn["action"] == "web_research"
            assert web_turn["cards"] and web_turn["cards"][0]["kind"] == "web_source"
        print("PASS: test_web_search_deterministic_guard")

        # 6. Unified Audit Log + review_logs turn
        log_turn = sfe.handle_live_turn("Muéstrame los logs y memoria guardada", channel="chat", lang="es")
        assert log_turn["ok"] is True and log_turn["action"] == "review_logs"
        assert log_turn["ui"].get("open_copilot_tab") == "log"
        sources_seen = {e.get("source") for e in (log_turn.get("audit_log") or [])}
        assert "copilot" in sources_seen and "memory" in sources_seen and "computer" in sources_seen
        print("PASS: test_unified_audit_log_and_review")

        # 7. Ensure outbound email pause remains strictly enabled
        assert alerts_pause.is_email_paused() is True
        print("PASS: test_email_pause_still_active")

    print("ALL UNIFIED BRAIN + LIVE SYNC TESTS PASSED (7/7)")


if __name__ == "__main__":
    run_tests()
