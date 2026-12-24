"""Mock vehicle owner endpoints (including saving Telegram chat_id)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.db import get_connection, normalize_plate
from backend.services.notifications import fetch_recent_bot_chats, get_bot_token
from backend.services.parking import get_repeat_offender_count

router = APIRouter(prefix="/api/owners", tags=["owners"])


class OwnerTelegramUpdate(BaseModel):
    telegram_chat_id: str | None = None


@router.get("")
def list_owners():
    """List mock owners. Never real citizen records."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT o.id, o.plate, o.plate_key, o.plate_en, o.plate_ne, o.full_name, o.phone, o.vehicle_type,
                   o.telegram_chat_id, o.is_mock, o.created_at,
                   (SELECT COUNT(*) FROM violations v
                    WHERE v.plate_key = o.plate_key AND v.status = 'approved') AS approved_violations
            FROM owners o
            ORDER BY o.id
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@router.get("/lookup")
def lookup_owner(plate: str):
    key = normalize_plate(plate)
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM owners WHERE plate_key = ?", (key,)).fetchone()
        repeat_count = get_repeat_offender_count(conn, key)
        if not row:
            return {
                "found": False,
                "plate": plate,
                "plate_key": key,
                "owner": None,
                "repeat_count": 0,
                "message_en": "No vehicle found in the database for this number plate",
                "message_ne": "यो नम्बर प्लेट डाटाबेसमा फेला परेन",
            }
        return {
            "found": True,
            "plate": row["plate"],
            "plate_key": key,
            "owner": dict(row),
            "repeat_count": repeat_count,
        }
    finally:
        conn.close()


@router.get("/telegram/status")
def telegram_status():
    """Check if TELEGRAM_BOT_TOKEN is configured (never returns the token itself)."""
    return {
        "configured": bool(get_bot_token()),
        "label": "SMS-ready (Telegram demo bot)",
    }


@router.get("/telegram/recent-chats")
def telegram_recent_chats():
    """List recent chat IDs that pressed Start on the demo bot."""
    return fetch_recent_bot_chats()


@router.patch("/{owner_id}/telegram")
def update_owner_telegram(owner_id: int, body: OwnerTelegramUpdate):
    """Save the Telegram chat_id after the owner presses Start on the demo bot."""
    conn = get_connection()
    try:
        row = conn.execute("SELECT id FROM owners WHERE id = ?", (owner_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Owner not found")
        chat_id = (body.telegram_chat_id or "").strip() or None
        conn.execute(
            "UPDATE owners SET telegram_chat_id = ? WHERE id = ?",
            (chat_id, owner_id),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM owners WHERE id = ?", (owner_id,)).fetchone()
        return dict(updated)
    finally:
        conn.close()
