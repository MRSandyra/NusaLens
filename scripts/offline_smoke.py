"""Validate the lightweight, read-only NusaLens review surface.

This intentionally does not start Docker, contact Ollama, load models, read datasets, or rerun
benchmarks.  It checks that the CLI can be imported, checked-in YAML configuration is coherent,
stored evaluation evidence is readable and remains byte-for-byte unchanged, and API dependency
failure states fail closed.
"""
from __future__ import annotations

import contextlib
import asyncio
import hashlib
import importlib.util
import io
import json
import sys
from pathlib import Path
from unittest.mock import patch

import httpx
from typer.testing import CliRunner
import yaml


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

EVIDENCE_PATHS = (
    ROOT / "reports" / "raw" / "05_retrieval_summary.json",
    ROOT / "reports" / "raw" / "09_e2e_eval.json",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _check_cli_and_config() -> None:
    from nusalens.cli import app
    from nusalens.config import settings
    from nusalens.llm.prompt_registry import active_version, load_prompt

    result = CliRunner().invoke(app, ["--help"])
    if result.exit_code != 0 or "NusaLens command line interface" not in result.output:
        raise RuntimeError(f"CLI help failed: {result.output}")

    settings_yaml = yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))
    sources_yaml = yaml.safe_load((ROOT / "config" / "sources.yaml").read_text(encoding="utf-8"))
    acronyms_yaml = yaml.safe_load((ROOT / "config" / "acronyms.yaml").read_text(encoding="utf-8"))
    if not all(isinstance(value, dict) and value for value in (settings_yaml, sources_yaml, acronyms_yaml)):
        raise RuntimeError("one or more checked-in YAML configuration files is empty or invalid")
    if settings.config_dir != ROOT / "config":
        raise RuntimeError("application settings resolved an unexpected config directory")
    for role in ("router", "text2sql", "synthesizer", "judge"):
        if not load_prompt(role, active_version(role)).get("template"):
            raise RuntimeError(f"active prompt is invalid for role={role}")


def _check_recorded_evidence_is_read_only() -> dict:
    before = {path: _sha256(path) for path in EVIDENCE_PATHS}
    spec = importlib.util.spec_from_file_location("verify_evaluation", ROOT / "scripts" / "verify_evaluation.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("could not load scripts/verify_evaluation.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    stdout = io.StringIO()
    with contextlib.redirect_stdout(stdout), patch.object(sys, "argv", ["verify_evaluation.py"]):
        exit_code = module.main()
    if exit_code != 0:
        raise RuntimeError(f"recorded-evidence verification exited {exit_code}")
    summary = json.loads(stdout.getvalue())
    evidence = summary["evidence_coverage"]
    if evidence["production_gate"] != "NOT_MET" or evidence["target_met"] is not False:
        raise RuntimeError("recorded evidence no longer discloses the unmet production gate")
    if abs(float(evidence["fact_coverage_doc_hybrid"]) - 0.6859903381642511) > 1e-12:
        raise RuntimeError("recorded fact coverage differs from the reviewed 68.6% evidence")
    after = {path: _sha256(path) for path in EVIDENCE_PATHS}
    if after != before:
        raise RuntimeError("recorded evaluation artifacts changed during verification")
    return evidence


async def _check_failure_states() -> None:
    import nusalens.api.app as api

    api._request_log.clear()
    unavailable = {"database": "unavailable", "migrations": "unavailable", "index": "unavailable", "ollama": "unavailable"}
    with patch.object(api, "readiness", return_value=unavailable):
        transport = httpx.ASGITransport(app=api.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            health = await client.get("/health")
            ask = await client.post("/ask", json={"question": "Apa itu kemiskinan?"})
    if health.status_code != 200 or health.json().get("status") != "degraded":
        raise RuntimeError("health endpoint did not disclose unavailable dependencies")
    if ask.status_code != 503 or "ollama=unavailable" not in ask.json().get("detail", ""):
        raise RuntimeError("ask endpoint did not fail closed for unavailable dependencies")


def main() -> int:
    _check_cli_and_config()
    evidence = _check_recorded_evidence_is_read_only()
    asyncio.run(_check_failure_states())
    print(json.dumps({
        "status": "OK",
        "scope": "offline smoke; no Docker, Ollama, model, dataset, or benchmark run",
        "fact_coverage_doc_hybrid": evidence["fact_coverage_doc_hybrid"],
        "production_gate": evidence["production_gate"],
        "artifacts_changed": False,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
