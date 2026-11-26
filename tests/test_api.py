"""Testes da API e das travas, sem chamar o Claude."""

import pytest
from fastapi.testclient import TestClient

from store_copilot.api import app
from store_copilot.guard import Blocked, CostGuard


def test_rate_limit_per_ip_and_window():
    guard = CostGuard(requests_per_window=2, window_s=60)
    guard.check("1.1.1.1", "oi", now=0)
    guard.check("1.1.1.1", "oi", now=10)
    with pytest.raises(Blocked):
        guard.check("1.1.1.1", "oi", now=20)
    guard.check("2.2.2.2", "oi", now=20)  # outro IP tem a própria cota
    guard.check("1.1.1.1", "oi", now=75)  # a janela passou


def test_daily_budget_blocks_after_spending():
    guard = CostGuard(daily_budget_usd=0.01)
    guard.record(0.02)
    with pytest.raises(Blocked, match="limite de uso"):
        guard.check("1.1.1.1", "oi")


def test_message_size_limits():
    guard = CostGuard(max_chars=10)
    for bad in ["   ", "x" * 11]:
        with pytest.raises(Blocked):
            guard.check("ip", bad)


def test_api_rejects_blocked_message_before_calling_the_model():
    with TestClient(app) as client:
        assert client.get("/api/health").json()["ok"] is True
        response = client.post("/api/chat", json={"message": "x" * 600})
        assert response.status_code == 429
        assert "muito longa" in response.json()["detail"]


def test_index_page_is_served():
    with TestClient(app) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "Empório Semente" in response.text
