"""Stage 3: Preprocessing plate crops before OCR.

Produces 4 complementary image variants (upscaled >= 400px wide):
  1. `clahe_gray`      — padded, grayscale, deskewed (perspective + Hough), CLAHE contrast
  2. `denoised_sharp`  — unpadded, denoised and sharpened grayscale for blurry frames
  3. `adaptive_thresh` — adaptive thresholded binary image for harsh shadows/glare
  4. `inverted_clahe`  — inverted contrast image for white-on-red / white-on-black plates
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


def _order_quad_points(pts: np.ndarray) -> np.ndarray:
    """Order 4 corner points as (top-left, top-right, bottom-right, bottom-left)."""
    rect = np.zeros((4, 2), dtype=np.float32)
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def perspective_deskew_plate(gray: np.ndarray, min_area_ratio: float = 0.45) -> tuple[np.ndarray, bool]:
    """Warp a tilted 4-corner plate contour flat. Wrapped safely so failures skip quietly."""
    try:
        if gray is None or getattr(gray, "size", 0) == 0 or min(gray.shape[:2]) < 24:
            return gray, False
        h, w = gray.shape[:2]
        img_area = float(h * w)
        blur = cv2.bilateralFilter(gray, 7, 40, 40)
        edges = cv2.Canny(blur, 50, 150)
        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        contours = sorted(contours, key=cv2.contourArea, reverse=True)[:5]

        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < img_area * min_area_ratio or area > img_area * 0.98:
                continue
            peri = cv2.arcLength(cnt, True)
            approx = cv2.approxPolyDP(cnt, 0.03 * peri, True)
            if len(approx) != 4:
                continue
            pts = _order_quad_points(approx.reshape(4, 2).astype(np.float32))
            width_a = float(np.linalg.norm(pts[2] - pts[3]))
            width_b = float(np.linalg.norm(pts[1] - pts[0]))
            height_a = float(np.linalg.norm(pts[1] - pts[2]))
            height_b = float(np.linalg.norm(pts[0] - pts[3]))
            dst_w = max(40, int(round(max(width_a, width_b))))
            dst_h = max(20, int(round(max(height_a, height_b))))
            aspect = dst_w / float(dst_h)
            if not (1.1 <= aspect <= 6.5):
                continue
            dst = np.array(
                [[0, 0], [dst_w - 1, 0], [dst_w - 1, dst_h - 1], [0, dst_h - 1]],
                dtype=np.float32,
            )
            mat = cv2.getPerspectiveTransform(pts, dst)
            warped = cv2.warpPerspective(
                gray, mat, (dst_w, dst_h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
            )
            return warped, True
        return gray, False
    except Exception as exc:
        print(f"[PREPROCESS] Perspective deskew skipped ({exc}).")
        return gray, False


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


def preprocess_plate_variants(crop: np.ndarray, min_width: int = 400) -> tuple[dict[str, np.ndarray], float]:
    """Return `(variants_dict, deskew_angle_deg)` for a raw BGR/gray plate crop.

    Produces 4 complementary variants (padded and unpadded, upscaled >= 400px wide):
      - `clahe_gray`      (padded, deskewed, CLAHE)
      - `denoised_sharp`  (unpadded, deskewed, denoised + sharpened)
      - `adaptive_thresh` (adaptive threshold on denoised crop)
      - `inverted_clahe`  (inverted CLAHE for white-on-red / white-on-black plates)

    Deskew and each individual variant are guarded so a failure skips only that
    step/variant instead of crashing the whole pipeline.
    """
    if crop is None or getattr(crop, "size", 0) == 0:
        return {}, 0.0

    # Padded branch (protects characters near edges)
    padded = pad_plate_crop(crop)
    padded_gray = to_grayscale(padded)
    padded_up = upscale_min_width(padded_gray, min_width=min_width)

    # Unpadded branch (avoids noisy bumper border artifacts)
    unpadded_gray = to_grayscale(crop)
    unpadded_up = upscale_min_width(unpadded_gray, min_width=min_width)

    try:
        persp_img, did_persp = perspective_deskew_plate(padded_up)
        base_padded = persp_img if did_persp else padded_up
    except Exception as exc:
        print(f"[PREPROCESS] Perspective deskew failed ({exc}); continuing without warp.")
        base_padded = padded_up

    try:
        deskewed, angle = deskew_plate(base_padded)
    except Exception as exc:
        print(f"[PREPROCESS] Deskew failed ({exc}); continuing without rotation.")
        deskewed, angle = base_padded, 0.0

    try:
        unpadded_deskewed, _ = deskew_plate(unpadded_up)
    except Exception:
        unpadded_deskewed = unpadded_up

    variants: dict[str, np.ndarray] = {}
    base_for_denoise = unpadded_deskewed

    # Variant 1: Padded CLAHE local contrast enhancement
    clahe_img = deskewed
    try:
        clahe_img = apply_clahe(deskewed)
        variants["clahe_gray"] = clahe_img
    except Exception as exc:
        print(f"[PREPROCESS] Skipping clahe_gray variant ({exc}).")

    # Variant 2: Unpadded denoised + unsharp mask for motion blur / compression noise
    denoised = base_for_denoise
    try:
        unpad_clahe = apply_clahe(unpadded_deskewed)
        denoised = cv2.fastNlMeansDenoising(
            unpad_clahe, None, h=8, templateWindowSize=7, searchWindowSize=21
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

    # Variant 4: Inverted CLAHE for light text on dark/red Nepali plates
    try:
        variants["inverted_clahe"] = cv2.bitwise_not(clahe_img)
    except Exception as exc:
        print(f"[PREPROCESS] Skipping inverted_clahe variant ({exc}).")

    if not variants:
        variants["clahe_gray"] = deskewed

    return variants, angle
