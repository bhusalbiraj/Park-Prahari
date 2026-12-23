"""Bilingual (Nepali + English) warning builder and Telegram Bot API sender.

In the UI this is presented as "SMS-ready". For the hackathon demo, warnings
go through a Telegram Bot when TELEGRAM_BOT_TOKEN is set in .env and the owner
has pressed Start on the bot (storing their telegram_chat_id).
Every violation also stores the full bilingual SMS preview as a fallback.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
import requests

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(PROJECT_ROOT / ".env")


ZONE_LABELS_EN = {
    "no_parking": "No-Parking Zone",
    "footpath": "Footpath Mode (pedestrian walkway blocked)",
    "ambulance_lane": "Ambulance Lane (EMERGENCY - NO GRACE PERIOD)",
}

ZONE_LABELS_NE = {
    "no_parking": "नो-पार्किङ क्षेत्र",
    "footpath": "फुटपाथ क्षेत्र (पैदलमार्ग अवरुद्ध)",
    "ambulance_lane": "एम्बुलेन्स लेन (आपतकालीन - तुरुन्त कारबाही)",
}


def get_bot_token() -> str:
    load_dotenv(PROJECT_ROOT / ".env", override=True)
    return os.getenv("TELEGRAM_BOT_TOKEN", "").strip()


def get_officer_chat_id() -> str:
    load_dotenv(PROJECT_ROOT / ".env", override=True)
    return os.getenv("OFFICER_TELEGRAM_CHAT_ID", "").strip()


def build_bilingual_warning(
    plate: str,
    zone_name: str,
    zone_type: str,
    warn_seconds: int,
    nearest_spot: dict | None,
    repeat_count: int = 0,
) -> str:
    """Build the Nepali + English SMS-ready warning text for a violation."""
    en_zone = ZONE_LABELS_EN.get(zone_type, zone_type)
    ne_zone = ZONE_LABELS_NE.get(zone_type, zone_type)

    if nearest_spot:
        dist = round(float(nearest_spot.get("distance_m", 0)))
        spot_en = f"Nearest free parking: {nearest_spot['name']} (~{dist}m away)."
        spot_ne = f"नजिकको खाली पार्किङ: {nearest_spot['name']} (~{dist} मिटर टाढा)।"
    else:
        spot_en = "All listed nearby parking spots are currently full."
        spot_ne = "अहिले नजिकैका सूचीकृत सबै पार्किङ स्थानहरू भरिभराउ छन्।"

    if zone_type == "ambulance_lane":
        en_action = "Immediate alert sent to traffic officers. Clear the ambulance lane NOW."
        ne_action = "ट्राफिक प्रहरीलाई तुरुन्त अलर्ट पठाइएको छ। कृपया एम्बुलेन्स लेन तुरुन्त खाली गर्नुहोस्।"
    else:
        en_action = f"Please move your vehicle within {warn_seconds} seconds to avoid review."
        ne_action = f"कृपया {warn_seconds} सेकेन्डभित्र आफ्नो सवारी सार्नुहोस्, नत्र अधिकारीलाई पठाइनेछ।"

    repeat_line = ""
    if repeat_count > 0:
        repeat_line = f"\nPrior approved violations (mock): {repeat_count}"

    return (
        f"[Park Prahari · SMS-ready Prototype]\n"
        f"नेपाली सूचना:\n"
        f"सवारी नं. {plate} — {ne_zone} ({zone_name}) मा देखियो। {ne_action} {spot_ne}\n\n"
        f"English Warning:\n"
        f"Vehicle {plate} detected in {en_zone} ({zone_name}). {en_action} {spot_en}"
        f"{repeat_line}\n"
        f"(Mock prototype notice — no real challan issued)"
    )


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
    """Helper to list chat IDs of people who recently pressed Start on the demo bot."""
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
