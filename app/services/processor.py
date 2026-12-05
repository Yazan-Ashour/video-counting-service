"""Detection, tracking, counting and video annotation pipeline."""

import subprocess
import time
import logging
from collections import defaultdict, deque

import cv2
from ultralytics import YOLO
from ultralytics.trackers.basetrack import BaseTrack

from app.core.config import settings
from app.core.errors import ModelError, PipelineError, VideoError
from app.services.counting import LineCounter

logger = logging.getLogger(__name__)

TRACKER_CONFIG = settings.tracker_config
CLASS_NAMES = settings.target_classes
CLASS_IDS = list(CLASS_NAMES)
FONT = cv2.FONT_HERSHEY_SIMPLEX
COLORS = {
    0: (80, 200, 80),
    1: (200, 160, 60),
    2: (60, 120, 230),
    3: (200, 80, 200),
    5: (60, 200, 230),
    7: (230, 120, 60),
}

DEFAULT_COLOR = (200, 200, 200)

MODELS = {}

def load_model(name):
    """Load YOLO weights from the local models directory."""
    weights = settings.models_dir / f"{name}.pt"
    if not weights.is_file():
        raise ModelError(f"Model weights not found: {name}")
    try:
        return YOLO(str(weights))
    except Exception as exc:
        raise ModelError(f"Model could not be loaded: {name}") from exc

def get_model(name):
    """Return the cached model, loading it from disk on first use."""
    if name not in MODELS:
        MODELS[name] = load_model(name)
    return MODELS[name]


def preload_models():
    """Load every allowed model once and log the ones that cannot be loaded."""
    for name in settings.allowed_models:
        try:
            get_model(name)
        except ModelError as exc:
            logger.warning("Model %s was not preloaded: %s", name, exc)
    logger.info("Models loaded: %s", ", ".join(sorted(MODELS)))


def reset_tracking(model):
    """Discard tracker state so a job never inherits tracks from another video."""
    model.predictor = None
    BaseTrack.reset_id()

def read_video_info(capture):
    """Validate the opened video and return its properties."""
    if not capture.isOpened():
        raise VideoError("The file could not be opened as a video")
    width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = capture.get(cv2.CAP_PROP_FPS)
    total_frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    if width <= 0 or height <= 0 or fps <= 0:
        raise VideoError("The video has invalid dimensions or frame rate")
    if total_frames > 0 and total_frames / fps > settings.max_video_seconds:
        raise VideoError(
            f"The video exceeds the {settings.max_video_seconds} second limit"
        )
    return {
        "width": width,
        "height": height,
        "fps": fps,
        "total_frames": total_frames,
        "max_frames": int(settings.max_video_seconds * fps),
    }


def extract_detections(result):
    """Convert a tracking result into (id, class, confidence, box) tuples."""
    boxes = result.boxes
    if boxes is None or boxes.id is None:
        return []
    return list(
        zip(
            boxes.id.int().cpu().tolist(),
            boxes.cls.int().cpu().tolist(),
            boxes.conf.cpu().tolist(),
            boxes.xyxy.cpu().tolist(),
        )
    )


def draw_text(frame, text, origin, scale=0.6):
    """Draw readable text with a dark outline."""
    cv2.putText(frame, text, origin, FONT, scale, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(frame, text, origin, FONT, scale, (255, 255, 255), 1, cv2.LINE_AA)


def draw_frame(frame, detections, trails, counter):
    """Draw the counting line, tracked objects, trails and live counters."""
    start = tuple(int(value) for value in counter.start)
    end = tuple(int(value) for value in counter.end)
    cv2.line(frame, start, end, (0, 0, 255), 2)

    for track_id, class_id, _, (x1, y1, x2, y2) in detections:
        color = COLORS.get(class_id, DEFAULT_COLOR)
        cv2.rectangle(frame, (int(x1), int(y1)), (int(x2), int(y2)), color, 2)
        label = f"{CLASS_NAMES[class_id]} #{track_id}"
        draw_text(frame, label, (int(x1), max(int(y1) - 6, 14)), 0.5)
        points = list(trails[track_id])
        for first, second in zip(points, points[1:]):
            cv2.line(frame, first, second, color, 2)

    row = 28
    for name, totals in counter.totals.items():
        draw_text(frame, f"{name}: in {totals['in']} | out {totals['out']}", (10, row))
        row += 24


def encode_video(raw_path, output_path):
    """Re-encode the annotated video to browser-friendly H.264."""
    command = [
        "ffmpeg", "-y", "-loglevel", "error", "-i", str(raw_path),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(output_path),
    ]
    try:
        subprocess.run(command, check=True, capture_output=True, timeout=settings.ffmpeg_timeout_seconds)
    except subprocess.CalledProcessError as exc:
        raise PipelineError("Video encoding failed") from exc
    finally:
        raw_path.unlink(missing_ok=True)


def process_video(options, paths, on_progress):
    """Run the full pipeline on one video and return the report."""
    started = time.monotonic()
    model = get_model(options["model"])
    reset_tracking(model)
    capture = cv2.VideoCapture(options["input_path"])
    writer = None
    frame_index = 0

    try:
        info = read_video_info(capture)
        x1, y1, x2, y2 = options["line"]
        counter = LineCounter(
            (x1 * info["width"], y1 * info["height"]),
            (x2 * info["width"], y2 * info["height"]),
            CLASS_NAMES.values(),
            dead_band=settings.dead_band_pixels,
        )
        writer = cv2.VideoWriter(
            str(paths["raw_video"]),
            cv2.VideoWriter_fourcc(*"mp4v"),
            info["fps"],
            (info["width"], info["height"]),
        )
        if not writer.isOpened():
            raise PipelineError("The output video could not be created")

        trails = defaultdict(lambda: deque(maxlen=settings.trail_length))
        while True:
            success, frame = capture.read()
            if not success:
                break
            if frame_index >= info["max_frames"]:
                raise VideoError(
                    f"The video exceeds the {settings.max_video_seconds} second limit"
                )

            result = model.track(
                frame,
                persist=True,
                tracker=TRACKER_CONFIG,
                classes=CLASS_IDS,
                conf=options["confidence"],
                verbose=False,
            )[0]
            detections = extract_detections(result)
            timestamp = frame_index / info["fps"]

            for track_id, class_id, _, box in detections:
                anchor = ((box[0] + box[2]) / 2, box[3])
                trails[track_id].append((int(anchor[0]), int(anchor[1])))
                counter.update(track_id, CLASS_NAMES[class_id], anchor, timestamp)

            draw_frame(frame, detections, trails, counter)
            writer.write(frame)
            frame_index += 1
            if info["total_frames"] > 0 and frame_index % settings.progress_every == 0:
                on_progress(min(frame_index / info["total_frames"], 0.99))
    finally:
        capture.release()
        if writer is not None:
            writer.release()
        reset_tracking(model)

    if frame_index == 0:
        raise VideoError("No frames could be decoded from the file")
    if info["total_frames"] > 0 and frame_index < 0.5 * info["total_frames"]:
        raise VideoError("The video is truncated or corrupt")

    encode_video(paths["raw_video"], paths["video"])
    elapsed = time.monotonic() - started
    return {
        "job_id": options["job_id"],
        "model": options["model"],
        "confidence": options["confidence"],
        "line": options["line"],
        "video": {
            "width": info["width"],
            "height": info["height"],
            "fps": round(info["fps"], 2),
            "frames": frame_index,
        },
        "totals": counter.totals,
        "events": counter.events,
        "processing": {
            "seconds": round(elapsed, 2),
            "fps": round(frame_index / elapsed, 2),
        },
    }