"""Nepal-specific helpers: plate normalization, AD -> BS dates, and placeholder fine config.

All fine values here are configurable PLACEHOLDER amounts for the prototype,
NOT official traffic police rates.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import os
from pathlib import Path
import re

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(PROJECT_ROOT / ".env")

NPT = timezone(timedelta(hours=5, minutes=45))

# Devanagari digits -> ASCII digits
DEV_DIGIT_MAP = str.maketrans("०१२३४५६७८९", "0123456789")
ASCII_TO_DEV_DIGITS = str.maketrans("0123456789", "०१२३४५६७८९")

# Common Devanagari vehicle plate words/letters -> standardized Latin tokens
# Ordered longest-first so multi-character words match before single letters.
DEV_TOKEN_REPLACEMENTS: list[tuple[str, str]] = [
    ("बागमती", "BAGMATI"),
    ("गण्डकी", "GANDAKI"),
    ("लुम्बिनी", "LUMBINI"),
    ("कर्णाली", "KARNALI"),
    ("सुदूरपश्चिम", "SUDURPASCHIM"),
    ("कोशी", "KOSHI"),
    ("मधेश", "MADHESH"),
    ("प्रदेश", "PRADESH"),
    ("प्र.", "PR "),
    ("प्र", "PR"),
    ("बा", "BA"),
    ("को", "KO"),
    ("लु", "LU"),
    ("मे", "ME"),
    ("ध", "DHA"),
    ("भे", "BHE"),
    ("रा", "RA"),
    ("से", "SE"),
    ("ना", "NA"),
    ("च", "CHA"),
    ("ख", "KHA"),
    ("झ", "JHA"),
    ("ग", "GA"),
    ("ज", "JA"),
    ("प", "PA"),
    ("क", "KA"),
    ("स", "SA"),
    ("म", "MA"),
    ("य", "YA"),
    ("र", "RA"),
    ("व", "WA"),
    ("ह", "HA"),
]

_NON_ALNUM_RE = re.compile(r"[^A-Z0-9 ]+")
_SPACE_RE = re.compile(r"\s+")


def to_devanagari_digits(value: str | int) -> str:
    """Convert ASCII digits inside a string/number to Devanagari digits."""
    return str(value).translate(ASCII_TO_DEV_DIGITS)


def normalize_nepali_plate(raw: str) -> str:
    """Normalize Nepali Latin embossed or Devanagari plates into a lookup key.

    Examples that all resolve to the same key:
        'Ba 1 Pa 2345'   -> 'BA 1 PA 2345'
        'BA-01-PA-2345'  -> 'BA 1 PA 2345'
        'बा १ प २३४५'     -> 'BA 1 PA 2345'
        'बा ०१ प २३४५'    -> 'BA 1 PA 2345'
    """
    if not raw:
        return ""
    text = str(raw).strip()
    # 1. Convert Devanagari digits first
    text = text.translate(DEV_DIGIT_MAP)
    # 2. Replace common Devanagari plate tokens with Latin equivalents
    for dev, lat in DEV_TOKEN_REPLACEMENTS:
        if dev in text:
            text = text.replace(dev, f" {lat} ")
    # 3. Uppercase and strip punctuation/hyphens
    text = text.upper().replace("-", " ").replace("_", " ").replace(".", " ")
    text = _NON_ALNUM_RE.sub(" ", text)
    # 4. Separate letter/digit boundaries like 'BA1PA2345' -> 'BA 1 PA 2345'
    text = re.sub(r"([A-Z])([0-9])", r"\1 \2", text)
    text = re.sub(r"([0-9])([A-Z])", r"\1 \2", text)
    tokens = []
    for tok in _SPACE_RE.split(text.strip()):
        if not tok:
            continue
        # Strip leading zeros from numeric chunks so '01' matches '1'
        if tok.isdigit():
            tok = str(int(tok))
        tokens.append(tok)
    return " ".join(tokens)


def format_plate_display(raw: str) -> str:
    """Clean display formatting for a plate while preserving readable casing."""
    return " ".join(str(raw or "").strip().split()).upper()


def get_default_fine_npr() -> int:
    """Return the configurable PLACEHOLDER fine amount in NPR (not official)."""
    raw = os.getenv("DEFAULT_FINE_NPR", "500").strip()
    try:
        val = int(raw)
        return max(0, val)
    except ValueError:
        return 500


# Bikram Sambat (BS) month lengths for 2080–2084 BS (covers ~April 2023 to ~April 2028 AD)
BS_MONTH_DAYS: dict[int, list[int]] = {
    2080: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30],
    2081: [31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2082: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2083: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2084: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
}

# Reference anchor: 2080-01-01 BS == 2023-04-14 AD
_BS_ANCHOR_AD = date(2023, 4, 14)

BS_MONTHS_EN = [
    "Baishakh", "Jestha", "Ashadh", "Shrawan", "Bhadra", "Ashwin",
    "Kartik", "Mangsir", "Poush", "Magh", "Falgun", "Chaitra",
]
BS_MONTHS_NE = [
    "वैशाख", "जेठ", "असार", "साउन", "भदौ", "असोज",
    "कार्तिक", "मंसिर", "पुस", "माघ", "फागुन", "चैत",
]


def ad_to_bs_dict(value: date | datetime | str | None) -> dict:
    """Convert an AD date/ISO string to a simple approximate Bikram Sambat dict."""
    if value is None:
        dt = datetime.now(NPT).date()
    elif isinstance(value, datetime):
        dt = value.date()
    elif isinstance(value, date):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
        except ValueError:
            dt = datetime.now(NPT).date()

    diff = (dt - _BS_ANCHOR_AD).days
    if diff < 0:
        return {"bs_iso": "", "bs_en": "", "bs_ne": ""}

    bs_year = 2080
    bs_month = 0  # 0-indexed
    remaining = diff
    while bs_year in BS_MONTH_DAYS:
        days_in_m = BS_MONTH_DAYS[bs_year][bs_month]
        if remaining < days_in_m:
            bs_day = remaining + 1
            return {
                "bs_iso": f"{bs_year}-{bs_month + 1:02d}-{bs_day:02d}",
                "bs_en": f"{bs_year} {BS_MONTHS_EN[bs_month]} {bs_day}",
                "bs_ne": f"{to_devanagari_digits(bs_year)} {BS_MONTHS_NE[bs_month]} {to_devanagari_digits(bs_day)}",
            }
        remaining -= days_in_m
        bs_month += 1
        if bs_month == 12:
            bs_month = 0
            bs_year += 1

    return {"bs_iso": "", "bs_en": "", "bs_ne": ""}
