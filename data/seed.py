"""Seed the Park Prahari SQLite database with Kathmandu sample data.

Run with:
    python -m data.seed
    python -m data.seed --reset
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

# Allow running directly as `python data/seed.py`
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.db import get_connection, init_db
from backend.services.nepal import ad_to_bs_dict, get_default_fine_npr, normalise_plate
from backend.services.notifications import build_warning_parts
from backend.services.parking import find_nearest_free_spots, haversine_meters

# Nepal Standard Time (+05:45)
NPT = timezone(timedelta(hours=5, minutes=45))


def iso_hours_ago(hours: float) -> str:
    return (datetime.now(NPT) - timedelta(hours=hours)).isoformat(timespec="seconds")


# 10 owners with Nepali-style plates
MOCK_OWNERS = [
    ("Ba 1 Pa 2345", "बा १ प २३४५", "Aarav Shrestha", "+977-9800000101", "bike"),
    ("Ba 2 Pa 4480", "बा २ प ४४८०", "Sita Maharjan", "+977-9800000102", "scooter"),
    ("Ba 92 Pa 6712", "बा ९२ प ६७१२", "Bikash Tamang", "+977-9800000103", "bike"),
    ("Ba 1 Cha 5521", "बा १ च ५५२१", "Nisha Gurung", "+977-9800000104", "car"),
    ("Bagmati 02-018 Pa 3341", "बागमती ०२-०१८ प ३३४१", "Rohan Thapa", "+977-9800000105", "scooter"),
    ("Ba 88 Pa 9044", "बा ८८ प ९०४४", "Priya Adhikari", "+977-9800000106", "scooter"),
    ("Ba 4 Pa 6678", "बा ४ प ६६७८", "Suman Karki", "+977-9800000107", "bike"),
    ("Ba 15 Cha 7790", "बा १५ च ७७९०", "Anjali Rai", "+977-9800000108", "car"),
    ("Ba 74 Pa 8814", "बा ७४ प ८८१४", "Dipesh Joshi", "+977-9800000109", "scooter"),
    ("Ba 21 Pa 9900", "बा २१ प ९९००", "Kavita Sharma", "+977-9800000110", "bike"),
    ("BA 69 PA 2648", "बा ६९ प २६४८", "Bipan Shrestha", "+977-9800000111", "bike"),
    ("001 PA 2915", "००१ प २९१५", "Biraj Bhusal", "+977-9800000112", "bike"),
    ("KMI 77EV", "", "Baibhav Dhital", "+977-9800000113", "car"),
]

# 35 parking spots across Kathmandu Valley
MOCK_PARKING_SPOTS = [
    ("P01", "Thamel Mandala Parking", "Thamel", "open lot", 27.7154, 85.3123, 80, 24, 1, "NPR 25/hr"),
    ("P02", "Thamel Saat Ghumti Bay", "Thamel", "street bay", 27.7168, 85.3106, 35, 0, 0, "NPR 20/hr"),
    ("P03", "New Road Bishal Bazar Lot", "New Road", "basement", 27.7041, 85.3131, 100, 18, 1, "NPR 20/hr"),
    ("P04", "New Road Gate Side Bay", "New Road", "street bay", 27.7034, 85.3144, 40, 0, 0, "NPR 20/hr"),
    ("P05", "Durbar Marg Plaza Basement", "Durbar Marg", "basement", 27.7118, 85.3166, 60, 0, 0, "NPR 30/hr"),
    ("P06", "Durbar Marg Royal Bay", "Durbar Marg", "street bay", 27.7131, 85.3174, 45, 11, 1, "NPR 30/hr"),
    ("P07", "Ason Annapurna Open Lot", "Ason", "open lot", 27.7079, 85.3129, 30, 6, 1, "NPR 20/hr"),
    ("P08", "Indra Chowk Inner Bay", "Indra Chowk", "street bay", 27.7061, 85.3106, 25, 0, 0, "NPR 15/hr"),
    ("P09", "Putalisadak Star Mall Basement", "Putalisadak", "mall", 27.7050, 85.3205, 110, 28, 1, "NPR 25/hr"),
    ("P10", "Putalisadak Chowk Lot", "Putalisadak", "open lot", 27.7036, 85.3222, 50, 14, 1, "NPR 20/hr"),
    ("P11", "Kamaladi Rising Mall Parking", "Kamaladi", "mall", 27.7098, 85.3210, 120, 34, 1, "NPR 25/hr"),
    ("P12", "Kamaladi Heritage Bay", "Kamaladi", "street bay", 27.7107, 85.3232, 35, 9, 1, "NPR 20/hr"),
    ("P13", "New Baneshwor NB Center Lot", "Baneshwor", "mall", 27.6915, 85.3420, 95, 29, 1, "NPR 20/hr"),
    ("P14", "Baneshwor Eyeplex Basement", "Baneshwor", "basement", 27.6889, 85.3358, 85, 0, 0, "NPR 25/hr"),
    ("P15", "Maitighar Mandala Open Lot", "Maitighar", "open lot", 27.6941, 85.3214, 70, 21, 1, "NPR 20/hr"),
    ("P16", "Teku Hospital Corner Lot", "Teku", "open lot", 27.6956, 85.3052, 65, 19, 1, "NPR 15/hr"),
    ("P17", "Kalimati Market Open Lot", "Kalimati", "open lot", 27.6989, 85.2981, 90, 22, 1, "NPR 15/hr"),
    ("P18", "Kalanki Chowk Basement", "Kalanki", "basement", 27.6934, 85.2816, 110, 31, 1, "NPR 20/hr"),
    ("P19", "Kalanki Bhatbhateni Mall", "Kalanki", "mall", 27.6918, 85.2848, 130, 40, 1, "NPR 20/hr"),
    ("P20", "Koteshwor Chowk Lot", "Koteshwor", "open lot", 27.6782, 85.3497, 80, 15, 1, "NPR 15/hr"),
    ("P21", "Koteshwor Bhatbhateni Mall", "Koteshwor", "mall", 27.6797, 85.3461, 100, 0, 0, "NPR 20/hr"),
    ("P22", "Balkhu Ring Road Lot", "Balkhu", "open lot", 27.6845, 85.2974, 75, 27, 1, "NPR 15/hr"),
    ("P23", "Lagankhel Buspark Lot", "Lagankhel", "open lot", 27.6675, 85.3210, 90, 16, 1, "NPR 15/hr"),
    ("P24", "Patan Durbar Square Bay", "Patan", "street bay", 27.6728, 85.3256, 40, 8, 1, "NPR 20/hr"),
    ("P25", "Patan Mangal Bazar Lot", "Patan", "open lot", 27.6711, 85.3237, 45, 0, 0, "NPR 20/hr"),
    ("P26", "Jawalakhel Zoo Road Lot", "Jawalakhel", "open lot", 27.6733, 85.3137, 85, 23, 1, "NPR 20/hr"),
    ("P27", "Baluwatar Bhatbhateni Mall", "Baluwatar", "mall", 27.7219, 85.3292, 110, 33, 1, "NPR 20/hr"),
    ("P28", "Baluwatar Chowk Bay", "Baluwatar", "street bay", 27.7243, 85.3316, 30, 7, 1, "NPR 20/hr"),
    ("P29", "Lazimpat Hotel Corridor Lot", "Lazimpat", "basement", 27.7212, 85.3193, 65, 17, 1, "NPR 25/hr"),
    ("P30", "Chabahil KL Tower Mall", "Chabahil", "mall", 27.7171, 85.3490, 120, 36, 1, "NPR 20/hr"),
    ("P31", "Boudha Stupa Gate Lot", "Boudha", "open lot", 27.7205, 85.3612, 95, 20, 1, "NPR 20/hr"),
    ("P32", "Maharajgunj Teaching Hosp. Lot", "Maharajgunj", "open lot", 27.7361, 85.3302, 140, 26, 1, "NPR 20/hr"),
    ("P33", "Bagbazar Campus Side Bay", "Bagbazar", "street bay", 27.7055, 85.3177, 40, 0, 0, "NPR 15/hr"),
    ("P34", "Tripureshwor UWTC Basement", "Tripureshwor", "mall", 27.6947, 85.3125, 115, 29, 1, "NPR 25/hr"),
    ("P35", "Sundhara Dharahara / Civil Mall", "Sundhara", "basement", 27.7009, 85.3119, 150, 42, 1, "NPR 20/hr"),
]

# 6 no-parking & footpath hotspot locations across Kathmandu Valley
MOCK_ZONES = [
    ("Z1", "New Road Gate Curb", "New Road, Kathmandu", "no_parking", 10, 27.7036, 85.3124),
    ("Z2", "Thamel Main Road Curb", "Thamel, Kathmandu", "no_parking", 10, 27.7151, 85.3118),
    ("Z3", "Putalisadak Chowk Footpath", "Putalisadak, Kathmandu", "footpath", 10, 27.7045, 85.3212),
    ("Z4", "Ason Market Footpath", "Ason, Kathmandu", "footpath", 10, 27.7076, 85.3124),
    ("Z5", "New Baneshwor Crossing", "Baneshwor, Kathmandu", "no_parking", 10, 27.6908, 85.3414),
    ("Z6", "Lagankhel Buspark Footpath", "Lagankhel, Lalitpur", "footpath", 10, 27.6669, 85.3221),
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

        for plate, plate_ne, name, phone, vtype in MOCK_OWNERS:
            pkey = normalise_plate(plate)
            conn.execute(
                """
                INSERT OR IGNORE INTO owners
                    (plate, plate_key, plate_en, plate_ne, full_name, phone, vehicle_type, is_mock, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (plate, pkey, plate, plate_ne, name, phone, vtype, now_str),
            )

        for code, name, area, spot_type, lat, lng, cap, free_s, is_free, fee in MOCK_PARKING_SPOTS:
            addr = f"{area}, Kathmandu Valley"
            conn.execute(
                """
                INSERT OR IGNORE INTO parking_spots
                    (code, name, area, address, type, lat, lng, capacity, free_spots, is_free, fee_note, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (code, name, area, addr, spot_type, lat, lng, cap, free_s, is_free, fee, now_str),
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

        existing = conn.execute("SELECT COUNT(*) FROM violations").fetchone()[0]
        if existing == 0:
            owner_map = {
                row["plate_key"]: (row["id"], row["plate"])
                for row in conn.execute("SELECT id, plate, plate_key FROM owners").fetchall()
            }
            zone_map = {
                row["code"]: dict(row)
                for row in conn.execute("SELECT * FROM zones").fetchall()
            }
            spot_map = {
                row["code"]: dict(row)
                for row in conn.execute("SELECT * FROM parking_spots").fetchall()
            }
            fine_npr = get_default_fine_npr()

            history = [
                ("Ba 1 Pa 2345", "Z1", "P03", 180, "approved", 132, "Blocked entrance during rush hour"),
                ("Ba 1 Pa 2345", "Z4", "P07", 390, "approved", 84, "Bike parked across footpath in Ason"),
                ("Ba 1 Pa 2345", "Z3", "P09", 90, "approved", 30, "Left bike on footpath ramp"),
                ("Ba 2 Pa 4480", "Z3", "P09", 90, "approved", 120, "Scooter blocking pedestrian walkway"),
                ("Ba 92 Pa 6712", "Z2", "P01", 110, "approved", 110, "Stayed past warning countdown"),
                ("Ba 92 Pa 6712", "Z4", "P07", 390, "approved", 52, "Footpath blocked near Ason chowk"),
                ("Ba 1 Cha 5521", "Z1", "P03", 180, "approved", 96, "Car stayed inside no-parking curb"),
                ("Bagmati 02-018 Pa 3341", "Z3", "P09", 90, "approved", 70, "Scooter on footpath"),
                ("Ba 88 Pa 9044", "Z5", "P13", 105, "approved", 60, "Parked too long near Baneshwor crossing"),
                ("Ba 4 Pa 6678", "Z2", "P01", 110, "approved", 44, "Repeated stop in Thamel no-parking zone"),
                ("Ba 15 Cha 7790", "Z1", "P03", 180, "approved", 26, "Stayed past grace timer"),
                ("Ba 74 Pa 8814", "Z4", "P07", 390, "approved", 18, "Scooter blocking footpath"),
                ("Ba 1 Pa 2345", "Z6", "P23", 130, "approved", 40, "Bike parked on Lagankhel footpath"),
                ("Ba 92 Pa 6712", "Z6", "P23", 130, "approved", 22, "Footpath blocked near Lagankhel buspark"),
                ("Ba 21 Pa 9900", "Z5", "P13", 105, "cancelled", 14, "Moved within warning timer — auto-cancelled"),
                ("Ba 4 Pa 6678", "Z1", "P03", 180, "rejected", 9, "Officer rejected: brief drop-off"),
                ("Ba 1 Pa 2345", "Z1", "P03", 180, "pending", 0.6, "Pending bike alert"),
                ("Ba 2 Pa 4480", "Z3", "P09", 90, "pending", 0.2, "Pending footpath blocked alert"),
            ]

            for plate, zcode, scode, _, status, h_ago, note in history:
                pkey = normalise_plate(plate)
                oid, pdisplay = owner_map[pkey]
                z = zone_map[zcode]
                s = spot_map[scode]
                dist_m = haversine_meters(z["lat"], z["lng"], s["lat"], s["lng"])
                nearest_5 = find_nearest_free_spots(conn, z["lat"], z["lng"], limit=5)
                s_with_dist = {**s, "distance_m": dist_m}
                created = iso_hours_ago(h_ago)
                date_bs = ad_to_bs_dict(created)["bs_en"]
                prior_count = conn.execute(
                    "SELECT COUNT(*) FROM violations WHERE plate_key = ? AND status = 'approved'",
                    (pkey,),
                ).fetchone()[0]
                parts = build_warning_parts(
                    plate=pdisplay,
                    zone_name=z["name"],
                    zone_type=z["zone_type"],
                    warn_seconds=z["warn_seconds"],
                    nearest_spot=s_with_dist,
                    nearest_spots=nearest_5,
                    repeat_count=prior_count,
                    fine_npr=fine_npr,
                )
                resolved = iso_hours_ago(max(0, h_ago - 0.1)) if status in ("approved", "rejected", "cancelled") else None
                escalated = iso_hours_ago(max(0, h_ago - 0.01)) if status in ("pending", "approved", "rejected") else None
                conn.execute(
                    """
                    INSERT INTO violations (
                        plate, plate_key, owner_id, zone_id, zone_type, status, warn_seconds,
                        fine_npr, photo_path, suggested_spot_id, suggested_distance_m,
                        sms_preview, sms_preview_ne, sms_preview_en,
                        telegram_sent, telegram_status, repeat_count, source, note,
                        created_at, date_bs, warned_at, escalated_at, resolved_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'seed', ?, 'seed', ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pdisplay,
                        pkey,
                        oid,
                        z["id"],
                        z["zone_type"],
                        status,
                        z["warn_seconds"],
                        fine_npr,
                        None,
                        s["id"],
                        dist_m,
                        parts["bilingual"],
                        parts["ne"],
                        parts["en"],
                        prior_count,
                        note,
                        created,
                        date_bs,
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
    parser = argparse.ArgumentParser(description="Seed Park Prahari SQLite database")
    parser.add_argument("--reset", action="store_true", help="Clear existing rows before seeding")
    args = parser.parse_args()
    seed_database(reset=args.reset)
