# Training a Custom Nepali Plate Detector (Optional)

Pretrained COCO YOLO (`yolov8n.pt`) detects vehicles, not number plates. Without `detection/models/plate.pt`, Park Prahari falls back to the ONNX plate detector (`open-image-models`), text-region detection, OpenCV contour matching, or manual selection.

Training a small YOLO nano model on Nepali plates can improve detection on local street footage. Training is optional and never runs automatically.

## 1. Collect 100–200 Photos

- Include bikes, scooters, and cars.
- Mix red, white, yellow, and blue Devanagari plates as well as embossed Latin plates.
- Vary angles, distances, daylight, shade, and slight blur.
- Keep datasets outside git (or in a gitignored folder).

## 2. Label One Class (`plate`)

Use Roboflow or Label Studio:

1. Create an object detection project with a single class named `plate`.
2. Draw a tight box around each visible plate.
3. Split about 80% train / 20% val.
4. Export in YOLO format (`data.yaml`, `images/train`, `images/val`, `labels/train`, `labels/val`).

## 3. Train on Colab or Local GPU

On Google Colab (T4 GPU):

```bash
!pip install ultralytics
```

```python
from ultralytics import YOLO

model = YOLO("yolov8n.pt")
model.train(
    data="dataset/data.yaml",
    epochs=50,
    imgsz=640,
    batch=16,
    project="plate_runs",
    name="nepal_plate_nano",
)
```

Or locally (requires `--confirm-train`):

```bash
python3 detection/train_plate.py --data path/to/data.yaml --epochs 50 --confirm-train
```

## 4. Save Weights to `detection/models/plate.pt`

Copy `best.pt` to `detection/models/plate.pt`. `*.pt` files are ignored by `.gitignore`. `detection/plate_locator.py` will pick it up automatically.

## Evaluating

Measure accuracy on your own labeled plates:

```bash
python3 detection/evaluate.py --folder data/plate_samples --debug
```

Debug outputs are saved under `debug/` (gitignored).
