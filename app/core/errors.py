"""Exceptions raised by the API and the processing pipeline."""


class ApiError(Exception):
    """Client-facing error carrying an HTTP status, a code and optional headers."""

    def __init__(self, status, code, message, headers=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.headers = headers or {}


class PipelineError(Exception):
    """Base class for expected processing failures."""


class VideoError(PipelineError):
    """Raised when the input video is invalid, corrupt or too long."""


class ModelError(PipelineError):
    """Raised when the detection model is missing or cannot be loaded."""