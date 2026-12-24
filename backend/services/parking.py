"""Parking distance helper and repeat offender counter."""

from __future__ import annotations

import math

from backend.db import normalize_plate


def haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line distance between two GPS coordinates in meters."""
    earth_radius_m = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(earth_radius_m * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 1)


def estimate_walk_minutes(distance_m: float) -> int:
    """Rough walking time estimate at ~80 meters/minute (minimum 1 min)."""
    if distance_m <= 0:
        return 1
    return max(1, round(distance_m / 80.0))


def find_nearest_free_spots(conn, lat: float, lng: float, limit: int = 5) -> list[dict]:
    """Return up to `limit` closest legal parking spots where is_free = 1."""
    rows = conn.execute("SELECT * FROM parking_spots WHERE is_free = 1").fetchall()
    ranked = []
    for r in rows:
        d = dict(r)
        dist = haversine_meters(lat, lng, r["lat"], r["lng"])
        d["distance_m"] = dist
        d["walk_min"] = estimate_walk_minutes(dist)
        ranked.append(d)
    ranked.sort(key=lambda item: item["distance_m"])
    return ranked[:limit]


def find_nearest_spots_with_fallback(
    conn,
    lat: float,
    lng: float,
    limit: int = 5,
    nearby_radius_m: float = 1200.0,
) -> dict:
    """Return up to `limit` nearest free spots, flagging when all nearby spots are full."""
    all_rows = []
    for r in conn.execute("SELECT * FROM parking_spots").fetchall():
        d = dict(r)
        dist = haversine_meters(lat, lng, r["lat"], r["lng"])
        d["distance_m"] = dist
        d["walk_min"] = estimate_walk_minutes(dist)
        all_rows.append(d)
    all_rows.sort(key=lambda item: item["distance_m"])

    nearby = [s for s in all_rows if s["distance_m"] <= nearby_radius_m]
    nearby_free = [s for s in nearby if s["is_free"]]
    all_free = [s for s in all_rows if s["is_free"]]

    if nearby_free:
        return {
            "spots": nearby_free[:limit] if len(nearby_free) >= limit else (nearby_free + [s for s in all_free if s not in nearby_free])[:limit],
            "all_nearby_full": False,
            "any_free": True,
            "all_ranked": all_rows,
        }
    if all_free:
        # None within nearby radius are free; show next closest free spots
        return {
            "spots": all_free[:limit],
            "all_nearby_full": bool(nearby),
            "any_free": True,
            "all_ranked": all_rows,
        }
    # Every single lot is full -> show closest lots anyway
    return {
        "spots": all_rows[:limit],
        "all_nearby_full": True,
        "any_free": False,
        "all_ranked": all_rows,
    }


def find_nearest_free_spot(conn, lat: float, lng: float) -> dict | None:
    """Return the closest legal parking spot where is_free = 1, or None if all full."""
    spots = find_nearest_free_spots(conn, lat, lng, limit=1)
    return spots[0] if spots else None


def get_repeat_offender_count(conn, plate: str) -> int:
    """Count previously approved violations for this vehicle plate."""
    norm = normalize_plate(plate)
    row = conn.execute(
        """
        SELECT COUNT(*) FROM violations
        WHERE (plate_key = ? OR plate = ?) AND status = 'approved'
        """,
        (norm, norm),
    ).fetchone()
    return int(row[0]) if row else 0
