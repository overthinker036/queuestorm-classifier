from __future__ import annotations

import re
from dataclasses import dataclass


CASE_TYPES = {
    "wrong_transfer",
    "payment_failed",
    "refund_request",
    "phishing_or_social_engineering",
    "other",
}
SEVERITIES = ("low", "medium", "high", "critical")
DEPARTMENTS = {
    "fraud_risk",
    "payments_ops",
    "dispute_resolution",
    "customer_support",
}

_SEVERITY_RANK = {severity: index for index, severity in enumerate(SEVERITIES)}


@dataclass(frozen=True)
class Classification:
    case_type: str
    severity: str
    confidence: float


_PHISHING_TERMS = (
    "otp",
    "pin",
    "password",
    "cvv",
    "card number",
    "full card number",
    "share your",
    "verify your account",
    "scam",
    "someone called",
    "asking for code",
    "asked me for",
    "caller asked",
    "ওটিপি",
    "পিন",
    "পাসওয়ার্ড",
    "পাসওয়ার্ড",
)
_WRONG_TRANSFER_STRONG_TERMS = (
    "wrong number",
    "wrong account",
    "sent to wrong",
    "wrong recipient",
    "wrong person",
    "ভুল নম্বর",
    "vul number",
    "bhul number",
)
_WRONG_TRANSFER_WEAK_TERMS = (
    "stranger",
    "by mistake",
    "mistakenly",
    "mistake",
    "vul",
    "bhul",
)
_PAYMENT_FAILED_STRONG_TERMS = (
    "payment failed",
    "transaction failed",
    "balance deducted",
    "deducted but",
    "deducted my money",
    "money deducted",
    "কেটে নিয়েছে",
)
_PAYMENT_FAILED_WEAK_TERMS = (
    "txn didn't go through",
    "txn didnt go through",
    "didn't go through",
    "didnt go through",
    "did not go through",
    "not go through",
)
_REFUND_TERMS = (
    "refund",
    "money back",
    "ফেরত",
    "রিফান্ড",
)
_REFUND_CONTESTED_TERMS = (
    "dispute",
    "not authorized",
    "unauthorized",
    "still no refund",
    "angry",
    "escalate",
)

_AMOUNT_RE = re.compile(
    r"(?i)(?:bdt|tk|taka|৳)\s*\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\s*(?:bdt|tk|taka|৳)?"
)
_SECRET_REQUEST_RE = re.compile(
    r"(?i)\b(?:please\s+)?(?:share|send|provide|tell|give|enter|submit|confirm|verify)\b"
    r".{0,50}\b(?:otp|pin|password|cvv|card\s+number|full\s+card\s+number)\b"
)


def rules_classify(message: str) -> Classification:
    text = _normalize(message)

    if _contains_any(text, _PHISHING_TERMS):
        return Classification("phishing_or_social_engineering", "critical", 0.85)

    if _contains_any(text, _WRONG_TRANSFER_STRONG_TERMS):
        return Classification("wrong_transfer", "high", 0.85)

    if _contains_any(text, _WRONG_TRANSFER_WEAK_TERMS):
        return Classification("wrong_transfer", "high", 0.6)

    if _contains_any(text, _PAYMENT_FAILED_STRONG_TERMS):
        return Classification("payment_failed", "high", 0.85)

    if _contains_any(text, _PAYMENT_FAILED_WEAK_TERMS):
        return Classification("payment_failed", "high", 0.6)

    if _contains_any(text, _REFUND_TERMS):
        contested = _contains_any(text, _REFUND_CONTESTED_TERMS)
        return Classification(
            "refund_request",
            "medium" if contested else "low",
            0.85 if contested else 0.6,
        )

    return Classification("other", "low", 0.5)


def department_for(case_type: str, severity: str) -> str:
    _validate_case_type(case_type)
    _validate_severity(severity)

    if case_type == "phishing_or_social_engineering":
        return "fraud_risk"
    if case_type == "payment_failed":
        return "payments_ops"
    if case_type == "wrong_transfer":
        return "dispute_resolution"
    if case_type == "refund_request" and _SEVERITY_RANK[severity] >= _SEVERITY_RANK["medium"]:
        return "dispute_resolution"
    return "customer_support"


def human_review_required(case_type: str, severity: str) -> bool:
    _validate_case_type(case_type)
    _validate_severity(severity)
    return severity == "critical" or case_type == "phishing_or_social_engineering"


def build_response(ticket_id: str, message: str, classification: Classification) -> dict[str, object]:
    _validate_case_type(classification.case_type)
    _validate_severity(classification.severity)

    summary = make_agent_summary(classification.case_type, message)
    if forbidden_secret_request_found(summary):
        raise RuntimeError("Unsafe agent summary template generated a secret request")

    return {
        "ticket_id": ticket_id,
        "case_type": classification.case_type,
        "severity": classification.severity,
        "department": department_for(classification.case_type, classification.severity),
        "agent_summary": summary,
        "human_review_required": human_review_required(
            classification.case_type,
            classification.severity,
        ),
        "confidence": clamp_confidence(classification.confidence),
    }


def make_agent_summary(case_type: str, message: str) -> str:
    _validate_case_type(case_type)
    amount = _extract_amount(message)

    if case_type == "phishing_or_social_engineering":
        return "Customer reports a suspected phishing attempt involving credential requests; flagged for fraud review."

    if case_type == "wrong_transfer":
        if amount:
            return f"Customer reports sending {amount} to the wrong recipient and requests recovery."
        return "Customer reports sending money to the wrong recipient and requests recovery."

    if case_type == "payment_failed":
        if amount:
            return f"Customer reports a failed payment where {amount} may have been deducted."
        return "Customer reports a failed payment with deducted balance and requests investigation."

    if case_type == "refund_request":
        if amount:
            return f"Customer requests a refund for a transaction involving {amount}."
        return "Customer requests a refund for a transaction."

    return "Customer reports an app or service issue and requests support."


def forbidden_secret_request_found(summary: str) -> bool:
    return bool(_SECRET_REQUEST_RE.search(summary))


def clamp_confidence(confidence: float) -> float:
    try:
        value = float(confidence)
    except (TypeError, ValueError):
        return 0.5
    return max(0.0, min(1.0, round(value, 4)))


def _extract_amount(message: str) -> str | None:
    match = _AMOUNT_RE.search(message)
    if not match:
        return None
    return " ".join(match.group(0).split())


def _normalize(message: str) -> str:
    return message.casefold()


def _contains_any(text: str, terms: tuple[str, ...]) -> bool:
    return any(term.casefold() in text for term in terms)


def _validate_case_type(case_type: str) -> None:
    if case_type not in CASE_TYPES:
        raise ValueError(f"Invalid case_type: {case_type}")


def _validate_severity(severity: str) -> None:
    if severity not in SEVERITIES:
        raise ValueError(f"Invalid severity: {severity}")
