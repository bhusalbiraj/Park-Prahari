"""Parking spot endpoints (list spots and flip free/full for demo)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.db import get_connection

router = APIRouter(prefix="/api/parking", tags=["parking"])
NPT = timezone(timedelta(hours=5, minutes=45))


class SpotStatusUpdate(BaseModel):
    is_free: bool


@router.get("")
def list_parking_spots():
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM parking_spots ORDER BY code"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@router.patch("/{spot_id}")
def update_parking_spot(spot_id: int, body: SpotStatusUpdate):
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM parking_spots WHERE id = ?", (spot_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Parking spot not found")
        now_str = datetime.now(NPT).isoformat(timespec="seconds")
        conn.execute(
            "UPDATE parking_spots SET is_free = ?, updated_at = ? WHERE id = ?",
            (int(body.is_free), now_str, spot_id),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM parking_spots WHERE id = ?", (spot_id,)).fetchone()
        return dict(updated)
    finally:
        conn.close()


@router.post("/{spot_id}/toggle")
def toggle_parking_spot(spot_id: int):
    """Demo helper: flip a parking spot between free and full."""
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM parking_spots WHERE id = ?", (spot_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Parking spot not found")
        new_free = 0 if row["is_free"] else 1
        now_str = datetime.now(NPT).isoformat(timespec="seconds")
        conn.execute(
            "UPDATE parking_spots SET is_free = ?, updated_at = ? WHERE id = ?",
            (new_free, now_str, spot_id),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM parking_spots WHERE id = ?", (spot_id,)).fetchone()
        return dict(updated)
    finally:
        conn.close()
