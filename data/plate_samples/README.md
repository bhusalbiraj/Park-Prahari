# Sample Plate Folder (`data/plate_samples/`)

These tiny generated `.jpg` files are **synthetic placeholders** so `detection/evaluate.py` runs out of the box. They are **not** real Nepali road photos and do not measure real-world accuracy.

## How to add your own real plate photos

1. Take clear cropped photos of Nepali number plates (bikes, scooters, cars — different angles and lighting).
2. Save them in this folder (or a new folder like `data/my_plates/`).
3. Add each image to `labels.csv` with two columns: `filename,true_plate`:
   ```csv
   filename,true_plate
   my_bike_01.jpg,BA 1 PA 2345
   my_bike_02.jpg,बा १ प २३४५
   ```
4. Run:
   ```bash
   python3 detection/evaluate.py --folder data/plate_samples
   ```
   Add `--debug` to inspect every cropped and preprocessed variant under `debug/` (gitignored).

> **Important:** Do **not** commit real citizens' vehicle photos or large datasets to git.
