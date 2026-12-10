# Phase 17: Grounded v8 Holdout and Production Gate

> Historical result for synthesizer v7. The active synthesizer is now v8; see [Phase 18](18_completeness_v8.md) for the new benchmark, resolved partial answers, and remaining conservative warnings.

## Result

The active deterministic synthesizer v7 scored **92/100 supported claims (92%)**, above the **80%** fact-coverage target. Manual review found **zero unsupported answers**. The defined production gate passes for the sources and question patterns measured here.

| Measure | Result | Gate |
|---|---:|---:|
| Required factual claims supported | 92/100 (92%) | >= 80% |
| Fully complete answers | 32/40 (80%) | Reported limitation |
| Answers with manually identified unsupported claims | 0/40 | 0 |
| Correct route | 40/40 (100%) | 100% |
| Exact gold article lead retrieved | 40/40 (100%) | 100% |
| HYBRID SQL query and value correctness | 20/20 each (100%) | 100% |
| Out-of-scope questions correctly abstained | 15/15 (100%) | 100% |

The stored gate summary is generated and checked by `scripts/verify_evaluation.py --require-production-gate`. It recomputes fact coverage from per-claim annotations and fails if those labels disagree with the report summary.

## Holdout design

- The frozen dataset is `eval/grounded_v8_holdout.jsonl`: 40 questions, split evenly between DOC and HYBRID.
- It contains 100 manually authored atomic claims. DOC claims and the article portion of HYBRID claims are checked against the evidence cited in each answer; SQL claims are checked against the expected indicator, country, year, query, and returned value.
- The 40 article lead IDs were not used in earlier evaluation JSONL files. The 20 HYBRID cases use fresh indicator/year pairs.
- The full run used the real pipeline and active candidate v7. Raw outputs and manual claim annotations are preserved in `reports/raw/34_grounded_v8_holdout_v7.json`.
- The separate out-of-scope abstention set was run with v7 and is preserved in `reports/raw/35_abstain_gate_v7_final.json`.

## Misses and answer completeness

The 8 required claim instances that were missing or incomplete were marked false in the item-level review rather than inferred from a missing score. The missed claims are:

- DOC: `v8-doc-007` (flood definition), `v8-doc-010` (temple uses), `v8-doc-012` (ecosystem interactions), `v8-doc-020` (pollution composition and quality).
- HYBRID article claims: `v8-hybrid-004` (microorganism cell count), `v8-hybrid-008` (food-chain structure), `v8-hybrid-015` (two meanings of “element”), and `v8-hybrid-016` (latitude definition).

Only **32 of 40 answers** included every required claim. One incomplete answer returned an abstention for partial evidence; **seven other incomplete answers did not flag that information was missing**. No unsupported claims were identified in those answers, but missing requested facts can still mislead users into treating a partial answer as complete. Add an explicit completeness check or partial-answer signal before widening deployment scope.

## Gate decision and scope

The gate is **PASS for the evaluated scope**: claim coverage is above target, all routes and expected lead chunks matched, HYBRID SQL queries and values were correct, the separate out-of-scope abstention set scored 15/15, and manual review found no unsupported claims.

This result does not establish quality for unrestricted live traffic. The holdout is curated, the sources are limited to the indexed Indonesian Wikipedia articles and World Bank indicators, and the sample does not represent all user phrasing or data freshness conditions. Preserve the benchmark and expand it with user-authored questions, more source domains, and completeness-specific checks before broad release.

## Reproduction

```powershell
uv run python scripts/verify_evaluation.py --require-production-gate
uv run python scripts/offline_smoke.py
```

The verification command summarizes stored artifacts without rerunning the benchmark. The final v8 run itself is recorded in the raw JSON artifact.
