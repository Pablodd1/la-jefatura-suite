"""
La Jefatura Suite — Open-Source Deep Camera CV Engine (`server/camera_cv_engine.py`)

Max-capacity open-source computer vision analytics for CEO surveillance reporting:
  - Object Detection: 80-Class YOLO11n via lightweight ONNX Runtime (`yolo_onnx_detector.py`,
    ~45 ms CPU, zero PyTorch bloat), with Ultralytics PyTorch, OpenCV DNN, and OpenCV HOG fallbacks.
  - Multi-Object Tracking: Roboflow `supervision` (`sv.ByteTrack`) across video/RTSP frames.
  - Repeat People, Repeat Cars & Repeat Objects (Re-ID): OpenCV 3x2 spatial-grid HSV color
    histogram embeddings (L2-normalized 192-D vector) matched by cosine similarity across
    frames, hours, and cameras — tracking visit counts, first/last seen, cameras visited,
    and total dwell time in SQLite (`cam_cv_entities`).
  - Behavior & Anomaly Detection (`cam_cv_events`):
      * Loitering / extended dwell time
      * Repeat visitor / repeat vehicle alerts (visit_count >= 2)
      * Crowding / high occupancy
      * After-hours activity (<07:00 or >=20:00)
  - Zero-hallucination CEO Deep Report (`build_ceo_deep_report`): 100% deterministic SQL
    quantification (per-class, per-camera, per-site, unique vs repeat, dwell, latency, confidence).
"""
from __future__ import annotations

import base64
import json
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
import sqlite3
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from yolo_onnx_detector import (
    COCO_80_NAMES,
    detect_yolo11_onnx,
    find_onnx_weights,
    label_to_spanish,
    render_annotated_frame_b64,
)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
MODELS_DIR = DATA_DIR / "cv_models"
MODELS_DIR.mkdir(parents=True, exist_ok=True)
REPORTS_DIR = DATA_DIR / "camera_reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)
LATEST_FRAME_JSON = REPORTS_DIR / "latest_cv_frame.json"

_PROD_DIR = "/root/.openclaw/workspace/mission-control"
DB_PATH = os.environ.get("MC_DB_PATH") or (
    os.path.join(_PROD_DIR, "mc.db") if os.path.isdir(_PROD_DIR)
    else str(DATA_DIR / "mc.db")
)

PERSON_CLASSES = {"person"}
VEHICLE_CLASSES = {"car", "truck", "bus", "motorcycle", "bicycle", "train", "boat", "airplane"}
OBJECT_CLASSES = {
    "backpack", "handbag", "suitcase", "bottle", "chair", "laptop",
    "cell phone", "tv", "keyboard", "mouse", "book", "clock", "scissors",
    "umbrella", "box", "package", "couch", "dining table", "potted plant",
    "cup", "refrigerator", "microwave", "bench", "traffic light", "stop sign",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS cam_cv_frames (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    day TEXT NOT NULL,
    camera_id TEXT NOT NULL,
    site TEXT DEFAULT 'general',
    zone TEXT DEFAULT 'general',
    detector TEXT NOT NULL,
    people_count INT DEFAULT 0,
    vehicle_count INT DEFAULT 0,
    object_count INT DEFAULT 0,
    repeat_people_count INT DEFAULT 0,
    repeat_vehicle_count INT DEFAULT 0,
    behaviors_json TEXT DEFAULT '[]',
    detections_json TEXT DEFAULT '[]',
    latency_ms INT DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_cv_frames_day ON cam_cv_frames(day, camera_id);

CREATE TABLE IF NOT EXISTS cam_cv_entities (
    entity_id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    label TEXT NOT NULL,
    dominant_color TEXT DEFAULT '',
    embedding_json TEXT NOT NULL,
    first_seen_ts REAL NOT NULL,
    last_seen_ts REAL NOT NULL,
    first_seen_day TEXT NOT NULL,
    last_seen_day TEXT NOT NULL,
    visit_count INT DEFAULT 1,
    total_frames INT DEFAULT 1,
    total_dwell_sec REAL DEFAULT 0.0,
    cameras_json TEXT DEFAULT '[]',
    sites_json TEXT DEFAULT '[]',
    last_camera TEXT DEFAULT '',
    last_zone TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_cv_ent_cat ON cam_cv_entities(category, last_seen_day);

CREATE TABLE IF NOT EXISTS cam_cv_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    day TEXT NOT NULL,
    camera_id TEXT NOT NULL,
    site TEXT DEFAULT 'general',
    zone TEXT DEFAULT 'general',
    event_type TEXT NOT NULL,
    severity TEXT DEFAULT 'info',
    entity_id TEXT DEFAULT '',
    summary_es TEXT NOT NULL,
    summary_en TEXT NOT NULL,
    details_json TEXT DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS ix_cv_ev_day ON cam_cv_events(day, severity);
"""

_MODEL_LOCK = threading.Lock()
_YOLO_MODEL = None
_YOLO_ERROR = None
_MEM_LATEST_FRAMES: dict[str, dict[str, Any]] = {}


def _resolve_db_path(db_path: str | None = None) -> str:
    return str(db_path or os.environ.get("MC_DB_PATH") or DB_PATH)


def _is_default_live_db(db_path: str | None) -> bool:
    if db_path is not None:
        return False
    cur = os.path.abspath(_resolve_db_path(None))
    live_default = os.path.abspath(
        os.path.join(_PROD_DIR, "mc.db") if os.path.isdir(_PROD_DIR) else str(DATA_DIR / "mc.db")
    )
    return cur == live_default


def _db(db_path: str | None = None) -> sqlite3.Connection:
    p = _resolve_db_path(db_path)
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    conn = sqlite3.connect(p, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _classify_category(label: str) -> str:
    low = (label or "").strip().lower()
    if low in PERSON_CLASSES:
        return "person"
    if low in VEHICLE_CLASSES:
        return "vehicle"
    return "object"


def get_cv_stack_status() -> dict[str, Any]:
    """Report exact installed open-source CV libraries, weights, and 80-class readiness."""
    onnx_w = find_onnx_weights()
    pt_w = (MODELS_DIR / "yolo11n.pt").is_file()
    info: dict[str, Any] = {
        "opencv": getattr(cv2, "__version__", "unknown"),
        "numpy": getattr(np, "__version__", "unknown"),
        "ultralytics": None,
        "supervision": None,
        "onnxruntime": None,
        "torch": None,
        "cuda_available": False,
        "onnx_weights_cached": onnx_w is not None,
        "onnx_weights_file": onnx_w.name if onnx_w is not None else None,
        "pt_weights_cached": pt_w,
        "model_weights_cached": (onnx_w is not None) or pt_w,
        "reid_method": "OpenCV 3x2 Spatial-Grid HSV Histogram Cosine Re-ID (privacy-safe, non-biometric)",
        "tracker_method": "Roboflow Supervision ByteTrack",
    }
    for mod_name in ("ultralytics", "supervision", "onnxruntime", "torch"):
        try:
            m = __import__(mod_name)
            info[mod_name] = getattr(m, "__version__", "installed")
            if mod_name == "torch":
                info["cuda_available"] = bool(m.cuda.is_available())
        except Exception:
            info[mod_name] = None

    if onnx_w is not None and info["onnxruntime"]:
        active_det = "onnxruntime-yolo11n"
        yolo_80 = True
    elif info["ultralytics"] and pt_w:
        active_det = "ultralytics-yolo11n"
        yolo_80 = True
    elif onnx_w is not None:
        active_det = "opencv-dnn-yolo11n"
        yolo_80 = True
    else:
        active_det = "opencv-hog-fallback"
        yolo_80 = False

    info["active_detector"] = active_det
    info["yolo_80_classes_ready"] = yolo_80
    info["supported_classes_count"] = len(COCO_80_NAMES) if yolo_80 else 1
    info["classes_catalog"] = {
        "total_coco_classes": len(COCO_80_NAMES),
        "person_classes": sorted(PERSON_CLASSES),
        "vehicle_classes": sorted(VEHICLE_CLASSES),
        "highlighted_object_classes": sorted(OBJECT_CLASSES),
    }
    return info


def _get_yolo_model(model_name: str = "yolo11n.pt"):
    global _YOLO_MODEL, _YOLO_ERROR
    with _MODEL_LOCK:
        if _YOLO_MODEL is not None:
            return _YOLO_MODEL
        try:
            from ultralytics import YOLO
            weights_path = MODELS_DIR / model_name
            target = str(weights_path) if weights_path.is_file() else model_name
            _YOLO_MODEL = YOLO(target)
            _YOLO_ERROR = None
            return _YOLO_MODEL
        except Exception as exc:
            _YOLO_ERROR = str(exc)
            return None


def _dominant_color_name(bgr_crop: np.ndarray) -> str:
    if bgr_crop is None or bgr_crop.size == 0:
        return "desconocido"
    hsv = cv2.cvtColor(bgr_crop, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    mean_s = float(np.mean(s))
    mean_v = float(np.mean(v))
    if mean_v < 55:
        return "negro"
    if mean_s < 42:
        return "blanco" if mean_v > 175 else "gris"
    mask = s >= 42
    med_h = float(np.median(h[mask])) if np.any(mask) else float(np.median(h))
    if med_h < 10 or med_h >= 165:
        return "rojo"
    if med_h < 25:
        return "naranja"
    if med_h < 38:
        return "amarillo"
    if med_h < 85:
        return "verde"
    if med_h < 130:
        return "azul"
    return "morado"


def compute_appearance_embedding(bgr_crop: np.ndarray) -> list[float]:
    if bgr_crop is None or bgr_crop.size == 0 or bgr_crop.shape[0] < 4 or bgr_crop.shape[1] < 4:
        return []
    resized = cv2.resize(bgr_crop, (64, 96), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(resized, cv2.COLOR_BGR2HSV)
    feats: list[np.ndarray] = []
    rows, cols = 3, 2
    rh, cw = hsv.shape[0] // rows, hsv.shape[1] // cols
    for r in range(rows):
        for c in range(cols):
            patch = hsv[r * rh:(r + 1) * rh, c * cw:(c + 1) * cw]
            h_hist = cv2.calcHist([patch], [0], None, [16], [0, 180]).flatten()
            s_hist = cv2.calcHist([patch], [1], None, [8], [0, 256]).flatten()
            v_hist = cv2.calcHist([patch], [2], None, [8], [0, 256]).flatten()
            feats.append(np.concatenate([h_hist, s_hist, v_hist]))
    vec = np.concatenate(feats).astype(np.float32)
    norm = float(np.linalg.norm(vec))
    if norm > 1e-6:
        vec = vec / norm
    return [round(float(x), 4) for x in vec.tolist()]


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom <= 1e-8:
        return 0.0
    return float(np.dot(va, vb) / denom)


def _match_or_register_entity(
    conn: sqlite3.Connection,
    category: str,
    label: str,
    embedding: list[float],
    color_name: str,
    camera_id: str,
    site: str,
    zone: str,
    now_ts: float,
    day: str,
    revisit_gap_sec: float = 300.0,
) -> dict[str, Any]:
    threshold = 0.88 if category == "vehicle" else (0.85 if category == "person" else 0.87)
    rows = conn.execute(
        "SELECT * FROM cam_cv_entities WHERE category = ? ORDER BY last_seen_ts DESC LIMIT 250",
        (category,),
    ).fetchall()

    best_row = None
    best_sim = 0.0
    if embedding:
        for row in rows:
            try:
                emb = json.loads(row["embedding_json"])
            except Exception:
                continue
            sim = _cosine_similarity(embedding, emb)
            if sim > best_sim:
                best_sim = sim
                best_row = row

    if best_row is not None and best_sim >= threshold:
        eid = best_row["entity_id"]
        gap = max(0.0, now_ts - float(best_row["last_seen_ts"]))
        cams = json.loads(best_row["cameras_json"] or "[]")
        sites = json.loads(best_row["sites_json"] or "[]")
        switched_camera = bool(camera_id and best_row["last_camera"] and camera_id != best_row["last_camera"])
        new_visit = gap >= revisit_gap_sec or switched_camera
        visit_count = int(best_row["visit_count"]) + (1 if new_visit else 0)
        total_frames = int(best_row["total_frames"]) + 1
        dwell_add = min(gap, 60.0) if gap < revisit_gap_sec else 2.0
        total_dwell = round(float(best_row["total_dwell_sec"]) + dwell_add, 1)
        if camera_id and camera_id not in cams:
            cams.append(camera_id)
        if site and site not in sites:
            sites.append(site)
        try:
            old_v = np.asarray(json.loads(best_row["embedding_json"]), dtype=np.float32)
            new_v = np.asarray(embedding, dtype=np.float32)
            blended = 0.8 * old_v + 0.2 * new_v
            nrm = float(np.linalg.norm(blended))
            if nrm > 1e-6:
                blended = blended / nrm
            updated_emb_json = json.dumps([round(float(x), 4) for x in blended.tolist()])
        except Exception:
            updated_emb_json = best_row["embedding_json"]

        conn.execute(
            """
            UPDATE cam_cv_entities
               SET last_seen_ts = ?, last_seen_day = ?, visit_count = ?, total_frames = ?,
                   total_dwell_sec = ?, cameras_json = ?, sites_json = ?,
                   last_camera = ?, last_zone = ?, embedding_json = ?
             WHERE entity_id = ?
            """,
            (
                now_ts, day, visit_count, total_frames, total_dwell,
                json.dumps(cams, ensure_ascii=False), json.dumps(sites, ensure_ascii=False),
                camera_id, zone, updated_emb_json, eid,
            ),
        )
        return {
            "entity_id": eid,
            "is_repeat": visit_count >= 2,
            "new_visit": new_visit,
            "visit_count": visit_count,
            "total_dwell_sec": total_dwell,
            "similarity": round(best_sim, 3),
            "cameras_seen": cams,
            "dominant_color": best_row["dominant_color"] or color_name,
        }

    prefix = "PER" if category == "person" else ("VEH" if category == "vehicle" else "OBJ")
    cnt = conn.execute("SELECT COUNT(*) FROM cam_cv_entities WHERE category = ?", (category,)).fetchone()[0]
    eid = f"{prefix}-{cnt + 1:04d}"
    cams = [camera_id] if camera_id else []
    sites = [site] if site else []
    conn.execute(
        """
        INSERT INTO cam_cv_entities (
            entity_id, category, label, dominant_color, embedding_json,
            first_seen_ts, last_seen_ts, first_seen_day, last_seen_day,
            visit_count, total_frames, total_dwell_sec, cameras_json, sites_json,
            last_camera, last_zone
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, 1.0, ?, ?, ?, ?)
        """,
        (
            eid, category, label, color_name, json.dumps(embedding),
            now_ts, now_ts, day, day,
            json.dumps(cams, ensure_ascii=False), json.dumps(sites, ensure_ascii=False),
            camera_id, zone,
        ),
    )
    return {
        "entity_id": eid,
        "is_repeat": False,
        "new_visit": True,
        "visit_count": 1,
        "total_dwell_sec": 1.0,
        "similarity": 1.0,
        "cameras_seen": cams,
        "dominant_color": color_name,
    }


def _decode_image_input(image_input: Any) -> np.ndarray | None:
    """Decode validated in-memory image bytes / ndarray / base64 data URI only.

    Arbitrary local filesystem reads and unvalidated remote URL fetches are
    intentionally blocked (CWE-22 / CWE-918).
    """
    if isinstance(image_input, np.ndarray):
        return image_input
    if isinstance(image_input, (bytes, bytearray)):
        if len(image_input) > 10 * 1024 * 1024:
            return None
        arr = np.frombuffer(image_input, dtype=np.uint8)
        return cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if isinstance(image_input, str):
        s = image_input.strip()
        if not s or len(s) > 14 * 1024 * 1024:
            return None
        if s.startswith(("http://", "https://", "file://", "/", "\\")) or (len(s) > 2 and s[1] == ":"):
            return None
        if s.startswith("data:") and "," in s:
            s = s.split(",", 1)[1]
        try:
            raw = base64.b64decode(s, validate=True)
        except Exception:
            return None
        if len(raw) > 10 * 1024 * 1024:
            return None
        arr = np.frombuffer(raw, dtype=np.uint8)
        return cv2.imdecode(arr, cv2.IMREAD_COLOR)
    return None


def _run_detectors(frame: np.ndarray, conf: float = 0.30, force_fallback: bool = False) -> tuple[str, list[dict[str, Any]]]:
    """Run 80-class YOLO11n (ONNX Runtime -> Ultralytics PyTorch -> OpenCV DNN) or OpenCV HOG fallback."""
    h, w = frame.shape[:2]
    if not force_fallback:
        onnx_res = detect_yolo11_onnx(frame, classify_fn=_classify_category, conf=conf)
        if onnx_res is not None:
            return onnx_res

        model = _get_yolo_model("yolo11n.pt")
        if model is not None:
            results = model.predict(frame, conf=conf, verbose=False)
            dets: list[dict[str, Any]] = []
            for r in results:
                names = r.names or {}
                boxes = r.boxes
                if boxes is None:
                    continue
                for i in range(len(boxes)):
                    xyxy = boxes.xyxy[i].tolist()
                    cls_id = int(boxes.cls[i].item())
                    score = float(boxes.conf[i].item())
                    label = str(names.get(cls_id, cls_id)).lower()
                    x1, y1, x2, y2 = [max(0, int(v)) for v in xyxy]
                    x2, y2 = min(w, x2), min(h, y2)
                    dets.append({
                        "label": label,
                        "label_es": label_to_spanish(label),
                        "category": _classify_category(label),
                        "confidence": round(score, 3),
                        "bbox": [x1, y1, x2, y2],
                    })
            return "ultralytics-yolo11n", dets

    hog = cv2.HOGDescriptor()
    hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
    rects, weights = hog.detectMultiScale(frame, winStride=(8, 8), padding=(8, 8), scale=1.05)
    dets = []
    for (x, y, bw, bh), sc in zip(rects, weights):
        dets.append({
            "label": "person",
            "label_es": "Persona",
            "category": "person",
            "confidence": round(float(sc), 3),
            "bbox": [int(x), int(y), int(min(w, x + bw)), int(min(h, y + bh))],
        })
    return "opencv-hog-fallback", dets


def _save_latest_frame_record(record: dict[str, Any], db_path: str | None = None) -> None:
    key = os.path.abspath(_resolve_db_path(db_path))
    _MEM_LATEST_FRAMES[key] = record
    if _is_default_live_db(db_path):
        try:
            REPORTS_DIR.mkdir(parents=True, exist_ok=True)
            LATEST_FRAME_JSON.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass


def get_latest_analyzed_frame(db_path: str | None = None) -> dict[str, Any]:
    """Return the latest analyzed frame with annotated bounding-box JPEG preview & detections."""
    key = os.path.abspath(_resolve_db_path(db_path))
    if key in _MEM_LATEST_FRAMES:
        return {"ok": True, **_MEM_LATEST_FRAMES[key]}
    if _is_default_live_db(db_path) and LATEST_FRAME_JSON.is_file():
        try:
            data = json.loads(LATEST_FRAME_JSON.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                _MEM_LATEST_FRAMES[key] = data
                return {"ok": True, **data}
        except Exception:
            pass
    return {"ok": True, "has_frame": False, "annotated_image_b64": "", "detections": [], "counts": {}}


def analyze_frame(
    image_input: Any,
    camera_id: str = "CAM-01",
    site: str = "general",
    zone: str = "general",
    conf: float = 0.30,
    timestamp: float | None = None,
    revisit_gap_sec: float = 300.0,
    loiter_sec: float = 180.0,
    crowd_threshold: int = 5,
    db_path: str | None = None,
    force_fallback: bool = False,
    prebuilt_detections: list[dict[str, Any]] | None = None,
    return_annotated: bool = True,
) -> dict[str, Any]:
    """Analyze one camera frame with 80-class YOLO11n, Re-ID embeddings, behavior rules, and annotated preview."""
    t0 = time.monotonic()
    frame = _decode_image_input(image_input)
    if frame is None or frame.size == 0:
        return {"ok": False, "error": "invalid_or_empty_image"}

    now_ts = float(timestamp if timestamp is not None else time.time())
    day = time.strftime("%Y-%m-%d", time.localtime(now_ts))
    time_hms = time.strftime("%H:%M:%S", time.localtime(now_ts))
    hour = int(time.strftime("%H", time.localtime(now_ts)))

    if prebuilt_detections is not None:
        detector_name = "prebuilt-detections"
        raw_dets = list(prebuilt_detections)
    else:
        detector_name, raw_dets = _run_detectors(frame, conf=conf, force_fallback=force_fallback)

    conn = _db(db_path)
    enriched: list[dict[str, Any]] = []
    behaviors: list[dict[str, Any]] = []
    people_cnt = vehicle_cnt = object_cnt = 0
    repeat_people = repeat_vehicles = 0
    class_tally: dict[str, int] = {}

    h, w = frame.shape[:2]
    for d in raw_dets:
        x1, y1, x2, y2 = d["bbox"]
        x1, y1 = max(0, min(w - 1, int(x1))), max(0, min(h - 1, int(y1)))
        x2, y2 = max(x1 + 1, min(w, int(x2))), max(y1 + 1, min(h, int(y2)))
        crop = frame[y1:y2, x1:x2]
        color_name = _dominant_color_name(crop)
        emb = compute_appearance_embedding(crop)
        lbl = str(d.get("label", "object")).lower()
        lbl_es = d.get("label_es") or label_to_spanish(lbl)
        cat = d.get("category") or _classify_category(lbl)
        class_tally[lbl] = class_tally.get(lbl, 0) + 1

        reid = _match_or_register_entity(
            conn=conn, category=cat, label=lbl, embedding=emb, color_name=color_name,
            camera_id=camera_id, site=site, zone=zone, now_ts=now_ts, day=day,
            revisit_gap_sec=revisit_gap_sec,
        )
        item = {
            "label": lbl,
            "label_es": lbl_es,
            "category": cat,
            "confidence": round(float(d.get("confidence", 1.0)), 3),
            "bbox": [x1, y1, x2, y2],
            "dominant_color": reid["dominant_color"],
            "entity_id": reid["entity_id"],
            "is_repeat": reid["is_repeat"],
            "visit_count": reid["visit_count"],
            "total_dwell_sec": reid["total_dwell_sec"],
            "cameras_seen": reid["cameras_seen"],
        }
        enriched.append(item)

        if cat == "person":
            people_cnt += 1
            if reid["is_repeat"]:
                repeat_people += 1
                if reid["new_visit"]:
                    behaviors.append({
                        "event_type": "repeat_person",
                        "severity": "medium" if reid["visit_count"] >= 3 else "info",
                        "entity_id": reid["entity_id"],
                        "summary_es": f"Persona repetida {reid['entity_id']} ({reid['dominant_color']}) detectada por {reid['visit_count']}ª vez en {camera_id} ({zone}).",
                        "summary_en": f"Repeat person {reid['entity_id']} ({reid['dominant_color']}) seen {reid['visit_count']}x on {camera_id} ({zone}).",
                    })
        elif cat == "vehicle":
            vehicle_cnt += 1
            if reid["is_repeat"]:
                repeat_vehicles += 1
                if reid["new_visit"]:
                    behaviors.append({
                        "event_type": "repeat_vehicle",
                        "severity": "medium" if reid["visit_count"] >= 3 else "info",
                        "entity_id": reid["entity_id"],
                        "summary_es": f"Vehículo repetido {reid['entity_id']} ({lbl_es} {reid['dominant_color']}) detectado {reid['visit_count']} veces en {camera_id} ({zone}).",
                        "summary_en": f"Repeat vehicle {reid['entity_id']} ({lbl} {reid['dominant_color']}) seen {reid['visit_count']}x on {camera_id} ({zone}).",
                    })
        else:
            object_cnt += 1

        if reid["total_dwell_sec"] >= loiter_sec:
            behaviors.append({
                "event_type": "loitering",
                "severity": "high" if cat == "person" else "medium",
                "entity_id": reid["entity_id"],
                "summary_es": f"Permanencia prolongada ({int(reid['total_dwell_sec'])}s) de {reid['entity_id']} ({lbl_es}) en {camera_id} ({zone}).",
                "summary_en": f"Extended dwell ({int(reid['total_dwell_sec'])}s) by {reid['entity_id']} ({lbl}) on {camera_id} ({zone}).",
            })

    if people_cnt >= crowd_threshold:
        behaviors.append({
            "event_type": "crowding",
            "severity": "medium",
            "entity_id": "",
            "summary_es": f"Alta concentración en {camera_id} ({zone}): {people_cnt} personas simultáneas.",
            "summary_en": f"High occupancy on {camera_id} ({zone}): {people_cnt} people simultaneously.",
        })

    if (hour < 7 or hour >= 20) and (people_cnt > 0 or vehicle_cnt > 0):
        behaviors.append({
            "event_type": "after_hours",
            "severity": "high",
            "entity_id": "",
            "summary_es": f"Actividad fuera de horario ({hour:02d}:00) en {camera_id} ({zone}): {people_cnt} personas, {vehicle_cnt} vehículos.",
            "summary_en": f"After-hours activity ({hour:02d}:00) on {camera_id} ({zone}): {people_cnt} people, {vehicle_cnt} vehicles.",
        })

    latency_ms = int((time.monotonic() - t0) * 1000)
    cur = conn.execute(
        """
        INSERT INTO cam_cv_frames (
            ts, day, camera_id, site, zone, detector,
            people_count, vehicle_count, object_count,
            repeat_people_count, repeat_vehicle_count,
            behaviors_json, detections_json, latency_ms
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            now_ts, day, camera_id, site, zone, detector_name,
            people_cnt, vehicle_cnt, object_cnt,
            repeat_people, repeat_vehicles,
            json.dumps(behaviors, ensure_ascii=False),
            json.dumps(enriched, ensure_ascii=False),
            latency_ms,
        ),
    )
    frame_id = cur.lastrowid

    for b in behaviors:
        conn.execute(
            """
            INSERT INTO cam_cv_events (
                ts, day, camera_id, site, zone, event_type, severity,
                entity_id, summary_es, summary_en, details_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                now_ts, day, camera_id, site, zone,
                b["event_type"], b["severity"], b.get("entity_id", ""),
                b["summary_es"], b["summary_en"],
                json.dumps({"frame_id": frame_id}, ensure_ascii=False),
            ),
        )
    conn.commit()
    conn.close()

    counts_payload = {
        "people": people_cnt,
        "vehicles": vehicle_cnt,
        "objects": object_cnt,
        "repeat_people": repeat_people,
        "repeat_vehicles": repeat_vehicles,
        "total": len(enriched),
    }
    by_class_frame = [
        {"label": k, "label_es": label_to_spanish(k), "category": _classify_category(k), "count": v}
        for k, v in sorted(class_tally.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    annotated_b64 = ""
    if return_annotated:
        annotated_b64 = render_annotated_frame_b64(
            frame, enriched, camera_id=camera_id, site=site, detector=detector_name, latency_ms=latency_ms
        )
        _save_latest_frame_record(
            {
                "has_frame": True,
                "frame_id": frame_id,
                "day": day,
                "time": time_hms,
                "camera_id": camera_id,
                "site": site,
                "zone": zone,
                "detector": detector_name,
                "latency_ms": latency_ms,
                "resolution": f"{w}x{h}",
                "counts": counts_payload,
                "by_class": by_class_frame,
                "behaviors": behaviors,
                "detections": enriched,
                "annotated_image_b64": annotated_b64,
            },
            db_path=db_path,
        )

    return {
        "ok": True,
        "frame_id": frame_id,
        "day": day,
        "time": time_hms,
        "camera_id": camera_id,
        "site": site,
        "zone": zone,
        "detector": detector_name,
        "latency_ms": latency_ms,
        "resolution": f"{w}x{h}",
        "counts": counts_payload,
        "by_class": by_class_frame,
        "behaviors": behaviors,
        "detections": enriched,
        "annotated_image_b64": annotated_b64,
    }


def analyze_video_or_rtsp(
    source: str,
    camera_id: str = "RTSP-01",
    site: str = "general",
    zone: str = "general",
    max_frames: int = 20,
    sample_every_n: int = 10,
    conf: float = 0.30,
    db_path: str | None = None,
) -> dict[str, Any]:
    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        return {"ok": False, "error": f"unable_to_open_video_source:{source}"}

    tracker = None
    try:
        import supervision as sv
        tracker = sv.ByteTrack()
    except Exception:
        tracker = None

    processed = 0
    idx = 0
    track_ids_seen: set[int] = set()
    summaries: list[dict[str, Any]] = []
    last_annotated = ""
    try:
        while processed < max_frames:
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            idx += 1
            if (idx - 1) % max(1, sample_every_n) != 0:
                continue
            res = analyze_frame(
                frame, camera_id=camera_id, site=site, zone=zone, conf=conf,
                db_path=db_path, return_annotated=(processed == 0 or processed == max_frames - 1),
            )
            if res.get("annotated_image_b64"):
                last_annotated = res["annotated_image_b64"]
            if tracker is not None and res.get("detections"):
                try:
                    import supervision as sv
                    xyxy = np.array([d["bbox"] for d in res["detections"]], dtype=np.float32)
                    confs = np.array([d["confidence"] for d in res["detections"]], dtype=np.float32)
                    cls_ids = np.zeros(len(res["detections"]), dtype=int)
                    sv_dets = sv.Detections(xyxy=xyxy, confidence=confs, class_id=cls_ids)
                    tracked = tracker.update_with_detections(sv_dets)
                    if tracked.tracker_id is not None:
                        for tid in tracked.tracker_id.tolist():
                            if tid is not None:
                                track_ids_seen.add(int(tid))
                except Exception:
                    pass
            summaries.append(res.get("counts", {}))
            processed += 1
    finally:
        cap.release()

    return {
        "ok": True,
        "camera_id": camera_id,
        "frames_analyzed": processed,
        "bytetrack_active": tracker is not None,
        "unique_bytetrack_ids": len(track_ids_seen),
        "annotated_image_b64": last_annotated,
        "totals": {
            "people": sum(s.get("people", 0) for s in summaries),
            "vehicles": sum(s.get("vehicles", 0) for s in summaries),
            "objects": sum(s.get("objects", 0) for s in summaries),
            "repeat_people": sum(s.get("repeat_people", 0) for s in summaries),
            "repeat_vehicles": sum(s.get("repeat_vehicles", 0) for s in summaries),
        },
    }


def list_repeat_entities(
    category: str = "all",
    min_visits: int = 2,
    limit: int = 50,
    db_path: str | None = None,
) -> dict[str, Any]:
    conn = _db(db_path)
    if category and category != "all":
        rows = conn.execute(
            "SELECT * FROM cam_cv_entities WHERE category = ? AND visit_count >= ? ORDER BY visit_count DESC, last_seen_ts DESC LIMIT ?",
            (category, int(min_visits), int(limit)),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM cam_cv_entities WHERE visit_count >= ? ORDER BY visit_count DESC, last_seen_ts DESC LIMIT ?",
            (int(min_visits), int(limit)),
        ).fetchall()
    conn.close()
    items = [
        {
            "entity_id": r["entity_id"],
            "category": r["category"],
            "label": r["label"],
            "label_es": label_to_spanish(r["label"]),
            "dominant_color": r["dominant_color"],
            "visit_count": r["visit_count"],
            "total_frames": r["total_frames"],
            "total_dwell_sec": r["total_dwell_sec"],
            "first_seen": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["first_seen_ts"])),
            "last_seen": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["last_seen_ts"])),
            "cameras_seen": json.loads(r["cameras_json"] or "[]"),
            "sites_seen": json.loads(r["sites_json"] or "[]"),
            "last_camera": r["last_camera"],
            "last_zone": r["last_zone"],
        }
        for r in rows
    ]
    return {"ok": True, "count": len(items), "entities": items}


def build_ceo_deep_report(
    day: str | None = None,
    site: str = "all",
    lang: str = "es",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Build deterministic CEO camera intelligence & per-class YOLO11 quantification report."""
    target_day = day or time.strftime("%Y-%m-%d", time.localtime())
    is_en = str(lang).lower().startswith("en")
    conn = _db(db_path)

    where_site = "" if site in ("", "all") else " AND site = ?"
    params: tuple[Any, ...] = (target_day,) if not where_site else (target_day, site)

    frame_row = conn.execute(
        f"""
        SELECT COUNT(*) AS frames,
               COALESCE(SUM(people_count), 0) AS people_sum,
               COALESCE(SUM(vehicle_count), 0) AS vehicle_sum,
               COALESCE(SUM(object_count), 0) AS object_sum,
               COALESCE(SUM(repeat_people_count), 0) AS rep_people_sum,
               COALESCE(SUM(repeat_vehicle_count), 0) AS rep_vehicle_sum,
               COALESCE(MAX(people_count), 0) AS peak_people,
               COALESCE(MAX(vehicle_count), 0) AS peak_vehicles,
               COALESCE(AVG(latency_ms), 0) AS avg_latency
          FROM cam_cv_frames
         WHERE day = ? {where_site}
        """,
        params,
    ).fetchone()

    det_rows = conn.execute(
        f"SELECT detections_json FROM cam_cv_frames WHERE day = ? {where_site}",
        params,
    ).fetchall()

    cam_rows = conn.execute(
        f"""
        SELECT camera_id, site, zone,
               COUNT(*) AS frames,
               COALESCE(SUM(people_count), 0) AS people,
               COALESCE(SUM(vehicle_count), 0) AS vehicles,
               COALESCE(SUM(object_count), 0) AS objects,
               COALESCE(AVG(latency_ms), 0) AS avg_lat
          FROM cam_cv_frames
         WHERE day = ? {where_site}
         GROUP BY camera_id, site, zone
         ORDER BY people DESC, vehicles DESC, objects DESC
        """,
        params,
    ).fetchall()

    site_rows = conn.execute(
        f"""
        SELECT site,
               COUNT(*) AS frames,
               COUNT(DISTINCT camera_id) AS cameras_active,
               COALESCE(SUM(people_count), 0) AS people,
               COALESCE(SUM(vehicle_count), 0) AS vehicles,
               COALESCE(SUM(object_count), 0) AS objects
          FROM cam_cv_frames
         WHERE day = ? {where_site}
         GROUP BY site
         ORDER BY frames DESC
        """,
        params,
    ).fetchall()

    ev_rows = conn.execute(
        f"""
        SELECT ts, camera_id, site, zone, event_type, severity, entity_id, summary_es, summary_en
          FROM cam_cv_events
         WHERE day = ? {where_site}
         ORDER BY CASE severity WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END, ts DESC
         LIMIT 50
        """,
        params,
    ).fetchall()

    ent_day_rows = conn.execute(
        "SELECT category, label, visit_count, total_dwell_sec FROM cam_cv_entities WHERE last_seen_day = ?",
        (target_day,),
    ).fetchall()
    conn.close()

    uniq_people = sum(1 for r in ent_day_rows if r["category"] == "person")
    uniq_vehicles = sum(1 for r in ent_day_rows if r["category"] == "vehicle")
    uniq_objects = sum(1 for r in ent_day_rows if r["category"] == "object")

    ent_by_label: dict[str, dict[str, int]] = {}
    dwells: list[float] = []
    for r in ent_day_rows:
        lbl = str(r["label"] or "object").lower()
        slot = ent_by_label.setdefault(lbl, {"unique": 0, "repeat": 0})
        slot["unique"] += 1
        if int(r["visit_count"] or 0) >= 2:
            slot["repeat"] += 1
        dwells.append(float(r["total_dwell_sec"] or 0.0))

    class_stats: dict[str, dict[str, Any]] = {}
    all_confs: list[float] = []
    for dr in det_rows:
        try:
            arr = json.loads(dr["detections_json"] or "[]")
        except Exception:
            continue
        for item in arr:
            lbl = str(item.get("label") or "object").lower()
            cf = float(item.get("confidence") or 1.0)
            all_confs.append(cf)
            st_c = class_stats.setdefault(lbl, {"detections": 0, "conf_sum": 0.0})
            st_c["detections"] += 1
            st_c["conf_sum"] += cf

    total_dets_all = sum(v["detections"] for v in class_stats.values())
    by_class = []
    for lbl, st_c in sorted(class_stats.items(), key=lambda kv: (-kv[1]["detections"], kv[0])):
        eb = ent_by_label.get(lbl, {"unique": 0, "repeat": 0})
        cnt_d = st_c["detections"]
        by_class.append({
            "label": lbl,
            "label_es": label_to_spanish(lbl),
            "category": _classify_category(lbl),
            "detections": cnt_d,
            "unique_entities": eb["unique"],
            "repeat_entities": eb["repeat"],
            "avg_confidence_pct": round(100.0 * (st_c["conf_sum"] / max(1, cnt_d)), 1),
            "share_pct": round(100.0 * cnt_d / max(1, total_dets_all), 1),
        })

    repeats_all = list_repeat_entities(category="all", min_visits=2, limit=30, db_path=db_path)["entities"]
    repeat_people_list = [e for e in repeats_all if e["category"] == "person"]
    repeat_vehicles_list = [e for e in repeats_all if e["category"] == "vehicle"]
    repeat_objects_list = [e for e in repeats_all if e["category"] == "object"]

    frames_n = int(frame_row["frames"]) if frame_row else 0
    counts = {
        "frames_analyzed": frames_n,
        "total_detections": total_dets_all,
        "active_cameras_count": len(cam_rows),
        "people_detections": int(frame_row["people_sum"]) if frame_row else 0,
        "unique_people": int(uniq_people),
        "repeat_people_entities": len(repeat_people_list),
        "vehicle_detections": int(frame_row["vehicle_sum"]) if frame_row else 0,
        "unique_vehicles": int(uniq_vehicles),
        "repeat_vehicle_entities": len(repeat_vehicles_list),
        "object_detections": int(frame_row["object_sum"]) if frame_row else 0,
        "unique_objects": int(uniq_objects),
        "repeat_object_entities": len(repeat_objects_list),
        "peak_people_in_frame": int(frame_row["peak_people"]) if frame_row else 0,
        "peak_vehicles_in_frame": int(frame_row["peak_vehicles"]) if frame_row else 0,
    }

    behaviors = [
        {
            "time": time.strftime("%H:%M:%S", time.localtime(r["ts"])),
            "camera_id": r["camera_id"],
            "site": r["site"],
            "zone": r["zone"],
            "event_type": r["event_type"],
            "severity": r["severity"],
            "entity_id": r["entity_id"],
            "summary": r["summary_en"] if is_en else r["summary_es"],
        }
        for r in ev_rows
    ]
    sev_counts = {"high": 0, "medium": 0, "info": 0}
    type_counts: dict[str, int] = {}
    for b in behaviors:
        sv_k = b["severity"] if b["severity"] in sev_counts else "info"
        sev_counts[sv_k] += 1
        type_counts[b["event_type"]] = type_counts.get(b["event_type"], 0) + 1

    by_camera = [
        {
            "camera_id": r["camera_id"],
            "site": r["site"],
            "zone": r["zone"],
            "frames": r["frames"],
            "people": r["people"],
            "vehicles": r["vehicles"],
            "objects": r["objects"],
            "avg_latency_ms": int(round(float(r["avg_lat"] or 0))),
        }
        for r in cam_rows
    ]
    by_site = [
        {
            "site": r["site"],
            "frames": r["frames"],
            "cameras_active": r["cameras_active"],
            "people": r["people"],
            "vehicles": r["vehicles"],
            "objects": r["objects"],
        }
        for r in site_rows
    ]

    stack = get_cv_stack_status()
    avg_lat_ms = int(round(float(frame_row["avg_latency"] or 0))) if frame_row else 0
    avg_conf_pct = round(100.0 * (sum(all_confs) / len(all_confs)), 1) if all_confs else 0.0
    performance_kpis = {
        "active_detector": stack.get("active_detector"),
        "yolo_80_classes_ready": bool(stack.get("yolo_80_classes_ready")),
        "supported_classes_count": stack.get("supported_classes_count", 80),
        "avg_latency_ms": avg_lat_ms,
        "avg_confidence_pct": avg_conf_pct,
        "repeat_rate_people_pct": round(100.0 * len(repeat_people_list) / uniq_people, 1) if uniq_people else 0.0,
        "repeat_rate_vehicles_pct": round(100.0 * len(repeat_vehicles_list) / uniq_vehicles, 1) if uniq_vehicles else 0.0,
        "max_dwell_sec": round(max(dwells), 1) if dwells else 0.0,
        "avg_dwell_sec": round(sum(dwells) / len(dwells), 1) if dwells else 0.0,
        "alerts_by_severity": sev_counts,
        "alerts_by_type": type_counts,
    }

    latest_rec = get_latest_analyzed_frame(db_path=db_path)
    latest_meta = {
        "has_frame": bool(latest_rec.get("has_frame")),
        "frame_id": latest_rec.get("frame_id"),
        "day": latest_rec.get("day"),
        "time": latest_rec.get("time"),
        "camera_id": latest_rec.get("camera_id"),
        "site": latest_rec.get("site"),
        "zone": latest_rec.get("zone"),
        "detector": latest_rec.get("detector"),
        "latency_ms": latest_rec.get("latency_ms"),
        "resolution": latest_rec.get("resolution"),
        "counts": latest_rec.get("counts") or {},
        "by_class": latest_rec.get("by_class") or [],
        "has_annotated_image": bool(latest_rec.get("annotated_image_b64")),
    }

    det_badge = f"YOLO11n 80-Clases ({stack.get('active_detector')})" if stack.get("yolo_80_classes_ready") else str(stack.get("active_detector"))
    if frames_n == 0:
        provenance_note = (
            f"Motor {det_badge} activo + OpenCV Re-ID listo en la nube, con 0 fotogramas ingeridos hoy. "
            "Sube una captura con «Subir y Analizar Foto» o activa hik_isapi_agent.py en la LAN para poblar conteos reales."
            if not is_en
            else f"Engine {det_badge} active + OpenCV Re-ID ready in the cloud, with 0 live frames ingested today. "
            "Upload a snapshot or run hik_isapi_agent.py on the LAN to populate live counts."
        )
    else:
        top_cls_txt = ", ".join(f"{c['label_es']}: {c['detections']}" for c in by_class[:5]) or "sin objetos"
        provenance_note = (
            f"Cuantificación determinista YOLO11 ({det_badge} · {avg_lat_ms}ms prom · {avg_conf_pct}% conf) sobre {frames_n} fotograma(s) reales hoy: "
            f"{top_cls_txt}."
        )

    cls_line = ", ".join(f"{c['label_es']} ({c['detections']} det / {c['unique_entities']} ún.)" for c in by_class[:6]) or "Sin clases detectadas aún"
    lines_es = [
        f"📹 REPORTE PROFUNDO YOLO11 (80 CLASES) PARA EL CEO ({target_day})",
        f"• Motor activo: {det_badge} · Fotogramas analizados: {frames_n} · Latencia prom.: {avg_lat_ms} ms · Confianza prom.: {avg_conf_pct}%",
        f"• Personas: {counts['people_detections']} detecciones | {uniq_people} únicas | {len(repeat_people_list)} repetidas (pico simultáneo: {counts['peak_people_in_frame']})",
        f"• Vehículos: {counts['vehicle_detections']} detecciones | {uniq_vehicles} únicos | {len(repeat_vehicles_list)} repetidos (pico simultáneo: {counts['peak_vehicles_in_frame']})",
        f"• Objetos / Equipos: {counts['object_detections']} detecciones ({uniq_objects} únicos)",
        f"• Desglose por clase YOLO11: {cls_line}",
        f"• Alertas de comportamiento: {len(behaviors)} (Alta: {sev_counts['high']} · Media: {sev_counts['medium']} · Info: {sev_counts['info']})",
    ]
    for b in behaviors[:8]:
        lines_es.append(f"  - [{b['severity'].upper()}] {b['time']} · {b['summary']}")

    spoken_es = (
        f"Motor YOLO once de ochenta clases listo en vivo, aún con cero fotogramas analizados hoy. Sube una captura o conecta el agente local para iniciar el conteo."
        if frames_n == 0
        else (
            f"Resumen de visión YOLO once hoy: {frames_n} fotogramas analizados en {len(cam_rows)} cámaras con {avg_conf_pct} por ciento de confianza. "
            f"Detecté {uniq_people} personas únicas con pico de {counts['peak_people_in_frame']}, {len(repeat_people_list)} repetidas; "
            f"{uniq_vehicles} vehículos únicos, {len(repeat_vehicles_list)} repetidos; "
            f"{counts['object_detections']} objetos y {len(behaviors)} alertas de comportamiento."
        )
    )

    return {
        "ok": True,
        "day": target_day,
        "site": site,
        "provenance": "live_cv_measured" if frames_n > 0 else "cv_engine_ready_awaiting_frames",
        "provenance_note": provenance_note,
        "cv_stack": stack,
        "counts": counts,
        "by_class": by_class,
        "by_camera": by_camera,
        "by_site": by_site,
        "performance_kpis": performance_kpis,
        "latest_frame": latest_meta,
        "repeat_people": repeat_people_list,
        "repeat_vehicles": repeat_vehicles_list,
        "repeat_objects": repeat_objects_list,
        "behavior_alerts": behaviors,
        "ceo_summary_text": "\n".join(lines_es),
        "spoken_summary_es": spoken_es,
    }
