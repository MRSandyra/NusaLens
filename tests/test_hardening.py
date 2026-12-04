"""Phase 13: input validation regression tests (D30)."""
import httpx
import pytest

from nusalens.api.app import app

pytestmark = [pytest.mark.safe_integration, pytest.mark.asyncio]


async def _request(method: str, path: str, **kwargs) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.request(method, path, **kwargs)


async def test_ask_rejects_empty_question():
    resp = await _request("POST", "/ask", json={"question": ""})
    assert resp.status_code == 422


async def test_ask_rejects_oversized_question():
    resp = await _request("POST", "/ask", json={"question": "x" * 1001})
    assert resp.status_code == 422


async def test_search_rejects_empty_query():
    resp = await _request("POST", "/search", json={"query": ""})
    assert resp.status_code == 422


async def test_sql_rejects_oversized_statement():
    resp = await _request("POST", "/sql", json={"sql": "SELECT 1 " * 300})
    assert resp.status_code == 422


async def test_search_k_out_of_range_rejected():
    resp = await _request("POST", "/search", json={"query": "test", "k": 100})
    assert resp.status_code == 422
