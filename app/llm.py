from __future__ import annotations

import json
import os
from typing import Any

from app.classifier import CASE_TYPES, SEVERITIES, Classification, clamp_confidence


DEFAULT_MODEL = "gpt-4o-mini"

_SYSTEM_PROMPT = """
You classify one mobile financial support ticket.
Return strict JSON only with keys: case_type, severity, confidence.
case_type must be one of: wrong_transfer, payment_failed, refund_request, phishing_or_social_engineering, other.
severity must be one of: low, medium, high, critical.
confidence must be a number from 0 to 1.
Never write an agent summary.
""".strip()

_FEW_SHOT_MESSAGES = [
    ("I sent 3000 to wrong number", "wrong_transfer", "high", 0.85),
    ("Payment failed but balance deducted", "payment_failed", "high", 0.85),
    ("Someone called asking my OTP, is that bKash?", "phishing_or_social_engineering", "critical", 0.9),
    ("Please refund my last transaction, I changed my mind", "refund_request", "low", 0.75),
    ("App crashed when I opened it", "other", "low", 0.7),
]


def llm_enabled() -> bool:
    return bool(os.getenv("LLM_API_KEY", "").strip())


def llm_classify(message: str, locale: str | None = None) -> Classification:
    api_key = os.getenv("LLM_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("LLM_API_KEY is not configured")

    from openai import OpenAI

    client = OpenAI(api_key=api_key, timeout=8.0)
    response = client.chat.completions.create(
        model=os.getenv("LLM_MODEL", DEFAULT_MODEL),
        temperature=0,
        response_format={"type": "json_object"},
        messages=_messages_for(message, locale),
    )
    content = response.choices[0].message.content or "{}"
    return parse_llm_response(content)


def parse_llm_response(content: str | dict[str, Any]) -> Classification:
    payload = json.loads(content) if isinstance(content, str) else content
    case_type = payload.get("case_type")
    severity = payload.get("severity")

    if case_type not in CASE_TYPES:
        raise ValueError(f"Invalid LLM case_type: {case_type}")
    if severity not in SEVERITIES:
        raise ValueError(f"Invalid LLM severity: {severity}")

    return Classification(
        case_type=case_type,
        severity=severity,
        confidence=clamp_confidence(payload.get("confidence", 0.5)),
    )


def _messages_for(message: str, locale: str | None) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = [{"role": "system", "content": _SYSTEM_PROMPT}]
    for sample, case_type, severity, confidence in _FEW_SHOT_MESSAGES:
        messages.append({"role": "user", "content": f"locale=en\nmessage={sample}"})
        messages.append(
            {
                "role": "assistant",
                "content": json.dumps(
                    {
                        "case_type": case_type,
                        "severity": severity,
                        "confidence": confidence,
                    }
                ),
            }
        )
    messages.append({"role": "user", "content": f"locale={locale or 'unknown'}\nmessage={message}"})
    return messages
