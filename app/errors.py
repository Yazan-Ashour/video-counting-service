"""Exceptions raised by the processing pipeline."""


class PipelineError(Exception):
    """Base class for expected processing failures."""


class VideoError(PipelineError):
    """Raised when the input video is invalid, corrupt or too long."""


class ModelError(PipelineError):
    """Raised when the detection model is missing or cannot be loaded."""