"""Submit invalid inputs and verify the service rejects or fails them safely."""

import argparse
import sys
import time

import requests

POLL_SECONDS = 2
JOB_TIMEOUT_SECONDS = 600


def submit(base_url, name, content, fields):
    """Post a job; content None sends the request without a file."""
    files = None if content is None else {"file": (name, content, "video/mp4")}
    return requests.post(
        f"{base_url}/v1/jobs/video", files=files, data=fields, timeout=120
    )


def wait_for_job(base_url, job_id):
    """Poll a job until it reaches a final state."""
    deadline = time.monotonic() + JOB_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        body = requests.get(f"{base_url}/v1/jobs/{job_id}", timeout=30).json()
        if body["status"] in ("finished", "failed"):
            return body
        time.sleep(POLL_SECONDS)
    return {"status": "timeout", "error": None}


def build_cases(video_bytes):
    """Return (label, filename, content, fields, expected_http, expected_code)."""
    return [
        ("missing file", "", None, {}, 400, "missing_file"),
        ("empty file", "empty.mp4", b"", {}, 400, "empty_file"),
        ("unsupported extension", "notes.txt", b"hello", {}, 400, "unsupported_format"),
        ("invalid line", "a.mp4", video_bytes, {"line": "2,0,1,1"}, 400, "invalid_line"),
        ("identical line points", "a.mp4", video_bytes, {"line": "0.5,0.5,0.5,0.5"}, 400, "invalid_line"),
        ("invalid model", "a.mp4", video_bytes, {"model": "yolov99"}, 400, "invalid_model"),
        ("invalid confidence", "a.mp4", video_bytes, {"confidence": "5"}, 400, "invalid_confidence"),
        ("text renamed to mp4", "fake.mp4", b"this is not a video" * 500, {}, 202, "invalid_video"),
        ("random bytes as mp4", "noise.mp4", bytes(range(256)) * 4000, {}, 202, "invalid_video"),
        ("truncated video", "cut.mp4", video_bytes[: len(video_bytes) // 3], {}, 202, "invalid_video"),
    ]


def run_case(base_url, case):
    """Run one case and return (label, outcome, passed)."""
    label, name, content, fields, expected_http, expected_code = case
    response = submit(base_url, name, content, fields)
    if response.status_code != 202:
        code = response.json().get("error", {}).get("code")
        passed = response.status_code == expected_http and code == expected_code
        return label, f"HTTP {response.status_code} {code}", passed

    body = wait_for_job(base_url, response.json()["job_id"])
    code = (body.get("error") or {}).get("code")
    passed = (
        expected_http == 202
        and body["status"] == "failed"
        and code == expected_code
    )
    return label, f"job {body['status']} {code}", passed


def service_is_healthy(base_url):
    """Return True when the API answers its health probe."""
    try:
        return requests.get(f"{base_url}/health", timeout=10).json()["status"] == "ok"
    except requests.RequestException:
        return False


def main():
    """Run every case, then prove a valid job still succeeds."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", required=True)
    parser.add_argument("--url", default="http://localhost:8000")
    args = parser.parse_args()

    with open(args.video, "rb") as handle:
        video_bytes = handle.read()

    results = []
    for case in build_cases(video_bytes):
        label, outcome, passed = run_case(args.url, case)
        healthy = service_is_healthy(args.url)
        results.append((label, outcome, passed and healthy))
        print(f"{'PASS' if passed and healthy else 'FAIL'} | {label:<24} | {outcome} | health ok: {healthy}")

    response = submit(args.url, "good.mp4", video_bytes, {})
    body = wait_for_job(args.url, response.json()["job_id"])
    recovered = body["status"] == "finished"
    results.append(("valid job after failures", body["status"], recovered))
    print(f"{'PASS' if recovered else 'FAIL'} | valid job after failures | {body['status']}")

    sys.exit(0 if all(item[2] for item in results) else 1)


if __name__ == "__main__":
    main()