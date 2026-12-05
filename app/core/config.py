"""Application settings loaded once from environment variables."""

import os
from pathlib import Path


def read_list(name, default):
    """Read a comma-separated environment variable as a tuple."""
    raw = os.environ.get(name, default)
    return tuple(item.strip() for item in raw.split(",") if item.strip())

def read_classes(name, default):
    """Read 'id:label' pairs from an environment variable as a dictionary."""
    pairs = (item.split(":") for item in read_list(name, default))
    return {int(class_id): label.strip() for class_id, label in pairs}

class Settings:
    """Container for every configurable value of the service."""

    def __init__(self):
        env = os.environ.get
        self.redis_url = env("REDIS_URL", "redis://redis:6379/0")
        self.data_dir = Path(env("DATA_DIR", "/data"))
        self.models_dir = Path(env("MODELS_DIR", "/models"))
        self.queue_name = env("QUEUE_NAME", "video")

        self.allowed_models = read_list("ALLOWED_MODELS", "yolov8n,yolov8s")
        self.default_model = env("DEFAULT_MODEL", "yolov8n")
        self.default_confidence = float(env("DEFAULT_CONFIDENCE", "0.35"))
        self.default_line = env("DEFAULT_LINE", "0,0.5,1,0.5")

        self.allowed_extensions = read_list("ALLOWED_EXTENSIONS", ".mp4,.avi,.mov,.mkv")
        self.max_upload_mb = int(env("MAX_UPLOAD_MB", "200"))
        self.max_video_seconds = int(env("MAX_VIDEO_SECONDS", "300"))

        self.job_timeout_seconds = int(env("JOB_TIMEOUT_SECONDS", "1800"))
        self.result_ttl_seconds = int(env("RESULT_TTL_SECONDS", "86400"))

        self.max_queue_depth = int(env("MAX_QUEUE_DEPTH", "50"))
        self.queue_retry_after_seconds = int(env("QUEUE_RETRY_AFTER_SECONDS", "30"))
        self.job_files_ttl_seconds = int(env("JOB_FILES_TTL_SECONDS", "86400"))
        self.cleanup_interval_seconds = int(env("CLEANUP_INTERVAL_SECONDS", "3600"))        

        self.trail_length = int(env("TRAIL_LENGTH", "30"))
        self.progress_every = int(env("PROGRESS_EVERY", "25"))
        self.dead_band_pixels = float(env("DEAD_BAND_PIXELS", "4.0"))
        self.auth_username = env("AUTH_USERNAME", "admin")
        self.auth_password_hash = env("AUTH_PASSWORD_HASH", "")
        self.jwt_secret = env("JWT_SECRET", "")
        self.jwt_algorithm = env("JWT_ALGORITHM", "HS256")
        self.jwt_expire_minutes = int(env("JWT_EXPIRE_MINUTES", "60"))
        self.rate_limit_default = env("RATE_LIMIT_DEFAULT", "300 per minute")
        self.rate_limit_login = env("RATE_LIMIT_LOGIN", "10 per minute")
        self.rate_limit_storage_uri = env("RATE_LIMIT_STORAGE_URI", self.redis_url)        
        self.log_level = env("LOG_LEVEL", "INFO").upper()                

        self.target_classes = read_classes(
            "TARGET_CLASSES", "0:person,1:bicycle,2:car,3:motorcycle,5:bus,7:truck"
        )
        self.ffmpeg_timeout_seconds = int(env("FFMPEG_TIMEOUT_SECONDS", "600"))
        self.tracker_config = env(
            "TRACKER_CONFIG",
            str(Path(__file__).resolve().parents[1] / "services" / "tracker.yaml"),
        )
        
    def validate(self):
        """Raise when a required secret is missing or too weak."""
        if not self.auth_password_hash:
            raise RuntimeError("AUTH_PASSWORD_HASH is not set. Copy .env.example to .env")
        if len(self.jwt_secret) < 32:
            raise RuntimeError("JWT_SECRET must be at least 32 characters")

settings = Settings()