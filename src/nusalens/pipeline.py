# Routing: fast rules first (RuleRouter), LLM only when no rule fires (see agents/router.py).
# HYBRID mode runs SQL and retrieval concurrently via asyncio.to_thread, merges the evidence into
# one chunk list, and synthesizes once. The abstain gate fires before any LLM call for a
# rule-decided ABSTAIN, and after SQL/retrieval when the evidence itself turns out empty or
# low-confidence: never fabricates a number or citation.
import asyncio
import json
import re
import time
import yaml
import torch
from dataclasses import dataclass, field

from psycopg_pool import ConnectionPool

from nusalens.observability import log as obs_log
from nusalens.agents.router import RuleRouter, route as route_question
from nusalens.agents.query_parts import document_question, sql_question, anchor_document_question
from nusalens.agents.synthesizer import synthesize
from nusalens.agents.text2sql import Text2SQLAgent
from nusalens.config import settings
from nusalens.llm.prompt_registry import active_version
from nusalens.retrieval.hybrid_search import FusedHit, HybridSearcher

ABSTAIN_MESSAGE = (
    "Informasi ini tidak tersedia di sumber yang terindeks (indikator Bank Dunia dan artikel "
    "Wikipedia Indonesia). Pertanyaan ini meminta entitas, periode, atau topik yang berada di "
    "luar cakupan data yang dicari."
)


@dataclass
class Source:
    title: str
    url: str | None
    doc_id: str | None = None


@dataclass
class AnswerResult:
    question: str
    route: str
    route_source: str
    summary: str
    sources: list[Source] = field(default_factory=list)
    sql: str | None = None
    confidence: float = 0.0
    abstained: bool = False
    per_stage_latency_ms: dict = field(default_factory=dict)
    token_counts: dict = field(default_factory=dict)
    prompt_versions: dict = field(default_factory=dict)
    retrieved_chunk_ids: list[str] = field(default_factory=list)
    sql_rows: list = field(default_factory=list)  # raw Text2SQL rows, for exact execution-accuracy checks
    partial: bool = False
    evidence_chunks: list[dict] = field(default_factory=list)

    @property
    def status(self) -> str:
        return "partial" if self.partial else ("abstained" if self.abstained else "answered")

    def formatted(self) -> str:
        lines = [self.summary]
        if self.sources:
            lines.append("\nSumber:")
            for s in self.sources:
                lines.append(f"- {s.title}" + (f" ({s.url})" if s.url else ""))
        if self.sql:
            lines.append(f"\nSQL: {self.sql}")
        lines.append(f"\nKeyakinan: {self.confidence:.2f}")
        return "\n".join(lines)


def _strip_sql_suffix(answer: str) -> str:
    # Text2SQLAgent.verbalize() appends "\n\nSQL: ..." to its own answer text; the pipeline's
    # AnswerResult carries the SQL separately (result.sql) and formatted() re-appends it once,
    # so the raw text2sql answer is trimmed here to avoid printing the statement twice.
    return answer.split("\n\nSQL:")[0]


def _sql_evidence_text(sql_result) -> str:
    if not sql_result.rows:
        return ""
    labels = []
    for column, pattern in (
        ("indikator", r"\bindicator_name\s*=\s*'([^']+)'"),
        ("negara", r"\bcountry_name\s*=\s*'([^']+)'"),
        ("tahun", r"\byear\s*=\s*(\d{4})\b"),
    ):
        match = re.search(pattern, sql_result.sql or "", re.IGNORECASE)
        if match:
            labels.append(f"{column} {match.group(1)}")
    value_index = (sql_result.columns.index("value")
                   if "value" in sql_result.columns else None)
    if len(sql_result.rows) == 1 and value_index is not None:
        value = sql_result.rows[0][value_index]
        return f"Hasil SQL terverifikasi ({'; '.join(labels)}): {value}"
    return _strip_sql_suffix(sql_result.answer)


class Pipeline:
    def __init__(self, dsn: str | None = None, ro_dsn: str | None = None, device: str = "cpu"):
        if device == "cpu":
            torch.set_num_threads(settings.cpu_inference_threads)
        self.dsn = dsn or settings.db_dsn
        self.ro_dsn = ro_dsn or settings.db_ro_dsn
        policy = yaml.safe_load((settings.config_dir / "source_quality.yaml").read_text(encoding="utf-8"))
        self.blocked_documents = set(policy.get("blocked_documents", {}))
        # Shared pool instead of a fresh psycopg.connect() per call: every DOC/HYBRID answer()
        # call previously opened 4+ separate connections (dense search, sparse search,
        # _sources_for, _log); measured before/after in reports/13_quality.md (Phase 13).
        self._pool = ConnectionPool(self.dsn, min_size=1, max_size=5, open=True,
                                    check=ConnectionPool.check_connection,
                                    timeout=settings.db_connect_timeout_s)
        self.rule_router = RuleRouter(self.dsn)
        self.searcher = HybridSearcher(self.dsn, device=device, pool=self._pool)
        self.text2sql = Text2SQLAgent(dsn=self.dsn, ro_dsn=self.ro_dsn)

    def _sources_for(self, doc_ids: list[str]) -> list[Source]:
        unique_ids = list(dict.fromkeys(doc_ids))
        if not unique_ids:
            return []
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT doc_id, title, url FROM documents WHERE doc_id = ANY(%s)", (unique_ids,))
            rows = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
        return [Source(title=rows[d][0], url=rows[d][1], doc_id=d) for d in unique_ids if d in rows]

    def _answer_evidence(self, scored_hits, citations):
        cited = set(citations)
        hits = [hit for hit, _ in scored_hits if hit.chunk_id in cited]
        sources = self._sources_for([hit.doc_id for hit in hits])
        metadata = {source.doc_id: source for source in sources}
        chunks = []
        for hit in hits:
            source = metadata.get(hit.doc_id)
            chunks.append({"chunk_id": hit.chunk_id, "text": hit.text,
                           "title": source.title if source else None,
                           "url": source.url if source else None})
        return sources, chunks

    def _synthesis_chunks(self, scored_hits):
        # Titles are corpus metadata, never inferred from an opaque chunk identifier.
        # This supports indexed documents from any source, including uploaded corpora.
        sources = self._sources_for([hit.doc_id for hit, _ in scored_hits])
        titles = {source.doc_id: source.title for source in sources}
        return [{"chunk_id": hit.chunk_id, "text": hit.text, "title": titles.get(hit.doc_id)}
                for hit, _ in scored_hits]

    def _indicator_sources(self, sql: str | None):
        from nusalens.agents.indicator_intent import contains

        return [Source(f"World Bank — {name}", f"https://data.worldbank.org/indicator/{code}")
                for code, name in self.text2sql.resolver.indicator_codes.items()
                if contains(sql or "", name)]

    def _retrieve(self, question: str, k: int = 8):
        scored_hits, retrieve_ms, rerank_ms = self.searcher.search_rrf_rerank_exp_timed(
            question, k=k
        )

        # Article-prefixed questions provide an exact corpus anchor. Keep its lead chunk in
        # the context even when dense/sparse search misses it, which also protects against
        # spelling noise inside a page (for example, "Kekelawar" in the Kelelawar article).
        match = re.search(r"\bdalam\s+artikel\s+([^,;?!\.]+)", question, re.IGNORECASE)
        if match:
            title = match.group(1).strip()
            t0 = time.perf_counter()
            with self._pool.connection() as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT c.chunk_id, c.doc_id, c.text "
                    "FROM documents d JOIN chunks c USING (doc_id) "
                    "WHERE lower(d.title) = lower(%s) AND c.chunk_id = d.doc_id || '_0' "
                    "LIMIT 1",
                    (title,),
                )
                lead = cur.fetchone()
            retrieve_ms += (time.perf_counter() - t0) * 1000
            if lead and all(hit.chunk_id != lead[0] for hit, _ in scored_hits):
                lead_hit = FusedHit(lead[0], lead[1], lead[2], 0.0)
                if len(scored_hits) >= k:
                    scored_hits[-1] = (lead_hit, 0.0)
                else:
                    scored_hits.append((lead_hit, 0.0))
        scored_hits = [(hit, score) for hit, score in scored_hits if hit.doc_id not in self.blocked_documents]
        return scored_hits, retrieve_ms, rerank_ms

    def _abstain_result(self, question: str, route: str, route_source: str, latency: dict,
                         tokens: dict, prompt_versions: dict, sql: str | None = None,
                         confidence: float = 0.0, chunk_ids: list[str] | None = None,
                         explanation: str | None = None) -> "AnswerResult":
        result = AnswerResult(question=question, route=route, route_source=route_source,
                               summary=explanation or ABSTAIN_MESSAGE, abstained=True, confidence=confidence, sql=sql,
                               per_stage_latency_ms=latency, token_counts=tokens,
                               prompt_versions=prompt_versions, retrieved_chunk_ids=chunk_ids or [])
        self._log(result)
        return result

    def answer(self, question: str) -> AnswerResult:
        latency: dict = {}
        tokens = {"router": 0, "text2sql": 0, "synthesizer": 0}
        prompt_versions: dict = {}

        t0 = time.perf_counter()
        route_result = route_question(question, rule_router=self.rule_router)
        latency["route_ms"] = (time.perf_counter() - t0) * 1000
        tokens["router"] = route_result.prompt_tokens + route_result.completion_tokens
        if route_result.source == "llm":
            prompt_versions["router"] = active_version("router")

        # An unparsed LLM label defaults to ABSTAIN rather than guessing a route -- never fabricate.
        route_type = route_result.type or "ABSTAIN"

        if route_type == "ABSTAIN":
            return self._abstain_result(question, "ABSTAIN", route_result.source, latency, tokens, prompt_versions)

        if route_type == "SQL":
            t1 = time.perf_counter()
            sql_result = self.text2sql.ask(question)
            latency["text2sql_ms"] = (time.perf_counter() - t1) * 1000
            tokens["text2sql"] = sql_result.prompt_tokens + sql_result.completion_tokens
            prompt_versions["text2sql"] = str(self.text2sql.prompt.get("version"))

            if not sql_result.rows:
                return self._abstain_result(question, "SQL", route_result.source, latency, tokens,
                                             prompt_versions, sql=sql_result.sql, confidence=0.1,
                                             explanation=sql_result.answer if sql_result.error else None)

            result = AnswerResult(question=question, route="SQL", route_source=route_result.source,
                                   summary=_strip_sql_suffix(sql_result.answer), sql=sql_result.sql,
                                   sources=self._indicator_sources(sql_result.sql),
                                   confidence=0.9, per_stage_latency_ms=latency, token_counts=tokens,
                                   prompt_versions=prompt_versions, sql_rows=sql_result.rows)
            self._log(result)
            return result

        if route_type == "DOC":
            synthesis_question = anchor_document_question(question, self.rule_router.document_titles)
            scored_hits, retrieve_ms, rerank_ms = self._retrieve(synthesis_question)
            latency["retrieve_ms"] = retrieve_ms
            latency["rerank_ms"] = rerank_ms
            chunk_ids = [h.chunk_id for h, _ in scored_hits]
            top_score = scored_hits[0][1] if scored_hits else 0.0
            chunks = self._synthesis_chunks(scored_hits)
            named = re.search(r"\bdalam\s+artikel\s+([^,;?!]+)", synthesis_question, re.I)
            named_evidence = named and any((c.get("title") or "").casefold() == named.group(1).strip().casefold()
                                          for c in chunks)

            if not scored_hits or (top_score < settings.abstain_rerank_threshold and not named_evidence):
                return self._abstain_result(question, "DOC", route_result.source, latency, tokens,
                                             prompt_versions, confidence=top_score, chunk_ids=chunk_ids)

            t2 = time.perf_counter()
            synth = synthesize(synthesis_question, chunks)
            latency["generate_ms"] = (time.perf_counter() - t2) * 1000
            tokens["synthesizer"] = synth.prompt_tokens + synth.completion_tokens
            prompt_versions["synthesizer"] = active_version("synthesizer")

            sources, evidence_chunks = self._answer_evidence(scored_hits, synth.citations)
            result = AnswerResult(question=question, route="DOC", route_source=route_result.source,
                                   summary=synth.answer, sources=sources,
                                   confidence=min(top_score, 0.4) if synth.abstained else top_score,
                                   abstained=synth.abstained, per_stage_latency_ms=latency,
                                   token_counts=tokens, prompt_versions=prompt_versions,
                                   retrieved_chunk_ids=chunk_ids, partial=synth.partial,
                                   evidence_chunks=evidence_chunks)
            self._log(result)
            return result

        if route_type == "HYBRID":
            doc_question = document_question(question, hybrid=True)
            anchored_doc_question = anchor_document_question(doc_question, self.rule_router.document_titles)
            synthesis_question = question.replace(doc_question, anchored_doc_question, 1)
            numeric_question = sql_question(question, hybrid=True)

            async def _run_both():
                return await asyncio.gather(
                    asyncio.to_thread(self.text2sql.ask, numeric_question),
                    asyncio.to_thread(self._retrieve, anchored_doc_question),
                )

            t1 = time.perf_counter()
            sql_result, (scored_hits, retrieve_ms, rerank_ms) = asyncio.run(_run_both())
            latency["sql_and_retrieval_concurrent_ms"] = (time.perf_counter() - t1) * 1000
            latency["retrieve_ms"] = retrieve_ms
            latency["rerank_ms"] = rerank_ms
            tokens["text2sql"] = sql_result.prompt_tokens + sql_result.completion_tokens
            prompt_versions["text2sql"] = str(self.text2sql.prompt.get("version"))

            chunk_ids = [h.chunk_id for h, _ in scored_hits]
            top_score = scored_hits[0][1] if scored_hits else 0.0
            chunks = self._synthesis_chunks(scored_hits)
            if sql_result.rows:
                chunks.append({"chunk_id": "sql_result", "text": _sql_evidence_text(sql_result)})

            if not chunks:
                return self._abstain_result(question, "HYBRID", route_result.source, latency, tokens,
                                             prompt_versions, sql=sql_result.sql, chunk_ids=chunk_ids)

            t2 = time.perf_counter()
            synth = synthesize(synthesis_question, chunks)
            latency["generate_ms"] = (time.perf_counter() - t2) * 1000
            tokens["synthesizer"] = synth.prompt_tokens + synth.completion_tokens
            prompt_versions["synthesizer"] = active_version("synthesizer")

            sources, evidence_chunks = self._answer_evidence(scored_hits, synth.citations)
            confidence = (top_score + (0.9 if sql_result.rows else 0.1)) / 2
            if "sql_result" in synth.citations:
                sources.extend(self._indicator_sources(sql_result.sql))
            if synth.abstained:
                confidence = min(confidence, 0.4)
            result = AnswerResult(question=question, route="HYBRID", route_source=route_result.source,
                                   summary=synth.answer, sources=sources, sql=sql_result.sql,
                                   confidence=confidence, abstained=synth.abstained,
                                   per_stage_latency_ms=latency, token_counts=tokens,
                                   prompt_versions=prompt_versions, retrieved_chunk_ids=chunk_ids,
                                   sql_rows=sql_result.rows, partial=synth.partial,
                                   evidence_chunks=evidence_chunks)
            self._log(result)
            return result

        return self._abstain_result(question, "ABSTAIN", route_result.source, latency, tokens, prompt_versions)

    def _log(self, result: AnswerResult) -> None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO query_log (question, route, sql, retrieved_chunk_ids, per_stage_latency_ms, "
                "token_counts, prompt_versions, abstained, confidence) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (result.question, result.route, result.sql, result.retrieved_chunk_ids or None,
                 json.dumps(result.per_stage_latency_ms), json.dumps(result.token_counts),
                 json.dumps(result.prompt_versions), result.abstained, result.confidence),
            )
            conn.commit()
        obs_log.info(
            "query",
            question=result.question, route=result.route, route_source=result.route_source,
            abstained=result.abstained, confidence=result.confidence,
            per_stage_latency_ms=result.per_stage_latency_ms, token_counts=result.token_counts,
            prompt_versions=result.prompt_versions,
        )
