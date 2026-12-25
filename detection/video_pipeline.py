"""Reusable frame-sampling detection pipeline for uploaded videos (and future live cameras).

Combines:
  - Multiple zones per video (`no_parking` red, `footpath` orange)
  - Bottom-centre (tyre) point inside-polygon testing
  - Per-vehicle zone colouring and live countdown labels on the preview frame
  - Sharpness-aware multi-frame sampling + staged plate reading + confidence voting
  - Optional debug dumps to debug/ (gitignored)
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import os
from pathlib import Path
import shutil
from typing import Callable, Iterator
import threading
import uuid

import cv2
import numpy as np

from detection.debug_utils import DebugStageWriter
from detection.model_preloader import get_cached_vehicle_detector
from detection.plate_locator import PlateLocation, locate_plate, locate_plate_locked
from detection.plate_ocr import PlateReadResult, detect_script, get_ocr_status, read_plate_from_location
from detection.plate_voter import PlateVoter
from detection.vehicle_detector import VehicleDetection, crop_vehicle, draw_detections
from detection.zones import Zone

# BGR colours matching the frontend zone picker:
# No Parking = red, Footpath Blocked = orange
ZONE_BGR_COLORS = {
    "no_parking": (48, 48, 218),   # red
    "footpath": (22, 132, 240),    # orange
}


def iter_sampled_frames(
    cap: cv2.VideoCapture,
    sample_fps: float = 2.0,
    max_samples: int = 180,
    max_duration_sec: float | None = 15.0,
) -> Iterator[tuple[int, float, np.ndarray]]:
    """Yield (frame_index, timestamp_sec, frame) at roughly `sample_fps` frames/sec."""
    native_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    if native_fps <= 0 or native_fps > 240:
        native_fps = 25.0
    step = max(1, int(round(native_fps / max(0.5, min(5.0, sample_fps)))))

    idx = 0
    yielded = 0
    while yielded < max_samples:
        ok, frame = cap.read()
        if not ok:
            break
        t_sec = round(idx / native_fps, 2)
        if max_duration_sec is not None and t_sec > max_duration_sec:
            break
        if idx % step == 0:
            yield idx, t_sec, frame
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


def _vehicle_sharpness_score(frame: np.ndarray, bbox: tuple[int, int, int, int]) -> float:
    """Estimate frame clarity x vehicle size so OCR prefers the clearest frames."""
    v = crop_vehicle(frame, bbox, pad=0)
    if v.size == 0:
        return 0.0
    gray = cv2.cvtColor(v, cv2.COLOR_BGR2GRAY) if v.ndim == 3 else v
    lap = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    area = float(v.shape[0] * v.shape[1])
    return lap * (area ** 0.35)


def score_plate_frame(plate_loc: PlateLocation | None) -> float:
    """Score a localised plate frame by size, sharpness (Laplacian var), and detector confidence."""
    if plate_loc is None or plate_loc.crop is None or plate_loc.crop.size == 0:
        return 0.0
    crop = plate_loc.crop
    h, w = crop.shape[:2]
    area = float(h * w)
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    conf = max(0.05, min(1.0, float(plate_loc.confidence)))
    # Normalize components to comparable scales so none dominates unfairly
    size_term = min(1.0, area / 9000.0)
    sharp_term = min(1.0, sharpness / 450.0)
    return round(conf * (0.45 * size_term + 0.35 * sharp_term + 0.20), 4)


def _draw_zones_colored(frame: np.ndarray, zones: list[Zone], alpha: float = 0.22) -> np.ndarray:
    """Draw multiple zones using red (no_parking) and orange (footpath) semi-transparent fills."""
    h, w = frame.shape[:2]
    overlay = frame.copy()
    for zone in zones:
        color = ZONE_BGR_COLORS.get(zone.zone_type, (48, 48, 218))
        poly = zone.pixel_polygon(w, h)
        if len(poly) < 3:
            continue
        cv2.fillPoly(overlay, [poly], color)
        cv2.polylines(frame, [poly], isClosed=True, color=color, thickness=2)
        lx, ly = int(poly[0][0]), max(22, int(poly[0][1]) - 8)
        mins = zone.warn_seconds / 60.0
        wait_label = f"{mins:.1f}m" if mins >= 1 else f"{zone.warn_seconds}s"
        tag = f"{zone.name or zone.code} ({wait_label})"
        cv2.putText(frame, tag, (lx, ly), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(frame, tag, (lx, ly), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.addWeighted(overlay, alpha, frame, 1 - alpha, 0, frame)
    return frame


def analyze_video_pipeline(
    video_path: Path,
    zone: Zone | list[Zone],
    out_dir: Path,
    job_id: str,
    sample_fps: float = 2.0,
    min_seconds: float = 2.0,
    conf: float = 0.30,
    debug: bool | None = None,
    max_plate_reads_per_track: int = 5,
    locked_track_id: str | None = None,
    locked_rel_box: tuple[float, float, float, float] | None = None,
    full_video: bool = False,
    max_duration_sec: float | None = 15.0,
    progress_cb: Callable[[str, int, int, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> dict:
    """Run staged detection, multi-zone tracking, top-5 best-frame OCR voting, and preview rendering."""
    zones = zone if isinstance(zone, list) else [zone]
    primary_zone = zones[0]

    def _emit(phase: str, current: int, total: int, message: str) -> None:
        if progress_cb is not None:
            try:
                progress_cb(phase, current, total, message)
            except Exception:
                pass

    def _cancelled() -> bool:
        return cancel_event is not None and cancel_event.is_set()

    if not zones:
        zones = [
            Zone(
                code="no_parking_full",
                name="Full Frame",
                zone_type="no_parking",
                warn_seconds=0,
                polygon=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
            )
        ]

    out_dir.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"Could not open video file: {video_path.name}")

    native_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    if native_fps <= 0 or native_fps > 240:
        native_fps = 25.0
    total_video_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    video_dur = (total_video_frames / native_fps) if total_video_frames > 0 else 15.0
    eff_max_dur = None if full_video else (max_duration_sec if max_duration_sec is not None else 15.0)
    scan_dur = video_dur if eff_max_dur is None else min(video_dur, eff_max_dur)
    eff_max_samples = 600 if full_video else 180
    estimated_total = max(1, min(eff_max_samples, int(round(scan_dur * max(0.5, min(5.0, sample_fps)))) or 1))

    debug_on = (os.getenv("DEBUG_PLATES", "0") == "1") if debug is None else bool(debug)
    debug_writer = DebugStageWriter(session_name=job_id, enabled=debug_on)

    _emit("loading", 0, estimated_total, "Loading detector...")
    detector = None
    detector_lock = None
    detector_error: str | None = None
    try:
        detector, detector_lock = get_cached_vehicle_detector(conf=conf)
    except Exception as exc:
        detector_error = str(exc)

    voter = PlateVoter()
    ocr_info = get_ocr_status()

    sampled_count = 0
    was_cancelled = False
    total_vehicle_hits = 0
    vehicle_type_counts: dict[str, int] = {}
    best_detection_frame: np.ndarray | None = None
    best_detection_list: list[VehicleDetection] = []
    best_frame_time: float = 0.0
    best_frame_labels: dict[str, tuple[str, tuple[int, int, int]]] = {}

    first_seen_in_zone: dict[tuple[str, str], float] = {}
    last_seen_in_zone: dict[tuple[str, str], float] = {}
    zone_hit_counts: dict[str, int] = {z.code: 0 for z in zones}
    best_zone_hit: tuple[float, float, VehicleDetection, np.ndarray, Zone] | None = None
    best_plate_result: dict[str, PlateReadResult] = {}
    # Collect candidate frames per tracked vehicle so OCR runs only on the top 5 best frames
    track_samples: dict[str, list[tuple[float, int, float, VehicleDetection, np.ndarray]]] = {}
    # Pre-localised plate candidates per track: list of (plate_quality_score, frame_idx, t_sec, det, frame, plate_loc)
    track_plate_cands: dict[str, list[tuple[float, int, float, VehicleDetection, np.ndarray, PlateLocation]]] = {}
    max_candidates_per_track = max(10, max_plate_reads_per_track * 3)

    def _run_frame_scan() -> None:
        nonlocal sampled_count, was_cancelled, total_vehicle_hits
        nonlocal best_detection_frame, best_detection_list, best_frame_time, best_frame_labels, best_zone_hit
        prev_frame: np.ndarray | None = None
        prev_dets: list[VehicleDetection] = []
        for frame_idx, t_sec, frame in iter_sampled_frames(
            cap,
            sample_fps=sample_fps,
            max_samples=eff_max_samples,
            max_duration_sec=eff_max_dur,
        ):
            if _cancelled():
                was_cancelled = True
                _emit("cancelled", sampled_count, estimated_total, f"Cancelled at frame {sampled_count} of {estimated_total}")
                break
            sampled_count += 1
            est_total = max(estimated_total, sampled_count)
            _emit("scanning", sampled_count, est_total, f"frame {sampled_count} of {est_total}")
            h, w = frame.shape[:2]

            if prev_frame is not None and prev_frame.shape == frame.shape and np.array_equal(prev_frame, frame):
                dets = prev_dets
            else:
                dets = detector.detect_and_track(frame)
                prev_frame = frame
                prev_dets = dets
            if not dets:
                continue

            total_vehicle_hits += len(dets)
            frame_labels: dict[str, tuple[str, tuple[int, int, int]]] = {}

            for d in dets:
                vehicle_type_counts[d.display_name] = vehicle_type_counts.get(d.display_name, 0) + 1
                sharp = _vehicle_sharpness_score(frame, d.bbox)
                lst = track_samples.setdefault(d.track_id, [])
                if len(lst) < max_candidates_per_track or sharp > lst[-1][0]:
                    lst.append((sharp, frame_idx, t_sec, d, frame))
                    lst.sort(key=lambda item: item[0], reverse=True)
                    del lst[max_candidates_per_track:]

                ax, ay = d.anchor_point  # bottom-centre point (where wheels touch road)
                matched_zone: Zone | None = None
                for z in zones:
                    if z.contains_point(ax, ay, w, h):
                        matched_zone = z
                        break

                if matched_zone is not None:
                    zone_hit_counts[matched_zone.code] = zone_hit_counts.get(matched_zone.code, 0) + 1
                    key = (d.track_id, matched_zone.code)
                    if key not in first_seen_in_zone:
                        first_seen_in_zone[key] = t_sec
                    last_seen_in_zone[key] = t_sec
                    dwell = round(last_seen_in_zone[key] - first_seen_in_zone[key], 1)
                    remaining = max(0.0, matched_zone.warn_seconds - dwell)
                    color = ZONE_BGR_COLORS.get(matched_zone.zone_type, (48, 48, 218))
                    label_text = (
                        f"#{d.track_id} {matched_zone.name or matched_zone.code} {remaining:.0f}s left"
                        if remaining > 0
                        else f"#{d.track_id} {matched_zone.name or matched_zone.code} ALERT"
                    )
                    frame_labels[d.track_id] = (label_text, color)

                    score = (dwell, d.confidence)
                    if best_zone_hit is None or score > (best_zone_hit[0], best_zone_hit[2].confidence):
                        best_zone_hit = (dwell, t_sec, d, frame, matched_zone)
                else:
                    frame_labels[d.track_id] = (f"#{d.track_id} {d.display_name}", (60, 195, 100))

            has_zone_vehicle = any(
                z.contains_point(d.anchor_point[0], d.anchor_point[1], w, h)
                for d in dets
                for z in zones
            )
            prev_score = (
                1 if best_detection_frame is not None and any("left" in lbl or "ALERT" in lbl for lbl, _ in best_frame_labels.values()) else 0,
                len(best_detection_list),
            )
            cur_score = (1 if has_zone_vehicle else 0, len(dets))
            if best_detection_frame is None or cur_score >= prev_score:
                best_detection_list = dets
                best_detection_frame = frame
                best_frame_time = t_sec
                best_frame_labels = frame_labels

    try:
        if detector_error is None and detector is not None and detector_lock is not None:
            with detector_lock:
                prev_conf = detector.conf
                detector.conf = conf
                try:
                    detector.reset_tracker()
                    _run_frame_scan()
                finally:
                    detector.conf = prev_conf
        else:
            ok, frame = cap.read()
            if ok and frame is not None:
                best_detection_frame = frame
                sampled_count = 1
    finally:
        cap.release()

    det_frame_name = f"{job_id}_detected.jpg"
    if best_detection_frame is not None:
        vis = best_detection_frame.copy()
        _draw_zones_colored(vis, zones)
        if best_detection_list:
            draw_detections(vis, best_detection_list, best_frame_labels)
        cv2.imwrite(str(out_dir / det_frame_name), vis, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    else:
        det_frame_name = ""

    offender_found = False
    offender_det: VehicleDetection | None = None
    offender_dwell = 0.0
    offender_time = 0.0
    offender_frame: np.ndarray | None = None
    offender_zone: Zone = primary_zone
    zone_note = ""

    if best_zone_hit is not None:
        offender_dwell, offender_time, offender_det, offender_frame, offender_zone = best_zone_hit
        offender_found = True
        if offender_dwell >= min_seconds or min_seconds <= 0:
            zone_note = f"{offender_det.display_name} stayed inside {offender_zone.name or offender_zone.code} for ~{offender_dwell}s"
        else:
            zone_note = (
                f"{offender_det.display_name} seen inside {offender_zone.name or offender_zone.code} for ~{offender_dwell}s "
                f"(below {min_seconds}s target — please review manually)"
            )
    elif best_detection_list and best_detection_frame is not None:
        offender_det = max(
            best_detection_list,
            key=lambda d: (d.bbox[2] - d.bbox[0]) * (d.bbox[3] - d.bbox[1]),
        )
        offender_frame = best_detection_frame
        offender_time = best_frame_time
        zone_note = (
            "No vehicle bottom-centre stayed inside any zone. "
            "Showing largest detected vehicle — adjust the zone or draw the plate box manually."
        )
    else:
        zone_note = (
            detector_error
            if detector_error
            else "No vehicles were detected in the sampled frames. You can still enter a plate manually."
        )

    plate_crop_name = ""
    evidence_name = ""
    raw_frame_name = f"{job_id}_offender_raw.jpg"
    ocr_plate = ""
    raw_ocr_text = ""
    ocr_script = "en"
    ocr_method = "manual_needed"
    locator_method = "contour"
    plate_confidence = 0.0
    ocr_confident = False
    plate_debug_summary: dict = {}
    ocr_candidates: list[dict] = []
    vote_info: dict | None = None

    if offender_det is not None and offender_frame is not None:
        cv2.imwrite(str(out_dir / raw_frame_name), offender_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 90])

        ev = offender_frame.copy()
        _draw_zones_colored(ev, zones, alpha=0.18)
        x1, y1, x2, y2 = offender_det.bbox
        zone_color = ZONE_BGR_COLORS.get(offender_zone.zone_type, (48, 48, 218))
        cv2.rectangle(ev, (x1, y1), (x2, y2), zone_color, 3)
        ax, ay = int(offender_det.anchor_point[0]), int(offender_det.anchor_point[1])
        cv2.circle(ev, (ax, ay), 6, zone_color, -1)
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cv2.rectangle(ev, (0, 0), (ev.shape[1], 36), (20, 58, 107), -1)
        cv2.putText(
            ev,
            f"PARK PRAHARI | {offender_zone.code} ({offender_zone.zone_type}) | t={offender_time}s | {stamp}",
            (12, 23),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.52,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )
        evidence_name = f"{job_id}_evidence_{uuid.uuid4().hex[:6]}.jpg"
        cv2.imwrite(str(out_dir / evidence_name), ev, [int(cv2.IMWRITE_JPEG_QUALITY), 88])

        # Run plate localization + OCR across ALL tracked vehicles in the video
        all_track_ids = list(track_samples.keys())
        if offender_det.track_id not in track_samples:
            all_track_ids.insert(0, offender_det.track_id)

        # Cache identical vehicle crops and plate crops within this scan so static frames
        # aren't re-processed by ONNX / EasyOCR while keeping voting counts identical.
        vehicle_loc_cache: dict[tuple, PlateLocation | None] = {}
        plate_ocr_cache: dict[bytes, PlateReadResult] = {}
        written_crops: dict[str, str] = {}

        vehicles_results: list[dict] = []
        for tid in all_track_ids:
            if _cancelled():
                was_cancelled = True
                break
            use_lock = (
                locked_rel_box
                if (locked_rel_box is not None and (locked_track_id is None or str(tid) == str(locked_track_id)))
                else None
            )
            raw_samples = track_samples.get(
                tid,
                [(0.0, 0, offender_time, offender_det, offender_frame)],
            )
            scored_locs: list[tuple[float, int, float, VehicleDetection, np.ndarray, PlateLocation]] = []
            for _vs, fidx, tsec, sd, sf in raw_samples:
                if _cancelled():
                    was_cancelled = True
                    break
                bx1, by1, bx2, by2 = sd.bbox
                vh_crop = sf[max(0, by1):max(0, by2), max(0, bx1):max(0, bx2)]
                crop_sig = hashlib.blake2b(vh_crop.tobytes(), digest_size=12).digest() if vh_crop.size > 0 else b""
                loc_key = (crop_sig, use_lock)
                if crop_sig and loc_key in vehicle_loc_cache:
                    loc = vehicle_loc_cache[loc_key]
                else:
                    loc = locate_plate_locked(sf, sd.bbox, use_lock) if use_lock is not None else None
                    if loc is None:
                        loc = locate_plate(sf, sd.bbox)
                    if crop_sig:
                        vehicle_loc_cache[loc_key] = loc
                if loc is not None:
                    q_score = score_plate_frame(loc)
                    scored_locs.append((q_score, fidx, tsec, sd, sf, loc))
            if was_cancelled:
                break
            scored_locs.sort(key=lambda item: item[0], reverse=True)
            top_locs = scored_locs[: max(1, max_plate_reads_per_track)]
            track_plate_cands[tid] = top_locs

            for o_idx, (q_score, fidx, _tsec, _sd, _sf, loc) in enumerate(top_locs, start=1):
                if _cancelled():
                    was_cancelled = True
                    break
                _emit("ocr", o_idx, len(top_locs), f"Reading plate ({o_idx} of {len(top_locs)})")
                try:
                    pc_sig = (
                        hashlib.blake2b(loc.crop.tobytes(), digest_size=12).digest()
                        if (loc.crop is not None and loc.crop.size > 0)
                        else b""
                    )
                    if pc_sig and pc_sig in plate_ocr_cache:
                        res = plate_ocr_cache[pc_sig]
                    else:
                        res = read_plate_from_location(
                            loc,
                            debug_writer=debug_writer,
                            debug_label=f"t{tid}_f{fidx}",
                        )
                        if pc_sig:
                            plate_ocr_cache[pc_sig] = res
                except Exception as exc:
                    print(f"[PLATE] Frame OCR skipped ({exc}).")
                    continue
                if res.ocr_method == "ocr" and res.normalized_plate:
                    voter.add_reading(
                        tid,
                        res.raw_text,
                        res.confidence,
                        method=res.locator_method,
                        variant=res.best_variant,
                        frame_quality=q_score,
                    )
                prev = best_plate_result.get(tid)
                if prev is None or (res.confidence, q_score) > (prev.confidence, prev.locator_confidence):
                    best_plate_result[tid] = res

            t_res = best_plate_result.get(tid)
            t_voted = voter.best_plate(tid)
            t_crop_name = ""
            if t_res is not None and t_res.plate_crop is not None and t_res.plate_crop.size > 0:
                t_crop_name = f"{job_id}_plate_{tid}.jpg"
                cv2.imwrite(str(out_dir / t_crop_name), t_res.plate_crop, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
                written_crops[tid] = t_crop_name

            t_det = raw_samples[0][3]
            if t_voted is not None:
                v_plate = t_voted.normalized
                v_raw = t_voted.raw_text
                v_conf = round(t_voted.confidence, 4)
                v_script = detect_script(v_raw)
                v_method = "ocr"
            elif t_res is not None and t_res.ocr_method == "ocr" and t_res.normalized_plate:
                v_plate = t_res.normalized_plate
                v_raw = t_res.raw_text
                v_conf = round(t_res.confidence, 4)
                v_script = t_res.script
                v_method = "ocr"
            else:
                v_plate = ""
                v_raw = t_res.raw_text if t_res else ""
                v_conf = round(t_res.locator_confidence, 4) if (t_res and t_res.locator_method == "model") else 0.0
                v_script = "en"
                v_method = "manual_needed"

            vehicles_results.append({
                "track_id": tid,
                "vehicle_type": t_det.display_name,
                "bbox": list(t_det.bbox),
                "ocr_plate": v_plate,
                "raw_ocr_text": v_raw,
                "confidence": v_conf,
                "script": v_script,
                "ocr_method": v_method,
                "plate_crop_file": t_crop_name,
            })

        top_locs = track_plate_cands.get(offender_det.track_id, [])
        plate_res = best_plate_result.get(offender_det.track_id)
        if plate_res is None:
            plate_res = PlateReadResult(locator_method="contour", ocr_method="manual_needed")

        if plate_res.plate_crop is not None and plate_res.plate_crop.size > 0:
            plate_crop_name = f"{job_id}_plate.jpg"
            existing_crop = written_crops.get(offender_det.track_id)
            if existing_crop and (out_dir / existing_crop).exists():
                shutil.copyfile(out_dir / existing_crop, out_dir / plate_crop_name)
            else:
                cv2.imwrite(str(out_dir / plate_crop_name), plate_res.plate_crop, [int(cv2.IMWRITE_JPEG_QUALITY), 92])

        locator_method = plate_res.locator_method
        plate_debug_summary = plate_res.to_summary_dict()
        ocr_candidates = plate_res.candidates[:6]

        voted = voter.best_plate(offender_det.track_id)
        if voted is not None:
            ocr_plate = voted.normalized
            raw_ocr_text = voted.raw_text
            ocr_script = detect_script(raw_ocr_text)
            plate_confidence = round(voted.confidence, 4)
            locator_method = voted.method
            ocr_method = "ocr"
            ocr_confident = voted.confidence >= 0.70
            vote_info = {
                "vote_count": voted.vote_count,
                "total_observations": voted.total_observations,
                "char_consensus": voted.char_consensus,
                "tallies": voted.all_tallies,
                "top_frames_ocr": len(top_locs),
            }
        elif plate_res.ocr_method == "ocr" and plate_res.normalized_plate:
            ocr_plate = plate_res.normalized_plate
            raw_ocr_text = plate_res.raw_text
            ocr_script = plate_res.script
            plate_confidence = round(plate_res.confidence, 4)
            ocr_method = "ocr"
            ocr_confident = plate_res.confidence >= 0.70
        else:
            ocr_plate = ""
            raw_ocr_text = plate_res.raw_text
            plate_confidence = round(plate_res.locator_confidence, 4) if plate_res.locator_method == "model" else 0.0
            ocr_method = "manual_needed"
            ocr_confident = False
    else:
        raw_frame_name = ""

    return {
        "job_id": job_id,
        "cancelled": was_cancelled,
        "full_video": full_video,
        "sampled_frames": sampled_count,
        "sample_fps": sample_fps,
        "detector_error": detector_error,
        "ocr_available": ocr_info.get("available", False),
        "ocr_status_reason": ocr_info.get("reason", ""),
        "vehicle_count_in_key_frame": len(best_detection_list),
        "total_vehicle_hits": total_vehicle_hits,
        "vehicle_type_counts": vehicle_type_counts,
        "zone_hit_counts": zone_hit_counts,
        "matched_zone_code": offender_zone.code,
        "matched_zone_name": offender_zone.name,
        "matched_zone_type": offender_zone.zone_type,
        "detection_frame_file": det_frame_name,
        "detection_frame_time": best_frame_time,
        "offender_raw_frame_file": raw_frame_name,
        "vehicle_in_zone": best_zone_hit is not None,
        "offender_found": offender_found,
        "offender_track_id": offender_det.track_id if offender_det else None,
        "offender_vehicle_type": offender_det.display_name if offender_det else None,
        "offender_vehicle_bbox": list(offender_det.bbox) if offender_det else None,
        "offender_frame_width": int(offender_frame.shape[1]) if offender_frame is not None else 0,
        "offender_frame_height": int(offender_frame.shape[0]) if offender_frame is not None else 0,
        "locked_plate_used": locked_rel_box is not None,
        "offender_dwell_sec": offender_dwell,
        "offender_time_sec": offender_time,
        "vehicles": vehicles_results if offender_found else [],
        "zone_note": zone_note,
        "plate_crop_file": plate_crop_name,
        "evidence_file": evidence_name,
        "ocr_plate": ocr_plate,
        "raw_ocr_text": raw_ocr_text,
        "ocr_raw_text": raw_ocr_text,
        "ocr_script": ocr_script,
        "ocr_confidence": plate_confidence,
        "plate_confidence": plate_confidence,
        "ocr_candidates": ocr_candidates,
        "locator_method": locator_method,
        "ocr_method": ocr_method,
        "ocr_confident": ocr_confident,
        "plate_details": plate_debug_summary,
        "vote_info": vote_info,
        "debug_dir": str(debug_writer.session_dir) if debug_writer.enabled else None,
    }
