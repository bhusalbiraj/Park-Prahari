"""Evaluate Park Prahari's plate preprocessing + OCR + normalization pipeline.

Given a folder containing plate crop images and a `labels.csv` with columns:
    filename,true_plate

Prints:
  - exact normalised accuracy (%)
  - average similarity score (0-100)
  - most common character mistakes
  - average processing time per image (ms)

Usage:
    python3 detection/evaluate.py --folder data/plate_samples
    python3 detection/evaluate.py --folder path/to/my_plates --debug
"""

from __future__ import annotations

import argparse
from collections import Counter
import csv
from difflib import SequenceMatcher
from pathlib import Path
import sys
import time

import cv2

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.services.nepal import normalise_plate
from detection.debug_utils import DebugStageWriter
from detection.plate_locator import PlateLocation
from detection.plate_ocr import get_ocr_status, read_plate_from_location


def _character_mistakes(true_text: str, pred_text: str) -> list[str]:
    """Return human-readable substitution/deletion/insertion pairs for error analysis."""
    matcher = SequenceMatcher(None, true_text, pred_text)
    mistakes: list[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "replace":
            mistakes.append(f"'{true_text[i1:i2]}' -> '{pred_text[j1:j2]}'")
        elif tag == "delete":
            mistakes.append(f"missed '{true_text[i1:i2]}'")
        elif tag == "insert":
            mistakes.append(f"extra '{pred_text[j1:j2]}'")
    return mistakes


def evaluate_folder(folder: Path, labels_name: str = "labels.csv", debug: bool = False) -> dict:
    labels_path = folder / labels_name
    if not labels_path.exists():
        raise SystemExit(f"labels CSV not found: {labels_path}")

    ocr_status = get_ocr_status()
    debug_writer = DebugStageWriter("evaluate", enabled=debug)

    rows: list[tuple[str, str]] = []
    with labels_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            fname = (row.get("filename") or "").strip()
            true_plate = (row.get("true_plate") or "").strip()
            if fname and true_plate:
                rows.append((fname, true_plate))

    if not rows:
        raise SystemExit(f"No valid (filename, true_plate) rows found in {labels_path}")

    print(f"Folder: {folder}")
    print(f"Images listed: {len(rows)}")
    print(f"EasyOCR available: {ocr_status.get('available')} ({ocr_status.get('reason', 'ready')})")
    if not ocr_status.get("available"):
        print("NOTE: Without EasyOCR installed, predictions will be blank and measured accuracy will honestly be 0.0%.")
    print("-" * 72)

    exact_matches = 0
    total_sim = 0.0
    total_ms = 0.0
    mistake_counter: Counter[str] = Counter()
    results = []

    for fname, true_plate in rows:
        img_path = folder / fname
        if not img_path.exists():
            print(f"[SKIP] Missing image: {fname}")
            continue

        img = cv2.imread(str(img_path))
        if img is None:
            print(f"[SKIP] Could not read image: {fname}")
            continue

        t0 = time.perf_counter()
        loc = PlateLocation(
            crop=img,
            bbox=(0, 0, img.shape[1], img.shape[0]),
            confidence=1.0,
            method="manual",
        )
        res = read_plate_from_location(loc, debug_writer=debug_writer, debug_label=img_path.stem)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        total_ms += elapsed_ms

        true_norm = normalise_plate(true_plate)
        pred_norm = res.normalized_plate
        compact_true = true_norm.replace(" ", "")
        compact_pred = pred_norm.replace(" ", "")

        sim = SequenceMatcher(None, compact_true, compact_pred).ratio() * 100.0
        is_exact = compact_true == compact_pred and bool(compact_true)
        if is_exact:
            exact_matches += 1
        else:
            for m in _character_mistakes(compact_true, compact_pred):
                mistake_counter[m] += 1

        total_sim += sim
        mark = "OK  " if is_exact else "MISS"
        print(
            f"[{mark}] {fname:24s} | true='{true_norm}' | pred='{pred_norm or '(empty)'}' "
            f"| conf={res.confidence:.2f} | sim={sim:5.1f}% | {elapsed_ms:6.1f} ms"
        )
        results.append(
            {
                "filename": fname,
                "true": true_norm,
                "pred": pred_norm,
                "exact": is_exact,
                "similarity": round(sim, 2),
                "ms": round(elapsed_ms, 2),
            }
        )

    evaluated = len(results)
    if evaluated == 0:
        raise SystemExit("No readable images were evaluated.")

    accuracy = (exact_matches / evaluated) * 100.0
    avg_sim = total_sim / evaluated
    avg_ms = total_ms / evaluated

    print("-" * 72)
    print(f"Evaluated images : {evaluated}")
    print(f"Exact accuracy   : {exact_matches}/{evaluated} ({accuracy:.1f}%)")
    print(f"Avg similarity   : {avg_sim:.1f}%")
    print(f"Avg time / image : {avg_ms:.1f} ms")
    if mistake_counter:
        print("Most common mistakes:")
        for mistake, count in mistake_counter.most_common(6):
            print(f"  {count}x  {mistake}")
    else:
        print("Most common mistakes: none recorded")

    if debug_writer.enabled:
        print(f"Debug stage outputs saved to: {debug_writer.session_dir}")

    return {
        "evaluated": evaluated,
        "exact_matches": exact_matches,
        "accuracy_pct": round(accuracy, 2),
        "avg_similarity_pct": round(avg_sim, 2),
        "avg_time_ms": round(avg_ms, 2),
        "top_mistakes": mistake_counter.most_common(6),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate Park Prahari plate OCR pipeline on labeled images")
    parser.add_argument(
        "--folder",
        type=Path,
        default=PROJECT_ROOT / "data" / "plate_samples",
        help="Folder with plate images and labels.csv",
    )
    parser.add_argument("--labels", default="labels.csv", help="CSV filename inside --folder")
    parser.add_argument("--debug", action="store_true", help="Save preprocessed variants to debug/")
    args = parser.parse_args()
    evaluate_folder(args.folder, labels_name=args.labels, debug=args.debug)


if __name__ == "__main__":
    main()
