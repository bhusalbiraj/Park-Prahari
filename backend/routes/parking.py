"""Parking spot endpoints (list spots and toggle free/full status)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from backend.db import get_connection
from backend.services.parking import (
    estimate_walk_minutes,
    find_nearest_free_spots,
    find_nearest_spots_with_fallback,
    haversine_meters,
)

router = APIRouter(prefix="/api/parking", tags=["parking"])
NPT = timezone(timedelta(hours=5, minutes=45))


class SpotStatusUpdate(BaseModel):
    is_free: bool


@router.get("")
def list_parking_spots(
    area: str | None = Query(default=None),
    free_only: bool = Query(default=False),
    q: str | None = Query(default=None),
):
    conn = get_connection()
    try:
        clauses = []
        params: list = []
        if area and area.strip() and area.strip().lower() != "all":
            clauses.append("LOWER(area) = LOWER(?)")
            params.append(area.strip())
        if free_only:
            clauses.append("is_free = 1")
        if q and q.strip():
            like = f"%{q.strip().lower()}%"
            clauses.append("(LOWER(name) LIKE ? OR LOWER(area) LIKE ? OR LOWER(type) LIKE ? OR LOWER(code) LIKE ?)")
            params.extend([like, like, like, like])
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"SELECT * FROM parking_spots {where_sql} ORDER BY code",
            params,
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@router.get("/areas")
def list_parking_areas():
    """Return distinct Kathmandu areas represented in demo parking spots."""
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT DISTINCT area FROM parking_spots WHERE area != '' ORDER BY area"
        ).fetchall()
        return [r[0] for r in rows]
    finally:
        conn.close()


@router.get("/nearest")
def nearest_free_parking(
    lat: float | None = Query(default=None),
    lng: float | None = Query(default=None),
    zone_code: str | None = Query(default=None),
    limit: int = Query(default=5, ge=1, le=20),
    include_full_fallback: bool = Query(default=True),
):
    """Find the nearest FREE parking spots (default 5) by coordinates or zone_code."""
    conn = get_connection()
    try:
        if zone_code:
            zone = conn.execute(
                "SELECT * FROM zones WHERE UPPER(code) = UPPER(?)", (zone_code.strip(),)
            ).fetchone()
            if not zone:
                raise HTTPException(status_code=404, detail="Zone not found")
            origin_lat, origin_lng = zone["lat"], zone["lng"]
        elif lat is not None and lng is not None:
            origin_lat, origin_lng = lat, lng
        else:
            # Default to New Road center in Kathmandu
            origin_lat, origin_lng = 27.7032, 85.3116

        nearest_free_list = find_nearest_free_spots(conn, origin_lat, origin_lng, limit=limit)
        fallback = find_nearest_spots_with_fallback(conn, origin_lat, origin_lng, limit=limit)

        all_spots = fallback["all_ranked"]
        for s in all_spots:
            if "walk_min" not in s:
                s["walk_min"] = estimate_walk_minutes(s["distance_m"])

        return {
            "origin": {"lat": origin_lat, "lng": origin_lng, "zone_code": zone_code},
            "nearest_free": nearest_free_list[0] if nearest_free_list else None,
            "nearest_free_5": nearest_free_list,
            "nearest_5": fallback["spots"] if include_full_fallback else nearest_free_list,
            "all_nearby_full": fallback["all_nearby_full"],
            "any_free": fallback["any_free"],
            "all_ranked": all_spots,
        }
    finally:
        conn.close()


@router.patch("/{spot_id}")
def update_parking_spot(spot_id: int, body: SpotStatusUpdate):
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM parking_spots WHERE id = ?", (spot_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Parking spot not found")
        new_free_spots = max(1, row["capacity"] // 3) if body.is_free else 0
        now_str = datetime.now(NPT).isoformat(timespec="seconds")
        conn.execute(
            "UPDATE parking_spots SET is_free = ?, free_spots = ?, updated_at = ? WHERE id = ?",
            (int(body.is_free), new_free_spots, now_str, spot_id),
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
        new_free_spots = max(1, row["capacity"] // 3) if new_free else 0
        now_str = datetime.now(NPT).isoformat(timespec="seconds")
        conn.execute(
            "UPDATE parking_spots SET is_free = ?, free_spots = ?, updated_at = ? WHERE id = ?",
            (new_free, new_free_spots, now_str, spot_id),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM parking_spots WHERE id = ?", (spot_id,)).fetchone()
        return dict(updated)
    finally:
        conn.close()
