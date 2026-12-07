"""Automated Tests for Yellow Paper Sticky-Note Task Checklist & Cloud Open-Source Web/Docs Skill."""

from __future__ import annotations

import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SERVER_DIR = os.path.join(ROOT, "server")
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)


def test_yellow_note_checklist_crud_and_tags() -> None:
    import yellow_note_checklist as ync

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        db = os.path.join(tmp, "test_yn.db")

        # 1. Create a task with incoming multi-channel checklist items
        created = ync.create_task_with_checklist(
            title="Cierre semanal contenedores Miami",
            items=[
                "Llamar a Roberto por despacho Muelle 1",
                "Enviar WhatsApp de lista de precios WPC",
                "¿Llegaron las 2 cámaras Wi-Fi de IDEO?",
                "Urgente revisar factura aduana hoy mismo",
            ],
            company="unitec",
            paper_note_text="Apunte inicial en papel amarillo",
            pin_on_screen=True,
            db_path=db,
        )
        assert created["ok"] is True
        tid = created["task_id"]
        assert created["sticky"]["pinned_on_screen"] is True
        assert created["counts"] == {"total": 4, "done": 0, "pending": 4}

        tags = [i["channel_tag"] for i in created["items"]]
        assert tags == ["call", "whatsapp", "question", "urgent"], f"Unexpected tags: {tags}"

        # 2. Check off first item -> must persist immediately
        first_id = created["items"][0]["item_id"]
        toggled = ync.toggle_checklist_item(first_id, checked=True, db_path=db)
        assert toggled["counts"] == {"total": 4, "done": 1, "pending": 3}

        # 3. Add incoming Telegram/Text item + move sticky coordinates
        added = ync.add_checklist_item(tid, "Mandar Telegram al equipo comercial", db_path=db)
        assert added["counts"]["total"] == 5
        moved = ync.update_sticky_state(tid, pos_x=48, pos_y=92, paper_note_text="Nota actualizada", db_path=db)
        assert moved["sticky"]["pos_x"] == 48 and moved["sticky"]["pos_y"] == 92
        assert moved["sticky"]["paper_note_text"] == "Nota actualizada"

        # 4. Natural voice/chat parsing
        nat = ync.create_or_append_from_natural_text(
            "Pon en nota amarilla: llamar a proveedor PVC; preguntar por WhatsApp ETA contenedor",
            company="espacios",
            db_path=db,
        )
        assert nat["ok"] is True and nat["counts"]["total"] == 2
        all_notes = ync.list_all_yellow_notes(db_path=db)
        assert len(all_notes["pinned_notes"]) >= 2
    print("PASS: test_yellow_note_checklist_crud_and_tags")


def test_web_skill_ssrf_and_live_search() -> None:
    import web_research_skill as wrs

    # 1. Mandatory SSRF blocking checks
    for bad_url in (
        "http://127.0.0.1:8931/api/health",
        "http://localhost:8931/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/admin",
        "file:///etc/passwd",
    ):
        blocked = False
        try:
            wrs.validate_public_url(bad_url)
        except ValueError:
            blocked = True
        assert blocked, f"SSRF guard failed to block {bad_url}"

    # 2. Public URL validation + live documentation page read
    safe = wrs.validate_public_url("https://example.com")
    assert safe == "https://example.com"
    page = wrs.browse_url("https://example.com", max_chars=2000)
    assert page["ok"] is True and "Example Domain" in (page.get("title") or "") + (page.get("text") or "")

    # 3. Live open-source cloud search
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        db = os.path.join(tmp, "test_web.db")
        res = wrs.research_and_answer("Python sqlite3 WAL mode documentation", lang="en", max_results=4, db_path=db)
        assert res["ok"] is True and len(res.get("answer") or "") > 20
        assert len(res.get("sources") or []) >= 1 or len(res.get("engines_used") or []) >= 1
        st = wrs.get_skill_status(db_path=db)
        assert st["ok"] is True and len(st["recent_research"]) == 1
    print("PASS: test_web_skill_ssrf_and_live_search")


def test_copilot_routing_integration() -> None:
    import spark_followup_engine as sfe

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        db = os.path.join(tmp, "test_sfe.db")
        orig_db = sfe.DB
        try:
            sfe.DB = db
            os.environ["MC_DB_PATH"] = db
            r_yn = sfe.handle_live_turn(
                "Crea una nota amarilla con checklist: llamar a Roberto; enviar WhatsApp de precios WPC",
                channel="chat",
                lang="es",
            )
            assert r_yn["ok"] is True and r_yn["action"] == "yellow_note_checklist", f"Unexpected: {r_yn}"
            assert r_yn["ui"].get("open_yellow_note_task_id")

            r_web = sfe.handle_live_turn(
                "Lee https://example.com y dime de qué trata",
                channel="chat",
                lang="es",
            )
            assert r_web["ok"] is True and r_web["action"] == "web_research", f"Unexpected: {r_web}"
        finally:
            sfe.DB = orig_db
            os.environ.pop("MC_DB_PATH", None)
    print("PASS: test_copilot_routing_integration")


if __name__ == "__main__":
    test_yellow_note_checklist_crud_and_tags()
    test_web_skill_ssrf_and_live_search()
    test_copilot_routing_integration()
    print("ALL YELLOW NOTE + CLOUD WEB SKILL TESTS PASSED (3/3)")
