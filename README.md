# Video Counting Service

A containerized REST API that detects people and vehicles in a video, tracks each object with a unique ID, and counts the objects that cross a user-defined line, per class and direction. It is secured with JWT, rate limited, documented with Swagger, writes structured JSON logs, and processes videos in a background worker. It runs fully offline after the image is built and starts with one command: `docker compose up`.

It builds on the detection, tracking and counting work from the earlier task-sheet project: [object-detection-tracking-counting](https://github.com/Yazan-Ashour/object-detection-tracking-counting).

## Contents

1. [Task sheet coverage](#task-sheet-coverage)
2. [Architecture](#architecture)
3. [Quick start](#quick-start)
4. [Authentication](#authentication)
5. [API](#api)
6. [Setting the counting line](#setting-the-counting-line)
7. [Configuration](#configuration)
8. [Observability](#observability)
9. [Overload protection and cleanup](#overload-protection-and-cleanup)
10. [Testing](#testing)
11. [Load test](#load-test)
12. [Offline operation](#offline-operation)
13. [Limitations](#limitations)
14. [Troubleshooting](#troubleshooting)

## Task sheet coverage

| Requirement | Where |
|---|---|
| Layers (api, services, schemas, core), settings from environment, models loaded once | [Architecture](#architecture), [Configuration](#configuration) |
| Versioned REST API, validation, status codes 400/401/404/413/422/500, complete Swagger docs | [API](#api) |
| JWT, hashed password, protected endpoints, rate limiting | [Authentication](#authentication) |
| Background jobs, status tracking, failures isolated to the job | [API](#api), [Testing](#testing) |
| JSON logs, `/health`, `/ready`, no secrets in logs | [Observability](#observability) |
| Slim image, non-root user, offline after build, one command | [Quick start](#quick-start), [Offline operation](#offline-operation) |
| Unit and API tests, load test at 10 and 50 users, bottleneck, improvement with before and after numbers | [Testing](#testing), [Load test](#load-test) |
| Not done | Roles, HTTPS, metrics, CI, streamed progress: see [Limitations](#limitations) |

## Architecture

```
                    Bearer JWT
  client ----HTTP----> api (Flask + gunicorn) ----enqueue----> redis <----consume---- worker
                          |  rate limiting (redis)                |                    |
                          |  JSON logs, Swagger at /docs          |           YOLOv8 + ByteTrack
                          |  queue limit                          |           models loaded once
                          |                                       |           job file cleanup
                          +----------- shared volume /data -------+-------------------+
```

| Service | Role | Networks |
|---|---|---|
| `api` | Authenticates, validates, applies the queue limit, saves the upload, enqueues the job, serves status, results and the docs | `frontend`, `backend` |
| `worker` | Loads the models at startup, runs detection, tracking, counting and encoding, deletes expired job files | `backend` only (no internet) |
| `redis` | Job queue, job state, rate limit counters and the record of which models each worker loaded | `backend` only (no internet) |

The `backend` network is `internal: true`, so the worker and Redis cannot reach the internet. Only the API publishes a port (8000).

### Code layout

```
app/
├── main.py            application factory, token enforcement
├── worker.py          queue worker: preloads models, starts job cleanup
├── api/               routes, auth, health probes, docs, error handlers, request logging, openapi.yaml
├── schemas/           request validation and response shaping
├── services/          job queue, storage, cleanup, detection/tracking pipeline, line counting, background task
└── core/              settings, security (JWT, hashing), rate limiting, logging, errors
tests/                 unit and API tests (pytest)
scripts/               weights download, password hashing, local run, failure tests
loadtest/              Locust test
docs/                  screenshots and load test results
```

### Design note: Flask instead of FastAPI

The suggested stack is FastAPI with Pydantic. This project uses Flask because the code follows a no-type-annotation rule, and FastAPI and Pydantic depend on annotations to parse requests. The substitutions are:

| Suggested | Used here |
|---|---|
| Pydantic schemas | Plain validation functions in `app/schemas/` |
| pydantic-settings | The `Settings` class in `app/core/config.py` |
| Generated Swagger | A hand-written OpenAPI 3 document served with Swagger UI. A test fails if a route is added without documenting it |

## Quick start

Requirements: Docker with Docker Compose v2, about 8 GB of RAM available to Docker, and about 6 GB of disk space. Internet access is needed for the first build only.

```bash
git clone https://github.com/Yazan-Ashour/video-counting-service.git
cd video-counting-service
docker compose up --build
```

The first build takes 5 to 15 minutes. When the logs show gunicorn listening and the worker waiting for jobs, check the service:

```bash
curl http://127.0.0.1:8000/ready
```

Expected: `{"models":["yolov8n","yolov8s"],"status":"ready","workers":1}`. Then open the interactive docs at **http://127.0.0.1:8000/docs/**.

After the first build, `docker compose up` starts the service with no internet.

The service starts with the demo credentials from `.env.example`: user `admin`, password `demo-password-123`. **These are public and for local testing only.** To use your own, create a `.env` file (see [Authentication](#authentication)); its values override the defaults.

> **Windows:** use `127.0.0.1`, not `localhost`, which can hang on Docker Desktop because of IPv6 forwarding. In PowerShell use `curl.exe`.

Stop with `docker compose down`. Add `-v` to also delete stored jobs and Redis data.

## Authentication

Every `/api/v1` endpoint except `/api/v1/auth/token` requires a bearer token. `/health`, `/ready`, `/docs/` and `/openapi.yaml` are public.

The user comes from environment variables. The password is stored only as a salted scrypt hash (Werkzeug), and tokens are HS256 JWTs with an expiry. Wrong credentials, a missing token, an invalid token and an expired token all return `401` with different codes.

Set your own credentials:

```bash
docker compose run --rm --no-deps api python -m scripts.hash_password
```

The script asks for a password and prints two lines. Put them in a new `.env` file, keeping the single quotes around the hash, because Compose treats `$` as a variable otherwise:

```
AUTH_PASSWORD_HASH='scrypt:32768:8:1$...'
JWT_SECRET=<64 random hex characters>
```

Then restart: `docker compose up -d --force-recreate`. `.env` is excluded from git and from the image.

In the Swagger page, get a token from `POST /api/v1/auth/token`, press **Authorize** and paste it without the `Bearer` prefix.

## API

Interactive documentation: **http://127.0.0.1:8000/docs/** (raw document: `/openapi.yaml`). Both work offline, because the Swagger UI files are bundled in the image.

All paths are under `/api/v1` except the probes. Errors always have the form `{"error": {"code": "...", "message": "..."}}`.

| Method | Path | Auth | Description | Success |
|---|---|---|---|---|
| `GET` | `/health` | no | Liveness | `200` |
| `GET` | `/ready` | no | Readiness: Redis reachable, a worker alive, every model loaded | `200` / `503` |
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

In bash the same commands work with `curl`: copy the token from the login response into `TOKEN=...` and use `-H "Authorization: Bearer $TOKEN"`.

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
| 404 | `artifact_expired` | The result file no longer exists (for example after cleanup) |
| 404 | `not_found` | Unknown route |
| 409 | `job_not_finished` | Result requested before the job completed |
| 413 | `request_entity_too_large` | Upload exceeds `MAX_UPLOAD_MB` |
| 422 | `invalid_line` | Line is not four numbers in 0 to 1, or its points are identical |
| 422 | `invalid_model` | Model not in `ALLOWED_MODELS` |
| 422 | `invalid_confidence` | Not a number between 0 and 1 |
| 422 | `invalid_credentials_format` | Login without username and password |
| 429 | `too_many_requests` | Rate limit exceeded (`Retry-After` header is set) |
| 500 | `internal_error` | Unexpected server error |
| 503 | `queue_full` | The queue already holds `MAX_QUEUE_DEPTH` waiting jobs (`Retry-After` header is set) |
| 503 | `queue_unavailable` | Redis is unreachable |
| 503 | `worker_unavailable` | `/ready`: no worker is running |
| 503 | `models_not_loaded` | `/ready`: a worker has not loaded every allowed model |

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

Values come from environment variables, read once in `app/core/config.py`. Compose loads `.env.example` first and then `.env`, so **put your own values in `.env`**; `.env` overrides the defaults. Variables you do not set use the default below.

| Variable | Default | Description |
|---|---|---|
| `AUTH_USERNAME` | `admin` | The API user |
| `AUTH_PASSWORD_HASH` | demo hash in `.env.example` | scrypt hash of the password. Required |
| `JWT_SECRET` | demo value in `.env.example` | Signing key, at least 32 characters. Required |
| `JWT_ALGORITHM` | `HS256` | Token signing algorithm |
| `JWT_EXPIRE_MINUTES` | `60` | Token lifetime |
| `RATE_LIMIT_DEFAULT` | `300 per minute` | Limit per user (per IP before login) |
| `RATE_LIMIT_LOGIN` | `10 per minute` | Limit on `/auth/token` |
| `RATE_LIMIT_STORAGE_URI` | `REDIS_URL` | Where limit counters are kept |
| `REDIS_URL` | `redis://redis:6379/0` | Queue and state backend |
| `DATA_DIR` | `/data` | Uploaded videos and results |
| `MODELS_DIR` | `/models` | YOLO weights |
| `QUEUE_NAME` | `video` | Job queue name |
| `MAX_QUEUE_DEPTH` | `50` | Waiting jobs allowed before `503 queue_full`. `0` disables the limit |
| `QUEUE_RETRY_AFTER_SECONDS` | `30` | `Retry-After` value sent with `queue_full` |
| `JOB_FILES_TTL_SECONDS` | `86400` | Job folders older than this are deleted |
| `CLEANUP_INTERVAL_SECONDS` | `3600` | How often the worker runs the cleanup |
| `ALLOWED_MODELS` | `yolov8n,yolov8s` | Models clients may request |
| `DEFAULT_MODEL` | `yolov8n` | Model when none is given |
| `DEFAULT_CONFIDENCE` | `0.35` | Confidence when none is given |
| `DEFAULT_LINE` | `0,0.5,1,0.5` | Line when none is given |
| `TARGET_CLASSES` | `0:person,1:bicycle,2:car,3:motorcycle,5:bus,7:truck` | Detected COCO classes as `id:label` pairs |
| `ALLOWED_EXTENSIONS` | `.mp4,.avi,.mov,.mkv` | Accepted file types |
| `MAX_UPLOAD_MB` | `200` | Maximum upload size |
| `MAX_VIDEO_SECONDS` | `300` | Maximum video duration |
| `JOB_TIMEOUT_SECONDS` | `1800` | A job is stopped after this time |
| `RESULT_TTL_SECONDS` | `86400` | How long Redis keeps job state |
| `FFMPEG_TIMEOUT_SECONDS` | `600` | Time limit for encoding the annotated video |
| `TRACKER_CONFIG` | `app/services/tracker.yaml` | ByteTrack settings file |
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
- Headers, bodies, tokens and passwords are never logged. After a wrong-password login and a successful login, a search of the API logs found no password, token or `eyJ` string.
- `GET /health` is liveness. `GET /ready` checks that Redis answers, that at least one worker is alive, and that every allowed model has been loaded by a worker. Workers record their loaded models in Redis at startup and remove the record when they stop. With the worker stopped, `/ready` returns `503 worker_unavailable` while `/health` stays `ok`.

View logs with `docker compose logs api` and `docker compose logs worker`.

## Overload protection and cleanup

**Queue limit.** Once `MAX_QUEUE_DEPTH` jobs are waiting, `POST /api/v1/jobs` answers `503` with code `queue_full` and a `Retry-After` header, before the upload is parsed or saved. Clients should retry after that many seconds. Running jobs are not counted, only waiting ones.

```
HTTP/1.1 503 SERVICE UNAVAILABLE
Retry-After: 30
{"error":{"code":"queue_full","message":"The job queue is full (2 waiting jobs). Retry later"}}
```

**Cleanup.** Every `CLEANUP_INTERVAL_SECONDS`, each worker deletes job folders older than `JOB_FILES_TTL_SECONDS` (by modification time). A deleted job's files return `404 artifact_expired`. Checked in the container with a folder dated three days ago: the cleanup removed it and left newer folders alone.

Measured effect of the queue limit, in [Load test](#load-test).

## Testing

Unit and API tests use pytest and Flask's test client. The queue is replaced by fakes, so no Redis, Docker or model is needed.

```bash
pip install Flask Flask-Limiter PyJWT redis rq flask-swagger-ui PyYAML pytest
python -m pytest -v
```

Result: **102 passed in about 5 s**. They cover:

- Line-crossing logic: direction, jitter, once-only counting, crossings outside the segment
- Request validation, configuration parsing and cleanup of expired job folders
- Password hashing, JWT creation, tampering, expiry and bearer parsing
- Login, `401` and `429` cases, invalid input, status mapping, `404`, `409`, `413` and the queue-full `503`
- The health probes including no worker and models not loaded
- The OpenAPI document: valid, served, and every route documented

An end-to-end script runs against the running service:

```bash
pip install requests
python scripts/failure_tests.py --video samples/short.mp4
```

It sends 12 bad inputs (two with a bad token, ten invalid requests or files), checks `/health` after each, and then submits a valid job to prove the worker survived. Result: **13 of 13 passed**.

| Case | Result |
|---|---|
| No token, invalid token | `401` `missing_token`, `invalid_token` |
| Missing file, empty file, wrong extension | `400` `missing_file`, `empty_file`, `unsupported_format` |
| Bad line, identical line points, unknown model, bad confidence | `422` `invalid_line`, `invalid_model`, `invalid_confidence` |
| Text or random bytes renamed to `.mp4`, truncated video | Job `failed`: `invalid_video` |
| Valid job after all failures | Job `completed` |

Checked by hand:

- An oversized upload (`MAX_UPLOAD_MB=1`) gives `413`.
- A 20 s video with `MAX_VIDEO_SECONDS=10` fails its job with `invalid_video`.
- Model weights missing when the worker starts fail the job with `model_unavailable`. Weights deleted later are served from memory until the worker restarts.
- Eleven wrong logins in one minute give `429`.
- With the worker stopped, `/ready` gives `503 worker_unavailable`.
- With the queue limit set to 2 and the worker stopped, the third submission gives `503 queue_full` with `Retry-After: 30`.

After every case `/health` stayed `ok`. Screenshots: `docs/failure-tests.png`, `docs/413-response.png`.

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

Each scenario ran 3 minutes. The default rate limit was raised to 100000 per minute for the test, because all users share one token. Normal operation uses `300 per minute`. The queue limit was disabled in this first test.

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

Raw Locust results and the docker stats output: `docs/loadtest-api/`.

### Bottleneck

The bottleneck is the **worker**. The API stays below 40 ms at p95 at both load levels while using at most one third of a core, but the worker runs at 500% to 740% CPU doing YOLO inference. Jobs are accepted much faster than one worker can process them (about 3 to 4 s per 1-second clip), so they wait in the queue. With no limit the queue and the uploaded files grow without bound (next section).

### Improvement: queue limit, before and after

The improvement is the admission control described in [Overload protection and cleanup](#overload-protection-and-cleanup). The same 50-user test ran twice for 3 minutes on the same machine: once with `MAX_QUEUE_DEPTH=0` (no limit) and once with `MAX_QUEUE_DEPTH=20`.

| Measured at the end of the run | Before (no limit) | After (limit 20) |
|---|---|---|
| Job submissions | 540 accepted | about 58 accepted, 409 rejected with `queue_full` |
| Jobs waiting in the queue | **498** | **20** |
| Job folders in `/data/jobs` | **541** | **59** |
| Disk used by `/data/jobs` | **281 MB** | **39 MB** |
| Requests/s, all endpoints | 47.2 | 44.7 |
| Aggregated p50 / p95 (ms) | 8 / 19 | 8 / 520 |

With the limit, the queue stopped at its configured size instead of growing to 498, and disk use dropped from 281 MB to 39 MB. The overload became an explicit `503` that clients can act on, instead of an unbounded wait.

Notes on reading the table:

- Locust counted the 409 rejections as failures, because the test script at that time treated every non-`202` as one. The API log confirms 409 `503` responses, matching the failure count, so they are the `queue_full` rejections and not errors. The script now counts them separately and prints the accepted and rejected totals.
- **Observed but not explained:** in the limited run the p95 latency of every endpoint rose to about 500 ms, while p50 and p90 were unchanged. The unlimited run showed no such tail. The tail starts at the share of requests that were rejected (409 of 8,004, about 5%). A possible cause is connection handling after a rejected upload, but this was not tested.
- The queue check and the enqueue are separate steps, so a burst of simultaneous submissions can briefly exceed the limit by a few jobs.
- Raw results: `docs/loadtest-queue/`.

### Video throughput and the second worker

Measured earlier, before authentication and model preloading were added, with a 10 s clip (1920x1080, 59.94 fps, 602 frames) and users who upload a video and wait for the result. One job on an idle service took 35.25 s at 17.08 FPS. After model preloading, the same clip takes about 33 to 35 s.

| Users | Workers | POST p50 / p95 (ms) | GET status p50 / p95 (ms) | Turnaround p50 / p95 (s) | Jobs finished | Failures |
|---|---|---|---|---|---|---|
| 1 | 1 | 56 / 80 | 5 / 12 | 34 / 40 | 4 in 3 min | 0 |
| 2 | 1 | 80 / 98 | 5 / 10 | 71 / 73 | 6 in 4 min | 0 |
| 4 | 1 | 68 / 100 | 5 / 9 | 131 / 131 | 8 in 5 min | 0 |
| 4 | 2 | 110 / 190 | 7 / 17 | 117 / 119 | 10 in 5 min | 0 |

Turnaround grows by about 35 s per queued job, so throughput stays near 1.6 jobs/min however many users submit. A second worker raised throughput from 1.6 to 2.0 jobs/min (about 25%) and lowered turnaround at 4 users from 131 s to 117 s (about 11%). The gain is small because one worker already uses 6 to 11 of the 16 logical CPUs and the machine has only 8 physical cores. With only 4 to 10 finished jobs per run, p95 turnaround is effectively the maximum.

Raw results: `docs/loadtest/`. Screenshots: `docs/docker-stats-1-worker.png` and `docs/docker-stats-2-workers.png`.

That first load test also found 2 failures in 98 requests (`RemoteDisconnected`): gunicorn closed idle keep-alive connections after 2 s while the client polled every 2 s. Setting `--keep-alive 75` fixed it, and all later runs had 0 failures.

### Other ways to raise capacity (not measured)

| Idea | Expected effect |
|---|---|
| Lower the inference size (`imgsz=480`) | Less compute per frame |
| Process every 2nd frame | About half the compute, some loss of tracking accuracy |
| Export the model to ONNX or OpenVINO | Faster CPU inference |
| Limit CPUs per worker (`cpus:` in compose) | Predictable scaling with several workers |
| GPU workers | Large speedup |

### Reproduce

```bash
pip install locust==2.47.0
ffmpeg -i samples/short.mp4 -t 1 -an -c:v libx264 -pix_fmt yuv420p samples/tiny.mp4
# in .env: RATE_LIMIT_DEFAULT=100000 per minute and MAX_QUEUE_DEPTH=0 (or 20), then:
docker compose up -d --force-recreate api worker
LOADTEST_VIDEO=samples/tiny.mp4 locust -f loadtest/locustfile.py --headless \
  -u 50 -r 10 -t 3m --host http://127.0.0.1:8000 --csv results/api_u50
```

Between runs clear the backlog with `docker compose exec redis redis-cli flushall` and `docker compose exec worker sh -c "rm -rf /data/jobs/*"`, then restart the worker. Restore `RATE_LIMIT_DEFAULT` and `MAX_QUEUE_DEPTH` afterwards.

## Offline operation

Model weights are downloaded while the image is built, and `YOLO_OFFLINE=1` and `YOLO_AUTOINSTALL=false` stop Ultralytics from downloading anything at runtime. The worker loads the models once at startup. The Swagger UI files are bundled in the image, so the docs page works offline too.

**1. The service works with no network.** Build once with `docker compose up --build`, then `docker compose down`. Disconnect the network, run `docker compose up` (no `--build`), submit a video and confirm the job completes.

**2. The worker is isolated by design.** With the network connected:

```bash
docker compose exec worker python -c "import urllib.request; urllib.request.urlopen('https://example.com', timeout=5)"
docker compose exec api    python -c "import urllib.request; print(urllib.request.urlopen('https://example.com', timeout=5).status)"
```

The worker fails with `URLError: Temporary failure in name resolution`, and the API prints `200`.

Evidence: `docs/offline-job-finished.png` (a job finished with the network disconnected), `docs/worker-no-internet-1.png` and `docs/worker-no-internet-2.png`.

## Limitations

- **No Pydantic schemas.** The service uses Flask without type annotations (see the design note). Validation is done by plain functions, and the Swagger document is written by hand and checked by a test.
- **One user, no roles, no job ownership.** The user comes from environment variables. Any valid token can read any job if it knows the job ID, and tokens cannot be revoked before they expire.
- **The default credentials are public demo values.** Set your own in `.env` before any real use.
- **No HTTPS and no reverse proxy.** Put Nginx or another proxy with TLS in front before exposing the service. A proxy would also reject oversized uploads earlier than Flask does.
- **Rate limits are keyed by token subject**, so all clients sharing one account share one limit.
- **The queue limit is approximate.** The depth check and the enqueue are separate steps, so a burst can exceed it by a few jobs. Running jobs are not counted.
- **Unexplained latency tail under rejection.** In the load run with the queue limit active, p95 rose to about 500 ms for all endpoints (see the load test notes). The cause was not investigated.
- **Cleanup is time-based.** It deletes job folders by age, not by whether the result was downloaded.
- **Models are loaded at worker startup.** Weights deleted afterwards are not noticed until the worker restarts. If weights are missing at startup, the worker logs a warning, `/ready` reports `models_not_loaded`, and jobs fail with `model_unavailable`.
- **A native crash in OpenCV or PyTorch would kill the worker process.** Docker restarts it, but the running job stays stuck until its timeout.
- **ID switches and class flicker.** In crowded or occluded scenes the tracker can give an object a new ID, which can cause a double count, and a class that flickers (car or truck) can shift the per-class totals.
- **CPU only.** Throughput is limited by the physical cores; a second worker on the same machine gives only a small gain.
- **The video throughput table is older.** It was measured before authentication and model preloading, so absolute numbers differ slightly today.
- **Worker logs are not tied to a request ID**, and one counting line is supported per job. Zone counting, dwell time and heatmaps are not implemented.
- **Not implemented:** role-based access, HTTPS, Prometheus metrics, CI and streamed progress.

## Troubleshooting

| Problem | Fix |
|---|---|
| `localhost` hangs on Windows | Use `127.0.0.1` |
| In PowerShell `curl` fails | Use `curl.exe` |
| Login fails with `invalid_credentials_format` in PowerShell | Send form fields (`-d "username=...&password=..."`) instead of JSON, which PowerShell mangles |
| `401 invalid_token` | The token expired or was copied wrongly. Log in again |
| `429 too_many_requests` | Wait for the `Retry-After` seconds |
| `503 queue_full` | The worker is behind. Retry after `Retry-After` seconds, add workers, or raise `MAX_QUEUE_DEPTH` |
| Empty reply right after `docker compose up -d` | Gunicorn needs a few seconds. Retry after 10 seconds |
| `/ready` returns `503` | Run `docker compose logs api worker`. The worker may still be loading the models, or Redis is starting |
| The api container shows `unhealthy` for the first seconds | Its healthcheck calls `/ready`, which waits for the worker to load the models. It recovers on its own |
| API container exits with `AUTH_PASSWORD_HASH is not set` or `JWT_SECRET must be...` | `.env.example` was deleted, or `.env` sets an empty value |
| Job stays `pending` | Check `docker compose ps` and `docker compose logs worker` |
| Job `failed` with `invalid_video` | The file is corrupt, truncated or longer than `MAX_VIDEO_SECONDS` |
| Counts are zero or look wrong | The line is not where objects cross. Test it with `scripts.run_local` |
| `in` and `out` are the wrong way round | Swap the two line points |
| Image export error `parent snapshot ... does not exist` | Restart Docker Desktop and run the build again |
| First build is very slow | Torch and the YOLO weights are large. Later builds reuse the cache |

## Technology

Python 3.11, Flask, gunicorn, Flask-Limiter, PyJWT, Redis, RQ, Ultralytics YOLOv8, ByteTrack, OpenCV, ffmpeg, Swagger UI, Docker Compose, pytest, Locust.