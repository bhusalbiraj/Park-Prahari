"""Seed the Park Prahari SQLite database with mock Kathmandu data.

Run with:
    python3 -m data.seed
    python3 -m data.seed --reset
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

# Allow running directly as `python3 data/seed.py`
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.db import get_connection, init_db, normalize_plate

# Nepal Standard Time (+05:45) for readable mock timestamps
NPT = timezone(timedelta(hours=5, minutes=45))


def iso_hours_ago(hours: float) -> str:
    return (datetime.now(NPT) - timedelta(hours=hours)).isoformat(timespec="seconds")


# 10 clearly fake owners with fake phone numbers (980000xxxx)
MOCK_OWNERS = [
    ("BA 01 PA 1001", "Aarav Shrestha (Mock)", "+977-9800000101", "car"),
    ("BA 01 PA 1002", "Sita Maharjan (Mock)", "+977-9800000102", "motorcycle"),
    ("BA 02 CHA 2045", "Bikash Tamang (Mock)", "+977-9800000103", "car"),
    ("BA 03 JHA 3312", "Nisha Gurung (Mock)", "+977-9800000104", "suv"),
    ("BA 02 PA 4480", "Rohan Thapa (Mock)", "+977-9800000105", "motorcycle"),
    ("BA 01 KHA 5521", "Priya Adhikari (Mock)", "+977-9800000106", "van"),
    ("BA 04 PA 6678", "Suman Karki (Mock)", "+977-9800000107", "car"),
    ("BA 01 CHA 7790", "Anjali Rai (Mock)", "+977-9800000108", "car"),
    ("BA 02 KHA 8814", "Dipesh Joshi (Mock)", "+977-9800000109", "scooter"),
    ("BA 01 PA 9900", "Kavita Sharma (Mock)", "+977-9800000110", "car"),
]

# 5 legal parking spots in central Kathmandu
MOCK_PARKING_SPOTS = [
    (
        "P1",
        "Dharahara Underground Parking",
        "Sundhara, Kathmandu",
        27.7009,
        85.3119,
        120,
        1,
        "Rs 20/hr (mock)",
    ),
    (
        "P2",
        "Durbar Marg Smart Lot",
        "Durbar Marg, Kathmandu",
        27.7114,
        85.3176,
        60,
        1,
        "Rs 25/hr (mock)",
    ),
    (
        "P3",
        "Ratnapark East Side Lot",
        "Ratnapark, Kathmandu",
        27.7061,
        85.3156,
        80,
        0,
        "Rs 15/hr (mock)",
    ),
    (
        "P4",
        "Putalisadak Star Mall Lot",
        "Putalisadak, Kathmandu",
        27.7037,
        85.3221,
        45,
        1,
        "Rs 20/hr (mock)",
    ),
    (
        "P5",
        "Thamel Chhaya Center Lot",
        "Thamel, Kathmandu",
        27.7155,
        85.3114,
        90,
        1,
        "Rs 30/hr (mock)",
    ),
]

# 5 enforcement zones covering all 3 zone types
MOCK_ZONES = [
    (
        "Z1",
        "New Road Gate Curb",
        "New Road, Kathmandu",
        "no_parking",
        10,
        27.7032,
        85.3116,
    ),
    (
        "Z2",
        "Bir Hospital Ambulance Lane",
        "Mahabouddha, Kathmandu",
        "ambulance_lane",
        0,
        27.7049,
        85.3137,
    ),
    (
        "Z3",
        "Putalisadak Chowk Footpath",
        "Putalisadak, Kathmandu",
        "footpath",
        10,
        27.7045,
        85.3212,
    ),
    (
        "Z4",
        "Durbar Marg South Curb",
        "Durbar Marg, Kathmandu",
        "no_parking",
        10,
        27.7102,
        85.3179,
    ),
    (
        "Z5",
        "Asan Market Footpath",
        "Asan, Kathmandu",
        "footpath",
        10,
        27.7076,
        85.3124,
    ),
]


def seed_database(reset: bool = False) -> None:
    db_path = init_db()
    conn = get_connection(db_path)
    try:
        if reset:
            conn.executescript(
                """
                DELETE FROM violations;
                DELETE FROM zones;
                DELETE FROM parking_spots;
                DELETE FROM owners;
                DELETE FROM sqlite_sequence;
                """
            )

        now_str = iso_hours_ago(0)

        for plate, name, phone, vtype in MOCK_OWNERS:
            conn.execute(
                """
                INSERT OR IGNORE INTO owners (plate, full_name, phone, vehicle_type, is_mock, created_at)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                (normalize_plate(plate), name, phone, vtype, now_str),
            )

        for code, name, addr, lat, lng, cap, is_free, fee in MOCK_PARKING_SPOTS:
            conn.execute(
                """
                INSERT OR IGNORE INTO parking_spots
                    (code, name, address, lat, lng, capacity, is_free, fee_note, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (code, name, addr, lat, lng, cap, is_free, fee, now_str),
            )

        for code, name, loc, ztype, warn_s, lat, lng in MOCK_ZONES:
            conn.execute(
                """
                INSERT OR IGNORE INTO zones
                    (code, name, location, zone_type, warn_seconds, lat, lng, active)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (code, name, loc, ztype, warn_s, lat, lng),
            )

        # Only add sample violation history when the table is empty
        existing = conn.execute("SELECT COUNT(*) FROM violations").fetchone()[0]
        if existing == 0:
            owner_map = {
                row["plate"]: row["id"]
                for row in conn.execute("SELECT id, plate FROM owners").fetchall()
            }
            zone_map = {
                row["code"]: (row["id"], row["zone_type"], row["warn_seconds"])
                for row in conn.execute("SELECT id, code, zone_type, warn_seconds FROM zones").fetchall()
            }
            spot_map = {
                row["code"]: row["id"]
                for row in conn.execute("SELECT id, code FROM parking_spots").fetchall()
            }

            # (plate, zone_code, spot_code, dist_m, status, hours_ago, note)
            history = [
                # Repeat offender demo data (BA 01 PA 1001 has 3 approved, BA 02 CHA 2045 has 2)
                ("BA 01 PA 1001", "Z1", "P1", 260, "approved", 132, "Blocked entrance during rush hour (mock)"),
                ("BA 01 PA 1001", "Z1", "P1", 260, "approved", 84, "Second stop in same no-parking curb (mock)"),
                ("BA 01 PA 1001", "Z3", "P4", 130, "approved", 30, "Parked across footpath ramp (mock)"),
                ("BA 02 CHA 2045", "Z2", "P1", 480, "approved", 110, "Instant alert: ambulance lane blocked (mock)"),
                ("BA 02 CHA 2045", "Z5", "P5", 890, "approved", 52, "Footpath obstruction near chowk (mock)"),
                ("BA 01 PA 1002", "Z3", "P4", 130, "approved", 120, "Two-wheeler on footpath (mock)"),
                ("BA 03 JHA 3312", "Z1", "P1", 260, "approved", 96, "Did not move after 10s grace warning (mock)"),
                ("BA 02 PA 4480", "Z3", "P4", 130, "approved", 70, "Footpath parking near bus stop (mock)"),
                ("BA 01 KHA 5521", "Z4", "P2", 140, "approved", 60, "Delivery van in no-parking zone (mock)"),
                ("BA 04 PA 6678", "Z2", "P1", 480, "approved", 44, "Ambulance lane cleared late (mock)"),
                ("BA 01 CHA 7790", "Z1", "P1", 260, "approved", 26, "Stayed past warning countdown (mock)"),
                ("BA 02 KHA 8814", "Z5", "P5", 890, "approved", 18, "Footpath blocked near Asan (mock)"),
                # One cancelled (good driver who moved in time) and one rejected (false positive)
                ("BA 01 PA 9900", "Z4", "P2", 140, "cancelled", 14, "Driver moved within 10s warning period (mock)"),
                ("BA 04 PA 6678", "Z4", "P2", 140, "rejected", 9, "Officer rejected: passenger drop-off glitch (mock)"),
                # Two pending violations ready for officer review on first load
                ("BA 01 PA 1001", "Z1", "P1", 260, "pending", 0.5, "Sample pending no-parking alert (mock)"),
                ("BA 02 CHA 2045", "Z2", "P1", 480, "pending", 0.2, "Sample urgent ambulance lane alert (mock)"),
            ]

            for plate, zcode, scode, dist_m, status, h_ago, note in history:
                zid, ztype, ws = zone_map[zcode]
                oid = owner_map[plate]
                sid = spot_map[scode]
                created = iso_hours_ago(h_ago)
                prior_count = conn.execute(
                    "SELECT COUNT(*) FROM violations WHERE plate = ? AND status = 'approved'",
                    (plate,),
                ).fetchone()[0]
                sms = (
                    f"[MOCK SMS] Park Prahari: {plate} detected in {ztype}. "
                    f"Nearest free spot: {scode} (~{dist_m}m). / "
                    f"कृपया तुरुन्तै सवारी सार्नुहोस्।"
                )
                resolved = iso_hours_ago(max(0, h_ago - 0.1)) if status in ("approved", "rejected", "cancelled") else None
                escalated = iso_hours_ago(max(0, h_ago - 0.01)) if status in ("pending", "approved", "rejected") else None
                conn.execute(
                    """
                    INSERT INTO violations (
                        plate, owner_id, zone_id, zone_type, status, warn_seconds,
                        photo_path, suggested_spot_id, suggested_distance_m,
                        sms_preview, telegram_sent, telegram_status,
                        repeat_count, source, note,
                        created_at, warned_at, escalated_at, resolved_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'mock_seed', ?, 'seed', ?, ?, ?, ?, ?)
                    """,
                    (
                        plate,
                        oid,
                        zid,
                        ztype,
                        status,
                        ws,
                        None,
                        sid,
                        dist_m,
                        sms,
                        prior_count,
                        note,
                        created,
                        created,
                        escalated,
                        resolved,
                    ),
                )

        conn.commit()
        counts = {
            t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("owners", "parking_spots", "zones", "violations")
        }
        print(f"Seeded {db_path}: {counts}")
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed Park Prahari mock SQLite database")
    parser.add_argument("--reset", action="store_true", help="Clear existing rows before seeding")
    args = parser.parse_args()
    seed_database(reset=args.reset)
