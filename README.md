# QueueStorm Ticket Classifier

Small FastAPI service that classifies one customer support ticket and returns structured JSON. It runs without secrets in deterministic rules-only mode. If `LLM_API_KEY` is set, the service attempts LLM classification first and falls back to rules on any provider error, timeout, invalid output, or missing key.

`agent_summary` is always generated from local templates. The LLM is never used to write customer-facing summaries.

## Endpoints

- `GET /health` returns `{"status":"ok"}` and does not call external services.
- `POST /sort-ticket` accepts one ticket and returns classification JSON.

Request:

```json
{
  "ticket_id": "T-001",
  "channel": "app",
  "locale": "en",
  "message": "I sent 3000 to wrong number"
}
```

Response:

```json
{
  "ticket_id": "T-001",
  "case_type": "wrong_transfer",
  "severity": "high",
  "department": "dispute_resolution",
  "agent_summary": "Customer reports sending 3000 to the wrong recipient and requests recovery.",
  "human_review_required": false,
  "confidence": 0.85
}
```

## Run Locally

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

No environment variables are required. With no `LLM_API_KEY`, the service runs in rules-only mode.

## Test

```bash
.venv/bin/python -m pytest -q
```

The suite is designed to pass without `LLM_API_KEY`.

## Configuration

| Variable | Required | Default | Purpose |
|---|---:|---|---|
| `LLM_API_KEY` | no | unset | Enables optional LLM-first classification when present. |
| `LLM_MODEL` | no | `gpt-4o-mini` | Model used by the OpenAI-compatible provider path. |
| `PORT` | no | `8000` | Port used by the Docker command. |

## Curl Examples

```bash
curl http://127.0.0.1:8000/health
```

```bash
curl -X POST http://127.0.0.1:8000/sort-ticket \
  -H 'Content-Type: application/json' \
  -d '{"ticket_id":"T-001","channel":"app","locale":"en","message":"Someone called asking my OTP, is that bKash?"}'
```

## Docker

```bash
docker build -t queuestorm-classifier .
docker run --rm -p 8000:8000 queuestorm-classifier
```

To enable the optional LLM path:

```bash
docker run --rm -p 8000:8000 \
  -e LLM_API_KEY="$LLM_API_KEY" \
  -e LLM_MODEL="${LLM_MODEL:-gpt-4o-mini}" \
  queuestorm-classifier
```

## Deployment Runbook

The image and app work on any host that can run a Python web service. Keyless deploy is valid and uses rules-only mode.

### Render

1. Create a new Web Service from this repository.
2. Runtime: Docker.
3. Leave `LLM_API_KEY` unset for rules-only mode, or add it as an environment variable.
4. Render provides `PORT`; the Docker command uses it automatically.
5. Deploy and test `https://<service>.onrender.com/health`.

### Railway

1. Create a new project and deploy from the repository.
2. Select Dockerfile deployment.
3. Leave `LLM_API_KEY` unset for rules-only mode, or set it in Variables.
4. Railway provides `PORT`.
5. Test `/health` and `/sort-ticket` on the generated HTTPS URL.

### Fly.io

```bash
fly launch --dockerfile Dockerfile --name queuestorm-classifier
fly secrets set LLM_API_KEY="$LLM_API_KEY"   # optional
fly deploy
fly open
```

If no secret is set, the app still runs and classifies via deterministic rules.

## Safety Notes

- The LLM path returns only `case_type`, `severity`, and `confidence`.
- `department` is a local lookup from `case_type` and `severity`.
- `human_review_required` is local policy.
- `agent_summary` is a local template and has a post-generation safety check for imperatives requesting OTP, PIN, password, CVV, or full card number.
