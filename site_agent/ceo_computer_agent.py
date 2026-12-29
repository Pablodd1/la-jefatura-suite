#!/usr/bin/env python3
"""La Jefatura — Paired CEO Multi-Device Companion Agent (`site_agent/ceo_computer_agent.py`).

Lightweight, zero-open-ports, zero-external-dependencies HTTPS bridge for
**Windows**, **macOS (Apple Silicon + Freefall UI / AppleScript)**, and **Linux**.

Quick Start (1-time pairing):
    Windows:   python ceo_computer_agent.py --server https://la-jefatura-portal.vercel.app --pair-code XXXX-YYYY
    macOS:     python3 ceo_computer_agent.py --server https://la-jefatura-portal.vercel.app --pair-code XXXX-YYYY

Recommended Smoke Test (Non-Destructive Dry-Run):
    Windows:   python ceo_computer_agent.py --smoke-test --dry-run --server https://la-jefatura-portal.vercel.app
    macOS:     python3 ceo_computer_agent.py --smoke-test --dry-run --server https://la-jefatura-portal.vercel.app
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


def detect_capabilities() -> dict:
    """Inspect OS-specific automation, Freefall CLI, AppleScript, PowerShell UIA, and capture readiness."""
    sys_name = platform.system().lower()
    arch = platform.machine().lower()
    if sys_name == "darwin":
        pf = "macos"
    elif sys_name == "windows":
        pf = "windows"
    elif sys_name == "linux":
        pf = "linux"
    else:
        pf = sys_name or "unknown"

    freefall_bin = shutil.which("freefall") or ""
    if not freefall_bin and pf == "macos":
        for cand in ("/opt/homebrew/bin/freefall", "/usr/local/bin/freefall"):
            if os.path.isfile(cand):
                freefall_bin = cand
                break
    freefall_client_bin = shutil.which("freefall-client") or ""
    if not freefall_client_bin and pf == "macos":
        for cand in (
            "/Applications/Freefall.app/Contents/MacOS/freefall-client",
            str(Path.home() / "freefall" / "app" / "build" / "freefall-client"),
        ):
            if os.path.isfile(cand):
                freefall_client_bin = cand
                break
    freefall_app = pf == "macos" and Path("/Applications/Freefall.app").exists()
    osascript_bin = shutil.which("osascript") or "" if pf == "macos" else ""
    powershell_bin = (shutil.which("powershell") or shutil.which("pwsh") or "") if pf == "windows" else ""
    xdotool_bin = shutil.which("xdotool") or "" if pf == "linux" else ""

    return {
        "platform_family": pf,
        "arch": arch,
        "apple_silicon": (pf == "macos" and arch in ("arm64", "aarch64")),
        "freefall_cli": bool(freefall_bin),
        "freefall_bin": freefall_bin,
        "freefall_client_bin": freefall_client_bin,
        "freefall_app": freefall_app,
        "osascript_available": bool(osascript_bin),
        "powershell_available": bool(powershell_bin),
        "xdotool_available": bool(xdotool_bin),
        "actions": [
            "system_status",
            "take_screenshot",
            "open_url",
            "open_app",
            "find_files",
            "clipboard_copy",
            "lock_screen",
            "save_file",
            "desktop_ui_task",
            "browser_task_run",
            "run_shell",
        ],
    }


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

    caps = detect_capabilities()
    return {
        "os": f"{platform.system()} {platform.release()}",
        "platform_family": caps["platform_family"],
        "hostname": socket.gethostname(),
        "cpu_cores": os.cpu_count() or 1,
        "ram_total_gb": ram_total_gb,
        "ram_used_pct": ram_used_pct,
        "disk_total_gb": disk_total_gb,
        "disk_free_gb": disk_free_gb,
        "disk_used_pct": disk_used_pct,
        "python": platform.python_version(),
        "freefall_cli": caps["freefall_cli"],
        "apple_silicon": caps["apple_silicon"],
        "capabilities": caps,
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
                ps_env = os.environ.copy()
                ps_env["LJ_SHOT_PATH"] = tmp_png
                ps_script = (
                    "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
                    "$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds; "
                    "$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height; "
                    "$g = [System.Drawing.Graphics]::FromImage($bmp); "
                    "$g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size); "
                    "$bmp.Save($env:LJ_SHOT_PATH, [System.Drawing.Imaging.ImageFormat]::Png);"
                )
                subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], env=ps_env, check=True, timeout=12)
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

    if act == "save_file":
        raw_name = str(params.get("filename") or f"lajefatura_nota_{int(time.time())}.txt")
        safe_name = os.path.basename(raw_name).replace("..", "_").strip(" .") or "lajefatura_nota.txt"
        out_dir = Path.home() / "Desktop" / "LaJefatura"
        out_dir.mkdir(parents=True, exist_ok=True)
        target_p = (out_dir / safe_name).resolve()
        if out_dir.resolve() not in target_p.parents:
            return False, "Ruta inválida fuera de ~/Desktop/LaJefatura.", ""
        content = str(params.get("content") or cmd.get("instruction") or "")
        target_p.write_text(content, encoding="utf-8")
        return True, f"Archivo guardado en {target_p}", ""

    if act == "desktop_ui_task":
        goal = str(params.get("goal") or cmd.get("instruction") or "").strip()
        if not goal:
            return False, "Objetivo UI vacío.", ""
        dry_run = bool(params.get("dry_run"))
        target_app = str(params.get("target_app") or "").strip()
        background = bool(params.get("background"))
        raw_excludes = params.get("exclude_apps") if isinstance(params.get("exclude_apps"), list) else []
        exclude_apps = [str(x).strip()[:120] for x in raw_excludes if str(x).strip()]
        stt_lang = str(params.get("stt_language") or "es").strip()[:12]
        capture_after = bool(params.get("capture_after", True))
        caps = detect_capabilities()

        if caps["platform_family"] == "macos":
            if background and target_app and caps.get("freefall_client_bin") and not dry_run:
                client_args = [
                    caps["freefall_client_bin"],
                    "connect",
                    "--target-app",
                    target_app,
                    "--mode",
                    "background",
                    "--live",
                    "--text",
                    goal[:600],
                ]
                proc = subprocess.run(client_args, capture_output=True, text=True, timeout=60)
                out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
                shot_b64 = ""
                if capture_after:
                    ok_s, _, s_b64 = capture_screenshot_b64()
                    if ok_s:
                        shot_b64 = s_b64
                return proc.returncode == 0, out[:6000] or f"Freefall background exit={proc.returncode}", shot_b64

            if caps["freefall_cli"]:
                if target_app and not dry_run and not background and caps.get("osascript_available"):
                    try:
                        subprocess.run(
                            ["osascript", "-e", f"tell application {json.dumps(target_app)} to activate"],
                            capture_output=True,
                            text=True,
                            timeout=6,
                        )
                    except Exception:
                        pass
                ff_args = [caps["freefall_bin"], "run"]
                if dry_run:
                    ff_args += ["--dry-run", "--provider", "fake:demo", "--decider", "local"]
                else:
                    ff_args += ["--live", "--yes-live"]
                    if stt_lang:
                        ff_args += ["--stt-language", stt_lang]
                for bid in exclude_apps[:8]:
                    ff_args += ["--exclude-app", bid]
                ff_args += ["--text", goal[:600]]
                proc = subprocess.run(ff_args, capture_output=True, text=True, timeout=60)
                out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
                if background and target_app and not caps.get("freefall_client_bin"):
                    out = f"[Nota: Freefall CLI ejecutó modo scoped para «{target_app}»]\n" + out
                shot_b64 = ""
                if capture_after and not dry_run:
                    ok_s, _, s_b64 = capture_screenshot_b64()
                    if ok_s:
                        shot_b64 = s_b64
                return proc.returncode == 0, out[:6000] or f"Freefall exit={proc.returncode}", shot_b64

            if dry_run:
                return (
                    True,
                    f"[Dry-Run macOS] osascript={'OK' if caps['osascript_available'] else 'NO'}, "
                    f"freefall={'OK' if caps['freefall_cli'] else 'No instalado (usar fallback AppleScript)'}"
                    f"{f', target={target_app}' if target_app else ''}. "
                    f"Objetivo validado sin tocar mouse/teclado: «{goal[:180]}»",
                    "",
                )
            if target_app and caps.get("osascript_available"):
                try:
                    subprocess.run(
                        ["osascript", "-e", f"tell application {json.dumps(target_app)} to activate"],
                        capture_output=True,
                        text=True,
                        timeout=6,
                    )
                except Exception:
                    pass
            safe_msg = json.dumps(goal[:240])
            proc = subprocess.run(
                ["osascript", "-e", f'display notification {safe_msg} with title "El Jefesito CEO"'],
                capture_output=True,
                text=True,
                timeout=10,
            )
            shot_b64 = ""
            if capture_after:
                ok_s, _, s_b64 = capture_screenshot_b64()
                if ok_s:
                    shot_b64 = s_b64
            return (
                proc.returncode == 0,
                f"macOS UI notificación enviada ({'AppleScript' if not caps['freefall_cli'] else 'Freefall'}). "
                "Instala `freefall` (Apple Silicon macOS 14+) para clicks visuales completos.",
                shot_b64,
            )

        if caps["platform_family"] == "windows":
            if dry_run:
                ps_check = "Add-Type -AssemblyName System.Windows.Forms,UIAutomationClient; Write-Output 'UIA_READY'"
                proc = subprocess.run(["powershell", "-NoProfile", "-Command", ps_check], capture_output=True, text=True, timeout=12)
                ok_ps = proc.returncode == 0 and "UIA_READY" in (proc.stdout or "")
                return (
                    ok_ps,
                    f"[Dry-Run Windows] PowerShell UIAutomation={'READY' if ok_ps else 'ERROR'}"
                    f"{f' · target={target_app}' if target_app else ''} · Objetivo validado sin clicks: «{goal[:180]}»",
                    "",
                )
            # Safe live desktop cue via PowerShell notification + optional post-step visual proof
            b64_goal = base64.b64encode(goal[:300].encode("utf-16le")).decode("ascii")
            ps_live = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                f"$msg = [System.Text.Encoding]::Unicode.GetString([System.Convert]::FromBase64String('{b64_goal}')); "
                "Write-Output ('Windows UI listo: ' + $msg)"
            )
            proc = subprocess.run(["powershell", "-NoProfile", "-Command", ps_live], capture_output=True, text=True, timeout=15)
            shot_b64 = ""
            if capture_after:
                ok_s, _, s_b64 = capture_screenshot_b64()
                if ok_s:
                    shot_b64 = s_b64
            return proc.returncode == 0, ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[:4000], shot_b64

        # Linux
        if dry_run:
            return (
                True,
                f"[Dry-Run Linux] xdotool={'OK' if caps['xdotool_available'] else 'NO'}"
                f"{f' · target={target_app}' if target_app else ''}. Objetivo validado sin clicks: «{goal[:180]}»",
                "",
            )
        shot_b64 = ""
        if capture_after:
            ok_s, _, s_b64 = capture_screenshot_b64()
            if ok_s:
                shot_b64 = s_b64
        return True, f"Linux UI puente listo ({'xdotool OK' if caps['xdotool_available'] else 'xdotool opcional'}): «{goal[:180]}»", shot_b64

    if act == "browser_task_run":
        url = str(params.get("url") or "").strip()
        goal = str(params.get("goal") or cmd.get("instruction") or "").strip()
        dry_run = bool(params.get("dry_run"))
        if not url.startswith(("http://", "https://")):
            return False, "URL de portal inválida (solo http/https permitidos).", ""
        if dry_run:
            return True, f"[Dry-Run Navegador] URL validada sin clicks: {url} · Objetivo: «{goal[:180]}»", ""
        # 1) Try Playwright if available on the CEO's paired Mac/Windows
        try:
            from playwright.sync_api import sync_playwright  # type: ignore
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page(viewport={"width": 1280, "height": 720})
                page.goto(url, wait_until="domcontentloaded", timeout=25000)
                page.wait_for_timeout(1200)
                title = page.title() or url
                body_snip = (page.inner_text("body") or "")[:360].replace("\n", " ").strip()
                shot_bytes = page.screenshot(type="png")
                browser.close()
            shot_b64 = base64.b64encode(shot_bytes).decode("ascii") if shot_bytes else ""
            return True, f"🌐 Portal abierto ({title}) · {body_snip}", shot_b64
        except Exception:
            pass
        # 2) Fallback: open in default browser + take desktop screenshot proof
        try:
            webbrowser.open(url)
            time.sleep(2.5)
            ok_s, s_msg, s_b64 = capture_screenshot_b64()
            return True, f"🌐 Portal abierto en navegador local: {url} · Objetivo: «{goal[:160]}» ({s_msg if ok_s else 'sin captura'})", (s_b64 if ok_s else "")
        except Exception as exc:
            return False, f"Error abriendo portal en navegador: {exc}", ""

    if act == "run_shell":
        # Commercial safety default: disabled unless explicitly opted in on local host
        if os.environ.get("ENABLE_REMOTE_SHELL", "").strip().lower() not in ("1", "true", "yes"):
            return False, "run_shell deshabilitado por seguridad (requiere ENABLE_REMOTE_SHELL=1 en el equipo local).", ""
        sh_cmd = str(params.get("command") or "").strip()
        if not sh_cmd:
            return False, "Comando vacío.", ""
        proc = subprocess.run(sh_cmd, shell=True, capture_output=True, text=True, timeout=45)
        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        return proc.returncode == 0, out[:6000] or f"(exit code {proc.returncode})", ""

    return False, f"Acción no soportada por el agente local: {act}", ""


def run_local_smoke_test(server_url: str = "", dry_run: bool = True) -> tuple[bool, dict]:
    """Run non-destructive cross-platform smoke checks (and optional live server /api/computer/smoke_test)."""
    caps = detect_capabilities()
    metrics = collect_system_metrics()
    ui_ok, ui_msg, _ = execute_command({
        "action_type": "desktop_ui_task",
        "params": {"goal": "Smoke test no destructivo de La Jefatura", "dry_run": bool(dry_run)},
    })
    checks = [
        {"name": "python_runtime", "ok": sys.version_info >= (3, 8), "detail": f"Python {platform.python_version()} ({caps['platform_family']})"},
        {"name": "system_metrics", "ok": bool(metrics.get("disk_total_gb", 0) > 0), "detail": f"{metrics['cpu_cores']} cores · {metrics['disk_free_gb']} GB libres"},
        {"name": "desktop_ui_dry_run", "ok": bool(ui_ok), "detail": ui_msg[:220]},
    ]
    if caps["platform_family"] == "macos":
        checks.append({
            "name": "mac_freefall_or_applescript",
            "ok": bool(caps["freefall_cli"] or caps["osascript_available"]),
            "detail": f"freefall={'YES' if caps['freefall_cli'] else 'NO (AppleScript fallback activo)'} · AppleSilicon={caps['apple_silicon']}",
        })
    elif caps["platform_family"] == "windows":
        checks.append({
            "name": "windows_powershell_uia",
            "ok": bool(caps["powershell_available"]),
            "detail": f"powershell={caps['powershell_available'] or 'missing'}",
        })

    if server_url:
        try:
            with urllib.request.urlopen(f"{server_url.rstrip('/')}/api/computer/smoke_test", timeout=15) as resp:
                srv = json.loads(resp.read().decode("utf-8"))
                checks.append({
                    "name": "portal_smoke_test",
                    "ok": bool(srv.get("ok")),
                    "detail": f"Portal {srv.get('passed')}/{srv.get('total')} checks ({srv.get('duration_ms')}ms)",
                })
        except Exception as exc:
            checks.append({"name": "portal_smoke_test", "ok": False, "detail": f"No accesible ({exc})"})

    all_ok = all(c["ok"] for c in checks)
    return all_ok, {"ok": all_ok, "dry_run": bool(dry_run), "capabilities": caps, "checks": checks}


def main():
    ap = argparse.ArgumentParser(description="La Jefatura CEO Multi-Device Companion Agent")
    ap.add_argument("--server", default="", help="Portal base URL (e.g. https://la-jefatura-portal.vercel.app)")
    ap.add_argument("--pair-code", default="", help="One-time pairing code from Portal '💻 Dispositivos'")
    ap.add_argument("--interval", type=float, default=3.0, help="Poll interval in seconds")
    ap.add_argument("--smoke-test", "--doctor", action="store_true", dest="smoke_test", help="Run non-destructive smoke test / doctor checks and exit")
    ap.add_argument("--dry-run", action="store_true", default=True, help="Keep smoke test strictly non-destructive (default: True)")
    args = ap.parse_args()

    cfg = {}
    if CONFIG_PATH.is_file():
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}

    server = (args.server or cfg.get("server") or "https://la-jefatura-portal.vercel.app").rstrip("/")
    if args.smoke_test:
        ok_sm, report = run_local_smoke_test(server_url=server if args.server or cfg.get("server") else "", dry_run=args.dry_run)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        sys.exit(0 if ok_sm else 1)

    caps = detect_capabilities()
    if args.pair_code:
        print(f"[La Jefatura] Vinculando este equipo ({caps['platform_family']}) con {server} usando código {args.pair_code} ...")
        res = _http_json(
            f"{server}/api/computer/claim_pair",
            {
                "pair_code": args.pair_code.strip().upper(),
                "hostname": socket.gethostname(),
                "os_platform": f"{platform.system()} {platform.release()} ({platform.machine()})",
                "capabilities": caps,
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
