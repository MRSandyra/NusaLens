"""Validate the lightweight, read-only NusaLens review surface.

This intentionally does not start Docker, contact Ollama, load models, load corpus data, or rerun
benchmarks.  It checks that the CLI can be imported, checked-in YAML configuration is coherent,
stored evaluation evidence is readable and remains byte-for-byte unchanged, and API dependency
failure states fail closed.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import sys
from pathlib import Path
from unittest.mock import patch

from typer.testing import CliRunner
import yaml


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

EVIDENCE_PATHS = (
    ROOT / "reports" / "raw" / "05_retrieval_summary.json",
    ROOT / "reports" / "raw" / "09_e2e_eval.json",
    ROOT / "reports" / "raw" / "38_grounded_v10_holdout_v8.json",
    ROOT / "reports" / "raw" / "40_abstain_gate_v8_final.json",
    ROOT / "reports" / "raw" / "39_completeness_v8_final.json",
    ROOT / "reports" / "raw" / "50_public_v2_v11_full.json",
    ROOT / "reports" / "raw" / "51_public_completeness_v11.json",
    ROOT / "eval" / "public_v2_holdout.jsonl",
    ROOT / "eval" / "public_v2_holdout.meta.json",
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
        version = active_version(role)
        if role == "synthesizer" and version in {"v7", "v8", "v11"}:
            from nusalens.agents.synthesizer import synthesize

            result = synthesize("Apa itu aksara?", [{
                "chunk_id": "wikipedia:Aksara_0",
                "title": "Aksara",
                "text": "Aksara adalah sistem simbol visual untuk mengungkapkan unsur bahasa.",
            }])
            if result.abstained or "Aksara" not in result.answer or not result.citations:
                raise RuntimeError("active synthesizer failed its deterministic smoke check")
            continue
        if not load_prompt(role, version).get("template"):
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
    if summary.get('candidate') == 'v11':
        if summary['measured_gate'] != 'PASS' or summary['public_production_gate'] != 'NOT_MET':
            raise RuntimeError('current measured/public gate status differs from reviewed scope')
        after = {path: _sha256(path) for path in EVIDENCE_PATHS}
        if after != before:
            raise RuntimeError('stored evaluation artifacts changed during verification')
        return summary
    evidence = summary["final_holdout"]
    gate = summary["measured_quality_gate"]
    if gate["status"] != "PASS":
        raise RuntimeError("recorded final benchmark does not pass its measured quality gate")
    if abs(float(evidence["fact_coverage"]) - 1.0) > 1e-12:
        raise RuntimeError("recorded fact coverage differs from the reviewed final evidence")
    if evidence["unsupported_claim_answers"] != 0 or evidence["complete_answers"] != 10:
        raise RuntimeError("recorded claim-safety or answer-completeness evidence changed")
    if summary["abstention"]["correctly_abstained"] != 15 or summary["abstention"]["total"] != 15:
        raise RuntimeError("recorded abstention evidence differs from the reviewed 15/15 result")
    after = {path: _sha256(path) for path in EVIDENCE_PATHS}
    if after != before:
        raise RuntimeError("recorded evaluation artifacts changed during verification")
    return summary


def _check_failure_states() -> None:
    import nusalens.api.app as api
    from fastapi import HTTPException

    api._request_log.clear()
    unavailable = {"database": "unavailable", "migrations": "unavailable", "index": "unavailable", "ollama": "unavailable"}
    with patch.object(api, "readiness", return_value=unavailable):
        health = api.health()
        if health.status != "degraded":
            raise RuntimeError("health endpoint did not disclose unavailable dependencies")
        try:
            api.ask(api.AskRequest(question="Apa itu kemiskinan?"))
        except HTTPException as exc:
            ask_status, ask_detail = exc.status_code, str(exc.detail)
        else:
            raise RuntimeError("ask endpoint did not fail closed for unavailable dependencies")
    if ask_status != 503 or "ollama=unavailable" not in ask_detail:
        raise RuntimeError("ask endpoint did not fail closed for unavailable dependencies")


def main() -> int:
    _check_cli_and_config()
    summary = _check_recorded_evidence_is_read_only()
    _check_failure_states()
    if summary.get('candidate') == 'v11':
        print(json.dumps({'status':'OK', 'scope':'offline recorded-evidence and API handler checks',
                          'reference_phrase_coverage':summary['reference_phrase_coverage'],
                          'measured_quality_gate':summary['measured_gate'],
                          'public_production_gate':summary['public_production_gate'],
                          'artifacts_changed':False},indent=2))
        return 0
    evidence = summary["final_holdout"]
    print(json.dumps({
        "status": "OK",
        "scope": "offline smoke; stored artifact and dataset digest checks; no service, model, or benchmark run",
        "fact_coverage": evidence["fact_coverage"],
        "complete_answer_rate": evidence["complete_answer_rate"],
        "production_gate": summary["production_gate"]["status"],
        "measured_quality_gate": summary["measured_quality_gate"]["status"],
        "artifacts_changed": False,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
