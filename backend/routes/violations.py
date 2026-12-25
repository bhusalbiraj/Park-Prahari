"""Violation lifecycle endpoints for Park Prahari."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import uuid

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from backend.db import PROJECT_ROOT, get_connection, normalize_plate
from backend.services.nepal import ad_to_bs_dict, format_plate_display, get_default_fine_npr
from backend.services.notifications import (
    WARNING_MINUTES,
    WARNING_SECONDS,
    build_warning_parts,
    send_telegram_message,
)
from backend.services.parking import find_nearest_free_spots, get_repeat_offender_count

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


class SimulateViolationRequest(BaseModel):
    plate: str = Field(default="BA 01 PA 1001", min_length=2, max_length=32)
    zone_code: str = Field(default="Z1")
    escalate_immediately: bool = False
    note: str | None = "Test detection"


def _save_mock_snapshot(violation_id: int, plate: str, zone_code: str, zone_type: str) -> str | None:
    """Generate a simple labeled mock photo so UI demo detections show photo proof."""
    try:
        import cv2
        import numpy as np

        UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        img = np.full((320, 560, 3), (34, 42, 54), dtype=np.uint8)
        color = (158, 27, 50) if zone_type == "footpath" else (22, 145, 217)
        # Road/zone strip
        cv2.rectangle(img, (24, 210), (536, 294), color, -1)
        # Simple vehicle silhouette
        cv2.rectangle(img, (150, 118), (410, 250), (225, 220, 210), -1)
        cv2.rectangle(img, (150, 118), (410, 250), (30, 35, 45), 3)
        cv2.rectangle(img, (195, 134), (365, 178), (65, 90, 120), -1)
        # Mock plate box
        cv2.rectangle(img, (200, 206), (360, 238), (255, 248, 225), -1)
        cv2.rectangle(img, (200, 206), (360, 238), (20, 20, 20), 2)
        cv2.putText(img, plate, (210, 228), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (15, 15, 15), 2, cv2.LINE_AA)
        # Header banner
        cv2.rectangle(img, (0, 0), (560, 36), (18, 24, 34), -1)
        header = f"PARK PRAHARI | {zone_code} ({zone_type.upper()})"
        cv2.putText(img, header, (12, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)

        fname = f"sim_v{violation_id}_{uuid.uuid4().hex[:6]}.jpg"
        cv2.imwrite(str(UPLOADS_DIR / fname), img, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        return f"/uploads/{fname}"
    except Exception:
        return None


def fetch_violation_row(conn, violation_id: int) -> dict:
    row = conn.execute(
        """
        SELECT v.*,
               o.full_name AS owner_name,
               o.phone AS owner_phone,
               o.vehicle_type AS vehicle_type,
               o.plate_ne AS plate_ne,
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
               p.free_spots AS spot_free_spots,
               (SELECT COUNT(*) FROM violations v2
                WHERE (v2.plate_key = v.plate_key AND v.plate_key != '')
                  AND v2.status = 'approved') AS current_repeat_count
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
                   o.plate_ne AS plate_ne,
                   z.code AS zone_code,
                   z.name AS zone_name,
                   z.location AS zone_location,
                   z.lat AS zone_lat,
                   z.lng AS zone_lng,
                   p.code AS spot_code,
                   p.name AS spot_name,
                   p.address AS spot_address,
                   p.is_free AS spot_is_free,
                   p.free_spots AS spot_free_spots,
                   (SELECT COUNT(*) FROM violations v2
                    WHERE (v2.plate_key = v.plate_key AND v.plate_key != '')
                      AND v2.status = 'approved') AS current_repeat_count
            FROM violations v
            LEFT JOIN owners o ON o.id = v.owner_id
            JOIN zones z ON z.id = v.zone_id
            LEFT JOIN parking_spots p ON p.id = v.suggested_spot_id
            {where_sql}
            ORDER BY v.id DESC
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


@router.post("/simulate", status_code=201)
def simulate_violation(body: SimulateViolationRequest):
    """Demo Mode helper: create a violation with a generated mock photo in one click."""
    created = create_violation(
        ViolationCreate(
            plate=body.plate,
            zone_code=body.zone_code,
            track_id=f"ui-sim-{uuid.uuid4().hex[:6]}",
            source="simulate",
            note=body.note,
            escalate_immediately=body.escalate_immediately,
        )
    )
    photo_url = _save_mock_snapshot(
        created["id"],
        created["plate"],
        created["zone_code"],
        created["zone_type"],
    )
    if photo_url:
        conn = get_connection()
        try:
            conn.execute(
                "UPDATE violations SET photo_path = ? WHERE id = ?",
                (photo_url, created["id"]),
            )
            conn.commit()
            return fetch_violation_row(conn, created["id"])
        finally:
            conn.close()
    return created


@router.post("", status_code=201)
def create_violation(body: ViolationCreate):
    """Create a warning or immediate pending violation."""
    plate_key = normalize_plate(body.plate)
    plate_display = format_plate_display(body.plate)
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

        owner = conn.execute("SELECT * FROM owners WHERE plate_key = ?", (plate_key,)).fetchone()
        owner_id = owner["id"] if owner else None
        if owner:
            plate_display = owner["plate"]

        warn_s = body.warn_seconds if body.warn_seconds is not None else zone["warn_seconds"]
        instant = body.escalate_immediately or warn_s == 0
        status = "pending" if instant else "warning"

        nearest_list = find_nearest_free_spots(conn, zone["lat"], zone["lng"], limit=5)
        nearest = nearest_list[0] if nearest_list else None
        spot_id = nearest["id"] if nearest else None
        dist_m = nearest["distance_m"] if nearest else None
        repeat_count = get_repeat_offender_count(conn, plate_key)
        fine_npr = get_default_fine_npr()

        ts = now_iso()
        bs_info = ad_to_bs_dict(ts)
        warn_parts = build_warning_parts(
            plate=plate_display,
            zone_name=zone["name"],
            zone_type=zone["zone_type"],
            warn_seconds=warn_s,
            nearest_spot=nearest,
            nearest_spots=nearest_list,
            repeat_count=repeat_count,
            fine_npr=fine_npr,
        )

        # Send via Telegram if configured and the owner has saved a chat_id
        target_chat_id = owner["telegram_chat_id"] if owner else None
        tg_sent, tg_status = send_telegram_message(target_chat_id, warn_parts["bilingual"])

        cur = conn.execute(
            """
            INSERT INTO violations (
                track_id, plate, plate_key, owner_id, zone_id, zone_type, status, warn_seconds,
                fine_npr, suggested_spot_id, suggested_distance_m,
                sms_preview, sms_preview_ne, sms_preview_en,
                telegram_sent, telegram_status, repeat_count,
                source, note, created_at, date_bs, warned_at, escalated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                body.track_id,
                plate_display,
                plate_key,
                owner_id,
                zone["id"],
                zone["zone_type"],
                status,
                warn_s,
                fine_npr,
                spot_id,
                dist_m,
                warn_parts["bilingual"],
                warn_parts["ne"],
                warn_parts["en"],
                int(tg_sent),
                tg_status,
                repeat_count,
                body.source,
                body.note,
                ts,
                bs_info["bs_en"],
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
    """Cancel an active warning if the vehicle exits within the WARNING_MINUTES window."""
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT id, warned_at, created_at FROM violations WHERE track_id = ? AND status = 'warning'",
            (track_id,),
        ).fetchall()
        now_dt = datetime.now(NPT)
        ts = now_dt.isoformat(timespec="seconds")
        cancelled_ids: list[int] = []
        expired_ids: list[int] = []
        for r in rows:
            ref_str = r["warned_at"] or r["created_at"]
            within_window = True
            if ref_str:
                try:
                    ref_dt = datetime.fromisoformat(ref_str)
                    if ref_dt.tzinfo is None:
                        ref_dt = ref_dt.replace(tzinfo=NPT)
                    within_window = (now_dt - ref_dt).total_seconds() <= WARNING_SECONDS
                except ValueError:
                    within_window = True
            if within_window:
                conn.execute(
                    "UPDATE violations SET status = 'cancelled', resolved_at = ?, note = ? WHERE id = ?",
                    (ts, f"Auto-cancelled: vehicle left within {WARNING_MINUTES} minutes", r["id"]),
                )
                cancelled_ids.append(r["id"])
            else:
                expired_ids.append(r["id"])
        conn.commit()
        return {
            "track_id": track_id,
            "cancelled_count": len(cancelled_ids),
            "expired_count": len(expired_ids),
            "warning_minutes": WARNING_MINUTES,
        }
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
