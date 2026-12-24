"""Generate 100+ synthetic Nepali license plate test images (Latin & Devanagari, 1-line & 2-line).

Includes variations for:
  - backgrounds: white embossed, red private, yellow commercial, black plate, blue plate
  - distortions: clean, Gaussian blur, tilt/rotation, Gaussian noise, shadows, dim, bright, combo
  - optional `--scenes`: places each plate onto a simple vehicle rectangle in a 640x480 frame
    so automatic plate localisation can be benchmarked alongside OCR.

IMPORTANT: Synthetic images are much cleaner than real Kathmandu street photos.
Results measured on these plates are an optimistic upper bound, NOT real-world accuracy.

Usage:
    python detection/generate_test_plates.py --out debug/synthetic_120 --count 120
    python detection/generate_test_plates.py --out debug/synthetic_scenes --count 40 --scenes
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
DEFAULT_OUT = PROJECT_ROOT / "debug" / "synthetic_plates_120"

# Candidate Devanagari fonts (macOS, Linux, Windows including Nirmala.ttc)
DEV_FONT_CANDIDATES = [
    "/System/Library/Fonts/Kohinoor.ttc",
    "/System/Library/Fonts/Supplemental/ITFDevanagari.ttc",
    "/System/Library/Fonts/Supplemental/DevanagariMT.ttc",
    "/System/Library/Fonts/Supplemental/Shree714.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
    "C:/Windows/Fonts/Nirmala.ttc",
    "C:/Windows/Fonts/Nirmala.ttf",
    "C:/Windows/Fonts/mangal.ttf",
]
LAT_FONT_CANDIDATES = [
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/arial.ttf",
]

# Mock DB plates so evaluate.py can score final database matching accurately
TEST_PLATES = [
    ("BA 1 PA 2345", "बा १ प २३४५"),
    ("BA 2 PA 4480", "बा २ प ४४८०"),
    ("BA 92 PA 6712", "बा ९२ प ६७१२"),
    ("BA 1 CHA 5521", "बा १ च ५५२१"),
    ("BA 15 CHA 7790", "बा १५ च ७७९०"),
    ("BA 88 PA 9044", "बा ८८ प ९०४४"),
    ("BAGMATI 02 018 PA 3341", "बागमती ०२ ०१८ प ३३४१"),
    ("LU 3 KHA 891", "लु ३ ख ८९१"),
    ("KO 12 PA 4567", "को १२ प ४५६७"),
    ("NA 2 KHA 3456", "ना २ ख ३४५६"),
]

STYLES = {
    "white_embossed": ((244, 244, 240), (18, 20, 24), (28, 28, 32)),
    "red_private": ((185, 28, 36), (248, 248, 246), (240, 240, 240)),
    "yellow_public": ((236, 196, 42), (18, 18, 22), (30, 30, 30)),
    "black_commercial": ((26, 28, 34), (242, 242, 238), (225, 225, 225)),
    "blue_plate": ((28, 72, 168), (246, 248, 252), (235, 235, 240)),
}

CONDITIONS = ["clean", "blur", "tilt", "dim", "bright", "noise", "shadow", "combo"]


def _load_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in candidates:
        p = Path(path)
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _apply_shadow(arr: np.ndarray, rng: random.Random) -> np.ndarray:
    h, w = arr.shape[:2]
    xs = np.linspace(0.45, 1.05, w, dtype=np.float32)
    if rng.random() < 0.5:
        xs = xs[::-1]
    ys = np.linspace(0.75, 1.05, h, dtype=np.float32)[:, None]
    mask = np.clip(xs[None, :] * ys, 0.42, 1.05)[:, :, None]
    return np.clip(arr * mask, 0, 255).astype(np.uint8)


def _apply_condition(img: Image.Image, condition: str, rng: random.Random) -> Image.Image:
    out = img.copy()
    if condition == "blur":
        out = out.filter(ImageFilter.GaussianBlur(radius=rng.uniform(0.8, 1.5)))
    elif condition == "tilt":
        angle = rng.choice([-8.0, -5.5, -3.5, 3.5, 5.5, 8.0])
        bg = out.getpixel((2, 2))
        out = out.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=bg)
    elif condition == "dim":
        arr = np.asarray(out, dtype=np.float32) * rng.uniform(0.48, 0.65)
        out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    elif condition == "bright":
        arr = np.asarray(out, dtype=np.float32) * 1.22 + 22
        out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    elif condition == "noise":
        arr = np.asarray(out, dtype=np.float32)
        sigma = rng.uniform(10.0, 18.0)
        noise = np.random.default_rng(rng.randint(1, 999999)).normal(0, sigma, arr.shape)
        out = Image.fromarray(np.clip(arr + noise, 0, 255).astype(np.uint8))
    elif condition == "shadow":
        arr = np.asarray(out, dtype=np.float32)
        out = Image.fromarray(_apply_shadow(arr, rng))
    elif condition == "combo":
        out = out.rotate(rng.choice([-5.0, 4.5]), resample=Image.BICUBIC, expand=True, fillcolor=out.getpixel((2, 2)))
        out = out.filter(ImageFilter.GaussianBlur(radius=0.8))
        arr = _apply_shadow(np.asarray(out, dtype=np.float32), rng).astype(np.float32)
        noise = np.random.default_rng(rng.randint(1, 999999)).normal(0, 8.0, arr.shape)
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
    w, h = (280, 160) if is_two_line else (420, 104)
    bg, fg, border = STYLES.get(style, STYLES["white_embossed"])

    img = Image.new("RGB", (w, h), bg)
    draw = ImageDraw.Draw(img)
    draw.rectangle((4, 4, w - 5, h - 5), outline=border, width=4)

    font_size = 42 if is_two_line else (38 if len(text_lines[0]) <= 15 else 30)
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


def embed_on_vehicle_scene(plate_img: Image.Image, layout: str, rng: random.Random) -> Image.Image:
    """Embed a synthetic plate onto a simple vehicle silhouette inside a 640x480 frame."""
    scene = Image.new("RGB", (640, 480), (96, 102, 110))
    draw = ImageDraw.Draw(scene)
    # Road band
    draw.rectangle((0, 340, 640, 480), fill=(62, 66, 72))
    # Vehicle body
    veh_color = rng.choice([(185, 188, 194), (65, 88, 128), (138, 42, 42), (72, 78, 86)])
    draw.rounded_rectangle((140, 90, 500, 405), radius=24, fill=veh_color, outline=(30, 32, 36), width=3)
    # Windshield / headlight hints
    draw.rectangle((185, 120, 455, 215), fill=(48, 58, 70))
    draw.rectangle((158, 255, 218, 290), fill=(242, 232, 190))
    draw.rectangle((422, 255, 482, 290), fill=(242, 232, 190))
    # Place plate in lower 70% near horizontal centre
    pw = 150 if layout == "2line" else 210
    ph = max(40, int(round(plate_img.height * (pw / max(1, plate_img.width)))))
    resized = plate_img.resize((pw, ph), resample=Image.BICUBIC)
    px = 320 - pw // 2 + rng.randint(-12, 12)
    py = 315 - ph // 2 + rng.randint(-18, 18)
    scene.paste(resized, (px, py))
    return scene


def generate_dataset(
    out_dir: Path,
    count: int = 120,
    seed: int = 42,
    scenes: bool = False,
) -> Path:
    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    labels_path = out_dir / "labels.csv"
    style_names = list(STYLES.keys())

    specs = []
    # Guarantee balanced Latin vs Devanagari and 1-line vs 2-line across `count` images
    for idx in range(1, count + 1):
        pair_idx = ((idx - 1) // 4) % len(TEST_PLATES)
        lat, dev = TEST_PLATES[pair_idx]
        slot = (idx - 1) % 4  # 0: en_1l, 1: en_2l, 2: ne_1l, 3: ne_2l
        if slot in (0, 1):
            script = "en"
            truth = lat
            parts = lat.split()
            lines = [lat] if slot == 0 else [" ".join(parts[:-1]), parts[-1]]
            layout = "1line" if slot == 0 else "2line"
        else:
            script = "ne"
            truth = dev
            parts = dev.split()
            lines = [dev] if slot == 2 else [" ".join(parts[:-1]), parts[-1]]
            layout = "1line" if slot == 2 else "2line"

        style = style_names[(idx + pair_idx) % len(style_names)]
        cond = CONDITIONS[(idx * 3 + pair_idx) % len(CONDITIONS)]
        fname = f"syn_{idx:03d}_{script}_{'1l' if layout == '1line' else '2l'}.jpg"
        specs.append((fname, truth, lines, script, layout, style, cond))

    with labels_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["filename", "true_plate", "script", "layout", "style", "condition", "scene"])
        for fname, truth, lines, script, layout, style, cond in specs:
            pil_img = render_plate(lines, script, style, cond, rng)
            if scenes:
                pil_img = embed_on_vehicle_scene(pil_img, layout, rng)
            bgr = cv2.cvtColor(np.asarray(pil_img), cv2.COLOR_RGB2BGR)
            cv2.imwrite(str(out_dir / fname), bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
            writer.writerow([fname, truth, script, layout, style, cond, int(scenes)])

    en_n = sum(1 for s in specs if s[3] == "en")
    ne_n = sum(1 for s in specs if s[3] == "ne")
    print(f"Generated {len(specs)} synthetic {'scene' if scenes else 'plate'} images ({en_n} Latin, {ne_n} Devanagari) in {out_dir}")
    print("Note: synthetic plates are cleaner than real road photos (optimistic upper bound).")
    return labels_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic Nepali plate images for evaluation")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--count", type=int, default=120)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--scenes", action="store_true", help="Embed plates on synthetic vehicle frames")
    args = parser.parse_args()
    generate_dataset(args.out, count=args.count, seed=args.seed, scenes=args.scenes)


if __name__ == "__main__":
    main()
