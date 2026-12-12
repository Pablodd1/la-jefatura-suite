#!/usr/bin/env python3
"""End-to-end isolated unit & routing tests for Paired CEO Computer Control."""
from __future__ import annotations

import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SERVER = os.path.join(ROOT, "server")
if SERVER not in sys.path:
    sys.path.insert(0, SERVER)


def run_tests():
    with tempfile.TemporaryDirectory(prefix="lj_comp_test_") as td:
        iso_db = os.path.join(td, "comp_test.db")
        os.environ["MC_DB_PATH"] = iso_db

        import computer_control_bridge as ccb
        import spark_followup_engine as sfe
        import voice_commands as vc

        # 1. Pre-pairing command queues under UNPAIRED-DEFAULT and gets reassigned upon pairing
        pre = ccb.execute_natural_command("Abre Excel en mi computadora", requested_via="voice", lang="es", db_path=iso_db)
        assert pre["ok"] is True
        assert pre["command"]["action_type"] == "open_app"
        assert pre["command"]["params"]["app"] == "excel"
        assert pre["command"]["status"] == "queued"
        assert pre["command"]["machine_id"] == "UNPAIRED-DEFAULT"

        # 2. Create pairing code & claim it
        inv = ccb.create_pairing_invite("Laptop CEO Oficina", db_path=iso_db)
        assert inv["ok"] is True and "-" in inv["pair_code"]

        claim = ccb.claim_pairing_code(inv["pair_code"], hostname="CEO-THINKPAD", os_platform="Windows 11", db_path=iso_db)
        assert claim["ok"] is True
        mid = claim["machine_id"]
        tok = claim["machine_token"]
        assert tok.startswith("ljm_")

        # Re-claiming same pair code must fail
        claim_dup = ccb.claim_pairing_code(inv["pair_code"], db_path=iso_db)
        assert claim_dup["ok"] is False

        # Bad token must be rejected
        bad_hb = ccb.agent_heartbeat_and_poll(mid, "ljm_wrong_token", db_path=iso_db)
        assert bad_hb["ok"] is False

        # 3. Valid heartbeat claims the reassigned Excel command
        hb = ccb.agent_heartbeat_and_poll(mid, tok, metrics={"cpu_cores": 8, "disk_free_gb": 214.5}, db_path=iso_db)
        assert hb["ok"] is True
        assert len(hb["commands"]) == 1
        assert hb["commands"][0]["cmd_id"] == pre["command"]["cmd_id"]

        rep = ccb.agent_report_result(mid, tok, pre["command"]["cmd_id"], ok=True, output_text="Aplicación iniciada: Microsoft Excel", db_path=iso_db)
        assert rep["ok"] is True and rep["status"] == "completed"
        print("PASS: test_pairing_auth_and_safe_command_lifecycle")

        # 4. Mode C approval gate for custom shell execution
        sh_res = ccb.execute_natural_command("Ejecuta comando en mi PC: ipconfig /all", requested_via="chat", lang="es", db_path=iso_db)
        assert sh_res["ok"] is True
        sh_cid = sh_res["command"]["cmd_id"]
        assert sh_res["command"]["action_type"] == "run_shell"
        assert sh_res["command"]["status"] == "pending_approval"

        # Agent heartbeat must NOT claim unapproved command
        hb_empty = ccb.agent_heartbeat_and_poll(mid, tok, db_path=iso_db)
        assert hb_empty["commands"] == []

        # CEO approves in 1 click -> agent claims it
        appr = ccb.decide_command(sh_cid, decision="approve", db_path=iso_db)
        assert appr["ok"] is True and appr["command"]["status"] == "queued"
        hb_claimed = ccb.agent_heartbeat_and_poll(mid, tok, db_path=iso_db)
        assert len(hb_claimed["commands"]) == 1 and hb_claimed["commands"][0]["cmd_id"] == sh_cid
        print("PASS: test_mode_c_approval_gate_for_shell_commands")

        # 5. Voice & Live Chat Copilot routing + zero false positives
        assert ccb.is_computer_command("¿Cómo están las 55 cámaras de UNITEC hoy?") is False
        assert ccb.is_computer_command("Take a screenshot of my computer") is True

        v_res = vc.execute("Toma captura de pantalla de mi PC", lang="es", channel="voice")
        assert v_res["ok"] is True and v_res["action"] == "computer_control"
        assert v_res["record"]["action_type"] == "take_screenshot"

        s_res = sfe.handle_live_turn("Find file contrato on my laptop", channel="chat", lang="en")
        assert s_res["ok"] is True and s_res["action"] == "computer_control"
        assert s_res["command_record"]["action_type"] == "find_files"
        print("PASS: test_voice_and_copilot_computer_routing")

    print("ALL CEO COMPUTER CONTROL TESTS PASSED (3/3)")


if __name__ == "__main__":
    run_tests()
