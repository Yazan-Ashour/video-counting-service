"""Load test that submits videos and measures API latency and job turnaround."""

import os
import time

from locust import HttpUser, between, events, task

VIDEO_PATH = os.environ.get("LOADTEST_VIDEO", "samples/street.mp4")
POLL_INTERVAL_SECONDS = 2
JOB_TIMEOUT_SECONDS = 900


class VideoJobUser(HttpUser):
    """Simulates a client that submits a video and waits for completion."""

    wait_time = between(1, 3)

    def on_start(self):
        with open(VIDEO_PATH, "rb") as handle:
            self.video_bytes = handle.read()

    def wait_for_job(self, job_id):
        """Poll the job until it reaches a final state."""
        deadline = time.monotonic() + JOB_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            with self.client.get(
                f"/v1/jobs/{job_id}", name="GET /v1/jobs/{id}", catch_response=True
            ) as response:
                try:
                    status = response.json().get("status")
                except ValueError:
                    response.failure("invalid JSON in status response")
                    status = None
            if status in ("finished", "failed"):
                return status
            time.sleep(POLL_INTERVAL_SECONDS)
        return "timeout"

    @task
    def submit_and_wait(self):
        started = time.perf_counter()
        with self.client.post(
            "/v1/jobs/video",
            files={"file": ("sample.mp4", self.video_bytes, "video/mp4")},
            name="POST /v1/jobs/video",
            catch_response=True,
        ) as response:
            if response.status_code != 202:
                response.failure(f"unexpected status {response.status_code}")
                return
            job_id = response.json()["job_id"]

        final_status = self.wait_for_job(job_id)
        events.request.fire(
            request_type="JOB",
            name="job_turnaround",
            response_time=(time.perf_counter() - started) * 1000,
            response_length=0,
            exception=None if final_status == "finished" else RuntimeError(final_status),
            context={},
        )