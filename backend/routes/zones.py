"""Zone endpoints for Park Prahari."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.db import get_connection

router = APIRouter(prefix="/api/zones", tags=["zones"])


class ZoneUpdate(BaseModel):
    warn_seconds: int | None = Field(default=None, ge=0, le=300)
    active: bool | None = None


@router.get("")
def list_zones():
    """Return all configured enforcement zones."""
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT id, code, name, location, zone_type, warn_seconds, lat, lng, active FROM zones ORDER BY code"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@router.get("/{zone_id}")
def get_zone(zone_id: int):
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM zones WHERE id = ?", (zone_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Zone not found")
        return dict(row)
    finally:
        conn.close()


@router.patch("/{zone_id}")
def update_zone(zone_id: int, body: ZoneUpdate):
    """Allow changing warn countdown or toggling a zone active/inactive."""
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM zones WHERE id = ?", (zone_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Zone not found")

        new_warn = row["warn_seconds"] if body.warn_seconds is None else body.warn_seconds
        if row["zone_type"] == "ambulance_lane":
            # Ambulance lanes never have a warning delay
            new_warn = 0
        new_active = row["active"] if body.active is None else int(body.active)

        conn.execute(
            "UPDATE zones SET warn_seconds = ?, active = ? WHERE id = ?",
            (new_warn, new_active, zone_id),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM zones WHERE id = ?", (zone_id,)).fetchone()
        return dict(updated)
    finally:
        conn.close()
