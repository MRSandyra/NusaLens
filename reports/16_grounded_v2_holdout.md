# Phase 16: Extractive Synthesis Holdout

## Purpose

Phase 15 showed that the generative synthesizer could deny facts already present in retrieved passages. This phase evaluates the deterministic extractive candidate (`v6`) on a fresh 12-item holdout, with six DOC and six HYBRID questions on topics separate from the development pilot. The holdout was not used to tune the candidate.

The review checks each manually written atomic claim against the answer and the evidence retrieved by the live pipeline. HYBRID numeric claims are also checked against executed SQL rows. No lexical proxy or LLM judge is used. A materially unrelated or misattributed assertion is flagged as unsupported in the context of the asked question, even if it came from an unrelated retrieved passage.

## Run

```powershell
$env:DB_PORT = "55491"
docker compose up -d
python scripts/phase15_e2e_grounded_eval.py --versions v6 --dataset eval/grounded_v2_holdout.jsonl --out reports/raw/16_grounded_v2_holdout.json
python scripts/score_grounded_v2.py reports/raw/16_grounded_v2_holdout.json
```

The runner executed live routing, retrieval, text-to-SQL, and synthesis against the local Postgres database and `qwen3:4b` runtime (v6 itself does not call the generator). It stored a checkpoint after every answer. Manual annotations are in the raw JSON artifact.

## Results

| Metric | v6 holdout |
|---|---:|
| Required claims present and supported | 24/31 (77.4%) |
| Items fully complete and grounded, with no unsupported contextual claim | 6/12 (50.0%) |
| Items containing an unsupported or materially misattributed claim | 5/12 |
| Route accuracy | 12/12 (100%) |
| Expected evidence chunk retrieved in top 8 | 11/12 (91.7%) |
| HYBRID SQL value accuracy | 6/6 (100%) |

The claim-coverage target is at least 80%; v6 misses it by 2.6 percentage points. It fixes the maternal-mortality indicator selection seen in Phase 15 and returns all six expected SQL values in this run. Retrieval still misses the Stetoskop evidence for `holdout-hybrid-002`, whose answer consists of unrelated budget and university material. The expected chunk was retrieved for `holdout-doc-002`, but the answer also appends unrelated claims about the penis and telescope. The Malta climate questions show another synthesis-selection failure: the DOC answer omits both requested specifics, while the HYBRID answer includes the sea-temperature fact but not the annual 75% humidity fact.

The extractive candidate does not invent free-form prose in these cases, but its sentence selection can combine passages from unrelated retrieved documents. That creates relevance and attribution errors. The holdout contains only 12 positive DOC/HYBRID questions; it does not evaluate abstain recall, broader user phrasing, or performance on a larger production-like distribution.

## Decision

**Production gate remains NOT MET. Do not promote v6 or claim the 80% target is met.** The fresh holdout result is 77.4% supported claim coverage, and only half of its answers are complete and grounded without a materially unsupported or misattributed assertion. Keep the project labeled as a research prototype.

The next iteration should preserve the explicit-indicator SQL correction, improve retrieval filtering and sentence selection so each excerpt remains tied to the requested entity and all parts of the question, and test abstention separately. Reconsider the gate only after a larger, non-template holdout reaches at least 80% supported claims with no material unsupported claims and acceptable abstain recall.

Fixture: `eval/grounded_v2_holdout.jsonl`. Full per-item answers, retrieval IDs, SQL rows, and manual review: `reports/raw/16_grounded_v2_holdout.json`.
