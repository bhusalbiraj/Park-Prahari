"""Evaluate Park Prahari's plate reading pipeline on labeled images.

Given a folder containing plate images and a `labels.csv` with columns:
    filename,true_plate

Reports:
  - plate found (%)
  - characters correct (%) (exact normalised match & char similarity)
  - final database match (%) (exact/auto-match & confirm-rescued via fuzzy match)
  - breakdown by script/layout (if columns present)
  - most common mistakes & average time per image (ms)

Usage:
    python3 detection/evaluate.py --folder data/synthetic_plates
    python3 detection/evaluate.py --folder data/plate_samples --debug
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

from backend.db import get_connection
from backend.services.nepal import normalise_plate
from backend.services.plate_match import match_plate_against_records
from detection.debug_utils import DebugStageWriter
from detection.plate_locator import PlateLocation, locate_plate
from detection.plate_ocr import get_ocr_status, read_plate_from_location


def _character_mistakes(true_text: str, pred_text: str) -> list[str]:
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


def _load_db_records() -> list[dict]:
    try:
        conn = get_connection()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM owners ORDER BY id").fetchall()]
        finally:
            conn.close()
    except Exception:
        return []


def evaluate_folder(
    folder: Path,
    labels_name: str = "labels.csv",
    debug: bool = False,
    run_locator: bool = False,
) -> dict:
    labels_path = folder / labels_name
    if not labels_path.exists():
        raise SystemExit(f"labels CSV not found: {labels_path}")

    ocr_status = get_ocr_status()
    db_records = _load_db_records()
    debug_writer = DebugStageWriter("evaluate", enabled=debug)

    rows: list[dict] = []
    with labels_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            fname = (row.get("filename") or "").strip()
            true_plate = (row.get("true_plate") or "").strip()
            if fname and true_plate:
                rows.append(
                    {
                        "filename": fname,
                        "true_plate": true_plate,
                        "script": (row.get("script") or "").strip(),
                        "layout": (row.get("layout") or "").strip(),
                        "condition": (row.get("condition") or "").strip(),
                    }
                )

    if not rows:
        raise SystemExit(f"No valid (filename, true_plate) rows found in {labels_path}")

    print(f"Folder: {folder} | Images: {len(rows)} | DB records: {len(db_records)}")
    print(f"EasyOCR available: {ocr_status.get('available')} (mode: {'full locator+OCR' if run_locator else 'pre-cropped plate OCR'})")
    print("-" * 82)

    plate_found_count = 0
    exact_matches = 0
    db_auto_matches = 0
    db_rescued_matches = 0
    total_sim = 0.0
    total_ms = 0.0
    mistake_counter: Counter[str] = Counter()
    locator_counter: Counter[str] = Counter()
    group_stats: dict[str, list[float]] = {}
    script_stats: dict[str, dict[str, float]] = {}
    results = []

    for row in rows:
        fname = row["filename"]
        img_path = folder / fname
        if not img_path.exists():
            print(f"[SKIP] Missing image: {fname}")
            continue
        img = cv2.imread(str(img_path))
        if img is None:
            print(f"[SKIP] Could not read image: {fname}")
            continue

        t0 = time.perf_counter()
        if run_locator:
            loc = locate_plate(img, (0, 0, img.shape[1], img.shape[0]))
            found = loc is not None and loc.method in ("model", "detector", "text_region", "contour")
            if loc is None:
                loc = PlateLocation(crop=img, bbox=(0, 0, img.shape[1], img.shape[0]), confidence=0.0, method="manual")
        else:
            loc = PlateLocation(crop=img, bbox=(0, 0, img.shape[1], img.shape[0]), confidence=1.0, method="manual")
            found = True

        res = read_plate_from_location(loc, debug_writer=debug_writer, debug_label=img_path.stem)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        total_ms += elapsed_ms

        locator_counter[loc.method if run_locator else "pre_cropped"] += 1
        found_flag = bool(found and (res.normalized_plate if not run_locator else True))
        if found_flag:
            plate_found_count += 1

        true_norm = normalise_plate(row["true_plate"])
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

        # Final database match (auto_match >90 vs rescued confirm >=70)
        db_status = "none"
        db_auto = False
        db_ok = False
        if db_records and pred_norm:
            fm = match_plate_against_records(pred_norm, db_records)
            db_status = fm["status"]
            matched_key = fm.get("suggested_plate_key") or ""
            if matched_key == compact_true:
                if fm["status"] == "auto_match":
                    db_auto_matches += 1
                    db_rescued_matches += 1
                    db_auto = True
                    db_ok = True
                elif fm["status"] == "confirm":
                    db_rescued_matches += 1
                    db_ok = True

        s_key = row["script"] or "unknown"
        ss = script_stats.setdefault(
            s_key,
            {"total": 0, "found": 0, "exact": 0, "sim_sum": 0.0, "db_auto": 0, "db_ok": 0},
        )
        ss["total"] += 1
        ss["found"] += 1 if found_flag else 0
        ss["exact"] += 1 if is_exact else 0
        ss["sim_sum"] += sim
        ss["db_auto"] += 1 if db_auto else 0
        ss["db_ok"] += 1 if db_ok else 0

        if row["script"] or row["layout"]:
            gkey = f"{row['script'] or '?'}_{row['layout'] or '?'}"
            st = group_stats.setdefault(gkey, [0, 0, 0])  # [total, exact, db_ok]
            st[0] += 1
            if is_exact:
                st[1] += 1
            if db_ok:
                st[2] += 1

        total_sim += sim
        mark = "OK  " if is_exact else ("DBOK" if db_ok else "MISS")
        print(
            f"[{mark}] {fname:20s} | true='{compact_true:11s}' | pred='{compact_pred or '(empty)':11s}' "
            f"| conf={res.confidence:.2f} | sim={sim:5.1f}% | db={db_status:10s} | {elapsed_ms:6.0f}ms"
        )
        results.append(
            {
                "filename": fname,
                "true": compact_true,
                "pred": compact_pred,
                "exact": is_exact,
                "db_ok": db_ok,
                "db_status": db_status,
                "similarity": round(sim, 2),
                "ms": round(elapsed_ms, 2),
            }
        )

    evaluated = len(results)
    if evaluated == 0:
        raise SystemExit("No readable images were evaluated.")

    found_pct = (plate_found_count / evaluated) * 100.0
    exact_pct = (exact_matches / evaluated) * 100.0
    avg_sim = total_sim / evaluated
    db_auto_pct = (db_auto_matches / evaluated) * 100.0
    db_rescued_pct = (db_rescued_matches / evaluated) * 100.0
    avg_ms = total_ms / evaluated

    print("-" * 82)
    print(f"Evaluated images       : {evaluated}")
    print(f"Plate found            : {plate_found_count}/{evaluated} ({found_pct:.1f}%)")
    print(f"Exact plate match      : {exact_matches}/{evaluated} ({exact_pct:.1f}%)")
    print(f"Avg characters correct : {avg_sim:.1f}%")
    print(f"Final DB auto-match    : {db_auto_matches}/{evaluated} ({db_auto_pct:.1f}%)")
    print(f"Final DB auto+confirm  : {db_rescued_matches}/{evaluated} ({db_rescued_pct:.1f}%)")
    print(f"Avg time / image       : {avg_ms:.0f} ms")
    if locator_counter:
        print(f"Locator methods        : {dict(locator_counter)}")
    if script_stats:
        print("Breakdown by script (Latin vs Devanagari — synthetic results are optimistic):")
        for skey, ss in sorted(script_stats.items()):
            tot = max(1, int(ss["total"]))
            label = "Latin (en)" if skey == "en" else ("Devanagari (ne)" if skey == "ne" else skey)
            print(
                f"  {label:16s}: found={int(ss['found'])}/{tot} ({ss['found']/tot*100:.1f}%), "
                f"exact={int(ss['exact'])}/{tot} ({ss['exact']/tot*100:.1f}%), "
                f"char_acc={ss['sim_sum']/tot:.1f}%, "
                f"db_auto={int(ss['db_auto'])}/{tot} ({ss['db_auto']/tot*100:.1f}%), "
                f"db_ok={int(ss['db_ok'])}/{tot} ({ss['db_ok']/tot*100:.1f}%)"
            )
    if group_stats:
        print("Breakdown by script_layout:")
        for gkey, (tot, ex, dbok) in sorted(group_stats.items()):
            tot_i = max(1, int(tot))
            print(f"  {gkey:12s}: exact={int(ex)}/{tot_i} ({ex/tot_i*100:.0f}%), db_ok={int(dbok)}/{tot_i} ({dbok/tot_i*100:.0f}%)")
    if mistake_counter:
        print("Most common mistakes:")
        for mistake, count in mistake_counter.most_common(8):
            print(f"  {count}x  {mistake}")
    if debug_writer.enabled:
        print(f"Debug outputs saved to: {debug_writer.session_dir}")

    return {
        "evaluated": evaluated,
        "plate_found_pct": round(found_pct, 2),
        "exact_accuracy_pct": round(exact_pct, 2),
        "avg_similarity_pct": round(avg_sim, 2),
        "db_auto_match_pct": round(db_auto_pct, 2),
        "db_auto_plus_confirm_pct": round(db_rescued_pct, 2),
        "avg_time_ms": round(avg_ms, 2),
        "top_mistakes": mistake_counter.most_common(8),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate Park Prahari plate OCR pipeline on labeled images")
    parser.add_argument(
        "--folder",
        type=Path,
        default=PROJECT_ROOT / "data" / "synthetic_plates",
        help="Folder with plate images and labels.csv",
    )
    parser.add_argument("--labels", default="labels.csv", help="CSV filename inside --folder")
    parser.add_argument("--debug", action="store_true", help="Save preprocessed variants to debug/")
    parser.add_argument("--run-locator", action="store_true", help="Run full plate locator before OCR")
    args = parser.parse_args()
    evaluate_folder(args.folder, labels_name=args.labels, debug=args.debug, run_locator=args.run_locator)


if __name__ == "__main__":
    main()
