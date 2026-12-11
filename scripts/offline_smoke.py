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
    ROOT / "eval/realistic_v1.jsonl",
    ROOT / "eval/realistic_confirmation_v1.jsonl",
    ROOT / "reports/raw/88_v12_release_benchmark.json",
    ROOT / "reports/raw/89_v12_confirmation.json",
    ROOT / "reports/raw/90_v12_release_review.json",
    ROOT / "reports/raw/91_v12_confirmation_review.json",
    ROOT / "reports/raw/93_full_suite_v12.xml",
    ROOT / "reports/raw/72_local_public_contract.json",
    ROOT / "reports/raw/73_v12_missing_evidence.json",
    ROOT / "reports/raw/96_release_integrity.json",
    ROOT / "eval/release_evidence_v12.json",
    ROOT / "eval/local_operations_v1.json",
    ROOT / "eval/local_operations_v2.json",
    ROOT / "eval/local_operations_v3.json",
    ROOT / "eval/local_operations_v4.json",
    ROOT / "eval/local_operations_v5.json",
    ROOT / "eval/local_operations_v5.json",
    ROOT / "eval/user_acceptance_v1.json",
    *(ROOT / path for path in (
        "reports/raw/100_local_operations.json", "reports/raw/102_local_capacity.json",
        "reports/raw/103_local_backup_restore.json", "reports/raw/104_user_acceptance_preparation.json",
        "reports/raw/105_release_after_queue.json", "reports/raw/106_confirmation_after_queue.json",
        "reports/raw/107_release_after_queue_review.json", "reports/raw/108_confirmation_after_queue_review.json",
        "reports/raw/109_full_suite_after_queue.xml", "reports/raw/110_release_integrity.json",
        "reports/raw/114_public_contract_after_queue.json")),
    ROOT / "reports/raw/116_local_operations_after_recovery.json",
    ROOT / "reports/raw/119_local_operations_bounded_batch.json",
    ROOT / "reports/raw/123_local_operations_batch8_threads6.json",
    ROOT / "reports/raw/125_local_operations_6gib_profile.json",
    ROOT / "reports/raw/127_local_operations_nominal_overload.json",
    ROOT / "reports/raw/127_local_operations_nominal_overload.json",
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
        if role == "synthesizer" and version == "v12":
            from nusalens.agents.synthesizer import synthesize
            text = "Aksara adalah sistem simbol visual untuk mengungkapkan unsur bahasa."
            # Offline smoke exercises extraction/contract only; real model behavior
            # is measured separately in the stored end-to-end benchmark artifacts.
            with patch("nusalens.agents.completeness.generate", return_value=json.dumps(
                    {"supported": True, "quote": text})):
                result = synthesize("Dalam artikel Aksara, Apa itu aksara?", [
                    {"chunk_id": "wikipedia:Aksara_0", "text": text}])
            if result.abstained or result.citations != ["wikipedia:Aksara_0"]:
                raise RuntimeError("v12 extraction/verification contract failed")
            continue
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
    if summary.get('candidate') == 'v12':
        if summary['measured_gate'] != 'PASS':
            raise RuntimeError('current measured quality gate does not pass')
        if summary.get('local_operations', {}).get('local_operations_gate') != 'PASS':
            raise RuntimeError('current local operational evidence does not pass')
        if summary['public_production_gate'] != 'NOT_MET':
            raise RuntimeError('local benchmark evidence cannot certify a public deployment')
        if {path: _sha256(path) for path in EVIDENCE_PATHS} != before:
            raise RuntimeError('stored evaluation artifacts changed during verification')
        return summary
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
    if summary.get('candidate') == 'v12':
        print(json.dumps({'status': 'OK', 'scope': 'offline contracts and recorded-evidence checks',
                          'semantic_source_claim_coverage': summary['semantic_source_claim_coverage'],
                          'measured_quality_gate': summary['measured_gate'],
                          'public_production_gate': summary['public_production_gate'],
                          'artifacts_changed': False}, indent=2))
        return 0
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
