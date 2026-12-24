"""Stage 1: Pretrained Ultralytics YOLO vehicle detection & multi-frame tracking.

Detects cars, motorcycles (bikes/scooters), buses, and trucks using pretrained
COCO weights and assigns persistent track IDs via Ultralytics' built-in tracker.
"""

from __future__ import annotations

from dataclasses import dataclass
import os

import cv2
import numpy as np

# COCO vehicle class IDs: car (2), motorcycle (3), bus (5), truck (7).
# Motorcycles/scooters are the most common vehicles on Kathmandu roads.
VEHICLE_CLASSES = {
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck",
}

VEHICLE_DISPLAY_LABELS = {
    "car": "car",
    "motorcycle": "bike/scooter",
    "bus": "bus",
    "truck": "truck",
}


@dataclass
class VehicleDetection:
    track_id: str
    class_name: str
    confidence: float
    bbox: tuple[int, int, int, int]  # (x1, y1, x2, y2)

    @property
    def display_name(self) -> str:
        return VEHICLE_DISPLAY_LABELS.get(self.class_name, self.class_name)

    @property
    def anchor_point(self) -> tuple[float, float]:
        """Bottom-centre point (where the tyres touch the road/footpath)."""
        x1, _y1, x2, y2 = self.bbox
        return ((x1 + x2) / 2.0, float(y2))


class VehicleDetector:
    """Thin wrapper around Ultralytics YOLO with vehicle filtering and tracking."""

    def __init__(
        self,
        model_name: str | None = None,
        conf: float | None = None,
        tracker: str | None = None,
    ):
        self.model_name = model_name or os.getenv("YOLO_MODEL", "yolov8n.pt")
        self.conf = conf if conf is not None else float(os.getenv("YOLO_CONF", "0.35"))
        self.tracker = tracker or os.getenv("YOLO_TRACKER", "bytetrack.yaml")
        self._model = None

    def load(self) -> None:
        if self._model is not None:
            return
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise RuntimeError(
                "ultralytics is not installed. Run: pip install ultralytics"
            ) from exc

        try:
            self._model = YOLO(self.model_name)
        except Exception as exc:
            raise RuntimeError(
                f"Failed to load YOLO weights '{self.model_name}'. "
                "If offline, download yolov8n.pt manually and place it in the project root, "
                "or set YOLO_MODEL in .env to the local .pt path."
            ) from exc

    def reset_tracker(self) -> None:
        """Reset internal tracker state before starting a new video file."""
        if self._model is not None and hasattr(self._model, "predictor") and self._model.predictor is not None:
            if hasattr(self._model.predictor, "trackers"):
                for t in self._model.predictor.trackers:
                    if hasattr(t, "reset"):
                        t.reset()

    def detect_and_track(self, frame: np.ndarray) -> list[VehicleDetection]:
        """Run YOLO tracking on one frame and return detected vehicles with track IDs."""
        self.load()
        results = self._model.track(
            frame,
            persist=True,
            tracker=self.tracker,
            classes=list(VEHICLE_CLASSES.keys()),
            conf=self.conf,
            verbose=False,
        )
        detections: list[VehicleDetection] = []
        if not results:
            return detections

        boxes = results[0].boxes
        if boxes is None or len(boxes) == 0:
            return detections

        for idx, box in enumerate(boxes):
            cls_id = int(box.cls[0].item())
            if cls_id not in VEHICLE_CLASSES:
                continue
            x1, y1, x2, y2 = [int(v) for v in box.xyxy[0].tolist()]
            conf = float(box.conf[0].item())
            if box.id is not None:
                tid = str(int(box.id[0].item()))
            else:
                tid = f"tmp-{idx}"
            detections.append(
                VehicleDetection(
                    track_id=tid,
                    class_name=VEHICLE_CLASSES[cls_id],
                    confidence=conf,
                    bbox=(x1, y1, x2, y2),
                )
            )
        return detections


def crop_vehicle(frame: np.ndarray, bbox: tuple[int, int, int, int], pad: int = 8) -> np.ndarray:
    """Crop a detected vehicle region safely inside frame boundaries."""
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = bbox
    return frame[max(0, y1 - pad) : min(h, y2 + pad), max(0, x1 - pad) : min(w, x2 + pad)].copy()


def draw_detections(
    frame: np.ndarray,
    detections: list[VehicleDetection],
    labels_by_track: dict[str, tuple[str, tuple[int, int, int]]] | None = None,
) -> np.ndarray:
    """Draw bounding boxes, tyre anchor dots, and optional zone/countdown labels."""
    labels_by_track = labels_by_track or {}
    for det in detections:
        x1, y1, x2, y2 = det.bbox
        text, color = labels_by_track.get(
            det.track_id,
            (f"#{det.track_id} {det.display_name} {det.confidence:.2f}", (60, 200, 95)),
        )
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        ax, ay = int(det.anchor_point[0]), int(det.anchor_point[1])
        cv2.circle(frame, (ax, ay), 5, color, -1)
        cv2.circle(frame, (ax, ay), 6, (255, 255, 255), 1)
        cv2.putText(
            frame,
            text,
            (x1, max(20, y1 - 8)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.52,
            (0, 0, 0),
            3,
            cv2.LINE_AA,
        )
        cv2.putText(
            frame,
            text,
            (x1, max(20, y1 - 8)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.52,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )
    return frame
