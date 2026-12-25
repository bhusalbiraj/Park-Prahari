"""Background model preloader and shared YOLO cache so scans start faster without changing results."""

from __future__ import annotations

import threading
import time

from detection.plate_detector import get_plate_detector_status, preload_plate_detector
from detection.plate_ocr_engine import get_ocr_status, preload_ocr_reader
from detection.vehicle_detector import VehicleDetector

_LOCK = threading.Lock()
_YOLO_CACHE: dict[str, VehicleDetector] = {}
_YOLO_RUN_LOCK = threading.Lock()
_STARTED = False
_DONE = False
_STARTED_AT: float | None = None
_YOLO_READY = False
_YOLO_ERROR: str | None = None


def get_cached_vehicle_detector(conf: float = 0.30, model_name: str | None = None) -> tuple[VehicleDetector, threading.Lock]:
    """Return a cached loaded VehicleDetector instance plus the lock guarding tracker state."""
    key = model_name or "default"
    with _LOCK:
        det = _YOLO_CACHE.get(key)
        if det is None:
            det = VehicleDetector(model_name=model_name, conf=conf)
            _YOLO_CACHE[key] = det
    det.load()
    return det, _YOLO_RUN_LOCK


def _run_preload() -> None:
    global _DONE, _YOLO_READY, _YOLO_ERROR
    try:
        try:
            det, _lock = get_cached_vehicle_detector()
            if det._model is not None:
                _YOLO_READY = True
        except Exception as exc:
            _YOLO_ERROR = str(exc)
            print(f"[PRELOAD] YOLO preload skipped ({exc})")

        try:
            ok = preload_plate_detector()
            if ok:
                st = get_plate_detector_status()
                print(
                    f"[PRELOAD] ONNX plate detector ready: providers={st.get('providers')} "
                    f"cpu_only={st.get('cpu_only')}"
                )
        except Exception as exc:
            print(f"[PRELOAD] Plate detector preload skipped ({exc})")

        try:
            preload_ocr_reader()
        except Exception as exc:
            print(f"[PRELOAD] EasyOCR preload skipped ({exc})")
    finally:
        _DONE = True
        elapsed = round(time.monotonic() - (_STARTED_AT or time.monotonic()), 1)
        print(f"[PRELOAD] Model warmup finished in {elapsed}s")


def start_background_preload() -> None:
    """Start preloading YOLO, ONNX plate detector, and EasyOCR once in a daemon thread."""
    global _STARTED, _STARTED_AT
    with _LOCK:
        if _STARTED:
            return
        _STARTED = True
        _STARTED_AT = time.monotonic()
    t = threading.Thread(target=_run_preload, name="pp-model-preload", daemon=True)
    t.start()


def get_models_status() -> dict:
    plate_det = get_plate_detector_status()
    ocr = get_ocr_status()
    elapsed = round(time.monotonic() - _STARTED_AT, 1) if _STARTED_AT else 0.0
    all_ready = _YOLO_READY and (plate_det.get("loaded") or plate_det.get("error") is not None) and (
        ocr.get("loaded") or not ocr.get("available") or ocr.get("error") is not None
    )
    return {
        "preload_started": _STARTED,
        "preload_done": _DONE,
        "all_ready": bool(all_ready),
        "elapsed_sec": elapsed,
        "yolo": {"ready": _YOLO_READY, "error": _YOLO_ERROR},
        "plate_detector": plate_det,
        "ocr": ocr,
    }
