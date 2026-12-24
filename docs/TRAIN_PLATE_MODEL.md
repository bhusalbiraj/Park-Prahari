# Training a Custom Nepali Plate Detector (Optional)

Right now Park Prahari finds vehicles with pretrained COCO YOLO (`yolov8n.pt`), which does **not** detect number plates. When `detection/models/plate.pt` is missing, the app honestly falls back to:

1. Classical OpenCV rectangular contour search inside the lower half of each vehicle box (`contour`), or
2. Manual click-and-drag box selection right inside the UI (`manual`).

Training a small YOLO nano plate detector usually makes plate cropping much more reliable than contours. This guide walks through the 4 beginner steps. **Training is completely optional and is never started automatically.**

---

## Step 1: Collect 100–200 Photos of Nepali Plates

- Include **bikes, scooters, and cars** (bikes & scooters are most common in Nepal).
- Capture both **red/white/yellow/blue Devanagari plates** and **embossed Latin plates**.
- Mix **angles, distances, daylight, shade, and slight blur** so the detector handles real street clips.
- Respect privacy: avoid publishing raw citizens' photos or committing datasets to git. Keep your dataset outside git (or inside a gitignored folder).

## Step 2: Label One Class (`plate`) and Export in YOLO Format

Use either **Roboflow** or **Label Studio**:

1. Create a new Object Detection project.
2. Add **exactly one class** called `plate`.
3. Draw a tight box around every visible number plate in each image.
4. Split roughly **80% train / 20% val**.
5. Export in **YOLOv8 / YOLO format**, which creates:
   ```text
   dataset/
     data.yaml
     images/train/  images/val/
     labels/train/  labels/val/
   ```

## Step 3: Train a Small YOLO Nano Model on Free Google Colab

1. Open [Google Colab](https://colab.research.google.com/) and switch runtime to **GPU (T4)**.
2. Upload/mount your YOLO-format dataset zip.
3. Run:
   ```bash
   !pip install ultralytics
   ```
   ```python
   from ultralytics import YOLO

   model = YOLO("yolov8n.pt")  # tiny, fast nano model
   model.train(
       data="dataset/data.yaml",
       epochs=50,
       imgsz=640,
       batch=16,
       project="plate_runs",
       name="nepal_plate_nano",
   )
   ```
4. Check `plate_runs/nepal_plate_nano/results.png` and `val_batch0_pred.jpg`. The best weights are saved to:
   ```text
   plate_runs/nepal_plate_nano/weights/best.pt
   ```

Alternatively, if you have a local GPU, you can run our helper script (it will **never** start training unless you pass `--confirm-train`):
```bash
python3 detection/train_plate.py --data path/to/data.yaml --epochs 50 --confirm-train
```

## Step 4: Install the Weights as `detection/models/plate.pt`

Copy `best.pt` into:
```text
detection/models/plate.pt
```
(Already ignored by `*.pt` in `.gitignore` — **never commit model weights or large datasets**.)

Next time Park Prahari runs `detection/plate_locator.py`, it will automatically detect `plate.pt`, use `model` localisation, and show the `model (plate.pt)` badge in the UI.

---

## Using a Pretrained License Plate Model Instead?

You may also try a pretrained license plate detection model **if you find one whose license allows your intended use**. Always verify the source, license terms, and accuracy on Nepali two-wheeler and four-wheeler plates yourself before relying on it. Park Prahari does **not** bundle or download third-party plate weights from unverified sources.

## Checking Your Own Accuracy

Once you add `plate.pt` (and optionally install EasyOCR), measure real accuracy honestly using your own labeled cropped plates:
```bash
python3 detection/evaluate.py --folder data/plate_samples --debug
```
Inspect every cropped and preprocessed stage inside `debug/` (gitignored).
