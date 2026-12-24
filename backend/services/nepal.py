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

# Single shared lookup table mapping Devanagari <-> Latin tokens & digits.
# Both normalisation (Devanagari -> Latin) and display/matching reverse lookup
# derive from this one table so the two scripts never drift out of sync.
DEV_LATIN_DIGIT_TABLE: list[tuple[str, str]] = [
    ("०", "0"),
    ("१", "1"),
    ("२", "2"),
    ("३", "3"),
    ("४", "4"),
    ("५", "5"),
    ("६", "6"),
    ("७", "7"),
    ("८", "8"),
    ("९", "9"),
]
DEV_DIGIT_MAP = str.maketrans({d: a for d, a in DEV_LATIN_DIGIT_TABLE})
ASCII_TO_DEV_DIGITS = str.maketrans({a: d for d, a in DEV_LATIN_DIGIT_TABLE})

# OCR lookalike letters -> digits (used ONLY where digits are expected)
_OCR_DIGIT_FIX = str.maketrans({
    "O": "0",
    "Q": "0",
    "D": "0",
    "I": "1",
    "L": "1",
    "Z": "2",
    "S": "5",
    "G": "6",
    "T": "7",
    "B": "8",
})

# OCR lookalike digits -> letters (used ONLY where letters are expected)
_OCR_LETTER_FIX = str.maketrans({
    "0": "O",
    "1": "I",
    "2": "Z",
    "4": "A",
    "5": "S",
    "6": "G",
    "8": "B",
})

# Canonical Devanagari <-> Latin vehicle plate words/letters.
# Ordered longest-first so multi-character words match before single letters.
DEV_LATIN_TOKEN_TABLE: list[tuple[str, str]] = [
    ("सुदूरपश्चिम", "SUDURPASCHIM"),
    ("बागमती", "BAGMATI"),
    ("गण्डकी", "GANDAKI"),
    ("लुम्बिनी", "LUMBINI"),
    ("कर्णाली", "KARNALI"),
    ("कोशी", "KOSHI"),
    ("मधेश", "MADHESH"),
    ("प्रदेश", "PRADESH"),
    ("बा.प्र", "BA PR"),
    ("प्र.", "PR"),
    ("प्र", "PR"),
    ("बा", "BA"),
    ("को", "KO"),
    ("लु", "LU"),
    ("मे", "ME"),
    ("भे", "BHE"),
    ("रा", "RA"),
    ("से", "SE"),
    ("ना", "NA"),
    ("स", "SA"),
    ("ध", "DHA"),
    ("भ", "BHA"),
    ("च", "CHA"),
    ("ख", "KHA"),
    ("झ", "JHA"),
    ("ग", "GA"),
    ("ज", "JA"),
    ("प", "PA"),
    ("क", "KA"),
    ("म", "MA"),
    ("य", "YA"),
    ("र", "RA"),
    ("व", "WA"),
    ("ब", "BA"),
    ("ह", "HA"),
    ("न", "NA"),
]

# Forward lookup (Devanagari -> Latin), keeping longest keys first
DEV_TOKEN_REPLACEMENTS: list[tuple[str, str]] = [
    (dev, lat) for dev, lat in DEV_LATIN_TOKEN_TABLE
]
# Reverse lookup (Latin -> canonical first Devanagari token)
LATIN_TO_DEV_TOKENS: dict[str, str] = {}
for _dev, _lat in DEV_LATIN_TOKEN_TABLE:
    _key = _lat.strip().upper()
    if _key and " " not in _key and _key not in LATIN_TO_DEV_TOKENS:
        LATIN_TO_DEV_TOKENS[_key] = _dev


def devanagari_to_latin(text: str) -> str:
    """Convert Devanagari plate digits and tokens to Latin using the shared lookup table."""
    if not text:
        return ""
    out = str(text).translate(DEV_DIGIT_MAP)
    for dev, lat in DEV_TOKEN_REPLACEMENTS:
        if dev in out:
            out = out.replace(dev, f" {lat} ")
    return " ".join(out.split())


def latin_to_devanagari(plate_text: str) -> str:
    """Convert a Latin Nepali plate string into Devanagari using the shared lookup table."""
    if not plate_text:
        return ""
    tokens = re.findall(r"[A-Za-z]+|[0-9]+", str(plate_text).upper())
    out_parts: list[str] = []
    for tok in tokens:
        if tok.isdigit():
            out_parts.append(tok.translate(ASCII_TO_DEV_DIGITS))
        else:
            out_parts.append(LATIN_TO_DEV_TOKENS.get(tok, tok))
    return " ".join(out_parts)

_KNOWN_PREFIXES = (
    "SUDURPASCHIM",
    "BAGMATI",
    "GANDAKI",
    "LUMBINI",
    "KARNALI",
    "PRADESH",
    "MADHESH",
    "KOSHI",
    "PR",
    "BA",
    "KO",
    "LU",
    "ME",
    "DHA",
    "BHE",
    "RA",
    "SE",
    "NA",
    "JA",
    "GA",
    "SA",
)

_KNOWN_CATEGORIES = (
    "CHA",
    "KHA",
    "JHA",
    "DHA",
    "BHE",
    "PA",
    "KA",
    "GA",
    "JA",
    "NA",
    "SA",
    "MA",
    "YA",
    "RA",
    "WA",
    "HA",
)

_NON_ALNUM_RE = re.compile(r"[^A-Z0-9 ]+")
_SPACE_RE = re.compile(r"\s+")

_DIGIT_LOOKALIKES = set("OILSBQDZGT")

# Compact Nepali plate regexes (for OCR strings that dropped spaces, e.g. BA1PAI234 or BA1PA12O4)
_COMPACT_PLATE_RE = re.compile(
    r"^(" + "|".join(_KNOWN_PREFIXES) + r")"
    r"([0-9OILSBQDZGT]{1,6})"
    r"(" + "|".join(_KNOWN_CATEGORIES) + r")"
    r"([0-9OILSBQDZGT]{1,5})$"
)
_COMPACT_PROVINCE_RE = re.compile(
    r"^(" + "|".join(_KNOWN_PREFIXES) + r")"
    r"([0-9OILSBQDZGT]{2})([0-9OILSBQDZGT]{2,3})"
    r"(" + "|".join(_KNOWN_CATEGORIES) + r")"
    r"([0-9OILSBQDZGT]{1,5})$"
)


def to_devanagari_digits(value: str | int) -> str:
    """Convert ASCII digits inside a string/number to Devanagari digits."""
    return str(value).translate(ASCII_TO_DEV_DIGITS)


def _fix_digit_segment(seg: str) -> str:
    """Fix OCR mistakes (O/0, I/1, Z/2, S/5, G/6, T/7, B/8) inside a digit-expected segment."""
    fixed = seg.translate(_OCR_DIGIT_FIX)
    if fixed.isdigit():
        return str(int(fixed))
    return fixed


def _fix_letter_segment(seg: str) -> str:
    fixed = seg.translate(_OCR_LETTER_FIX)
    return fixed if fixed.isalpha() else seg


def _is_digit_expected_token(tok: str, idx: int, tokens: list[str]) -> bool:
    """Heuristic for tokenized plates: decide whether `tok` sits in a numeric slot."""
    if tok.isdigit():
        return True
    if not tok or not all(ch.isdigit() or ch in _DIGIT_LOOKALIKES for ch in tok):
        return False
    # Never treat known Nepali word/letter codes (like 'BA', 'PA', 'CHA', 'NA') as digits
    if tok in _KNOWN_PREFIXES or tok in _KNOWN_CATEGORIES or tok in ("PR", "BA", "B"):
        if tok == "B" and idx == len(tokens) - 1:
            return True
        if idx > 0 and idx == len(tokens) - 1 and len(tok) >= 3:
            return True
        return False
    # Mixed letter+digit token at a numeric position (e.g. '12O4', 'O1', 'I234', 'S52I', 'B814', 'Z34S')
    if any(ch.isdigit() for ch in tok):
        return True
    # Pure lookalike letters right after a known prefix (lot number like 'OI' -> '01')
    # or as the final serial number (like 'OISO' -> '0150')
    if idx > 0 and tokens[idx - 1] in _KNOWN_PREFIXES and len(tok) <= 3:
        return True
    if idx == len(tokens) - 1 and len(tok) >= 2 and tokens[idx - 1] in _KNOWN_CATEGORIES:
        return True
    return False


def _apply_grammar_slot_fixes(tokens: list[str]) -> list[str]:
    """Apply Nepali plate grammar fixes position-by-position.

    Supported grammars:
      - Zone plate (4 tokens):     <zone> <lot_num> <class> <4_digit_serial>
        e.g. '8A 1 P4 12O4' -> ['BA', '1', 'PA', '1204']
      - Province plate (5 tokens): <prov> <p_num> <lot_num> <class> <4_digit_serial>
        e.g. 'BAGMATI O2 O18 P4 334I' -> ['BAGMATI', '02', '018', 'PA', '3341']
    """
    if len(tokens) == 4:
        t0 = _fix_letter_segment(tokens[0])
        t2 = _fix_letter_segment(tokens[2])
        if t0 in _KNOWN_PREFIXES or t2 in _KNOWN_CATEGORIES:
            return [t0, _fix_digit_segment(tokens[1]), t2, _fix_digit_segment(tokens[3])]
    elif len(tokens) == 5:
        t0 = _fix_letter_segment(tokens[0])
        t3 = _fix_letter_segment(tokens[3])
        if t0 in _KNOWN_PREFIXES or t3 in _KNOWN_CATEGORIES:
            if tokens[1] in ("PR", "PRADESH"):
                return [t0, tokens[1], _fix_digit_segment(tokens[2]), t3, _fix_digit_segment(tokens[4])]
            return [
                t0,
                _fix_digit_segment(tokens[1]),
                _fix_digit_segment(tokens[2]),
                t3,
                _fix_digit_segment(tokens[4]),
            ]
    elif len(tokens) == 6:
        # e.g. 'BA PR 01 025 PA 1234'
        t0 = _fix_letter_segment(tokens[0])
        t1 = _fix_letter_segment(tokens[1])
        t4 = _fix_letter_segment(tokens[4])
        if (t0 in _KNOWN_PREFIXES and t1 in ("PR", "PRADESH")) or t4 in _KNOWN_CATEGORIES:
            return [
                t0,
                t1,
                _fix_digit_segment(tokens[2]),
                _fix_digit_segment(tokens[3]),
                t4,
                _fix_digit_segment(tokens[5]),
            ]
    return tokens


def normalise_plate(raw: str) -> str:
    """Normalise Nepali Latin, Devanagari, or mixed vehicle plates into one canonical key.

    Steps:
      1. Convert Devanagari digits (०-९) to Latin digits (0-9).
      2. Map common Devanagari plate letters/words to Latin equivalents
         (e.g. बा=BA, प=PA, च=CHA, ज=JA, ख=KHA, ना=NA, बागमती=BAGMATI).
      3. Uppercase and remove dashes, dots, underscores, and extra punctuation.
      4. Fix common OCR mistakes (O/0, I/1, Z/2, S/5, G/6, T/7, B/8 in digit slots;
         0/O, 1/I, 4/A, 8/B in letter slots like 8A->BA, P4->PA).
      5. Strip leading zeros on numeric parts (e.g. 01 -> 1) and remove spaces.

    Examples:
        'Ba 1 Pa 1234'    -> 'BA1PA1234'
        'BA-01-PA-1234'   -> 'BA1PA1234'
        'बा १ प १२३४'      -> 'BA1PA1234'
        'बा 1 प १२३४'      -> 'BA1PA1234'
        '8A I P4 123O'    -> 'BA1PA1230'
        'BA 15 CHA S52I'  -> 'BA15CHA5521'
    """
    if not raw:
        return ""
    text = str(raw).strip()
    # 1 & 2. Convert Devanagari digits + plate words/letters using the single shared lookup table
    text = devanagari_to_latin(text)
    # 3. Uppercase and normalize separators to spaces
    text = text.upper().replace("-", " ").replace("_", " ").replace(".", " ").replace("/", " ")
    text = _NON_ALNUM_RE.sub(" ", text)

    tokens = [t for t in _SPACE_RE.split(text.strip()) if t]
    if not tokens:
        return ""

    # Apply position-aware Nepali plate grammar fixes for 4/5/6-token plates
    tokens = _apply_grammar_slot_fixes(tokens)

    # Handle single compact token without spaces (e.g. 'BA1PA12O4' or 'BA01PAI234')
    if len(tokens) == 1:
        compact = tokens[0]
        m = _COMPACT_PROVINCE_RE.match(compact)
        if m:
            prov, p1, p2, cat, num = m.groups()
            return f"{prov}{_fix_digit_segment(p1)}{_fix_digit_segment(p2)}{cat}{_fix_digit_segment(num)}"
        m = _COMPACT_PLATE_RE.match(compact)
        if m:
            pref, lot, cat, num = m.groups()
            return f"{pref}{_fix_digit_segment(lot)}{cat}{_fix_digit_segment(num)}"
        split = re.sub(r"([A-Z])([0-9])", r"\1 \2", compact)
        split = re.sub(r"([0-9])([A-Z])", r"\1 \2", split)
        tokens = [t for t in _SPACE_RE.split(split.strip()) if t]

    # Token-wise normalization (only fix OCR chars in digit positions)
    out: list[str] = []
    for idx, tok in enumerate(tokens):
        if _is_digit_expected_token(tok, idx, tokens):
            out.append(_fix_digit_segment(tok))
        elif re.search(r"[0-9]", tok) and re.search(r"[A-Z]", tok):
            parts = re.findall(r"[A-Z]+|[0-9]+", tok)
            for p_idx, part in enumerate(parts):
                if part.isdigit():
                    out.append(str(int(part)))
                elif part in _DIGIT_LOOKALIKES and (
                    (p_idx + 1 < len(parts) and parts[p_idx + 1].isdigit())
                    or (p_idx > 0 and parts[p_idx - 1].isdigit())
                ):
                    out.append(part.translate(_OCR_DIGIT_FIX))
                else:
                    out.append(part)
        else:
            out.append(tok)

    merged = "".join(out)
    m_prov = _COMPACT_PROVINCE_RE.match(merged)
    if m_prov:
        prov, p1, p2, cat, num = m_prov.groups()
        return f"{prov}{_fix_digit_segment(p1)}{_fix_digit_segment(p2)}{cat}{_fix_digit_segment(num)}"
    m_std = _COMPACT_PLATE_RE.match(merged)
    if m_std:
        pref, lot, cat, num = m_std.groups()
        return f"{pref}{_fix_digit_segment(lot)}{cat}{_fix_digit_segment(num)}"

    parts = re.findall(r"[A-Z]+|[0-9]+", merged)
    cleaned_parts = [str(int(p)) if p.isdigit() else p for p in parts]
    return "".join(cleaned_parts)


# Backwards-compatible alias
normalize_nepali_plate = normalise_plate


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
