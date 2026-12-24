"""Dual-script (English + Nepali Devanagari) license plate detection & OCR.

Why two EasyOCR readers?
- EasyOCR's `['en']` model (`english_g2.pth`) is razor-sharp on Latin/embossed
  plates (e.g. `Ba 1 Pa 2345`, `KMI 77EV`).
- EasyOCR's `['ne', 'en']` model (`devanagari.pth`) can read Devanagari plates
  (e.g. `बा १ प २३४५`), but often mangles English plates into mixed-script
  characters (e.g. `KII T७EV`).

This module locates rectangular plate regions with OpenCV, preprocesses crops,
runs BOTH readers when available, scores script consistency and plate structure,
and returns the cleanest English or Devanagari plate reading.
"""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import re
import sys

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
UPLOADS_DIR = PROJECT_ROOT / "uploads"

from backend.services.nepal import normalise_plate

# Cached lazy singletons so EasyOCR loads each model only once per process
_EN_READER = None
_NE_READER = None
_EN_LOAD_ERROR: str | None = None
_NE_LOAD_ERROR: str | None = None
_OCR_LANGS_LOADED: list[str] = []

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_MIXED_TOKEN_RE = re.compile(r"(?:[A-Za-z][\u0900-\u097F]|[\u0900-\u097F][A-Za-z])")
_NEPAL_PLATE_RE = re.compile(
    r"^(?:SUDURPASCHIM|BAGMATI|GANDAKI|LUMBINI|KARNALI|PRADESH|MADHESH|KOSHI|PR|BA|KO|LU|ME|DHA|BHE|RA|SE|NA|JA|GA)"
    r"[0-9]{1,6}(?:CHA|KHA|JHA|DHA|BHE|PA|KA|GA|JA|NA|SA|MA|YA|RA|WA|HA)[0-9]{1,5}$"
)
_GENERAL_PLATE_RE = re.compile(r"^[A-Z0-9]{5,12}$")


def clean_plate_text(raw: str) -> str:
    """Normalise Nepali Devanagari or Latin embossed plate text for matching."""
    return normalise_plate(raw)


def detect_script(raw: str) -> str:
    """Classify OCR text as 'ne', 'en', or 'mixed'."""
    has_dev = bool(_DEVANAGARI_RE.search(raw or ""))
    has_lat = bool(_LATIN_RE.search(raw or ""))
    if has_dev and has_lat:
        return "mixed"
    if has_dev:
        return "ne"
    if has_lat:
        return "en"
    return "en"


def _load_reader(langs: list[str]):
    if os.getenv("DISABLE_OCR", "0") == "1":
        return None, "OCR disabled via DISABLE_OCR=1"
    try:
        import easyocr
    except ImportError:
        return None, "easyocr is not installed. Run `pip install easyocr` or use manual plate entry."
    try:
        return easyocr.Reader(langs, gpu=False, verbose=False), None
    except Exception as exc:
        msg = f"EasyOCR failed to load {langs} ({exc})."
        print(f"[OCR] {msg}")
        return None, msg


def get_en_reader():
    """Return cached EasyOCR English reader (`['en']`), or None if unavailable."""
    global _EN_READER, _EN_LOAD_ERROR, _OCR_LANGS_LOADED
    if _EN_READER is not None:
        return _EN_READER
    if _EN_LOAD_ERROR is not None:
        return None
    _EN_READER, _EN_LOAD_ERROR = _load_reader(["en"])
    if _EN_READER is not None and "en" not in _OCR_LANGS_LOADED:
        _OCR_LANGS_LOADED.append("en")
    return _EN_READER


def get_ne_reader():
    """Return cached EasyOCR Nepali/Devanagari reader (`['ne', 'en']`), or None."""
    global _NE_READER, _NE_LOAD_ERROR, _OCR_LANGS_LOADED
    if _NE_READER is not None:
        return _NE_READER
    if _NE_LOAD_ERROR is not None:
        return None
    _NE_READER, _NE_LOAD_ERROR = _load_reader(["ne", "en"])
    if _NE_READER is not None and "ne" not in _OCR_LANGS_LOADED:
        _OCR_LANGS_LOADED.append("ne")
    return _NE_READER


def get_ocr_reader():
    """Backwards-compatible helper returning the primary available reader."""
    return get_ne_reader() or get_en_reader()


def preprocess_plate_crop(crop: np.ndarray, enhance_contrast: bool = True) -> np.ndarray:
    """Preprocess plate crop: grayscale, upscale, and boost contrast before OCR."""
    if crop.ndim == 3:
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    else:
        gray = crop.copy()

    h, w = gray.shape[:2]
    target_w = 420.0
    if w < target_w:
        scale = min(4.0, target_w / max(1, w))
        gray = cv2.resize(
            gray,
            (int(w * scale), int(h * scale)),
            interpolation=cv2.INTER_CUBIC,
        )

    if not enhance_contrast:
        return gray

    denoised = cv2.bilateralFilter(gray, 7, 45, 45)
    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
    return clahe.apply(denoised)


def _upscale_color(crop: np.ndarray, target_w: float = 420.0) -> np.ndarray:
    h, w = crop.shape[:2]
    if w < target_w:
        scale = min(4.0, target_w / max(1, w))
        return cv2.resize(
            crop,
            (int(w * scale), int(h * scale)),
            interpolation=cv2.INTER_CUBIC,
        )
    return crop


def _expand_box(
    x1: int, y1: int, x2: int, y2: int, w: int, h: int, pad_x: float = 0.08, pad_y: float = 0.16
) -> tuple[int, int, int, int]:
    bw = max(1, x2 - x1)
    bh = max(1, y2 - y1)
    return (
        max(0, int(x1 - bw * pad_x)),
        max(0, int(y1 - bh * pad_y)),
        min(w, int(x2 + bw * pad_x)),
        min(h, int(y2 + bh * pad_y)),
    )


def _iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    ua = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - inter
    return inter / max(1, ua)


def locate_plate_candidates(vehicle_crop: np.ndarray, max_boxes: int = 3) -> list[tuple[np.ndarray, tuple[int, int, int, int], str]]:
    """Find candidate rectangular plate crops inside a vehicle image.

    Returns a list of `(crop_img, bbox_in_vehicle, source_label)` ordered from
    tightest plate-like rectangle to generous fallback vehicle band.
    """
    if vehicle_crop is None or vehicle_crop.size == 0:
        return []

    vh, vw = vehicle_crop.shape[:2]
    # Generous region where car & Nepali bike/scooter plates live (NEVER clip top half at 0.55!)
    ry1 = int(vh * 0.28)
    ry2 = int(vh * 0.94)
    rx1 = int(vw * 0.04)
    rx2 = int(vw * 0.96)
    roi = vehicle_crop[ry1:ry2, rx1:rx2]
    if roi.size == 0:
        return [(vehicle_crop.copy(), (0, 0, vw, vh), "full")]

    rh, rw = roi.shape[:2]
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if roi.ndim == 3 else roi
    # Gentle upscale if tiny so morphological kernels behave consistently
    work_scale = 1.0
    if rw < 320:
        work_scale = min(2.5, 320.0 / max(1, rw))
        gray_w = cv2.resize(gray, (int(rw * work_scale), int(rh * work_scale)), interpolation=cv2.INTER_CUBIC)
    else:
        gray_w = gray
    wh, ww = gray_w.shape[:2]

    scored_boxes: list[tuple[float, tuple[int, int, int, int]]] = []

    # Method 1: vertical edge density (blackhat + Sobel X) -> great for dark text on bright plates
    rect_k = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 5))
    blackhat = cv2.morphologyEx(gray_w, cv2.MORPH_BLACKHAT, rect_k)
    grad_x = cv2.Sobel(blackhat, cv2.CV_32F, 1, 0, ksize=3)
    grad_x = np.absolute(grad_x)
    gx_max = float(np.max(grad_x)) if grad_x.size else 0.0
    if gx_max > 0:
        grad_x = np.uint8(255 * grad_x / gx_max)
        blur = cv2.GaussianBlur(grad_x, (5, 5), 0)
        close_k = cv2.getStructuringElement(cv2.MORPH_RECT, (17, 5))
        closed = cv2.morphologyEx(blur, cv2.MORPH_CLOSE, close_k)
        _, thresh = cv2.threshold(closed, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        thresh = cv2.dilate(thresh, None, iterations=1)
        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in contours:
            x, y, bw, bh = cv2.boundingRect(cnt)
            if bh < 10 or bw < 32 or bw > ww * 0.85 or bh > wh * 0.55:
                continue
            aspect = bw / max(1.0, bh)
            if 1.25 <= aspect <= 6.2:
                area_frac = (bw * bh) / max(1.0, ww * wh)
                if area_frac < 0.008 or area_frac > 0.35:
                    continue
                # Prefer centered, crisp rectangular boxes
                cx_dist = abs((x + bw / 2.0) / ww - 0.5)
                score = (1.0 - cx_dist) + min(1.0, area_frac * 18.0)
                if 2.2 <= aspect <= 5.2:
                    score += 0.35
                # Map back into vehicle coordinates
                ox1 = rx1 + int(x / work_scale)
                oy1 = ry1 + int(y / work_scale)
                ox2 = rx1 + int((x + bw) / work_scale)
                oy2 = ry1 + int((y + bh) / work_scale)
                scored_boxes.append((score, _expand_box(ox1, oy1, ox2, oy2, vw, vh)))

    # Method 2: bright / high-contrast rectangular regions (white & yellow plates)
    blurred = cv2.bilateralFilter(gray_w, 7, 40, 40)
    edges = cv2.Canny(blurred, 60, 180)
    edges = cv2.dilate(edges, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)), iterations=1)
    contours2, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    for cnt in contours2:
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.03 * peri, True)
        if len(approx) < 4 or len(approx) > 6:
            continue
        x, y, bw, bh = cv2.boundingRect(approx)
        if bh < 12 or bw < 36 or bw > ww * 0.85 or bh > wh * 0.45:
            continue
        aspect = bw / max(1.0, bh)
        if 1.3 <= aspect <= 5.8:
            area_frac = (bw * bh) / max(1.0, ww * wh)
            if area_frac < 0.008 or area_frac > 0.25:
                continue
            roi_patch = gray_w[y : y + bh, x : x + bw]
            mean_bright = float(np.mean(roi_patch)) if roi_patch.size else 0.0
            std_contrast = float(np.std(roi_patch)) if roi_patch.size else 0.0
            cx_dist = abs((x + bw / 2.0) / ww - 0.5)
            score = (1.0 - cx_dist) + (std_contrast / 80.0) + (0.25 if mean_bright > 120 else 0.0)
            if 2.0 <= aspect <= 5.0:
                score += 0.4
            ox1 = rx1 + int(x / work_scale)
            oy1 = ry1 + int(y / work_scale)
            ox2 = rx1 + int((x + bw) / work_scale)
            oy2 = ry1 + int((y + bh) / work_scale)
            scored_boxes.append((score, _expand_box(ox1, oy1, ox2, oy2, vw, vh)))

    # Deduplicate overlapping boxes, keep top candidates
    scored_boxes.sort(key=lambda item: item[0], reverse=True)
    results: list[tuple[np.ndarray, tuple[int, int, int, int], str]] = []
    chosen_boxes: list[tuple[int, int, int, int]] = []
    for _, box in scored_boxes:
        if any(_iou(box, prev) > 0.45 for prev in chosen_boxes):
            continue
        x1, y1, x2, y2 = box
        patch = vehicle_crop[y1:y2, x1:x2]
        if patch.size == 0:
            continue
        chosen_boxes.append(box)
        results.append((patch.copy(), box, "localized"))
        if len(results) >= max_boxes:
            break

    # Always add the generous uncropped middle-lower vehicle band as a fallback
    fb_box = (int(vw * 0.06), int(vh * 0.34), int(vw * 0.94), int(vh * 0.88))
    fx1, fy1, fx2, fy2 = fb_box
    fb_patch = vehicle_crop[fy1:fy2, fx1:fx2]
    if fb_patch.size > 0:
        results.append((fb_patch.copy(), fb_box, "body_band"))

    return results


def _score_candidate(raw_text: str, conf: float, reader_tag: str) -> tuple[float, str, str]:
    """Return `(score, normalised, script)` without ever fabricating a plate."""
    cleaned = normalise_plate(raw_text)
    script = detect_script(raw_text)
    alnum_len = len(cleaned)
    has_digit = any(ch.isdigit() for ch in cleaned)
    has_letter = any(ch.isalpha() for ch in cleaned)

    if alnum_len < 4 or not has_digit:
        return -1.0, cleaned, script

    score = float(conf)
    # Strong bonus for valid plate length and letters+digits combo
    if has_letter and has_digit:
        score += 0.14
    if 5 <= alnum_len <= 12:
        score += 0.10
    elif alnum_len > 16:
        score -= 0.25

    # Reward exact Nepali plate pattern (e.g. BA1PA2345, BAGMATI218PA3341)
    if _NEPAL_PLATE_RE.match(cleaned):
        score += 0.28
    elif _GENERAL_PLATE_RE.match(cleaned) and has_letter and has_digit:
        score += 0.10

    # Penalize garbled mixed-script tokens (e.g. `KII T७EV` from devanagari model on English plate)
    if _MIXED_TOKEN_RE.search(raw_text):
        score -= 0.35
    elif script == "mixed":
        score -= 0.10

    # Pure Devanagari read by the Nepali reader is legitimate!
    if script == "ne" and reader_tag == "ne+en":
        score += 0.16
    # Pure Latin read by the dedicated English reader is cleaner than Devanagari model guesses
    if script == "en" and reader_tag == "en":
        score += 0.12

    # Tiny penalty for leftover weird symbol clutter in raw text
    weird = sum(1 for ch in raw_text if not (ch.isalnum() or ch in " -." or "\u0900" <= ch <= "\u097F"))
    if weird > 2:
        score -= min(0.2, weird * 0.04)

    return score, cleaned, script


def _run_reader_on_image(reader, reader_tag: str, img: np.ndarray, crop_for_display: np.ndarray) -> list[dict]:
    if reader is None or img is None or img.size == 0:
        return []
    try:
        raw_hits = reader.readtext(
            img,
            detail=1,
            paragraph=False,
            text_threshold=0.5,
            low_text=0.3,
        )
    except Exception as exc:
        print(f"[OCR:{reader_tag}] read failed: {exc}")
        return []

    if not raw_hits:
        return []

    # Sort top-to-bottom, left-to-right so 2-line Nepali plates merge in reading order
    def _sort_key(item):
        bbox = item[0]
        ys = [pt[1] for pt in bbox]
        xs = [pt[0] for pt in bbox]
        return (round(min(ys) / 18.0), min(xs))

    hits = sorted(raw_hits, key=_sort_key)
    out: list[dict] = []
    good_parts: list[tuple[str, float]] = []

    for _, text, conf in hits:
        t = (text or "").strip()
        c = float(conf or 0.0)
        if not t:
            continue
        if c >= 0.16:
            good_parts.append((t, c))
        score, norm, script = _score_candidate(t, c, reader_tag)
        if score > 0:
            out.append(
                {
                    "plate": norm,
                    "raw_text": t,
                    "script": script,
                    "confidence": round(c, 3),
                    "score": round(score, 3),
                    "reader": reader_tag,
                    "crop": crop_for_display,
                }
            )

    # Also test joining multi-line hits (essential for 2-line Nepali bike/scooter plates like `बा १ प` + `२३४५`)
    if len(good_parts) >= 2:
        joined_text = " ".join(p[0] for p in good_parts)
        avg_conf = sum(p[1] for p in good_parts) / len(good_parts)
        score, norm, script = _score_candidate(joined_text, avg_conf, reader_tag)
        if score > 0:
            out.append(
                {
                    "plate": norm,
                    "raw_text": joined_text,
                    "script": script,
                    "confidence": round(avg_conf, 3),
                    "score": round(score + 0.06, 3),
                    "reader": reader_tag,
                    "crop": crop_for_display,
                }
            )

    return out


def read_plate_detailed(
    crop: np.ndarray,
    candidate_crops: list[tuple[np.ndarray, tuple[int, int, int, int], str]] | None = None,
) -> dict:
    """Run dual-script (English + Nepali Devanagari) OCR on plate candidate crops.

    Returns dict with:
      plate, raw_text, script, confidence, method, reader, crop, candidates
    """
    en_reader = get_en_reader()
    ne_reader = get_ne_reader()
    if en_reader is None and ne_reader is None:
        return {
            "plate": "",
            "raw_text": "",
            "script": "",
            "confidence": 0.0,
            "method": "manual_needed",
            "reader": "",
            "crop": crop,
            "candidates": [],
        }

    if candidate_crops is None:
        candidate_crops = [(crop, (0, 0, crop.shape[1], crop.shape[0]), "direct")] if crop is not None and crop.size > 0 else []

    all_cands: list[dict] = []
    for c_img, _, source_tag in candidate_crops:
        if c_img is None or c_img.size == 0:
            continue
        color_up = _upscale_color(c_img, target_w=420.0)
        # First pass: clean upscaled image with both English and Nepali readers
        all_cands.extend(_run_reader_on_image(en_reader, "en", color_up, c_img))
        all_cands.extend(_run_reader_on_image(ne_reader, "ne+en", color_up, c_img))

        # Second pass: contrast-enhanced grayscale if no confident reading yet
        best_so_far = max((c["score"] for c in all_cands), default=-1.0)
        if best_so_far < 0.72:
            enhanced = preprocess_plate_crop(c_img, enhance_contrast=True)
            all_cands.extend(_run_reader_on_image(en_reader, "en", enhanced, c_img))
            all_cands.extend(_run_reader_on_image(ne_reader, "ne+en", enhanced, c_img))

        # Early exit when we already got a crisp high-confidence plate from a localized box
        best_so_far = max((c["score"] for c in all_cands), default=-1.0)
        if source_tag == "localized" and best_so_far >= 0.88:
            break

    if not all_cands:
        return {
            "plate": "",
            "raw_text": "",
            "script": "",
            "confidence": 0.0,
            "method": "manual_needed",
            "reader": "",
            "crop": candidate_crops[0][0] if candidate_crops else crop,
            "candidates": [],
        }

    # Deduplicate by normalised plate: prefer clean single-script display text over mixed-script
    # when both resolve to the exact same plate key (e.g. 'KMI 77EV' over 'KMI 7७EV').
    by_plate: dict[str, dict] = {}
    for c in all_cands:
        key = c["plate"]
        if key not in by_plate:
            by_plate[key] = c
            continue
        prev = by_plate[key]
        prev_mixed = prev["script"] == "mixed"
        curr_mixed = c["script"] == "mixed"
        if prev_mixed and not curr_mixed:
            c_copy = dict(c)
            c_copy["confidence"] = max(c["confidence"], prev["confidence"])
            c_copy["score"] = max(c["score"], prev["score"])
            by_plate[key] = c_copy
        elif not prev_mixed and curr_mixed:
            continue
        elif c["score"] > prev["score"]:
            by_plate[key] = c

    ranked = sorted(by_plate.values(), key=lambda x: x["score"], reverse=True)
    best = ranked[0]
    public_cands = [
        {
            "plate": c["plate"],
            "raw_text": c["raw_text"],
            "script": c["script"],
            "confidence": c["confidence"],
            "reader": c["reader"],
            "score": c["score"],
        }
        for c in ranked[:5]
    ]

    return {
        "plate": best["plate"],
        "raw_text": best["raw_text"],
        "script": best["script"],
        "confidence": best["confidence"],
        "method": "ocr",
        "reader": best["reader"],
        "crop": best["crop"],
        "candidates": public_cands,
    }


def read_plate_from_crop(
    crop: np.ndarray,
    fallback_prompt: bool = False,
    default_plate: str | None = None,
) -> tuple[str, str]:
    """Read a plate number from a cropped vehicle/plate image.

    Returns (plate_text, method) where method is 'ocr', 'manual', or 'mock_fallback'.
    """
    if crop is not None and crop.size > 0:
        res = read_plate_detailed(crop)
        if res["method"] == "ocr" and res["plate"]:
            return res["plate"], "ocr"

    if fallback_prompt:
        try:
            entered = input("[OCR fallback] Enter plate number (blank to skip): ").strip()
            if entered:
                return clean_plate_text(entered), "manual"
        except EOFError:
            pass

    if default_plate:
        return clean_plate_text(default_plate), "mock_fallback"

    return "UNKNOWN PLATE", "mock_fallback"


def save_violation_photo(
    frame: np.ndarray,
    plate: str,
    zone_code: str,
    bbox: tuple[int, int, int, int] | None = None,
    out_dir: Path | None = None,
) -> Path:
    """Save an annotated JPEG snapshot of the offending vehicle to uploads/."""
    target_dir = out_dir or UPLOADS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)

    annotated = frame.copy()
    if bbox is not None:
        x1, y1, x2, y2 = bbox
        cv2.rectangle(annotated, (x1, y1), (x2, y2), (45, 45, 230), 3)

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    banner = f"PARK PRAHARI (MOCK) | {zone_code} | {plate} | {stamp}"
    cv2.rectangle(annotated, (0, 0), (annotated.shape[1], 36), (20, 26, 38), -1)
    cv2.putText(
        annotated,
        banner,
        (12, 24),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.58,
        (255, 255, 255),
        1,
        cv2.LINE_AA,
    )

    safe_plate = clean_plate_text(plate).replace(" ", "_") or "unknown"
    ts_name = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = target_dir / f"{zone_code}_{safe_plate}_{ts_name}.jpg"
    cv2.imwrite(str(path), annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    return path
