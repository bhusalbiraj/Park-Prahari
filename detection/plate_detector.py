"""Pretrained ONNX license plate detector wrapper using `open-image-models`.

License transparency:
  - `open-image-models` Python package (v0.6.0, PyPI): MIT License.
  - Pretrained YOLOv9-tiny ONNX weights (`yolo-v9-t-384-license-plate-end2end`):
    architecture originates from `WongKinYiu/yolov9` (GPL-3.0). Keep this in mind
    if redistributing commercially; fine for local/server-side student prototype use.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
import threading

import numpy as np

DEFAULT_ONNX_MODEL = os.getenv("PLATE_ONNX_MODEL", "yolo-v9-t-384-license-plate-end2end")
# Keep session threshold low (~0.12) so downstream candidate filtering/ranking can inspect weak hits
DEFAULT_SESSION_CONF = float(os.getenv("PLATE_ONNX_SESSION_CONF", "0.12"))
DEFAULT_CONF = float(os.getenv("PLATE_ONNX_CONF", "0.18"))

_LOCK = threading.Lock()
_DETECTOR = None
_MODEL_NAME = DEFAULT_ONNX_MODEL
_LOAD_ERROR: str | None = None
_LOADING = False
_PROVIDERS_LOGGED = False


@dataclass
class DetectedPlateBox:
    x1: int
    y1: int
    x2: int
    y2: int
    confidence: float
    label: str = "License Plate"


def _get_session_providers(det) -> list[str]:
    if det is not None and hasattr(det, "model") and hasattr(det.model, "get_providers"):
        try:
            return list(det.model.get_providers())
        except Exception:
            return []
    return []


def get_plate_detector(model_name: str | None = None, conf_thresh: float | None = None):
    """Lazily initialize the pretrained ONNX plate detector forced to CPUExecutionProvider."""
    global _DETECTOR, _LOAD_ERROR, _LOADING, _MODEL_NAME, _PROVIDERS_LOGGED
    target = model_name or DEFAULT_ONNX_MODEL
    if _DETECTOR is not None:
        return _DETECTOR
    if _LOAD_ERROR is not None and model_name is None:
        return None
    if os.getenv("DISABLE_PLATE_DETECTOR", "0") == "1":
        _LOAD_ERROR = "Disabled via DISABLE_PLATE_DETECTOR=1"
        return None

    with _LOCK:
        if _DETECTOR is not None:
            return _DETECTOR
        if _LOAD_ERROR is not None and model_name is None:
            return None
        _LOADING = True
        try:
            from open_image_models import create_detector

            session_conf = min(
                DEFAULT_SESSION_CONF,
                conf_thresh if conf_thresh is not None else DEFAULT_SESSION_CONF,
            )
            _DETECTOR = create_detector(
                target,
                conf_thresh=session_conf,
                providers=["CPUExecutionProvider"],
            )
            _MODEL_NAME = target
            _LOAD_ERROR = None
            providers = _get_session_providers(_DETECTOR)
            if not _PROVIDERS_LOGGED:
                cpu_only = providers == ["CPUExecutionProvider"]
                print(
                    f"[PLATE] ONNX plate detector providers: {providers} "
                    f"(cpu_only={cpu_only})"
                )
                _PROVIDERS_LOGGED = True
            return _DETECTOR
        except Exception as exc:
            _LOAD_ERROR = f"open-image-models failed to load ({exc})"
            print(f"[PLATE] {_LOAD_ERROR}")
            return None
        finally:
            _LOADING = False


def preload_plate_detector() -> bool:
    """Eagerly load the ONNX plate detector at server startup."""
    det = get_plate_detector()
    if det is None:
        return False
    try:
        # Warm up ONNX session once so the first user request doesn't stall
        det.predict(np.zeros((256, 256, 3), dtype=np.uint8))
    except Exception:
        pass
    return True


def get_plate_detector_status() -> dict:
    providers = _get_session_providers(_DETECTOR)
    return {
        "model": _MODEL_NAME,
        "loaded": _DETECTOR is not None,
        "loading": _LOADING,
        "providers": providers,
        "cpu_only": providers == ["CPUExecutionProvider"] if providers else None,
        "default_conf": DEFAULT_CONF,
        "error": _LOAD_ERROR,
        "package_license": "MIT",
        "weights_note": "YOLOv9 architecture lineage (GPL-3.0); verify before commercial redistribution",
    }


def detect_plate_boxes(
    image: np.ndarray,
    conf_thresh: float = DEFAULT_CONF,
    max_results: int = 8,
) -> list[DetectedPlateBox]:
    """Run pretrained ONNX license plate detector on a BGR image (returns [] quietly on failure)."""
    if image is None or getattr(image, "size", 0) == 0 or image.ndim < 2 or min(image.shape[:2]) < 4:
        return []
    det = get_plate_detector()
    if det is None:
        return []
    try:
        raw_preds = det.predict(image)
    except Exception:
        return []

    boxes: list[DetectedPlateBox] = []
    h, w = image.shape[:2]
    for pred in raw_preds or []:
        conf = float(getattr(pred, "confidence", 0.0))
        if conf < conf_thresh:
            continue
        bb = getattr(pred, "bounding_box", None)
        if bb is None:
            continue
        x1 = max(0, min(w - 1, int(bb.x1)))
        y1 = max(0, min(h - 1, int(bb.y1)))
        x2 = max(x1 + 1, min(w, int(bb.x2)))
        y2 = max(y1 + 1, min(h, int(bb.y2)))
        boxes.append(
            DetectedPlateBox(
                x1=x1,
                y1=y1,
                x2=x2,
                y2=y2,
                confidence=round(conf, 4),
                label=str(getattr(pred, "label", "License Plate")),
            )
        )

    boxes.sort(key=lambda b: b.confidence, reverse=True)
    return boxes[:max_results]
