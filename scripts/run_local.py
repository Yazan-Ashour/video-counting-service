"""Run the counting pipeline on one local video without Redis or Docker."""

import argparse
from pathlib import Path

from app.core.config import settings
from app.services import storage
from app.services.processor import process_video


def main():
    """Parse arguments, process the video and print the totals."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video")
    parser.add_argument("--model", default=settings.default_model)
    parser.add_argument("--confidence", type=float, default=settings.default_confidence)
    parser.add_argument("--line", default=settings.default_line)
    parser.add_argument("--out", default="results/local")
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "raw_video": out_dir / "raw.mp4",
        "video": out_dir / "annotated.mp4",
        "json": out_dir / "report.json",
        "csv": out_dir / "report.csv",
    }
    options = {
        "job_id": "local",
        "input_path": args.video,
        "model": args.model,
        "confidence": args.confidence,
        "line": [float(value) for value in args.line.split(",")],
    }

    report = process_video(
        options, paths, lambda value: print(f"progress {value:.0%}", end="\r")
    )
    storage.write_reports(paths, report)
    print("\nTotals:", report["totals"])
    print("Processing:", report["processing"])


if __name__ == "__main__":
    main()