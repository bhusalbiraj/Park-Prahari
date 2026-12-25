# Sample Plate Folder (`data/plate_samples/`)

These small generated images let `detection/evaluate.py` run out of the box. They are not real Kathmandu road photos.

## Adding your own test images

1. Add cropped Nepali number plate images to this folder (or a separate folder).
2. List them in `labels.csv` with columns `filename,true_plate`:
   ```csv
   filename,true_plate
   my_bike_01.jpg,BA 1 PA 2345
   my_bike_02.jpg,बा १ प २३४५
   ```
3. Run:
   ```bash
   python3 detection/evaluate.py --folder data/plate_samples
   ```
   Pass `--debug` to save intermediate crops under `debug/`.

Do not commit real vehicle photos or large datasets.
