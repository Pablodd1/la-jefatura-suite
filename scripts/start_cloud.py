"""
La Jefatura Suite — 24/7 Cloud Container & VPS Supervisor (`scripts/start_cloud.py`)
1. Materializes encrypted runtime secrets from `LAJEFATURA_SECRETS_BUNDLE_B64` into `data/`
   when missing (zero secrets ever stored in git).
2. Supervises the self-hosted Baileys Multi-Device bridge (`scripts/wa_multidevice_bridge.js`)
   automatically whenever a paired WhatsApp session exists in `data/wa_multidevice_auth/creds.json`.
3. Launches `scripts/demo_server.py` on `$PORT` (default `8931`).
"""

import base64
import json
import os
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
PORT = str(os.environ.get("PORT", "8931")).strip() or "8931"


def materialize_secrets_bundle():
    import shutil
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(os.path.join(DATA_DIR, "samples"), exist_ok=True)
    os.makedirs(os.path.join(DATA_DIR, "camera_reports"), exist_ok=True)
    os.makedirs(os.path.join(DATA_DIR, "call_recordings"), exist_ok=True)
    os.makedirs(os.path.join(DATA_DIR, "tts_cache"), exist_ok=True)

    seed_dir = os.path.join(ROOT, "seed_samples")
    if os.path.isdir(seed_dir):
        for fn in os.listdir(seed_dir):
            src = os.path.join(seed_dir, fn)
            dst = os.path.join(DATA_DIR, "samples", fn)
            if os.path.isfile(src) and not os.path.isfile(dst):
                shutil.copy2(src, dst)

    b64 = os.environ.get("LAJEFATURA_SECRETS_BUNDLE_B64", "").strip()
    if not b64:
        return
    try:
        raw = base64.b64decode(b64).decode("utf-8")
        bundle = json.loads(raw)
        if not isinstance(bundle, dict):
            return
        for rel_name, content in bundle.items():
            safe_name = os.path.basename(rel_name)
            if not safe_name:
                continue
            dest = os.path.join(DATA_DIR, safe_name)
            # Preserve newer runtime edits on persistent volume (e.g. Juan saving iCal URL in /conectar)
            if os.path.isfile(dest) and os.path.getsize(dest) > 2:
                continue
            with open(dest, "w", encoding="utf-8") as f:
                if isinstance(content, (dict, list)):
                    json.dump(content, f, indent=2, ensure_ascii=False)
                else:
                    f.write(str(content))
            print(f"[start_cloud] Materialized {safe_name}", flush=True)
    except Exception as exc:
        print(f"[start_cloud] Warning materializing secrets bundle: {exc}", flush=True)


def supervise_whatsapp_bridge():
    """Keep `wa_multidevice_bridge.js` running whenever WhatsApp Multi-Device auth is paired."""
    creds_path = os.path.join(DATA_DIR, "wa_multidevice_auth", "creds.json")
    bridge_js = os.path.join(ROOT, "scripts", "wa_multidevice_bridge.js")
    proc = None
    while True:
        try:
            has_creds = os.path.isfile(creds_path)
            if has_creds and (proc is None or proc.poll() is not None):
                env = os.environ.copy()
                env["MC_PORT"] = PORT
                print("[start_cloud] Starting supervised Baileys Multi-Device bridge...", flush=True)
                proc = subprocess.Popen(["node", bridge_js], cwd=ROOT, env=env)
        except Exception as exc:
            print(f"[start_cloud] Bridge supervisor note: {exc}", flush=True)
        time.sleep(10)


if __name__ == "__main__":
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    os.environ.setdefault("FIREBASE_SA_PATH", os.path.join(DATA_DIR, "chatbot-bi-front-desk-sa.json"))

    materialize_secrets_bundle()
    t = threading.Thread(target=supervise_whatsapp_bridge, daemon=True)
    t.start()

    server_py = os.path.join(ROOT, "scripts", "demo_server.py")
    os.execv(sys.executable, [sys.executable, server_py, PORT])
