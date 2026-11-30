"""Download YOLO weights into a target directory at image build time."""

import shutil
import sys
from pathlib import Path

from ultralytics import YOLO


def main():
    """Usage: download_weights.py TARGET_DIR MODEL_NAME [MODEL_NAME ...]"""
    target = Path(sys.argv[1])
    target.mkdir(parents=True, exist_ok=True)
    for name in sys.argv[2:]:
        model = YOLO(f"{name}.pt")
        shutil.copy(model.ckpt_path, target / f"{name}.pt")
        print(f"Saved {target / (name + '.pt')}")


if __name__ == "__main__":
    main()