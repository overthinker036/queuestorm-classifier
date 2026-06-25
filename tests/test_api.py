import asyncio

import httpx

import app.main as main


def request(method, path, **kwargs):
    async def call():
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(call())


def test_health_returns_ok_without_llm_call(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "test-key")

    def fail_if_called(message, locale=None):
        raise AssertionError("health must not call LLM")

    monkeypatch.setattr(main, "llm_classify", fail_if_called)

    response = request("GET", "/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_sort_ticket_validates_required_fields():
    assert request("POST", "/sort-ticket", json={"ticket_id": "", "message": "hello"}).status_code == 422
    assert request("POST", "/sort-ticket", json={"ticket_id": "T-1", "message": "   "}).status_code == 422
    assert request("POST", "/sort-ticket", json={"message": "hello"}).status_code == 422
    assert request("POST", "/sort-ticket", json={"ticket_id": "T-1"}).status_code == 422


def test_sort_ticket_returns_contract_in_rules_mode(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)

    response = request(
        "POST",
        "/sort-ticket",
        json={
            "ticket_id": "T-001",
            "channel": "app",
            "locale": "en",
            "message": "I sent 3000 to wrong number",
        },
    )

    body = response.json()
    assert response.status_code == 200
    assert body["ticket_id"] == "T-001"
    assert body["case_type"] == "wrong_transfer"
    assert body["severity"] == "high"
    assert body["department"] == "dispute_resolution"
    assert body["human_review_required"] is False
    assert 0 <= body["confidence"] <= 1
    assert "agent_summary" in body


def test_sort_ticket_falls_back_to_rules_when_llm_raises(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "test-key")

    def broken_llm(message, locale=None):
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(main, "llm_classify", broken_llm)

    response = request(
        "POST",
        "/sort-ticket",
        json={
            "ticket_id": "T-FALLBACK",
            "locale": "mixed",
            "message": "Payment failed but balance deducted",
        },
    )

    body = response.json()
    assert response.status_code == 200
    assert body["ticket_id"] == "T-FALLBACK"
    assert body["case_type"] == "payment_failed"
    assert body["severity"] == "high"
    assert body["department"] == "payments_ops"
