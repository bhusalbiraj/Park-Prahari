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


def find_nearest_free_spot(conn, lat: float, lng: float) -> dict | None:
    """Return the closest legal parking spot where is_free = 1, or None if all full."""
    rows = conn.execute("SELECT * FROM parking_spots WHERE is_free = 1").fetchall()
    if not rows:
        return None
    best = None
    best_dist = float("inf")
    for r in rows:
        dist = haversine_meters(lat, lng, r["lat"], r["lng"])
        if dist < best_dist:
            best_dist = dist
            best = dict(r)
            best["distance_m"] = dist
    return best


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
