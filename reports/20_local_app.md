# Local application fixes

## What changed

- Answers now include a structured `status`: `answered`, `partial`, or `abstained`. The API and MCP return this status; the existing `abstained` boolean remains compatible with older clients.
- DOC/HYBRID responses include `evidence_chunks` containing the exact cited text, IDs and source metadata from that request. Source lists are restricted to cited documents. The UI no longer runs a new search to populate its evidence panel.
- API questions and search queries are trimmed before validation; whitespace-only questions are rejected before dependency/model work.
- UI requests share authentication and consistent network/validation/overload error handling. Trend-query literals correctly escape quotes, and numeric trend values are cleaned and sorted before plotting.
- The default local database host and environment example use `127.0.0.1`. On this Windows/Docker setup, `localhost` took 5 seconds per connection due to IPv6 fallback, versus 0.016 seconds over IPv4. The local environment was updated accordingly; SQL validation remains unchanged.
- The UI has a compact centered reading layout, examples, an explicit question form, readable service states, structured partial warnings, source/evidence panels, answer downloads, and bounded session history. Developer deployment controls are hidden in viewer mode.
- Tests expecting historical prompt defaults now reflect the configured v11 synthesizer and the actual YAML version files. These are stale test expectations, not a new fact-coverage measurement.

## Verification

The offline suite reports **99 passed, 47 integration tests deselected**. This includes focused tests for API response evidence/status, authenticated client requests, overload/validation messages, SQL quote escaping, and Streamlit interactions. Raw output is recorded in `reports/raw/54_local_app_tests.xml`.

Four separate checks against the running local database/model stack pass: SQL, DOC, HYBRID, and a genuine partial-answer request. The whitespace-only API request returns 422. The authenticated trend request returns 13 data points in 2.172 seconds. Route/status/evidence details are in `reports/raw/53_local_app_checks.json`. These checks do not replace the full deselected integration suite or constitute a new semantic benchmark.

The rendered UI was checked at desktop width 1440 and mobile width 390, including a real document answer, its evidence panel, the input form, and a rendered SQL trend chart. The browser check waits for the actual chart canvas/SVG before capturing it. The mobile page has no horizontal overflow. Captures are in `reports/figures/20_ui_*`. Ruff and `git diff --check` also pass.

The stored benchmark artifacts remain unchanged. This work fixes local application behavior and presentation; public release readiness is not being reassessed here.

## Run locally

```powershell
.\.venv\Scripts\python.exe -m nusalens.cli serve
```

The existing local database, populated index and Ollama models must be running. The launcher binds API and UI to loopback. A temporary review instance uses UI port 8517 and API port 8017.
