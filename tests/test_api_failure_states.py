"""Offline HTTP tests for startup/readiness failures and the evidence abstain contract."""
from types import SimpleNamespace

import httpx
import pytest

import nusalens.api.app as api_module


pytestmark = [pytest.mark.safe_integration, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def clear_rate_limit():
    api_module._request_log.clear()


async def _request(method: str, path: str, **kwargs) -> httpx.Response:
    transport = httpx.ASGITransport(app=api_module.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.request(method, path, **kwargs)


async def test_health_reports_degraded_dependencies(monkeypatch):
    monkeypatch.setattr(api_module, "readiness", lambda: {
        "database": "ok", "migrations": "pending (7/8)", "index": "empty", "ollama": "unavailable",
    })
    response = await _request("GET", "/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "degraded", "database": "ok", "migrations": "pending (7/8)",
        "index": "empty", "ollama": "unavailable",
    }


async def test_ask_fails_closed_when_ollama_is_unavailable(monkeypatch):
    monkeypatch.setattr(api_module, "readiness", lambda: {
        "database": "ok", "migrations": "ok", "index": "ok", "ollama": "unavailable",
    })
    response = await _request("POST", "/ask", json={"question": "Apa itu kemiskinan?"})

    assert response.status_code == 503
    assert "ollama=unavailable" in response.json()["detail"]


async def test_ask_fails_closed_when_migrations_are_pending(monkeypatch):
    monkeypatch.setattr(api_module, "readiness", lambda: {
        "database": "ok", "migrations": "pending (7/8)", "index": "unavailable", "ollama": "ok",
    })
    response = await _request("POST", "/ask", json={"question": "Apa itu kemiskinan?"})

    assert response.status_code == 503
    assert "migrations=pending (7/8)" in response.json()["detail"]


async def test_search_fails_closed_when_index_is_empty(monkeypatch):
    monkeypatch.setattr(api_module, "readiness", lambda: {
        "database": "ok", "migrations": "ok", "index": "empty", "ollama": "ok",
    })
    response = await _request("POST", "/search", json={"query": "sejarah Indonesia"})

    assert response.status_code == 503
    assert "index=empty" in response.json()["detail"]


async def test_malformed_request_is_rejected_before_dependency_work(monkeypatch):
    monkeypatch.setattr(api_module, "readiness", lambda: pytest.fail("readiness must not run for malformed input"))
    response = await _request("POST", "/ask", json={"question": ""})

    assert response.status_code == 422


async def test_insufficient_evidence_is_returned_as_an_abstention(monkeypatch):
    monkeypatch.setattr(api_module, "readiness", lambda: {
        "database": "ok", "migrations": "ok", "index": "ok", "ollama": "ok",
    })
    fake_result = SimpleNamespace(
        route="DOC", route_source="rule", summary="Bukti tidak cukup.", sources=[], sql=None,
        confidence=0.0, abstained=True, per_stage_latency_ms={"retrieve_ms": 1.0},
    )
    monkeypatch.setattr(api_module, "get_pipeline", lambda: SimpleNamespace(answer=lambda _: fake_result))
    response = await _request("POST", "/ask", json={"question": "Topik di luar index?"})

    assert response.status_code == 200
    assert response.json()["abstained"] is True
    assert response.json()["answer"] == "Bukti tidak cukup."
