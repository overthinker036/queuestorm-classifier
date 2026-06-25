from __future__ import annotations

from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel, Field, field_validator

from app.classifier import Classification, build_response, rules_classify
from app.llm import llm_classify, llm_enabled, parse_llm_response


app = FastAPI(title="QueueStorm Ticket Classifier", version="1.0.0")


class TicketRequest(BaseModel):
    ticket_id: str
    channel: str | None = None
    locale: str | None = None
    message: str

    @field_validator("ticket_id", "message")
    @classmethod
    def required_non_blank(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("must be a non-empty string")
        return value


class TicketResponse(BaseModel):
    ticket_id: str
    case_type: Literal[
        "wrong_transfer",
        "payment_failed",
        "refund_request",
        "phishing_or_social_engineering",
        "other",
    ]
    severity: Literal["low", "medium", "high", "critical"]
    department: Literal["fraud_risk", "payments_ops", "dispute_resolution", "customer_support"]
    agent_summary: str
    human_review_required: bool
    confidence: float = Field(ge=0, le=1)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/sort-ticket", response_model=TicketResponse)
async def sort_ticket(payload: TicketRequest) -> dict[str, object]:
    classification = await classify_with_hybrid(payload.message, payload.locale)
    return build_response(payload.ticket_id, payload.message, classification)


async def classify_with_hybrid(message: str, locale: str | None = None) -> Classification:
    if llm_enabled():
        try:
            result = llm_classify(message, locale)
            if isinstance(result, Classification):
                return result
            return parse_llm_response(result)
        except Exception:
            pass

    return rules_classify(message)
