"""
La Jefatura Suite — Lightweight 80-Class YOLO11n ONNX Detector & Frame Annotator
(`server/yolo_onnx_detector.py`)

Runs full 80-class Ultralytics YOLO11n (`yolo11n.onnx`, ~10.2 MB) in ~35-55 ms on CPU
using `onnxruntime` (or `cv2.dnn` fallback) without requiring a 2 GB PyTorch install.
"""
from __future__ import annotations

import base64
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
import threading
from pathlib import Path
from typing import Any

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

COCO_80_NAMES: tuple[str, ...] = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck",
    "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench",
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra",
    "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
    "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup",
    "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse",
    "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear",
    "hair drier", "toothbrush",
)

COCO_ES_LABELS: dict[str, str] = {
    "person": "Persona",
    "bicycle": "Bicicleta",
    "car": "Automóvil",
    "motorcycle": "Motocicleta",
    "airplane": "Avión",
    "bus": "Autobús / Buseta",
    "train": "Tren",
    "truck": "Camión / Furgón",
    "boat": "Embarcación",
    "traffic light": "Semáforo",
    "fire hydrant": "Hidrante",
    "stop sign": "Señal Pare",
    "parking meter": "Parquímetro",
    "bench": "Banca",
    "bird": "Ave",
    "cat": "Gato",
    "dog": "Perro",
    "horse": "Caballo",
    "backpack": "Morral / Mochila",
    "umbrella": "Paraguas",
    "handbag": "Bolso / Cartera",
    "tie": "Corbata",
    "suitcase": "Maleta / Equipaje",
    "bottle": "Botella",
    "wine glass": "Copa",
    "cup": "Taza / Vaso",
    "chair": "Silla",
    "couch": "Sofá",
    "potted plant": "Planta",
    "bed": "Camilla / Cama",
    "dining table": "Mesa",
    "toilet": "Sanitario",
    "tv": "Monitor / TV",
    "laptop": "Portátil / Laptop",
    "mouse": "Mouse",
    "remote": "Control Remoto",
    "keyboard": "Teclado",
    "cell phone": "Celular",
    "microwave": "Microondas",
    "oven": "Horno",
    "refrigerator": "Nevera",
    "book": "Libro / Carpeta",
    "clock": "Reloj",
    "vase": "Florero",
    "scissors": "Tijeras",
    "box": "Caja",
    "package": "Paquete / Estiba",
}

_ORT_LOCK = threading.Lock()
_ORT_SESSION = None
_ORT_INPUT_NAME = ""
_ORT_ERROR: str | None = None
_DNN_NET = None


def label_to_spanish(label: str) -> str:
    low = (label or "").strip().lower()
    if low in COCO_ES_LABELS:
        return COCO_ES_LABELS[low]
    return low.replace("_", " ").title() if low else "Objeto"


def find_onnx_weights() -> Path | None:
    candidates = (
        HERE / "models" / "yolo11n.onnx",
        ROOT / "data" / "cv_models" / "yolo11n.onnx",
    )
    for p in candidates:
        if p.is_file() and p.stat().st_size > 100_000:
            return p
    return None


def _get_ort_session():
    global _ORT_SESSION, _ORT_INPUT_NAME, _ORT_ERROR
    with _ORT_LOCK:
        if _ORT_SESSION is not None:
            return _ORT_SESSION, _ORT_INPUT_NAME
        onnx_path = find_onnx_weights()
        if onnx_path is None:
            _ORT_ERROR = "yolo11n.onnx_not_found"
            return None, ""
        try:
            import onnxruntime as ort

            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 2
            opts.inter_op_num_threads = 1
            opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            sess = ort.InferenceSession(
                str(onnx_path),
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )
            _ORT_SESSION = sess
            _ORT_INPUT_NAME = sess.get_inputs()[0].name
            _ORT_ERROR = None
            return _ORT_SESSION, _ORT_INPUT_NAME
        except Exception as exc:
            _ORT_ERROR = str(exc)
            return None, ""


def _preprocess_letterbox(frame: np.ndarray, imgsz: int = 640) -> tuple[np.ndarray, float, int, int]:
    h, w = frame.shape[:2]
    scale = min(float(imgsz) / max(1, w), float(imgsz) / max(1, h))
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    dw = (imgsz - nw) / 2.0
    dh = (imgsz - nh) / 2.0
    resized = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_LINEAR)
    top = int(round(dh - 0.1))
    bottom = int(round(dh + 0.1))
    left = int(round(dw - 0.1))
    right = int(round(dw + 0.1))
    padded = cv2.copyMakeBorder(
        resized, top, bottom, left, right, cv2.BORDER_CONSTANT, value=(114, 114, 114)
    )
    rgb = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    blob = np.transpose(rgb, (2, 0, 1))[None, ...]
    return np.ascontiguousarray(blob), scale, left, top


def _decode_yolo_output(
    raw_output: np.ndarray,
    orig_w: int,
    orig_h: int,
    scale: float,
    pad_left: int,
    pad_top: int,
    conf: float,
    iou: float,
    classify_fn,
) -> list[dict[str, Any]]:
    pred = raw_output[0] if raw_output.ndim == 3 else raw_output
    if pred.shape[0] == 84 and pred.shape[1] != 84:
        pred = pred.T  # -> (8400, 84)

    scores_mat = pred[:, 4:84]
    cls_ids = np.argmax(scores_mat, axis=1)
    max_scores = scores_mat[np.arange(scores_mat.shape[0]), cls_ids]

    keep_mask = max_scores >= float(conf)
    if not np.any(keep_mask):
        return []

    f_boxes = pred[keep_mask, :4]
    f_scores = max_scores[keep_mask]
    f_cls = cls_ids[keep_mask]

    # Batched per-class NMS using class coordinate offset so person + vehicle/object overlap never collides
    offset_xywh: list[list[float]] = []
    unscaled_xyxy: list[list[int]] = []
    for i in range(len(f_boxes)):
        cx, cy, bw, bh = (float(v) for v in f_boxes[i])
        cls_offset = float(int(f_cls[i]) * 4096)
        x_tl = cx - bw / 2.0
        y_tl = cy - bh / 2.0
        offset_xywh.append([x_tl + cls_offset, y_tl + cls_offset, bw, bh])

        x1 = max(0, min(orig_w, int(round((x_tl - pad_left) / scale))))
        y1 = max(0, min(orig_h, int(round((y_tl - pad_top) / scale))))
        x2 = max(0, min(orig_w, int(round((cx + bw / 2.0 - pad_left) / scale))))
        y2 = max(0, min(orig_h, int(round((cy + bh / 2.0 - pad_top) / scale))))
        unscaled_xyxy.append([x1, y1, max(x1 + 1, x2), max(y1 + 1, y2)])

    nms_idxs = cv2.dnn.NMSBoxes(offset_xywh, f_scores.tolist(), float(conf), float(iou))
    if nms_idxs is None or len(nms_idxs) == 0:
        return []

    flat_idxs = np.asarray(nms_idxs).flatten().tolist()
    dets: list[dict[str, Any]] = []
    for idx in flat_idxs:
        cid = int(f_cls[idx])
        lbl = COCO_80_NAMES[cid] if 0 <= cid < len(COCO_80_NAMES) else str(cid)
        dets.append({
            "label": lbl,
            "label_es": label_to_spanish(lbl),
            "class_id": cid,
            "category": classify_fn(lbl),
            "confidence": round(float(f_scores[idx]), 3),
            "bbox": unscaled_xyxy[idx],
        })
    dets.sort(key=lambda d: d["confidence"], reverse=True)
    return dets


def detect_yolo11_onnx(
    frame: np.ndarray,
    classify_fn,
    conf: float = 0.30,
    iou: float = 0.45,
) -> tuple[str, list[dict[str, Any]]] | None:
    """Run 80-class YOLO11n via ONNX Runtime (or OpenCV DNN fallback). Returns None if weights unavailable."""
    global _DNN_NET
    onnx_path = find_onnx_weights()
    if onnx_path is None:
        return None

    h, w = frame.shape[:2]
    blob, scale, pad_left, pad_top = _preprocess_letterbox(frame, imgsz=640)

    sess, in_name = _get_ort_session()
    if sess is not None:
        raw_out = sess.run(None, {in_name: blob})[0]
        dets = _decode_yolo_output(raw_out, w, h, scale, pad_left, pad_top, conf, iou, classify_fn)
        return "onnxruntime-yolo11n", dets

    # Secondary fallback: OpenCV DNN ONNX reader if onnxruntime wheel is absent
    try:
        with _ORT_LOCK:
            if _DNN_NET is None:
                _DNN_NET = cv2.dnn.readNetFromONNX(str(onnx_path))
            _DNN_NET.setInput(blob)
            raw_out = _DNN_NET.forward()
        dets = _decode_yolo_output(raw_out, w, h, scale, pad_left, pad_top, conf, iou, classify_fn)
        return "opencv-dnn-yolo11n", dets
    except Exception:
        return None


def _ascii_safe(text: str) -> str:
    """Map Spanish accents cleanly for OpenCV Hershey bitmap font rendering."""
    repl = str.maketrans("áéíóúÁÉÍÓÚñÑüÜ", "aeiouAEIOUnNuU")
    return (text or "").translate(repl)


def render_annotated_frame_b64(
    frame: np.ndarray,
    detections: list[dict[str, Any]],
    camera_id: str = "CAM-01",
    site: str = "general",
    detector: str = "onnxruntime-yolo11n",
    latency_ms: int = 0,
    max_width: int = 960,
    jpeg_quality: int = 82,
) -> str:
    """Draw color-coded YOLO11 bounding boxes, entity IDs, confidence %, and telemetry header as JPEG data URL."""
    if frame is None or frame.size == 0:
        return ""
    canvas = frame.copy()
    h, w = canvas.shape[:2]
    scale = 1.0
    if w > max_width:
        scale = float(max_width) / float(w)
        canvas = cv2.resize(canvas, (max_width, max(1, int(round(h * scale)))), interpolation=cv2.INTER_AREA)
        h, w = canvas.shape[:2]

    palette = {
        "person": (94, 197, 34),    # BGR emerald green
        "vehicle": (11, 158, 245),  # BGR amber gold
        "object": (246, 130, 59),   # BGR crisp blue
    }

    p_cnt = sum(1 for d in detections if d.get("category") == "person")
    v_cnt = sum(1 for d in detections if d.get("category") == "vehicle")
    o_cnt = sum(1 for d in detections if d.get("category") == "object")

    for det in detections:
        x1, y1, x2, y2 = [int(round(v * scale)) for v in det.get("bbox", [0, 0, 10, 10])]
        x1, y1 = max(0, min(w - 2, x1)), max(30, min(h - 2, y1))
        x2, y2 = max(x1 + 2, min(w - 1, x2)), max(y1 + 2, min(h - 1, y2))
        cat = det.get("category", "object")
        color = palette.get(cat, (246, 130, 59))
        if det.get("is_repeat"):
            color = (68, 68, 239)  # Red highlight for repeat visitor/vehicle

        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)
        lbl_es = _ascii_safe(det.get("label_es") or label_to_spanish(det.get("label", "")))
        conf_pct = int(round(float(det.get("confidence", 1.0)) * 100))
        eid = det.get("entity_id", "")
        col_tag = _ascii_safe(det.get("dominant_color", ""))
        rep_tag = f" x{det.get('visit_count')}" if det.get("is_repeat") else ""
        caption = f"{eid} {lbl_es} {conf_pct}% [{col_tag}]{rep_tag}".strip()

        (tw, th), _ = cv2.getTextSize(caption, cv2.FONT_HERSHEY_SIMPLEX, 0.46, 1)
        pill_y1 = max(28, y1 - th - 8)
        cv2.rectangle(canvas, (x1, pill_y1), (min(w - 1, x1 + tw + 10), y1), color, -1)
        cv2.putText(
            canvas, caption, (x1 + 5, y1 - 4),
            cv2.FONT_HERSHEY_SIMPLEX, 0.46, (15, 20, 25), 1, cv2.LINE_AA,
        )

    # Top HUD bar
    overlay = canvas.copy()
    cv2.rectangle(overlay, (0, 0), (w, 28), (15, 20, 28), -1)
    cv2.addWeighted(overlay, 0.82, canvas, 0.18, 0, canvas)
    hud = _ascii_safe(
        f"YOLO11 LIVE [{detector}] | {camera_id} ({site}) | Pers:{p_cnt} Veh:{v_cnt} Obj:{o_cnt} | {latency_ms}ms"
    )
    cv2.putText(canvas, hud, (8, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.46, (176, 235, 115), 1, cv2.LINE_AA)

    ok, enc = cv2.imencode(".jpg", canvas, [int(cv2.IMWRITE_JPEG_QUALITY), int(jpeg_quality)])
    if not ok:
        return ""
    b64 = base64.b64encode(enc.tobytes()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"
