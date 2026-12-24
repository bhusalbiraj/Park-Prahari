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
from detection.plate_ocr import clean_plate_text, locate_plate_candidates, read_plate_detailed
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
    """Crop the generous lower-middle vehicle region so plates are never sliced off."""
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = bbox
    bw = max(1, x2 - x1)
    bh = max(1, y2 - y1)
    px1 = max(0, x1 + int(bw * 0.04))
    px2 = min(w, x2 - int(bw * 0.04))
    py1 = max(0, y1 + int(bh * 0.30))
    py2 = min(h, y2 - int(bh * 0.04))
    crop = frame[py1:py2, px1:px2]
    if crop.size == 0:
        return crop_vehicle(frame, bbox)
    return crop.copy()


def _vehicle_sharpness_score(frame: np.ndarray, bbox: tuple[int, int, int, int]) -> float:
    """Estimate frame clarity × vehicle size so OCR prefers the clearest frames."""
    v = crop_vehicle(frame, bbox, pad=0)
    if v.size == 0:
        return 0.0
    gray = cv2.cvtColor(v, cv2.COLOR_BGR2GRAY) if v.ndim == 3 else v
    lap = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    area = float(v.shape[0] * v.shape[1])
    return lap * (area ** 0.35)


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

    # Track dwell time and keep up to 3 sharpest frames per vehicle track
    first_seen_in_zone: dict[str, float] = {}
    last_seen_in_zone: dict[str, float] = {}
    best_zone_hit: tuple[float, float, VehicleDetection, np.ndarray] | None = None
    track_samples: dict[str, list[tuple[float, float, VehicleDetection, np.ndarray]]] = {}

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
                        tid = d.track_id
                        sharp = _vehicle_sharpness_score(frame, d.bbox)
                        lst = track_samples.setdefault(tid, [])
                        if len(lst) < 3 or sharp > lst[-1][0]:
                            lst.append((sharp, t_sec, d, frame.copy()))
                            lst.sort(key=lambda item: item[0], reverse=True)
                            del lst[3:]
                        ax, ay = d.anchor_point
                        if zone.contains_point(ax, ay, w, h):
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
    ocr_raw_text = ""
    ocr_script = ""
    ocr_confidence = 0.0
    ocr_reader = ""
    ocr_candidates: list[dict] = []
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

        # Try up to 3 clearest frames of the offending vehicle with localized dual-script OCR
        frames_to_try = track_samples.get(offender_det.track_id) or [(0.0, offender_time, offender_det, offender_frame)]
        best_ocr: dict | None = None
        all_frame_cands: dict[str, dict] = {}
        vote_counts: dict[str, int] = {}

        for _, _, fdet, fimg in frames_to_try[:2]:
            v_crop = crop_vehicle(fimg, fdet.bbox, pad=4)
            cand_crops = locate_plate_candidates(v_crop, max_boxes=2)
            fallback_crop = _crop_plate_candidate(fimg, fdet.bbox)
            res = read_plate_detailed(fallback_crop, candidate_crops=cand_crops or None)
            for c in res.get("candidates", []):
                pk = c["plate"]
                vote_counts[pk] = vote_counts.get(pk, 0) + 1
                if pk not in all_frame_cands or c["score"] > all_frame_cands[pk]["score"]:
                    all_frame_cands[pk] = dict(c)
            if res.get("method") == "ocr" and res.get("plate"):
                if best_ocr is None or (res["candidates"][0]["score"] > best_ocr["candidates"][0]["score"]):
                    best_ocr = res
                # Fast exit if we already got a super crisp reading
                if res["candidates"] and res["candidates"][0]["score"] >= 0.90:
                    break

        # Cross-frame majority agreement tie-breaker
        if all_frame_cands:
            for pk, cand in all_frame_cands.items():
                if vote_counts.get(pk, 0) >= 2:
                    cand["score"] = round(cand["score"] + 0.08 * (vote_counts[pk] - 1), 3)
            ranked_all = sorted(all_frame_cands.values(), key=lambda x: x["score"], reverse=True)
            ocr_candidates = ranked_all[:5]

        winning_crop = None
        if best_ocr is not None and best_ocr.get("plate"):
            top_plate = ocr_candidates[0] if ocr_candidates else best_ocr["candidates"][0]
            ocr_plate = clean_plate_text(top_plate["plate"])
            ocr_raw_text = top_plate["raw_text"]
            ocr_script = top_plate["script"]
            ocr_confidence = float(top_plate["confidence"])
            ocr_reader = top_plate["reader"]
            ocr_method = "ocr"
            ocr_confident = len(ocr_plate) >= 5 and ocr_confidence >= 0.25
            winning_crop = best_ocr.get("crop")
        else:
            winning_crop = _crop_plate_candidate(offender_frame, offender_det.bbox)

        # Save the tight winning plate crop (or generous fallback) for Step 4 preview
        plate_crop_name = f"{job_id}_plate.jpg"
        if winning_crop is not None and winning_crop.size > 0:
            cv2.imwrite(str(out_dir / plate_crop_name), winning_crop, [int(cv2.IMWRITE_JPEG_QUALITY), 94])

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
        "ocr_raw_text": ocr_raw_text,
        "ocr_script": ocr_script,
        "ocr_confidence": round(ocr_confidence, 3),
        "ocr_reader": ocr_reader,
        "ocr_candidates": ocr_candidates,
        "ocr_method": ocr_method,
        "ocr_confident": ocr_confident,
    }
