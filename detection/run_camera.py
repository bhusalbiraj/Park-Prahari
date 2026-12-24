"""Main detection loop connecting OpenCV + YOLO + OCR to the FastAPI backend.

Examples:
    # Run on a recorded demo video (recommended for hackathon stage demos)
    python3 detection/run_camera.py --source data/videos/demo.mp4

    # Run on a live webcam
    python3 detection/run_camera.py --source 0

    # Simulate a detection without any camera or video file
    python3 detection/run_camera.py --simulate --plate "BA 01 PA 1001" --zone Z1
    python3 detection/run_camera.py --simulate --plate "BA 02 CHA 2045" --zone Z2 --instant
    python3 detection/run_camera.py --simulate --plate "BA 01 PA 1002" --zone Z3 --leave-early
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
import time

import cv2
from dotenv import load_dotenv
import numpy as np
import requests

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / ".env")

from detection.debug_utils import DebugStageWriter
from detection.detector import VehicleDetector, draw_detections
from detection.plate_ocr import read_plate_pipeline, save_violation_photo
from detection.plate_voter import PlateVoter
from detection.zones import ZoneTimerManager, draw_zones, load_zones

DEFAULT_BACKEND = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")


class BackendClient:
    """Small requests wrapper for talking to the local Park Prahari FastAPI server."""

    def __init__(self, base_url: str = DEFAULT_BACKEND, timeout: float = 10.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def create_violation(
        self,
        plate: str,
        zone_code: str,
        track_id: str | None = None,
        source: str = "video",
        note: str | None = None,
        escalate_immediately: bool = False,
        warn_seconds: int | None = None,
    ) -> dict | None:
        payload = {
            "plate": plate,
            "zone_code": zone_code,
            "track_id": track_id,
            "source": source,
            "note": note,
            "escalate_immediately": escalate_immediately,
            "warn_seconds": warn_seconds,
        }
        try:
            res = requests.post(
                f"{self.base_url}/api/violations", json=payload, timeout=self.timeout
            )
            res.raise_for_status()
            return res.json()
        except Exception as exc:
            print(f"[API] Failed to create violation: {exc}")
            return None

    def upload_photo(self, violation_id: int, photo_path: Path) -> dict | None:
        try:
            with photo_path.open("rb") as f:
                res = requests.post(
                    f"{self.base_url}/api/violations/{violation_id}/photo",
                    files={"file": (photo_path.name, f, "image/jpeg")},
                    timeout=self.timeout,
                )
            res.raise_for_status()
            return res.json()
        except Exception as exc:
            print(f"[API] Failed to upload photo for #{violation_id}: {exc}")
            return None

    def escalate(self, violation_id: int, note: str | None = None) -> dict | None:
        try:
            res = requests.post(
                f"{self.base_url}/api/violations/{violation_id}/escalate",
                json={"note": note} if note else {},
                timeout=self.timeout,
            )
            res.raise_for_status()
            return res.json()
        except Exception as exc:
            print(f"[API] Failed to escalate #{violation_id}: {exc}")
            return None

    def cancel_by_track(self, track_id: str) -> dict | None:
        try:
            res = requests.post(
                f"{self.base_url}/api/violations/cancel-by-track/{track_id}",
                timeout=self.timeout,
            )
            res.raise_for_status()
            return res.json()
        except Exception as exc:
            print(f"[API] Failed to cancel track {track_id}: {exc}")
            return None


def make_synthetic_frame(plate: str, zone_code: str, status_label: str) -> np.ndarray:
    """Create a simple mock evidence snapshot for CLI simulation mode."""
    img = np.full((360, 640, 3), (36, 44, 58), dtype=np.uint8)
    cv2.rectangle(img, (180, 130), (460, 290), (70, 130, 190), -1)
    cv2.rectangle(img, (180, 130), (460, 290), (245, 245, 245), 3)
    cv2.rectangle(img, (235, 245), (405, 280), (245, 245, 245), -1)
    cv2.putText(img, plate, (248, 270), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (20, 20, 20), 2)
    cv2.putText(
        img,
        f"SIMULATED DETECTION | {zone_code} | {status_label}",
        (110, 68),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        (235, 235, 235),
        2,
    )
    cv2.putText(
        img,
        "PROTOTYPE - MOCK DATA (NO LIVE CAMERA USED)",
        (120, 330),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (180, 210, 240),
        1,
    )
    return img


def run_simulation(args: argparse.Namespace, client: BackendClient) -> None:
    """Simulate a full detection lifecycle against the backend without a video."""
    track_id = f"sim-{int(time.time())}"
    print(f"[SIM] Creating event for {args.plate} in {args.zone} (track={track_id})...")
    v = client.create_violation(
        plate=args.plate,
        zone_code=args.zone,
        track_id=track_id,
        source="simulate",
        note="CLI simulated detection (mock)",
        escalate_immediately=args.instant,
        warn_seconds=0 if args.instant else args.warn_seconds,
    )
    if not v:
        raise SystemExit("Backend did not respond. Start it first with: uvicorn backend.main:app --reload")

    vid = v["id"]
    print(f"[SIM] Violation #{vid} created with status='{v['status']}', repeat_count={v.get('current_repeat_count', 0)}")
    if v.get("spot_name"):
        print(f"[SIM] Suggested free spot: {v['spot_name']} (~{round(v.get('suggested_distance_m') or 0)}m)")
    print(f"[SIM] SMS preview: {v.get('sms_preview', '')}")

    frame = make_synthetic_frame(args.plate, args.zone, v["status"].upper())
    photo_path = save_violation_photo(frame, args.plate, args.zone, (180, 130, 460, 290))
    client.upload_photo(vid, photo_path)
    print(f"[SIM] Uploaded mock snapshot: {photo_path.name}")

    if v["status"] == "pending":
        print(f"[SIM] Instant alert active! Check the officer dashboard for #{vid}.")
        return

    wait_s = args.warn_seconds if args.warn_seconds is not None else 3
    if args.leave_early:
        print(f"[SIM] Waiting 2s then simulating vehicle leaving before timer ends...")
        time.sleep(2)
        res = client.cancel_by_track(track_id)
        print(f"[SIM] Auto-cancel result: {res}")
    else:
        print(f"[SIM] Waiting {wait_s}s grace period then escalating to officer dashboard...")
        time.sleep(wait_s)
        esc = client.escalate(vid, note="Countdown expired without vehicle moving (simulated)")
        print(f"[SIM] Escalated #{vid} -> status='{esc['status'] if esc else 'error'}'")


def run_video_loop(args: argparse.Namespace, client: BackendClient) -> None:
    """Run YOLO + ZoneTimerManager + OCR + backend sync on a video file or webcam."""
    source_val: str | int = int(args.source) if str(args.source).isdigit() else args.source
    if isinstance(source_val, str) and not Path(source_val).exists():
        raise SystemExit(
            f"Video file not found: {source_val}\n"
            "Drop a sample clip into data/videos/demo.mp4 or run with --simulate."
        )

    zones = load_zones()
    if args.warn_seconds is not None:
        for z in zones:
            z.warn_seconds = args.warn_seconds

    detector = VehicleDetector(model_name=args.model, conf=args.conf)
    detector.load()
    timers = ZoneTimerManager(exit_grace_seconds=2.0)
    voter = PlateVoter()
    debug_writer = DebugStageWriter("camera", enabled=args.debug)

    cap = cv2.VideoCapture(source_val)
    if not cap.isOpened():
        raise SystemExit(f"Could not open video source: {source_val}")

    print(f"[DETECTOR] Running on {source_val} with {len(zones)} zones. Press 'q' to quit.")
    frame_idx = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                if args.loop and isinstance(source_val, str):
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue
                break

            frame_idx += 1
            h, w = frame.shape[:2]
            detections = detector.detect_and_track(frame)
            det_by_track = {d.track_id: d for d in detections}

            # Check which zone each vehicle's bottom-centre tyre anchor falls into
            hits = []
            for det in detections:
                ax, ay = det.anchor_point
                for zone in zones:
                    if zone.contains_point(ax, ay, w, h):
                        hits.append((det.track_id, zone))

            # Collect multi-frame plate votes for vehicles actively inside a zone
            if frame_idx % 5 == 0:
                for tid, _zone in hits:
                    det = det_by_track.get(tid)
                    if det is not None:
                        res = read_plate_pipeline(
                            frame,
                            det.bbox,
                            debug_writer=debug_writer,
                            debug_label=f"t{tid}_f{frame_idx}",
                        )
                        if res.ocr_method == "ocr" and res.normalized_plate:
                            voter.add_reading(tid, res.raw_text, res.confidence, method=res.locator_method)

            now = time.monotonic()
            events = timers.update(hits, now=now)

            # 1) Entered zone -> read plate (with staged pipeline) & start warning countdown
            for timer in events["entered"]:
                det = det_by_track.get(timer.track_id)
                default_plate = args.default_plate
                plate = default_plate
                method = "mock_fallback"
                conf_score = 0.0
                if det is not None:
                    res = read_plate_pipeline(
                        frame,
                        det.bbox,
                        debug_writer=debug_writer,
                        debug_label=f"enter_t{timer.track_id}",
                    )
                    if res.ocr_method == "ocr" and res.normalized_plate:
                        voter.add_reading(timer.track_id, res.raw_text, res.confidence, method=res.locator_method)
                        voted = voter.best_plate(timer.track_id)
                        plate = voted.normalized if voted else res.normalized_plate
                        method = res.locator_method
                        conf_score = voted.confidence if voted else res.confidence
                    elif args.manual_plate:
                        try:
                            entered = input("[OCR fallback] Enter plate number (blank to skip): ").strip()
                            if entered:
                                plate = entered
                                method = "manual"
                        except EOFError:
                            pass
                timer.plate = plate
                v = client.create_violation(
                    plate=plate,
                    zone_code=timer.zone.code,
                    track_id=timer.track_id,
                    source="video" if isinstance(source_val, str) else "camera",
                    note=f"Detected via YOLO (locator={method}, conf={conf_score:.2f})",
                    escalate_immediately=False,
                    warn_seconds=timer.zone.warn_seconds,
                )
                if v:
                    timer.violation_id = v["id"]
                    timer.warn_sent = True
                    print(f"[EVENT] Entered {timer.zone.code}: {plate} -> violation #{v['id']} ({v['status']})")

            # 2) Countdown expired -> upload photo proof and escalate to officer dashboard
            for timer in events["escalated"]:
                if timer.violation_id is None:
                    continue
                det = det_by_track.get(timer.track_id)
                snap = save_violation_photo(
                    frame,
                    timer.plate or args.default_plate,
                    timer.zone.code,
                    det.bbox if det else None,
                )
                client.upload_photo(timer.violation_id, snap)
                client.escalate(timer.violation_id, note="Vehicle stayed past grace period")
                print(f"[EVENT] Escalated #{timer.violation_id} ({timer.plate}) in {timer.zone.code}")

            # 3) Vehicle left zone -> auto-cancel if it was still in warning state
            for timer in events["exited"]:
                if not timer.escalated and timer.violation_id is not None:
                    res = client.cancel_by_track(timer.track_id)
                    print(f"[EVENT] Left {timer.zone.code} in time -> auto-cancelled track {timer.track_id}: {res}")

            # Build visual labels for display
            labels = {}
            for timer in timers.active.values():
                if timer.escalated:
                    labels[timer.track_id] = (f"VIOLATION {timer.plate or ''}", (40, 40, 235))
                else:
                    rem = timer.remaining(now)
                    labels[timer.track_id] = (f"WARN {rem:.1f}s {timer.plate or ''}", (0, 175, 255))

            if not args.headless:
                draw_zones(frame, zones)
                draw_detections(frame, detections, labels)
                cv2.putText(
                    frame,
                    f"Park Prahari Demo (Mock Data) | frame {frame_idx} | active={len(timers.active)}",
                    (12, 26),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (255, 255, 255),
                    2,
                )
                cv2.imshow("Park Prahari - Detection", frame)
                if (cv2.waitKey(1) & 0xFF) == ord("q"):
                    break
    finally:
        cap.release()
        cv2.destroyAllWindows()


def main() -> None:
    parser = argparse.ArgumentParser(description="Park Prahari YOLO detector runner")
    parser.add_argument("--source", default="data/videos/demo.mp4", help="Video file path or webcam index (0)")
    parser.add_argument("--backend", default=DEFAULT_BACKEND, help="FastAPI backend URL")
    parser.add_argument("--model", default=os.getenv("YOLO_MODEL", "yolov8n.pt"))
    parser.add_argument("--conf", type=float, default=float(os.getenv("YOLO_CONF", "0.35")))
    parser.add_argument("--warn-seconds", type=int, default=None, help="Override warn countdown")
    parser.add_argument("--default-plate", default="BA 01 PA 1001", help="Fallback mock plate if OCR unavailable")
    parser.add_argument("--manual-plate", action="store_true", help="Prompt in terminal if OCR fails")
    parser.add_argument("--loop", action="store_true", help="Loop the demo video continuously")
    parser.add_argument("--headless", action="store_true", help="Disable OpenCV preview window")
    parser.add_argument("--debug", action="store_true", help="Save stage crops/variants to debug/ folder")

    # Simulation mode flags
    parser.add_argument("--simulate", action="store_true", help="Simulate a detection without any video")
    parser.add_argument("--plate", default="BA 01 PA 1001", help="Plate to use with --simulate")
    parser.add_argument("--zone", default="Z1", help="Zone code (Z1..Z5) to use with --simulate")
    parser.add_argument("--instant", action="store_true", help="Escalate immediately without waiting")
    parser.add_argument("--leave-early", action="store_true", help="Simulate vehicle leaving before timer ends")
    args = parser.parse_args()

    client = BackendClient(args.backend)
    if args.simulate:
        run_simulation(args, client)
    else:
        run_video_loop(args, client)


if __name__ == "__main__":
    main()
