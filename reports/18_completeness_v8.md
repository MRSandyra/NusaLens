# Phase 18: Explicit Partial Answers and a New Holdout

> Historical v8 evidence. Phase 19 corrects the false warnings, activates v11, and separates the measured quality gate from the still-unmet public production gate. See [Phase 19](19_public_readiness.md).

## Result and release scope

The seven previously silent incomplete cases are resolved: every previously missed reference fact is now present in the returned evidence excerpts. Including the eighth case that was already flagged, the regression review is 8/8 complete, covering 20/20 claims. The historical microorganism reference contained an additional cell-count claim not explicitly requested by the question; it is preserved and noted rather than silently changing the historical score.

Active synthesizer v8 preserves the opening context of the requested article (up to five complete sentences), then supplements it with selected evidence. A separate conservative check lists aspects whose completeness cannot be established. Such responses begin with `Jawaban parsial:`, retain their evidence and verified SQL, set `abstained=true`, and cap confidence at 0.4. The UI displays `Parsial` rather than implying the answer is complete.

| Verification | Measured result |
|---|---:|
| Previously silent cases resolved | 7/7 |
| All prior incomplete-case regressions | 8/8 complete; 20/20 claims |
| New final holdout factual claims | 25/25 (100%) |
| New final holdout complete answers | 10/10 |
| New final route / gold evidence | 10/10 each |
| New final HYBRID SQL query / value | 5/5 each |
| Material unsupported claims found in manual review | 0 |
| Controlled missing-evidence cases disclosed | 16/16 |
| Out-of-scope abstention gate | 15/15 |
| Conservative flags on manually complete final answers | 4/10 |
| Focused automated contract checks | 6 passed |

The defined factual and completeness-disclosure gate passes for these measured cases. **This does not establish unrestricted production readiness.** Four complete answers still trigger conservative warnings, the completeness check uses lexical evidence rather than a semantic proof, and this is a small curated evaluation. Broad deployment needs representative user questions and a measured acceptance target for false partial warnings. The system is configured with v8 for bounded use while exposing these limits.

## Benchmark separation

The first new dataset, `eval/grounded_v9_holdout.jsonl`, became a development check when it exposed overly conservative definition warnings. Its initial run remains in `reports/raw/36_grounded_v9_holdout_v8.json`; it is not the final release evidence.

After correcting definition handling, numeric-answer checks, and detection of missing HYBRID SQL evidence, the final dataset `eval/grounded_v10_holdout.jsonl` was frozen before the live run. Its SHA-256 is `05e62dff0e26eba58df941dc53fcae1e6655968bdeadbe77f4d377382e98dda4`. It contains five previously unused article leads (Resistor, Transformator, Republik, Monarki, Antropologi), each asked once as DOC and once as HYBRID. Claims were authored before running synthesis and checked manually against the returned extracts and SQL. No synthesis tuning followed this final run.

These ten questions contain only five independent article topics; the DOC and HYBRID forms share document facts, and all five HYBRID items use the same Population/2020 query. They do not provide ten independent topic trials or broad SQL coverage. The previous 40-question v8 dataset remains historical evidence for v7, not a current full-pipeline score for v8.

The 16 controlled missing-evidence cases are synthesis-only checks with supplied excerpts, separately reported from live routing/retrieval/SQL. They demonstrate disclosure of omitted accuracy, inventor, date, index, area, factory-location, arsenic, and tuition facts; they do not prove detection for every semantic omission. The eight old regressions replay stored retrieval IDs against the local database and are not a fresh retrieval benchmark.

## Evidence and reproduction

- Final live answers, SQL, and manual claim labels: `reports/raw/38_grounded_v10_holdout_v8.json`.
- Final controlled cases and old-case regressions: `reports/raw/39_completeness_v8_final.json`.
- Out-of-scope live run: `reports/raw/40_abstain_gate_v8_final.json`.
- Candidate development diagnostics: `reports/raw/36_grounded_v9_holdout_v8.json` and `reports/raw/37_completeness_v8.json`.

```powershell
.\.venv\Scripts\python.exe scripts/verify_evaluation.py --require-production-gate
.\.venv\Scripts\python.exe scripts/offline_smoke.py
.\.venv\Scripts\python.exe -m pytest tests/test_synthesis_completeness.py -q
```

The verifier recomputes the stored factual scores and completeness criteria. The smoke check hashes consumed artifacts before and after reading them. These commands preserve the benchmark outputs. No deployment or external publication was performed.
