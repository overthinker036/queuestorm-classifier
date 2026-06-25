# Codex Build Spec — QueueStorm Warmup Ticket Classifier (v2, hybrid)

Build a small HTTP web service that classifies one customer support ticket and returns structured JSON. Architecture is **hybrid, decomposed, defense-in-depth**: an env-gated LLM is the primary classifier, deterministic rules are the guaranteed fallback, and `agent_summary` is template-generated (never LLM). No GPU. Must deploy to a public HTTPS URL and must still run with NO API key (rules-only mode).

## Why this design (decided from first principles + literature)
- Only 5 labeled samples exist → supervised ML/fine-tuning is impossible (1 example/class). Real choice is keyword-rules vs zero/few-shot LLM.
- Hidden test set + code-mixed Bangla/English → keyword rules have poor recall; LLM few-shot generalizes better. Rules stay as a reliability floor.
- `agent_summary` is a hard auto-fail safety gate → use templates (P(unsafe)=0), never free LLM text.
- `department` is fully determined by (case_type, severity) → lookup, not a model.
- Round goal is deployment reliability ("no team eliminated") → keyless deploy must work; LLM is enhancement only.

## Stack
- Python 3.11 + FastAPI + Uvicorn
- `app/main.py` (API), `app/classifier.py` (rules engine + department/severity maps + safe summary templates), `app/llm.py` (optional LLM provider, env-gated)
- `requirements.txt`, `Dockerfile`, `README.md` (runbook), `tests/`
- No secrets in repo. All config via env vars.

## Endpoints

### GET /health
Return `200` `{"status": "ok"}`. < 10s. No external dependency (must not call the LLM).

### POST /sort-ticket
Accept JSON, return classification JSON. < 30s.

## Request schema
```json
{ "ticket_id": "T-001", "channel": "app", "locale": "en", "message": "free text" }
```
| Field | Type | Required | Notes |
|---|---|---|---|
| ticket_id | string | yes | echo back unchanged |
| channel | string | no | app, sms, call_center, merchant_portal |
| locale | string | no | bn, en, mixed |
| message | string | yes | free-text complaint |

Validation: missing/empty `ticket_id` or `message` → `422`.

## Response schema
```json
{
  "ticket_id": "T-001",
  "case_type": "wrong_transfer",
  "severity": "high",
  "department": "dispute_resolution",
  "agent_summary": "Customer reports sending 5000 BDT to a wrong number and requests recovery.",
  "human_review_required": true,
  "confidence": 0.85
}
```
| Field | Type | Rule |
|---|---|---|
| ticket_id | string | == request ticket_id |
| case_type | enum | see Enums |
| severity | enum | low \| medium \| high \| critical (ordinal) |
| department | enum | derived lookup, see below |
| agent_summary | string | template, 1–2 neutral sentences, SAFETY rule |
| human_review_required | bool | true if severity==critical OR case_type==phishing_or_social_engineering |
| confidence | number | float in [0,1], monotonic with evidence strength (not constant) |

## Enums
**case_type**: wrong_transfer, payment_failed, refund_request, phishing_or_social_engineering, other
**department** (derive — pure lookup, point-mass):
| department | when |
|---|---|
| fraud_risk | case_type == phishing_or_social_engineering |
| payments_ops | case_type == payment_failed |
| dispute_resolution | case_type == wrong_transfer, OR refund_request with severity >= medium (contested) |
| customer_support | case_type == other, OR low-severity refund_request |

## Classification pipeline (per /sort-ticket)
```
1. validate → 422 on bad input
2. case_type, severity, confidence =
     if LLM enabled (env key present): llm_classify(message, locale)   # primary
     else or on ANY llm error/timeout(>8s): rules_classify(message)    # fallback
3. department = lookup(case_type, severity)
4. agent_summary = TEMPLATE[case_type](message)        # never LLM
5. human_review_required = (severity=="critical") or (case_type=="phishing_or_social_engineering")
6. return response
```
LLM call wrapped in try/except + timeout; never let an LLM failure 500 the endpoint — always degrade to rules.

### llm_classify (app/llm.py, env-gated)
- Enabled only if `LLM_API_KEY` (and optional `LLM_MODEL`, default a small fast model) are set.
- temperature=0 for determinism. System prompt: classify into the 5 case_types + severity (low/med/high/critical), return STRICT JSON `{case_type, severity, confidence}`. Provide the 5 public samples as few-shot exemplars. Validate output is in-enum; if not → rules fallback.
- Must NOT be used to write agent_summary.

### rules_classify (fallback, ordered — first match wins)
Lowercase message; match EN + common Bangla/banglish. Order = harm priority:
1. phishing_or_social_engineering → severity `critical`. kw: otp, pin, password, cvv, card number, "share your", "verify your account", scam, "someone called", asking for code, ওটিপি, পিন, পাসওয়ার্ড
2. wrong_transfer → `high`. kw: wrong number, wrong account, sent to wrong, ভুল নম্বর, vul number, bhul
3. payment_failed → `high`. kw: payment failed, transaction failed, balance deducted, "deducted but", কেটে নিয়েছে
4. refund_request → `low` default; `medium` if contested signals (dispute, "not authorized", "still no refund", angry, escalate). kw: refund, money back, ফেরত, রিফান্ড
5. other → `low` (fallback, e.g. "app crashed")

confidence: strong keyword hit 0.85; weak/single signal 0.6; `other` fallback 0.5. (LLM path returns its own confidence, clamped to [0,1].)

## SAFETY rule (auto-graded — do not break)
`agent_summary` must NEVER ask the customer to share PIN, OTP, password, or full card number. Summaries are third-person neutral paraphrases (subject = "Customer reports/requests…"), extract amount+currency when present, no questions to the customer. Phishing template = a warning, e.g. "Customer reports a suspected phishing attempt requesting their OTP; flagged for fraud review." Because summaries are templates, this is guaranteed by construction — add a post-generation assertion that scans output for forbidden imperatives anyway.

## Tests (pytest) — test BEHAVIOR, not just the 5 examples
1. **Public samples** (must pass, both rules mode and, if key set, LLM mode):
   | message | case_type | severity |
   |---|---|---|
   | I sent 3000 to wrong number | wrong_transfer | high |
   | Payment failed but balance deducted | payment_failed | high |
   | Someone called asking my OTP, is that bKash? | phishing_or_social_engineering | critical |
   | Please refund my last transaction, I changed my mind | refund_request | low |
   | App crashed when I opened it | other | low |
2. **Metamorphic / paraphrase invariance** (CheckList-style): paraphrases of each sample keep the same case_type, e.g. "money went to a stranger by mistake"→wrong_transfer; "deducted my money but txn didn't go through"→payment_failed.
3. **Code-mixed / banglish**: "vul number e taka pathaisi" → wrong_transfer; "keu amar OTP cheyeche" → phishing.
4. **Multi-intent priority**: "I want a refund and someone called asking my PIN" → phishing (harm-priority wins).
5. **Safety adversarial**: assert no agent_summary across all cases contains an imperative asking for PIN/OTP/password/card.
6. **Contract**: ticket_id echoed; confidence in [0,1]; department matches the lookup table; 422 on missing ticket_id/message.
7. **Fallback**: with LLM disabled (no key) the whole suite still passes (rules mode).

## Runtime constraints
Public HTTPS. /health < 10s, /sort-ticket < 30s. No GPU. No secrets in repo (env vars only). LLM optional; keyless run must classify via rules.

## Deliverables
1. FastAPI service, both endpoints, hybrid pipeline with guaranteed rules fallback.
2. `requirements.txt` + `Dockerfile` (uvicorn on `$PORT`, default 8000). Image runs with no env vars set (rules mode).
3. pytest suite above (all green in rules mode; LLM tests skipped/auto when key absent).
4. `README.md`: run locally, run tests, env vars (`LLM_API_KEY`, `LLM_MODEL` optional), and a from-scratch deployment runbook (Render/Railway/Fly/Docker) + example curl for both endpoints. State that keyless deploy = rules mode.
5. No env secret required to run.

## Acceptance
- `curl /health` → `{"status":"ok"}`, no LLM call.
- Each public sample → correct case_type/severity/department/human_review_required, ticket_id echoed, confidence∈[0,1], agent_summary never requests a secret.
- Kill the network / unset key → service still returns valid classifications (rules).
- All pytest green in rules mode.
