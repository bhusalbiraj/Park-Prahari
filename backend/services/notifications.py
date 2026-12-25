"""Polite bilingual (Nepali + English) warning builder and Telegram Bot API sender.

In the UI this is presented as "SMS-ready". For the hackathon demo, warnings
go through a Telegram Bot when TELEGRAM_BOT_TOKEN is set in .env and the owner
has pressed Start on the bot (storing their telegram_chat_id).
Every violation also stores the SMS preview text as a fallback.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
import requests

from backend.services.nepal import get_default_fine_npr, to_devanagari_digits

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(PROJECT_ROOT / ".env")

ZONE_LABELS_EN = {
    "no_parking": "no-parking zone",
    "footpath": "footpath blocked",
}

ZONE_LABELS_NE = {
    "no_parking": "नो-पार्किङ क्षेत्र",
    "footpath": "पैदल मार्ग अवरुद्ध",
}

# Single config value for the move deadline shown in warnings and auto-cancel window.
# This is separate from the detection timer (zones.warn_seconds), which controls how
# long a vehicle must stay in view before being flagged.
WARNING_MINUTES = max(1, int(os.getenv("WARNING_MINUTES", "5")))
WARNING_SECONDS = WARNING_MINUTES * 60


def get_bot_token() -> str:
    load_dotenv(PROJECT_ROOT / ".env", override=True)
    return os.getenv("TELEGRAM_BOT_TOKEN", "").strip()


def get_officer_chat_id() -> str:
    load_dotenv(PROJECT_ROOT / ".env", override=True)
    return os.getenv("OFFICER_TELEGRAM_CHAT_ID", "").strip()


def _warning_deadline_text(warning_minutes: int | None = None) -> tuple[str, str]:
    """Return English and Nepali deadline strings using WARNING_MINUTES."""
    mins = WARNING_MINUTES if warning_minutes is None else max(1, int(warning_minutes))
    unit_en = "minute" if mins == 1 else "minutes"
    return f"{mins} {unit_en}", f"{to_devanagari_digits(mins)} मिनेट"


def build_warning_parts(
    plate: str,
    zone_name: str,
    zone_type: str,
    warn_seconds: int = WARNING_SECONDS,
    nearest_spot: dict | None = None,
    repeat_count: int = 0,
    fine_npr: int | None = None,
    nearest_spots: list[dict] | None = None,
    warning_minutes: int | None = None,
) -> dict:
    """Build polite, short, natural Nepali and English warnings with up to 5 nearest free spots."""
    en_zone = ZONE_LABELS_EN.get(zone_type, zone_type)
    ne_zone = ZONE_LABELS_NE.get(zone_type, zone_type)
    time_en, time_ne = _warning_deadline_text(warning_minutes)
    fine = get_default_fine_npr() if fine_npr is None else fine_npr

    spots_list = nearest_spots if nearest_spots is not None else ([nearest_spot] if nearest_spot else [])
    if spots_list:
        en_lines = []
        ne_lines = []
        for idx, sp in enumerate(spots_list[:5], start=1):
            dist = round(float(sp.get("distance_m", 0)))
            en_lines.append(f"{idx}) {sp['name']} (~{dist}m)")
            ne_lines.append(f"{to_devanagari_digits(idx)}) {sp['name']} (~{to_devanagari_digits(dist)} मि.)")
        spot_en = "Nearest open parking:\n" + "\n".join(en_lines)
        spot_ne = "नजिकका खाली पार्किङ:\n" + "\n".join(ne_lines)
    else:
        spot_en = "Nearby listed lots are currently full."
        spot_ne = "अहिले नजिकका सूचीकृत पार्किङ भरिएका छन्।"

    msg_ne = (
        f"नमस्ते! सवारी नं. {plate} — {zone_name} ({ne_zone}) मा देखियो। "
        f"कृपया {time_ne}भित्र आफ्नो सवारी हटाउनुहोस्।\n{spot_ne}\n"
        f"(नसारेमा रु. {to_devanagari_digits(fine)} सम्म जरिवाना हुनसक्छ।)"
    )

    msg_en = (
        f"Namaste! Vehicle {plate} was spotted at {zone_name} ({en_zone}). "
        f"Please move your vehicle within {time_en}.\n{spot_en}\n"
        f"(Fine if not moved: NPR {fine}.)"
    )

    if repeat_count > 0:
        msg_ne += f"\nअघिल्लो स्वीकृत रेकर्ड: {to_devanagari_digits(repeat_count)}"
        msg_en += f"\nPrior approved records: {repeat_count}"

    combined = f"{msg_ne}\n\n{msg_en}"
    return {
        "ne": msg_ne,
        "en": msg_en,
        "bilingual": combined,
        "warning_minutes": WARNING_MINUTES if warning_minutes is None else max(1, int(warning_minutes)),
        "warning_seconds": (WARNING_MINUTES if warning_minutes is None else max(1, int(warning_minutes))) * 60,
    }


def build_bilingual_warning(
    plate: str,
    zone_name: str,
    zone_type: str,
    warn_seconds: int,
    nearest_spot: dict | None = None,
    repeat_count: int = 0,
    fine_npr: int | None = None,
    nearest_spots: list[dict] | None = None,
) -> str:
    return build_warning_parts(
        plate=plate,
        zone_name=zone_name,
        zone_type=zone_type,
        warn_seconds=warn_seconds,
        nearest_spot=nearest_spot,
        repeat_count=repeat_count,
        fine_npr=fine_npr,
        nearest_spots=nearest_spots,
    )["bilingual"]


def send_telegram_message(chat_id: str | None, text: str) -> tuple[bool, str]:
    """Send a message via the Telegram Bot API. Never raises on network failure."""
    token = get_bot_token()
    if not token:
        return False, "skipped_no_token"
    target = (chat_id or "").strip()
    if not target:
        return False, "skipped_no_chat_id"

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        res = requests.post(
            url,
            json={"chat_id": target, "text": text, "disable_web_page_preview": True},
            timeout=8,
        )
        if res.status_code == 200 and res.json().get("ok"):
            return True, "sent"
        return False, f"failed_http_{res.status_code}"
    except Exception as exc:
        return False, f"failed_{type(exc).__name__}"


def fetch_recent_bot_chats(limit: int = 10) -> dict:
    """List chat IDs of people who recently pressed Start on the demo bot."""
    token = get_bot_token()
    if not token:
        return {"configured": False, "chats": [], "message": "Set TELEGRAM_BOT_TOKEN in .env first."}
    try:
        res = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=8)
        data = res.json()
        if not data.get("ok"):
            return {"configured": True, "chats": [], "message": data.get("description", "Bot API error")}
        seen: dict[str, dict] = {}
        for upd in data.get("result", []):
            msg = upd.get("message") or upd.get("edited_message") or {}
            chat = msg.get("chat") or {}
            cid = chat.get("id")
            if cid is None:
                continue
            seen[str(cid)] = {
                "chat_id": str(cid),
                "username": chat.get("username"),
                "first_name": chat.get("first_name"),
                "last_text": msg.get("text", ""),
            }
        return {"configured": True, "chats": list(seen.values())[-limit:]}
    except Exception as exc:
        return {"configured": True, "chats": [], "message": str(exc)}
