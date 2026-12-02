# Video Counting Service

A deployable service that detects people and vehicles in a video, tracks each object with a unique ID, and counts the objects that cross a user-defined line, per class and per direction. Other teams use it over a REST API. Videos are processed in the background, and every request returns a job ID immediately.

It builds on the detection, tracking and counting work from the earlier task sheet project: [object-detection-tracking-counting](https://github.com/Yazan-Ashour/object-detection-tracking-counting).

## Features

- One command to start everything: `docker compose up`
- Runs with no internet after the image is built. The model weights are baked into the image.
- Long jobs run in a background worker. `POST` returns `202` and a `job_id` in milliseconds.
- A bad file or a model problem fails only that job. The service stays up.
- Detection with YOLOv8 (nano or small), ByteTrack tracking, and line-crossing counts
- Outputs: annotated H.264 video, JSON report and CSV report

## Architecture

```
client --HTTP--> api (Flask + gunicorn) --enqueue--> redis <--consume-- worker (YOLOv8 + ByteTrack)
                        |                                                   |
                        +-------------- shared volume: /data ---------------+
```

| Service | Role | Networks |
|---|---|---|
| `api` | Validates requests, saves the upload, enqueues the job, serves status and results | `frontend`, `backend` |
| `worker` | Runs detection, tracking, counting and encoding | `backend` only (no internet) |
| `redis` | Job queue and job state | `backend` only (no internet) |

The `backend` network is declared `internal: true`, so the worker and Redis cannot reach the internet. Only the API is published on port 8000.

## Requirements

- Docker Desktop (Windows or macOS) or Docker Engine on Linux, with Docker Compose v2
- At least 8 GB of RAM available to Docker and about 6 GB of free disk space
- Internet access for the first build only (base image, Python packages, YOLO weights)

## Quick start

```bash
git clone https://github.com/Yazan-Ashour/video-counting-service.git
cd video-counting-service
docker compose up --build
```

The first build takes about 5 to 15 minutes. When the logs show gunicorn listening on port 8000 and the worker waiting for jobs, the service is ready:

```bash
curl http://127.0.0.1:8000/ready
```

Expected output: `{"status":"ready"}`

After the first build, the service starts with `docker compose up`, with no internet needed.

> **Windows note:** on Docker Desktop for Windows, `localhost` may hang because of IPv6 port forwarding. Use `127.0.0.1` as shown in every example. In PowerShell, use `curl.exe` instead of `curl`.

Stop the service with `docker compose down`. Add `-v` to also delete stored jobs and the Redis data.

## Using the API

Submit a video, poll the job, then download the results.

```bash
curl -F "file=@street.mp4" -F "line=0,0.6,1,0.6" http://127.0.0.1:8000/v1/jobs/video
```

```json
{"job_id": "9caf80d5c8664e4fa711eea0ab8edf32", "status": "queued"}
```

```bash
curl http://127.0.0.1:8000/v1/jobs/<job_id>
```

```json
{
  "job_id": "9caf80d5c8664e4fa711eea0ab8edf32",
  "status": "finished",
  "progress": 1.0,
  "error": null,
  "result": {
    "processing": {"fps": 17.08, "seconds": 35.25},
    "totals": {
      "person": {"in": 1, "out": 0},
      "bicycle": {"in": 1, "out": 0},
      "car": {"in": 2, "out": 0},
      "motorcycle": {"in": 0, "out": 0},
      "bus": {"in": 0, "out": 0},
      "truck": {"in": 0, "out": 0}
    }
  },
  "links": {
    "video": "/v1/jobs/<job_id>/video",
    "report_json": "/v1/jobs/<job_id>/report.json",
    "report_csv": "/v1/jobs/<job_id>/report.csv"
  }
}
```

```bash
curl -o annotated.mp4 http://127.0.0.1:8000/v1/jobs/<job_id>/video
curl -o report.csv    http://127.0.0.1:8000/v1/jobs/<job_id>/report.csv
curl -o report.json   http://127.0.0.1:8000/v1/jobs/<job_id>/report.json
```

### Endpoints

| Method | Path | Description | Success |
|---|---|---|---|
| `GET` | `/health` | Liveness probe | `200` |
| `GET` | `/ready` | Readiness: Redis reachable and model weights present in the API container | `200`, or `503` |
| `POST` | `/v1/jobs/video` | Submit a video for processing | `202` |
| `GET` | `/v1/jobs/{job_id}` | Job status, progress, result | `200` |
| `GET` | `/v1/jobs/{job_id}/video` | Annotated video (MP4, H.264) | `200` |
| `GET` | `/v1/jobs/{job_id}/report.json` | Full report | `200` |
| `GET` | `/v1/jobs/{job_id}/report.csv` | One row per counted object | `200` |

### `POST /v1/jobs/video` parameters

Multipart form data:

| Field | Required | Default | Description |
|---|---|---|---|
| `file` | yes | none | Video file: `.mp4`, `.avi`, `.mov` or `.mkv` |
| `line` | no | `0,0.5,1,0.5` | Counting line as normalized `x1,y1,x2,y2`, each from 0 to 1 |
| `model` | no | `yolov8n` | `yolov8n` (faster) or `yolov8s` (more accurate) |
| `confidence` | no | `0.35` | Detection confidence threshold, between 0 and 1 |

### Job status

`queued` then `started` then `finished` or `failed`. While `started`, `progress` goes from 0 to 1. A failed job has an `error` object with a `code` and a `message`.

### Error codes

All errors use the same body: `{"error": {"code": "...", "message": "..."}}`

| HTTP | Code | Cause |
|---|---|---|
| 400 | `missing_file` | No `file` field in the request |
| 400 | `empty_file` | The uploaded file is empty |
| 400 | `unsupported_format` | Extension is not `.mp4`, `.avi`, `.mov` or `.mkv` |
| 400 | `invalid_line` | Line is not four numbers in 0 to 1, or its two points are identical |
| 400 | `invalid_model` | Model is not `yolov8n` or `yolov8s` |
| 400 | `invalid_confidence` | Confidence is not a number between 0 and 1 |
| 404 | `job_not_found` | Unknown job ID |
| 404 | `artifact_expired` | The result file no longer exists |
| 409 | `job_not_finished` | Result requested before the job finished successfully |
| 413 | `request_entity_too_large` | Upload exceeds `MAX_UPLOAD_MB` |
| 503 | `queue_unavailable` | Redis is not reachable |
| 503 | `models_missing` | `/ready` found missing weights in the API container |
| 500 | `internal_error` | Unexpected server error |

Error codes inside a failed job (`error.code` in the job status):

| Code | Cause |
|---|---|
| `invalid_video` | Corrupt, truncated or unreadable video, or longer than `MAX_VIDEO_SECONDS` |
| `model_unavailable` | The model weights are missing or cannot be loaded |
| `processing_failed` | Unexpected error during processing |
| `job_failed` | The job failed or timed out without a specific error |

## Setting the counting line

The line is given as normalized coordinates, `x1,y1,x2,y2`, where `0,0` is the top-left corner and `1,1` is the bottom-right corner. Normalized values mean the same request works for any resolution.

To place the line on a new video:

1. Open a frame of the video in any image viewer and note the pixel position of the line's two end points.
2. Divide each x by the video width, and each y by the video height.
3. Pass the four values as `line`.

Examples:

| Line | Value |
|---|---|
| Horizontal line at 60% of the height | `0,0.6,1,0.6` |
| Vertical line in the middle | `0.5,0,0.5,1` |
| Horizontal line limited to the left half | `0,0.6,0.5,0.6` |

**Direction rule:** walk from the first point to the second point, as seen on screen. Crossing toward your right-hand side counts as `in`, and crossing toward your left-hand side counts as `out`. For `0,0.6,1,0.6` (left to right), `in` means moving down the image. To invert the directions, swap the two points (`1,0.6,0,0.6`).

**Where counting happens:** the anchor of each object is the bottom-center of its box, so a line placed at foot or wheel level works best. Use `scripts/run_local.py` to test a line quickly (see Development).

### How double counting is prevented

- Each track ID is counted at most once.
- A dead band of 4 pixels around the line ignores jitter, so an object that stops on the line or oscillates across it is not counted repeatedly.
- A crossing is only counted when the object passes within the line segment, not on its extension.
- Only a change from one side of the line to the other counts. An object first seen already on one side is not counted.

## Configuration

Set variables in the shell before `docker compose up`, or edit the `environment:` block of `docker-compose.yml`.

| Variable | Default | Description |
|---|---|---|
| `MAX_UPLOAD_MB` | `200` | Maximum upload size in MB |
| `MAX_VIDEO_SECONDS` | `300` | Maximum video duration in seconds |
| `OMP_NUM_THREADS` | `2` | Thread hint passed to the worker and API containers |

Values that are not passed through `docker-compose.yml` by default (add them under `environment:` to override):

| Variable | Default | Description |
|---|---|---|
| `DEFAULT_MODEL` | `yolov8n` | Model used when none is given |
| `DEFAULT_CONFIDENCE` | `0.35` | Confidence used when none is given |
| `JOB_TIMEOUT_SECONDS` | `1800` | A job is stopped after this time |
| `RESULT_TTL_SECONDS` | `86400` | How long Redis keeps job state and results |

Example (PowerShell):

```powershell
$env:MAX_VIDEO_SECONDS=120
docker compose up -d --force-recreate worker
```

Scale the number of workers:

```bash
docker compose up -d --scale worker=2
```

## Verifying offline operation

The requirement is that the service runs with no internet after the build. Two checks prove it.

**1. The service works with no network**

1. Build once: `docker compose up --build`, then `docker compose down`.
2. Disconnect Wi-Fi or unplug the network cable.
3. Start the service without `--build`: `docker compose up`.
4. Submit a video and confirm the job reaches `finished`.

**2. The worker is isolated by design**

With the internet connected, run the same request from the worker and from the API:

```bash
docker compose exec worker python -c "import urllib.request; urllib.request.urlopen('https://example.com', timeout=5)"
docker compose exec api    python -c "import urllib.request; print(urllib.request.urlopen('https://example.com', timeout=5).status)"
```

The worker fails with `URLError: Temporary failure in name resolution`, and the API prints `200`. Weights are copied into the image at build time, and `YOLO_OFFLINE=1` and `YOLO_AUTOINSTALL=false` stop Ultralytics from trying to download anything at runtime.

Evidence from the test run:

- `docs\offline-job-finished.png`: a job finished with the network disconnected
- `docs\worker-no-internet-1.png` and `docs/worker-no-internet-2.png`: the worker fails while the API returns `200`

## Failure handling

Any error fails only the job (or is rejected with a 4xx), the service stays up, and the next valid job succeeds. The automated check is `scripts/failure_tests.py`:

```bash
pip install requests
python scripts/failure_tests.py --video samples/short.mp4 --url http://127.0.0.1:8000
```

It sends 10 invalid inputs, checks `/health` after each one, and then submits a valid job to prove the worker survived. Result of the test run: **11 of 11 cases passed**.

| Case | Result |
|---|---|
| Missing file | `400` `missing_file` |
| Empty file | `400` `empty_file` |
| Wrong extension (`.txt`) | `400` `unsupported_format` |
| Line out of range | `400` `invalid_line` |
| Line with identical points | `400` `invalid_line` |
| Unknown model | `400` `invalid_model` |
| Confidence out of range | `400` `invalid_confidence` |
| Text file renamed to `.mp4` | Job `failed`: `invalid_video` |
| Random bytes renamed to `.mp4` | Job `failed`: `invalid_video` |
| Truncated video | Job `failed`: `invalid_video` |
| Valid job after all failures | Job `finished` |

Cases tested by hand:

| Case | How it was tested | Result |
|---|---|---|
| Upload over the size limit | `MAX_UPLOAD_MB=1`, upload a larger file | `413` `request_entity_too_large` |
| Video over the duration limit | `MAX_VIDEO_SECONDS=10`, submit a 20 s video | Job `failed`: `invalid_video`, "exceeds the 10 second limit" |
| Model weights deleted | `docker compose exec worker rm /models/yolov8n.pt` | Job `failed`: `model_unavailable`, other jobs unaffected |

After every case, `/health` returned `ok`. Screenshots: `docs/failure-tests.png` and `docs/413-response.png`.

## Load test

### Setup

| Item | Value |
|---|---|
| Machine | AMD Ryzen 7 5800H, 8 cores, 16 logical processors |
| Docker | Docker Desktop 4.53 on Windows, WSL 2 backend. Containers see 16 CPUs and 7.4 GB of RAM |
| Model | `yolov8n`, confidence 0.35, CPU only |
| Test video | 10 s clip, 1920x1080, 59.94 fps, 602 frames |
| Tool | Locust 2.47.0, `loadtest/locustfile.py` |
| Behavior of each simulated user | Upload the video, poll the job every 2 s until it finishes, repeat |

A single job on an idle service takes **35.25 s at 17.08 FPS**, so one worker can finish at most about 1.7 jobs per minute.

### Results

| Users | Workers | POST p50 / p95 (ms) | GET status p50 / p95 (ms) | Job turnaround p50 / p95 (s) | Jobs finished | Jobs/min | Failures |
|---|---|---|---|---|---|---|---|
| 1 | 1 | 56 / 80 | 5 / 12 | 34 / 40 | 4 in 3 min | 1.3 | 0 |
| 2 | 1 | 80 / 98 | 5 / 10 | 71 / 73 | 6 in 4 min | 1.5 | 0 |
| 4 | 1 | 68 / 100 | 5 / 9 | 131 / 131 | 8 in 5 min | 1.6 | 0 |
| 4 | 2 | 110 / 190 | 7 / 17 | 117 / 119 | 10 in 5 min | 2.0 | 0 |

Notes on reading the table:

- Percentiles are the approximate values printed by Locust. With only 4 to 10 finished jobs per run, the p95 turnaround is effectively the maximum.
- Jobs/min is jobs finished inside the run window divided by its length. Jobs still running when the window closed are not counted, so it slightly underestimates throughput.
- A run with 8 users was skipped because of the project deadline.
- Raw Locust output is in `docs/loadtest/`.

### Resource use during the runs (`docker stats`)

| Run | Worker CPU | API CPU | Redis CPU |
|---|---|---|---|
| 1 worker | 640% to 1085% | 0.3% to 28% | 0.5% to 4% |
| 2 workers | about 650% each (about 1300% total) | 0.2% | 0.7% |

Screenshots: `docs/docker-stats-1-worker.png` and `docs/docker-stats-2-workers.png`.

### Bottleneck

The bottleneck is **CPU-bound YOLO inference in the worker**.

- The API stays fast and flat at every load level: POST p95 is under 200 ms and GET p95 is under 20 ms, even while the worker is fully busy.
- Turnaround grows by about 35 s per queued job (34 s, 71 s, 131 s for 1, 2 and 4 users). That is the processing time of one job, so jobs wait in line.
- Throughput does not grow with the number of users (1.3, 1.5, 1.6 jobs/min), so the single worker is saturated.
- The worker runs at 640% to 1085% CPU while the API and Redis are nearly idle.

### Measured improvement: second worker

Running two workers (`docker compose up -d --scale worker=2`) at 4 users:

| Metric | 1 worker | 2 workers | Change |
|---|---|---|---|
| Turnaround p50 | 131 s | 117 s | 11% lower |
| Throughput | 1.6 jobs/min | 2.0 jobs/min | 25% higher |

The gain is much smaller than 2x because each worker already uses about 6.5 of the 16 logical CPUs, and the machine has only 8 physical cores. Two workers compete for the same cores, so each job runs slower. Adding workers helps only while there are spare cores. The reason each worker uses so many cores (PyTorch, OpenCV and ffmpeg threads) was not investigated, and `OMP_NUM_THREADS=2` did not limit it.

### Problem found by the load test

The first run showed 2 failures out of 98 requests (`RemoteDisconnected`). Gunicorn closes idle keep-alive connections after 2 seconds, and the test polls every 2 seconds, so a request sometimes reused a connection the server was closing. The fix was `--keep-alive 75` in the Dockerfile. After the fix, all four runs had 0 failures.

### Possible improvements (not measured)

| Idea | Expected effect |
|---|---|
| Lower the inference size (`imgsz=480`) | Less compute per frame, so fewer cores per job |
| Process every 2nd frame | About half the compute, with some loss of tracking accuracy |
| Export the model to ONNX or OpenVINO | Faster CPU inference |
| Limit CPUs per worker (`cpus:` in compose) | Predictable scaling with several workers |
| Run workers on GPU machines | Large speedup |
| Load the model once per worker, not once per job | Saves the model loading time on every job |

### Reproducing the load test

```bash
pip install locust==2.47.0
ffmpeg -i samples/short.mp4 -t 10 -c copy samples/load.mp4
LOADTEST_VIDEO=samples/load.mp4 locust -f loadtest/locustfile.py --headless \
  -u 4 -r 1 -t 5m --host http://127.0.0.1:8000 --csv results/u4_w1
```

PowerShell: set the video first with `$env:LOADTEST_VIDEO="samples/load.mp4"`. Wait until the queue is empty before each run: `docker compose exec redis redis-cli llen rq:queue:video` must print `0`.

## Development

Run the pipeline on one local video without Docker or Redis. This needs Python 3.11, ffmpeg and the packages in `requirements.txt` (plus `torch` and `torchvision` from the CPU index):

```bash
python scripts/download_weights.py models yolov8n yolov8s
MODELS_DIR=models PYTHONPATH=. python scripts/run_local.py samples/street.mp4 --line 0,0.6,1,0.6
```

PowerShell:

```powershell
$env:MODELS_DIR="models"; $env:PYTHONPATH="."
python scripts\run_local.py samples\street.mp4 --line 0,0.6,1,0.6
```

The output (`annotated.mp4`, `report.json`, `report.csv`) is written to `results/local/`.

### Project layout

```
.
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
├── app/
│   ├── api.py          HTTP API
│   ├── worker.py       queue worker
│   ├── jobs.py         job entry point, error mapping
│   ├── processor.py    detection, tracking, annotation
│   ├── counting.py     line-crossing logic
│   ├── storage.py      file layout and report writers
│   ├── config.py       environment configuration
│   ├── errors.py       pipeline exceptions
│   └── tracker.yaml    ByteTrack settings
├── scripts/            weights download, local run, failure tests
├── loadtest/           Locust test
└── docs/               screenshots and load test results
```

### Sample videos

The sample videos are not stored in this repository. Use any fixed-camera street, parking or entrance video of 30 seconds to 2 minutes. The videos used for testing were 1920x1080 at 59.94 fps.

## Limitations

- **No authentication or rate limiting.** Put the service behind a reverse proxy or API gateway before exposing it.
- **No automatic cleanup of job files.** `RESULT_TTL_SECONDS` expires job state in Redis, but the files in the `job-data` volume stay until deleted manually.
- **ID switches and class flicker.** In crowded or occluded scenes a tracker can assign a new ID to the same object, which can cause a double count. A class that flickers between, for example, car and truck can also change the per-class totals.
- **`/ready` checks the API's model files and Redis, not the worker's.** A worker that lost its weights still shows `ready`. The problem appears as a `model_unavailable` job error.
- **A native crash inside OpenCV or PyTorch would kill the worker process.** Docker restarts it (`restart: unless-stopped`), but the job that was running stays stuck until its timeout.
- **The upload size limit is enforced by Flask after the body is received.** A reverse proxy (for example nginx with `client_max_body_size`) would reject oversized uploads earlier.
- **The model is loaded for every job**, which adds startup time to each one.
- **CPU only.** Throughput is limited by the number of physical cores.
- **One counting line per job.** Zone counting, dwell time and heatmaps are not implemented.
- **Progress is reported only when the video reports its frame count.**
- **Result retrieval requires the job to have finished successfully.**

## Troubleshooting

| Problem | Fix |
|---|---|
| `curl http://localhost:8000` hangs on Windows | Use `127.0.0.1` instead of `localhost` |
| In PowerShell, `curl` fails | Use `curl.exe` |
| Empty reply right after `docker compose up -d` | Gunicorn needs a few seconds to start. Wait 10 seconds and retry |
| `/ready` returns `503` | Run `docker compose logs api`. Redis may still be starting, or weights are missing |
| Job stays `queued` | Check that a worker is running with `docker compose ps` and `docker compose logs worker` |
| Job `failed` with `invalid_video` | The file is corrupt, truncated or longer than `MAX_VIDEO_SECONDS`. Try re-encoding it with ffmpeg |
| Counts are zero or look wrong | The line is not where objects cross. Test it with `scripts/run_local.py` and adjust `line` |
| `in` and `out` are the wrong way round | Swap the two line points |
| First build is very slow | Torch and the YOLO weights are large. Later builds reuse the cache |
| Port 8000 already in use | Change the published port in `docker-compose.yml` (`"8000:8000"`) |
| Upload of a very large file stalls on Docker Desktop for Windows | Lower the file size or test the limit with a small `MAX_UPLOAD_MB` |

## Technology

Python 3.11, Flask, gunicorn, Redis, RQ, Ultralytics YOLOv8, ByteTrack, OpenCV, ffmpeg, Docker Compose, Locust.