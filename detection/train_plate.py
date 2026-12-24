"""Optional helper script for training a tiny YOLO nano Nepali plate detector.

Safety rule:
  - Does NOT start training automatically when run without `--confirm-train`.
  - Never commits or downloads third-party unverified plate weights.
  - Save the finished weights at `detection/models/plate.pt` (gitignored).

Example (after labeling 100-200 photos in YOLO format):
    python3 detection/train_plate.py --data path/to/data.yaml --epochs 50 --confirm-train
"""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TARGET_WEIGHTS = PROJECT_ROOT / "detection" / "models" / "plate.pt"


def print_guide() -> None:
    print("Park Prahari — Optional Plate Detector Training Helper")
    print("=" * 56)
    print("Training did NOT start (pass --data <data.yaml> --confirm-train to run).")
    print("Quick steps:")
    print("  1. Collect 100-200 photos of Nepali plates (bikes, scooters, cars).")
    print("  2. Label one class named 'plate' in Roboflow or Label Studio (YOLO format).")
    print("  3. Train YOLOv8 nano on free Google Colab (recommended) or local GPU.")
    print(f"  4. Copy best.pt to: {TARGET_WEIGHTS}")
    print("Full beginner guide: docs/TRAIN_PLATE_MODEL.md")


def run_training(data_yaml: Path, base_model: str, epochs: int, imgsz: int, batch: int) -> None:
    if not data_yaml.exists():
        raise SystemExit(f"Dataset YAML not found: {data_yaml}")

    try:
        from ultralytics import YOLO
    except ImportError as exc:
        raise SystemExit("ultralytics is not installed. Run: pip install ultralytics") from exc

    model = YOLO(base_model)
    results = model.train(
        data=str(data_yaml),
        epochs=epochs,
        imgsz=imgsz,
        batch=batch,
        project=str(PROJECT_ROOT / "runs" / "plate_train"),
        name="nepal_plate_nano",
    )

    save_dir = Path(getattr(results, "save_dir", ""))
    best_pt = save_dir / "weights" / "best.pt"
    if best_pt.exists():
        TARGET_WEIGHTS.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(best_pt, TARGET_WEIGHTS)
        print(f"Copied trained weights to {TARGET_WEIGHTS}")
    else:
        print(f"Training finished. Copy your best.pt manually to {TARGET_WEIGHTS}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Optional YOLO nano plate detector trainer")
    parser.add_argument("--data", type=Path, help="Path to YOLO-format data.yaml")
    parser.add_argument("--base-model", default="yolov8n.pt", help="Base YOLO nano checkpoint")
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument(
        "--confirm-train",
        action="store_true",
        help="Explicitly confirm you want to start training now",
    )
    args = parser.parse_args()

    if not args.confirm_train or args.data is None:
        print_guide()
        return

    run_training(args.data, args.base_model, args.epochs, args.imgsz, args.batch)


if __name__ == "__main__":
    main()
