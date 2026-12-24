"""Fuzzy database matching for OCR-read Nepali number plates.

Uses `rapidfuzz` when installed and falls back cleanly to Python's `difflib`.
Score thresholds (0–100):
  - > 90  : auto-match (`status='auto_match'`)
  - 70–90 : ask user to confirm (`status='confirm'`, "Did you mean ...?")
  - < 70  : no match (`status='not_found'`, bilingual message + manual edit box)

Never create a violation from an unconfirmed low-confidence match.
"""

from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any

from backend.services.nepal import normalise_plate

AUTO_MATCH_THRESHOLD = 90.0
CONFIRM_THRESHOLD = 70.0

NOT_FOUND_EN = "No vehicle found in the database for this number plate"
NOT_FOUND_NE = "यो नम्बर प्लेट डाटाबेसमा फेला परेन"


def _similarity_score(a: str, b: str) -> float:
    """Compute edit-distance similarity score in [0.0, 100.0] using compact normalized strings."""
    if not a or not b:
        return 0.0
    if a == b:
        return 100.0
    try:
        from rapidfuzz import fuzz

        return round(float(fuzz.ratio(a, b)), 2)
    except ImportError:
        return round(SequenceMatcher(None, a, b).ratio() * 100.0, 2)


def _match_engine_name() -> str:
    try:
        import rapidfuzz  # noqa: F401
        return "rapidfuzz"
    except ImportError:
        return "difflib"


def match_plate_against_records(
    raw_plate: str,
    records: list[dict[str, Any]],
    auto_threshold: float = AUTO_MATCH_THRESHOLD,
    confirm_threshold: float = CONFIRM_THRESHOLD,
    top_k: int = 3,
) -> dict[str, Any]:
    """Compare a normalised plate against all owner records using edit distance.

    Each record should have at least `plate` and `plate_key` (or `plate_key` will be derived).
    """
    norm_query = normalise_plate(raw_plate)
    compact_query = norm_query.replace(" ", "")

    if not norm_query:
        return {
            "status": "not_found",
            "query": raw_plate,
            "normalized_plate": "",
            "score": 0.0,
            "engine": _match_engine_name(),
            "auto_matched": False,
            "requires_confirmation": True,
            "matched_owner": None,
            "suggested_plate": None,
            "message_en": NOT_FOUND_EN,
            "message_ne": NOT_FOUND_NE,
            "candidates": [],
        }

    scored: list[tuple[float, dict[str, Any]]] = []
    for rec in records:
        rec_key = rec.get("plate_key") or normalise_plate(rec.get("plate", ""))
        compact_rec = rec_key.replace(" ", "")
        # Compare both spaced and compact forms and take the higher score so minor spacing glitches don't hurt
        s_spaced = _similarity_score(norm_query, rec_key)
        s_compact = _similarity_score(compact_query, compact_rec)
        score = max(s_spaced, s_compact)
        scored.append((score, rec))

    scored.sort(key=lambda item: item[0], reverse=True)
    candidates = [
        {
            "score": round(score, 2),
            "plate": rec.get("plate", ""),
            "plate_key": rec.get("plate_key") or normalise_plate(rec.get("plate", "")),
            "plate_ne": rec.get("plate_ne", ""),
            "owner_id": rec.get("id"),
            "full_name": rec.get("full_name", ""),
            "vehicle_type": rec.get("vehicle_type", ""),
        }
        for score, rec in scored[:top_k]
    ]

    if not scored:
        return {
            "status": "not_found",
            "query": raw_plate,
            "normalized_plate": norm_query,
            "score": 0.0,
            "engine": _match_engine_name(),
            "auto_matched": False,
            "requires_confirmation": True,
            "matched_owner": None,
            "suggested_plate": None,
            "message_en": NOT_FOUND_EN,
            "message_ne": NOT_FOUND_NE,
            "candidates": [],
        }

    best_score, best_rec = scored[0]
    best_plate = best_rec.get("plate", "")
    best_key = best_rec.get("plate_key") or normalise_plate(best_plate)

    if best_score > auto_threshold:
        return {
            "status": "auto_match",
            "query": raw_plate,
            "normalized_plate": norm_query,
            "score": round(best_score, 2),
            "engine": _match_engine_name(),
            "auto_matched": True,
            "requires_confirmation": False,
            "matched_owner": dict(best_rec),
            "suggested_plate": best_plate,
            "suggested_plate_key": best_key,
            "message_en": f"Matched {best_plate} ({best_score:.0f}% similarity).",
            "message_ne": f"{best_plate} सँग मिल्यो ({best_score:.0f}% समानता)।",
            "candidates": candidates,
        }

    if best_score >= confirm_threshold:
        return {
            "status": "confirm",
            "query": raw_plate,
            "normalized_plate": norm_query,
            "score": round(best_score, 2),
            "engine": _match_engine_name(),
            "auto_matched": False,
            "requires_confirmation": True,
            "matched_owner": dict(best_rec),
            "suggested_plate": best_plate,
            "suggested_plate_key": best_key,
            "message_en": f"Did you mean {best_plate.upper()}?",
            "message_ne": f"के तपाईंले {best_plate.upper()} भन्नुभएको हो?",
            "candidates": candidates,
        }

    return {
        "status": "not_found",
        "query": raw_plate,
        "normalized_plate": norm_query,
        "score": round(best_score, 2),
        "engine": _match_engine_name(),
        "auto_matched": False,
        "requires_confirmation": True,
        "matched_owner": None,
        "suggested_plate": None,
        "suggested_plate_key": None,
        "message_en": NOT_FOUND_EN,
        "message_ne": NOT_FOUND_NE,
        "candidates": candidates,
    }


def match_plate_in_db(conn, raw_plate: str) -> dict[str, Any]:
    """Load all mock owners from SQLite and fuzzy-match `raw_plate` against them."""
    rows = [dict(r) for r in conn.execute("SELECT * FROM owners ORDER BY id").fetchall()]
    return match_plate_against_records(raw_plate, rows)
