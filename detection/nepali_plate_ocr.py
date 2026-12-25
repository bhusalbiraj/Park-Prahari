"""Nepali number plate OCR using the trained models in `model_files/pytorch_YOLOv4`.

Pipeline:
1. `Character_saperation.cfg` + `Character_saperation.weights` (Darknet YOLOv4)
   segments individual character bounding boxes from a cropped plate image.
2. `sort_tuple_in_list` orders characters left-to-right (supporting 1-row and 2-row plates).
3. `model_lenet_200_25.h5` (LeNet CNN, loaded into PyTorch via `h5py`) classifies
   each 32x32 preprocessed character crop into Nepali digits/prefixes and returns
   the Devanagari string + mean softmax confidence.
"""

from __future__ import annotations

from pathlib import Path
import sys
import threading

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MODEL_FILES_DIR = PROJECT_ROOT / "model_files" / "pytorch_YOLOv4"
CHAR_CFG = MODEL_FILES_DIR / "Own_cfg_and_weights" / "Character_saperation.cfg"
CHAR_WEIGHTS = MODEL_FILES_DIR / "Own_cfg_and_weights" / "Character_saperation.weights"
CNN_WEIGHTS_H5 = MODEL_FILES_DIR / "cnn_weights" / "model_lenet_200_25.h5"

NEPALI_CLASS_NAMES = {
    0: "०",
    1: "१",
    2: "२",
    3: "३",
    4: "४",
    5: "५",
    6: "६",
    7: "७",
    8: "८",
    9: "९",
    10: "बा",
    11: "प",
    12: "च",
}

_LOCK = threading.Lock()
_CHAR_DETECTOR = None
_CHAR_CNN = None
_LOAD_ERROR: str | None = None


def _ensure_model_files_on_path() -> None:
    if "imghdr" not in sys.modules:
        import types
        sys.modules["imghdr"] = types.ModuleType("imghdr")
    for p in (str(MODEL_FILES_DIR.parent), str(MODEL_FILES_DIR)):
        if p not in sys.path:
            sys.path.insert(0, p)


def _build_pytorch_lenet(h5_path: Path):
    """Build the LeNet-style CNN matching `model_lenet_200_25.json` and load Keras H5 weights."""
    import h5py
    import torch
    import torch.nn as nn

    class NepaliCharCNN(nn.Module):
        def __init__(self):
            super().__init__()
            self.conv1 = nn.Conv2d(1, 60, kernel_size=5)
            self.conv2 = nn.Conv2d(60, 60, kernel_size=5)
            self.pool1 = nn.MaxPool2d(2, 2)
            self.conv3 = nn.Conv2d(60, 30, kernel_size=3)
            self.conv4 = nn.Conv2d(30, 30, kernel_size=3)
            self.pool2 = nn.MaxPool2d(2, 2)
            self.fc1 = nn.Linear(30 * 4 * 4, 500)
            self.fc2 = nn.Linear(500, 13)
            self.relu = nn.ReLU()

        def forward(self, x):
            x = self.relu(self.conv1(x))
            x = self.relu(self.conv2(x))
            x = self.pool1(x)
            x = self.relu(self.conv3(x))
            x = self.relu(self.conv4(x))
            x = self.pool2(x)
            # Match Keras channels-last (N, H, W, C) flatten order
            x = x.permute(0, 2, 3, 1).contiguous().view(x.size(0), -1)
            x = self.relu(self.fc1(x))
            x = self.fc2(x)
            return torch.softmax(x, dim=1)

    model = NepaliCharCNN()
    layer_map = [
        ("conv2d", model.conv1, True),
        ("conv2d_1", model.conv2, True),
        ("conv2d_2", model.conv3, True),
        ("conv2d_3", model.conv4, True),
        ("dense", model.fc1, False),
        ("dense_1", model.fc2, False),
    ]

    with h5py.File(str(h5_path), "r") as f:
        mw = f["model_weights"] if "model_weights" in f else f
        for h5_name, pt_layer, is_conv in layer_map:
            grp = mw[h5_name][h5_name]
            kernel = np.array(grp["kernel:0"])
            bias = np.array(grp["bias:0"])
            if is_conv:
                kernel = np.transpose(kernel, (3, 2, 0, 1))
            else:
                kernel = kernel.T
            with torch.no_grad():
                pt_layer.weight.copy_(torch.from_numpy(kernel))
                pt_layer.bias.copy_(torch.from_numpy(bias))

    model.eval()
    return model


def _get_models():
    """Lazily load Darknet character separator and PyTorch LeNet classifier."""
    global _CHAR_DETECTOR, _CHAR_CNN, _LOAD_ERROR
    if _CHAR_DETECTOR is not None and _CHAR_CNN is not None:
        return _CHAR_DETECTOR, _CHAR_CNN
    if _LOAD_ERROR is not None:
        return None, None

    with _LOCK:
        if _CHAR_DETECTOR is not None and _CHAR_CNN is not None:
            return _CHAR_DETECTOR, _CHAR_CNN
        if _LOAD_ERROR is not None:
            return None, None

        try:
            if not (CHAR_CFG.exists() and CHAR_WEIGHTS.exists() and CNN_WEIGHTS_H5.exists()):
                _LOAD_ERROR = "Nepali plate model files not found in model_files/pytorch_YOLOv4."
                return None, None

            _ensure_model_files_on_path()
            from tool.darknet2pytorch import Darknet

            detector = Darknet(str(CHAR_CFG))
            detector.load_weights(str(CHAR_WEIGHTS))
            detector.eval()

            cnn = _build_pytorch_lenet(CNN_WEIGHTS_H5)
            _CHAR_DETECTOR = detector
            _CHAR_CNN = cnn
            return _CHAR_DETECTOR, _CHAR_CNN
        except Exception as exc:
            _LOAD_ERROR = f"Failed to load Nepali plate models: {exc}"
            print(f"[NepaliOCR] {_LOAD_ERROR}")
            return None, None


def _preprocess_char(char_img: np.ndarray) -> np.ndarray:
    """Preprocess a character crop to 32x32 binary grayscale matching `processImage`."""
    if char_img.ndim == 3:
        gray = cv2.cvtColor(char_img, cv2.COLOR_BGR2GRAY)
    else:
        gray = char_img
    _, thresh = cv2.threshold(gray, 125, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    blurred = cv2.medianBlur(thresh, 3)
    return cv2.resize(blurred, (32, 32))


def _validate_chars_position_main(sorted_list: list[tuple[int, int, int, int]]) -> list[tuple[int, int, int, int]]:
    if len(sorted_list) > 3:
        x1_sum = sum(ch_x2 - ch_x1 for ch_x1, _, ch_x2, _ in sorted_list)
        avg_w = x1_sum / len(sorted_list)
        limit = avg_w * 1.75
        for i in range(len(sorted_list) - 1):
            if abs(sorted_list[i][0] - sorted_list[i + 1][0]) > limit:
                return []
    return sorted_list


def _validate_chars_position(
    segmented_characters: list[tuple[int, int, int, int]],
    list_sorted: tuple[list, list, bool],
) -> list[tuple[int, int, int, int]]:
    upper_list, lower_list, is_2_row = list_sorted
    if is_2_row:
        if not (_validate_chars_position_main(upper_list) or _validate_chars_position_main(lower_list)):
            return []
    else:
        if not _validate_chars_position_main(segmented_characters):
            return []
    return segmented_characters


def read_nepali_plate(plate_crop: np.ndarray) -> tuple[str, float] | None:
    """Run Nepali character segmentation + CNN classification on a plate crop.

    Returns `(nepali_text, mean_confidence)` or `None` if no characters were detected
    or models are unavailable.
    """
    if plate_crop is None or plate_crop.size == 0:
        return None

    detector, cnn = _get_models()
    if detector is None or cnn is None:
        return None

    try:
        import torch
        from tool.torch_utils import do_detect
        from sort_tuple_list import sort_tuple_in_list

        h0, w0 = plate_crop.shape[:2]
        if h0 < 10 or w0 < 10:
            return None

        # Pad ~10% around the crop so edge characters are not clipped
        pad_y = max(4, int(h0 * 0.10))
        pad_x = max(4, int(w0 * 0.10))
        padded = cv2.copyMakeBorder(
            plate_crop, pad_y, pad_y, pad_x, pad_x, cv2.BORDER_REPLICATE
        )
        h, w = padded.shape[:2]

        if padded.ndim == 2:
            rgb = cv2.cvtColor(padded, cv2.COLOR_GRAY2RGB)
        else:
            rgb = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB)

        sized = cv2.resize(rgb, (detector.width, detector.height))
        boxes = do_detect(detector, sized, 0.25, 0.4, use_cuda=False)
        if not boxes or not boxes[0]:
            return None

        char_boxes = []
        for box in boxes[0]:
            x1, y1, x2, y2 = box[0], box[1], box[2], box[3]
            px1 = max(0, int(x1 * w))
            py1 = max(0, int(y1 * h))
            px2 = min(w, int(x2 * w))
            py2 = min(h, int(y2 * h))
            if px2 > px1 + 2 and py2 > py1 + 2:
                char_boxes.append((px1, py1, px2, py2))

        if not char_boxes:
            return None

        sorted_chars, list_sorted = sort_tuple_in_list(char_boxes)
        sorted_chars = _validate_chars_position(sorted_chars, list_sorted)
        if not sorted_chars:
            return None

        chars_out: list[str] = []
        confs: list[float] = []

        with torch.no_grad():
            for cx1, cy1, cx2, cy2 in sorted_chars:
                crop = padded[cy1:cy2, cx1:cx2]
                if crop.size == 0:
                    continue
                proc = _preprocess_char(crop).astype(np.float32)
                tensor = torch.from_numpy(proc).unsqueeze(0).unsqueeze(0)
                probs = cnn(tensor)[0]
                cls_id = int(torch.argmax(probs).item())
                conf = float(probs[cls_id].item())
                chars_out.append(NEPALI_CLASS_NAMES.get(cls_id, ""))
                confs.append(conf)

        text = "".join(chars_out).strip()
        if not text:
            return None
        mean_conf = sum(confs) / max(1, len(confs))
        return text, round(mean_conf, 4)
    except Exception as exc:
        print(f"[NepaliOCR] Inference error: {exc}")
        return None
