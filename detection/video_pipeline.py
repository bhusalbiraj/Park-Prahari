"""Reusable frame-sampling detection pipeline for uploaded videos (and future live cameras).

This module reuses VehicleDetector, Zone, draw_zones, draw_detections, and plate_ocr.
To adapt it to a live camera stream later, pass `cv2.VideoCapture(0)` or an RTSP URL
into `iter_sampled_frames(...)` instead of a file path.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Iterator
import uuid

import cv2
import numpy as np

from detection.detector import VehicleDetection, VehicleDetector, crop_vehicle, draw_detections
from detection.plate_ocr import clean_plate_text, read_plate_from_crop
from detection.zones import Zone, draw_zones


def iter_sampled_frames(
    cap: cv2.VideoCapture,
    sample_fps: float = 3.0,
    max_samples: int = 90,
) -> Iterator[tuple[int, float, np.ndarray]]:
    """Yield (frame_index, timestamp_sec, frame) at roughly `sample_fps` frames/sec.

    Sampling keeps CPU laptop processing fast (2–5 fps is plenty for parked vehicles).
    """
    native_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    if native_fps <= 0 or native_fps > 240:
        native_fps = 25.0
    step = max(1, int(round(native_fps / max(1.0, min(5.0, sample_fps)))))

    idx = 0
    yielded = 0
    while yielded < max_samples:
        ok, frame = cap.read()
        if not ok:
            break
        if idx % step == 0:
            yield idx, round(idx / native_fps, 2), frame
            yielded += 1
        idx += 1


def inspect_video(video_path: Path, preview_out: Path) -> dict:
    """Read video metadata and save frame 0 as a JPEG preview for polygon setup."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"Could not open video file: {video_path.name}")
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        ok, frame = cap.read()
        if not ok or frame is None:
            raise ValueError("Video has no readable frames.")
        preview_out.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(preview_out), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        duration = round(total_frames / fps, 1) if fps > 0 and total_frames > 0 else 0.0
        return {
            "fps": round(fps, 1),
            "total_frames": total_frames,
            "width": width,
            "height": height,
            "duration_sec": duration,
        }
    finally:
        cap.release()


def _crop_plate_candidate(frame: np.ndarray, bbox: tuple[int, int, int, int]) -> np.ndarray:
    """Crop the lower-middle region of a vehicle where Nepali plates normally sit."""
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = bbox
    bw = max(1, x2 - x1)
    bh = max(1, y2 - y1)
    px1 = max(0, x1 + int(bw * 0.12))
    px2 = min(w, x2 - int(bw * 0.12))
    py1 = max(0, y1 + int(bh * 0.55))
    py2 = min(h, y2)
    crop = frame[py1:py2, px1:px2]
    if crop.size == 0:
        return crop_vehicle(frame, bbox)
    return crop.copy()


def analyze_video_pipeline(
    video_path: Path,
    zone: Zone,
    out_dir: Path,
    job_id: str,
    sample_fps: float = 3.0,
    min_seconds: float = 2.0,
    conf: float = 0.30,
) -> dict:
    """Run Steps 2–4 of the Check a Video pipeline on a recorded video.

    Returns detailed step data plus saved image filenames inside `out_dir`.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"Could not open video file: {video_path.name}")

    detector = VehicleDetector(conf=conf)
    detector_error: str | None = None
    try:
        detector.load()
    except Exception as exc:
        detector_error = str(exc)

    sampled_count = 0
    total_vehicle_hits = 0
    vehicle_type_counts: dict[str, int] = {}
    best_detection_frame: np.ndarray | None = None
    best_detection_list: list[VehicleDetection] = []
    best_frame_time: float = 0.0

    # Track dwell time per approximate vehicle slot/track_id inside the zone
    first_seen_in_zone: dict[str, float] = {}
    last_seen_in_zone: dict[str, float] = {}
    best_zone_hit: tuple[float, float, VehicleDetection, np.ndarray] | None = None

    try:
        if detector_error is None:
            for _, t_sec, frame in iter_sampled_frames(cap, sample_fps=sample_fps):
                sampled_count += 1
                h, w = frame.shape[:2]
                dets = detector.detect_and_track(frame)
                if dets:
                    total_vehicle_hits += len(dets)
                    if len(dets) >= len(best_detection_list):
                        best_detection_list = dets
                        best_detection_frame = frame.copy()
                        best_frame_time = t_sec
                    for d in dets:
                        vehicle_type_counts[d.class_name] = (
                            vehicle_type_counts.get(d.class_name, 0) + 1
                        )
                        ax, ay = d.anchor_point
                        if zone.contains_point(ax, ay, w, h):
                            tid = d.track_id
                            if tid not in first_seen_in_zone:
                                first_seen_in_zone[tid] = t_sec
                            last_seen_in_zone[tid] = t_sec
                            dwell = round(last_seen_in_zone[tid] - first_seen_in_zone[tid], 1)
                            # Keep the longest-dwelling (or highest-confidence) vehicle in zone
                            score = (dwell, d.confidence)
                            if best_zone_hit is None or score > (best_zone_hit[0], best_zone_hit[2].confidence):
                                best_zone_hit = (dwell, t_sec, d, frame.copy())
        else:
            # Save frame 0 so the user can still inspect the video and use manual entry
            ok, frame = cap.read()
            if ok and frame is not None:
                best_detection_frame = frame.copy()
                sampled_count = 1
    finally:
        cap.release()

    # Step 2 image: frame with zone overlay + all detected vehicle boxes
    det_frame_name = f"{job_id}_detected.jpg"
    if best_detection_frame is not None:
        vis = best_detection_frame.copy()
        draw_zones(vis, [zone])
        if best_detection_list:
            draw_detections(vis, best_detection_list)
        cv2.imwrite(str(out_dir / det_frame_name), vis, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    else:
        det_frame_name = ""

    # Step 3 & 4: offending vehicle, snapshot, plate crop, and EasyOCR attempt
    offender_found = False
    offender_det: VehicleDetection | None = None
    offender_dwell = 0.0
    offender_time = 0.0
    offender_frame: np.ndarray | None = None
    zone_note = ""

    if best_zone_hit is not None:
        offender_dwell, offender_time, offender_det, offender_frame = best_zone_hit
        # Treat a single-frame hit as found for very short clips if user lowered min_seconds
        if offender_dwell >= min_seconds or min_seconds <= 0:
            offender_found = True
            zone_note = f"{offender_det.class_name} stayed inside {zone.code} for ~{offender_dwell}s"
        else:
            offender_found = True
            zone_note = (
                f"{offender_det.class_name} seen inside {zone.code} for ~{offender_dwell}s "
                f"(below {min_seconds}s target — please review manually)"
            )
    elif best_detection_list and best_detection_frame is not None:
        # Helpful fallback: pick the largest detected vehicle so OCR/manual review can still run
        offender_det = max(
            best_detection_list,
            key=lambda d: (d.bbox[2] - d.bbox[0]) * (d.bbox[3] - d.bbox[1]),
        )
        offender_frame = best_detection_frame
        offender_time = best_frame_time
        zone_note = (
            f"No vehicle center stayed strictly inside {zone.code}. "
            "Showing largest detected vehicle — adjust the zone polygon or continue manually."
        )
    else:
        zone_note = (
            detector_error
            if detector_error
            else "No vehicles were detected in the sampled frames. You can still enter a plate manually."
        )

    plate_crop_name = ""
    evidence_name = ""
    ocr_plate = ""
    ocr_method = "manual_needed"
    ocr_confident = False

    if offender_det is not None and offender_frame is not None:
        # Save full annotated evidence snapshot
        ev = offender_frame.copy()
        draw_zones(ev, [zone], alpha=0.18)
        x1, y1, x2, y2 = offender_det.bbox
        cv2.rectangle(ev, (x1, y1), (x2, y2), (50, 27, 158), 3)
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cv2.rectangle(ev, (0, 0), (ev.shape[1], 36), (20, 58, 107), -1)
        cv2.putText(
            ev,
            f"PARK PRAHARI (DEMO) | {zone.code} ({zone.zone_type}) | t={offender_time}s | {stamp}",
            (12, 23),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.52,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )
        evidence_name = f"{job_id}_evidence_{uuid.uuid4().hex[:6]}.jpg"
        cv2.imwrite(str(out_dir / evidence_name), ev, [int(cv2.IMWRITE_JPEG_QUALITY), 88])

        # Save cropped plate region for Step 4 preview & run EasyOCR
        plate_crop = _crop_plate_candidate(offender_frame, offender_det.bbox)
        plate_crop_name = f"{job_id}_plate.jpg"
        cv2.imwrite(str(out_dir / plate_crop_name), plate_crop, [int(cv2.IMWRITE_JPEG_QUALITY), 92])

        raw_plate, method = read_plate_from_crop(plate_crop, fallback_prompt=False, default_plate=None)
        if method == "ocr" and raw_plate and raw_plate != "UNKNOWN PLATE":
            ocr_plate = clean_plate_text(raw_plate)
            ocr_method = "ocr"
            ocr_confident = len(ocr_plate) >= 5
        else:
            ocr_plate = ""
            ocr_method = "manual_needed"
            ocr_confident = False

    return {
        "job_id": job_id,
        "sampled_frames": sampled_count,
        "sample_fps": sample_fps,
        "detector_error": detector_error,
        "vehicle_count_in_key_frame": len(best_detection_list),
        "total_vehicle_hits": total_vehicle_hits,
        "vehicle_type_counts": vehicle_type_counts,
        "detection_frame_file": det_frame_name,
        "detection_frame_time": best_frame_time,
        "vehicle_in_zone": best_zone_hit is not None,
        "offender_found": offender_found,
        "offender_vehicle_type": offender_det.class_name if offender_det else None,
        "offender_dwell_sec": offender_dwell,
        "offender_time_sec": offender_time,
        "zone_note": zone_note,
        "plate_crop_file": plate_crop_name,
        "evidence_file": evidence_name,
        "ocr_plate": ocr_plate,
        "ocr_method": ocr_method,
        "ocr_confident": ocr_confident,
    }
