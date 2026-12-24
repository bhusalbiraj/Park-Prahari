"""Stage 2: Number plate localisation inside a vehicle bounding box.

Preference order:
  a) Custom YOLO plate detector at `detection/models/plate.pt`.
     If missing, logs clear instructions on how to train or add one and falls back to (b).
  b) Classical OpenCV contour fallback: searches the lower half of the vehicle box
     for rectangular contours with plate-like aspect ratios (about 2:1 to 5:1).
  c) Manual box fallback: crops a user-drawn box from the UI.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PLATE_MODEL_PATH = PROJECT_ROOT / "detection" / "models" / "plate.pt"

_PLATE_MODEL = None
_PLATE_MODEL_TRIED = False
_MISSING_MSG_SHOWN = False


@dataclass
class PlateLocation:
    crop: np.ndarray
    bbox: tuple[int, int, int, int]  # (x1, y1, x2, y2) in frame coordinates
    confidence: float
    method: str  # 'model' | 'contour' | 'manual'


def _print_missing_model_instructions(model_path: Path) -> None:
    global _MISSING_MSG_SHOWN
    if _MISSING_MSG_SHOWN:
        return
    _MISSING_MSG_SHOWN = True
    print(
        "\n[PLATE] No custom plate detector found at "
        f"{model_path}\n"
        "[PLATE] Falling back to OpenCV contour plate finder (lower accuracy).\n"
        "[PLATE] To add a plate detector:\n"
        "  1. Collect 100-200 Nepali plate photos (bikes, scooters, cars).\n"
        "  2. Label one class 'plate' in Roboflow or Label Studio (YOLO format).\n"
        "  3. Train a small YOLO nano model on free Google Colab (see docs/TRAIN_PLATE_MODEL.md).\n"
        "  4. Save the trained weights as detection/models/plate.pt (gitignored).\n"
        "  You can also check helper script: detection/train_plate.py\n"
    )


def get_plate_model(model_path: Path | None = None):
    """Lazily load detection/models/plate.pt if present; otherwise return None."""
    global _PLATE_MODEL, _PLATE_MODEL_TRIED
    target = model_path or Path(os.getenv("PLATE_MODEL_PATH", str(DEFAULT_PLATE_MODEL_PATH)))
    if _PLATE_MODEL is not None:
        return _PLATE_MODEL
    if _PLATE_MODEL_TRIED and model_path is None:
        return None

    if model_path is None:
        _PLATE_MODEL_TRIED = True

    if not target.exists():
        _print_missing_model_instructions(target)
        return None

    try:
        from ultralytics import YOLO

        model = YOLO(str(target))
        if model_path is None:
            _PLATE_MODEL = model
        return model
    except Exception as exc:
        print(f"[PLATE] Failed to load plate model '{target}' ({exc}). Falling back to contours.")
        return None


def _safe_crop(frame: np.ndarray, bbox: tuple[int, int, int, int], pad: int = 4) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = bbox
    cx1 = max(0, int(x1) - pad)
    cy1 = max(0, int(y1) - pad)
    cx2 = min(w, int(x2) + pad)
    cy2 = min(h, int(y2) + pad)
    if cx2 <= cx1 or cy2 <= cy1:
        return np.empty((0, 0, 3), dtype=np.uint8), (0, 0, 0, 0)
    return frame[cy1:cy2, cx1:cx2].copy(), (cx1, cy1, cx2, cy2)


def locate_plate_with_model(
    frame: np.ndarray,
    vehicle_bbox: tuple[int, int, int, int],
    conf: float = 0.25,
    pad: int = 6,
    model_path: Path | None = None,
) -> PlateLocation | None:
    """Method (a): run YOLO plate detector inside the vehicle bounding box."""
    model = get_plate_model(model_path=model_path)
    if model is None:
        return None

    vx1, vy1, vx2, vy2 = vehicle_bbox
    veh_crop, (ox, oy, _, _) = _safe_crop(frame, vehicle_bbox, pad=6)
    if veh_crop.size == 0:
        return None

    try:
        results = model.predict(veh_crop, conf=conf, verbose=False)
    except Exception as exc:
        print(f"[PLATE] YOLO plate prediction failed ({exc}). Falling back to contours.")
        return None

    if not results or results[0].boxes is None or len(results[0].boxes) == 0:
        return None

    best_box = None
    best_conf = -1.0
    for box in results[0].boxes:
        c = float(box.conf[0].item())
        if c > best_conf:
            best_conf = c
            best_box = [int(v) for v in box.xyxy[0].tolist()]

    if best_box is None:
        return None

    px1, py1, px2, py2 = best_box
    frame_box = (ox + px1, oy + py1, ox + px2, oy + py2)
    plate_crop, padded_box = _safe_crop(frame, frame_box, pad=pad)
    if plate_crop.size == 0:
        return None

    return PlateLocation(
        crop=plate_crop,
        bbox=padded_box,
        confidence=round(best_conf, 4),
        method="model",
    )


def locate_plate_with_contours(
    frame: np.ndarray,
    vehicle_bbox: tuple[int, int, int, int],
    min_aspect: float = 1.9,
    max_aspect: float = 5.2,
    pad: int = 6,
) -> PlateLocation | None:
    """Method (b): classical OpenCV fallback searching the lower half of the vehicle box."""
    h, w = frame.shape[:2]
    vx1, vy1, vx2, vy2 = [int(v) for v in vehicle_bbox]
    vx1, vy1 = max(0, vx1), max(0, vy1)
    vx2, vy2 = min(w, vx2), min(h, vy2)
    if vx2 <= vx1 or vy2 <= vy1:
        return None

    vh = vy2 - vy1
    vw = vx2 - vx1
    # Focus on the lower half (y from 45% to 100%) where vehicle plates sit
    roi_y1 = vy1 + int(vh * 0.45)
    roi = frame[roi_y1:vy2, vx1:vx2]
    if roi.size == 0 or roi.shape[0] < 14 or roi.shape[1] < 24:
        return None

    roi_h, roi_w = roi.shape[:2]
    roi_area = float(roi_h * roi_w)

    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    blur = cv2.bilateralFilter(gray, 9, 50, 50)
    edges = cv2.Canny(blur, 50, 160)

    # Morphological closing connects character edges into a rectangular plate blob
    rect_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (13, 3))
    closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, rect_kernel, iterations=2)
    small_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    closed = cv2.dilate(closed, small_kernel, iterations=1)

    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    candidates: list[tuple[float, tuple[int, int, int, int]]] = []
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < max(120.0, roi_area * 0.008):
            continue
        x, y, cw, ch = cv2.boundingRect(cnt)
        if ch <= 0 or cw <= 0:
            continue
        aspect = cw / float(ch)
        if not (min_aspect <= aspect <= max_aspect):
            continue
        box_area = float(cw * ch)
        if box_area > roi_area * 0.65:
            continue

        rect_fill = area / max(1.0, box_area)
        if rect_fill < 0.35:
            continue

        # Score: favour aspect ~2.8-3.6 (standard plate shape), decent fill, moderate size, lower-middle x
        cx_norm = (x + cw / 2.0) / max(1.0, roi_w)
        center_score = 1.0 - min(1.0, abs(cx_norm - 0.5) * 1.8)
        aspect_score = 1.0 - min(1.0, abs(aspect - 3.0) / 2.5)
        area_frac = box_area / roi_area
        area_score = min(1.0, area_frac / 0.12) if area_frac <= 0.25 else max(0.2, 1.0 - (area_frac - 0.25) * 1.5)
        # Mild edge density bonus inside candidate
        edge_density = float(np.count_nonzero(edges[y : y + ch, x : x + cw])) / max(1.0, box_area)
        edge_score = min(1.0, edge_density * 6.0)

        score = 0.30 * aspect_score + 0.25 * rect_fill + 0.20 * center_score + 0.15 * area_score + 0.10 * edge_score
        candidates.append((score, (vx1 + x, roi_y1 + y, vx1 + x + cw, roi_y1 + y + ch)))

    if not candidates:
        # Honest fallback box inside lower-middle vehicle region with low confidence
        px1 = vx1 + int(vw * 0.18)
        px2 = vx2 - int(vw * 0.18)
        py1 = vy1 + int(vh * 0.60)
        py2 = vy2 - int(vh * 0.05)
        if py2 <= py1 or px2 <= px1:
            return None
        fallback_crop, fallback_box = _safe_crop(frame, (px1, py1, px2, py2), pad=pad)
        if fallback_crop.size == 0:
            return None
        return PlateLocation(
            crop=fallback_crop,
            bbox=fallback_box,
            confidence=0.15,
            method="contour",
        )

    candidates.sort(key=lambda item: item[0], reverse=True)
    best_score, best_bbox = candidates[0]
    plate_crop, padded_box = _safe_crop(frame, best_bbox, pad=pad)
    if plate_crop.size == 0:
        return None

    # Map heuristic score into an honest 0.25..0.72 range (contours are less certain than a trained model)
    honest_conf = round(max(0.25, min(0.72, 0.20 + best_score * 0.55)), 4)
    return PlateLocation(
        crop=plate_crop,
        bbox=padded_box,
        confidence=honest_conf,
        method="contour",
    )


def locate_plate_manual(
    frame: np.ndarray,
    box: tuple[float, float, float, float],
    normalized: bool = False,
    pad: int = 4,
) -> PlateLocation | None:
    """Method (c): crop a user-drawn box from the UI."""
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = box
    if normalized:
        x1, x2 = x1 * w, x2 * w
        y1, y2 = y1 * h, y2 * h
    lx1, rx2 = sorted([int(round(x1)), int(round(x2))])
    ty1, by2 = sorted([int(round(y1)), int(round(y2))])
    crop, padded_box = _safe_crop(frame, (lx1, ty1, rx2, by2), pad=pad)
    if crop.size == 0 or crop.shape[0] < 6 or crop.shape[1] < 10:
        return None
    return PlateLocation(
        crop=crop,
        bbox=padded_box,
        confidence=1.0,
        method="manual",
    )


def locate_plate(
    frame: np.ndarray,
    vehicle_bbox: tuple[int, int, int, int],
    model_path: Path | None = None,
    pad: int = 6,
) -> PlateLocation | None:
    """Locate a plate inside a vehicle box: try YOLO plate.pt first, then OpenCV contours."""
    found = locate_plate_with_model(frame, vehicle_bbox, pad=pad, model_path=model_path)
    if found is not None:
        return found
    return locate_plate_with_contours(frame, vehicle_bbox, pad=pad)
