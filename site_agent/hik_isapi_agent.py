#!/usr/bin/env python3
"""
La Jefatura — Site Agent for Hikvision NVR/DVR/IPC (runs on ANY PC/Mac on the same LAN as the recorder).

Capabilities:
  1. Real-time ISAPI event stream (`GET /ISAPI/Event/notification/alertStream`) -> POST `/api/cameras/events`
     (+ instant JPEG snapshot to `/api/cameras/cv_analyze` when `--snapshots` is set).
  2. Continuous periodic snapshot polling (`--poll-interval-sec 60`) across auto-discovered or explicit
     NVR channels (`--channels 1,2,3,4`) -> POST `/api/cameras/cv_analyze` so 80-class YOLO11n counts
     people, cars, trucks, and objects 24/7 even when smart alarms are not armed on the recorder.
"""
import argparse
import base64
import json
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET

import requests
from requests.auth import HTTPDigestAuth

NS = re.compile(r"\{[^}]*\}")


def strip(tag):
    return NS.sub("", tag)


def parse_event(xml_text):
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    d = {strip(e.tag): (e.text or "").strip() for e in root.iter()}
    if "eventType" not in d:
        return None
    return {
        "kind": d.get("eventType", "").lower(),
        "state": d.get("eventState", ""),
        "channel": d.get("channelID") or d.get("dynChannelID") or "",
        "time": d.get("dateTime", ""),
        "desc": d.get("eventDescription", ""),
        "region": d.get("regionID", ""),
    }


def discover_channels(args) -> list[tuple[int, str]]:
    """Auto-discover active NVR/DVR channels via ISAPI (or parse explicit --channels list)."""
    if getattr(args, "channels", ""):
        out = []
        for tok in str(args.channels).split(","):
            tok = tok.strip()
            if tok.isdigit() and int(tok) > 0:
                out.append((int(tok), f"Canal {int(tok)}"))
        if out:
            return out

    auth = HTTPDigestAuth(args.user, args.password)
    base = f"http://{args.host}:{args.port}"
    for ep in ("/ISAPI/ContentMgmt/InputProxy/channels", "/ISAPI/System/Video/inputs/channels"):
        try:
            r = requests.get(base + ep, auth=auth, timeout=10)
            if r.status_code != 200 or not r.text:
                continue
            root = ET.fromstring(r.text)
            chans = []
            for elem in root:
                cid, cname = None, ""
                for sub in elem.iter():
                    st = strip(sub.tag)
                    if st == "id" and cid is None and (sub.text or "").strip().isdigit():
                        cid = int(sub.text.strip())
                    elif st == "name" and not cname:
                        cname = (sub.text or "").strip()
                if cid and cid > 0:
                    chans.append((cid, cname or f"CH{cid:02d}"))
            if chans:
                return chans
        except Exception:
            continue
    return [(1, "CH01")]


def push_channel_snapshot(args, channel_no: int, zone_label: str = "general"):
    """Capture one ISAPI JPEG snapshot for `channel_no` and POST to `/api/cameras/cv_analyze`."""
    cam_id = f"{args.serial}-CH{int(channel_no):02d}"
    ch_id = int(channel_no) * 100 + 1
    snap_url = f"http://{args.host}:{args.port}/ISAPI/Streaming/channels/{ch_id}/picture"
    if args.dry_run:
        print(f"DRY SNAPSHOT {cam_id} -> {snap_url}")
        return
    sr = requests.get(snap_url, auth=HTTPDigestAuth(args.user, args.password), timeout=12)
    if sr.status_code == 200 and sr.content:
        b64_img = base64.b64encode(sr.content).decode("ascii")
        resp = requests.post(
            args.server.rstrip("/") + "/api/cameras/cv_analyze",
            json={
                "camera_id": cam_id,
                "site": getattr(args, "site", "site"),
                "zone": zone_label or f"CH{int(channel_no):02d}",
                "image_base64": b64_img,
            },
            headers={"X-MC-Token": args.token},
            timeout=25,
        )
        if resp.status_code == 200:
            rj = resp.json()
            c = rj.get("counts") or {}
            print(f"[YOLO11] {cam_id} ({zone_label}): pers={c.get('people',0)} veh={c.get('vehicles',0)} obj={c.get('objects',0)} ({rj.get('latency_ms',0)}ms)")


def periodic_snapshot_worker(args):
    interval = max(10, int(args.poll_interval_sec))
    chans = discover_channels(args)
    print(f"[snapshot-poller] active every {interval}s across {len(chans)} channel(s): {[c[0] for c in chans]}")
    while True:
        for ch_no, ch_name in chans:
            try:
                push_channel_snapshot(args, ch_no, ch_name)
            except Exception as exc:
                print(f"[snapshot-poller] {ch_no} warning:", exc)
            time.sleep(0.4)
        time.sleep(interval)


def stream(args):
    auth = HTTPDigestAuth(args.user, args.password)
    base = f"http://{args.host}:{args.port}"
    r = requests.get(base + "/ISAPI/System/deviceInfo", auth=auth, timeout=10)
    r.raise_for_status()
    print("connected:", re.sub(r"\s+", " ", r.text)[:160])
    buf = ""
    with requests.get(base + "/ISAPI/Event/notification/alertStream", auth=auth, stream=True, timeout=(10, 90)) as s:
        s.raise_for_status()
        for chunk in s.iter_content(chunk_size=1024, decode_unicode=False):
            buf += chunk.decode("utf-8", errors="ignore")
            while "</EventNotificationAlert>" in buf:
                end = buf.index("</EventNotificationAlert>") + len("</EventNotificationAlert>")
                start = buf.rfind("<EventNotificationAlert", 0, end)
                xml_text, buf = buf[start:end], buf[end:]
                ev = parse_event(xml_text)
                if (ev and ev["kind"] != "videoloss") or (ev and ev["state"] == "active"):
                    yield ev


def push(args, ev):
    cam_id = f"{args.serial}-CH{int(ev['channel'] or 0):02d}"
    payload = {
        "events": [
            {
                "cam": cam_id,
                "kind": ev["kind"],
                "zona": ev["desc"] or ev["kind"],
                "conf": 1.0,
                "nota": f"{ev['state']} {ev['time']} region={ev['region']}",
            }
        ]
    }
    if args.dry_run:
        print("DRY", json.dumps(payload, ensure_ascii=False))
        return
    requests.post(
        args.server.rstrip("/") + "/api/cameras/events",
        json=payload,
        headers={"X-MC-Token": args.token},
        timeout=15,
    )
    if getattr(args, "snapshots", False) and int(ev["channel"] or 0) > 0:
        try:
            push_channel_snapshot(args, int(ev["channel"]), ev["desc"] or ev["kind"] or "general")
        except Exception as exc:
            print("snapshot cv push warning:", exc)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--host", required=True)
    p.add_argument("--port", type=int, default=80)
    p.add_argument("--user", required=True)
    p.add_argument("--password", required=True)
    p.add_argument("--serial", required=True)
    p.add_argument("--server", default="https://la-jefatura-portal.vercel.app")
    p.add_argument("--token", default="")
    p.add_argument("--site", default="espacios")
    p.add_argument("--channels", default="", help="Comma-separated channel numbers (e.g. 1,2,4,8) or blank for auto-discovery")
    p.add_argument("--poll-interval-sec", type=int, default=0, help="Periodic JPEG snapshot interval in seconds for 24/7 YOLO11 counting (e.g. 60)")
    p.add_argument("--snapshots", action="store_true", help="Grab ISAPI JPEG snapshot on each event and run 80-class YOLO11 CV analysis")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    if a.poll_interval_sec > 0:
        t = threading.Thread(target=periodic_snapshot_worker, args=(a,), daemon=True)
        t.start()
    while True:
        try:
            for ev in stream(a):
                if ev["state"] in ("active", ""):
                    push(a, ev)
        except KeyboardInterrupt:
            sys.exit(0)
        except Exception as e:
            print("stream error, retry in 15s:", e)
            time.sleep(15)


if __name__ == "__main__":
    main()
