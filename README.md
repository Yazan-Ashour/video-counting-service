# Video Counting Service

A containerized REST API that detects people and vehicles in a video, tracks each object with a unique ID, and counts the objects that cross a user-defined line, per class and direction. It is secured with JWT, rate limited, writes structured JSON logs, and processes videos in a background worker. It runs fully offline after the image is built.

It builds on the detection, tracking and counting work from the earlier task-sheet project: [object-detection-tracking-counting](https://github.com/Yazan-Ashour/object-detection-tracking-counting).

## Contents

1. [Architecture](#architecture)
2. [Quick start](#quick-start)
3. [Authentication](#authentication)
4. [API](#api)
5. [Setting the counting line](#setting-the-counting-line)
6. [Configuration](#configuration)
7. [Observability](#observability)
8. [Testing](#testing)
9. [Load test](#load-test)
10. [Offline operation](#offline-operation)
11. [Limitations](#limitations)
12. [Troubleshooting](#troubleshooting)

## Architecture

```
                    Bearer JWT
  client ----HTTP----> api (Flask + gunicorn) ----enqueue----> redis <----consume---- worker
                          |  rate limiting (redis)                |                    |
                          |  JSON logs                            |           YOLOv8 + ByteTrack
                          |                                       |           models loaded once
                          +----------- shared volume /data -------+-------------------+
```

| Service | Role | Networks |
|---|---|---|
| `api` | Authenticates, validates, saves the upload, enqueues the job, serves status and results | `frontend`, `backend` |
| `worker` | Loads the models at startup, then runs detection, tracking, counting and encoding | `backend` only (no internet) |
| `redis` | Job queue, job state and rate limit counters | `backend` only (no internet) |

The `backend` network is `internal: true`, so the worker and Redis cannot reach the internet. Only the API publishes a port (8000).

### Code layout

```
app/
├── main.py            application factory, token enforcement
├── worker.py          queue worker, preloads the models
├── api/               routes, auth endpoint, health probes, error handlers, request logging
├── schemas/           request validation and response shaping
├── services/          job queue, storage, detection/tracking pipeline, line counting, background task
└── core/              settings, security (JWT, hashing), rate limiting, logging, errors
tests/                 unit and API tests (pytest)
scripts/               weights download, password hashing, local run, failure tests
loadtest/              Locust test
docs/                  screenshots and load test results
```

### Design note: Flask instead of FastAPI

The suggested stack is FastAPI with Pydantic. This project uses Flask because the code follows a no-type-annotation rule, and FastAPI and Pydantic depend on annotations to parse requests. The Pydantic schemas are replaced by plain validation functions in `app/schemas/`, and `pydantic-settings` by the `Settings` class in `app/core/config.py`. FastAPI's generated Swagger page is not available (see [Limitations](#limitations)); every endpoint is documented below with curl examples.

## Quick start

Requirements: Docker with Docker Compose v2, about 8 GB of RAM available to Docker, and about 6 GB of disk space. Internet access is needed for the first build only.

```bash
git clone https://github.com/Yazan-Ashour/video-counting-service.git
cd video-counting-service
docker compose up --build
```

PowerShell: `Copy-Item .env.example .env`

The first build takes 5 to 15 minutes. When the logs show gunicorn listening and the worker waiting for jobs, check the service:

```bash
curl http://127.0.0.1:8000/ready
```

Expected: `{"status":"ready"}`. After the first build, `docker compose up` starts the service with no internet.

The service starts with the demo credentials from .env.example: user admin, password demo-password-123. These are public and for local testing only. To use your own, create .env (see Authentication); its values override the defaults

> **Windows:** use `127.0.0.1`, not `localhost`, which can hang on Docker Desktop because of IPv6 forwarding. In PowerShell use `curl.exe`, and use `Copy-Item` instead of `cp`.

Stop with `docker compose down`. Add `-v` to also delete stored jobs and Redis data.

## Authentication

Every `/api/v1` endpoint requires a bearer token. `/health` and `/ready` are public.

The user comes from environment variables. The password is stored only as a salted scrypt hash (Werkzeug), and tokens are signed HS256 JWTs with an expiry. Wrong credentials, a missing token, an invalid token and an expired token all return `401` with different codes.

Set your own credentials:

```bash
docker compose run --rm --no-deps api python -m scripts.hash_password
```

The script asks for a password and prints two lines. Put them in `.env`, keeping the single quotes around the hash, because Compose treats `$` as a variable otherwise:

```
AUTH_PASSWORD_HASH='scrypt:32768:8:1$...'
JWT_SECRET=<64 random hex characters>
```

Then restart the API: `docker compose up -d --force-recreate api`. `.env` is excluded from git and from the image.

## API

All paths are under `/api/v1` except the probes. Errors always have the form `{"error": {"code": "...", "message": "..."}}`.

| Method | Path | Auth | Description | Success |
|---|---|---|---|---|
| `GET` | `/health` | no | Liveness | `200` |
| `GET` | `/ready` | no | Readiness: Redis reachable, model weights present in the API container | `200` / `503` |
| `POST` | `/api/v1/auth/token` | no | Exchange credentials for a JWT | `200` |
| `POST` | `/api/v1/jobs` | yes | Submit a video | `202` |
| `GET` | `/api/v1/jobs/{id}` | yes | Status, progress, summary | `200` |
| `GET` | `/api/v1/jobs/{id}/result` | yes | Full count report (JSON) | `200` |
| `GET` | `/api/v1/jobs/{id}/result.csv` | yes | Count report (CSV) | `200` |
| `GET` | `/api/v1/jobs/{id}/video` | yes | Annotated video (MP4, H.264) | `200` |

### Examples (PowerShell, `curl.exe`)

**Get a token**

```powershell
$response = curl.exe -s -X POST -d "username=admin&password=demo-password-123" http://127.0.0.1:8000/api/v1/auth/token
$token = ($response | ConvertFrom-Json).access_token
```

```json
{"access_token": "eyJhbGciOi...", "token_type": "bearer", "expires_in": 3600}
```

The body can also be JSON: `{"username": "...", "password": "..."}` with `Content-Type: application/json`.

**Submit a video**

```powershell
curl.exe -F "file=@samples/load.mp4" -F "line=0,0.6,1,0.6" -H "Authorization: Bearer $token" http://127.0.0.1:8000/api/v1/jobs
```

```json
{"job_id": "2ebeb46629654a93858ce1197c5a41cb", "status": "pending"}
```

| Field | Required | Default | Description |
|---|---|---|---|
| `file` | yes | none | `.mp4`, `.avi`, `.mov` or `.mkv` |
| `line` | no | `0,0.5,1,0.5` | Normalized `x1,y1,x2,y2`, each from 0 to 1 |
| `model` | no | `yolov8n` | `yolov8n` (faster) or `yolov8s` (more accurate) |
| `confidence` | no | `0.35` | Detection threshold, between 0 and 1 |

**Poll a job** (`pending`, then `processing`, then `completed` or `failed`)

```powershell
curl.exe -H "Authorization: Bearer $token" http://127.0.0.1:8000/api/v1/jobs/<job_id>
```

```json
{
  "job_id": "2ebeb46629654a93858ce1197c5a41cb",
  "status": "completed",
  "progress": 1.0,
  "error": null,
  "summary": {
    "processing": {"fps": 17.46, "seconds": 34.49},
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
    "video": "/api/v1/jobs/<job_id>/video",
    "result": "/api/v1/jobs/<job_id>/result",
    "result_csv": "/api/v1/jobs/<job_id>/result.csv"
  }
}
```

A failed job has `"status": "failed"` and an `error` object, for example `{"code": "invalid_video", "message": "The video is truncated or corrupt"}`.

**Download the results**

```powershell
curl.exe -H "Authorization: Bearer $token" http://127.0.0.1:8000/api/v1/jobs/<job_id>/result
curl.exe -H "Authorization: Bearer $token" -o report.csv http://127.0.0.1:8000/api/v1/jobs/<job_id>/result.csv
curl.exe -H "Authorization: Bearer $token" -o annotated.mp4 http://127.0.0.1:8000/api/v1/jobs/<job_id>/video
```

The result contains `totals` and an `events` list with one entry per counted object:

```json
{"track_id": 1, "class": "car", "direction": "in", "time_seconds": 1.72}
```

**Probes**

```powershell
curl.exe http://127.0.0.1:8000/health
curl.exe http://127.0.0.1:8000/ready
```

In bash, the same commands work with `curl`; copy the token from the login response into `TOKEN=...` and use `-H "Authorization: Bearer $TOKEN"`.

### Error codes

| HTTP | Code | Cause |
|---|---|---|
| 400 | `missing_file` | No `file` field |
| 400 | `empty_file` | The uploaded file is empty |
| 400 | `unsupported_format` | Extension not allowed |
| 401 | `missing_token` | No bearer token on a protected endpoint |
| 401 | `invalid_token` | Malformed, tampered or wrongly signed token |
| 401 | `token_expired` | The token has expired |
| 401 | `invalid_credentials` | Wrong username or password |
| 404 | `job_not_found` | Unknown job ID |
| 404 | `artifact_expired` | The result file no longer exists |
| 404 | `not_found` | Unknown route |
| 409 | `job_not_finished` | Result requested before the job completed |
| 413 | `request_entity_too_large` | Upload exceeds `MAX_UPLOAD_MB` |
| 422 | `invalid_line` | Line is not four numbers in 0 to 1, or its points are identical |
| 422 | `invalid_model` | Model not in `ALLOWED_MODELS` |
| 422 | `invalid_confidence` | Not a number between 0 and 1 |
| 422 | `invalid_credentials_format` | Login without username and password |
| 429 | `too_many_requests` | Rate limit exceeded (`Retry-After` header is set) |
| 500 | `internal_error` | Unexpected server error |
| 503 | `queue_unavailable` | Redis is unreachable |
| 503 | `models_missing` | `/ready`: weights missing in the API container |

Error codes of a failed job (`error.code` in the job status): `invalid_video` (corrupt, truncated, unreadable or too long), `model_unavailable` (weights missing or not loadable), `processing_failed` (unexpected error), `job_failed` (failed or timed out without details).

Rate limit responses carry `X-RateLimit-Limit`, `X-RateLimit-Remaining` and `X-RateLimit-Reset` headers.

## Setting the counting line

The line is given as normalized coordinates `x1,y1,x2,y2`, where `0,0` is the top-left corner and `1,1` the bottom-right. The same request works for any resolution.

1. Open a frame of the video and note the pixel position of the line's end points.
2. Divide each x by the video width and each y by the video height.
3. Pass the four values as `line`.

| Line | Value |
|---|---|
| Horizontal line at 60% of the height | `0,0.6,1,0.6` |
| Vertical line in the middle | `0.5,0,0.5,1` |
| Horizontal line over the left half only | `0,0.6,0.5,0.6` |

**Direction rule:** walk from the first point to the second point as seen on screen. Crossing toward your right-hand side is `in`, toward your left-hand side is `out`. For `0,0.6,1,0.6`, `in` means moving down the image. Swap the two points to invert the directions.

The anchor of each object is the bottom-center of its box, so a line at foot or wheel level works best. To test a line without Docker: `python -m scripts.run_local samples/street.mp4 --line 0,0.6,1,0.6` (needs Python 3.11, ffmpeg and the packages from `requirements.txt`; set `MODELS_DIR` to a folder with the weights).

**Double counting is prevented by:** counting each track ID at most once; a 4-pixel dead band around the line that ignores jitter; counting only crossings inside the line segment; and counting only a change from one side to the other, so an object first seen already on one side is not counted.

## Configuration

Values come from environment variables, read once in `app/core/config.py`. Copy `.env.example` to `.env` to change them. Without a value, the default applies, except the three secrets marked required.

| Variable | Default | Description |
|---|---|---|
| `AUTH_USERNAME` | `admin` | The API user |
| `AUTH_PASSWORD_HASH` | required | scrypt hash of the password |
| `JWT_SECRET` | required | Signing key, at least 32 characters |
| `JWT_EXPIRE_MINUTES` | `60` | Token lifetime |
| `RATE_LIMIT_DEFAULT` | `300 per minute` | Limit per user (per IP before login) |
| `RATE_LIMIT_LOGIN` | `10 per minute` | Limit on `/auth/token` |
| `RATE_LIMIT_STORAGE_URI` | `REDIS_URL` | Where limit counters are kept |
| `REDIS_URL` | `redis://redis:6379/0` | Queue and state backend |
| `DATA_DIR` | `/data` | Uploaded videos and results |
| `MODELS_DIR` | `/models` | YOLO weights |
| `QUEUE_NAME` | `video` | Job queue name |
| `ALLOWED_MODELS` | `yolov8n,yolov8s` | Models clients may request |
| `DEFAULT_MODEL` | `yolov8n` | Model when none is given |
| `DEFAULT_CONFIDENCE` | `0.35` | Confidence when none is given |
| `DEFAULT_LINE` | `0,0.5,1,0.5` | Line when none is given |
| `ALLOWED_EXTENSIONS` | `.mp4,.avi,.mov,.mkv` | Accepted file types |
| `MAX_UPLOAD_MB` | `200` | Maximum upload size |
| `MAX_VIDEO_SECONDS` | `300` | Maximum video duration |
| `JOB_TIMEOUT_SECONDS` | `1800` | A job is stopped after this time |
| `RESULT_TTL_SECONDS` | `86400` | How long Redis keeps job state |
| `TRAIL_LENGTH` | `30` | Points in each movement trail |
| `PROGRESS_EVERY` | `25` | Frames between progress updates |
| `DEAD_BAND_PIXELS` | `4.0` | Jitter band around the line |
| `LOG_LEVEL` | `INFO` | Logging level |
| `OMP_NUM_THREADS` | `2` | Thread hint for the containers |

Scale the workers with `docker compose up -d --scale worker=2`.

## Observability

Every request writes one JSON line to stdout, and the worker logs in JSON too:

```json
{"time": "2026-12-02T21:19:32.863268+00:00", "level": "INFO", "logger": "app.request", "message": "request", "request_id": "aff80f1b02354d7da1c83b96d8da75cb", "user": "admin", "method": "POST", "endpoint": "/api/v1/auth/token", "status": 200, "duration_ms": 107.82}
```

- A request ID is created for every request and returned in the `X-Request-ID` header. A client-supplied `X-Request-ID` is reused.
- `endpoint` is the route template (`/api/v1/jobs/<job_id>`), and `user` is the token subject.
- Headers, bodies, tokens and passwords are never logged. A check after a wrong-password login and a successful login found no password, token or `eyJ` string in the logs.
- `GET /health` is liveness. `GET /ready` checks Redis and the model weights.

View logs with `docker compose logs api` and `docker compose logs worker`.

## Testing

Unit and API tests use pytest and Flask's test client. The queue is replaced by fakes, so no Redis, Docker or model is needed.

```bash
pip install Flask Flask-Limiter PyJWT redis rq pytest
python -m pytest -v
```

Result: **82 passed in 4.7 s**. They cover line-crossing logic (direction, jitter, once-only counting, outside-segment crossings), request validation, password hashing, JWT creation, tampering and expiry, login, 401 and 429 cases, invalid input, status mapping, 404/409/413 and the health probes.

An end-to-end script runs against the running service:

```bash
pip install requests
python scripts/failure_tests.py --video samples/short.mp4
```

It sends 12 bad inputs (two without a valid token, ten invalid requests or files), checks `/health` after each, and then submits a valid job to prove the worker survived. Result: **13 of 13 passed**.

| Case | Result |
|---|---|
| No token, invalid token | `401` `missing_token`, `invalid_token` |
| Missing file, empty file, wrong extension | `400` `missing_file`, `empty_file`, `unsupported_format` |
| Bad line, identical line points, unknown model, bad confidence | `422` `invalid_line`, `invalid_model`, `invalid_confidence` |
| Text or random bytes renamed to `.mp4`, truncated video | Job `failed`: `invalid_video` |
| Valid job after all failures | Job `completed` |

Checked by hand: oversized upload (`MAX_UPLOAD_MB=1`) gives `413`; a 20 s video with `MAX_VIDEO_SECONDS=10` fails the job with `invalid_video`; deleted model weights fail the job with `model_unavailable` while other jobs are unaffected; eleven wrong logins in one minute give `429`. After every case `/health` stayed `ok`.

Screenshots: `docs/failure-tests.png`, `docs/413-response.png`.

## Load test

Tool: Locust 2.47.0, `loadtest/locustfile.py`. Machine: AMD Ryzen 7 5800H (8 cores, 16 threads), Docker Desktop 4.53 on Windows with the WSL 2 backend (the containers see 16 CPUs and 7.4 GB RAM), one worker, `yolov8n`, CPU only.

### API load: 10 and 50 concurrent users

Each simulated user shares one token and repeats a weighted mix of requests with 0.5 to 1.5 s between them:

| Task | Weight |
|---|---|
| `GET /api/v1/jobs/{id}` (a completed job) | 10 |
| `GET /api/v1/jobs/{id}/result` | 3 |
| `GET /health` | 3 |
| `POST /api/v1/jobs` (a 1-second clip, so the real queue and worker are exercised) | 1 |

Each scenario ran 3 minutes. The default rate limit was raised to 100000 per minute for the test, because all users share one token. Normal operation uses `300 per minute`.

| Scenario | Requests | Failures | Requests/s | p50 (ms) | p95 (ms) |
|---|---|---|---|---|---|
| 10 users | 1,719 | 0 (0%) | 9.6 | 7 | 16 |
| 50 users | 8,424 | 0 (0%) | 47.1 | 7 | 19 |

Per endpoint, p50 / p95 in ms:

| Endpoint | 10 users | 50 users |
|---|---|---|
| `GET /api/v1/jobs/{id}` | 7 / 12 | 8 / 15 |
| `GET /api/v1/jobs/{id}/result` | 7 / 13 | 8 / 15 |
| `GET /health` | 5 / 7 | 5 / 9 |
| `POST /api/v1/jobs` | 19 / 36 | 19 / 38 |

Requests per second is set by the number of users and their think time, so it shows the load the API handled, not its limit.

### CPU and RAM (`docker stats`, across both scenarios)

| Container | CPU | RAM |
|---|---|---|
| api | 4% to 33% | 106 to 108 MiB |
| worker | 495% to 740% | 639 MiB to 1.56 GiB |
| redis | 1% to 3% | about 9 MiB |

Screenshot of the `docker stats` output and raw Locust results: `docs/loadtest-api/`.

### Bottleneck

The bottleneck is the **worker**. The API stays below 40 ms at p95 at both load levels while using at most one third of a core, but the worker runs at 500% to 740% CPU doing YOLO inference. Jobs are accepted much faster (509 submissions in the 50-user run) than one worker can process them (about 3 to 4 s per 1-second clip), so they wait in the queue. The queue has no upper limit, and each queued job keeps its upload on disk. Queue depth was not measured.

### Proposed improvement (not implemented)

Add admission control: reject new jobs with `503 queue_full` when the queue length exceeds a configured limit, and delete old job folders on a schedule. This keeps latency and disk use bounded under overload instead of accepting work that cannot be finished. For more throughput, the measured option is more workers, but on this 8-core machine they compete for the same cores (see below); a smaller inference size (`imgsz=480`), skipping frames, an ONNX/OpenVINO export or GPU workers would raise capacity per core.

### Video throughput and the second worker

Measured earlier, before authentication and model preloading were added, with a 10 s clip (1920x1080, 59.94 fps, 602 frames) and users who upload a video and wait for the result. One job on an idle service took 35.25 s at 17.08 FPS.

| Users | Workers | POST p50 / p95 (ms) | GET status p50 / p95 (ms) | Turnaround p50 / p95 (s) | Jobs finished | Failures |
|---|---|---|---|---|---|---|
| 1 | 1 | 56 / 80 | 5 / 12 | 34 / 40 | 4 in 3 min | 0 |
| 2 | 1 | 80 / 98 | 5 / 10 | 71 / 73 | 6 in 4 min | 0 |
| 4 | 1 | 68 / 100 | 5 / 9 | 131 / 131 | 8 in 5 min | 0 |
| 4 | 2 | 110 / 190 | 7 / 17 | 117 / 119 | 10 in 5 min | 0 |

Turnaround grows by about 35 s per queued job, so throughput stays near 1.6 jobs/min however many users submit. A second worker raised throughput from 1.6 to 2.0 jobs/min (about 25%) and lowered turnaround at 4 users from 131 s to 117 s (about 11%). The gain is small because one worker already uses 6 to 11 of the 16 logical CPUs and the machine has only 8 physical cores. With only 4 to 10 finished jobs per run, p95 turnaround is effectively the maximum.

That first load test found 2 failures in 98 requests (`RemoteDisconnected`): gunicorn closed idle keep-alive connections after 2 s while the client polled every 2 s. Setting `--keep-alive 75` fixed it, and all later runs had 0 failures.

### Reproduce

```bash
pip install locust==2.47.0
ffmpeg -i samples/short.mp4 -t 1 -an -c:v libx264 -pix_fmt yuv420p samples/tiny.mp4
# in .env: RATE_LIMIT_DEFAULT=100000 per minute, then: docker compose up -d --force-recreate api
LOADTEST_VIDEO=samples/tiny.mp4 locust -f loadtest/locustfile.py --headless \
  -u 50 -r 10 -t 3m --host http://127.0.0.1:8000 --csv results/api_u50
```

Between runs clear the backlog: `docker compose exec redis redis-cli flushall` and `docker compose restart worker`. Restore `RATE_LIMIT_DEFAULT` afterwards.

## Offline operation

Model weights are downloaded while the image is built, and `YOLO_OFFLINE=1` and `YOLO_AUTOINSTALL=false` stop Ultralytics from downloading anything at runtime. The worker loads the models once at startup.

**1. The service works with no network.** Build once with `docker compose up --build`, then `docker compose down`. Disconnect the network, run `docker compose up` (no `--build`), submit a video and confirm the job completes.

**2. The worker is isolated by design.** With the network connected:

```bash
docker compose exec worker python -c "import urllib.request; urllib.request.urlopen('https://example.com', timeout=5)"
docker compose exec api    python -c "import urllib.request; print(urllib.request.urlopen('https://example.com', timeout=5).status)"
```

The worker fails with `URLError: Temporary failure in name resolution`, and the API prints `200`.

Evidence: `docs/offline-job-finished.png` (a job finished with the network disconnected), `docs/worker-no-internet-1.png` and `docs/worker-no-internet-2.png`.

## Limitations

- **No Swagger page and no Pydantic schemas.** The service uses Flask without type annotations (see the design note). Validation is done by plain functions, and the API is documented in this README.
- **One user, from environment variables.** There is no user database, registration or role-based access. Tokens cannot be revoked before they expire.
- **No HTTPS and no reverse proxy.** Put Nginx or another proxy with TLS in front before exposing the service. A proxy also rejects oversized uploads earlier than Flask, which reads the body first.
- **Rate limits are keyed by token subject**, so all clients sharing one account share one limit.
- **Unbounded queue.** Overload is absorbed by the queue, not rejected (see the proposed improvement).
- **No automatic cleanup of job files.** `RESULT_TTL_SECONDS` expires job state in Redis, but files in the `job-data` volume stay until deleted.
- **Models are loaded at worker startup.** Weights deleted afterwards are not noticed until the worker restarts. If the weights are missing at startup, the worker logs a warning and jobs fail with `model_unavailable`.
- **`/ready` checks Redis and the API container's own weights**, not the worker.
- **A native crash in OpenCV or PyTorch would kill the worker process.** Docker restarts it, but the running job stays stuck until its timeout.
- **ID switches and class flicker.** In crowded or occluded scenes the tracker can give an object a new ID, which can cause a double count, and a class that flickers (car or truck) can shift the per-class totals.
- **CPU only.** Throughput is limited by the physical cores; a second worker on the same machine gives only a small gain.
- **Worker logs are not tied to a request ID**, and one counting line is supported per job. Zone counting, dwell time and heatmaps are not implemented.

## Troubleshooting

| Problem | Fix |
|---|---|
| API container exits with `AUTH_PASSWORD_HASH is not set` or `JWT_SECRET must be...` | Create `.env` from `.env.example` (see Quick start) |
| `localhost` hangs on Windows | Use `127.0.0.1` |
| In PowerShell `curl` fails | Use `curl.exe` |
| Login fails with `invalid_credentials_format` in PowerShell | Send form fields (`-d "username=...&password=..."`) instead of JSON, which PowerShell mangles |
| `401 invalid_token` | The token expired or was copied wrongly. Log in again |
| `429 too_many_requests` | Wait for the `Retry-After` seconds |
| Empty reply right after `docker compose up -d` | Gunicorn needs a few seconds. Retry after 10 seconds |
| `/ready` returns `503` | Run `docker compose logs api`. Redis may still be starting |
| Job stays `pending` | Check `docker compose ps` and `docker compose logs worker` |
| Job `failed` with `invalid_video` | The file is corrupt, truncated or longer than `MAX_VIDEO_SECONDS` |
| Counts are zero or look wrong | The line is not where objects cross. Test it with `scripts.run_local` |
| `in` and `out` are the wrong way round | Swap the two line points |
| Image export error `parent snapshot ... does not exist` | Restart Docker Desktop and run the build again |
| First build is very slow | Torch and the YOLO weights are large. Later builds reuse the cache |

## Technology

Python 3.11, Flask, gunicorn, Flask-Limiter, PyJWT, Redis, RQ, Ultralytics YOLOv8, ByteTrack, OpenCV, ffmpeg, Docker Compose, pytest, Locust.