"""Telegram status, linking links, and test-message endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.db import get_connection
from backend.services.nepal import normalise_plate
from backend.services.notifications import get_bot_token, send_telegram_message
from backend.services.telegram_bot import bot_worker

router = APIRouter(prefix="/api/telegram", tags=["telegram"])


class TestMessageRequest(BaseModel):
    owner_id: int | None = None
    plate: str | None = None


@router.get("/status")
def telegram_status(refresh: bool = True):
    """Return clear plain-language status of Telegram bot configuration."""
    return bot_worker.get_status(refresh=refresh)


@router.get("/links")
def telegram_owner_links():
    """Return bot deep links (`t.me/<bot>?start=<PLATE>`) for each demo owner."""
    status = bot_worker.get_status(refresh=True)
    username = status.get("bot_username") or ""
    conn = get_connection()
    try:
        owners = conn.execute(
            """
            SELECT id, plate, plate_key, plate_en, plate_ne, full_name,
                   phone, vehicle_type, telegram_chat_id
            FROM owners
            ORDER BY id
            """
        ).fetchall()
        items = []
        for row in owners:
            o = dict(row)
            key = o["plate_key"] or normalise_plate(o["plate"])
            o["deep_link"] = f"https://t.me/{username}?start={key}" if username else ""
            o["linked"] = bool(o.get("telegram_chat_id"))
            items.append(o)
        return {"bot": status, "owners": items}
    finally:
        conn.close()


@router.post("/test")
def send_test_message(body: TestMessageRequest):
    """Send a test Telegram message to a linked demo owner, returning plain-language status."""
    status = bot_worker.get_status(refresh=True)
    sms_fallback_text = (
        "नमस्ते! यो पार्क प्रहरी (डेमो) को परीक्षण सन्देश हो।\n\n"
        "Namaste! This is a Park Prahari demo test message."
    )

    if not get_bot_token():
        return {
            "sent": False,
            "status": "missing_token",
            "message": "Telegram token is missing in .env. Showing SMS preview fallback instead.",
            "sms_preview": sms_fallback_text,
        }

    if status.get("status") == "invalid_token":
        return {
            "sent": False,
            "status": "invalid_token",
            "message": status.get("message") or "Telegram token looks invalid.",
            "sms_preview": sms_fallback_text,
        }

    if not status.get("ok"):
        return {
            "sent": False,
            "status": status.get("status", "network_error"),
            "message": status.get("message") or "Cannot reach Telegram right now. Showing SMS preview fallback.",
            "sms_preview": sms_fallback_text,
        }

    conn = get_connection()
    try:
        owner = None
        if body.owner_id is not None:
            owner = conn.execute("SELECT * FROM owners WHERE id = ?", (body.owner_id,)).fetchone()
        elif body.plate:
            owner = conn.execute(
                "SELECT * FROM owners WHERE plate_key = ?", (normalise_plate(body.plate),)
            ).fetchone()
        if not owner:
            raise HTTPException(
                status_code=404,
                detail="No vehicle found in the database for this number plate / यो नम्बर प्लेट डाटाबेसमा फेला परेन",
            )

        plate_ne = owner["plate_ne"] or owner["plate"]
        sms_text = (
            f"नमस्ते {owner['full_name']}! यो पार्क प्रहरी (डेमो) को परीक्षण सन्देश हो। सवारी: {plate_ne}\n\n"
            f"Namaste {owner['full_name']}! This is a Park Prahari demo test message for {owner['plate']}."
        )

        chat_id = (owner["telegram_chat_id"] or "").strip()
        if not chat_id:
            return {
                "sent": False,
                "status": "not_linked",
                "message": (
                    f"{owner['full_name']} ({owner['plate']}) has not pressed Start on the bot yet. "
                    f"Scan the QR code or open the bot link on your phone and tap Start first. Showing SMS preview below."
                ),
                "sms_preview": sms_text,
            }

        ok, tg_status = send_telegram_message(chat_id, sms_text)
        if ok:
            return {
                "sent": True,
                "status": "sent",
                "message": f"Test message sent to {owner['full_name']} ({owner['plate']}) on Telegram!",
                "sms_preview": sms_text,
            }
        return {
            "sent": False,
            "status": tg_status,
            "message": (
                f"Could not deliver via Telegram ({tg_status}). "
                f"Make sure you pressed Start and did not block the bot. Showing SMS preview below."
            ),
            "sms_preview": sms_text,
        }
    finally:
        conn.close()
