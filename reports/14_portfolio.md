# Phase 14: Portfolio Package, Executive Summary

> Current synthesis follow-up: v11 resolves the old false warnings and passes the measured 90-question regression evaluation. Public production readiness is still NOT MET because staging and actual-user validation are unverified. See `reports/19_public_readiness.md`; the v7/v8 figures below remain historical evidence.

NusaLens is a fully local hybrid RAG plus text-to-SQL assistant over Indonesian public data (World Bank indicators, Indonesian Wikipedia), built across multiple phases with a fast rule-based router, guarded SQL execution, hybrid document retrieval, a fine-tuned embedding model, an MCP server, and a FastAPI/Streamlit serving layer. Every reported number traces to a measurement. The historical v7 synthesizer passes the defined fact-coverage gate on a fresh holdout; the remaining incomplete-answer limitation is stated explicitly.

## README number traceability

| Claim in `README.md` | Exact value | Source |
|---|---|---|
| Retrieval gain, production config | nDCG@10 0.390 -> 0.630, +61.5% | `reports/05_hybrid_search.md` line 31 |
| Retrieval gain, fine-tuned embedding | nDCG@10 0.646, +65.6% | `reports/06_finetune_embedding.md` line 89 |
| Text-to-SQL execution accuracy | 100% (35/35) | `reports/07_text2sql.md` line 25; reconfirmed `reports/09_e2e.md` ("SQL execution accuracy" row) |
| Routing accuracy | 99.2% (119/120) | `reports/09_e2e.md`, headline metrics table |
| Abstain recall | 100% (15/15) | `reports/09_e2e.md`, headline metrics table |
| Groundedness (fact_coverage / judge) | 68.6% / 40.6% | `reports/09_e2e.md`, headline metrics table |
| Historical v7 grounded fact coverage | 92/100 claims (92%); 32/40 fully complete; 0 unsupported answers found | `reports/17_grounded_v8.md`, per-item `reports/raw/34_grounded_v8_holdout_v7.json` |
| Historical v7 route / gold evidence / HYBRID SQL | 40/40 / 40/40 / 20/20 correct queries and values | `reports/17_grounded_v8.md` |
| Historical v7 out-of-scope abstention | 15/15 (100%) | `reports/17_grounded_v8.md`, `reports/raw/35_abstain_gate_v7_final.json` |
| End-to-end latency p95 | 44.5 s overall; SQL p50 2.59 s, ABSTAIN p50 20 ms | `reports/09_e2e.md`, "Latency, measured per route" table |
| Test coverage | 70%, 98 tests | `reports/raw/13_coverage.txt` |
| Reproducibility wall time | 1980 s | `reports/13_quality.md`, "Reproducibility" section; raw log `reports/raw/13_make_all_run.log` |
| Connection pooling speedup | 1.15x, 84 ms/call pair | `reports/13_quality.md`, optimization table; raw `reports/raw/13_profile_connections.json` equivalent run captured in that table |
| Reranker speedup | 1.9x, nDCG@10 0.6298 -> 0.6415 | `reports/13_quality.md`, optimization table; raw `reports/raw/13_profile_rerank.json` |
| ef_search recall gain | 0.500 -> 0.543 | `reports/13_quality.md`, optimization table; raw `reports/raw/13_profile_ef_search.json` |
| Security: zero bypasses | 10 adversarial prompts + 10 direct payloads | `reports/07_text2sql.md` line 42; raw `reports/raw/07_security.json` |
| MCP verification | 6 tools, 7 calls, 1 guardrail re-proof | `reports/10_mcp.md`; raw `reports/raw/10_mcp_transcript.json` |

The original Phase 14 claims above were checked against their source files during that phase. Later groundedness measurements are tracked separately below.

## Groundedness follow-up

| Claim in the current README | Exact value | Source |
|---|---|---|
| Manually reviewed v1/v5 groundedness pilot | 14/36 required claims (38.9%); 1/12 fully complete and grounded (8.3%) | `reports/15_grounded_v2.md`; per-item artifact `reports/raw/15_grounded_v2_e2e.json` |
| Historical deterministic v6 holdout | 24/31 required claims (77.4%); 6/12 fully complete and grounded (50.0%) | `reports/16_grounded_v2_holdout.md`; per-item artifact `reports/raw/16_grounded_v2_holdout.json` |
| Historical v7 fresh holdout | 92/100 required claims (92%); 32/40 fully complete and grounded; 0 unsupported claims | `reports/17_grounded_v8.md`; per-item artifact `reports/raw/34_grounded_v8_holdout_v7.json` |
| v6 holdout route / expected-chunk recall / HYBRID SQL accuracy | 12/12 (100%) / 11/12 (91.7%) / 6/6 (100%) | `reports/16_grounded_v2_holdout.md` |

The historical v7 holdout cleared the claim-coverage gate but left seven silent incomplete answers. Phase 18 resolved those cases; Phase 19 addresses false warnings and the public release target. See `reports/19_public_readiness.md` for current evidence and the missing public staging validation.

## DoD verification

1. **Every file exists and is populated.** `README.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md` (36 entries, exceeds the 12-entry minimum), `docs/DEMO.md`, `PORTFOLIO.md`, this file: all present, all substantive, none a placeholder.
2. **Traceability table above.**
3. **Quickstart verification.** All five commands re-run live, in order, during this phase: `docker compose up -d` (idempotent, container already running), `uv sync` (`Resolved 143 packages`, `Checked 122 packages`, no changes needed), `ollama pull` targets already present (confirmed via `nusalens.cli health`'s `llm.available` field), `python -m nusalens.cli health` (`database: OK`, `llm: OK`, `embedding: OK`, `overall: OK`), and `python -m nusalens.cli ask "Berapa nilai Gini index untuk Vietnam pada tahun 2022?"` (`[route: SQL via rule]`, `Jawaban: 36.1.`, correct SQL shown, `Keyakinan: 0.90`). Not re-run from a literally empty clone (would require re-downloading the ~15,000-document corpus and retraining the embedding model, hours of work); the commands themselves were actually executed against the real environment, not inferred from having worked before.
4. **Convention audit.** See below.

## Convention audit

```
grep -rnP '\xe2\x80[\x93\x94]' README.md docs/ reports/ src/ prompts/ models/
```
Zero matches outside two documented, out-of-scope categories (binary model artifacts; `reports/raw/*` captured tool/LLM output, the same class of exception O2 already grants runtime timestamps). Full reasoning: `docs/DECISIONS.md` D31.

```
grep -rniE '^\s*(#|//)\s*(step [0-9]|now we|next,? we|let us|let.s )' src/
```
Zero matches.

```
grep -rnE '[0-9]{4}-[0-9]{2}-[0-9]{2}|(Created|Updated|Generated|As of|Date)[: ]+[0-9]{4}' README.md docs/ reports/ src/ models/
```
Zero matches outside `reports/raw/*` (runtime-emitted timestamps, allowed by O2 explicitly).

```
grep -rn '"""' src/
```
Every remaining match is a single-line function or class docstring explaining a non-obvious contract, or a triple-quoted SQL string literal (not a docstring at all). No module docstrings, no multi-line docstrings, no `Args:`/`Returns:` blocks. 17 module docstrings and 2 multi-line function docstrings were removed or trimmed during this phase; detail in D31.
