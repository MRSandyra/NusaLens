# NusaLens

NusaLens is a local research assistant for Indonesian public-policy analysts preparing evidence-backed country briefs. It helps them answer questions in Indonesian that combine socioeconomic figures—such as poverty, inequality, or population trends—with concise background context, using World Bank indicators and indexed Wikipedia articles. Each answer exposes its citations and SQL, and returns an honest "I don't know" when the available evidence is insufficient.

> **Primary limitation — not production-ready:** recorded end-to-end fact coverage is **68.6%**, below the project's **80%** production target. Retrieval/routing and abstention results do not compensate for this evidence-coverage gap. Do not use generated answers for real policy decisions without independently checking the cited evidence. See [Verification](#verification) and [Limitations and next steps](#limitations-and-next-steps).

![NusaLens UI: SQL route with trend chart](reports/figures/11_ui_sql.png)

More screenshots: [DOC route with citations](reports/figures/11_ui_doc.png), [ABSTAIN route](reports/figures/11_ui_abstain.png).

## Problem

Public data about Indonesia is split across a structured numeric source (World Bank indicators) and unstructured document text (Wikipedia articles), and answering a real question often needs both at once ("summarize X, then give me the latest figure for Y"). A single LLM asked to answer directly, with no retrieval or SQL execution, has no way to get either of these right: it has no access to the numbers, and it will not reliably say "I don't know" instead of inventing a plausible-sounding one.

## Solution

A fast rule-based router (falls back to a local LLM only for phrasing it cannot classify by pattern) sends each question to text-to-SQL, hybrid document retrieval, or both concurrently; a local LLM synthesizes an answer from the returned evidence, and the response carries the source chunks, SQL, and confidence separately. An abstain gate blocks a response when the evidence is empty or low-confidence rather than letting the model guess. Every component runs locally: Postgres with pgvector, Ollama for generation, and a fine-tuned local embedding model, no paid API calls anywhere in the pipeline.

## Measured results

Every number below traces to a report file; see `reports/14_portfolio.md` for the full traceability table.

| Metric | Result | Source |
|---|---|---|
| Retrieval gain, production config (`rrf_rerank_exp`, stock embedding) | nDCG@10 0.390 (dense only) to 0.630 (full pipeline), +61.5% | `reports/05_hybrid_search.md` |
| Retrieval gain, fine-tuned embedding measured (not yet deployed) | nDCG@10 0.646, +65.6% over the dense baseline | `reports/06_finetune_embedding.md` |
| Text-to-SQL execution accuracy | 100% (35/35), reconfirmed on the full 120-item end-to-end run | `reports/07_text2sql.md`, `reports/09_e2e.md` |
| Routing accuracy, full pipeline | 99.2% (119/120) | `reports/09_e2e.md` |
| Abstain recall (the safety-critical metric) | 100% (15/15) | `reports/09_e2e.md` |
| Groundedness on answered items | 68.6% (`fact_coverage`) / 40.6% (LLM judge), against an 80% target, root cause identified | `reports/09_e2e.md` |
| Follow-up synthesizer prompt trial | v4 evidence-verification instruction: 57.1% fact coverage, unchanged from v1; abstain recall remains 0% | `reports/raw/08_synth_eval_v4.json` |
| Follow-up judge trial | v5 two-call evidence analysis then boolean decision: 55% agreement, below v3's 60% | `reports/raw/08_judge_calibration_v5.json` |
| End-to-end latency, p95 | 44.5 s overall; 4.0 s for SQL-only, 36 ms for a correctly abstained question | `reports/09_e2e.md` |
| Test coverage (recorded pre-audit run) | 70% on `src/nusalens/`, 98 tests passing | `reports/raw/13_coverage.txt` |
| Full pipeline reproducibility | 1980 s (33 min) from `setup` through `test` | `reports/13_quality.md` |

Groundedness is the one target not met, and that is reported here rather than hidden: the synthesizer sometimes denies a fact that is sitting verbatim in its own top-ranked retrieved chunk. Three prompt iterations, including v4's explicit evidence-verification instruction, did not fix it. The local judge also remains below its 70% calibration target after a two-call v5 trial. Root cause and experiments are in `reports/09_e2e.md`, `reports/raw/08_synth_eval_v4.json`, `reports/raw/08_judge_calibration_v5.json`, and `docs/DECISIONS.md` (D15, D16, D19).

**Recommendation:** The 68.6% fact-coverage result means NusaLens is not ready to deploy as-is for real policy queries; first replace or constrain the current generative synthesis step—using extractive answer selection or a stronger synthesis model—and validate that fact coverage meets the 80% target without reducing abstain recall.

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
    GATE -->|no| SYN["Synthesizer (local LLM)<br/>versioned prompt, citations"]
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

This validates CLI import/help, checked-in config and active prompts, stored evaluation artifacts, and representative API failure states. It hashes the two consumed evaluation artifacts before and after verification and fails if either changes. It does not start Docker, contact Ollama, load a model, read a dataset, rerun a benchmark, or turn the production gate into a passing result. Its successful result must still report fact coverage 68.6% and `production_gate: NOT_MET`.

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

`make verify` (or `uv run python scripts/verify_evaluation.py`) reads the checked-in evaluation artifacts and prints one JSON summary for retrieval, routing, abstention, and evidence coverage. It does not rerun a benchmark or change metrics. Add `--require-fact-coverage-target` to `uv run python scripts/verify_evaluation.py` when a non-zero exit is required for the 80% fact-coverage gate.

Once health is `OK`, start the API and Streamlit UI with `make serve`, then ask a question. The UI reports an actionable unavailable/degraded state when Ollama is down, migrations are pending, or the retrieval index is empty; it labels insufficient evidence as an abstention rather than an answered result.

Run `make test-unit` for offline tests, and `make test-integration` only after `make bootstrap`; the latter fails fast with a dependency summary instead of producing misleading database/model connection failures. CI runs the offline unit suite and safe HTTP integration tests (no external service or model), while the full local integration suite remains an explicit post-bootstrap check.

Full demo script with more questions and what to show: `docs/DEMO.md`.

## Verification

```bash
make verify
```

The recorded artifact summary currently reports the `rrf_rerank_exp` retrieval configuration, routing accuracy, abstain recall, and document/hybrid fact coverage. It explicitly sets `production_gate` to `NOT_MET` until fact coverage reaches the 80% target in a newly run benchmark. This is a report of stored evidence, not a new benchmark claim.

For a fast, no-service review of the same evidence plus config/CLI/failure-state checks, run `make smoke`. CI runs this exact Make target on Windows and Linux (installing GNU Make on the Windows runner); the heavier quality suite remains Linux-only because it installs the complete ML dependency set.

## Limitations and next steps

- Groundedness is below target (above). The three prompt iterations tested so far did not improve it: v2's required citations were rarely produced, v3 over-abstained, and v4's evidence-verification instruction matched v1 at 57.1% fact coverage with 0% abstain recall. A non-prompt intervention, such as extractive answer selection or a stronger synthesis model, is required (`reports/raw/08_synth_eval_v4.json`).
- The local judge is not a release gate: the best calibrated prompt is v3 at 60% agreement against hand labels, below the 70% target; the two-call v5 trial regressed to 55% (`reports/raw/08_judge_calibration_v5.json`).
- The fine-tuned embedding column (`embedding_ft`) measurably beats the stock embedding through the full pipeline (0.646 vs 0.630 nDCG@10, `reports/06_finetune_embedding.md`) but is not yet the serving default; switching `dense_embedding_column` is a one-line config change once groundedness is fixed first, so the gain is not wasted on ungrounded answers.
- DOC/HYBRID latency (31 to 46 s p95) is dominated by local LLM generation (`qwen3:4b`) and CPU reranking; Phase 13 cut reranking latency roughly in half (`reports/13_quality.md`) but a full end-to-end rerun under the new defaults was not repeated given time budget.
- The rule-based router is near-perfect on this project's templated golden set (99.2%) but its LLM fallback alone measures 62.5% on the same set; real free-form user phrasing outside the templates would lean on that weaker path more than the golden-set number suggests (`docs/DECISIONS.md` D17).
- Satu Data Indonesia (S3) and the BPS web API are not wired into the retrieval index; S3 was scoped out, BPS was excluded entirely (bot-protected, `reports/01_data_inventory.md`).

## License and data source attribution

Code: MIT, see `LICENSE`. Data sources: World Bank Indicators API (CC BY 4.0), Indonesian Wikipedia via `wikimedia/wikipedia` (CC BY-SA 4.0), TyDiQA Indonesian gold-passage subset (Apache-2.0, used only as a phrasing reference for golden-set construction). Full source table with access method and exact row counts: `reports/01_data_inventory.md`.
