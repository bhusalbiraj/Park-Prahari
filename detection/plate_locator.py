"""Stage 2: Number plate localisation inside a vehicle bounding box.

Preference order (never crashes; skips any failing step):
  1. Custom YOLO plate detector at `detection/models/plate.pt` (if present) OR
     pretrained ONNX license plate detector via `open-image-models` (`detector`).
     - Tries the lower part of the vehicle crop first, then the full vehicle crop,
       then the full frame as a second try.
  2. EasyOCR text-region finder (`text_region`) using `reader.detect()` inside
     the lower half of the vehicle box.
  3. Classical OpenCV contour fallback (`contour`): rectangular contours with
     plate-like aspect ratios (about 2:1 to 5:1).
  4. Manual box fallback (`manual`), including `lock plate` relative box reuse
     across frames of the same tracked vehicle.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

import cv2
import numpy as np

from detection.plate_detector import detect_plate_boxes

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PLATE_MODEL_PATH = PROJECT_ROOT / "detection" / "models" / "plate.pt"

_PLATE_MODEL = None
_PLATE_MODEL_TRIED = False


@dataclass
class PlateLocation:
    crop: np.ndarray
    bbox: tuple[int, int, int, int]  # (x1, y1, x2, y2) in frame coordinates
    confidence: float
    method: str  # 'detector' | 'model' | 'text_region' | 'contour' | 'manual'


def get_plate_model(model_path: Path | None = None):
    """Lazily load custom detection/models/plate.pt if present; otherwise return None."""
    global _PLATE_MODEL, _PLATE_MODEL_TRIED
    target = model_path or Path(os.getenv("PLATE_MODEL_PATH", str(DEFAULT_PLATE_MODEL_PATH)))
    if _PLATE_MODEL is not None:
        return _PLATE_MODEL
    if _PLATE_MODEL_TRIED and model_path is None:
        return None
    if model_path is None:
        _PLATE_MODEL_TRIED = True
    if not target.exists():
        return None
    try:
        from ultralytics import YOLO

        model = YOLO(str(target))
        if model_path is None:
            _PLATE_MODEL = model
        return model
    except Exception as exc:
        print(f"[PLATE] Failed to load custom plate model '{target}' ({exc}).")
        return None


def _safe_crop(
    frame: np.ndarray,
    bbox: tuple[int, int, int, int],
    pad: int = 4,
) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = bbox
    cx1 = max(0, int(x1) - pad)
    cy1 = max(0, int(y1) - pad)
    cx2 = min(w, int(x2) + pad)
    cy2 = min(h, int(y2) + pad)
    if cx2 <= cx1 or cy2 <= cy1:
        return np.empty((0, 0, 3), dtype=np.uint8), (0, 0, 0, 0)
    return frame[cy1:cy2, cx1:cx2].copy(), (cx1, cy1, cx2, cy2)


def _crop_vehicle_padded(
    frame: np.ndarray,
    vehicle_bbox: tuple[int, int, int, int],
    pad_ratio: float = 0.10,
) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Crop a vehicle bbox with proportional padding (default 10% on each side)."""
    h, w = frame.shape[:2]
    vx1, vy1, vx2, vy2 = [int(v) for v in vehicle_bbox]
    vw = max(1, vx2 - vx1)
    vh = max(1, vy2 - vy1)
    pad_x = max(8, int(round(vw * pad_ratio)))
    pad_y = max(8, int(round(vh * pad_ratio)))
    cx1 = max(0, vx1 - pad_x)
    cy1 = max(0, vy1 - pad_y)
    cx2 = min(w, vx2 + pad_x)
    cy2 = min(h, vy2 + pad_y)
    if cx2 <= cx1 or cy2 <= cy1:
        return np.empty((0, 0, 3), dtype=np.uint8), (0, 0, 0, 0)
    return frame[cy1:cy2, cx1:cx2].copy(), (cx1, cy1, cx2, cy2)


def _upscale_min_width_bgr(img: np.ndarray, min_width: int = 640) -> tuple[np.ndarray, float]:
    """Upscale a BGR crop so its width is at least `min_width` pixels. Returns `(img, scale)`."""
    if img is None or getattr(img, "size", 0) == 0:
        return img, 1.0
    h, w = img.shape[:2]
    if w >= min_width or w <= 0 or h <= 0:
        return img, 1.0
    scale = float(min_width) / float(w)
    new_w = max(min_width, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    return cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_CUBIC), scale


def _plate_pad_px(bbox: tuple[int, int, int, int], base_pad: int = 6) -> int:
    """Scale crop padding with plate size so tight detector boxes don't clip letters."""
    bw = max(1, bbox[2] - bbox[0])
    bh = max(1, bbox[3] - bbox[1])
    return max(base_pad, int(round(min(bw, bh) * 0.14)))


def _box_center_in_rect(
    inner: tuple[int, int, int, int],
    outer: tuple[int, int, int, int],
    margin: int = 20,
) -> bool:
    cx = (inner[0] + inner[2]) / 2.0
    cy = (inner[1] + inner[3]) / 2.0
    return (
        outer[0] - margin <= cx <= outer[2] + margin
        and outer[1] - margin <= cy <= outer[3] + margin
    )


def locate_plate_with_model(
    frame: np.ndarray,
    vehicle_bbox: tuple[int, int, int, int],
    conf: float = 0.25,
    pad: int = 6,
    model_path: Path | None = None,
) -> PlateLocation | None:
    """Optional custom YOLO plate detector (`detection/models/plate.pt`)."""
    model = get_plate_model(model_path=model_path)
    if model is None:
        return None
    veh_crop, (ox, oy, _, _) = _safe_crop(frame, vehicle_bbox, pad=6)
    if veh_crop.size == 0:
        return None
    try:
        results = model.predict(veh_crop, conf=conf, verbose=False)
    except Exception as exc:
        print(f"[PLATE] Custom YOLO plate prediction failed ({exc}).")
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
    frame_box = (ox + best_box[0], oy + best_box[1], ox + best_box[2], oy + best_box[3])
    plate_crop, padded_box = _safe_crop(frame, frame_box, pad=_plate_pad_px(frame_box, pad))
    if plate_crop.size == 0:
        return None
    return PlateLocation(crop=plate_crop, bbox=padded_box, confidence=round(best_conf, 4), method="model")


MIN_PLATE_ASPECT = 1.2
MAX_PLATE_ASPECT = 6.0
MIN_PLATE_WIDTH_PX = 20
MIN_PLATE_HEIGHT_PX = 10
LOWER_VEHICLE_TOP_FRAC = 0.30  # Lower 70% of the vehicle (y >= 30% from top)


def filter_and_rank_plate_candidates(
    candidates: list[tuple[tuple[int, int, int, int], float]],
    vehicle_bbox: tuple[int, int, int, int],
    min_aspect: float = MIN_PLATE_ASPECT,
    max_aspect: float = MAX_PLATE_ASPECT,
    min_width: int = MIN_PLATE_WIDTH_PX,
    min_height: int = MIN_PLATE_HEIGHT_PX,
    lower_top_frac: float = LOWER_VEHICLE_TOP_FRAC,
    max_center_offset: float = 0.45,
) -> list[tuple[float, tuple[int, int, int, int], float]]:
    """Filter plate boxes by geometry/position and rank by composite score.

    Returns sorted list of `(rank_score, bbox, detector_conf)` best-first.
    """
    vx1, vy1, vx2, vy2 = [float(v) for v in vehicle_bbox]
    vw = max(1.0, vx2 - vx1)
    vh = max(1.0, vy2 - vy1)
    v_area = vw * vh

    ranked: list[tuple[float, tuple[int, int, int, int], float]] = []
    for bbox, conf in candidates:
        x1, y1, x2, y2 = [int(v) for v in bbox]
        bw = x2 - x1
        bh = y2 - y1
        if bw < min_width or bh < min_height:
            continue
        aspect = bw / float(bh)
        if not (min_aspect <= aspect <= max_aspect):
            continue

        area = float(bw * bh)
        if area > v_area * 0.60:
            continue

        cx_rel = ((x1 + x2) / 2.0 - vx1) / vw
        cy_rel = ((y1 + y2) / 2.0 - vy1) / vh
        # Must sit in the lower 70% of the vehicle and reasonably near horizontal centre
        if cy_rel < lower_top_frac or cy_rel > 1.08:
            continue
        center_offset = abs(cx_rel - 0.5)
        if center_offset > max_center_offset:
            continue

        center_score = 1.0 - min(1.0, center_offset / max(1e-6, max_center_offset))
        # Reward plates around 50%–90% down the vehicle
        pos_y_score = 1.0 - min(1.0, abs(cy_rel - 0.72) / 0.45)
        # Accept both squarish bike plates (~1.6) and wide car plates (~3.5-4.5)
        if 1.4 <= aspect <= 4.8:
            aspect_score = 1.0
        else:
            aspect_score = 0.75
        size_score = min(1.0, (area / v_area) / 0.08)

        rank_score = (
            0.55 * float(conf)
            + 0.20 * center_score
            + 0.12 * pos_y_score
            + 0.08 * aspect_score
            + 0.05 * size_score
        )
        ranked.append((round(rank_score, 4), (x1, y1, x2, y2), float(conf)))

    ranked.sort(key=lambda item: item[0], reverse=True)
    return ranked


def locate_plate_with_onnx(
    frame: np.ndarray,
    vehicle_bbox: tuple[int, int, int, int],
    conf: float = 0.18,
    pad: int = 6,
    try_full_frame: bool = True,
    pad_ratio: float = 0.10,
    min_crop_width: int = 640,
) -> PlateLocation | None:
    """Primary ready-made detector: `open-image-models` pretrained ONNX plate detector.

    Pass 1: Crop tracked vehicle with 10% padding, upscale to >= 640px wide, run detector.
    Pass 2: Run detector on the full frame and collect plates inside/near the vehicle box.
    """
    if frame is None or getattr(frame, "size", 0) == 0:
        return None
    h, w = frame.shape[:2]
    vx1, vy1, vx2, vy2 = [int(v) for v in vehicle_bbox]
    vx1, vy1 = max(0, vx1), max(0, vy1)
    vx2, vy2 = min(w, vx2), min(h, vy2)
    if vx2 <= vx1 or vy2 <= vy1:
        return None

    raw_candidates: list[tuple[tuple[int, int, int, int], float]] = []

    # Pass 1: Vehicle crop with 10% padding, upscaled to >= 640px wide
    veh_crop, (vox, voy, _, _) = _crop_vehicle_padded(frame, (vx1, vy1, vx2, vy2), pad_ratio=pad_ratio)
    if veh_crop.size > 0 and veh_crop.shape[0] >= 16 and veh_crop.shape[1] >= 16:
        upscaled, scale = _upscale_min_width_bgr(veh_crop, min_width=min_crop_width)
        hits = detect_plate_boxes(upscaled, conf_thresh=conf, max_results=8)
        for b in hits:
            fx1 = vox + int(round(b.x1 / scale))
            fy1 = voy + int(round(b.y1 / scale))
            fx2 = vox + int(round(b.x2 / scale))
            fy2 = voy + int(round(b.y2 / scale))
            raw_candidates.append(((fx1, fy1, fx2, fy2), b.confidence))

    # Pass 2: Full frame second pass (catches plates clipped by tight vehicle box)
    if try_full_frame:
        hits = detect_plate_boxes(frame, conf_thresh=conf, max_results=10)
        for b in hits:
            fbox = (b.x1, b.y1, b.x2, b.y2)
            if _box_center_in_rect(fbox, (vx1, vy1, vx2, vy2), margin=max(24, int((vx2 - vx1) * 0.12))):
                raw_candidates.append((fbox, b.confidence))

    if not raw_candidates:
        return None

    ranked = filter_and_rank_plate_candidates(raw_candidates, (vx1, vy1, vx2, vy2))
    if not ranked:
        return None

    _rank_score, fbox, best_conf = ranked[0]
    pcrop, pbox = _safe_crop(frame, fbox, pad=_plate_pad_px(fbox, pad))
    if pcrop.size == 0:
        return None
    return PlateLocation(crop=pcrop, bbox=pbox, confidence=round(best_conf, 4), method="detector")


def locate_plate_with_text_regions(
    frame: np.ndarray,
    vehicle_bbox: tuple[int, int, int, int],
    reader=None,
    pad: int = 6,
) -> PlateLocation | None:
    """Fallback 2: use EasyOCR's CRAFT text-region detector inside lower half of vehicle."""
    if frame is None or getattr(frame, "size", 0) == 0:
        return None
    if reader is None:
        try:
            from detection.plate_ocr_engine import get_ocr_reader

            reader = get_ocr_reader(["en", "ne"])
        except Exception:
            reader = None
    if reader is None or not hasattr(reader, "detect"):
        return None

    h, w = frame.shape[:2]
    vx1, vy1, vx2, vy2 = [int(v) for v in vehicle_bbox]
    vx1, vy1 = max(0, vx1), max(0, vy1)
    vx2, vy2 = min(w, vx2), min(h, vy2)
    vh = max(1, vy2 - vy1)
    lower_box = (vx1, vy1 + int(vh * 0.40), vx2, vy2)
    roi, (ox, oy, _, _) = _safe_crop(frame, lower_box, pad=4)
    if roi.size == 0 or roi.shape[0] < 16 or roi.shape[1] < 24:
        return None

    try:
        horiz_list, _free_list = reader.detect(roi)
    except Exception as exc:
        print(f"[PLATE] EasyOCR text-region finder skipped ({exc}).")
        return None

    boxes = horiz_list[0] if horiz_list and len(horiz_list) > 0 else []
    if not boxes:
        return None

    roi_h, roi_w = roi.shape[:2]
    roi_area = float(roi_h * roi_w)
    scored: list[tuple[float, tuple[int, int, int, int]]] = []
    for box in boxes:
        try:
            x_min, x_max, y_min, y_max = [int(v) for v in box[:4]]
        except Exception:
            continue
        bw = max(1, x_max - x_min)
        bh = max(1, y_max - y_min)
        area = float(bw * bh)
        if area < max(120.0, roi_area * 0.008) or area > roi_area * 0.55:
            continue
        aspect = bw / float(bh)
        if not (1.0 <= aspect <= 6.5):
            continue
        cx_norm = (x_min + bw / 2.0) / max(1.0, roi_w)
        center_bonus = 1.0 - min(1.0, abs(cx_norm - 0.5) * 1.6)
        score = 0.5 * center_bonus + 0.5 * min(1.0, area / (roi_area * 0.14))
        scored.append((score, (ox + x_min, oy + y_min, ox + x_max, oy + y_max)))

    if not scored:
        return None
    scored.sort(key=lambda item: item[0], reverse=True)
    best_score, fbox = scored[0]
    pcrop, pbox = _safe_crop(frame, fbox, pad=_plate_pad_px(fbox, pad))
    if pcrop.size == 0:
        return None
    return PlateLocation(
        crop=pcrop,
        bbox=pbox,
        confidence=round(max(0.25, min(0.68, 0.25 + best_score * 0.42)), 4),
        method="text_region",
    )


def locate_plate_with_contours(
    frame: np.ndarray,
    vehicle_bbox: tuple[int, int, int, int],
    min_aspect: float = 1.9,
    max_aspect: float = 5.2,
    pad: int = 6,
) -> PlateLocation | None:
    """Fallback 3: classical OpenCV contour search in the lower half of the vehicle box."""
    h, w = frame.shape[:2]
    vx1, vy1, vx2, vy2 = [int(v) for v in vehicle_bbox]
    vx1, vy1 = max(0, vx1), max(0, vy1)
    vx2, vy2 = min(w, vx2), min(h, vy2)
    if vx2 <= vx1 or vy2 <= vy1:
        return None

    vh = vy2 - vy1
    vw = vx2 - vx1
    roi_y1 = vy1 + int(vh * 0.45)
    roi = frame[roi_y1:vy2, vx1:vx2]
    if roi.size == 0 or roi.shape[0] < 14 or roi.shape[1] < 24:
        return None

    roi_h, roi_w = roi.shape[:2]
    roi_area = float(roi_h * roi_w)

    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    blur = cv2.bilateralFilter(gray, 9, 50, 50)
    edges = cv2.Canny(blur, 50, 160)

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

        cx_norm = (x + cw / 2.0) / max(1.0, roi_w)
        center_score = 1.0 - min(1.0, abs(cx_norm - 0.5) * 1.8)
        aspect_score = 1.0 - min(1.0, abs(aspect - 3.0) / 2.5)
        area_frac = box_area / roi_area
        area_score = min(1.0, area_frac / 0.12) if area_frac <= 0.25 else max(0.2, 1.0 - (area_frac - 0.25) * 1.5)
        edge_density = float(np.count_nonzero(edges[y : y + ch, x : x + cw])) / max(1.0, box_area)
        edge_score = min(1.0, edge_density * 6.0)

        score = 0.30 * aspect_score + 0.25 * rect_fill + 0.20 * center_score + 0.15 * area_score + 0.10 * edge_score
        candidates.append((score, (vx1 + x, roi_y1 + y, vx1 + x + cw, roi_y1 + y + ch)))

    if not candidates:
        px1 = vx1 + int(vw * 0.18)
        px2 = vx2 - int(vw * 0.18)
        py1 = vy1 + int(vh * 0.60)
        py2 = vy2 - int(vh * 0.05)
        if py2 <= py1 or px2 <= px1:
            return None
        fallback_crop, fallback_box = _safe_crop(frame, (px1, py1, px2, py2), pad=pad)
        if fallback_crop.size == 0:
            return None
        return PlateLocation(crop=fallback_crop, bbox=fallback_box, confidence=0.15, method="contour")

    candidates.sort(key=lambda item: item[0], reverse=True)
    best_score, best_bbox = candidates[0]
    plate_crop, padded_box = _safe_crop(frame, best_bbox, pad=pad)
    if plate_crop.size == 0:
        return None
    honest_conf = round(max(0.25, min(0.72, 0.20 + best_score * 0.55)), 4)
    return PlateLocation(crop=plate_crop, bbox=padded_box, confidence=honest_conf, method="contour")


def locate_plate_manual(
    frame: np.ndarray,
    box: tuple[float, float, float, float],
    normalized: bool = False,
    pad: int = 4,
) -> PlateLocation | None:
    """Fallback 4: crop a user-drawn box from the UI."""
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
    return PlateLocation(crop=crop, bbox=padded_box, confidence=1.0, method="manual")


def relative_box_from_vehicle(
    plate_box_norm: tuple[float, float, float, float],
    vehicle_bbox_px: tuple[int, int, int, int],
    frame_w: int,
    frame_h: int,
) -> tuple[float, float, float, float]:
    """Convert a normalized manual plate box into coordinates relative to the vehicle bbox."""
    px1, py1, px2, py2 = [
        plate_box_norm[0] * frame_w,
        plate_box_norm[1] * frame_h,
        plate_box_norm[2] * frame_w,
        plate_box_norm[3] * frame_h,
    ]
    vx1, vy1, vx2, vy2 = vehicle_bbox_px
    vw = max(1.0, float(vx2 - vx1))
    vh = max(1.0, float(vy2 - vy1))
    return (
        max(-0.1, min(1.1, (px1 - vx1) / vw)),
        max(-0.1, min(1.1, (py1 - vy1) / vh)),
        max(-0.1, min(1.1, (px2 - vx1) / vw)),
        max(-0.1, min(1.1, (py2 - vy1) / vh)),
    )


def locate_plate_locked(
    frame: np.ndarray,
    vehicle_bbox: tuple[int, int, int, int],
    rel_box: tuple[float, float, float, float],
    pad: int = 4,
) -> PlateLocation | None:
    """Reuse a user-locked relative plate box on any new frame of the same tracked vehicle."""
    vx1, vy1, vx2, vy2 = vehicle_bbox
    vw = max(1.0, float(vx2 - vx1))
    vh = max(1.0, float(vy2 - vy1))
    px1 = int(round(vx1 + rel_box[0] * vw))
    py1 = int(round(vy1 + rel_box[1] * vh))
    px2 = int(round(vx1 + rel_box[2] * vw))
    py2 = int(round(vy1 + rel_box[3] * vh))
    crop, pbox = _safe_crop(frame, (px1, py1, px2, py2), pad=pad)
    if crop.size == 0 or crop.shape[0] < 6 or crop.shape[1] < 10:
        return None
    return PlateLocation(crop=crop, bbox=pbox, confidence=1.0, method="manual")


def locate_plate(
    frame: np.ndarray,
    vehicle_bbox: tuple[int, int, int, int],
    model_path: Path | None = None,
    reader=None,
    pad: int = 6,
    use_onnx_detector: bool = True,
    use_text_region: bool = True,
) -> PlateLocation | None:
    """Locate a plate: custom plate.pt -> open-image-models ONNX -> EasyOCR text regions -> contours."""
    try:
        found = locate_plate_with_model(frame, vehicle_bbox, pad=pad, model_path=model_path)
        if found is not None:
            return found
    except Exception as exc:
        print(f"[PLATE] Custom model step skipped ({exc}).")

    if use_onnx_detector:
        try:
            found = locate_plate_with_onnx(frame, vehicle_bbox, pad=pad, try_full_frame=True)
            if found is not None:
                return found
        except Exception as exc:
            print(f"[PLATE] ONNX detector step skipped ({exc}).")

    if use_text_region:
        try:
            found = locate_plate_with_text_regions(frame, vehicle_bbox, reader=reader, pad=pad)
            if found is not None:
                return found
        except Exception as exc:
            print(f"[PLATE] Text-region finder step skipped ({exc}).")

    try:
        return locate_plate_with_contours(frame, vehicle_bbox, pad=pad)
    except Exception as exc:
        print(f"[PLATE] Contour fallback step skipped ({exc}).")
        return None
