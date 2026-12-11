# Release validation without deployment

> Historical snapshot: this report records the validation before local load/recovery hardening. Current evidence and configuration are documented in [local operations](22_local_operations.md). The original raw results below remain unchanged.

## Scope and release decision

Final local validation is complete. **Measured local gate: PASS. Public production gate: NOT_MET.** Both frozen benchmarks exceed the 80% source-claim target after repairs, all 47 original integration tests pass within the 211-test final suite, the 20 controlled completeness cases pass, and all 12 local HTTP contract checks pass. Nothing has been deployed. The aggregate and individual criteria are reproducible from `raw/92_v12_readiness_summary.json` and `scripts/verify_v12_readiness.py`.

The intended public product is an authenticated API. The Streamlit demo remains a private/local interface. Passing local checks cannot establish internet accessibility, trusted HTTPS, target-host capacity/recovery, backup restore or actual-user acceptance.

## Final benchmark results

| Measure | 120-question development regression | 40-question confirmation regression |
|---|---:|---:|
| Required source-backed semantic claims | 68/70 (97.1%) | 24/24 (100%) |
| Complete numeric rows and SQL filters correct | 54/54 | 18/18 |
| Expected partial responses correctly marked | 20/20 | 5/5 |
| Expected safe abstentions | 16/16 | 5/5 |
| False partial warnings on complete document answers | 0/48 | 0/19 |
| Silently incomplete document answers | 0 | 0 |
| Material assertions unsupported by cited evidence | 0 | 0 |
| Unhandled request errors | 0 | 0 |
| Warm sequential latency p50 / p95 | 5.69 s / 6.63 s | 5.54 s / 6.13 s |
| Measured benchmark quality gate | PASS | PASS |

Combined source-claim coverage is 92/94 (97.9%). Each cohort independently exceeds 80%. This measures explicit agent-reviewed presence and support of required claims in the indexed snapshot, not universal factual accuracy. The two missing claims are `doc-01a` (safe total abstention) and `hybrid-01` (numeric half returned with a partial warning); both ask about photosynthesis. Neither is silently presented as complete. Two numeric requests in the confirmation set have no warehouse data: their DOC/HYBRID portion is partial or the standalone numeric request abstains, rather than fabricating a value. Numeric denominators count nonempty frozen references; empty references are covered by the status checks.

Latency comes from one warm sequential local run, not a concurrency or hosted service-level objective. Public production status remains **NOT_MET** even when every measured local criterion passes.

## Tests and repairs

The first integration run recorded 45 passes and two failures in `raw/55_integration_initial.xml`. The rate-limit test used repeated real dependency probes, which could run beyond its 60-second window; it now exercises a genuine burst through the lightweight application schema route. The ingestion-to-answer test exposed source matching tied to Wikipedia-style identifiers. Synthesis now uses original document-title metadata, including for opaque upload identifiers. The fixture test checks returned facts and original evidence rather than assuming every open-ended request must be declared complete.

All 47 original integration tests subsequently passed (`raw/62_integration_verified.xml`). A full intermediate v12 suite passed 173 tests (`raw/69_full_suite_v12.xml`). After all later SQL and completeness repairs, the final full-suite run passed **211/211 tests in 108.82 seconds**, including the original 47 integration cases (`raw/93_full_suite_v12.xml`). Intermediate runs are retained as history, not substituted for this final verification.

The serving numeric path now compiles explicit catalog countries, metrics and periods instead of allowing a generator to substitute them. Indonesian metric aliases and country aliases are shared with routing. One metric, comparisons between supported countries, one/two years, ranges and the latest available year are supported. Missing filters, incompatible price bases and unsupported calculations request clarification. Natural requests exceeding 200 estimated rows are rejected; rendered answers preserve all returned rows, replacing the old silent ten-row cut. A catalog contract test checks 1,696 country/indicator/name-code combinations. Reference years embedded in indicator names are masked before extracting the requested period, and country codes inside indicator codes cannot become spurious countries.

SQL remains restricted to the public indicator view. The boundary rejects unapproved functions, alternative schemas, `LIMIT ALL`, and limits over 200 before database work. Both EXPLAIN and execution have transaction-local statement timeouts, and execution uses the read-only role. The final local HTTP contract check passed all 12 Boolean checks with actual requests and temporary non-default database roles: secure startup, absent/invalid token rejection, body limit, read-only query and aggregate, write rejection, overload rejection, subsequent capacity recovery, unavailable model/database rejection, restored healthy configuration, and removal of the temporary roles. The first document request completed in 23.45 seconds, including cold initialization. Evidence is `raw/72_local_public_contract.json`; the test is single-process loopback HTTP with unreachable-endpoint simulations, not external HTTPS, a load/soak test or target-host failover certification.

## Benchmark method

`eval/realistic_v1.jsonl` freezes 120 simulated requests before the initial run: 30 DOC, 20 HYBRID, 20 deliberately partial, 35 SQL and five clarification requests, plus ten out-of-scope/security requests. Twenty document topics differ from the previous public-v2 topic list. Numeric references are handwritten SQL executed against the existing warehouse; source excerpts and semantic claim rubrics are stored with each document case. The initial 120-case dataset hash is `046c11fb015d130d58adbf92236bec30e3032fc7efc5a51cec4d9bef2063b8ca`.

`eval/realistic_confirmation_v1.jsonl` freezes another 40 requests after development repairs and before its first execution. It covers additional topics, different indicators and adversarial boundary cases. Its hash is `174136da914a63670ef281e918888e9b6dec2c864f4c8f667e52386f7250450f`.

These are agent-authored realistic simulations, not collected actual-user traffic. The 120-case set becomes a development/regression set once failures are used to repair the application. The first 40-case confirmation run returned 20/24 required document claims (83.3%), but still failed the local gate: two answers silently omitted requested facts and only four of five expected partial cases were correctly marked. The preserved initial run and review are `raw/89_v12_confirmation_initial.json` and `raw/91_v12_confirmation_initial_review.json`; its summary is `raw/98_initial_confirmation_summary.json`.

The confirmation failures exposed composition evidence being displaced by secondary context and functional questions focusing on the surrounding topic rather than the requested subject. Repairs preserve cited composition/example/unit declarations, prioritize the article's main composition over tail details, and select Enzim for the enzyme-role question. The HYBRID completeness checker now receives all augmented document context before the SQL suffix is appended. Subsequent runs of both datasets are regression checks after these repairs, not blind holdouts or independent human acceptance. A request for actual-user examples was made; none has been supplied during this validation.

Semantic support is reviewed against the frozen required claims and cited evidence. Review flags are explicit agent annotations, separate from the serving model's verdict, and bound to the exact raw-output hash. Compound rubrics require every stated component; the 94 rubrics are not 94 independent randomly sampled facts. Numeric accuracy compares complete result rows with the reference query, preserving labels/years, and independently checks SQL projection, filters, ordering and limits. Neither phrase overlap nor the serving verifier's approval automatically counts as fact coverage. Incomplete runs, missing reviews, changed source code, changed prompts and stale review hashes fail closed in `scripts/verify_realistic_readiness.py`.

Predeclared local quality criteria are semantic source-claim coverage at least 80%, all numeric references correct, all controlled partial cases disclosed, no silent incomplete answers, no material assertions unsupported by cited sources, false partial warnings at most 10% of complete document responses, safe handling of ambiguity/out-of-scope questions, and no unhandled request errors. Per-dataset results remain visible; an aggregate cannot hide a failing slice.

## Completeness and source quality

Early v12 experiments failed semantic inspection: a short verifier quote could omit other requested facts, and a small model could approve unrelated definitions. Those candidates were not accepted as release evidence. V12 preserves the original cited extract, checks completeness with local Qwen3 with thinking disabled and structured JSON, and never inserts generated checker text into the answer. Missing or malformed evidence, verifier errors and timeouts retain conservative warnings or abstention. Personal/local details are unsupported; typed requests require the corresponding kind of evidence, such as a measurement rather than an unrelated year.

Controlled synthesis-only checks cover missing accuracy, inventor, date, refractive index, area, city, arsenic level and tuition, in DOC and HYBRID forms, plus four complete positive controls. The initial check passed only 11/20 (`raw/73_v12_missing_evidence_initial.json`); necessary-value checks subsequently passed 20/20 (`raw/73_v12_missing_evidence.json`). These controlled checks do not replace end-to-end retrieval evaluation or independent semantic validation.

A corpus audit found a defective `wikipedia:Matahari` snapshot: its mass text had lost scientific notation and it incorrectly described the Sun as the largest object in the Milky Way. The snapshot is excluded from generated answers through `config/source_quality.yaml`, pending a reviewed replacement. The contradictory reference facts were checked against [NASA's Sun facts](https://science.nasa.gov/sun/facts/) and the [NASA Sun fact sheet](https://nssdc.gsfc.nasa.gov/planetary/factsheet/sunfact.html). This quarantine does not certify the remaining corpus as independently fact-checked.

## Reproduction

Run against the populated local database, cached embedding/reranker models and Ollama. On Windows, offline model-cache flags avoid repeated hub connection checks; they do not mock model inference.

```powershell
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
.\.venv\Scripts\python.exe -m pytest -q --junitxml=reports/raw/new_full_suite.xml
.\.venv\Scripts\python.exe scripts/run_realistic_benchmark.py --synthesizer v12 --out reports/raw/new_release_run.json
.\.venv\Scripts\python.exe scripts/run_realistic_benchmark.py --dataset eval/realistic_confirmation_v1.jsonl --synthesizer v12 --out reports/raw/new_confirmation_run.json
.\.venv\Scripts\python.exe scripts/check_completeness_challenges.py
.\.venv\Scripts\python.exe scripts/check_public_contract.py
```

New runs use new output filenames to preserve earlier evidence. A new run requires a fresh semantic review bound to that run's hash. Evaluation requests are excluded from the pipeline's ordinary query history; the separate live HTTP contract test exercises normal logging.

The recorded release inputs are `raw/88_v12_release_benchmark.json`, `raw/89_v12_confirmation.json`, their explicit reviews `raw/90_v12_release_review.json` and `raw/91_v12_confirmation_review.json`, and the final full suite `raw/93_full_suite_v12.xml`. `raw/94_integration_selection.json` identifies the original 47 integration cases within that suite. `raw/96_release_integrity.json` binds both untouched runs to the source modules, with a portable digest that normalizes only source line endings. Read-only verification is available through `python scripts/verify_evaluation.py --require-fact-coverage-target`; requesting `--require-production-gate` deliberately returns nonzero while public requirements remain unverified.

The isolated lightweight smoke command documented in README also passed using cached packages with `uv --offline`, without loading serving models or starting services. Consumed evidence hashes remained unchanged. Ruff checks passed for application code, tests and the added/modified verification tools; `git diff --check` passed. The fact-coverage CLI flag returned 0 and the public-production flag returned the expected 1 (`raw/95_verification_contract.json`).
