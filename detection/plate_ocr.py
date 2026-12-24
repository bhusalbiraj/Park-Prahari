"""License plate reading with EasyOCR and manual fallback, plus snapshot saving."""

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

_PLATE_CLEAN_RE = re.compile(r"[^A-Z0-9 ]+")

# Lazy singleton so EasyOCR loads weights only once per run
_OCR_READER = None
_OCR_LOAD_ERROR: str | None = None
_OCR_LANGS_LOADED: list[str] = []


def clean_plate_text(raw: str) -> str:
    """Normalise Nepali Devanagari or Latin embossed plate text for matching."""
    return normalise_plate(raw)


def preprocess_plate_crop(crop: np.ndarray) -> np.ndarray:
    """Preprocess plate crop: grayscale, upscale, and boost contrast before OCR."""
    if crop.ndim == 3:
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    else:
        gray = crop.copy()

    h, w = gray.shape[:2]
    target_w = 420.0
    if w < target_w:
        scale = target_w / max(1, w)
        gray = cv2.resize(
            gray,
            (int(w * scale), int(h * scale)),
            interpolation=cv2.INTER_CUBIC,
        )

    # Light denoise + local contrast boost (CLAHE) to sharpen embossed & painted plates
    denoised = cv2.bilateralFilter(gray, 7, 50, 50)
    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
    enhanced = clahe.apply(denoised)
    return enhanced


def get_ocr_reader():
    """Return an initialized EasyOCR Reader configured for English + Nepali where supported."""
    global _OCR_READER, _OCR_LOAD_ERROR, _OCR_LANGS_LOADED
    if os.getenv("DISABLE_OCR", "0") == "1":
        _OCR_LOAD_ERROR = "OCR disabled via DISABLE_OCR=1"
        return None
    if _OCR_READER is not None:
        return _OCR_READER
    if _OCR_LOAD_ERROR is not None:
        return None

    try:
        import easyocr
    except ImportError:
        _OCR_LOAD_ERROR = (
            "easyocr is not installed. Run `pip install easyocr` or use manual plate entry."
        )
        print(f"[OCR] {_OCR_LOAD_ERROR}")
        return None

    # Try English + Nepali first; fall back to English if 'ne' is unsupported offline
    for langs in (["en", "ne"], ["en"]):
        try:
            _OCR_READER = easyocr.Reader(langs, gpu=False, verbose=False)
            _OCR_LANGS_LOADED = langs
            return _OCR_READER
        except Exception as exc:
            print(f"[OCR] Could not load EasyOCR languages {langs}: {exc}")

    _OCR_LOAD_ERROR = "EasyOCR failed to initialize. Falling back to manual plate entry."
    return None


def read_plate_from_crop(
    crop: np.ndarray,
    fallback_prompt: bool = False,
    default_plate: str | None = None,
) -> tuple[str, str]:
    """Read a plate number from a cropped vehicle image.

    Returns (plate_text, method) where method is 'ocr', 'manual', or 'mock_fallback'.
    """
    reader = get_ocr_reader()
    if reader is not None and crop.size > 0:
        try:
            crop_proc = preprocess_plate_crop(crop)
            results = reader.readtext(crop_proc, detail=1, paragraph=False)
            candidates = []
            # Try individual detections and combined multi-line text (common on 2-line Nepali plates)
            joined_parts = []
            for _, text, conf in results:
                cleaned = clean_plate_text(text)
                if text and text.strip():
                    joined_parts.append(text.strip())
                if len(cleaned) >= 4 and conf >= 0.2:
                    candidates.append((conf, cleaned))
            if len(joined_parts) >= 2:
                joined_clean = clean_plate_text(" ".join(joined_parts))
                if len(joined_clean) >= 5:
                    avg_conf = sum(r[2] for r in results) / max(1, len(results))
                    candidates.append((avg_conf + 0.08, joined_clean))
            if candidates:
                candidates.sort(key=lambda item: item[0], reverse=True)
                return candidates[0][1], "ocr"
        except Exception as exc:
            print(f"[OCR] Read failed ({exc}), using fallback.")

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
