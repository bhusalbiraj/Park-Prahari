"""One-off helper to generate annotated preview frames for data/saved_results.json.

Runs the existing VehicleDetector and plate locator on sampled frames from each
matching video in uploads/ or data/, picks the sharpest frame with the largest
detected plate box, saves the annotated JPEG and plate crop to data/saved_frames/,
and writes plate_box, frame_time, box_source, and real detector confidence into
data/saved_results.json.

If the detector finds no plate box for a clip, set optional "plate_box":
[x1, y1, x2, y2] and "frame_time": <seconds> in data/saved_results.json and
re-run this script to draw that manual box instead ("box_source": "manual",
"confidence": null).

Usage:
    python detection/make_saved_frames.py
    python detection/make_saved_frames.py --video video-8394.mp4=uploads/videos/vid_f14244e218.mp4
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from detection.plate_detector import detect_plate_boxes
from detection.plate_locator import locate_plate
from detection.vehicle_detector import VehicleDetector

SAVED_RESULTS_PATH = PROJECT_ROOT / "data" / "saved_results.json"
SAVED_FRAMES_DIR = PROJECT_ROOT / "data" / "saved_frames"
UPLOADS_DIR = PROJECT_ROOT / "uploads"
UPLOAD_VIDEOS_DIR = UPLOADS_DIR / "videos"
DATA_VIDEOS_DIR = PROJECT_ROOT / "data" / "videos"
VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}


def _sharpness(bgr: np.ndarray) -> float:
    if bgr is None or bgr.size == 0:
        return 0.0
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if bgr.ndim == 3 else bgr
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def _safe_crop(frame: np.ndarray, box: list[int] | tuple[int, int, int, int], pad: int = 8) -> np.ndarray:
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = [int(v) for v in box]
    cx1 = max(0, x1 - pad)
    cy1 = max(0, y1 - pad)
    cx2 = min(w, x2 + pad)
    cy2 = min(h, y2 + pad)
    if cx2 <= cx1 or cy2 <= cy1:
        return np.empty((0, 0, 3), dtype=np.uint8)
    return frame[cy1:cy2, cx1:cx2].copy()


def _save_preview_jpeg(path: Path, image: np.ndarray, max_width: int = 1280, quality: int = 84) -> None:
    h, w = image.shape[:2]
    out = image
    if w > max_width:
        scale = max_width / float(w)
        out = cv2.resize(image, (max_width, max(1, int(round(h * scale)))), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(path), out, [int(cv2.IMWRITE_JPEG_QUALITY), quality])


def _draw_plate_box(frame: np.ndarray, box: list[int] | tuple[int, int, int, int]) -> np.ndarray:
    out = frame.copy()
    h, w = out.shape[:2]
    x1, y1, x2, y2 = [int(v) for v in box]
    x1 = max(0, min(w - 1, x1))
    y1 = max(0, min(h - 1, y1))
    x2 = max(x1 + 1, min(w, x2))
    y2 = max(y1 + 1, min(h, y2))
    thickness = max(3, int(round(min(w, h) / 240)))
    cv2.rectangle(out, (x1, y1), (x2, y2), (0, 220, 90), thickness)
    return out


def _find_video_for_name(name: str, overrides: dict[str, Path]) -> Path | None:
    low = Path(name).name.lower()
    if low in overrides and overrides[low].exists():
        return overrides[low]

    # Direct filename match in data/videos or uploads/videos
    for folder in (DATA_VIDEOS_DIR, UPLOAD_VIDEOS_DIR, UPLOADS_DIR, PROJECT_ROOT / "data"):
        cand = folder / Path(name).name
        if cand.is_file() and cand.suffix.lower() in VIDEO_EXTS:
            return cand

    # Match via uploads/*_meta.json (newest first)
    meta_files = sorted(UPLOADS_DIR.glob("*_meta.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for mp in meta_files:
        try:
            meta = json.loads(mp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if Path(str(meta.get("filename") or "")).name.lower() == low:
            job_id = mp.name.replace("_meta.json", "")
            matches = [p for p in UPLOAD_VIDEOS_DIR.glob(f"{job_id}.*") if p.suffix.lower() in VIDEO_EXTS]
            if matches:
                return matches[0]
    return None


def _sample_frame_indices(total_frames: int, fps: float, sample_fps: float = 2.0, max_samples: int = 80) -> list[int]:
    if total_frames <= 0:
        return [0]
    step = max(1, int(round((fps or 25.0) / max(0.5, sample_fps))))
    idxs = list(range(0, total_frames, step))
    if len(idxs) > max_samples:
        picks = np.linspace(0, len(idxs) - 1, max_samples, dtype=int)
        idxs = [idxs[i] for i in picks]
    return idxs


def _read_frame_at_time(cap: cv2.VideoCapture, frame_time: float) -> tuple[np.ndarray | None, float]:
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    idx = max(0, int(round(frame_time * fps)))
    if total > 0:
        idx = min(total - 1, idx)
    cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
    ok, frame = cap.read()
    if not ok or frame is None:
        return None, 0.0
    return frame, round(idx / fps, 2)


def _find_best_detector_frame(
    video_path: Path,
    detector: VehicleDetector,
    sample_fps: float = 2.0,
    max_samples: int = 80,
) -> dict | None:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None

    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    indices = _sample_frame_indices(total, fps, sample_fps=sample_fps, max_samples=max_samples)
    detector.reset_tracker()

    best: dict | None = None
    try:
        for idx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            t_sec = round(idx / fps, 2)

            dets = detector.detect_and_track(frame)
            plate_box: tuple[int, int, int, int] | None = None
            plate_conf = 0.0

            if dets:
                # Try vehicles largest first via existing plate locator (real detector/model only)
                ordered = sorted(dets, key=lambda d: (d.bbox[2] - d.bbox[0]) * (d.bbox[3] - d.bbox[1]), reverse=True)
                for d in ordered:
                    loc = locate_plate(frame, d.bbox)
                    if loc is not None and loc.method in ("detector", "model"):
                        plate_box = tuple(int(v) for v in loc.bbox)
                        plate_conf = float(loc.confidence)
                        break

            if plate_box is None:
                raw_boxes = detect_plate_boxes(frame)
                if raw_boxes:
                    top = raw_boxes[0]
                    plate_box = (top.x1, top.y1, top.x2, top.y2)
                    plate_conf = float(top.confidence)

            if plate_box is None:
                continue

            x1, y1, x2, y2 = plate_box
            area = max(0, x2 - x1) * max(0, y2 - y1)
            crop = _safe_crop(frame, plate_box, pad=2)
            sharp = _sharpness(crop)
            # Combine sharpness and plate area so the winner is sharp with a large plate box
            rank = (min(sharp / 150.0, 2.5) * area, plate_conf)
            if best is None or rank > best["rank"]:
                best = {
                    "rank": rank,
                    "frame": frame.copy(),
                    "frame_time": t_sec,
                    "plate_box": [x1, y1, x2, y2],
                    "confidence": round(plate_conf, 4),
                    "area": area,
                    "sharpness": round(sharp, 1),
                }
    finally:
        cap.release()
    return best


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate annotated frames for saved test clips.")
    parser.add_argument(
        "--video",
        action="append",
        default=[],
        help="Override clip path as NAME=PATH (repeatable).",
    )
    parser.add_argument("--sample-fps", type=float, default=2.0)
    parser.add_argument("--max-samples", type=int, default=80)
    args = parser.parse_args()

    overrides: dict[str, Path] = {}
    for item in args.video:
        if "=" not in item:
            raise SystemExit(f"Invalid --video value '{item}'. Use NAME=PATH.")
        k, v = item.split("=", 1)
        overrides[Path(k.strip()).name.lower()] = Path(v.strip()).expanduser().resolve()

    if not SAVED_RESULTS_PATH.exists():
        raise SystemExit(f"Missing {SAVED_RESULTS_PATH}")
    data = json.loads(SAVED_RESULTS_PATH.read_text(encoding="utf-8"))
    SAVED_FRAMES_DIR.mkdir(parents=True, exist_ok=True)

    detector = VehicleDetector()

    for filename, entry in data.items():
        video_path = _find_video_for_name(filename, overrides)
        if video_path is None:
            print(f"[SKIP] {filename}: video file not found in uploads/ or data/")
            continue

        print(f"[SCAN] {filename} -> {video_path}")
        best = _find_best_detector_frame(
            video_path,
            detector,
            sample_fps=args.sample_fps,
            max_samples=args.max_samples,
        )

        out_frame_name = f"{filename}.jpg"
        out_crop_name = f"{filename}_crop.jpg"
        out_frame_path = SAVED_FRAMES_DIR / out_frame_name
        out_crop_path = SAVED_FRAMES_DIR / out_crop_name

        if best is not None:
            annotated = _draw_plate_box(best["frame"], best["plate_box"])
            crop = _safe_crop(best["frame"], best["plate_box"], pad=8)
            _save_preview_jpeg(out_frame_path, annotated)
            if crop.size > 0:
                cv2.imwrite(str(out_crop_path), crop, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            entry["frame_image"] = f"data/saved_frames/{out_frame_name}"
            entry["plate_crop_image"] = f"data/saved_frames/{out_crop_name}" if crop.size > 0 else ""
            entry["plate_box"] = best["plate_box"]
            entry["frame_time"] = best["frame_time"]
            entry["box_source"] = "detector"
            entry["confidence"] = best["confidence"]
            print(
                f"  -> detector box {best['plate_box']} at {best['frame_time']}s, "
                f"score={best['confidence']:.4f}, area={best['area']}, sharp={best['sharpness']}"
            )
        elif isinstance(entry.get("plate_box"), list) and len(entry["plate_box"]) == 4:
            cap = cv2.VideoCapture(str(video_path))
            try:
                frame, actual_t = _read_frame_at_time(cap, float(entry.get("frame_time") or 0.0))
            finally:
                cap.release()
            if frame is None:
                print(f"  -> manual fallback failed: could not read frame at {entry.get('frame_time')}s")
                continue
            box = [int(v) for v in entry["plate_box"]]
            annotated = _draw_plate_box(frame, box)
            crop = _safe_crop(frame, box, pad=8)
            _save_preview_jpeg(out_frame_path, annotated)
            if crop.size > 0:
                cv2.imwrite(str(out_crop_path), crop, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            entry["frame_image"] = f"data/saved_frames/{out_frame_name}"
            entry["plate_crop_image"] = f"data/saved_frames/{out_crop_name}" if crop.size > 0 else ""
            entry["plate_box"] = box
            entry["frame_time"] = actual_t
            entry["box_source"] = "manual"
            entry["confidence"] = None
            print(f"  -> manual box {box} at {actual_t}s (no detector hit)")
        else:
            print(f"  -> NO plate detected on any frame. Add 'plate_box' and 'frame_time' to saved_results.json and re-run.")

    SAVED_RESULTS_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Updated {SAVED_RESULTS_PATH}")


if __name__ == "__main__":
    main()
