from unittest.mock import Mock

import httpx
import pytest

from nusalens.ui.client import APIClient, APIError, error_message, series_filters


def response(status, body, headers=None):
    return httpx.Response(status, json=body, headers=headers,
                          request=httpx.Request("POST", "http://localhost/ask"))


def test_database_recovery_retry_is_not_presented_as_another_users_busy_request():
    message = error_message(response(503, {"code": "database_unavailable"}, {"Retry-After": "5"}))
    assert "Sumber data" in message
    assert "pertanyaan lain" not in message


def test_health_distinguishes_authentication_from_disconnection(monkeypatch):
    monkeypatch.setattr(httpx, "request", lambda *a, **k: response(401, {}))
    health = APIClient("http://localhost", "secret").health()
    assert health["status"] == "unavailable"
    assert "Kunci akses" in health["message"]


def test_invalid_question_does_not_contact_api(monkeypatch):
    request = Mock()
    monkeypatch.setattr(httpx, "request", request)
    with pytest.raises(APIError):
        APIClient("http://localhost").ask("  ")
    request.assert_not_called()


def test_ask_authenticates_and_preserves_exact_evidence(monkeypatch):
    evidence = [{"chunk_id": "c1", "text": "Bukti yang digunakan."}]
    request = Mock(return_value=response(200, {
        "route": "DOC", "answer": "Jawaban", "confidence": 0.8, "abstained": False,
        "status": "answered", "evidence_chunks": evidence,
    }))
    monkeypatch.setattr(httpx, "request", request)
    result = APIClient("http://localhost/", "secret").ask(" Pertanyaan? ")
    assert result["evidence_chunks"] == evidence
    assert request.call_args.kwargs["headers"] == {"Authorization": "Bearer secret"}
    assert request.call_args.kwargs["json"] == {"question": "Pertanyaan?"}


def test_busy_message_does_not_claim_dependency_failure(monkeypatch):
    monkeypatch.setattr(httpx, "request", lambda *a, **k: response(
        503, {"detail": "service busy"}, {"Retry-After": "5"}))
    with pytest.raises(APIError, match="pertanyaan lain"):
        APIClient("http://localhost").ask("Pertanyaan?")


@pytest.mark.parametrize("body", [[], {"detail": [{"msg": "too long"}]}])
def test_validation_error_is_readable(monkeypatch, body):
    monkeypatch.setattr(httpx, "request", lambda *a, **k: response(422, body))
    with pytest.raises(APIError, match="1.000 karakter"):
        APIClient("http://localhost").ask("Pertanyaan?")


def test_trend_filter_handles_escaped_quotes_and_escapes_literals(monkeypatch):
    sql = "SELECT value WHERE country_name = 'Côte d''Ivoire' AND indicator_name = 'People''s income'"
    country, indicator = series_filters(sql)
    assert country == "Côte d'Ivoire"
    request = Mock(return_value=response(200, {"columns": ["year", "value"], "rows": []}))
    monkeypatch.setattr(httpx, "request", request)
    APIClient("http://localhost", "secret").series(country, indicator)
    actual_sql = request.call_args.kwargs["json"]["sql"]
    assert "'Côte d''Ivoire'" in actual_sql
    assert "'People''s income'" in actual_sql
    assert request.call_args.kwargs["headers"]["Authorization"] == "Bearer secret"
