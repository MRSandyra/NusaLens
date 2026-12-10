# NusaLens

NusaLens is a local research assistant for Indonesian public-policy analysts preparing evidence-backed country briefs. It helps them answer questions in Indonesian that combine socioeconomic figures—such as poverty, inequality, or population trends—with concise background context, using World Bank indicators and indexed Wikipedia articles. Each answer exposes its citations and SQL, and returns an honest "I don't know" when the available evidence is insufficient.

> **Public production gate: NOT MET.** Public internet deployment is the intended target. The application now has authenticated public mode, bounded requests, and improved partial-answer handling, with a larger 90-question evaluation. There is no staging host or domain yet; HTTPS, external load/recovery, and actual-user validation remain unverified. See [Phase 19](reports/19_public_readiness.md) and [public deployment requirements](docs/PUBLIC_DEPLOYMENT.md).

![NusaLens UI: SQL route with trend chart](reports/figures/11_ui_sql.png)

More screenshots: [DOC route with citations](reports/figures/11_ui_doc.png), [ABSTAIN route](reports/figures/11_ui_abstain.png).

## Problem

Public data about Indonesia is split across a structured numeric source (World Bank indicators) and unstructured document text (Wikipedia articles), and answering a real question often needs both at once ("summarize X, then give me the latest figure for Y"). A single LLM asked to answer directly, with no retrieval or SQL execution, has no way to get either of these right: it has no access to the numbers, and it will not reliably say "I don't know" instead of inventing a plausible-sounding one.

## Solution

A fast rule-based router (with a local LLM fallback for phrasing it cannot classify by pattern) sends each question to text-to-SQL, hybrid document retrieval, or both concurrently. The active v11 synthesizer selects answer sentences deterministically from returned evidence; text-to-SQL and router fallback use the local LLM. Responses carry source chunks, SQL, and confidence separately. An abstain gate blocks responses when evidence is empty or insufficient. Every component runs locally: Postgres with pgvector, Ollama, and a fine-tuned local embedding model, with no paid API calls.

## Measured results

Every number below traces to a report file; see `reports/14_portfolio.md` for the full traceability table.

| Metric | Result | Source |
|---|---|---|
| Retrieval gain, production config (`rrf_rerank_exp`, stock embedding) | nDCG@10 0.390 (dense only) to 0.630 (full pipeline), +61.5% | `reports/05_hybrid_search.md` |
| Retrieval gain, fine-tuned embedding measured (not yet deployed) | nDCG@10 0.646, +65.6% over the dense baseline | `reports/06_finetune_embedding.md` |
| Text-to-SQL execution accuracy | 100% (35/35), reconfirmed on the full 120-item end-to-end run | `reports/07_text2sql.md`, `reports/09_e2e.md` |
| Routing accuracy, historical Phase 9 full pipeline | 99.2% (119/120) | `reports/09_e2e.md` |
| Abstain recall, historical Phase 9 full pipeline | 100% (15/15) | `reports/09_e2e.md` |
| Groundedness, historical Phase 9 run | 68.6% (`fact_coverage`) / 40.6% (LLM judge), below the later manually reviewed target | `reports/09_e2e.md` |
| Groundedness, manually reviewed 12-item full-pipeline pilot | 38.9% (14/36 claims); 8.3% (1/12) fully complete and grounded, v1 and v5 | `reports/15_grounded_v2.md` |
| Historical deterministic extractive v6, fresh 12-item holdout | 77.4% (24/31 claims); 50% (6/12) fully complete and grounded; production target missed | `reports/16_grounded_v2_holdout.md` |
| Historical v7, fresh 40-item holdout | 92% (92/100 claims); 32/40 complete | `reports/17_grounded_v8.md` |
| Historical v8, new five-topic paired holdout | 25/25 supported claims; 10/10 complete; 4/10 conservative warnings | `reports/18_completeness_v8.md` |
| Historical v8 route / gold evidence / HYBRID SQL | 10/10 / 10/10 / 5/5 query and values | `reports/18_completeness_v8.md` |
| Historical v8 incomplete evidence / out-of-scope abstention | 16/16 controlled disclosure checks / 15/15 live abstentions | `reports/18_completeness_v8.md` |
| Current v11, 90-question regression benchmark | 232/232 source-linked phrase checks; 90/90 routes; 40/40 SQL; zero false partial flags on 60 reference-complete document answers | `reports/19_public_readiness.md` |
| Current v11 missing-evidence disclosure / out-of-scope abstention | 40/40 controlled synthesis cases / 10/10 end-to-end safety cases | `reports/19_public_readiness.md` |
| Public-access and answer contract checks | 27 passed; public production gate remains NOT MET | `reports/raw/47_public_contract_checks.xml`, `docs/PUBLIC_DEPLOYMENT.md` |
| Routing / expected source retrieval / HYBRID SQL on holdout | 100% (12/12) / 91.7% (11/12) / 100% (6/6) | `reports/16_grounded_v2_holdout.md` |
| Follow-up synthesizer prompt trial | v4 evidence-verification instruction: 57.1% fact coverage, unchanged from v1; abstain recall remains 0% | `reports/raw/08_synth_eval_v4.json` |
| Follow-up judge trial | v5 two-call evidence analysis then boolean decision: 55% agreement, below v3's 60% | `reports/raw/08_judge_calibration_v5.json` |
| End-to-end latency, p95 | 44.5 s overall; 4.0 s for SQL-only, 36 ms for a correctly abstained question | `reports/09_e2e.md` |
| Test coverage (recorded pre-audit run) | 70% on `src/nusalens/`, 98 tests passing | `reports/raw/13_coverage.txt` |
| Full pipeline reproducibility | 1980 s (33 min) from `setup` through `test` | `reports/13_quality.md` |

Earlier prompt and v6 attempts missed the target; v7 cleared claim coverage but left seven silent partial answers. v8 resolved those cases but over-flagged complete answers. Active v11 corrects those warnings and the topic-selection failure found during larger evaluation. Current evidence and metric limits are in `reports/19_public_readiness.md`. The local judge remains below its calibration target and is not used to certify readiness.

**Recommendation:** v11 passes the larger measured regression checks for bounded local/pilot use. Public rollout still requires actual-user semantic validation and verified staging HTTPS, load/recovery, backup and monitoring. The authored 90-question benchmark is not evidence of those deployment conditions.

## Architecture

```mermaid
flowchart TD
    Q["Question (Indonesian)"] --> R["Router: fast rules first, LLM fallback"]
    R -->|SQL| T2S["Text-to-SQL agent<br/>entity resolution, EXPLAIN cost check,<br/>read-only role, 5s statement timeout"]
    R -->|DOC| HR["Hybrid retrieval<br/>dense (pgvector HNSW) + sparse (tsvector)<br/>RRF fusion, cross-encoder rerank"]
    R -->|HYBRID| CONC["asyncio.gather: SQL and retrieval concurrently"]
    R -->|ABSTAIN| ABSTAIN1["Abstain, no LLM call"]
    CONC --> T2S
    CONC --> HR
    T2S --> GATE{"Evidence empty\nor low-confidence?"}
    HR --> GATE
    GATE -->|yes| ABSTAIN2["Abstain, cite what was searched"]
    GATE -->|no| SYN["Synthesizer v11<br/>evidence context, partial-answer disclosure"]
    SYN --> ANS["Answer: summary, citations, SQL, confidence"]
    ABSTAIN1 --> ANS
    ABSTAIN2 --> ANS
    ANS --> API["FastAPI"]
    ANS --> MCP["MCP server, 6 tools"]
    API --> UI["Streamlit UI"]
```

Detailed flow, data schema, and sequence diagram: `docs/ARCHITECTURE.md`.

## Quickstart

There are two intentionally separate paths:

- **Offline review smoke:** Python 3.11, [uv](https://docs.astral.sh/uv/), and GNU Make (or the equivalent `uv` command below). It needs no Docker, Ollama, model, or dataset. The first run may access the package index only to obtain the small, direct, version-pinned smoke dependencies if they are absent from the local uv cache.
- **Full local runtime:** Python 3.11, uv, Docker Compose, Ollama, GNU Make (optional), reliable network access, and enough free disk/RAM for Postgres, downloaded datasets, two Ollama models, embedding/reranker weights, and generated indexes. Plan for **at least 20 GB free disk and 16 GB RAM**; CPU-only indexing works but is slow. These are planning minima, not a performance guarantee—measure the downloads and memory use on the target machine before relying on them.

Generated data, model weights, indexes, `.env`, and caches are intentionally ignored by Git. `make` refers to GNU Make; on Windows use a GNU Make installation (PowerShell users can use the native bootstrap script instead).

### Lightweight, offline review

```bash
make smoke
# equivalent without Make:
uv run --no-project --with typer==0.27.2 --with pydantic==2.13.5 --with pydantic-settings==2.15.0 --with pyyaml==6.0.3 --with httpx==0.28.1 --with fastapi==0.142.1 --with "psycopg[binary]==3.3.6" python scripts/offline_smoke.py
```

This validates CLI/config, the active deterministic synthesizer, stored benchmark evidence, and API dependency-failure handlers. It hashes consumed artifacts before and after verification. A successful smoke check preserves the distinction between measured quality and public production readiness; it does not rerun a benchmark or approve public deployment.

### Full local runtime

PowerShell on Windows:

```powershell
Copy-Item .env.example .env
.\scripts\bootstrap.ps1
```

macOS/Linux, or Windows with GNU Make:

```bash
cp .env.example .env
make bootstrap
```

`bootstrap.ps1` / `make bootstrap` performs the reproducible local setup in this order: installs locked Python dependencies, starts Postgres, downloads the two Ollama models and Hugging Face embedding/reranker models, applies migrations, ingests the World Bank and Indonesian Wikipedia sources, seeds the warehouse, generates embeddings/indexes (CPU is supported), and checks health. Start the Ollama service first (`ollama serve`) if it is not already running.

To run the same stages separately, which is useful after an interrupted large download:

```bash
make setup       # Python environment + Postgres
make models      # Ollama + Hugging Face model downloads
make migrate
make ingest      # downloads/generates data/gold/*.parquet
make seed
make index       # generates data/gold/chunks.parquet and DB vectors
```

```bash
make health
```
```bash
make verify
```

`make verify` (or `uv run python scripts/verify_evaluation.py`) reads the checked-in evaluation artifacts and prints a JSON summary for retrieval, the latest holdout, and abstention. It does not rerun a benchmark or change metrics. Add `--require-production-gate` for a non-zero exit if any stored release criterion fails.

Once health is `OK`, start the API and Streamlit UI with `make serve`, then ask a question. The UI reports an actionable unavailable/degraded state when Ollama is down, migrations are pending, or the retrieval index is empty; it labels insufficient evidence as an abstention rather than an answered result.

Run `make test-unit` for offline tests, and `make test-integration` only after `make bootstrap`; the latter fails fast with a dependency summary instead of producing misleading database/model connection failures. CI runs the offline unit suite and safe HTTP integration tests (no external service or model), while the full local integration suite remains an explicit post-bootstrap check.

Full demo script with more questions and what to show: `docs/DEMO.md`.

## Verification

```bash
make verify
```

The current public evaluation is reported by `scripts/verify_public_readiness.py`. It distinguishes source-linked reference phrase checks from semantic fact coverage and reports the missing staging and actual-user evidence. `--require-public-ready` exits nonzero while those requirements are unverified. Historical v8 manual claim scores are retained in `reports/18_completeness_v8.md`; current evidence and provenance are in `reports/19_public_readiness.md`.

For a fast, no-service review of the same evidence plus config/CLI/failure-state checks, run `make smoke`. CI runs this exact Make target on Windows and Linux (installing GNU Make on the Windows runner); the heavier quality suite remains Linux-only because it installs the complete ML dependency set.

## Limitations and next steps

- Historical v5 and v6 experiments scored 38.9% and 77.4% respectively; v6 was below target and had only 6/12 complete answers. The historical v7 result and gate status are recorded separately in `reports/17_grounded_v8.md`.
- v11 resolves the four historical false warnings and has zero such warnings on 60 reference-complete document answers in the larger regression run. These are authored, exposed questions rather than actual-user blind validation; public deployment evidence is still missing (`reports/19_public_readiness.md`).
- The local judge is not a release gate: the best calibrated prompt is v3 at 60% agreement against hand labels, below the 70% target; the two-call v5 trial regressed to 55% (`reports/raw/08_judge_calibration_v5.json`).
- The fine-tuned embedding column (`embedding_ft`) measurably beats the stock embedding through the full pipeline (0.646 vs 0.630 nDCG@10, `reports/06_finetune_embedding.md`) but is not yet the serving default; switching `dense_embedding_column` is a one-line config change once groundedness is fixed first, so the gain is not wasted on ungrounded answers.
- DOC/HYBRID latency (31 to 46 s p95) is dominated by local LLM generation (`qwen3:4b`) and CPU reranking; Phase 13 cut reranking latency roughly in half (`reports/13_quality.md`) but a full end-to-end rerun under the new defaults was not repeated given time budget.
- The rule-based router is near-perfect on this project's templated golden set (99.2%) but its LLM fallback alone measures 62.5% on the same set; real free-form user phrasing outside the templates would lean on that weaker path more than the golden-set number suggests (`docs/DECISIONS.md` D17).
- Satu Data Indonesia (S3) and the BPS web API are not wired into the retrieval index; S3 was scoped out, BPS was excluded entirely (bot-protected, `reports/01_data_inventory.md`).

## License and data source attribution

Code: MIT, see `LICENSE`. Data sources: World Bank Indicators API (CC BY 4.0), Indonesian Wikipedia via `wikimedia/wikipedia` (CC BY-SA 4.0), TyDiQA Indonesian gold-passage subset (Apache-2.0, used only as a phrasing reference for golden-set construction). Full source table with access method and exact row counts: `reports/01_data_inventory.md`.
