"""File layout and report writers for job artifacts."""

import csv
import json

from app.core.config import settings

CSV_FIELDS = ("track_id", "class", "direction", "time_seconds")


def job_dir(job_id):
    """Return the directory that holds every file of a job."""
    return settings.data_dir / "jobs" / job_id


def output_paths(job_id):
    """Return the artifact paths of a job."""
    directory = job_dir(job_id)
    return {
        "raw_video": directory / "raw.mp4",
        "video": directory / "annotated.mp4",
        "json": directory / "report.json",
        "csv": directory / "report.csv",
    }


def missing_models():
    """Return the names of allowed models whose weights are not on disk."""
    return [
        name
        for name in settings.allowed_models
        if not (settings.models_dir / f"{name}.pt").is_file()
    ]


def write_reports(paths, report):
    """Write the JSON and CSV count reports."""
    with open(paths["json"], "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    with open(paths["csv"], "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(report["events"])