"""Zone polygons, drawing helpers, and warn-first countdown timer.

Run interactively to click custom zone polygons on a video frame:
    python3 detection/zones.py --draw --video data/videos/demo.mp4 --code Z1 --type no_parking
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
import time

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ZONES_CONFIG = PROJECT_ROOT / "data" / "zones_config.json"

# BGR colors for OpenCV overlays
ZONE_COLORS = {
    "no_parking": (0, 165, 255),      # amber/orange
    "footpath": (180, 90, 220),       # purple
    "ambulance_lane": (45, 45, 230),  # urgent crimson red
}


@dataclass
class Zone:
    code: str
    name: str
    zone_type: str
    warn_seconds: int
    polygon: list[tuple[float, float]]  # normalized (x, y) in [0, 1]

    def pixel_polygon(self, frame_w: int, frame_h: int) -> np.ndarray:
        pts = [[int(x * frame_w), int(y * frame_h)] for x, y in self.polygon]
        return np.array(pts, dtype=np.int32)

    def contains_point(self, px: float, py: float, frame_w: int, frame_h: int) -> bool:
        poly = self.pixel_polygon(frame_w, frame_h)
        # Returns >= 0 if point is inside or on the edge of the polygon
        return cv2.pointPolygonTest(poly, (float(px), float(py)), False) >= 0


@dataclass
class ActiveTimer:
    track_id: str
    zone: Zone
    entered_at: float
    last_seen_at: float
    warn_sent: bool = False
    escalated: bool = False
    violation_id: int | None = None
    plate: str | None = None
    extra: dict = field(default_factory=dict)

    def elapsed(self, now: float) -> float:
        return max(0.0, now - self.entered_at)

    def remaining(self, now: float) -> float:
        if self.zone.zone_type == "ambulance_lane":
            return 0.0
        return max(0.0, self.zone.warn_seconds - self.elapsed(now))


class ZoneTimerManager:
    """Tracks vehicles inside zones and emits enter / escalate / exit events."""

    def __init__(self, exit_grace_seconds: float = 2.0):
        # Short grace window avoids flickering if YOLO misses a vehicle for 1-2 frames
        self.exit_grace_seconds = exit_grace_seconds
        self.active: dict[tuple[str, str], ActiveTimer] = {}

    def update(
        self,
        detections_in_zones: list[tuple[str, Zone]],
        now: float | None = None,
    ) -> dict[str, list[ActiveTimer]]:
        """Process current frame's (track_id, zone) hits and return lifecycle events."""
        now = time.monotonic() if now is None else now
        seen_keys: set[tuple[str, str]] = set()
        events: dict[str, list[ActiveTimer]] = {
            "entered": [],
            "escalated": [],
            "exited": [],
        }

        for track_id, zone in detections_in_zones:
            key = (str(track_id), zone.code)
            seen_keys.add(key)
            if key not in self.active:
                timer = ActiveTimer(
                    track_id=str(track_id),
                    zone=zone,
                    entered_at=now,
                    last_seen_at=now,
                )
                self.active[key] = timer
                events["entered"].append(timer)
                # Ambulance lanes skip the countdown and escalate immediately
                if zone.zone_type == "ambulance_lane" or zone.warn_seconds <= 0:
                    timer.escalated = True
                    events["escalated"].append(timer)
            else:
                timer = self.active[key]
                timer.last_seen_at = now
                if not timer.escalated and timer.elapsed(now) >= zone.warn_seconds:
                    timer.escalated = True
                    events["escalated"].append(timer)

        # Any timer missing longer than exit_grace_seconds has left the zone
        stale_keys = [
            key
            for key, timer in self.active.items()
            if key not in seen_keys and (now - timer.last_seen_at) >= self.exit_grace_seconds
        ]
        for key in stale_keys:
            timer = self.active.pop(key)
            events["exited"].append(timer)

        return events


def load_zones(config_path: Path | None = None) -> list[Zone]:
    path = config_path or DEFAULT_ZONES_CONFIG
    data = json.loads(path.read_text(encoding="utf-8"))
    zones: list[Zone] = []
    for item in data.get("zones", []):
        ztype = item["zone_type"]
        warn_s = 0 if ztype == "ambulance_lane" else int(item.get("warn_seconds", 10))
        zones.append(
            Zone(
                code=item["code"],
                name=item["name"],
                zone_type=ztype,
                warn_seconds=warn_s,
                polygon=[(float(p[0]), float(p[1])) for p in item["polygon"]],
            )
        )
    return zones


def draw_zones(frame: np.ndarray, zones: list[Zone], alpha: float = 0.22) -> np.ndarray:
    """Draw semi-transparent labeled zone polygons onto an OpenCV frame."""
    h, w = frame.shape[:2]
    overlay = frame.copy()

    for zone in zones:
        color = ZONE_COLORS.get(zone.zone_type, (0, 200, 255))
        poly = zone.pixel_polygon(w, h)
        cv2.fillPoly(overlay, [poly], color)
        cv2.polylines(frame, [poly], isClosed=True, color=color, thickness=2)

        # Put compact label near the first vertex
        lx, ly = int(poly[0][0]), max(22, int(poly[0][1]) - 8)
        tag = f"{zone.code}: {zone.zone_type.replace('_', ' ').upper()}"
        if zone.zone_type == "ambulance_lane":
            tag += " (INSTANT)"
        else:
            tag += f" ({zone.warn_seconds}s)"
        cv2.putText(
            frame,
            tag,
            (lx, ly),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (0, 0, 0),
            3,
            cv2.LINE_AA,
        )
        cv2.putText(
            frame,
            tag,
            (lx, ly),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )

    cv2.addWeighted(overlay, alpha, frame, 1 - alpha, 0, frame)
    return frame


def interactive_draw_zone(video_path: str, code: str, name: str, zone_type: str, warn_seconds: int) -> None:
    """Let a user click polygon corners on the first frame of a video and save to JSON."""
    cap = cv2.VideoCapture(video_path)
    ok, frame = cap.read()
    cap.release()
    if not ok:
        raise RuntimeError(f"Could not read a frame from {video_path}")

    h, w = frame.shape[:2]
    clicked: list[tuple[int, int]] = []
    win = f"Click polygon for {code} (Enter=save, r=reset, q=cancel)"

    def on_mouse(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            clicked.append((x, y))

    cv2.namedWindow(win)
    cv2.setMouseCallback(win, on_mouse)

    while True:
        preview = frame.copy()
        if clicked:
            pts = np.array(clicked, dtype=np.int32)
            cv2.polylines(preview, [pts], len(clicked) >= 3, ZONE_COLORS.get(zone_type, (0, 200, 255)), 2)
            for px, py in clicked:
                cv2.circle(preview, (px, py), 5, (0, 255, 255), -1)
        cv2.putText(
            preview,
            "Left-click corners | Enter: save | r: reset | q: quit",
            (14, 28),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (255, 255, 255),
            2,
        )
        cv2.imshow(win, preview)
        key = cv2.waitKey(30) & 0xFF
        if key == ord("r"):
            clicked.clear()
        elif key == ord("q"):
            cv2.destroyAllWindows()
            print("Cancelled without saving.")
            return
        elif key in (13, 10) and len(clicked) >= 3:
            break

    cv2.destroyAllWindows()
    norm_poly = [[round(x / w, 4), round(y / h, 4)] for x, y in clicked]
    data = json.loads(DEFAULT_ZONES_CONFIG.read_text(encoding="utf-8"))
    zones_list = data.get("zones", [])
    updated = False
    for z in zones_list:
        if z["code"].upper() == code.upper():
            z.update(
                {
                    "name": name or z["name"],
                    "zone_type": zone_type,
                    "warn_seconds": 0 if zone_type == "ambulance_lane" else warn_seconds,
                    "polygon": norm_poly,
                }
            )
            updated = True
            break
    if not updated:
        zones_list.append(
            {
                "code": code.upper(),
                "name": name or code.upper(),
                "zone_type": zone_type,
                "warn_seconds": 0 if zone_type == "ambulance_lane" else warn_seconds,
                "polygon": norm_poly,
            }
        )
    data["zones"] = zones_list
    DEFAULT_ZONES_CONFIG.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"Saved zone {code.upper()} with {len(norm_poly)} points to {DEFAULT_ZONES_CONFIG}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Manage Park Prahari detection zones")
    parser.add_argument("--draw", action="store_true", help="Click polygon points on a video frame")
    parser.add_argument("--video", type=str, help="Path to sample video or image")
    parser.add_argument("--code", type=str, default="Z1")
    parser.add_argument("--name", type=str, default="")
    parser.add_argument("--type", choices=["no_parking", "footpath", "ambulance_lane"], default="no_parking")
    parser.add_argument("--warn-seconds", type=int, default=10)
    args = parser.parse_args()

    if args.draw:
        if not args.video:
            raise SystemExit("Please pass --video path/to/video.mp4 with --draw")
        interactive_draw_zone(args.video, args.code, args.name, args.type, args.warn_seconds)
    else:
        for z in load_zones():
            print(f"{z.code} | {z.zone_type} | warn={z.warn_seconds}s | {len(z.polygon)} pts | {z.name}")
