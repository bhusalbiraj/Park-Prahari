"""Heatmap, weekly report, and summary stats endpoints."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter

from backend.db import get_connection
from backend.services.nepal import ad_to_bs_dict, get_default_fine_npr
from backend.services.notifications import WARNING_MINUTES, WARNING_SECONDS

router = APIRouter(prefix="/api", tags=["reports"])
NPT = timezone(timedelta(hours=5, minutes=45))


@router.get("/config")
def get_public_config():
    """Public UI config: placeholder fine rate, AD/BS date, demo label."""
    now = datetime.now(NPT)
    return {
        "default_fine_npr": get_default_fine_npr(),
        "fine_is_placeholder": True,
        "warning_minutes": WARNING_MINUTES,
        "warning_seconds": WARNING_SECONDS,
        "date_ad": now.date().isoformat(),
        "date_bs": ad_to_bs_dict(now),
        "demo_prototype": True,
    }


@router.get("/stats")
def get_stats():
    conn = get_connection()
    try:
        counts = {
            row["status"]: row["cnt"]
            for row in conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM violations GROUP BY status"
            ).fetchall()
        }
        free_spots = conn.execute(
            "SELECT COUNT(*) FROM parking_spots WHERE is_free = 1"
        ).fetchone()[0]
        total_spots = conn.execute("SELECT COUNT(*) FROM parking_spots").fetchone()[0]
        footpath_pending = conn.execute(
            "SELECT COUNT(*) FROM violations WHERE status = 'pending' AND zone_type = 'footpath'"
        ).fetchone()[0]
        return {
            "warning": counts.get("warning", 0),
            "pending": counts.get("pending", 0),
            "approved": counts.get("approved", 0),
            "rejected": counts.get("rejected", 0),
            "cancelled": counts.get("cancelled", 0),
            "footpath_pending": footpath_pending,
            "free_parking_spots": free_spots,
            "total_parking_spots": total_spots,
            "mock_data": True,
        }
    finally:
        conn.close()


@router.get("/heatmap")
def get_heatmap():
    """Return weighted points for Leaflet.heat plus zone totals."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT z.id, z.code, z.name, z.location, z.zone_type, z.lat, z.lng,
                   COUNT(CASE WHEN v.status IN ('approved', 'pending') THEN 1 END) AS weight,
                   COUNT(CASE WHEN v.status = 'approved' THEN 1 END) AS approved_count,
                   COUNT(CASE WHEN v.status = 'pending' THEN 1 END) AS pending_count,
                   COUNT(CASE WHEN v.status = 'cancelled' THEN 1 END) AS cancelled_count
            FROM zones z
            LEFT JOIN violations v ON v.zone_id = z.id
            GROUP BY z.id
            ORDER BY weight DESC
            """
        ).fetchall()
        zones = [dict(r) for r in rows]
        points = [
            {
                "lat": z["lat"],
                "lng": z["lng"],
                "intensity": max(0.25, float(z["weight"])) if z["weight"] > 0 else 0.1,
                "zone_code": z["code"],
                "zone_name": z["name"],
                "zone_type": z["zone_type"],
                "weight": z["weight"],
            }
            for z in zones
        ]
        return {"points": points, "zones": zones, "mock_data": True}
    finally:
        conn.close()


@router.get("/report/weekly")
def get_weekly_report():
    """Summarize last 7 days for the municipality planning page."""
    cutoff = (datetime.now(NPT) - timedelta(days=7)).isoformat(timespec="seconds")
    conn = get_connection()
    try:
        totals_rows = conn.execute(
            "SELECT status, COUNT(*) AS cnt FROM violations WHERE created_at >= ? GROUP BY status",
            (cutoff,),
        ).fetchall()
        totals = {r["status"]: r["cnt"] for r in totals_rows}

        by_zone = [
            dict(r)
            for r in conn.execute(
                """
                SELECT z.code, z.name, z.location, z.zone_type,
                       COUNT(v.id) AS total_events,
                       COUNT(CASE WHEN v.status = 'approved' THEN 1 END) AS approved,
                       COUNT(CASE WHEN v.status = 'pending' THEN 1 END) AS pending,
                       COUNT(CASE WHEN v.status = 'cancelled' THEN 1 END) AS cancelled,
                       COUNT(CASE WHEN v.status = 'rejected' THEN 1 END) AS rejected
                FROM zones z
                LEFT JOIN violations v ON v.zone_id = z.id AND v.created_at >= ?
                GROUP BY z.id
                ORDER BY approved DESC, total_events DESC
                """,
                (cutoff,),
            ).fetchall()
        ]

        by_type = [
            dict(r)
            for r in conn.execute(
                """
                SELECT zone_type, COUNT(*) AS total,
                       COUNT(CASE WHEN status = 'approved' THEN 1 END) AS approved
                FROM violations
                WHERE created_at >= ?
                GROUP BY zone_type
                ORDER BY total DESC
                """,
                (cutoff,),
            ).fetchall()
        ]

        repeat_offenders = [
            dict(r)
            for r in conn.execute(
                """
                SELECT v.plate,
                       COALESCE(o.full_name, 'Unregistered') AS owner_name,
                       COUNT(*) AS approved_count
                FROM violations v
                LEFT JOIN owners o ON o.id = v.owner_id
                WHERE v.status = 'approved'
                GROUP BY v.plate
                HAVING approved_count >= 2
                ORDER BY approved_count DESC
                LIMIT 10
                """
            ).fetchall()
        ]

        return {
            "window_days": 7,
            "generated_at": datetime.now(NPT).isoformat(timespec="seconds"),
            "cutoff": cutoff,
            "totals": {
                "total": sum(totals.values()),
                "approved": totals.get("approved", 0),
                "pending": totals.get("pending", 0),
                "warning": totals.get("warning", 0),
                "cancelled": totals.get("cancelled", 0),
                "rejected": totals.get("rejected", 0),
            },
            "by_zone": by_zone,
            "by_type": by_type,
            "repeat_offenders": repeat_offenders,
            "mock_data": True,
        }
    finally:
        conn.close()
