# Phase 19: Public API Readiness

## Release decision

**Public production gate: NOT MET.** The intended deployment is public internet access. The user confirmed there is no staging host or domain. HTTPS, external access, target-host load/recovery, backup restore, monitoring, and representative actual-user validation are not yet verified. Local code and benchmark checks cannot establish these deployment facts.

The four old false partial warnings were corrected in the candidate. Forty controlled requests for unavailable local or personal information remain partial. Public access protection now requires a bearer key, rejects absent/short public-mode keys and development database credentials at startup, bounds request bodies including chunked input, and rejects excess model work with 503/Retry-After. Twenty-seven focused security, HTTP failure, completeness, and topic-selection contract checks pass; the recorded run is `reports/raw/47_public_contract_checks.xml`.

## Larger evaluation and provenance

The evaluation expands from five topics and ten paired questions to **90 end-to-end requests**: 40 DOC, 20 HYBRID, 20 SQL, and ten out-of-scope cases. It covers 20 source topics, 40 distinct SQL indicators, four countries, and five years (2019 through 2023). A separate synthesis evaluation supplies 40 complete source excerpts while asking for unavailable local/personal facts, and rechecks the four old false warnings.

The questions are authored to resemble analyst requests, with article references, polite requests, casual phrasing, and combined data requests. **They are not collected from actual users.** Topics overlap development data, and out-of-scope cases are reused regressions. The final dataset SHA-256 is `981dfd7ba40eb2166250bd0479417519740295556020e1d2ad925d253d3aa24e`.

The initial v9 development run was stopped after 56 requests once its excessive warnings were evident; `reports/raw/42_public_v1_v9.json` is a partial development artifact, not a completed 90-question score. v10 was run on all 90 final questions. It reached 214/232 source-linked reference phrase checks, with 90/90 routes, 40/40 SQL queries/values, and zero false partial flags among fully covered document answers. It nevertheless failed the measured gate because six Bank/Saham answers cited Bahasa instead of the requested topic. Full pre-fix results are preserved in `reports/raw/45_public_v2_v10.json` and `reports/raw/46_public_v2_v10_summary.json`.

v11 prioritizes explicit article references, then the earliest substantive topic rather than incidental words such as “bahasa”. All six affected questions were rerun through the full pipeline and cite the correct article without partial warnings (`reports/raw/48_topic_regressions_v11.json`). The entire 90-question dataset is rerun for the final v11 result. Because v11 repairs were informed by v10 failures on these questions, the v11 result is **regression validation on exposed questions**, not an independent blind holdout.

## Metrics and their limits

| Final v11 measurement | Result |
|---|---:|
| End-to-end requests completed / correct routes | 90/90 each |
| Source-linked reference phrase checks | 232/232 |
| Document answers covering all authored references | 60/60 |
| Expected document lead retrieved | 60/60 |
| Expected document topic cited | 60/60 |
| SQL query and value correctness | 40/40 |
| False partial warnings on reference-complete answers | 0/60 |
| Silent reference omissions | 0 |
| Out-of-scope abstentions | 10/10 |
| Controlled missing-evidence disclosures | 40/40 |
| Old false warnings remaining | 0/4 |
| Focused automated contract checks | 27 passed |

All predeclared measured criteria pass. v11 is now the configured default for bounded local/pilot use. The public production gate remains NOT MET. The recomputed summary is `reports/raw/52_public_v2_v11_summary.json`.

The recomputable current results are emitted by `scripts/verify_public_readiness.py`; full live inputs and outputs are in `reports/raw/50_public_v2_v11_full.json`, and controlled evidence checks are in `reports/raw/51_public_completeness_v11.json`.

Reference phrase coverage checks predetermined phrases or alternatives in both an answer and its actual supplied evidence. It is a useful lower bound for the authored references; it is **not semantic fact coverage**, independent factual validation, or proof that all extra statements are relevant. A manually complete semantic answer may fail an exact phrase check, and word overlap can overstate support. The verifier names this metric explicitly and keeps semantic and real-user review pending rather than reporting a new manual 100% fact-coverage claim.

## Deployment preparation

- `src/nusalens/api/app.py`: authenticated public mode, bounded request bodies, concurrency rejection, safe startup, and serialized model initialization.
- `deploy/Caddyfile`: HTTPS reverse-proxy template, unvalidated on a target host.
- `deploy/nusalens-api.service`: loopback, single-worker service template, unvalidated on a target host.
- `docs/PUBLIC_DEPLOYMENT.md`: host configuration and the remaining deployment evidence.

The Streamlit demo remains a private UI. Publishing it anonymously would bypass the intended API-client access model. No server, domain, certificate, credential, or public deployment was created in this work.

## Verification

```powershell
.\.venv\Scripts\python.exe scripts/verify_public_readiness.py
.\.venv\Scripts\python.exe scripts/verify_public_readiness.py --require-public-ready
```

The second command must exit nonzero while public release evidence is missing. The historical limited quality benchmark is separate from the public release gate; a stored quality PASS must not be described as public production readiness.
