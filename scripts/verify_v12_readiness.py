"""Aggregate current local evidence without clearing unverified public release criteria."""
import json
import runpy
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def summarize():
    evidence = json.loads((ROOT / "eval/release_evidence_v12.json").read_text(encoding="utf-8"))
    score = runpy.run_path(str(ROOT / "scripts/verify_realistic_readiness.py"))["summarize"]
    benchmarks = [score(*pair) for pair in evidence["benchmarks"]]
    root = ET.parse(ROOT / evidence["full_suite"]).getroot()
    cases = root.findall(".//testcase")
    passed = {f"{c.attrib['classname'].replace('.', '/')}.py::{c.attrib['name']}" for c in cases
              if c.find("failure") is None and c.find("error") is None and c.find("skipped") is None}
    integration = json.loads((ROOT / evidence["integration_selection"]).read_text(encoding="utf-8"))["nodeids"]
    assert len(integration) == 47 and len(set(integration)) == 47
    integration_passed = sum(node in passed for node in integration)
    controlled = json.loads((ROOT / evidence["controlled_completeness"]).read_text(encoding="utf-8"))
    public = json.loads((ROOT / evidence["public_http_contract"]).read_text(encoding="utf-8"))
    operations = runpy.run_path(str(ROOT / "scripts/verify_local_operations.py"))["summarize"]() if evidence.get("local_operations") else None
    http_checks = {key: value for key, value in public["checks"].items() if type(value) is bool}
    criteria = {"development_benchmark": benchmarks[0]["measured_quality_gate"] == "PASS",
                "confirmation_benchmark": benchmarks[1]["measured_quality_gate"] == "PASS",
                "all_47_original_integration_tests": integration_passed == 47,
                "full_suite_passed": len(cases) == len(passed),
                "controlled_completeness": controlled["correct"] == controlled["total"] == 20,
                "loopback_public_mode_contract": bool(http_checks) and all(http_checks.values())}
    supported = sum(b["semantic_source_claim_coverage"]["supported"] for b in benchmarks)
    total = sum(b["semantic_source_claim_coverage"]["total"] for b in benchmarks)
    return {"candidate": "v12", "benchmarks": benchmarks,
            "semantic_source_claim_coverage": {"supported": supported, "total": total, "rate": supported / total},
            "integration_tests": {"passed": integration_passed, "total": 47},
            "full_suite": {"passed": len(passed), "total": len(cases)},
            "controlled_completeness": {"correct": controlled["correct"], "total": controlled["total"]},
            "local_http_checks": http_checks, "measured_criteria": criteria,
            "measured_gate": "PASS" if all(criteria.values()) else "NOT_MET",
            "local_operations": operations,
            "public_production_gate": "NOT_MET",
            "pending_public_evidence": ["independent acceptance with actual users and their questions",
                                        "target-host HTTPS, external accessibility and load/soak behavior",
                                        "target-host dependency recovery, backup restore, rollback and monitoring"],
            "limits": "Benchmarks use agent-authored simulated requests and explicit agent semantic review. They are not actual-user traffic or independent human validation. Local HTTP testing is not a deployed-host certification."}


if __name__ == "__main__":
    print(json.dumps(summarize(), ensure_ascii=False, indent=2))
