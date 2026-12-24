"""Backwards-compatible re-export of Stage 1 vehicle detector."""

from detection.vehicle_detector import (
    VEHICLE_CLASSES,
    VEHICLE_DISPLAY_LABELS,
    VehicleDetection,
    VehicleDetector,
    crop_vehicle,
    draw_detections,
)

__all__ = [
    "VEHICLE_CLASSES",
    "VEHICLE_DISPLAY_LABELS",
    "VehicleDetection",
    "VehicleDetector",
    "crop_vehicle",
    "draw_detections",
]
