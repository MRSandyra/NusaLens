# Phase 15: Groundedness Benchmark v2 Pilot

## Purpose

The Phase 9 `fact_coverage` score is a case-insensitive substring match against words copied from templated questions. It can reward an answer for repeating question terms, even when the answer is false. This pilot replaces that proxy with manually written questions, atomic reference claims, and a source-by-source review of the answer produced by the full pipeline.

This is a 12-item development pilot (6 DOC, 6 HYBRID), not a release benchmark. Each item records its expected supporting chunk and, for HYBRID, the expected SQL value. The scorer counts a reference claim only when it appears in the answer and is supported by the evidence available to the pipeline. Reviewers also mark unsupported extra claims separately.

## Run

Set `DB_PORT` to a free local port (55433 is reserved on some Windows machines), start Postgres, and ensure the configured generator and text-to-SQL models are available:

```powershell
$env:DB_PORT = "55491"
docker compose up -d
python scripts/wait_for_db.py
python scripts/phase15_e2e_grounded_eval.py --versions v1 v5
python scripts/score_grounded_v2.py reports/raw/15_grounded_v2_e2e.json
```

The compose port mapping binds to loopback by default and uses `DB_PORT` for the host port; the same environment variable configures the Python database client.

The runner uses the live router, retrieval, SQL, and synthesis stages. It checkpoints each answer, records whether the expected route and source chunk were found, checks SQL output against the stored expected value, and suppresses `query_log` writes for benchmark questions. Manual claim review is required before scoring; no LLM judge or keyword-overlap proxy is used.

## Results

The end-to-end run on the local NusaLens database and `qwen3:4b` produced:

| Metric | v1 | v5 candidate |
|---|---:|---:|
| Required claims present and supported | 14/36 (38.9%) | 14/36 (38.9%) |
| Items fully complete and grounded, with no unsupported extra claim | 1/12 (8.3%) | 1/12 (8.3%) |
| Items containing an unsupported extra claim | 7/12 | 7/12 |
| Route accuracy | 12/12 | 12/12 |
| Expected evidence chunk retrieved in top 8 | 11/12 | 11/12 |
| HYBRID SQL value accuracy | 5/6 | 5/6 |

The v5 evidence-first prompt did not improve end-to-end groundedness on this pilot. It sometimes returned the same answer as v1. The clearest examples are `doc-001` and `doc-004`: the expected chunk was retrieved first, but the answer denied that it contained the requested fact. `hybrid-003` exposed a separate SQL issue: text-to-SQL queried an `Antarctica` indicator and returned no rows instead of the requested maternal mortality value. In `hybrid-005`, the expected copper-alloy chunk did not reach the top 8.

## Decision

**The production gate remains NOT MET. Do not make v5 the default.** The new pilot is small and exposes material failures; it does not support a claim above 80%. The recorded Phase 9 result remains 68.6% on the old substring metric, while this stricter, manually reviewed pilot measures 38.9% supported reference-claim coverage and only 8.3% fully grounded answers.

Next work needs a synthesis strategy that selects or extracts claims from the supplied passages, a fix for HYBRID numeric query generation, and a larger non-template validation set. The pilot fixture is `eval/grounded_v2.jsonl`; raw answers and manual annotations are in `reports/raw/15_grounded_v2_e2e.json`.
