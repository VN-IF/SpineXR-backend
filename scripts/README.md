# scripts/

Helper scripts for manual smoke-testing.  These are NOT part of the
production build and NOT run in CI.

---

## fake_ai.py — Simulate the AI inference service

A minimal FastAPI app that listens on `:8001` and pretends to be the Modal AI
service.  Lets you exercise the full inference flow (dispatch → callback) on a
laptop without real AWS or Modal credentials.

### One-time setup

1. Edit `.env`:
   ```
   SPINEXR_AI_URL=http://host.docker.internal:8001
   BACKEND_SERVICE_TOKEN=test-service-token
   BACKEND_CALLBACK_TOKEN=test-callback-token
   ```
2. Recreate backend so it picks up the new env:
   ```bash
   sudo docker compose up -d --force-recreate backend
   ```
3. Verify backend can reach the script's port:
   ```bash
   sudo docker compose exec backend python3 -c "
   import socket
   s = socket.socket(); s.settimeout(3)
   s.connect(('host.docker.internal', 8001)); print('OK')
   "
   ```
   If `FAIL` → make sure `docker-compose.yml` has
   `extra_hosts: ["host.docker.internal:host-gateway"]` under the `backend`
   service.

---

### Test cases

Each case follows the same pattern:

1. Start `fake_ai.py` with the right flag (in a terminal **outside** Docker).
2. Trigger a retry on an existing run via Swagger:
   `POST /v1/runs/{old_run_id}/retry`
3. Copy the `id` from the response — that's the **new** run created by retry.
4. Wait the expected delay (or timeout window).
5. Verify the run reached the expected terminal state (see below).

#### Verifying run status

Query the run by id (use the new id copied from the retry response):
```bash
sudo docker compose exec -T db psql -U spinexr -d spinexr -c \
  "SELECT status, error_message, completed_at
   FROM inference_runs WHERE id = '<run_id>';"
```

Example output — **success** run:
```
  status   | error_message |         completed_at
-----------+---------------+-------------------------------
 completed |               | 2026-05-06 07:50:21.123456+00
(1 row)
```

Example output — **fail-callback** run:
```
 status |                   error_message                    |         completed_at
--------+----------------------------------------------------+-------------------------------
 failed | AI inference failed: model returned invalid output | 2026-05-06 07:55:26.915519+00
(1 row)
```

Example output — **timeout** run:
```
 status |   error_message   |         completed_at
--------+-------------------+-------------------------------
 failed | Inference timeout | 2026-05-06 08:00:38.728461+00
(1 row)
```

Inspect the AI result payload (success case only):
```bash
sudo docker compose exec -T db psql -U spinexr -d spinexr -c \
  "SELECT result_json FROM inference_runs WHERE id = '<run_id>';"
```

---

#### Case 1 — Success callback

Verifies the happy path: dispatch → callback with results → run completes.

```bash
python3 scripts/fake_ai.py
```

After retry + ~6s, expect:
- `status = completed`
- `result_json` contains `model_version`, `inference_time_ms`, `image_width`, `image_height`, `detections` (array with `label`, `confidence`, `bbox`)
- `completed_at` is set

`fake_ai` log will show:
```
Job accepted   run_id=<new_run_id>
Waiting 5s then calling back (success)
Callback done  run_id=<new_run_id>  →  HTTP 200
```

---

#### Case 2 — Fail callback

Verifies the AI service can report a failure and the backend records it.

```bash
python3 scripts/fake_ai.py --fail-callback
```

⚠️ Set `AI_INFERENCE_TIMEOUT_SECONDS=30` in `.env` first (and recreate
backend).  If timeout < 5s the timeout watcher fires before the fail
callback arrives, and the BE-09 state guard prevents the callback from
overwriting the terminal state — so you'd see `error_message =
"Inference timeout"` instead of the AI's failure message.  Correct
behaviour, wrong test setup.

After retry + ~6s, expect:
- `status = failed`
- `error_message = "AI inference failed: model returned invalid output"`
- `completed_at` is set

---

#### Case 3 — No callback (timeout watcher)

Verifies the backend's timeout watcher marks runs as failed when the AI
service never responds.

1. Set short timeout in `.env`:
   ```
   AI_INFERENCE_TIMEOUT_SECONDS=5
   ```
   Recreate backend.
2. Run:
   ```bash
   python3 scripts/fake_ai.py --no-callback
   ```
3. Retry on Swagger.  After ~6s, expect:
   - `status = failed`
   - `error_message = "Inference timeout"`
   - `completed_at` is set ~5s after `created_at`

`fake_ai` log will show only the dispatch ack — no callback line.

---

### Cleanup after testing

Restore production-like defaults in `.env`:
```
AI_INFERENCE_TIMEOUT_SECONDS=90
```
(`SPINEXR_AI_URL` / `BACKEND_SERVICE_TOKEN` / `BACKEND_CALLBACK_TOKEN` only matter
when deploying for real; leaving them as `host.docker.internal:8001` is fine
for local dev as long as
`fake_ai.py` is running.)

Recreate backend one last time:
```bash
sudo docker compose up -d --force-recreate backend
```

Stop `fake_ai.py` with Ctrl+C.

---

### Other flags

```bash
python3 scripts/fake_ai.py --delay 10   # change callback delay (default 5s)
```
