from types import SimpleNamespace

import httpx
import pytest

from nusalens.agents.synthesizer import SynthesisResult, synthesize
from nusalens.pipeline import AnswerResult, Pipeline, Source
from nusalens.retrieval.hybrid_search import FusedHit


def test_partial_status_does_not_depend_on_answer_prefix():
    result = AnswerResult("q", "HYBRID", "rule", "Angka tersedia, konteks belum lengkap.",
                          abstained=True, partial=True)
    assert result.status == "partial"
    result.partial = False
    assert result.status == "abstained"


def test_empty_synthesis_is_not_a_partial_answer():
    assert not SynthesisResult("q", "", True, citations=["c1"]).partial


def test_named_document_uses_metadata_with_an_opaque_chunk_id():
    result = synthesize("Dalam artikel Konduktor, Apa itu konduktor?", [{
        "chunk_id": "upload:9f27_0", "title": "Konduktor",
        "text": "Konduktor adalah bahan yang menghantarkan arus listrik dengan baik.",
    }], version="v11")
    assert not result.abstained
    assert result.citations == ["upload:9f27_0"]
    assert "menghantarkan arus listrik" in result.answer


def test_named_document_does_not_take_evidence_from_a_different_title():
    result = synthesize("Dalam artikel Konduktor, Apa itu konduktor?", [{
        "chunk_id": "upload:9f27_0", "title": "Isolator",
        "text": "Isolator adalah bahan yang menghambat arus listrik.",
    }], version="v11")
    assert result.abstained
    assert not result.citations


def test_answer_evidence_excludes_uncited_search_results():
    pipeline = Pipeline.__new__(Pipeline)
    pipeline._sources_for = lambda ids: [Source("Bukti", "https://example.org/bukti", "doc1")]
    hits = [(SimpleNamespace(chunk_id="c1", doc_id="doc1", text="Bukti asli"), 0.8),
            (SimpleNamespace(chunk_id="noise", doc_id="doc2", text="Hasil pencarian lain"), 0.2)]
    sources, evidence = pipeline._answer_evidence(hits, ["c1", "sql_result"])
    assert len(sources) == 1
    assert evidence == [{"chunk_id": "c1", "text": "Bukti asli", "title": "Bukti",
                         "url": "https://example.org/bukti"}]


def test_known_defective_source_is_excluded_before_synthesis():
    pipeline = Pipeline.__new__(Pipeline)
    pipeline.blocked_documents = {"bad_doc"}
    hit = FusedHit("bad_doc_0", "bad_doc", "Incorrect source text.", 1.0)
    pipeline.searcher = SimpleNamespace(search_rrf_rerank_exp_timed=lambda *a, **k: ([(hit, 1.0)], 0, 0))
    scored, _, _ = pipeline._retrieve("Apa topik ini?")
    assert scored == []


@pytest.mark.asyncio
async def test_api_returns_partial_status_and_original_evidence(monkeypatch):
    import nusalens.api.app as api
    api._request_log.clear()
    monkeypatch.setattr(api, "readiness", lambda: dict.fromkeys(
        ["database", "migrations", "index", "ollama"], "ok"))
    result = AnswerResult("q", "DOC", "rule", "Bagian yang tersedia.", abstained=True,
                          partial=True, evidence_chunks=[{"chunk_id": "c1", "text": "Bukti asli"}])
    monkeypatch.setattr(api, "get_pipeline", lambda: SimpleNamespace(answer=lambda q: result))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://testserver") as client:
        response = await client.post("/ask", json={"question": "Pertanyaan?"})
    assert response.status_code == 200
    assert response.json()["status"] == "partial"
    assert response.json()["evidence_chunks"][0]["text"] == "Bukti asli"
