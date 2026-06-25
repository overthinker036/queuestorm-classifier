# QueueStorm Ticket Classifier Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a keyless FastAPI service that classifies support tickets with deterministic fallback rules, optional env-gated LLM classification, safe template summaries, and deployable Docker packaging.

**Architecture:** The API layer validates requests and delegates classification to a decomposed classifier module. The classifier first attempts the optional LLM provider only when `LLM_API_KEY` is configured, then always falls back to ordered deterministic rules on error, timeout, invalid output, or missing key. Department lookup, human-review flags, confidence clamping, and agent summaries are pure local logic.

**Tech Stack:** Python 3.11, FastAPI, Uvicorn, Pydantic, pytest, httpx/TestClient, Docker.

---

### Task 1: Test the Classifier Contract

**Files:**
- Create: `tests/test_classifier.py`
- Create: `tests/conftest.py`
- Later modify: `app/classifier.py`

- [ ] **Step 1: Write failing tests for public samples, paraphrases, code-mixed inputs, priority, department lookup, confidence, and safety.**

The tests should call `rules_classify`, `build_response`, and `forbidden_secret_request_found`. Expected initial failure: `ModuleNotFoundError: No module named 'app'`.

- [ ] **Step 2: Run the classifier tests.**

Run: `pytest tests/test_classifier.py -q`
Expected: fail because the app package does not exist.

- [ ] **Step 3: Implement `app/classifier.py`.**

Define:
- `CASE_TYPES`, `SEVERITIES`, `DEPARTMENTS`
- `rules_classify(message: str) -> Classification`
- `department_for(case_type: str, severity: str) -> str`
- `human_review_required(case_type: str, severity: str) -> bool`
- `make_agent_summary(case_type: str, message: str) -> str`
- `build_response(ticket_id: str, message: str, classification: Classification) -> dict`
- `forbidden_secret_request_found(summary: str) -> bool`

- [ ] **Step 4: Run `pytest tests/test_classifier.py -q`.**

Expected: all classifier tests pass.

### Task 2: Test the HTTP API and Fallback Behavior

**Files:**
- Create: `tests/test_api.py`
- Later modify: `app/main.py`
- Later modify: `app/llm.py`

- [ ] **Step 1: Write failing API tests.**

Tests should cover:
- `GET /health` returns `{"status": "ok"}` and does not use the LLM.
- Missing or blank `ticket_id` and `message` return 422.
- `POST /sort-ticket` echoes `ticket_id` and returns correct schema.
- LLM errors degrade to rules output instead of a 500.

- [ ] **Step 2: Run the API tests.**

Run: `pytest tests/test_api.py -q`
Expected: fail because API modules do not exist.

- [ ] **Step 3: Implement `app/main.py` and `app/llm.py`.**

`app/main.py` should expose `/health` and `/sort-ticket`. `app/llm.py` should keep LLM use env-gated, deterministic, timeout bounded, output-validated, and safe to skip without dependencies or secrets.

- [ ] **Step 4: Run the full test suite.**

Run: `pytest -q`
Expected: all tests pass in rules-only mode.

### Task 3: Packaging and Runbook

**Files:**
- Create: `requirements.txt`
- Create: `Dockerfile`
- Create: `README.md`

- [ ] **Step 1: Add runtime and test dependencies to `requirements.txt`.**

Include FastAPI, Uvicorn, pytest, httpx, and OpenAI as an optional provider dependency.

- [ ] **Step 2: Add a Python 3.11 Dockerfile.**

The image should install requirements, copy the app, expose `8000`, and run Uvicorn on `${PORT:-8000}`.

- [ ] **Step 3: Write `README.md`.**

Document local run, tests, env vars (`LLM_API_KEY`, `LLM_MODEL`), rules-only mode, Docker, deployment options, and curl examples for both endpoints.

- [ ] **Step 4: Verify.**

Run:
- `pytest -q`
- `python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000`
- `curl http://127.0.0.1:8000/health`
- `curl -X POST http://127.0.0.1:8000/sort-ticket ...`

Expected: tests pass and both endpoints return valid JSON without any env vars.
