"""Stage 4: EasyOCR engine wrapper supporting English ('en') and Nepali ('ne').

Runs OCR on every preprocessed crop variant and returns all candidates with
their raw text, confidence, variant name, and language pass.
Handles two-line Nepali bike/scooter plates by splitting squarish crops into
top and bottom halves, reading both, and joining them before normalising.
For the English pass, allowed characters are restricted to A-Z and 0-9 (plus space).
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import sys
import threading

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from detection.plate_preprocess import is_two_line_crop, split_two_line_plate

EN_ALLOWLIST = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 "

_LOCK = threading.Lock()
_READER = None
_READER_LANGS: list[str] = []
_READER_ERROR: str | None = None
_LOADING = False


@dataclass
class OCRCandidate:
    raw_text: str
    confidence: float
    variant: str
    lang_pass: str  # 'en' | 'en+ne' | 'en_2line' | 'en+ne_2line'


def get_ocr_reader(languages: list[str] | None = None):
    """Lazily initialize EasyOCR with ['en', 'ne'] (thread-safe). Returns None if unavailable."""
    global _READER, _READER_LANGS, _READER_ERROR, _LOADING
    if os.getenv("DISABLE_OCR", "0") == "1":
        _READER_ERROR = "OCR disabled via DISABLE_OCR=1"
        return None
    if _READER is not None:
        return _READER
    if _READER_ERROR is not None:
        return None

    with _LOCK:
        if _READER is not None:
            return _READER
        if _READER_ERROR is not None:
            return None
        _LOADING = True
        target_langs = languages or ["en", "ne"]
        try:
            import easyocr
        except ImportError:
            _READER_ERROR = (
                "easyocr is not installed. Run: pip install --no-deps easyocr && "
                "pip install shapely pyclipper python-bidi scikit-image ninja"
            )
            print(f"[OCR] {_READER_ERROR}")
            _LOADING = False
            return None

        try:
            _READER = easyocr.Reader(target_langs, gpu=False, verbose=False)
            _READER_LANGS = list(target_langs)
            _READER_ERROR = None
            return _READER
        except Exception as exc:
            print(f"[OCR] Could not load EasyOCR with {target_langs} ({exc}). Trying ['en'] only.")
            try:
                _READER = easyocr.Reader(["en"], gpu=False, verbose=False)
                _READER_LANGS = ["en"]
                _READER_ERROR = None
                return _READER
            except Exception as exc2:
                _READER_ERROR = f"EasyOCR failed to initialize ({exc2}). Use manual plate entry."
                print(f"[OCR] {_READER_ERROR}")
                return None
        finally:
            _LOADING = False


def preload_ocr_reader() -> bool:
    """Eagerly load EasyOCR at server startup so the first video scan never stalls."""
    return get_ocr_reader(["en", "ne"]) is not None


def get_ocr_status() -> dict:
    """Expose whether OCR is installed/ready without forcing model download."""
    if os.getenv("DISABLE_OCR", "0") == "1":
        return {"available": False, "loaded": False, "loading": False, "languages": [], "reason": "DISABLED via DISABLE_OCR=1"}
    try:
        import easyocr  # noqa: F401
        return {
            "available": True,
            "loaded": _READER is not None,
            "loading": _LOADING,
            "languages": _READER_LANGS or ["en", "ne"],
            "error": _READER_ERROR,
        }
    except ImportError:
        return {
            "available": False,
            "loaded": False,
            "loading": False,
            "languages": [],
            "reason": "easyocr is not installed (manual edit and contour fallback remain active)",
        }


def _read_two_line(
    active_reader,
    img: np.ndarray,
    variant_name: str,
    allowlist: str | None,
    lang_pass: str,
    min_conf: float,
    out: list[OCRCandidate],
) -> None:
    """Split a squarish two-line plate into top & bottom halves, read both, and join them."""
    top, bottom = split_two_line_plate(img)
    kwargs = {"detail": 1, "paragraph": False}
    if allowlist:
        kwargs["allowlist"] = allowlist

    top_items = active_reader.readtext(top, **kwargs)
    bot_items = active_reader.readtext(bottom, **kwargs)

    def _join_row(items: list) -> tuple[str, list[float]]:
        parts: list[tuple[float, str, float]] = []
        for it in items or []:
            text, conf, cx, _cy = _unpack_result(it)
            clean = text.strip()
            if clean:
                parts.append((cx, clean, conf))
        parts.sort(key=lambda p: p[0])
        return " ".join(p[1] for p in parts).strip(), [p[2] for p in parts]

    top_txt, top_confs = _join_row(top_items)
    bot_txt, bot_confs = _join_row(bot_items)
    if not top_txt or not bot_txt:
        return

    all_confs = top_confs + bot_confs
    mean_conf = sum(all_confs) / max(1, len(all_confs))
    if mean_conf >= min_conf:
        out.append(
            OCRCandidate(
                raw_text=f"{top_txt} {bot_txt}".strip(),
                confidence=round(float(mean_conf), 4),
                variant=variant_name,
                lang_pass=lang_pass,
            )
        )


def _has_confident_full_plate(cands: list[OCRCandidate], min_conf: float = 0.85) -> bool:
    """Return True when we already have a strong full alphanumeric plate reading."""
    for c in cands:
        if c.confidence < min_conf:
            continue
        compact = "".join(ch for ch in c.raw_text.upper() if ch.isalnum())
        if len(compact) >= 7 and any(ch.isalpha() for ch in compact) and any(ch.isdigit() for ch in compact):
            return True
    return False


def run_ocr_on_variants(
    variants: dict[str, np.ndarray],
    reader=None,
    min_conf: float = 0.12,
    is_two_line: bool | None = None,
) -> list[OCRCandidate]:
    """Run EasyOCR across preprocessed variants (best variant first) and return all candidates."""
    active_reader = reader if reader is not None else get_ocr_reader(["en", "ne"])
    if active_reader is None or not variants:
        return []

    candidates: list[OCRCandidate] = []
    supports_ne = "ne" in _READER_LANGS or reader is not None

    # Order best-performing variants first (denoised_sharp tuned best on dim/blurred Nepali plates)
    preferred_order = ["denoised_sharp", "clahe_gray", "adaptive_thresh"]
    ordered_names = [k for k in preferred_order if k in variants] + [
        k for k in variants.keys() if k not in preferred_order
    ]

    for variant_name in ordered_names:
        img = variants.get(variant_name)
        if img is None or getattr(img, "size", 0) == 0:
            continue

        two_line = is_two_line_crop(img) if is_two_line is None else bool(is_two_line)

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

        if two_line and not _has_confident_full_plate(candidates, min_conf=0.88):
            try:
                _read_two_line(active_reader, img, variant_name, EN_ALLOWLIST, "en_2line", min_conf, candidates)
            except Exception as exc:
                print(f"[OCR] 2-line English pass failed on {variant_name}: {exc}")

        # Pass 2: Unrestricted EN+NE pass so Devanagari characters come through
        if supports_ne and not _has_confident_full_plate(candidates, min_conf=0.86):
            try:
                ne_results = active_reader.readtext(
                    img,
                    detail=1,
                    paragraph=False,
                )
                _collect_line_and_combined(ne_results, variant_name, "en+ne", min_conf, candidates)
            except Exception as exc:
                print(f"[OCR] EN+NE pass failed on {variant_name}: {exc}")

            if two_line and not _has_confident_full_plate(candidates, min_conf=0.86):
                try:
                    _read_two_line(active_reader, img, variant_name, None, "en+ne_2line", min_conf, candidates)
                except Exception as exc:
                    print(f"[OCR] 2-line EN+NE pass failed on {variant_name}: {exc}")

        if _has_confident_full_plate(candidates, min_conf=0.86):
            break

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
        avg_h = 28.0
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
