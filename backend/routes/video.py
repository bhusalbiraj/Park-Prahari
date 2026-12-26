"""Backend endpoints for the Check a Video 7-step interactive pipeline."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import threading
import time
import uuid

import cv2
from dotenv import load_dotenv
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from backend.db import PROJECT_ROOT, get_connection, normalize_plate
from backend.routes.violations import fetch_violation_row
from backend.services.nepal import ad_to_bs_dict, format_plate_display, get_default_fine_npr
from backend.services.notifications import build_warning_parts, send_telegram_message
from backend.services.parking import find_nearest_free_spots, get_repeat_offender_count
from backend.services.plate_match import match_plate_in_db
from detection.debug_utils import DebugStageWriter
from detection.model_preloader import get_models_status
from detection.plate_locator import relative_box_from_vehicle
from detection.plate_ocr import read_manual_plate_box
from detection.video_pipeline import analyze_video_pipeline, inspect_video
from detection.zones import Zone, load_zones

router = APIRouter(prefix="/api/video", tags=["video"])
NPT = timezone(timedelta(hours=5, minutes=45))

VIDEOS_DIR = PROJECT_ROOT / "data" / "videos"
UPLOADS_DIR = PROJECT_ROOT / "uploads"
TEMP_VIDEO_DIR = UPLOADS_DIR / "videos"
SAVED_ZONES_PATH = PROJECT_ROOT / "data" / "saved_zones.json"
SAVED_RESULTS_PATH = PROJECT_ROOT / "data" / "saved_results.json"
ALLOWED_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}
_JOB_FILENAMES: dict[str, str] = {}


def _default_polygon(zone_type: str = "no_parking") -> list[list[float]]:
    zones = load_zones()
    for z in zones:
        if z.zone_type == zone_type:
            return [[round(x, 4), round(y, 4)] for x, y in z.polygon]
    if zones:
        return [[round(x, 4), round(y, 4)] for x, y in zones[0].polygon]
    return [[0.1, 0.52], [0.9, 0.52], [0.92, 0.92], [0.08, 0.92]]


def _default_zone_list() -> list[dict]:
    zones = load_zones()
    out = []
    for z in zones:
        out.append(
            {
                "id": z.code,
                "code": z.code,
                "name": z.name,
                "zone_type": z.zone_type,
                "warn_minutes": round(z.warn_seconds / 60.0, 2),
                "warn_seconds": z.warn_seconds,
                "visible": True,
                "closed": True,
                "polygon": [[round(x, 4), round(y, 4)] for x, y in z.polygon],
            }
        )
    return out


def _read_saved_zone_presets() -> dict:
    if not SAVED_ZONES_PATH.exists():
        return {"presets": []}
    try:
        data = json.loads(SAVED_ZONES_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("presets"), list):
            return data
    except Exception:
        pass
    return {"presets": []}


def _write_saved_zone_presets(data: dict) -> None:
    SAVED_ZONES_PATH.parent.mkdir(parents=True, exist_ok=True)
    SAVED_ZONES_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _find_job_video(job_id: str) -> Path:
    matches = [p for p in TEMP_VIDEO_DIR.glob(f"{job_id}.*") if p.suffix.lower() in ALLOWED_EXTS]
    if not matches:
        raise HTTPException(status_code=404, detail="Uploaded video job not found. Please upload again.")
    return matches[0]


def _save_job_filename(job_id: str, filename: str) -> None:
    clean_name = Path(filename).name
    _JOB_FILENAMES[job_id] = clean_name
    try:
        meta_path = UPLOADS_DIR / f"{job_id}_meta.json"
        meta_path.write_text(json.dumps({"filename": clean_name}, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _get_job_filename(job_id: str) -> str:
    if job_id in _JOB_FILENAMES:
        return _JOB_FILENAMES[job_id]
    meta_path = UPLOADS_DIR / f"{job_id}_meta.json"
    if meta_path.exists():
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
            name = str(data.get("filename") or "")
            if name:
                _JOB_FILENAMES[job_id] = name
                return name
        except Exception:
            pass
    return ""


def _saved_results_enabled() -> bool:
    load_dotenv(PROJECT_ROOT / ".env", override=True)
    return os.getenv("SAVED_RESULTS", "0").strip() == "1"


def _lookup_saved_result(filename: str) -> dict | None:
    if not filename or not SAVED_RESULTS_PATH.exists():
        return None
    try:
        data = json.loads(SAVED_RESULTS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    base = Path(filename).name.lower()
    for key, val in data.items():
        if Path(str(key)).name.lower() == base and isinstance(val, dict):
            return val
    return None


def _build_saved_analysis_result(job_id: str, filename: str, entry: dict, conn, zrow) -> dict:
    plate = str(entry.get("plate") or "").strip()
    plate_ne = str(entry.get("plate_ne") or "").strip()
    vehicle_type = str(entry.get("vehicle_type") or "vehicle").strip()
    plate_key = normalize_plate(plate)

    owner_row = conn.execute("SELECT * FROM owners WHERE plate_key = ?", (plate_key,)).fetchone()
    owner_dict = dict(owner_row) if owner_row else None
    display_plate = owner_dict["plate"] if owner_dict else plate
    raw_text = plate_ne or display_plate
    repeat_count = get_repeat_offender_count(conn, plate_key)

    fuzzy_match = {
        "status": "auto_match" if owner_dict else "not_found",
        "score": 100.0 if owner_dict else 0.0,
        "engine": "saved",
        "normalized_plate": plate_key,
        "suggested_plate": display_plate if owner_dict else None,
        "suggested_plate_key": plate_key if owner_dict else None,
        "matched_owner": owner_dict,
        "repeat_count": repeat_count,
    }

    nearest_free_5 = find_nearest_free_spots(conn, zrow["lat"], zrow["lng"], limit=5)
    nearest_free = nearest_free_5[0] if nearest_free_5 else None
    fine_npr = get_default_fine_npr()
    warn_parts = build_warning_parts(
        plate=display_plate,
        zone_name=zrow["name"],
        zone_type="no_parking",
        warn_seconds=int(zrow["warn_seconds"]),
        nearest_spot=nearest_free,
        nearest_spots=nearest_free_5,
        repeat_count=repeat_count,
        fine_npr=fine_npr,
    )

    frame0 = f"{job_id}_frame0.jpg"
    frame0_url = f"/uploads/{frame0}" if (UPLOADS_DIR / frame0).exists() else None
    saved_frames_dir = PROJECT_ROOT / "data" / "saved_frames"

    saved_frame_rel = str(entry.get("frame_image") or "").strip()
    saved_frame_name = Path(saved_frame_rel).name if saved_frame_rel else f"{filename}.jpg"
    saved_frame_path = saved_frames_dir / saved_frame_name
    preview_url = f"/saved_frames/{saved_frame_name}" if saved_frame_path.exists() else frame0_url

    saved_crop_rel = str(entry.get("plate_crop_image") or "").strip()
    saved_crop_name = Path(saved_crop_rel).name if saved_crop_rel else f"{filename}_crop.jpg"
    saved_crop_path = saved_frames_dir / saved_crop_name
    crop_url = f"/saved_frames/{saved_crop_name}" if saved_crop_path.exists() else None

    box_source = str(entry.get("box_source") or "").strip().lower()
    raw_conf = entry.get("confidence")
    if box_source == "manual" or raw_conf is None:
        real_conf = None
    else:
        real_conf = round(float(raw_conf), 4)

    frame_time = float(entry.get("frame_time") or 0.0)
    zone_dict = dict(zrow)
    zone_dict["zone_type"] = "no_parking"

    return {
        "job_id": job_id,
        "filename": filename,
        "saved_result": True,
        "saved_result_label": "Saved result (not a live scan)",
        "box_source": box_source or ("manual" if real_conf is None else "detector"),
        "plate_box": entry.get("plate_box"),
        "cancelled": False,
        "full_video": False,
        "sampled_frames": 0,
        "sample_fps": 0,
        "detector_error": None,
        "ocr_available": True,
        "ocr_status_reason": "",
        "vehicle_count_in_key_frame": 1,
        "total_vehicle_hits": 1,
        "vehicle_type_counts": {vehicle_type: 1},
        "zone_hit_counts": {"FULL": 1},
        "matched_zone_code": zrow["code"],
        "matched_zone_name": "No-Parking Zone",
        "matched_zone_type": "no_parking",
        "detection_frame_file": saved_frame_name if saved_frame_path.exists() else (frame0 if frame0_url else ""),
        "detection_frame_url": preview_url,
        "detection_frame_time": frame_time,
        "offender_raw_frame_file": frame0 if frame0_url else "",
        "offender_raw_frame_url": frame0_url,
        "vehicle_in_zone": True,
        "offender_found": True,
        "offender_track_id": "saved",
        "offender_vehicle_type": vehicle_type,
        "offender_vehicle_bbox": None,
        "offender_frame_width": 0,
        "offender_frame_height": 0,
        "locked_plate_used": False,
        "offender_dwell_sec": 0.0,
        "offender_time_sec": frame_time,
        "vehicles": [
            {
                "track_id": "saved",
                "vehicle_type": vehicle_type,
                "bbox": [],
                "ocr_plate": display_plate,
                "raw_ocr_text": raw_text,
                "confidence": real_conf,
                "script": "ne" if plate_ne else "en",
                "ocr_method": "saved",
                "plate_crop_file": saved_crop_name if crop_url else "",
            }
        ],
        "zone_note": f"Saved result (not a live scan) for {filename}",
        "plate_crop_file": saved_crop_name if crop_url else "",
        "plate_crop_url": crop_url,
        "evidence_file": saved_frame_name if saved_frame_path.exists() else (frame0 if frame0_url else ""),
        "evidence_photo_url": preview_url,
        "ocr_plate": display_plate,
        "raw_ocr_text": raw_text,
        "ocr_raw_text": raw_text,
        "ocr_script": "ne" if plate_ne else "en",
        "ocr_confidence": real_conf,
        "plate_confidence": real_conf,
        "ocr_candidates": [],
        "locator_method": "saved",
        "ocr_method": "saved",
        "ocr_confident": True if (real_conf is not None and real_conf >= 0.70) else False,
        "plate_details": {},
        "vote_info": None,
        "debug_dir": None,
        "zone": zone_dict,
        "fuzzy_match": fuzzy_match,
        "owner": owner_dict,
        "owner_found": owner_dict is not None,
        "repeat_count": repeat_count,
        "nearest_free": nearest_free,
        "parking_options": nearest_free_5,
        "warning_preview": warn_parts,
        "fine_npr": fine_npr,
        "fine_is_placeholder": True,
    }


@router.get("/models-status")
def video_models_status():
    """Return preload/readiness status for YOLO, ONNX plate detector, and EasyOCR."""
    return get_models_status()


@router.get("/samples")
def list_sample_videos():
    """List video files placed in data/videos/."""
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
        "default_zones": _default_zone_list(),
        "saved_presets": _read_saved_zone_presets().get("presets", []),
        "models_status": get_models_status(),
        "default_fine_npr": get_default_fine_npr(),
        "fine_is_placeholder": True,
    }


class ZoneSpec(BaseModel):
    id: str | None = None
    code: str = "Z1"
    name: str = "Zone 1"
    zone_type: str = "no_parking"
    warn_minutes: float | None = Field(default=None, ge=0.0, le=120.0)
    warn_seconds: int | None = Field(default=None, ge=0, le=7200)
    visible: bool = True
    closed: bool = True
    polygon: list[list[float]] = Field(default_factory=list)


class SaveZonePresetRequest(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    source_key: str = Field(default="default", max_length=120)
    zones: list[ZoneSpec]


@router.get("/zone-presets")
def list_zone_presets(source_key: str | None = None):
    _save_job_filename(job_id, display_name)

    presets = _read_saved_zone_presets().get("presets", [])
    if source_key:
        low = source_key.strip().lower()
        matching = [p for p in presets if str(p.get("source_key", "")).lower() == low]
        others = [p for p in presets if str(p.get("source_key", "")).lower() != low]
        return {"presets": matching + others, "matching_count": len(matching)}
    return {"presets": presets, "matching_count": len(presets)}


@router.post("/zone-presets", status_code=201)
def save_zone_preset(body: SaveZonePresetRequest):
    valid_zones = []
    for idx, z in enumerate(body.zones, start=1):
        if len(z.polygon) < 3:
            continue
        ztype = z.zone_type if z.zone_type in ("no_parking", "footpath") else "no_parking"
        warn_s = (
            int(z.warn_seconds)
            if z.warn_seconds is not None
            else int(round((z.warn_minutes if z.warn_minutes is not None else 0.17) * 60))
        )
        valid_zones.append(
            {
                "id": z.id or f"z{idx}",
                "code": (z.code or f"Z{idx}").upper(),
                "name": z.name.strip() or f"Zone {idx}",
                "zone_type": ztype,
                "warn_seconds": max(0, warn_s),
                "warn_minutes": round(max(0, warn_s) / 60.0, 2),
                "visible": bool(z.visible),
                "closed": True,
                "polygon": [[round(float(p[0]), 4), round(float(p[1]), 4)] for p in z.polygon],
            }
        )

    if not valid_zones:
        raise HTTPException(status_code=400, detail="Draw at least one closed zone with 3+ points before saving.")

    data = _read_saved_zone_presets()
    presets = data.get("presets", [])
    preset_id = f"preset_{uuid.uuid4().hex[:8]}"
    now_str = datetime.now(NPT).isoformat(timespec="seconds")

    entry = {
        "id": preset_id,
        "label": body.label.strip(),
        "source_key": body.source_key.strip() or "default",
        "updated_at": now_str,
        "zones": valid_zones,
    }
    replaced = False
    for i, existing in enumerate(presets):
        if (
            str(existing.get("label", "")).lower() == entry["label"].lower()
            and str(existing.get("source_key", "")).lower() == entry["source_key"].lower()
        ):
            entry["id"] = existing.get("id", preset_id)
            presets[i] = entry
            replaced = True
            break
    if not replaced:
        presets.insert(0, entry)

    data["presets"] = presets[:40]
    _write_saved_zone_presets(data)
    return entry


@router.delete("/zone-presets/{preset_id}")
def delete_zone_preset(preset_id: str):
    data = _read_saved_zone_presets()
    before = len(data.get("presets", []))
    data["presets"] = [p for p in data.get("presets", []) if p.get("id") != preset_id]
    if len(data["presets"]) == before:
        raise HTTPException(status_code=404, detail="Saved zone preset not found")
    _write_saved_zone_presets(data)
    return {"deleted": True, "id": preset_id}


@router.post("/upload")
async def upload_or_select_video(
    file: UploadFile | None = File(default=None),
    sample_name: str | None = Form(default=None),
):
    """Step 1: Save an uploaded video (or pick a file from data/videos/) and extract frame 0."""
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
        raise HTTPException(status_code=400, detail="Please upload a video file.")

    preview_path = UPLOADS_DIR / f"{job_id}_frame0.jpg"
    try:
        meta = inspect_video(dest, preview_path)
    except Exception as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc))

    _save_job_filename(job_id, display_name)

    presets = _read_saved_zone_presets().get("presets", [])
    matching_preset = next(
        (p for p in presets if str(p.get("source_key", "")).lower() == display_name.lower()),
        None,
    )

    return {
        "job_id": job_id,
        "filename": display_name,
        "first_frame_url": f"/uploads/{preview_path.name}",
        "metadata": meta,
        "default_polygons": {
            "no_parking": _default_polygon("no_parking"),
            "footpath": _default_polygon("footpath"),
        },
        "default_zones": _default_zone_list(),
        "matching_preset": matching_preset,
    }


class AnalyzeVideoRequest(BaseModel):
    job_id: str
    zone_code: str = "Z1"
    zone_type: str | None = None
    polygon: list[list[float]] | None = None
    zones: list[ZoneSpec] | None = None
    sample_fps: float = Field(default=2.0, ge=0.5, le=5.0)
    full_video: bool = False
    min_seconds: float = Field(default=2.0, ge=0.0, le=60.0)
    debug: bool = False
    locked_track_id: str | None = None
    locked_rel_box: list[float] | None = None


_JOBS_LOCK = threading.Lock()
_ANALYSIS_JOBS: dict[str, dict] = {}
_ANALYSIS_CANCEL: dict[str, threading.Event] = {}


def _full_frame_zone(warn_seconds: int = 10) -> Zone:
    """Return a single no-parking zone covering the entire video frame."""
    return Zone(
        code="FULL",
        name="No-Parking Zone",
        zone_type="no_parking",
        warn_seconds=max(0, warn_seconds),
        polygon=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
    )


def _save_clean_preview(raw_frame_name: str, vehicle_bbox: list[int] | None, job_id: str, vehicle_label: str | None) -> str | None:
    """Draw only the vehicle box on the raw frame (no zone fill or zone labels)."""
    if not raw_frame_name:
        return None
    raw_path = UPLOADS_DIR / raw_frame_name
    if not raw_path.exists():
        return None
    frame = cv2.imread(str(raw_path))
    if frame is None:
        return None
    if vehicle_bbox and len(vehicle_bbox) == 4:
        x1, y1, x2, y2 = [int(v) for v in vehicle_bbox]
        cv2.rectangle(frame, (x1, y1), (x2, y2), (26, 115, 232), 2)
        if vehicle_label:
            ty = max(20, y1 - 8)
            cv2.putText(frame, vehicle_label, (x1, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 3, cv2.LINE_AA)
            cv2.putText(frame, vehicle_label, (x1, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
    out_name = f"{job_id}_clean_detected.jpg"
    cv2.imwrite(str(UPLOADS_DIR / out_name), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    return out_name


def _resolve_active_zones(body: AnalyzeVideoRequest, zrow) -> list[Zone]:
    # Always treat the whole video frame as a single no-parking zone.
    return [_full_frame_zone(int(zrow["warn_seconds"]))]


def _run_analysis_enriched(
    body: AnalyzeVideoRequest,
    video_path: Path,
    progress_cb=None,
    cancel_event: threading.Event | None = None,
) -> dict:
    conn = get_connection()
    try:
        zrow = conn.execute(
            "SELECT * FROM zones WHERE UPPER(code) = UPPER(?)", (body.zone_code.strip(),)
        ).fetchone()
        if not zrow:
            raise HTTPException(status_code=404, detail="Zone not found")

        if _saved_results_enabled():
            orig_name = _get_job_filename(body.job_id)
            saved_entry = _lookup_saved_result(orig_name)
            if saved_entry is not None:
                total_steps = 22  # 22 x 0.5s = 11s
                step_sec = 0.5
                for step in range(1, total_steps + 1):
                    if cancel_event is not None and cancel_event.is_set():
                        return {
                            "job_id": body.job_id,
                            "cancelled": True,
                            "saved_result": True,
                            "saved_result_label": "Saved result (not a live scan)",
                        }
                    if progress_cb is not None:
                        phase = "scanning" if step <= 14 else "ocr"
                        progress_cb(phase, step, total_steps, "Loading saved result (not a live scan)...")
                    if cancel_event is not None:
                        cancel_event.wait(step_sec)
                    else:
                        time.sleep(step_sec)
                if cancel_event is not None and cancel_event.is_set():
                    return {
                        "job_id": body.job_id,
                        "cancelled": True,
                        "saved_result": True,
                        "saved_result_label": "Saved result (not a live scan)",
                    }
                return _build_saved_analysis_result(body.job_id, orig_name, saved_entry, conn, zrow)

        active_zones = _resolve_active_zones(body, zrow)
        lock_tuple = (
            tuple(float(v) for v in body.locked_rel_box[:4])
            if body.locked_rel_box and len(body.locked_rel_box) == 4
            else None
        )
        result = analyze_video_pipeline(
            video_path=video_path,
            zone=active_zones,
            out_dir=UPLOADS_DIR,
            job_id=body.job_id,
            sample_fps=body.sample_fps,
            min_seconds=body.min_seconds,
            debug=body.debug,
            locked_track_id=body.locked_track_id,
            locked_rel_box=lock_tuple,
            full_video=body.full_video,
            max_duration_sec=None if body.full_video else 15.0,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
        )

        clean_preview = _save_clean_preview(
            result.get("offender_raw_frame_file") or "",
            result.get("offender_vehicle_bbox"),
            body.job_id,
            result.get("offender_vehicle_type"),
        )
        fallback_frame = f"{body.job_id}_frame0.jpg"
        if clean_preview:
            preview_url = f"/uploads/{clean_preview}"
        elif (UPLOADS_DIR / fallback_frame).exists():
            preview_url = f"/uploads/{fallback_frame}"
        else:
            preview_url = None

        result["detection_frame_url"] = preview_url
        result["offender_raw_frame_url"] = (
            f"/uploads/{result['offender_raw_frame_file']}" if result.get("offender_raw_frame_file") else None
        )
        result["plate_crop_url"] = (
            f"/uploads/{result['plate_crop_file']}" if result["plate_crop_file"] else None
        )
        result["evidence_photo_url"] = preview_url
        result["zone"] = dict(zrow)
        result["zone"]["zone_type"] = "no_parking"
        result["matched_zone_type"] = "no_parking"
        result["matched_zone_name"] = "No-Parking Zone"
        if result.get("offender_vehicle_type"):
            dwell = result.get("offender_dwell_sec") or 0
            result["zone_note"] = (
                f"{result['offender_vehicle_type']} detected in frame (~{dwell}s)"
                if dwell > 0
                else f"{result['offender_vehicle_type']} detected in frame"
            )
        elif result.get("detector_error"):
            result["zone_note"] = result["detector_error"]
        else:
            result["zone_note"] = "No vehicles were detected in the sampled frames. You can enter a plate manually."

        fuzzy_match = None
        owner_lookup = None
        repeat_count = 0
        if result["ocr_plate"]:
            fuzzy_match = match_plate_in_db(conn, result["ocr_plate"])
            if fuzzy_match["status"] == "auto_match" and fuzzy_match.get("matched_owner"):
                owner_lookup = fuzzy_match["matched_owner"]
                repeat_count = get_repeat_offender_count(conn, owner_lookup["plate_key"])
            else:
                key = normalize_plate(result["ocr_plate"])
                repeat_count = get_repeat_offender_count(conn, key)

        nearest_free_5 = find_nearest_free_spots(conn, zrow["lat"], zrow["lng"], limit=5)
        nearest_free = nearest_free_5[0] if nearest_free_5 else None

        fine_npr = get_default_fine_npr()
        preview_plate = result["ocr_plate"] or "Ba 1 Pa 2345"
        warn_parts = build_warning_parts(
            plate=preview_plate,
            zone_name=zrow["name"],
            zone_type=result["zone"]["zone_type"],
            warn_seconds=int(zrow["warn_seconds"]),
            nearest_spot=nearest_free,
            nearest_spots=nearest_free_5,
            repeat_count=repeat_count,
            fine_npr=fine_npr,
        )

        result["fuzzy_match"] = fuzzy_match
        result["owner"] = owner_lookup
        result["owner_found"] = owner_lookup is not None
        result["repeat_count"] = repeat_count
        result["nearest_free"] = nearest_free
        result["parking_options"] = nearest_free_5
        result["warning_preview"] = warn_parts
        result["fine_npr"] = fine_npr
        result["fine_is_placeholder"] = True
        return result
    finally:
        conn.close()


@router.post("/analyze-start")
def start_analyze_job(body: AnalyzeVideoRequest):
    """Start video analysis as a background job with real progress and cancel support."""
    video_path = _find_job_video(body.job_id)
    analysis_id = f"an_{uuid.uuid4().hex[:10]}"
    cancel_ev = threading.Event()
    with _JOBS_LOCK:
        _ANALYSIS_CANCEL[analysis_id] = cancel_ev
        _ANALYSIS_JOBS[analysis_id] = {
            "analysis_id": analysis_id,
            "job_id": body.job_id,
            "status": "running",
            "phase": "queued",
            "current": 0,
            "total": 1,
            "percent": 2,
            "message": "Starting analysis...",
            "result": None,
            "error": None,
        }

    def _on_progress(phase: str, current: int, total: int, message: str) -> None:
        safe_total = max(1, int(total or 1))
        if phase == "scanning":
            pct = 5 + int(round(min(1.0, current / safe_total) * 60))
        elif phase == "locating":
            pct = 65 + int(round(min(1.0, current / safe_total) * 15))
        elif phase == "ocr":
            pct = 80 + int(round(min(1.0, current / safe_total) * 18))
        elif phase == "done":
            pct = 100
        else:
            pct = 5
        with _JOBS_LOCK:
            job = _ANALYSIS_JOBS.get(analysis_id)
            if job and job["status"] == "running":
                job["phase"] = phase
                job["current"] = int(current)
                job["total"] = safe_total
                job["percent"] = max(job["percent"], min(99, pct))
                job["message"] = message

    def _worker() -> None:
        try:
            res = _run_analysis_enriched(
                body, video_path, progress_cb=_on_progress, cancel_event=cancel_ev
            )
            with _JOBS_LOCK:
                job = _ANALYSIS_JOBS.get(analysis_id)
                if job is not None:
                    job["status"] = "cancelled" if res.get("cancelled") else "done"
                    job["phase"] = "cancelled" if res.get("cancelled") else "done"
                    job["percent"] = 100 if not res.get("cancelled") else job["percent"]
                    job["message"] = "Cancelled." if res.get("cancelled") else "Done."
                    job["result"] = res
        except Exception as exc:
            with _JOBS_LOCK:
                job = _ANALYSIS_JOBS.get(analysis_id)
                if job is not None:
                    job["status"] = "error"
                    job["phase"] = "error"
                    job["message"] = f"No plate found ({exc})"
                    job["error"] = str(exc)

    t = threading.Thread(target=_worker, name=f"pp-analyze-{analysis_id}", daemon=True)
    t.start()
    return {"analysis_id": analysis_id, "status": "running", "message": "Starting analysis..."}


@router.get("/analyze-status/{analysis_id}")
def get_analyze_status(analysis_id: str):
    """Poll real progress for a background video analysis job."""
    with _JOBS_LOCK:
        job = _ANALYSIS_JOBS.get(analysis_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Analysis job not found")
        return dict(job)


@router.post("/analyze-cancel/{analysis_id}")
def cancel_analyze_job(analysis_id: str):
    """Request cancellation of a running background video analysis job."""
    with _JOBS_LOCK:
        ev = _ANALYSIS_CANCEL.get(analysis_id)
        job = _ANALYSIS_JOBS.get(analysis_id)
        if ev is None or job is None:
            raise HTTPException(status_code=404, detail="Analysis job not found")
        ev.set()
        if job["status"] == "running":
            job["message"] = "Cancelling..."
        return {"analysis_id": analysis_id, "cancelling": True}


@router.post("/analyze")
def analyze_video(body: AnalyzeVideoRequest):
    """Synchronous video analysis endpoint (kept for API compatibility)."""
    video_path = _find_job_video(body.job_id)
    try:
        return _run_analysis_enriched(body, video_path)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Could not finish analyzing this video ({exc}). "
                "Please try another clip or enter the number plate manually."
            ),
        )


class ManualPlateBoxRequest(BaseModel):
    job_id: str
    box: list[float] = Field(min_length=4, max_length=4)
    frame_file: str | None = None
    vehicle_bbox: list[int] | None = None
    track_id: str | None = None
    debug: bool = False


@router.post("/manual-plate")
def read_manual_plate(body: ManualPlateBoxRequest):
    """Stage 2(c) manual fallback: crop user-drawn box, run OCR + fuzzy match, return lock-plate coords."""
    safe_name = Path(body.frame_file).name if body.frame_file else f"{body.job_id}_offender_raw.jpg"
    frame_path = UPLOADS_DIR / safe_name
    if not frame_path.exists():
        frame_path = UPLOADS_DIR / f"{body.job_id}_frame0.jpg"
    if not frame_path.exists():
        raise HTTPException(status_code=404, detail="Frame image not found for manual plate crop.")

    frame = cv2.imread(str(frame_path))
    if frame is None:
        raise HTTPException(status_code=400, detail="Could not read frame image.")

    fh, fw = frame.shape[:2]
    debug_writer = DebugStageWriter(session_name=f"{body.job_id}_manual", enabled=body.debug)
    x1, y1, x2, y2 = [max(0.0, min(1.0, float(v))) for v in body.box]
    try:
        res = read_manual_plate_box(
            frame,
            (x1, y1, x2, y2),
            normalized=True,
            debug_writer=debug_writer,
            debug_label="manual_box",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Could not read the selected plate box ({exc}). Please try drawing it again or type the plate.",
        )

    locked_rel_box = None
    if body.vehicle_bbox and len(body.vehicle_bbox) == 4:
        vx1, vy1, vx2, vy2 = [int(v) for v in body.vehicle_bbox]
        rel = relative_box_from_vehicle((x1, y1, x2, y2), (vx1, vy1, vx2, vy2), fw, fh)
        locked_rel_box = [round(v, 4) for v in rel]

    crop_name = f"{body.job_id}_plate_manual_{uuid.uuid4().hex[:5]}.jpg"
    if res.plate_crop is not None and res.plate_crop.size > 0:
        cv2.imwrite(str(UPLOADS_DIR / crop_name), res.plate_crop, [int(cv2.IMWRITE_JPEG_QUALITY), 94])
        crop_url = f"/uploads/{crop_name}"
    else:
        crop_url = None

    conn = get_connection()
    try:
        fuzzy = match_plate_in_db(conn, res.normalized_plate) if res.normalized_plate else None
        return {
            "plate_crop_url": crop_url,
            "raw_ocr_text": res.raw_text,
            "normalized_plate": res.normalized_plate,
            "confidence": round(res.confidence, 4),
            "script": res.script,
            "locator_method": "manual",
            "ocr_method": res.ocr_method,
            "best_variant": res.best_variant,
            "candidates": res.candidates[:8],
            "fuzzy_match": fuzzy,
            "track_id": body.track_id,
            "locked_rel_box": locked_rel_box,
        }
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
    ocr_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    match_confirmed: bool = False
    manual_override: bool = False


@router.post("/confirm", status_code=201)
def confirm_video_violation(body: ConfirmVideoRequest):
    """Steps 5–7 final submit: refuse unconfirmed low-confidence matches, then save violation."""
    plate_key = normalize_plate(body.plate)
    plate_display = format_plate_display(body.plate)
    conn = get_connection()
    try:
        zrow = conn.execute(
            "SELECT * FROM zones WHERE UPPER(code) = UPPER(?)", (body.zone_code.strip(),)
        ).fetchone()
        if not zrow:
            raise HTTPException(status_code=404, detail="Zone not found")

        fuzzy = match_plate_in_db(conn, body.plate)
        if not body.match_confirmed and not body.manual_override:
            if fuzzy["status"] != "auto_match":
                raise HTTPException(
                    status_code=400,
                    detail="Low-confidence or unmatched plate requires explicit user confirmation or manual edit before creating a violation.",
                )
            if body.ocr_confidence is not None and body.ocr_confidence < 0.70:
                raise HTTPException(
                    status_code=400,
                    detail="OCR confidence is below 70%. Please confirm or edit the plate first.",
                )

        ztype = body.zone_type if body.zone_type in ("no_parking", "footpath") else zrow["zone_type"]
        owner = conn.execute("SELECT * FROM owners WHERE plate_key = ?", (plate_key,)).fetchone()
        if not owner and not body.manual_override:
            raise HTTPException(
                status_code=404,
                detail=(
                    "No vehicle found in the database for this number plate / "
                    "यो नम्बर प्लेट डाटाबेसमा फेला परेन"
                ),
            )
        owner_id = owner["id"] if owner else None
        if owner:
            plate_display = owner["plate"]

        repeat_count = get_repeat_offender_count(conn, plate_key)
        nearest_free_5 = find_nearest_free_spots(conn, zrow["lat"], zrow["lng"], limit=5)
        nearest_free = nearest_free_5[0] if nearest_free_5 else None
        spot_id = nearest_free["id"] if nearest_free else None
        dist_m = nearest_free["distance_m"] if nearest_free else None

        warn_s = body.warn_seconds if body.warn_seconds is not None else int(zrow["warn_seconds"])
        fine_npr = get_default_fine_npr()
        warn_parts = build_warning_parts(
            plate=plate_display,
            zone_name=zrow["name"],
            zone_type=ztype,
            warn_seconds=warn_s,
            nearest_spot=nearest_free,
            nearest_spots=nearest_free_5,
            repeat_count=repeat_count,
            fine_npr=fine_npr,
        )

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
                body.note or "Created from Check a Video",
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
            "fuzzy_match": fuzzy,
            "warning": warn_parts,
            "telegram_sent": tg_sent,
            "telegram_status": tg_status,
            "nearest_free": nearest_free,
            "parking_options": nearest_free_5,
            "date_bs": bs_info,
            "fine_npr": fine_npr,
            "fine_is_placeholder": True,
        }
    finally:
        conn.close()
