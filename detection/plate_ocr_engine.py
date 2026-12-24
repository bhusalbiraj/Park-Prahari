"""Stage 4: Separate EasyOCR readers for English ('en') and Devanagari ('ne' / 'hi').

Runs BOTH readers on every preprocessed crop variant and keeps all candidates
with their raw text, confidence, variant name, and language pass.
Handles two-line Nepali bike/scooter plates by splitting squarish crops
(aspect < 2.2) into top and bottom halves, reading both, and joining them.
For the English reader, allowed characters are restricted to A-Z and 0-9 (plus space).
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
DEVANAGARI_LANG = os.getenv("DEVANAGARI_OCR_LANG", "ne").strip().lower() or "ne"

_LOCK = threading.Lock()
_EN_READER = None
_EN_ERROR: str | None = None
_DEV_READER = None
_DEV_LANG_LOADED: str | None = None
_DEV_ERROR: str | None = None
_LOADING = False


@dataclass
class OCRCandidate:
    raw_text: str
    confidence: float
    variant: str
    lang_pass: str  # 'en' | 'ne' | 'hi' | 'en_2line' | 'ne_2line' | 'hi_2line'


def _import_easyocr():
    try:
        import easyocr
        return easyocr
    except ImportError:
        return None


def get_en_ocr_reader():
    """Lazily initialize the dedicated English EasyOCR reader (thread-safe)."""
    global _EN_READER, _EN_ERROR, _LOADING
    if os.getenv("DISABLE_OCR", "0") == "1":
        _EN_ERROR = "OCR disabled via DISABLE_OCR=1"
        return None
    if _EN_READER is not None:
        return _EN_READER
    if _EN_ERROR is not None:
        return None

    with _LOCK:
        if _EN_READER is not None:
            return _EN_READER
        if _EN_ERROR is not None:
            return None
        _LOADING = True
        try:
            easyocr = _import_easyocr()
            if easyocr is None:
                _EN_ERROR = "easyocr is not installed."
                return None
            _EN_READER = easyocr.Reader(["en"], gpu=False, verbose=False)
            _EN_ERROR = None
            return _EN_READER
        except Exception as exc:
            _EN_ERROR = f"English EasyOCR failed to initialize ({exc})."
            print(f"[OCR] {_EN_ERROR}")
            return None
        finally:
            _LOADING = False


def get_dev_ocr_reader(lang: str | None = None):
    """Lazily initialize the dedicated Devanagari EasyOCR reader ('ne' or 'hi')."""
    global _DEV_READER, _DEV_LANG_LOADED, _DEV_ERROR, _LOADING
    target_lang = (lang or DEVANAGARI_LANG or "ne").strip().lower()
    if os.getenv("DISABLE_OCR", "0") == "1":
        _DEV_ERROR = "OCR disabled via DISABLE_OCR=1"
        return None
    if _DEV_READER is not None and _DEV_LANG_LOADED == target_lang:
        return _DEV_READER
    if _DEV_ERROR is not None and lang is None:
        return None

    with _LOCK:
        if _DEV_READER is not None and _DEV_LANG_LOADED == target_lang:
            return _DEV_READER
        if _DEV_ERROR is not None and lang is None:
            return None
        _LOADING = True
        try:
            easyocr = _import_easyocr()
            if easyocr is None:
                _DEV_ERROR = "easyocr is not installed."
                return None
            _DEV_READER = easyocr.Reader([target_lang], gpu=False, verbose=False)
            _DEV_LANG_LOADED = target_lang
            _DEV_ERROR = None
            return _DEV_READER
        except Exception as exc:
            _DEV_ERROR = f"Devanagari EasyOCR ('{target_lang}') failed to initialize ({exc})."
            print(f"[OCR] {_DEV_ERROR}")
            return None
        finally:
            _LOADING = False


def get_ocr_reader(languages: list[str] | None = None):
    """Backwards-compatible accessor returning English or Devanagari reader."""
    if languages and any(l in ("ne", "hi") for l in languages) and "en" not in languages:
        return get_dev_ocr_reader(languages[0])
    return get_en_ocr_reader()


def preload_ocr_reader() -> bool:
    """Eagerly load both English and Devanagari EasyOCR readers at server startup."""
    en_ok = get_en_ocr_reader() is not None
    dev_ok = get_dev_ocr_reader() is not None
    return en_ok or dev_ok


def get_ocr_status() -> dict:
    """Expose whether EasyOCR readers are installed/ready without forcing model download."""
    if os.getenv("DISABLE_OCR", "0") == "1":
        return {
            "available": False,
            "loaded": False,
            "loading": False,
            "languages": [],
            "reason": "DISABLED via DISABLE_OCR=1",
        }
    easyocr = _import_easyocr()
    if easyocr is None:
        return {
            "available": False,
            "loaded": False,
            "loading": False,
            "languages": [],
            "reason": "easyocr is not installed (manual edit and contour fallback remain active)",
        }
    langs = []
    if _EN_READER is not None:
        langs.append("en")
    if _DEV_READER is not None and _DEV_LANG_LOADED:
        langs.append(_DEV_LANG_LOADED)
    return {
        "available": True,
        "loaded": _EN_READER is not None and _DEV_READER is not None,
        "en_loaded": _EN_READER is not None,
        "dev_loaded": _DEV_READER is not None,
        "dev_lang": _DEV_LANG_LOADED or DEVANAGARI_LANG,
        "loading": _LOADING,
        "languages": langs or ["en", DEVANAGARI_LANG],
        "error": _EN_ERROR or _DEV_ERROR,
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


def run_ocr_on_variants(
    variants: dict[str, np.ndarray],
    reader=None,
    en_reader=None,
    dev_reader=None,
    dev_lang: str | None = None,
    min_conf: float = 0.12,
    is_two_line: bool | None = None,
) -> list[OCRCandidate]:
    """Run separate English and Devanagari EasyOCR readers on EVERY variant and keep all candidates."""
    if not variants:
        return []

    if reader is not None:
        # Backwards-compatible single injected reader (e.g. unit test mocks)
        active_en = reader
        active_dev = reader
    else:
        active_en = en_reader if en_reader is not None else get_en_ocr_reader()
        active_dev = dev_reader if dev_reader is not None else get_dev_ocr_reader(dev_lang)

    if active_en is None and active_dev is None:
        return []

    active_dev_lang = (dev_lang or _DEV_LANG_LOADED or DEVANAGARI_LANG).strip().lower()
    candidates: list[OCRCandidate] = []

    preferred_order = ["denoised_sharp", "clahe_gray", "inverted_clahe", "adaptive_thresh"]
    ordered_names = [k for k in preferred_order if k in variants] + [
        k for k in variants.keys() if k not in preferred_order
    ]

    for variant_name in ordered_names:
        img = variants.get(variant_name)
        if img is None or getattr(img, "size", 0) == 0:
            continue

        two_line = is_two_line_crop(img) if is_two_line is None else bool(is_two_line)

        # Pass 1: Dedicated English reader with A-Z, 0-9 allowlist
        if active_en is not None:
            try:
                en_results = active_en.readtext(
                    img,
                    detail=1,
                    paragraph=False,
                    allowlist=EN_ALLOWLIST,
                )
                _collect_line_and_combined(en_results, variant_name, "en", min_conf, candidates)
            except Exception as exc:
                print(f"[OCR] English pass failed on {variant_name}: {exc}")

            if two_line:
                try:
                    _read_two_line(active_en, img, variant_name, EN_ALLOWLIST, "en_2line", min_conf, candidates)
                except Exception as exc:
                    print(f"[OCR] 2-line English pass failed on {variant_name}: {exc}")

        # Pass 2: Dedicated Devanagari reader ('ne' or 'hi') on every variant
        if active_dev is not None:
            try:
                dev_results = active_dev.readtext(
                    img,
                    detail=1,
                    paragraph=False,
                )
                _collect_line_and_combined(dev_results, variant_name, active_dev_lang, min_conf, candidates)
            except Exception as exc:
                print(f"[OCR] Devanagari ({active_dev_lang}) pass failed on {variant_name}: {exc}")

            if two_line:
                try:
                    _read_two_line(
                        active_dev,
                        img,
                        variant_name,
                        None,
                        f"{active_dev_lang}_2line",
                        min_conf,
                        candidates,
                    )
                except Exception as exc:
                    print(f"[OCR] 2-line Devanagari ({active_dev_lang}) pass failed on {variant_name}: {exc}")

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
