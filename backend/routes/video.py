"""Backend endpoints for the Check a Video 7-step interactive pipeline."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import uuid

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from backend.db import PROJECT_ROOT, get_connection, normalize_plate
from backend.routes.violations import fetch_violation_row
from backend.services.nepal import ad_to_bs_dict, format_plate_display, get_default_fine_npr
from backend.services.notifications import build_warning_parts, send_telegram_message
from backend.services.parking import find_nearest_free_spot, get_repeat_offender_count, haversine_meters
from detection.video_pipeline import analyze_video_pipeline, inspect_video
from detection.zones import Zone, load_zones

router = APIRouter(prefix="/api/video", tags=["video"])
NPT = timezone(timedelta(hours=5, minutes=45))

VIDEOS_DIR = PROJECT_ROOT / "data" / "videos"
UPLOADS_DIR = PROJECT_ROOT / "uploads"
TEMP_VIDEO_DIR = UPLOADS_DIR / "videos"
ALLOWED_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}


def _default_polygon(zone_type: str = "no_parking") -> list[list[float]]:
    zones = load_zones()
    for z in zones:
        if z.zone_type == zone_type:
            return [[round(x, 4), round(y, 4)] for x, y in z.polygon]
    if zones:
        return [[round(x, 4), round(y, 4)] for x, y in zones[0].polygon]
    return [[0.1, 0.52], [0.9, 0.52], [0.92, 0.92], [0.08, 0.92]]


def _find_job_video(job_id: str) -> Path:
    matches = list(TEMP_VIDEO_DIR.glob(f"{job_id}.*"))
    if not matches:
        raise HTTPException(status_code=404, detail="Uploaded video job not found. Please upload again.")
    return matches[0]


@router.get("/samples")
def list_sample_videos():
    """List sample videos placed in data/videos/ plus default polygons."""
    VIDEOS_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(
        f.name for f in VIDEOS_DIR.iterdir()
        if f.is_file() and f.suffix.lower() in ALLOWED_EXTS
    )
    return {
        "samples": files,
        "default_polygons": {
            "no_parking": _default_polygon("no_parking"),
            "footpath": _default_polygon("footpath"),
        },
        "default_fine_npr": get_default_fine_npr(),
        "fine_is_placeholder": True,
    }


@router.post("/upload")
async def upload_or_select_video(
    file: UploadFile | None = File(default=None),
    sample_name: str | None = Form(default=None),
):
    """Step 1: Save an uploaded video (or pick a sample from data/videos/) and extract frame 0."""
    TEMP_VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    job_id = f"vid_{uuid.uuid4().hex[:10]}"

    if file is not None and file.filename:
        ext = Path(file.filename).suffix.lower()
        if ext not in ALLOWED_EXTS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported video format '{ext}'. Use mp4, mov, avi, mkv, or webm.",
            )
        dest = TEMP_VIDEO_DIR / f"{job_id}{ext}"
        with dest.open("wb") as out:
            shutil.copyfileobj(file.file, out)
        display_name = file.filename
    elif sample_name:
        safe_name = Path(sample_name).name
        src = VIDEOS_DIR / safe_name
        if not src.exists():
            raise HTTPException(status_code=404, detail=f"Sample video '{safe_name}' not found in data/videos/")
        dest = TEMP_VIDEO_DIR / f"{job_id}{src.suffix.lower()}"
        shutil.copy2(src, dest)
        display_name = safe_name
    else:
        raise HTTPException(status_code=400, detail="Please upload a video file or select a sample video.")

    preview_path = UPLOADS_DIR / f"{job_id}_frame0.jpg"
    try:
        meta = inspect_video(dest, preview_path)
    except Exception as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc))

    return {
        "job_id": job_id,
        "filename": display_name,
        "first_frame_url": f"/uploads/{preview_path.name}",
        "metadata": meta,
        "default_polygons": {
            "no_parking": _default_polygon("no_parking"),
            "footpath": _default_polygon("footpath"),
        },
    }


class AnalyzeVideoRequest(BaseModel):
    job_id: str
    zone_code: str = "Z1"
    zone_type: str | None = None
    polygon: list[list[float]] | None = None
    sample_fps: float = Field(default=3.0, ge=1.0, le=5.0)
    min_seconds: float = Field(default=2.0, ge=0.0, le=60.0)


@router.post("/analyze")
def analyze_video(body: AnalyzeVideoRequest):
    """Steps 2–4 (+ initial Steps 5–7 preview): sample frames, run YOLO + zone check + EasyOCR."""
    video_path = _find_job_video(body.job_id)

    conn = get_connection()
    try:
        zrow = conn.execute(
            "SELECT * FROM zones WHERE UPPER(code) = UPPER(?)", (body.zone_code.strip(),)
        ).fetchone()
        if not zrow:
            raise HTTPException(status_code=404, detail="Zone not found")
        ztype = body.zone_type if body.zone_type in ("no_parking", "footpath") else zrow["zone_type"]
        poly = body.polygon if body.polygon and len(body.polygon) >= 3 else _default_polygon(ztype)

        zone = Zone(
            code=zrow["code"],
            name=zrow["name"],
            zone_type=ztype,
            warn_seconds=int(zrow["warn_seconds"]),
            polygon=[(float(p[0]), float(p[1])) for p in poly],
        )

        result = analyze_video_pipeline(
            video_path=video_path,
            zone=zone,
            out_dir=UPLOADS_DIR,
            job_id=body.job_id,
            sample_fps=body.sample_fps,
            min_seconds=body.min_seconds,
        )

        # Build URLs for the frontend pipeline UI
        result["detection_frame_url"] = (
            f"/uploads/{result['detection_frame_file']}" if result["detection_frame_file"] else None
        )
        result["plate_crop_url"] = (
            f"/uploads/{result['plate_crop_file']}" if result["plate_crop_file"] else None
        )
        result["evidence_photo_url"] = (
            f"/uploads/{result['evidence_file']}" if result["evidence_file"] else None
        )
        result["zone"] = dict(zrow)
        result["zone"]["zone_type"] = ztype

        # Step 5 preview if OCR got a plate
        owner_lookup = None
        repeat_count = 0
        if result["ocr_plate"]:
            key = normalize_plate(result["ocr_plate"])
            orow = conn.execute("SELECT * FROM owners WHERE plate_key = ?", (key,)).fetchone()
            repeat_count = get_repeat_offender_count(conn, key)
            if orow:
                owner_lookup = dict(orow)

        # Step 7 preview: nearest free parking spots ranked with distance
        ranked_spots = []
        for s in conn.execute("SELECT * FROM parking_spots").fetchall():
            sd = dict(s)
            sd["distance_m"] = haversine_meters(zrow["lat"], zrow["lng"], s["lat"], s["lng"])
            ranked_spots.append(sd)
        ranked_spots.sort(key=lambda item: (0 if item["is_free"] else 1, item["distance_m"]))
        nearest_free = next((s for s in ranked_spots if s["is_free"]), None)

        fine_npr = get_default_fine_npr()
        preview_plate = result["ocr_plate"] or "Ba 1 Pa 2345"
        warn_parts = build_warning_parts(
            plate=preview_plate,
            zone_name=zrow["name"],
            zone_type=ztype,
            warn_seconds=int(zrow["warn_seconds"]),
            nearest_spot=nearest_free,
            repeat_count=repeat_count,
            fine_npr=fine_npr,
        )

        result["owner"] = owner_lookup
        result["owner_found"] = owner_lookup is not None
        result["repeat_count"] = repeat_count
        result["nearest_free"] = nearest_free
        result["parking_options"] = ranked_spots[:4]
        result["warning_preview"] = warn_parts
        result["fine_npr"] = fine_npr
        result["fine_is_placeholder"] = True
        return result
    finally:
        conn.close()


class ConfirmVideoRequest(BaseModel):
    job_id: str
    plate: str = Field(min_length=2, max_length=40)
    zone_code: str = "Z1"
    zone_type: str | None = None
    photo_url: str | None = None
    note: str | None = None
    warn_seconds: int | None = Field(default=None, ge=0, le=600)


@router.post("/confirm", status_code=201)
def confirm_video_violation(body: ConfirmVideoRequest):
    """Steps 5–7 final submit: look up owner, send Telegram (or SMS preview), save violation to dashboard."""
    plate_key = normalize_plate(body.plate)
    plate_display = format_plate_display(body.plate)
    conn = get_connection()
    try:
        zrow = conn.execute(
            "SELECT * FROM zones WHERE UPPER(code) = UPPER(?)", (body.zone_code.strip(),)
        ).fetchone()
        if not zrow:
            raise HTTPException(status_code=404, detail="Zone not found")

        ztype = body.zone_type if body.zone_type in ("no_parking", "footpath") else zrow["zone_type"]
        owner = conn.execute("SELECT * FROM owners WHERE plate_key = ?", (plate_key,)).fetchone()
        if not owner:
            raise HTTPException(
                status_code=404,
                detail=(
                    "No vehicle found in the database for this number plate / "
                    "यो नम्बर प्लेट डाटाबेसमा फेला परेन"
                ),
            )
        owner_id = owner["id"]
        plate_display = owner["plate"]

        repeat_count = get_repeat_offender_count(conn, plate_key)
        nearest_free = find_nearest_free_spot(conn, zrow["lat"], zrow["lng"])
        spot_id = nearest_free["id"] if nearest_free else None
        dist_m = nearest_free["distance_m"] if nearest_free else None

        ranked_spots = []
        for s in conn.execute("SELECT * FROM parking_spots").fetchall():
            sd = dict(s)
            sd["distance_m"] = haversine_meters(zrow["lat"], zrow["lng"], s["lat"], s["lng"])
            ranked_spots.append(sd)
        ranked_spots.sort(key=lambda item: (0 if item["is_free"] else 1, item["distance_m"]))

        warn_s = body.warn_seconds if body.warn_seconds is not None else int(zrow["warn_seconds"])
        fine_npr = get_default_fine_npr()
        warn_parts = build_warning_parts(
            plate=plate_display,
            zone_name=zrow["name"],
            zone_type=ztype,
            warn_seconds=warn_s,
            nearest_spot=nearest_free,
            repeat_count=repeat_count,
            fine_npr=fine_npr,
        )

        # Send real Telegram warning if token + owner chat_id are configured
        target_chat_id = owner["telegram_chat_id"] if owner else None
        tg_sent, tg_status = send_telegram_message(target_chat_id, warn_parts["bilingual"])

        ts = datetime.now(NPT).isoformat(timespec="seconds")
        bs_info = ad_to_bs_dict(ts)
        safe_photo = body.photo_url if (body.photo_url or "").startswith("/uploads/") else None

        cur = conn.execute(
            """
            INSERT INTO violations (
                track_id, plate, plate_key, owner_id, zone_id, zone_type, status, warn_seconds,
                fine_npr, photo_path, suggested_spot_id, suggested_distance_m,
                sms_preview, sms_preview_ne, sms_preview_en,
                telegram_sent, telegram_status, repeat_count,
                source, note, created_at, date_bs, warned_at, escalated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'video', ?, ?, ?, ?, ?)
            """,
            (
                body.job_id,
                plate_display,
                plate_key,
                owner_id,
                zrow["id"],
                ztype,
                warn_s,
                fine_npr,
                safe_photo,
                spot_id,
                dist_m,
                warn_parts["bilingual"],
                warn_parts["ne"],
                warn_parts["en"],
                int(tg_sent),
                tg_status,
                repeat_count,
                body.note or "Created from Check a Video pipeline (demo)",
                ts,
                bs_info["bs_en"],
                ts,
                ts,
            ),
        )
        conn.commit()
        violation = fetch_violation_row(conn, cur.lastrowid)
        return {
            "violation": violation,
            "owner_found": owner is not None,
            "owner": dict(owner) if owner else None,
            "warning": warn_parts,
            "telegram_sent": tg_sent,
            "telegram_status": tg_status,
            "nearest_free": nearest_free,
            "parking_options": ranked_spots[:4],
            "date_bs": bs_info,
            "fine_npr": fine_npr,
            "fine_is_placeholder": True,
        }
    finally:
        conn.close()
