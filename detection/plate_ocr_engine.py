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
                paragraph=True,
                allowlist=EN_ALLOWLIST,
            )
            for item in en_results:
                text, conf = _unpack_result(item)
                if text and conf >= min_conf:
                    candidates.append(
                        OCRCandidate(
                            raw_text=text.strip(),
                            confidence=round(float(conf), 4),
                            variant=variant_name,
                            lang_pass="en",
                        )
                    )
        except Exception as exc:
            print(f"[OCR] English pass failed on {variant_name}: {exc}")

        # Pass 2: Unrestricted EN+NE pass so Devanagari characters (बा, प, च, digits) come through
        if supports_ne:
            try:
                ne_results = active_reader.readtext(
                    img,
                    detail=1,
                    paragraph=True,
                )
                for item in ne_results:
                    text, conf = _unpack_result(item)
                    if text and conf >= min_conf:
                        candidates.append(
                            OCRCandidate(
                                raw_text=text.strip(),
                                confidence=round(float(conf), 4),
                                variant=variant_name,
                                lang_pass="en+ne",
                            )
                        )
            except Exception as exc:
                print(f"[OCR] EN+NE pass failed on {variant_name}: {exc}")

    candidates.sort(key=lambda c: c.confidence, reverse=True)
    return candidates


def _unpack_result(item) -> tuple[str, float]:
    """Handle EasyOCR tuples whether detail=1 returns 2 or 3 elements."""
    if isinstance(item, (tuple, list)):
        if len(item) == 3:
            return str(item[1] or ""), float(item[2] or 0.0)
        if len(item) == 2:
            # paragraph=True returns (bbox, text) without confidence
            return str(item[1] or ""), 0.50
    return "", 0.0
