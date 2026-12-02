"""Unit tests for request validation."""

import pytest

from app.core.config import settings
from app.core.errors import ApiError
from app.schemas import jobs as schemas


class FakeUpload:
    def __init__(self, filename):
        self.filename = filename


def error_of(call, *args):
    """Run a validator that must fail and return its ApiError."""
    with pytest.raises(ApiError) as caught:
        call(*args)
    return caught.value


def test_parse_line_accepts_valid_values():
    assert schemas.parse_line("0,0.6,1,0.6") == [0.0, 0.6, 1.0, 0.6]


@pytest.mark.parametrize(
    "raw", ["1,2,3", "a,b,c,d", "0,0,1,1.5", "-0.1,0,1,1", "0.5,0.5,0.5,0.5", ""]
)
def test_parse_line_rejects_invalid_values(raw):
    error = error_of(schemas.parse_line, raw)
    assert (error.status, error.code) == (422, "invalid_line")


def test_parse_confidence_accepts_valid_value():
    assert schemas.parse_confidence("0.5") == 0.5


@pytest.mark.parametrize("raw", ["0", "1", "abc", "-1", "5"])
def test_parse_confidence_rejects_invalid_values(raw):
    error = error_of(schemas.parse_confidence, raw)
    assert (error.status, error.code) == (422, "invalid_confidence")


def test_parse_model_accepts_allowed_model():
    assert schemas.parse_model("yolov8n") == "yolov8n"


def test_parse_model_rejects_unknown_model():
    error = error_of(schemas.parse_model, "yolov99")
    assert (error.status, error.code) == (422, "invalid_model")


def test_parse_upload_accepts_known_extension_in_any_case():
    upload = FakeUpload("Clip.MP4")
    assert schemas.parse_upload({"file": upload}) == (upload, ".mp4")


@pytest.mark.parametrize("files", [{}, {"file": FakeUpload("")}])
def test_parse_upload_requires_a_file(files):
    error = error_of(schemas.parse_upload, files)
    assert (error.status, error.code) == (400, "missing_file")


def test_parse_upload_rejects_unsupported_extension():
    error = error_of(schemas.parse_upload, {"file": FakeUpload("notes.txt")})
    assert (error.status, error.code) == (400, "unsupported_format")


def test_parse_job_request_applies_defaults():
    params = schemas.parse_job_request({"file": FakeUpload("a.avi")}, {})
    assert params["model"] == settings.default_model
    assert params["confidence"] == settings.default_confidence
    assert params["line"] == [0.0, 0.5, 1.0, 0.5]
    assert params["extension"] == ".avi"