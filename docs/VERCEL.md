# Vercel API deployment

Select the FastAPI preset with the repository root as Root Directory. Keep the detected build command and output settings. The exported application is configured in `pyproject.toml` as `src.nusalens.api.app:app`.

## Python and frozen dependencies

Commit `.python-version`, `pyproject.toml`, and `uv.lock` together. The pin selects Python 3.12; the project supports Python 3.11 and 3.12. Vercel's frozen sync must use the updated lockfile, not the earlier `==3.11.*` lock.

Linux installations use PyTorch CPU wheels. Windows retains the existing CUDA 12.8 source. Linux GPU training needs a separate CUDA dependency configuration; the Linux deployment profile is intended for CPU serving. The unused llama-cpp experiment is optional and can be installed locally with `uv sync --extra llama`; it is not required by the FastAPI application.

`.vercelignore` excludes local environments, secrets, datasets, model artifacts, reports, tests and training files. Source code, config, prompts and packaged migrations remain available. Installed-wheel configuration lookup resolves these project resources from the working directory rather than from site-packages.

## Function bundle size

The reported Vercel build installs the Python 3.12 dependencies, then fails with a 1395.71 MB function bundle against the standard 500 MB Python limit. Excluding repository data does not remove required installed ML libraries.

The user's actual dashboard rejects `VERCEL_SUPPORT_LARGE_FUNCTIONS` as invalid and presents its value as system-populated. The previously suggested variables must be removed from the pending form. Large Functions is described in Vercel's public documentation, but its availability and activation cannot be assumed for this project. Provider confirmation is needed before retrying that route. This workspace has not enabled it or established a working dashboard/CLI bypass.

Until Vercel confirms a larger allowance, the observed project limit remains 500 MB. No application setting or local environment file overrides that host-enforced limit.

If the project cannot use Large Functions, the full local ML pipeline must run outside the 500 MB function, with a lightweight Vercel API/frontend calling that backend. That requires a reachable backend endpoint and credentials; the current application must not remove Torch or other required inference libraries just to make the build pass.

The alternative architecture to implement is:

```mermaid
flowchart LR
    User[Client] --> Vercel[Lightweight Vercel UI/API]
    Vercel --> Backend[Authenticated NusaLens ML backend]
    Backend --> DB[Postgres and indexed data]
    Backend --> Ollama[Model service]
```

This split is a proposed fallback, not an implemented or deployed proxy. It requires an external backend host, its HTTPS endpoint and credentials, a runtime-only Vercel dependency profile, and end-to-end verification before release. There is no external backend endpoint configured in this workspace.

Reference: [Vercel Large Functions and build output analysis](https://vercel.com/docs/functions/limitations#large-functions).

## Runtime services

Vercel serves the API, while the Streamlit demo remains separate. Set real external database and model-service endpoints in the Vercel environment; `localhost` points to the function itself. For public access, set `API_PUBLIC_MODE=true`, a unique `API_KEY` of at least 32 characters, and non-development database credentials. Keep model endpoints private/authenticated through an appropriate network boundary.

This change does not provision a database, an Ollama service, indexed source data, or model caches. ML dependencies still form a large Python function; inspect the actual Vercel build output for the project's function-size allowance and Large Functions availability.

## Checks performed

- Python 3.12 lockfile validation passes.
- Frozen non-editable dependency planning for Linux x86-64 passes without CUDA/NVIDIA or llama-cpp packages.
- The offline smoke check passes on Python 3.12.
- A wheel installed without editable mode on Python 3.12 imports the configured FastAPI entrypoint and resolves configuration and prompt files.

The Linux check is an installation dry run, not a completed Linux dependency installation or a successful Vercel deployment. A remote Vercel build has not been run from this workspace.

References: [Python versions and dependencies](https://vercel.com/docs/functions/runtimes/python), [FastAPI entrypoint configuration](https://vercel.com/docs/frameworks/backend/fastapi#exporting-the-fastapi-application).
