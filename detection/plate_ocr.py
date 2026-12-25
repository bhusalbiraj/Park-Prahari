"""Unified staged plate reader + script detection + snapshot saving.

Connects:
  Stage 2: detection/plate_locator.py    (model -> contour -> manual)
  Stage 3: detection/plate_preprocess.py (pad, gray, >=300px, CLAHE, denoise, adaptive, deskew)
  Stage 4: detection/plate_ocr_engine.py (EasyOCR ['en', 'ne'], A-Z/0-9 English pass)
  Stage 6: backend/services/nepal.py     (normalise_plate)
  Debug  : detection/debug_utils.py      (saves crops & variants to debug/ when enabled)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import os
from pathlib import Path
import sys

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
UPLOADS_DIR = PROJECT_ROOT / "uploads"

from backend.services.nepal import normalise_plate
from detection.debug_utils import DebugStageWriter
from detection.plate_locator import (
    PlateLocation,
    locate_plate,
    locate_plate_locked,
    locate_plate_manual,
)
from detection.plate_ocr_engine import OCRCandidate, get_ocr_reader, get_ocr_status, run_ocr_on_variants
from detection.plate_preprocess import is_two_line_crop, preprocess_plate_variants


def detect_script(raw: str) -> str:
    """Return 'ne', 'en', or 'mixed' depending on characters present in `raw`."""
    has_dev = any("\u0900" <= ch <= "\u097F" for ch in (raw or ""))
    has_lat = any(("A" <= ch <= "Z") or ("a" <= ch <= "z") for ch in (raw or ""))
    if has_dev and has_lat:
        return "mixed"
    if has_dev:
        return "ne"
    return "en"


def classify_plate_script(candidates: list[OCRCandidate] | None = None, raw_text: str = "") -> str:
    """Classify a plate crop as 'ne', 'en', or 'mixed' using char stats & per-script OCR confidence."""
    en_best = 0.0
    dev_best = 0.0
    dev_chars = 0
    lat_chars = 0

    for c in candidates or []:
        txt = c.raw_text or ""
        n_dev = sum(1 for ch in txt if "\u0900" <= ch <= "\u097F")
        n_lat = sum(1 for ch in txt if ("A" <= ch <= "Z") or ("a" <= ch <= "z"))
        dev_chars += n_dev
        lat_chars += n_lat
        lp = (c.lang_pass or "").lower()
        if lp.startswith(("ne", "hi")) and n_dev > 0:
            dev_best = max(dev_best, float(c.confidence))
        elif lp.startswith("en") and n_lat > 0:
            en_best = max(en_best, float(c.confidence))

    if raw_text:
        raw_script = detect_script(raw_text)
        if en_best == 0.0 and dev_best == 0.0:
            return raw_script

    if dev_best > 0.0 and en_best > 0.0:
        if abs(dev_best - en_best) <= 0.12 and dev_chars > 0 and lat_chars > 0:
            return "mixed"
        return "ne" if dev_best > en_best else "en"
    if dev_best > 0.0:
        return "ne"
    if en_best > 0.0:
        return "en"
    return detect_script(raw_text)


@dataclass
class PlateReadResult:
    raw_text: str = ""
    normalized_plate: str = ""
    confidence: float = 0.0
    script: str = "en"
    locator_method: str = "contour"  # 'model' | 'contour' | 'manual'
    locator_confidence: float = 0.0
    ocr_method: str = "manual_needed"  # 'ocr' | 'manual' | 'mock_fallback' | 'manual_needed'
    best_variant: str = ""
    best_lang_pass: str = ""
    deskew_angle_deg: float = 0.0
    plate_bbox: tuple[int, int, int, int] = (0, 0, 0, 0)
    plate_crop: np.ndarray | None = None
    variants: dict[str, np.ndarray] = field(default_factory=dict)
    candidates: list[dict] = field(default_factory=list)

    def to_summary_dict(self) -> dict:
        return {
            "raw_text": self.raw_text,
            "normalized_plate": self.normalized_plate,
            "confidence": round(self.confidence, 4),
            "script": self.script,
            "locator_method": self.locator_method,
            "locator_confidence": round(self.locator_confidence, 4),
            "ocr_method": self.ocr_method,
            "best_variant": self.best_variant,
            "best_lang_pass": self.best_lang_pass,
            "deskew_angle_deg": self.deskew_angle_deg,
            "plate_bbox": list(self.plate_bbox),
            "candidates": self.candidates[:8],
        }


def clean_plate_text(raw: str) -> str:
    """Normalize Nepali Devanagari, Latin embossed, or mixed plate text for matching."""
    return normalise_plate(raw)


def _score_candidate(cand: OCRCandidate, normalized: str) -> float:
    """Rank OCR candidates: favour full alphanumeric plates over short digit/letter fragments.

    Tuning note: on Nepali 2-line plates, EasyOCR often emits a 4-digit line ('2345') at 1.00
    confidence alongside the joined full plate ('BA1PA2345') at ~0.75-0.85. Penalising
    digit-only/letter-only fragments prevents the fragment from beating the full plate.
    """
    compact_len = len(normalized.replace(" ", ""))
    if compact_len < 4:
        return 0.0
    has_alpha = any(ch.isalpha() for ch in normalized)
    has_digit = any(ch.isdigit() for ch in normalized)

    score = cand.confidence
    if cand.variant == "nepali_cnn" and has_alpha and has_digit:
        score += 0.35
    if has_alpha and has_digit:
        score += 0.16
        if 7 <= compact_len <= 14:
            score += 0.18
        elif 5 <= compact_len <= 16:
            score += 0.08
    else:
        # Digit-only (e.g. '2345', '1000') or letter-only fragment: keep as last-resort fallback only
        score -= 0.25
    return score


def read_plate_from_location(
    location: PlateLocation,
    debug_writer: DebugStageWriter | None = None,
    debug_label: str = "plate",
    reader=None,
) -> PlateReadResult:
    """Run Stages 3 & 4 (preprocessing + EasyOCR across variants) on a located plate crop."""
    try:
        variants, angle = preprocess_plate_variants(location.crop)
    except Exception as exc:
        print(f"[PLATE] Preprocessing failed ({exc}); continuing with manual fallback.")
        return PlateReadResult(
            locator_method=location.method,
            locator_confidence=location.confidence,
            ocr_method="manual_needed",
            plate_bbox=location.bbox,
            plate_crop=location.crop,
        )

    if debug_writer is not None and debug_writer.enabled:
        debug_writer.save_image(debug_label, "plate_crop", location.crop)
        debug_writer.save_variants(debug_label, variants)

    try:
        two_line = is_two_line_crop(location.crop)
        ocr_candidates = run_ocr_on_variants(variants, reader=reader, is_two_line=two_line)
    except Exception as exc:
        print(f"[OCR] Failed during OCR pass ({exc}); continuing with manual fallback.")
        ocr_candidates = []

    if reader is None and os.getenv("DISABLE_OCR", "0") != "1":
        try:
            from detection.nepali_plate_ocr import read_nepali_plate

            ne_res = read_nepali_plate(location.crop)
            if ne_res is not None:
                ne_text, ne_conf = ne_res
                ocr_candidates.append(
                    OCRCandidate(
                        raw_text=ne_text,
                        confidence=ne_conf,
                        variant="nepali_cnn",
                        lang_pass="ne",
                    )
                )
        except Exception as exc:
            print(f"[NepaliOCR] Failed ({exc}); continuing.")

    best_cand: OCRCandidate | None = None
    best_norm = ""
    best_score = -1.0
    cand_dicts: list[dict] = []

    for cand in ocr_candidates:
        norm = normalise_plate(cand.raw_text)
        score = _score_candidate(cand, norm)
        cand_dicts.append(
            {
                "raw_text": cand.raw_text,
                "plate": norm,
                "normalized": norm,
                "confidence": round(cand.confidence, 4),
                "script": detect_script(cand.raw_text),
                "variant": cand.variant,
                "lang_pass": cand.lang_pass,
            }
        )
        if score > best_score and norm:
            best_score = score
            best_cand = cand
            best_norm = norm

    detected_script = classify_plate_script(ocr_candidates, best_cand.raw_text if best_cand else "")
    res = PlateReadResult(
        raw_text=best_cand.raw_text if best_cand else "",
        normalized_plate=best_norm if best_cand else "",
        confidence=best_cand.confidence if best_cand else 0.0,
        script=detected_script,
        locator_method=location.method,
        locator_confidence=location.confidence,
        ocr_method="ocr" if best_cand else "manual_needed",
        best_variant=best_cand.variant if best_cand else "",
        best_lang_pass=best_cand.lang_pass if best_cand else "",
        deskew_angle_deg=angle,
        plate_bbox=location.bbox,
        plate_crop=location.crop,
        variants=variants,
        candidates=cand_dicts,
    )

    if debug_writer is not None and debug_writer.enabled:
        debug_writer.save_meta(debug_label, res.to_summary_dict())

    return res


def read_plate_pipeline(
    frame: np.ndarray,
    vehicle_bbox: tuple[int, int, int, int],
    debug_writer: DebugStageWriter | None = None,
    debug_label: str = "veh",
    reader=None,
    model_path: Path | None = None,
    locked_rel_box: tuple[float, float, float, float] | None = None,
    use_onnx_detector: bool = True,
    use_text_region: bool = True,
) -> PlateReadResult:
    """Run Stages 2 -> 3 -> 4 for a detected vehicle bounding box (never raises)."""
    try:
        if debug_writer is not None and debug_writer.enabled:
            h, w = frame.shape[:2]
            x1, y1, x2, y2 = [int(v) for v in vehicle_bbox]
            veh_crop = frame[max(0, y1) : min(h, y2), max(0, x1) : min(w, x2)]
            debug_writer.save_image(debug_label, "vehicle_crop", veh_crop)

        loc = None
        if locked_rel_box is not None:
            loc = locate_plate_locked(frame, vehicle_bbox, locked_rel_box)
        if loc is None:
            loc = locate_plate(
                frame,
                vehicle_bbox,
                model_path=model_path,
                reader=reader,
                use_onnx_detector=use_onnx_detector,
                use_text_region=use_text_region,
            )
        if loc is None:
            return PlateReadResult(locator_method="contour", ocr_method="manual_needed")
        return read_plate_from_location(loc, debug_writer=debug_writer, debug_label=debug_label, reader=reader)
    except Exception as exc:
        print(f"[PLATE] Pipeline step skipped ({exc}); continuing.")
        return PlateReadResult(locator_method="contour", ocr_method="manual_needed")


def read_manual_plate_box(
    frame: np.ndarray,
    box: tuple[float, float, float, float],
    normalized: bool = True,
    debug_writer: DebugStageWriter | None = None,
    debug_label: str = "manual",
    reader=None,
) -> PlateReadResult:
    """Run Stage 2(c) + Stages 3 & 4 for a user-drawn box around a plate."""
    loc = locate_plate_manual(frame, box, normalized=normalized)
    if loc is None:
        return PlateReadResult(locator_method="manual", ocr_method="manual_needed")
    return read_plate_from_location(loc, debug_writer=debug_writer, debug_label=debug_label, reader=reader)


def read_plate_from_crop(
    crop: np.ndarray,
    fallback_prompt: bool = False,
    default_plate: str | None = None,
) -> tuple[str, str]:
    """Backwards-compatible wrapper that reads a plate from a pre-cropped image."""
    if crop is not None and crop.size > 0:
        loc = PlateLocation(crop=crop, bbox=(0, 0, crop.shape[1], crop.shape[0]), confidence=0.5, method="contour")
        debug_on = os.getenv("DEBUG_PLATES", "0") == "1"
        writer = DebugStageWriter("crop", enabled=debug_on)
        result = read_plate_from_location(loc, debug_writer=writer)
        if result.ocr_method == "ocr" and result.normalized_plate:
            return result.normalized_plate, "ocr"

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


__all__ = [
    "PlateReadResult",
    "classify_plate_script",
    "clean_plate_text",
    "detect_script",
    "get_ocr_reader",
    "get_ocr_status",
    "read_plate_from_crop",
    "read_plate_from_location",
    "read_plate_pipeline",
    "read_manual_plate_box",
    "save_violation_photo",
]
