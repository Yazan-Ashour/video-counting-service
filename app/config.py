"""Central configuration read from environment variables."""

import os
from pathlib import Path

REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")
DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
MODELS_DIR = Path(os.environ.get("MODELS_DIR", "/models"))

QUEUE_NAME = "video"
ALLOWED_MODELS = ("yolov8n", "yolov8s")
DEFAULT_MODEL = os.environ.get("DEFAULT_MODEL", "yolov8n")
DEFAULT_CONFIDENCE = float(os.environ.get("DEFAULT_CONFIDENCE", "0.35"))
DEFAULT_LINE = "0,0.5,1,0.5"

ALLOWED_EXTENSIONS = (".mp4", ".avi", ".mov", ".mkv")
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "200"))
MAX_VIDEO_SECONDS = int(os.environ.get("MAX_VIDEO_SECONDS", "300"))

JOB_TIMEOUT_SECONDS = int(os.environ.get("JOB_TIMEOUT_SECONDS", "1800"))
RESULT_TTL_SECONDS = int(os.environ.get("RESULT_TTL_SECONDS", "86400"))

TRAIL_LENGTH = 30
PROGRESS_EVERY = 25

TARGET_CLASSES = {
    0: "person",
    1: "bicycle",
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck",
}