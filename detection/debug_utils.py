"""Debug stage saver for inspecting every step of the plate reading pipeline.

Enable via `DEBUG_PLATES=1` or by passing `enabled=True` (or `--debug` on CLI).
All output is written under `debug/` which is gitignored.
"""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEBUG_DIR = PROJECT_ROOT / "debug"


def _slug(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", str(text or "item")).strip("_") or "item"


class DebugStageWriter:
    """Saves vehicle crops, plate crops, and preprocessed variants to debug/."""

    def __init__(self, session_name: str = "run", enabled: bool = False, base_dir: Path | None = None):
        self.enabled = bool(enabled)
        self.base_dir = base_dir or DEBUG_DIR
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.session_dir = self.base_dir / f"{stamp}_{_slug(session_name)}"
        if self.enabled:
            self.session_dir.mkdir(parents=True, exist_ok=True)

    def _item_dir(self, label: str) -> Path:
        path = self.session_dir / _slug(label)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def save_image(self, label: str, name: str, image: np.ndarray | None) -> Path | None:
        if not self.enabled or image is None or getattr(image, "size", 0) == 0:
            return None
        path = self._item_dir(label) / f"{_slug(name)}.jpg"
        cv2.imwrite(str(path), image, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
        return path

    def save_variants(self, label: str, variants: dict[str, np.ndarray]) -> list[str]:
        if not self.enabled:
            return []
        saved: list[str] = []
        for name, img in variants.items():
            p = self.save_image(label, f"variant_{name}", img)
            if p is not None:
                saved.append(str(p))
        return saved

    def save_meta(self, label: str, data: dict) -> Path | None:
        if not self.enabled:
            return None
        path = self._item_dir(label) / "meta.json"
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return path
