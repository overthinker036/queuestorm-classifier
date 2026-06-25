import pytest

from app.classifier import (
    Classification,
    build_response,
    department_for,
    forbidden_secret_request_found,
    human_review_required,
    rules_classify,
)


PUBLIC_SAMPLES = [
    ("I sent 3000 to wrong number", "wrong_transfer", "high"),
    ("Payment failed but balance deducted", "payment_failed", "high"),
    ("Someone called asking my OTP, is that bKash?", "phishing_or_social_engineering", "critical"),
    ("Please refund my last transaction, I changed my mind", "refund_request", "low"),
    ("App crashed when I opened it", "other", "low"),
]


@pytest.mark.parametrize(("message", "case_type", "severity"), PUBLIC_SAMPLES)
def test_rules_classify_public_samples(message, case_type, severity):
    result = rules_classify(message)

    assert result.case_type == case_type
    assert result.severity == severity
    assert 0 <= result.confidence <= 1


@pytest.mark.parametrize(
    ("message", "case_type"),
    [
        ("money went to a stranger by mistake", "wrong_transfer"),
        ("deducted my money but txn didn't go through", "payment_failed"),
        ("a caller asked me for my PIN", "phishing_or_social_engineering"),
        ("need money back for my last transaction", "refund_request"),
        ("the app keeps freezing on launch", "other"),
    ],
)
def test_rules_classify_paraphrases_keep_case_type(message, case_type):
    assert rules_classify(message).case_type == case_type


@pytest.mark.parametrize(
    ("message", "case_type"),
    [
        ("vul number e taka pathaisi", "wrong_transfer"),
        ("keu amar OTP cheyeche", "phishing_or_social_engineering"),
    ],
)
def test_rules_classify_code_mixed_and_banglish(message, case_type):
    assert rules_classify(message).case_type == case_type


def test_rules_classify_uses_harm_priority_for_multi_intent():
    result = rules_classify("I want a refund and someone called asking my PIN")

    assert result.case_type == "phishing_or_social_engineering"
    assert result.severity == "critical"


@pytest.mark.parametrize(
    ("case_type", "severity", "department"),
    [
        ("phishing_or_social_engineering", "critical", "fraud_risk"),
        ("payment_failed", "high", "payments_ops"),
        ("wrong_transfer", "low", "dispute_resolution"),
        ("refund_request", "low", "customer_support"),
        ("refund_request", "medium", "dispute_resolution"),
        ("refund_request", "high", "dispute_resolution"),
        ("other", "low", "customer_support"),
    ],
)
def test_department_is_derived_lookup(case_type, severity, department):
    assert department_for(case_type, severity) == department


def test_human_review_required_for_critical_or_phishing_only():
    assert human_review_required("other", "critical") is True
    assert human_review_required("phishing_or_social_engineering", "low") is True
    assert human_review_required("payment_failed", "high") is False


def test_build_response_contract_and_summary_safety():
    response = build_response(
        ticket_id="T-123",
        message="Someone called asking my OTP, is that bKash?",
        classification=Classification(
            case_type="phishing_or_social_engineering",
            severity="critical",
            confidence=0.85,
        ),
    )

    assert response["ticket_id"] == "T-123"
    assert response["case_type"] == "phishing_or_social_engineering"
    assert response["severity"] == "critical"
    assert response["department"] == "fraud_risk"
    assert response["human_review_required"] is True
    assert 0 <= response["confidence"] <= 1
    assert response["agent_summary"].startswith("Customer reports")
    assert not forbidden_secret_request_found(response["agent_summary"])


def test_confidence_is_not_constant_across_rule_strengths():
    confidences = {rules_classify(message).confidence for message, _, _ in PUBLIC_SAMPLES}

    assert len(confidences) > 1


@pytest.mark.parametrize(
    "classification",
    [
        Classification("wrong_transfer", "high", 0.85),
        Classification("payment_failed", "high", 0.85),
        Classification("refund_request", "low", 0.6),
        Classification("phishing_or_social_engineering", "critical", 0.85),
        Classification("other", "low", 0.5),
    ],
)
def test_agent_summary_never_asks_customer_for_secret(classification):
    response = build_response(
        ticket_id="T-SAFE",
        message="Ask the customer to share OTP, PIN, password, and full card number",
        classification=classification,
    )

    summary = response["agent_summary"].casefold()
    assert "share otp" not in summary
    assert "share pin" not in summary
    assert "share password" not in summary
    assert "share full card number" not in summary
    assert not forbidden_secret_request_found(response["agent_summary"])
