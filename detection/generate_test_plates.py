"""Generate synthetic Nepali license plate test images (Latin & Devanagari, 1-line & 2-line).

Includes variations for:
  - clean embossed white-on-black / black-on-white
  - Nepali private red plate (white text)
  - slight Gaussian blur, tilt/rotation, Gaussian noise, dim & bright lighting

IMPORTANT: Synthetic images are much cleaner than real Kathmandu street photos.
Results measured on these plates are an optimistic upper bound, NOT real-world accuracy.

Usage:
    python3 detection/generate_test_plates.py --out data/synthetic_plates
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
import random

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = PROJECT_ROOT / "data" / "synthetic_plates"

# Candidate Devanagari fonts (macOS built-in + common Linux/Windows paths)
DEV_FONT_CANDIDATES = [
    "/System/Library/Fonts/Kohinoor.ttc",
    "/System/Library/Fonts/Supplemental/ITFDevanagari.ttc",
    "/System/Library/Fonts/Supplemental/DevanagariMT.ttc",
    "/System/Library/Fonts/Supplemental/Shree714.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
    "C:/Windows/Fonts/Nirmala.ttf",
]
LAT_FONT_CANDIDATES = [
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]

# Plates matching our mock database so evaluate.py can score final DB matching
TEST_PLATES = [
    ("BA 1 PA 2345", "बा १ प २३४५"),
    ("BA 2 PA 4480", "बा २ प ४४८०"),
    ("BA 92 PA 6712", "बा ९२ प ६७१२"),
    ("BA 1 CHA 5521", "बा १ च ५५२१"),
    ("BA 15 CHA 7790", "बा १५ च ७७९०"),
    ("BA 88 PA 9044", "बा ८८ प ९०४४"),
]


def _load_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in candidates:
        p = Path(path)
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _apply_condition(img: Image.Image, condition: str, rng: random.Random) -> Image.Image:
    out = img.copy()
    if condition == "blur":
        out = out.filter(ImageFilter.GaussianBlur(radius=1.2))
    elif condition == "tilt":
        angle = rng.choice([-7.5, -5.5, 5.5, 7.5])
        bg = out.getpixel((2, 2))
        out = out.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=bg)
    elif condition == "dim":
        arr = np.asarray(out, dtype=np.float32) * 0.58
        out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    elif condition == "bright":
        arr = np.asarray(out, dtype=np.float32) * 1.25 + 24
        out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    elif condition == "noise":
        arr = np.asarray(out, dtype=np.float32)
        sigma = 14.0
        noise = np.random.default_rng(rng.randint(1, 99999)).normal(0, sigma, arr.shape)
        out = Image.fromarray(np.clip(arr + noise, 0, 255).astype(np.uint8))
    elif condition == "combo":
        out = out.rotate(-4.5, resample=Image.BICUBIC, expand=True, fillcolor=out.getpixel((2, 2)))
        out = out.filter(ImageFilter.GaussianBlur(radius=0.8))
        arr = np.asarray(out, dtype=np.float32) * 0.85
        noise = np.random.default_rng(rng.randint(1, 99999)).normal(0, 8.0, arr.shape)
        out = Image.fromarray(np.clip(arr + noise, 0, 255).astype(np.uint8))
    return out


def render_plate(
    text_lines: list[str],
    script: str,
    style: str,
    condition: str,
    rng: random.Random,
) -> Image.Image:
    is_two_line = len(text_lines) == 2
    w, h = (260, 145) if is_two_line else (360, 96)

    if style == "red_private":
        bg, fg, border = (185, 28, 36), (248, 248, 246), (240, 240, 240)
    else:
        bg, fg, border = (244, 244, 240), (18, 20, 24), (25, 25, 28)

    img = Image.new("RGB", (w, h), bg)
    draw = ImageDraw.Draw(img)
    draw.rectangle((4, 4, w - 5, h - 5), outline=border, width=4)

    font_size = 44 if is_two_line else (42 if script == "ne" else 40)
    font = _load_font(DEV_FONT_CANDIDATES if script == "ne" else LAT_FONT_CANDIDATES, font_size)

    if is_two_line:
        ys = [int(h * 0.28), int(h * 0.72)]
        for line, cy in zip(text_lines, ys):
            bbox = draw.textbbox((0, 0), line, font=font)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            draw.text(((w - tw) / 2, cy - th / 2 - bbox[1]), line, font=font, fill=fg)
    else:
        line = text_lines[0]
        bbox = draw.textbbox((0, 0), line, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text(((w - tw) / 2, h / 2 - th / 2 - bbox[1]), line, font=font, fill=fg)

    return _apply_condition(img, condition, rng)


def generate_dataset(out_dir: Path, seed: int = 42) -> Path:
    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    labels_path = out_dir / "labels.csv"

    # 24 balanced synthetic plates: 12 Latin + 12 Devanagari, 1-line & 2-line, varied distortions
    conditions = ["clean", "blur", "tilt", "dim", "bright", "noise", "combo"]
    specs = []
    idx = 0
    for i, (lat, dev) in enumerate(TEST_PLATES):
        lat_parts = lat.split()
        dev_parts = dev.split()
        lat_top, lat_bot = " ".join(lat_parts[:-1]), lat_parts[-1]
        dev_top, dev_bot = " ".join(dev_parts[:-1]), dev_parts[-1]

        # 1-line Latin (embossed white)
        idx += 1
        specs.append((f"syn_{idx:02d}_en_1l.jpg", lat, [lat], "en", "1line", "white_embossed", conditions[i % len(conditions)]))
        # 2-line Latin (bike white/red)
        idx += 1
        specs.append((f"syn_{idx:02d}_en_2l.jpg", lat, [lat_top, lat_bot], "en", "2line", "white_embossed" if i % 2 == 0 else "red_private", conditions[(i + 2) % len(conditions)]))
        # 1-line Devanagari (private red / white)
        idx += 1
        specs.append((f"syn_{idx:02d}_ne_1l.jpg", dev, [dev], "ne", "1line", "red_private" if i % 2 == 0 else "white_embossed", conditions[(i + 1) % len(conditions)]))
        # 2-line Devanagari (bike red)
        idx += 1
        specs.append((f"syn_{idx:02d}_ne_2l.jpg", dev, [dev_top, dev_bot], "ne", "2line", "red_private", conditions[(i + 3) % len(conditions)]))

    with labels_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["filename", "true_plate", "script", "layout", "style", "condition"])
        for fname, truth, lines, script, layout, style, cond in specs:
            pil_img = render_plate(lines, script, style, cond, rng)
            bgr = cv2.cvtColor(np.asarray(pil_img), cv2.COLOR_RGB2BGR)
            cv2.imwrite(str(out_dir / fname), bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
            writer.writerow([fname, truth, script, layout, style, cond])

    print(f"Generated {len(specs)} synthetic plate images in {out_dir} (labels: {labels_path.name})")
    print("Note: synthetic plates are cleaner than real road photos.")
    return labels_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic Nepali plate images for evaluation")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    generate_dataset(args.out, seed=args.seed)


if __name__ == "__main__":
    main()
