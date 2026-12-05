"""Load test: authenticated mix of status polling, reports, health checks and job submission."""

import os
import time

import requests
from locust import HttpUser, between, events, task

VIDEO_PATH = os.environ.get("LOADTEST_VIDEO", "samples/tiny.mp4")
USERNAME = os.environ.get("LOADTEST_USERNAME", "admin")
PASSWORD = os.environ.get("LOADTEST_PASSWORD", "demo-password-123")
SETUP_TIMEOUT_SECONDS = 300
LINE = "0,0.6,1,0.6"
SHARED = {}
SUBMISSIONS = {"accepted": 0, "rejected": 0}


def prepare_shared_state(host):
    """Log in once and create one completed job that the users can poll."""
    login = requests.post(
        f"{host}/api/v1/auth/token",
        data={"username": USERNAME, "password": PASSWORD},
        timeout=30,
    )
    login.raise_for_status()
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    with open(VIDEO_PATH, "rb") as handle:
        video = handle.read()
    created = requests.post(
        f"{host}/api/v1/jobs",
        files={"file": ("sample.mp4", video, "video/mp4")},
        data={"line": LINE},
        headers=headers,
        timeout=60,
    )
    created.raise_for_status()
    job_id = created.json()["job_id"]

    deadline = time.monotonic() + SETUP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        status = requests.get(
            f"{host}/api/v1/jobs/{job_id}", headers=headers, timeout=30
        ).json()["status"]
        if status == "completed":
            SHARED.update(headers=headers, video=video, job_id=job_id)
            return
        if status == "failed":
            raise RuntimeError("The setup job failed")
        time.sleep(1)
    raise RuntimeError("The setup job did not finish in time")


@events.test_start.add_listener
def on_test_start(environment, **kwargs):
    """Prepare the token and the reference job before users start."""
    prepare_shared_state(environment.host)


@events.test_stop.add_listener
def on_test_stop(environment, **kwargs):
    """Print how many job submissions were accepted and rejected."""
    print(
        f"Job submissions: accepted {SUBMISSIONS['accepted']}, "
        f"rejected with queue_full {SUBMISSIONS['rejected']}"
    )


class ApiUser(HttpUser):
    """Simulates a client of the counting API."""

    wait_time = between(0.5, 1.5)

    def on_start(self):
        self.client.headers.update(SHARED["headers"])

    @task(10)
    def job_status(self):
        self.client.get(
            f"/api/v1/jobs/{SHARED['job_id']}", name="GET /api/v1/jobs/{id}"
        )

    @task(3)
    def job_result(self):
        self.client.get(
            f"/api/v1/jobs/{SHARED['job_id']}/result",
            name="GET /api/v1/jobs/{id}/result",
        )

    @task(3)
    def health(self):
        self.client.get("/health", name="GET /health")

    @task(1)
    def submit_job(self):
        with self.client.post(
            "/api/v1/jobs",
            files={"file": ("sample.mp4", SHARED["video"], "video/mp4")},
            data={"line": LINE},
            name="POST /api/v1/jobs",
            catch_response=True,
        ) as response:
            if response.status_code == 202:
                SUBMISSIONS["accepted"] += 1
            elif response.status_code == 503 and "queue_full" in response.text:
                SUBMISSIONS["rejected"] += 1
                response.success()
            else:
                response.failure(f"unexpected status {response.status_code}")