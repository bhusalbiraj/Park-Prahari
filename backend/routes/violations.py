"""Violation lifecycle endpoints for Park Prahari."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import uuid

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from backend.db import PROJECT_ROOT, get_connection, normalize_plate
from backend.services.notifications import (
    build_bilingual_warning,
    get_officer_chat_id,
    send_telegram_message,
)
from backend.services.parking import find_nearest_free_spot, get_repeat_offender_count

router = APIRouter(prefix="/api/violations", tags=["violations"])
NPT = timezone(timedelta(hours=5, minutes=45))
UPLOADS_DIR = PROJECT_ROOT / "uploads"


def now_iso() -> str:
    return datetime.now(NPT).isoformat(timespec="seconds")


class ViolationCreate(BaseModel):
    plate: str = Field(min_length=2, max_length=32)
    zone_code: str | None = None
    zone_id: int | None = None
    track_id: str | None = None
    source: str = "camera"
    note: str | None = None
    escalate_immediately: bool = False
    warn_seconds: int | None = Field(default=None, ge=0, le=300)


class ViolationAction(BaseModel):
    note: str | None = None


def fetch_violation_row(conn, violation_id: int) -> dict:
    row = conn.execute(
        """
        SELECT v.*,
               o.full_name AS owner_name,
               o.phone AS owner_phone,
               o.vehicle_type AS vehicle_type,
               o.telegram_chat_id AS owner_telegram_chat_id,
               z.code AS zone_code,
               z.name AS zone_name,
               z.location AS zone_location,
               z.lat AS zone_lat,
               z.lng AS zone_lng,
               p.code AS spot_code,
               p.name AS spot_name,
               p.address AS spot_address,
               p.is_free AS spot_is_free,
               (SELECT COUNT(*) FROM violations v2
                WHERE v2.plate = v.plate AND v2.status = 'approved') AS current_repeat_count
        FROM violations v
        LEFT JOIN owners o ON o.id = v.owner_id
        JOIN zones z ON z.id = v.zone_id
        LEFT JOIN parking_spots p ON p.id = v.suggested_spot_id
        WHERE v.id = ?
        """,
        (violation_id,),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Violation not found")
    return dict(row)


@router.get("")
def list_violations(
    status: str | None = Query(default=None),
    zone_type: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
):
    conn = get_connection()
    try:
        clauses = []
        params: list = []
        if status:
            clauses.append("v.status = ?")
            params.append(status)
        if zone_type:
            clauses.append("v.zone_type = ?")
            params.append(zone_type)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        rows = conn.execute(
            f"""
            SELECT v.*,
                   o.full_name AS owner_name,
                   o.phone AS owner_phone,
                   o.vehicle_type AS vehicle_type,
                   z.code AS zone_code,
                   z.name AS zone_name,
                   z.location AS zone_location,
                   z.lat AS zone_lat,
                   z.lng AS zone_lng,
                   p.code AS spot_code,
                   p.name AS spot_name,
                   p.address AS spot_address,
                   p.is_free AS spot_is_free,
                   (SELECT COUNT(*) FROM violations v2
                    WHERE v2.plate = v.plate AND v2.status = 'approved') AS current_repeat_count
            FROM violations v
            LEFT JOIN owners o ON o.id = v.owner_id
            JOIN zones z ON z.id = v.zone_id
            LEFT JOIN parking_spots p ON p.id = v.suggested_spot_id
            {where_sql}
            ORDER BY
                CASE WHEN v.zone_type = 'ambulance_lane' AND v.status = 'pending' THEN 0 ELSE 1 END,
                v.id DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@router.get("/{violation_id}")
def get_violation(violation_id: int):
    conn = get_connection()
    try:
        return fetch_violation_row(conn, violation_id)
    finally:
        conn.close()


@router.post("", status_code=201)
def create_violation(body: ViolationCreate):
    """Create a warning or immediate pending violation (ambulance lane = instant)."""
    plate = normalize_plate(body.plate)
    conn = get_connection()
    try:
        if body.zone_id is not None:
            zone = conn.execute("SELECT * FROM zones WHERE id = ?", (body.zone_id,)).fetchone()
        elif body.zone_code:
            zone = conn.execute(
                "SELECT * FROM zones WHERE UPPER(code) = UPPER(?)", (body.zone_code.strip(),)
            ).fetchone()
        else:
            zone = conn.execute("SELECT * FROM zones ORDER BY id LIMIT 1").fetchone()

        if not zone:
            raise HTTPException(status_code=404, detail="Zone not found")

        owner = conn.execute("SELECT * FROM owners WHERE plate = ?", (plate,)).fetchone()
        owner_id = owner["id"] if owner else None

        is_ambulance = zone["zone_type"] == "ambulance_lane"
        warn_s = 0 if is_ambulance else (
            body.warn_seconds if body.warn_seconds is not None else zone["warn_seconds"]
        )
        instant = is_ambulance or body.escalate_immediately or warn_s == 0
        status = "pending" if instant else "warning"

        nearest = find_nearest_free_spot(conn, zone["lat"], zone["lng"])
        spot_id = nearest["id"] if nearest else None
        dist_m = nearest["distance_m"] if nearest else None
        repeat_count = get_repeat_offender_count(conn, plate)

        ts = now_iso()
        sms_preview = build_bilingual_warning(
            plate=plate,
            zone_name=zone["name"],
            zone_type=zone["zone_type"],
            warn_seconds=warn_s,
            nearest_spot=nearest,
            repeat_count=repeat_count,
        )

        # Send via Telegram if configured (owner chat_id, or officer chat_id for ambulance lane)
        target_chat_id = owner["telegram_chat_id"] if owner else None
        tg_sent, tg_status = send_telegram_message(target_chat_id, sms_preview)
        if is_ambulance:
            officer_chat = get_officer_chat_id()
            if officer_chat and officer_chat != (target_chat_id or ""):
                off_sent, off_status = send_telegram_message(
                    officer_chat,
                    f"URGENT OFFICER ALERT\n{sms_preview}",
                )
                if off_sent and not tg_sent:
                    tg_sent, tg_status = True, f"sent_officer ({off_status})"

        cur = conn.execute(
            """
            INSERT INTO violations (
                track_id, plate, owner_id, zone_id, zone_type, status, warn_seconds,
                suggested_spot_id, suggested_distance_m,
                sms_preview, telegram_sent, telegram_status, repeat_count,
                source, note, created_at, warned_at, escalated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                body.track_id,
                plate,
                owner_id,
                zone["id"],
                zone["zone_type"],
                status,
                warn_s,
                spot_id,
                dist_m,
                sms_preview,
                int(tg_sent),
                tg_status,
                repeat_count,
                body.source,
                body.note,
                ts,
                ts,
                ts if instant else None,
            ),
        )
        conn.commit()
        return fetch_violation_row(conn, cur.lastrowid)
    finally:
        conn.close()


@router.post("/{violation_id}/escalate")
def escalate_violation(violation_id: int, body: ViolationAction | None = None):
    """Move a warning violation into the officer's pending queue."""
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM violations WHERE id = ?", (violation_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Violation not found")
        if row["status"] == "cancelled":
            return fetch_violation_row(conn, violation_id)
        if row["status"] in ("approved", "rejected"):
            return fetch_violation_row(conn, violation_id)

        note = body.note if body and body.note else row["note"]
        conn.execute(
            "UPDATE violations SET status = 'pending', escalated_at = ?, note = ? WHERE id = ?",
            (now_iso(), note, violation_id),
        )
        conn.commit()
        return fetch_violation_row(conn, violation_id)
    finally:
        conn.close()


@router.post("/{violation_id}/approve")
def approve_violation(violation_id: int, body: ViolationAction | None = None):
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM violations WHERE id = ?", (violation_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Violation not found")
        if row["status"] not in ("pending", "warning"):
            raise HTTPException(
                status_code=409,
                detail=f"Cannot approve violation with status '{row['status']}'",
            )
        note = body.note if body and body.note else row["note"]
        conn.execute(
            "UPDATE violations SET status = 'approved', resolved_at = ?, note = ? WHERE id = ?",
            (now_iso(), note, violation_id),
        )
        conn.commit()
        return fetch_violation_row(conn, violation_id)
    finally:
        conn.close()


@router.post("/{violation_id}/reject")
def reject_violation(violation_id: int, body: ViolationAction | None = None):
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM violations WHERE id = ?", (violation_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Violation not found")
        if row["status"] not in ("pending", "warning"):
            raise HTTPException(
                status_code=409,
                detail=f"Cannot reject violation with status '{row['status']}'",
            )
        note = body.note if body and body.note else row["note"]
        conn.execute(
            "UPDATE violations SET status = 'rejected', resolved_at = ?, note = ? WHERE id = ?",
            (now_iso(), note, violation_id),
        )
        conn.commit()
        return fetch_violation_row(conn, violation_id)
    finally:
        conn.close()


@router.post("/{violation_id}/cancel")
def cancel_violation(violation_id: int, body: ViolationAction | None = None):
    """Auto-cancel a warning if the vehicle leaves the zone in time."""
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM violations WHERE id = ?", (violation_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Violation not found")
        if row["status"] in ("approved", "rejected"):
            raise HTTPException(
                status_code=409,
                detail=f"Cannot cancel violation with status '{row['status']}'",
            )
        note = body.note if body and body.note else "Vehicle left before countdown ended"
        conn.execute(
            "UPDATE violations SET status = 'cancelled', resolved_at = ?, note = ? WHERE id = ?",
            (now_iso(), note, violation_id),
        )
        conn.commit()
        return fetch_violation_row(conn, violation_id)
    finally:
        conn.close()


@router.post("/cancel-by-track/{track_id}")
def cancel_by_track(track_id: str):
    """Cancel any active warning linked to a YOLO track_id when the vehicle exits."""
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT id FROM violations WHERE track_id = ? AND status = 'warning'",
            (track_id,),
        ).fetchall()
        ts = now_iso()
        for r in rows:
            conn.execute(
                "UPDATE violations SET status = 'cancelled', resolved_at = ?, note = ? WHERE id = ?",
                (ts, "Auto-cancelled: vehicle left zone in time", r["id"]),
            )
        conn.commit()
        return {"track_id": track_id, "cancelled_count": len(rows)}
    finally:
        conn.close()


@router.post("/{violation_id}/photo")
async def upload_violation_photo(violation_id: int, file: UploadFile = File(...)):
    """Attach a snapshot photo (JPEG/PNG) to a violation record."""
    conn = get_connection()
    try:
        row = conn.execute("SELECT id FROM violations WHERE id = ?", (violation_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Violation not found")

        UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        ext = Path(file.filename or "snap.jpg").suffix.lower()
        if ext not in (".jpg", ".jpeg", ".png", ".webp"):
            ext = ".jpg"
        fname = f"v{violation_id}_{uuid.uuid4().hex[:8]}{ext}"
        dest = UPLOADS_DIR / fname
        data = await file.read()
        dest.write_bytes(data)

        photo_url = f"/uploads/{fname}"
        conn.execute(
            "UPDATE violations SET photo_path = ? WHERE id = ?",
            (photo_url, violation_id),
        )
        conn.commit()
        return fetch_violation_row(conn, violation_id)
    finally:
        conn.close()
