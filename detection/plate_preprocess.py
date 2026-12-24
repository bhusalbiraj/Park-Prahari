"""Stage 3: Preprocessing plate crops before OCR.

Produces 3 complementary image variants:
  1. `clahe_gray`      — padded, grayscale, upscaled >=300px wide, deskewed, CLAHE contrast
  2. `denoised_sharp`  — denoised and mildly sharpened grayscale for blurry frames
  3. `adaptive_thresh` — adaptive thresholded binary image for harsh shadows/glare
"""

from __future__ import annotations

import cv2
import numpy as np


def pad_plate_crop(crop: np.ndarray, pad_ratio: float = 0.08) -> np.ndarray:
    """Add small border padding so characters near edges aren't clipped by OCR."""
    if crop is None or crop.size == 0:
        return np.empty((0, 0), dtype=np.uint8)
    h, w = crop.shape[:2]
    py = max(4, int(round(h * pad_ratio)))
    px = max(6, int(round(w * pad_ratio)))
    return cv2.copyMakeBorder(crop, py, py, px, px, cv2.BORDER_REPLICATE)


def to_grayscale(image: np.ndarray) -> np.ndarray:
    if image.ndim == 2:
        return image.copy()
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def upscale_min_width(gray: np.ndarray, min_width: int = 300) -> np.ndarray:
    """Upscale small plate crops smoothly using cubic interpolation."""
    h, w = gray.shape[:2]
    if w >= min_width or w <= 0 or h <= 0:
        return gray
    scale = float(min_width) / float(w)
    new_w = max(min_width, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    return cv2.resize(gray, (new_w, new_h), interpolation=cv2.INTER_CUBIC)


def estimate_skew_angle(gray: np.ndarray, max_angle: float = 20.0) -> float:
    """Estimate plate tilt angle in degrees using Hough line segments."""
    if gray is None or getattr(gray, "size", 0) == 0:
        return 0.0
    edges = cv2.Canny(gray, 50, 150, apertureSize=3)
    lines = cv2.HoughLinesP(
        edges,
        1,
        np.pi / 180.0,
        threshold=40,
        minLineLength=max(20, int(gray.shape[1] * 0.25)),
        maxLineGap=10,
    )
    if lines is None:
        return 0.0
    arr = np.asarray(lines)
    if arr.size == 0 or arr.size % 4 != 0:
        return 0.0
    segments = arr.reshape(-1, 4)

    angles: list[float] = []
    for x1, y1, x2, y2 in segments:
        if x2 == x1:
            continue
        angle = float(np.degrees(np.arctan2(float(y2 - y1), float(x2 - x1))))
        if -max_angle <= angle <= max_angle:
            angles.append(angle)
    if not angles:
        return 0.0
    return float(np.median(angles))


def deskew_plate(gray: np.ndarray, min_angle: float = 1.5, max_angle: float = 20.0) -> tuple[np.ndarray, float]:
    """Rotate a tilted plate back to horizontal when skew exceeds `min_angle`."""
    try:
        angle = estimate_skew_angle(gray, max_angle=max_angle)
        if abs(angle) < min_angle:
            return gray, 0.0
        h, w = gray.shape[:2]
        center = (w / 2.0, h / 2.0)
        mat = cv2.getRotationMatrix2D(center, angle, 1.0)
        rotated = cv2.warpAffine(
            gray,
            mat,
            (w, h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REPLICATE,
        )
        return rotated, round(angle, 2)
    except Exception as exc:
        print(f"[PREPROCESS] Deskew skipped ({exc}).")
        return gray, 0.0


def apply_clahe(gray: np.ndarray, clip_limit: float = 2.5, tile_grid: tuple[int, int] = (8, 8)) -> np.ndarray:
    clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=tile_grid)
    return clahe.apply(gray)


def is_two_line_crop(image: np.ndarray, max_aspect: float = 2.35) -> bool:
    """Return True when a plate crop is squarish enough to likely hold two lines (e.g. Nepali bikes)."""
    if image is None or getattr(image, "size", 0) == 0:
        return False
    h, w = image.shape[:2]
    if h < 20 or w < 20:
        return False
    return (w / float(h)) <= max_aspect


def split_two_line_plate(image: np.ndarray, overlap_ratio: float = 0.10) -> tuple[np.ndarray, np.ndarray]:
    """Split a squarish two-line plate into top and bottom halves with slight vertical overlap."""
    h, w = image.shape[:2]
    mid = h // 2
    ov = max(2, int(round(h * overlap_ratio)))
    top = image[: min(h, mid + ov), :].copy()
    bottom = image[max(0, mid - ov) :, :].copy()
    return top, bottom


def preprocess_plate_variants(crop: np.ndarray, min_width: int = 300) -> tuple[dict[str, np.ndarray], float]:
    """Return `(variants_dict, deskew_angle_deg)` for a raw BGR/gray plate crop.

    Deskew and each individual variant are guarded so a failure skips only that
    step/variant instead of crashing the whole pipeline.
    """
    if crop is None or getattr(crop, "size", 0) == 0:
        return {}, 0.0

    padded = pad_plate_crop(crop)
    gray = to_grayscale(padded)
    upscaled = upscale_min_width(gray, min_width=min_width)

    try:
        deskewed, angle = deskew_plate(upscaled)
    except Exception as exc:
        print(f"[PREPROCESS] Deskew failed ({exc}); continuing without rotation.")
        deskewed, angle = upscaled, 0.0

    variants: dict[str, np.ndarray] = {}
    base_for_denoise = deskewed

    # Variant 1: CLAHE local contrast enhancement
    try:
        clahe_img = apply_clahe(deskewed)
        variants["clahe_gray"] = clahe_img
        base_for_denoise = clahe_img
    except Exception as exc:
        print(f"[PREPROCESS] Skipping clahe_gray variant ({exc}).")

    # Variant 2: Denoised + gentle unsharp mask for motion blur / compression noise
    denoised = base_for_denoise
    try:
        denoised = cv2.fastNlMeansDenoising(
            base_for_denoise, None, h=8, templateWindowSize=7, searchWindowSize=21
        )
        gaussian = cv2.GaussianBlur(denoised, (0, 0), 1.4)
        sharpened = cv2.addWeighted(denoised, 1.5, gaussian, -0.5, 0)
        variants["denoised_sharp"] = sharpened
    except Exception as exc:
        print(f"[PREPROCESS] Skipping denoised_sharp variant ({exc}).")

    # Variant 3: Adaptive threshold (Gaussian) for harsh glare or shadows
    try:
        block_size = max(15, (min(denoised.shape[:2]) // 8) | 1)
        adaptive = cv2.adaptiveThreshold(
            denoised,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            block_size,
            9,
        )
        variants["adaptive_thresh"] = adaptive
    except Exception as exc:
        print(f"[PREPROCESS] Skipping adaptive_thresh variant ({exc}).")

    if not variants:
        variants["clahe_gray"] = deskewed

    return variants, angle
