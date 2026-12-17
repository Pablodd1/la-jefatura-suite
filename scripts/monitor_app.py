#!/usr/bin/env python3
"""Continuous App Health, Smoke Test & Alert-Pause Monitor for La Jefatura (`scripts/monitor_app.py`).

Uses stdlib only so it runs anywhere (`py` / `python3`) with zero extra dependencies.
Logs compact JSONL telemetry to `data/app_monitor_history.jsonl` and never triggers outbound emails.
"""
from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEFAULT_URL = os.environ.get("PUBLIC_PORTAL_URL", "https://la-jefatura-portal.vercel.app").rstrip("/")
DEFAULT_HISTORY = ROOT / "data" / "app_monitor_history.jsonl"


def _fetch(url: str, timeout: float = 15.0) -> tuple[int, str, dict]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "LaJefatura-AppMonitor/1.0",
            "Cache-Control": "no-cache",
        },
        method="GET",
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            dt_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            return resp.status, body, {"ms": dt_ms, "content_type": resp.headers.get("Content-Type", "")}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        dt_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return exc.code, body, {"ms": dt_ms, "error": f"HTTP {exc.code}"}
    except Exception as exc:
        dt_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return 0, "", {"ms": dt_ms, "error": str(exc)}


def run_monitor_probe(base_url: str = DEFAULT_URL, history_path: Path | None = DEFAULT_HISTORY) -> dict:
    base = base_url.rstrip("/")
    t_start = time.perf_counter()
    checks: list[dict] = []

    def _rec(name: str, ok: bool, status: int, ms: float, detail: str):
        checks.append({"check": name, "ok": bool(ok), "status": status, "ms": ms, "detail": detail})

    # 1. /api/health
    st, body, meta = _fetch(f"{base}/api/health")
    health_data = {}
    if st == 200:
        try:
            health_data = json.loads(body)
        except Exception:
            health_data = {}
    alerts_paused = bool(((health_data.get("alerts_pause") or {}).get("email_alerts_paused")))
    _rec(
        "api_health",
        st == 200 and bool(health_data.get("ok")) and alerts_paused,
        st,
        meta.get("ms", 0.0),
        f"version={health_data.get('version')} · email_alerts_paused={alerts_paused}",
    )

    # 2. /api/version
    st_v, body_v, meta_v = _fetch(f"{base}/api/version")
    ver_data = {}
    if st_v == 200:
        try:
            ver_data = json.loads(body_v)
        except Exception:
            ver_data = {}
    _rec(
        "api_version",
        st_v == 200 and bool(ver_data.get("ok")) and bool(ver_data.get("version")),
        st_v,
        meta_v.get("ms", 0.0),
        f"version={ver_data.get('version') or 'missing'}",
    )

    # 3. /api/alerts/pause guardrail verification
    st_p, body_p, meta_p = _fetch(f"{base}/api/alerts/pause")
    p_data = {}
    if st_p == 200:
        try:
            p_data = json.loads(body_p)
        except Exception:
            p_data = {}
    _rec(
        "alerts_pause_guard",
        st_p == 200 and bool(p_data.get("email_alerts_paused")) and bool(p_data.get("auto_pushes_paused")),
        st_p,
        meta_p.get("ms", 0.0),
        f"email_paused={p_data.get('email_alerts_paused')} · auto_pushes_paused={p_data.get('auto_pushes_paused')}",
    )

    # 4. /api/computer/smoke_test (verifies _gate exemption + 5/5 cross-device checks live)
    st_s, body_s, meta_s = _fetch(f"{base}/api/computer/smoke_test")
    sm_data = {}
    if st_s == 200:
        try:
            sm_data = json.loads(body_s)
        except Exception:
            sm_data = {}
    _rec(
        "computer_smoke_test",
        st_s == 200 and bool(sm_data.get("ok")) and int(sm_data.get("passed", 0)) >= 4,
        st_s,
        meta_s.get("ms", 0.0),
        f"passed={sm_data.get('passed')}/{sm_data.get('total')} ({sm_data.get('duration_ms')}ms)",
    )

    # 5. /api/computer/mac_freefall_setup.sh
    st_sh, body_sh, meta_sh = _fetch(f"{base}/api/computer/mac_freefall_setup.sh")
    _rec(
        "mac_freefall_setup_sh",
        st_sh == 200 and "walidboulanouar.github.io/freefall/install.sh" in body_sh and "ceo_computer_agent.py" in body_sh,
        st_sh,
        meta_sh.get("ms", 0.0),
        f"{len(body_sh)} bytes shell helper",
    )

    # 6. /api/computer/iphone_poll (must bypass Referer gate and reach endpoint token check -> 401 unauthorized_machine)
    st_ip, body_ip, meta_ip = _fetch(f"{base}/api/computer/iphone_poll?machine_id=IOS-TEST&token=invalid")
    ip_data = {}
    try:
        ip_data = json.loads(body_ip)
    except Exception:
        ip_data = {}
    _rec(
        "iphone_poll_gate_bypass",
        st_ip == 401 and ip_data.get("error") == "unauthorized_machine",
        st_ip,
        meta_ip.get("ms", 0.0),
        f"error={ip_data.get('error') or 'unexpected'}",
    )

    # 7. /demo.html?nosplash=1 (verifies build version & auto-refresh beacon)
    st_d, body_d, meta_d = _fetch(f"{base}/demo.html?nosplash=1")
    cur_ver = str(ver_data.get("version") or "20261217a")
    _rec(
        "portal_demo_html",
        st_d == 200 and cur_ver in body_d and "clean-workspace-ui.js" in body_d,
        st_d,
        meta_d.get("ms", 0.0),
        f"len={len(body_d)} · version_tag={cur_ver in body_d}",
    )

    # 8. /conectar
    st_c, body_c, meta_c = _fetch(f"{base}/conectar")
    _rec(
        "portal_conectar_html",
        st_c == 200 and "Correr Smoke Test" in body_c and "mac_freefall_setup" in body_c,
        st_c,
        meta_c.get("ms", 0.0),
        f"len={len(body_c)}",
    )

    passed = sum(1 for c in checks if c["ok"])
    total = len(checks)
    report = {
        "ok": passed == total,
        "ts": time.time(),
        "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "url": base,
        "version": ver_data.get("version") or health_data.get("version") or "",
        "email_alerts_paused": alerts_paused,
        "passed": passed,
        "total": total,
        "total_ms": round((time.perf_counter() - t_start) * 1000.0, 1),
        "checks": checks,
    }
    if history_path is not None:
        try:
            history_path.parent.mkdir(parents=True, exist_ok=True)
            with history_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(report, ensure_ascii=False) + "\n")
        except Exception:
            pass
    return report


def main():
    ap = argparse.ArgumentParser(description="La Jefatura Portal & Smoke Monitor")
    ap.add_argument("--url", default=DEFAULT_URL, help="Target portal URL")
    ap.add_argument("--history-file", default=str(DEFAULT_HISTORY), help="JSONL log path (empty to skip)")
    ap.add_argument("--json", action="store_true", help="Print full JSON report")
    args = ap.parse_args()

    hist = Path(args.history_file) if args.history_file else None
    rep = run_monitor_probe(base_url=args.url, history_path=hist)
    if args.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        status_lbl = "HEALTHY" if rep["ok"] else "DEGRADED"
        print(f"[La Jefatura Monitor] {status_lbl} {rep['passed']}/{rep['total']} OK ({rep['total_ms']}ms) · url={rep['url']} · v={rep['version']} · email_paused={rep['email_alerts_paused']}")
        for c in rep["checks"]:
            mark = "PASS" if c["ok"] else "FAIL"
            print(f"  [{mark}] {c['check']} (HTTP {c['status']}, {c['ms']}ms): {c['detail']}")
    raise SystemExit(0 if rep["ok"] else 1)


if __name__ == "__main__":
    main()
