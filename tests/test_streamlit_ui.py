from pathlib import Path
from unittest.mock import Mock

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from nusalens.ui.client import APIClient


UI = Path(__file__).resolve().parents[1] / "src/nusalens/ui/streamlit_app.py"


@pytest.fixture(autouse=True)
def isolate_cache():
    st.cache_data.clear()
    yield
    st.cache_data.clear()


def launch(monkeypatch, health=None, result=None):
    monkeypatch.setattr(APIClient, "health", lambda self: health or {"status": "ok"})
    ask = Mock(return_value=result or {
        "route": "DOC", "answer": "Ringkasan jawaban.", "confidence": 0.7,
        "abstained": False, "status": "answered", "sources": [],
        "evidence_chunks": [{"chunk_id": "c1", "text": "Bukti asli yang digunakan."}],
    })
    monkeypatch.setattr(APIClient, "ask", ask)
    return AppTest.from_file(str(UI)).run(timeout=15), ask


def submit(app, question="Apa itu inflasi?"):
    app.text_area(key="question_input").set_value(question)
    next(b for b in app.button if b.label == "Cari jawaban").click()
    app.run(timeout=15)


def test_unavailable_service_disables_submit(monkeypatch):
    app, ask = launch(monkeypatch, {"status": "unavailable", "message": "API belum berjalan."})
    assert not app.exception
    assert next(b for b in app.button if b.label == "Cari jawaban").disabled
    assert any("Layanan belum siap" in item.value for item in app.info)
    ask.assert_not_called()


def test_example_fills_question_without_running_inference(monkeypatch):
    app, ask = launch(monkeypatch)
    app.button(key="example_Penjelasan topik").click().run()
    assert "inflasi" in app.text_area(key="question_input").value
    assert not app.exception
    ask.assert_not_called()


def test_answer_uses_original_evidence_and_rerun_does_not_resubmit(monkeypatch):
    app, ask = launch(monkeypatch)
    submit(app)
    assert not app.exception
    assert any("Bukti asli yang digunakan." in item.value for item in app.markdown)
    assert len(app.session_state.history) == 1
    app.run()
    assert ask.call_count == 1


def test_structured_partial_status_is_visible_without_magic_answer_prefix(monkeypatch):
    app, _ = launch(monkeypatch, result={
        "route": "HYBRID", "answer": "Angka tersedia, konteks masih kurang.",
        "confidence": 0.4, "abstained": True, "status": "partial", "sources": [],
        "evidence_chunks": [],
    })
    submit(app)
    assert not app.exception
    assert any("Jawaban sebagian" in item.value for item in app.warning)


def test_history_can_be_cleared_without_another_request(monkeypatch):
    app, ask = launch(monkeypatch)
    submit(app)
    app.button(key="clear_history").click().run()
    assert not app.exception
    assert app.session_state.history == []
    assert ask.call_count == 1
