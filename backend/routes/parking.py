"""Parking spot endpoints (list spots and flip free/full for demo)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from backend.db import get_connection
from backend.services.parking import find_nearest_free_spot, haversine_meters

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


@router.get("/nearest")
def nearest_free_parking(
    lat: float | None = Query(default=None),
    lng: float | None = Query(default=None),
    zone_code: str | None = Query(default=None),
):
    """Find the nearest FREE parking spot by coordinates or zone_code."""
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

        nearest = find_nearest_free_spot(conn, origin_lat, origin_lng)
        all_spots = []
        for r in conn.execute("SELECT * FROM parking_spots").fetchall():
            d = dict(r)
            d["distance_m"] = haversine_meters(origin_lat, origin_lng, r["lat"], r["lng"])
            all_spots.append(d)
        all_spots.sort(key=lambda s: s["distance_m"])

        return {
            "origin": {"lat": origin_lat, "lng": origin_lng, "zone_code": zone_code},
            "nearest_free": nearest,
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
