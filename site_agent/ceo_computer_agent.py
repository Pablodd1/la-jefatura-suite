#!/usr/bin/env python3
"""La Jefatura — Paired CEO Computer Companion Agent (`site_agent/ceo_computer_agent.py`).

Lightweight, zero-open-ports outbound HTTPS bridge that lets the CEO control their
own Windows / macOS / Linux machine safely from La Jefatura Chat or Voice Commands.

Quick Start (1-time pairing):
    python ceo_computer_agent.py --server https://la-jefatura-portal.vercel.app --pair-code XXXX-YYYY

Subsequent runs (uses saved ~/.lajefatura_computer_agent.json):
    python ceo_computer_agent.py
"""
from __future__ import annotations

import argparse
import base64
import ctypes
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

CONFIG_PATH = Path.home() / ".lajefatura_computer_agent.json"


def _http_json(url: str, payload: dict, timeout: int = 20) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "LaJefaturaComputerAgent/1.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def collect_system_metrics() -> dict:
    home = str(Path.home())
    try:
        du = shutil.disk_usage(home)
        disk_total_gb = round(du.total / (1024 ** 3), 1)
        disk_free_gb = round(du.free / (1024 ** 3), 1)
        disk_used_pct = round(((du.total - du.free) / du.total) * 100.0, 1) if du.total else 0.0
    except Exception:
        disk_total_gb, disk_free_gb, disk_used_pct = 0.0, 0.0, 0.0

    ram_total_gb, ram_used_pct = None, None
    sys_name = platform.system().lower()
    if sys_name == "windows":
        try:
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            ram_total_gb = round(stat.ullTotalPhys / (1024 ** 3), 1)
            ram_used_pct = float(stat.dwMemoryLoad)
        except Exception:
            pass

    return {
        "os": f"{platform.system()} {platform.release()}",
        "hostname": socket.gethostname(),
        "cpu_cores": os.cpu_count() or 1,
        "ram_total_gb": ram_total_gb,
        "ram_used_pct": ram_used_pct,
        "disk_total_gb": disk_total_gb,
        "disk_free_gb": disk_free_gb,
        "disk_used_pct": disk_used_pct,
        "python": platform.python_version(),
        "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def capture_screenshot_b64() -> tuple[bool, str, str]:
    """Capture primary screen to PNG/JPEG base64 using PIL if available or native OS tools."""
    tmp_png = os.path.join(tempfile.gettempdir(), f"lj_shot_{os.getpid()}.png")
    try:
        try:
            from PIL import ImageGrab  # type: ignore
            img = ImageGrab.grab()
            img.thumbnail((1280, 720))
            img.save(tmp_png, format="PNG", optimize=True)
        except Exception:
            sys_name = platform.system().lower()
            if sys_name == "windows":
                ps_script = (
                    "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
                    "$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds; "
                    "$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height; "
                    "$g = [System.Drawing.Graphics]::FromImage($bmp); "
                    "$g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size); "
                    f"$bmp.Save('{tmp_png}', [System.Drawing.Imaging.ImageFormat]::Png);"
                )
                subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], check=True, timeout=12)
            elif sys_name == "darwin":
                subprocess.run(["screencapture", "-x", tmp_png], check=True, timeout=10)
            else:
                subprocess.run(["import", "-window", "root", tmp_png], check=True, timeout=10)

        if os.path.isfile(tmp_png) and os.path.getsize(tmp_png) > 100:
            raw = Path(tmp_png).read_bytes()
            return True, f"Captura tomada ({len(raw) // 1024} KB)", base64.b64encode(raw).decode("ascii")
        return False, "No se pudo generar la imagen de pantalla.", ""
    except Exception as exc:
        return False, f"Screenshot error: {exc}", ""
    finally:
        try:
            if os.path.isfile(tmp_png):
                os.remove(tmp_png)
        except Exception:
            pass


def execute_command(cmd: dict) -> tuple[bool, str, str]:
    act = str(cmd.get("action_type") or "").strip().lower()
    params = cmd.get("params") or {}
    sys_name = platform.system().lower()

    if act == "system_status":
        m = collect_system_metrics()
        ram_str = f"RAM {m['ram_used_pct']}% de {m['ram_total_gb']} GB · " if m.get("ram_total_gb") else ""
        summary = (
            f"Equipo {m['hostname']} ({m['os']}) ONLINE · {m['cpu_cores']} núcleos · "
            f"{ram_str}Disco libre {m['disk_free_gb']} GB / {m['disk_total_gb']} GB ({m['disk_used_pct']}% usado)."
        )
        return True, summary, ""

    if act == "take_screenshot":
        return capture_screenshot_b64()

    if act == "open_url":
        url = str(params.get("url") or "").strip()
        if not url.startswith(("http://", "https://")):
            return False, "URL inválida (solo http/https permitidos).", ""
        webbrowser.open(url)
        return True, f"URL abierta en navegador predeterminado: {url}", ""

    if act == "open_app":
        meta = params.get("app_meta") or {}
        if sys_name == "windows":
            target = meta.get("win") or params.get("app")
            os.startfile(target)  # type: ignore[attr-defined]
        elif sys_name == "darwin":
            target = meta.get("mac") or params.get("app")
            subprocess.Popen(["open", "-a", str(target)])
        else:
            target = meta.get("linux") or params.get("app")
            subprocess.Popen(str(target).split())
        return True, f"Aplicación iniciada: {meta.get('label') or params.get('app')}", ""

    if act == "find_files":
        q = str(params.get("query") or "").strip().lower()
        roots = [Path.home() / sub for sub in ("Desktop", "Documents", "Downloads") if (Path.home() / sub).is_dir()]
        matches = []
        for rdir in roots:
            for p in rdir.rglob("*"):
                if len(matches) >= 20:
                    break
                try:
                    if q in p.name.lower():
                        matches.append(f"{p.name}  ({p.parent})")
                except Exception:
                    continue
        if not matches:
            return True, f"No se encontraron archivos con «{q}» en Desktop/Documents/Downloads.", ""
        return True, f"Encontrados {len(matches)} archivo(s):\n" + "\n".join(f"• {m}" for m in matches), ""

    if act == "clipboard_copy":
        txt = str(params.get("text") or "")
        if sys_name == "windows":
            subprocess.run(["clip"], input=txt.encode("utf-16le"), check=True, timeout=6)
        elif sys_name == "darwin":
            subprocess.run(["pbcopy"], input=txt.encode("utf-8"), check=True, timeout=6)
        else:
            subprocess.run(["xclip", "-selection", "clipboard"], input=txt.encode("utf-8"), check=True, timeout=6)
        return True, f"Texto copiado al portapapeles ({len(txt)} caracteres).", ""

    if act == "lock_screen":
        if sys_name == "windows":
            ctypes.windll.user32.LockWorkStation()
        elif sys_name == "darwin":
            subprocess.Popen(["pmset", "displaysleepnow"])
        else:
            subprocess.Popen(["xdg-screensaver", "lock"])
        return True, "Pantalla bloqueada correctamente.", ""

    if act == "run_shell":
        sh_cmd = str(params.get("command") or "").strip()
        if not sh_cmd:
            return False, "Comando vacío.", ""
        proc = subprocess.run(sh_cmd, shell=True, capture_output=True, text=True, timeout=45)
        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        return proc.returncode == 0, out[:6000] or f"(exit code {proc.returncode})", ""

    return False, f"Acción no soportada por el agente local: {act}", ""


def main():
    ap = argparse.ArgumentParser(description="La Jefatura CEO Computer Companion Agent")
    ap.add_argument("--server", default="", help="Portal base URL (e.g. https://la-jefatura-portal.vercel.app)")
    ap.add_argument("--pair-code", default="", help="One-time pairing code from Portal '💻 Mi PC'")
    ap.add_argument("--interval", type=float, default=3.0, help="Poll interval in seconds")
    args = ap.parse_args()

    cfg = {}
    if CONFIG_PATH.is_file():
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}

    server = (args.server or cfg.get("server") or "https://la-jefatura-portal.vercel.app").rstrip("/")
    if args.pair_code:
        print(f"[La Jefatura] Vinculando este equipo con {server} usando código {args.pair_code} ...")
        res = _http_json(
            f"{server}/api/computer/claim_pair",
            {
                "pair_code": args.pair_code.strip().upper(),
                "hostname": socket.gethostname(),
                "os_platform": f"{platform.system()} {platform.release()}",
            },
        )
        if not res.get("ok"):
            print(f"[ERROR] No se pudo vincular: {res.get('error')}", file=sys.stderr)
            sys.exit(1)
        cfg = {
            "server": server,
            "machine_id": res["machine_id"],
            "machine_token": res["machine_token"],
            "label": res.get("label", ""),
        }
        CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        try:
            os.chmod(CONFIG_PATH, 0o600)
        except Exception:
            pass
        print(f"[OK] Equipo vinculado como {cfg['machine_id']} ({cfg['label']}). Guardado en {CONFIG_PATH}")

    mid = cfg.get("machine_id", "")
    tok = cfg.get("machine_token", "")
    if not (mid and tok):
        print("Falta vincular este equipo. Genera un código en el Portal (pestaña '💻 Mi PC') y ejecuta:\n"
              f"  python ceo_computer_agent.py --server {server} --pair-code XXXX-YYYY", file=sys.stderr)
        sys.exit(1)

    print(f"[La Jefatura] Agente activo para {mid} -> {server} (Ctrl+C para detener)")
    tick = 0
    while True:
        try:
            metrics = collect_system_metrics() if (tick % 5 == 0) else {}
            tick += 1
            hb = _http_json(
                f"{server}/api/computer/heartbeat",
                {
                    "machine_id": mid,
                    "machine_token": tok,
                    "hostname": socket.gethostname(),
                    "os_platform": f"{platform.system()} {platform.release()}",
                    "metrics": metrics,
                },
            )
            for cmd in hb.get("commands") or []:
                cid = cmd.get("cmd_id")
                print(f"[CMD {cid}] Ejecutando {cmd.get('action_type')}: {cmd.get('title')} ...")
                ok, out_txt, shot_b64 = execute_command(cmd)
                _http_json(
                    f"{server}/api/computer/result",
                    {
                        "machine_id": mid,
                        "machine_token": tok,
                        "cmd_id": cid,
                        "ok": ok,
                        "output_text": out_txt,
                        "screenshot_b64": shot_b64,
                    },
                )
                print(f"[CMD {cid}] {'OK' if ok else 'FAIL'}: {out_txt[:100]}")
        except KeyboardInterrupt:
            print("\nAgente detenido por el usuario.")
            break
        except Exception as exc:
            print(f"[Aviso conexión] {exc}")
        time.sleep(max(1.5, args.interval))


if __name__ == "__main__":
    main()
