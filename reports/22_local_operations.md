# Local load, recovery and user acceptance preparation

**Local operational gate: PASS. Measured benchmark quality gate: PASS. Actual-user acceptance: NOT_MET. Public production gate: NOT_MET.** Validation is complete for the documented local profile. Nothing is deployed. Actual participants and target-host evidence are still required.

## Target and tested profile

The user specified five concurrent users and a maximum 30-second wait, and will recruit the participants. The frozen local budgets are in `eval/local_operations_v5.json`: five simultaneous users in three mixed waves and three document-only waves; burst levels 2/4/8 with three rounds each; a 600-second open-loop soak at six arrivals/minute; no unexpected nominal failures; every nominal five-user answer within 30 seconds and nominal-soak successful-request p95 at most 30 seconds; immediate capacity-full rejection within two seconds, separately typed queue expiry within 26 seconds, and completion under above-capacity eight-client overload within a separate 54-second laboratory bound (30-second nominal budget plus 24-second queue bound); dependency detection/rejection within 15 seconds; and recovery within 60 seconds. API process-tree RSS is bounded to the user-approved 6 GiB and retained median RSS growth to 256 MiB in this short drill.

The measured profile is one loopback API process, **two active jobs, three FIFO waiting places, a 24-second queue bound, four CPU inference threads, FP32 reranker batch size fifteen, and models preloaded before startup completes**. The existing per-IP limit is 30/minute. The machine has about 32 GiB RAM and 20 logical CPUs. These are laboratory budgets and a specific tested profile, not an internet-wide traffic or hard latency guarantee for arbitrary requests/hardware.

## Failures found and repaired

The first five-user run (`raw/101_initial_five_users.json`) returned complete answers within 30 seconds to only 3/5, 4/5 and 3/5 users per wave. A FIFO waiting bound, cancellation/disconnection cleanup, and model preload were added. A one-active-job profile improved the mixed workload but still failed document-only load (`raw/102_local_capacity.json`: 12/15 completed). The first generator also created SSL contexts within timed simultaneous plain-HTTP calls; subsequent tests use a prebuilt thread-safe client. The failed files are preserved.

A real dependency-link drill exposed HTTP 500 on the first document request after database connectivity returned (`raw/100_local_operations.json`). The cached pool handed out stale connections. The pipeline now checks connections on checkout, discards broken links and limits checkout waiting to five seconds. Transient psycopg operational/interface failures return a sanitized, retryable 503; other internal failures retain the generic error handler.

CPU profiling (`raw/118_cpu_thread_profile.json`) reranked three fixed real candidate sets with the same model/top-15 depth at 14/1/2/4/8 threads. Rankings stayed identical. Median rerank time was 2.406/10.399/5.445/2.976/3.188 seconds respectively. Four threads were selected to balance two concurrent jobs; this is not a claim that four threads gave the lowest single-request latency. The final profile is then tested end to end, rather than inferred from the microbenchmark.

The first memory sampler measured the Windows interpreter launcher, so its approximately 5 MiB RSS and zero CPU reading are invalid evidence of application memory. The final sampler includes the owned process tree and requires positive measured API CPU time. It excludes the shared Ollama process/GPU; host available RAM is recorded separately.

The completed pre-batch-limit run (`raw/116_local_operations_after_recovery.json`) passed all latency, nominal response and recovery checks, including the first document answer after DB restoration. Its full process-tree peak RSS was 4,582.98 MiB, above the unchanged 4,096 MiB budget, so the overall gate correctly remained NOT_MET and downstream checks did not run. Batch-four and batch-eight candidates failed the document-only latency target (`raw/119_local_operations_bounded_batch.json`, `raw/123_local_operations_batch8_threads6.json`). Run 119 was stopped after the failed capacity checks; its remaining phases were not accepted and cleanup is recorded in `raw/120_interrupted_run_cleanup.json`. A separate INT8 probe ran faster but changed the ranking order; it remains experimental and is not enabled in the application. The user then explicitly approved an API RAM envelope up to 6 GiB on the local 32 GiB machine. Protocol v4 freezes that changed resource contract before rerunning the fast FP32 profile; five users and the 30-second target remain unchanged. This does not retroactively turn the earlier 4 GiB failure into a PASS. The selected complete run is `raw/127_local_operations_nominal_overload.json`.

The first 6 GiB run (`raw/125_local_operations_6gib_profile.json`) passed all 30 five-user tasks, including document-only waves, but failed the old undifferentiated overload checks. Those checks applied the nominal 30-second target to eight offered clients and required every 503 to arrive within two seconds, including requests intentionally allowed to wait in the 24-second queue. Protocol v5 is declared prospectively: nominal five-user completion stays strictly at 30 seconds; the eight-client degraded condition checks correct bounded backpressure separately. API error codes now distinguish `capacity_full`, `queue_wait_expired` and `database_unavailable`. The failed v4 measurements are preserved, not rescored as passing. The selected v5 run explicitly reports overload latencies above 30 seconds when observed, without claiming eight-user nominal capacity.

## Operational evidence

The final raw run is `raw/127_local_operations_nominal_overload.json`. It records actual HTTP calls to the unmocked application, database and model through owned loopback TCP proxies. Fixed public-source questions cover DOC, SQL, HYBRID, partial and abstained responses; document stress uses the Proton question repeatedly without caching model answers. Correct route/status, evidence presence and requested numeric values are checked. This is a controlled workload, not actual-user traffic or a new semantic holdout.

| Measurement | Observed result |
|---|---|
| Five-user mixed requests, three waves | 15/15 correct within 30 s; maximum 15.344 s |
| Five-user document-only requests, three waves | 15/15 correct within 30 s; maximum 24.735 s |
| Bursts at 2/4/8 clients, three rounds each | 42 offered; 33 correct answers and nine `capacity_full` 503 responses |
| Returned answers across all bursts | Maximum 25.375 s; p95 25.265 s |
| Immediate full-capacity rejection | Maximum/p95 0.015 s; Retry-After present |
| Queue expirations in the selected run | Zero |
| Nominal soak | 600 s, 60/60 correct responses, six arrivals/minute, p95 6.375 s |
| API process-tree memory during soak | Peak 4,581.48 MiB (4.47 GiB), within approved 6 GiB; median retained growth 23.68 MiB |
| Memory/CPU observations | 592 samples; 554.31 API CPU seconds; shared DB/Ollama/GPU memory excluded |
| Dependency-link restoration | Four/four fault scenarios passed; first DOC and SQL responses correct without API restart, 6.25–7.375 s after link restoration |
| API crash restart | Interrupted request recorded as lost; both post-restart responses correct in 19.016 s |
| Rate-window recovery | 429 observed; access returns 200 after a 62-second wait |

All returned burst answers in this selected run also stayed below 30 seconds, including the eight-client overload group. The separate 54-second overload ceiling did not turn a measured above-30-second answer into a nominal success here. The earlier failed runs remain visible. The 6 GiB envelope is a user-approved resource requirement, not a claimed memory reduction to 4 GiB. The short soak does not establish long-duration leak freedom or reliability.

![Measured local API memory and latency](figures/22_local_operations.png)

Recomputed criteria and source/schema bindings are in `raw/113_local_operations_summary.json`. All temporary API/proxy processes and test roles were cleaned up.

Recovery drills reset and blackhole dependency links without restarting the shared PostgreSQL/Ollama services. They check degraded health, safe 503 rejection, then the first DOC and SQL answers after restoring the same API's connection path. Another drill cuts one actual generation connection and requires conservative partial/abstention followed by a healthy answer. The runner kills only its own API during an active request, restarts it, and verifies both response types; the interrupted request is expected to fail and is not silently dropped from the evidence. A separate rate burst requires 429 and successful access after the 60-second window expires.

## Encrypted backup and isolated restore

`scripts/check_local_restore.py` exports a consistent repeatable-read snapshot from the populated local database. It dumps the full database, encrypts/decrypts it with AES-GCM and an ephemeral in-memory key, and verifies that changing the authentication tag is rejected. Only the authenticated decrypted dump is restored, into a newly created `nusalens_restore_*` database on the same local cluster. It compares counts and row-value multiset hashes of every public table, validates restored indexes, and checks a known indicator query. The original database is never overwritten.

The completed drill passed: all nine public tables matched their snapshot counts/value hashes, all 15 indexes were valid, and restore plus verification took 55.187 seconds. The authenticated dump was 342,626,096 bytes before encryption. The corrupted authentication tag was rejected and all owned temporary resources were removed. Raw evidence is `raw/103_local_backup_restore.json`. The restore/verification budget is five minutes and the snapshot comparison permits zero table-row/value differences. The temporary database and plaintext/encrypted temporary files are removed. This is an encryption and restore drill, not a retained backup service, off-host key management, cross-host disaster recovery or a rollback release rehearsal.

## Source-matched answer-quality regression

The frozen 120- and 40-question sets were rerun after the application changes. They remain exposed, agent-authored simulations, not blind holdouts or actual-user acceptance. All 160 answers, statuses, cited source/evidence contents, SQL statements, result rows and columns are identical to the previously reviewed versions (`raw/128_regression_comparison.json`). Timings and implementation identities are recorded separately. Explicit agent semantic annotations were checked against that content and bound to the exact new raw hashes; no labels were inferred from the serving completeness model.

| Measure | 120-question regression | 40-question confirmation regression |
|---|---:|---:|
| Required source-backed semantic claims | 68/70 (97.1%) | 24/24 (100%) |
| Complete numeric results and SQL filters correct | 54/54 | 18/18 |
| Expected partial flags | 20/20 | 5/5 |
| Expected safe abstentions | 16/16 | 5/5 |
| False partial warnings on complete document answers | 0/48 | 0/19 |
| Silently incomplete answers / material claims unsupported by cited evidence | 0 / 0 | 0 / 0 |
| Unhandled request errors | 0 | 0 |

Combined required-claim coverage is 92/94 (97.9%), with each cohort independently above 80%. The two unreturned required claims remain safe refusals: `doc-01a` abstains, and `hybrid-01` marks the answer partial while returning the verified numeric portion. Source-grounded review does not certify the entire corpus as factually correct.

The selected raw runs are `raw/105_release_after_queue.json` and `raw/106_confirmation_after_queue.json`, with explicit reviews `raw/107_release_after_queue_review.json` and `raw/108_confirmation_after_queue_review.json`. `raw/110_release_integrity.json` binds both unchanged runs to the application source, including a portable digest for source line-ending differences. The database restore is independently bound to migration definitions and the consistent data snapshot; changing a model batch size does not alter that restored database evidence.

## Final tests and evidence checks

The complete suite passed **236/236 tests in 117.01 seconds**, including all **47 original integration cases**. Evidence is `raw/109_full_suite_after_queue.xml`; the original case selection is `raw/94_integration_selection.json`. Added tests cover FIFO bounds, queue timeout/disconnect/cancellation, preload ordering, transient database errors and subsequent capacity reuse, accurate UI error messages, authenticated backup decryption/tamper rejection, and fail-closed operational/human-validation gates. Legitimate question overlap across different participants is retained; at least 30 distinct questions and ten distinct tasks per participant prevent repetition from replacing diversity. Null text is treated as missing evidence.

All **12 real loopback HTTP contract checks** passed (`raw/114_public_contract_after_queue.json`): non-default credentials at public startup, absent/invalid token rejection, oversized-body rejection, read-only SQL and bounded aggregate acceptance, write rejection, overload/capacity recovery, unavailable model/database rejection, restored healthy configuration, and temporary-role cleanup. This separate guard test deliberately uses one active slot and no waiting places to exercise immediate rejection; the two-active-job profile's performance is measured by the operational run above.

The isolated lightweight smoke command passed using cached packages with `uv --offline`, loading no serving models and starting no service. Consumed raw evidence hashes remained unchanged. Ruff and `git diff --check` passed; `uv lock --check --offline` confirmed the unchanged resolved package set and updated direct dependency metadata. The fact-coverage CLI gate returned 0, while the public-production CLI gate returned the expected 1 (`raw/112_verification_contract.json`).

The combined source-matched result is `raw/111_readiness_after_local_operations.json`. Local quality and operational PASS values remain distinct from actual-user and public-host NOT_MET values. None of the benchmark reviews are independent human acceptance.

## Actual-user acceptance

The participant guide is [USER_ACCEPTANCE.md](../docs/USER_ACCEPTANCE.md) and the nontechnical worksheet is [USER_SESSION_FORM.md](../docs/USER_SESSION_FORM.md). An empty private session is ready in `data/user_validation/session_05`; it is ignored by Git. No actual participants or answers have been invented (`raw/104_user_acceptance_preparation.json`: zero participants/questions, gate NOT_MET).

Recruit at least five target users with ten distinct original tasks each, at least 50 total and 30 distinct question wordings. Legitimate cross-participant repetitions are retained; each required route/status slice needs five distinct questions. Freeze their questions and consent before recording application answers. Capture every answer/error, collect participant usefulness/task-success ratings, and obtain two independent human source/factual/numeric reviews per answer. The verifier checks cohort/slice sizes, input/capture/review bindings, coverage, numeric alignment, partial/abstention behavior, task success and latency. Missing or automated labels cannot pass. Human identity and origin remain attestations; the tool cannot authenticate them. This is answer acceptance, not a direct UI usability study.

## Reproduction and remaining gate

Use the populated local stack and cached models. Run performance work sequentially to avoid unrelated model/CPU contention. Preserve failed/earlier files by choosing new output names:

```powershell
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
$env:PYTHONUTF8='1'
.\.venv\Scripts\python.exe scripts/check_local_operations.py --protocol eval/local_operations_v5.json --out reports/raw/new_local_operations.json
.\.venv\Scripts\python.exe scripts/check_local_restore.py --out reports/raw/new_local_restore.json
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/verify_evaluation.py --require-fact-coverage-target
```

`scripts/verify_local_operations.py` recomputes the operational gate from the selected final raw run, including complete five-user rows, overload groups, nominal responses, process-tree CPU/memory, recovery replies and restore manifests. It does not accept a bare `passed:true` in place of those measurements. The selected release artifacts are listed in `eval/release_evidence_v12.json`.

Even a local PASS leaves actual-user acceptance, external DNS/HTTPS, target-host load/soak and dependency recovery, off-host backup/key retention, source/configuration rollback and live monitoring unverified. Those must be completed in their real environment; no deployment has been performed here.
