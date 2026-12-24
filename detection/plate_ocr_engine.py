"""Stage 4: EasyOCR engine wrapper supporting English ('en') and Nepali ('ne').

Runs OCR on every preprocessed crop variant and returns all candidates with
their raw text, confidence, variant name, and language pass.
For the English pass, allowed characters are restricted to A-Z and 0-9 (plus space).
"""

from __future__ import annotations

from dataclasses import dataclass
import os
import sys
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

EN_ALLOWLIST = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 "

_READER = None
_READER_LANGS: list[str] = []
_READER_ERROR: str | None = None


@dataclass
class OCRCandidate:
    raw_text: str
    confidence: float
    variant: str
    lang_pass: str  # 'en' | 'en+ne'


def get_ocr_reader(languages: list[str] | None = None):
    """Lazily initialize EasyOCR with ['en', 'ne']. Returns None if unavailable."""
    global _READER, _READER_LANGS, _READER_ERROR
    if os.getenv("DISABLE_OCR", "0") == "1":
        _READER_ERROR = "OCR disabled via DISABLE_OCR=1"
        return None
    if _READER is not None:
        return _READER
    if _READER_ERROR is not None:
        return None

    target_langs = languages or ["en", "ne"]
    try:
        import easyocr
    except ImportError:
        _READER_ERROR = (
            "easyocr is not installed. Run: pip install --no-deps easyocr && "
            "pip install shapely pyclipper python-bidi scikit-image ninja"
        )
        print(f"[OCR] {_READER_ERROR}")
        return None

    try:
        _READER = easyocr.Reader(target_langs, gpu=False, verbose=False)
        _READER_LANGS = list(target_langs)
        return _READER
    except Exception as exc:
        print(f"[OCR] Could not load EasyOCR with {target_langs} ({exc}). Trying ['en'] only.")
        try:
            _READER = easyocr.Reader(["en"], gpu=False, verbose=False)
            _READER_LANGS = ["en"]
            return _READER
        except Exception as exc2:
            _READER_ERROR = f"EasyOCR failed to initialize ({exc2}). Use manual plate entry."
            print(f"[OCR] {_READER_ERROR}")
            return None


def get_ocr_status() -> dict:
    """Expose whether OCR is installed/ready without forcing model download."""
    if os.getenv("DISABLE_OCR", "0") == "1":
        return {"available": False, "languages": [], "reason": "DISABLED via DISABLE_OCR=1"}
    try:
        import easyocr  # noqa: F401
        return {
            "available": True,
            "languages": _READER_LANGS or ["en", "ne"],
            "loaded": _READER is not None,
        }
    except ImportError:
        return {
            "available": False,
            "languages": [],
            "reason": "easyocr is not installed (manual edit and contour fallback remain active)",
        }


def run_ocr_on_variants(
    variants: dict[str, np.ndarray],
    reader=None,
    min_conf: float = 0.12,
) -> list[OCRCandidate]:
    """Run EasyOCR across all preprocessed variants and return every candidate.

    Runs:
      - English restricted pass (`allowlist='ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 '`)
      - Bilingual pass (`['en', 'ne']`, unrestricted so Devanagari script is kept)
    """
    active_reader = reader if reader is not None else get_ocr_reader(["en", "ne"])
    if active_reader is None or not variants:
        return []

    candidates: list[OCRCandidate] = []
    supports_ne = "ne" in _READER_LANGS or reader is not None

    for variant_name, img in variants.items():
        if img is None or getattr(img, "size", 0) == 0:
            continue

        # Pass 1: English allowlist (A-Z, 0-9, space)
        try:
            en_results = active_reader.readtext(
                img,
                detail=1,
                paragraph=False,
                allowlist=EN_ALLOWLIST,
            )
            _collect_line_and_combined(en_results, variant_name, "en", min_conf, candidates)
        except Exception as exc:
            print(f"[OCR] English pass failed on {variant_name}: {exc}")

        # Pass 2: Unrestricted EN+NE pass so Devanagari characters (बा, प, च, digits) come through
        if supports_ne:
            try:
                ne_results = active_reader.readtext(
                    img,
                    detail=1,
                    paragraph=False,
                )
                _collect_line_and_combined(ne_results, variant_name, "en+ne", min_conf, candidates)
            except Exception as exc:
                print(f"[OCR] EN+NE pass failed on {variant_name}: {exc}")

    candidates.sort(key=lambda c: c.confidence, reverse=True)
    return candidates


def _collect_line_and_combined(
    results: list,
    variant_name: str,
    lang_pass: str,
    min_conf: float,
    out: list[OCRCandidate],
) -> None:
    """Keep individual fragments AND a reading-order joined plate candidate with real mean conf."""
    parsed: list[tuple[float, float, str, float]] = []
    for item in results or []:
        text, conf, cx, cy = _unpack_result(item)
        cleaned = text.strip()
        if not cleaned:
            continue
        parsed.append((cy, cx, cleaned, conf))
        if conf >= min_conf and len(cleaned) >= 4:
            out.append(
                OCRCandidate(
                    raw_text=cleaned,
                    confidence=round(conf, 4),
                    variant=variant_name,
                    lang_pass=lang_pass,
                )
            )

    if len(parsed) >= 2:
        # Sort top-to-bottom (row buckets) then left-to-right to handle 2-line bike/scooter plates
        avg_h = 24.0
        parsed.sort(key=lambda p: (round(p[0] / avg_h), p[1]))
        joined = " ".join(p[2] for p in parsed).strip()
        mean_conf = sum(p[3] for p in parsed) / len(parsed)
        if joined and mean_conf >= min_conf:
            out.append(
                OCRCandidate(
                    raw_text=joined,
                    confidence=round(float(mean_conf), 4),
                    variant=variant_name,
                    lang_pass=lang_pass,
                )
            )
    elif len(parsed) == 1:
        _, _, cleaned, conf = parsed[0]
        if len(cleaned) < 4 and conf >= min_conf:
            out.append(
                OCRCandidate(
                    raw_text=cleaned,
                    confidence=round(float(conf), 4),
                    variant=variant_name,
                    lang_pass=lang_pass,
                )
            )


def _unpack_result(item) -> tuple[str, float, float, float]:
    """Extract (text, confidence, center_x, center_y) from an EasyOCR detail=1 item."""
    if isinstance(item, (tuple, list)):
        if len(item) == 3:
            bbox, text, conf = item
            cx, cy = 0.0, 0.0
            try:
                if bbox and len(bbox) >= 4:
                    xs = [float(pt[0]) for pt in bbox]
                    ys = [float(pt[1]) for pt in bbox]
                    cx = sum(xs) / len(xs)
                    cy = sum(ys) / len(ys)
            except Exception:
                pass
            return str(text or ""), float(conf or 0.0), cx, cy
        if len(item) == 2:
            return str(item[1] or ""), 0.0, 0.0, 0.0
    return "", 0.0, 0.0, 0.0
