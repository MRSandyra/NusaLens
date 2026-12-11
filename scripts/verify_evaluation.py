"""Summarize stored benchmark evidence without rerunning models or changing metrics."""
import argparse
import json
import hashlib
import runpy
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
RETRIEVAL_PATH = ROOT / "reports" / "raw" / "05_retrieval_summary.json"
E2E_PATH = ROOT / "reports" / "raw" / "09_e2e_eval.json"
HOLDOUT_PATH = ROOT / "reports" / "raw" / "38_grounded_v10_holdout_v8.json"
ABSTAIN_PATH = ROOT / "reports" / "raw" / "40_abstain_gate_v8_final.json"
COMPLETENESS_PATH = ROOT / "reports" / "raw" / "39_completeness_v8_final.json"
FACT_COVERAGE_TARGET = 0.80
ABSTAIN_RECALL_TARGET = 1.0


def load_json(path: Path):
    if not path.exists():
        raise FileNotFoundError(f"required benchmark artifact is missing: {path.relative_to(ROOT)}")
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-fact-coverage-target", action="store_true",
                        help="exit non-zero when the recorded fact-coverage target is not met")
    parser.add_argument("--require-production-gate", action="store_true",
                        help="exit non-zero unless all recorded release criteria pass")
    args = parser.parse_args()

    active = yaml.safe_load((ROOT/'config/settings.yaml').read_text(encoding='utf-8'))['prompts']['synthesizer']
    if active == 'v12':
        result = runpy.run_path(str(ROOT/'scripts/verify_v12_readiness.py'))['summarize']()
        print(json.dumps(result, indent=2))
        if args.require_fact_coverage_target:
            return int(any(b['semantic_source_claim_coverage']['rate'] < FACT_COVERAGE_TARGET
                           for b in result['benchmarks']))
        return int(args.require_production_gate and result['public_production_gate'] != 'PASS')
    if active == 'v11':
        result = runpy.run_path(str(ROOT/'scripts/verify_public_readiness.py'))['summarize']()
        print(json.dumps({k:v for k,v in result.items() if k!='per_item'},indent=2))
        # The new automated phrase metric does not certify semantic fact coverage.
        if args.require_fact_coverage_target:
            return 1
        return 1 if args.require_production_gate and result['public_production_gate']!='PASS' else 0

    retrieval = load_json(RETRIEVAL_PATH)
    historical_e2e = load_json(E2E_PATH)
    holdout = load_json(HOLDOUT_PATH)
    abstain = load_json(ABSTAIN_PATH)
    dataset_path = ROOT / holdout['dataset'].replace('\\', '/')
    if hashlib.sha256(dataset_path.read_bytes()).hexdigest() != holdout.get('dataset_sha256'):
        raise ValueError('final benchmark dataset differs from the frozen reviewed version')
    serving = next((row for row in retrieval if row.get("mode") == "rrf_rerank_exp"), None)
    if serving is None:
        raise ValueError("retrieval artifact has no rrf_rerank_exp serving configuration")

    items = holdout.get("results", {}).get("v8", [])
    if not items or "v8" not in holdout.get("versions", []):
        raise ValueError("final v8 holdout has no result items")
    review = holdout.get("manual_review", {})
    for item in items:
        labels = item.get("review", {}).get("claim_present_and_supported", [])
        if (not labels or len(labels) != len(item["required_claims"])
                or any(type(value) is not bool for value in labels)
                or type(item["review"].get("unsupported_claim_present")) is not bool):
            raise ValueError("holdout contains unreviewed or malformed claim annotations")
    reviewed_claims = [value for item in items
                       for value in item.get("review", {}).get("claim_present_and_supported", [])]
    supported_claims = sum(reviewed_claims)
    total_claims = len(reviewed_claims)
    fact_coverage = supported_claims / total_claims if total_claims else 0.0
    if (review.get("supported_claims") != supported_claims
            or review.get("total_claims") != total_claims
            or abs(float(review.get("fact_coverage", -1)) - fact_coverage) > 1e-12):
        raise ValueError("manual-review summary does not match the per-claim annotations")

    hybrids = [item for item in items if item.get("expected_route") == "HYBRID"]
    route_accuracy = sum(bool(item.get("route_correct")) for item in items) / len(items)
    evidence_recall = sum(bool(item.get("gold_chunk_retrieved")) for item in items) / len(items)
    sql_query_accuracy = (sum(item.get("sql_query_correct") is True for item in hybrids) / len(hybrids)
                          if hybrids else 0.0)
    sql_value_accuracy = (sum(item.get("sql_value_correct") is True for item in hybrids) / len(hybrids)
                          if hybrids else 0.0)
    complete_answers = sum(all(item["review"]["claim_present_and_supported"])
                           for item in items)
    unsupported_claim_answers = sum(bool(item["review"].get("unsupported_claim_present"))
                                    for item in items)
    if (review.get("complete_answers") != complete_answers
            or review.get("total_answers") != len(items)
            or review.get("unsupported_claim_answers") != unsupported_claim_answers):
        raise ValueError("manual-review answer summary does not match the per-item annotations")

    abstain_items = abstain.get("results", [])
    if not abstain_items or abstain.get("synthesizer_version") != "v8":
        raise ValueError("final abstention artifact is missing v8 result items")
    correctly_abstained = sum(item.get("route_correct") is True
                              and item.get("abstain_correct") is True
                              for item in abstain_items)
    abstain_recall = correctly_abstained / len(abstain_items)
    if (abstain.get("total") != len(abstain_items)
            or abstain.get("correctly_abstained") != correctly_abstained
            or abs(float(abstain.get("abstain_recall", -1)) - abstain_recall) > 1e-12):
        raise ValueError("abstention summary does not match the per-item annotations")

    completeness = load_json(COMPLETENESS_PATH)
    partial_cases = completeness["new_incomplete_evidence_cases"]
    regressions = completeness["regressions"]
    regression_complete = sum(all(row["review"]["claim_present_and_supported"]) for row in regressions)
    partial_recall = sum(row["partial_detected"] is True for row in partial_cases) / len(partial_cases)
    silent_incomplete = sum(not all(row["review"]["claim_present_and_supported"])
                            and not row["abstained"] for row in items)
    criteria = {
        "active_synthesizer_matches_benchmark": yaml.safe_load(
            (ROOT / 'config/settings.yaml').read_text(encoding='utf-8'))['prompts']['synthesizer'] == 'v8',
        "prior_incomplete_cases_resolved": regression_complete == len(regressions) == 8,
        "controlled_partial_detection_100_percent": partial_recall == 1.0,
        "no_silent_incomplete_answers_in_holdout": silent_incomplete == 0,
        "fact_coverage_at_least_80_percent": fact_coverage >= FACT_COVERAGE_TARGET,
        "no_material_unsupported_claims": unsupported_claim_answers == 0,
        "route_and_gold_evidence_recall_100_percent": route_accuracy == 1.0 and evidence_recall == 1.0,
        "hybrid_sql_query_and_value_accuracy_100_percent": (
            sql_query_accuracy == 1.0 and sql_value_accuracy == 1.0
        ),
        "out_of_scope_abstain_recall_100_percent": abstain_recall >= ABSTAIN_RECALL_TARGET,
    }
    production_gate = "PASS" if all(criteria.values()) else "NOT_MET"
    historical_summary = historical_e2e.get("summary", {})
    output = {
        "source": {
            "retrieval": str(RETRIEVAL_PATH.relative_to(ROOT)),
            "historical_end_to_end": str(E2E_PATH.relative_to(ROOT)),
            "final_holdout": str(HOLDOUT_PATH.relative_to(ROOT)),
            "abstain_gate": str(ABSTAIN_PATH.relative_to(ROOT)),
            "completeness_gate": str(COMPLETENESS_PATH.relative_to(ROOT)),
            "note": "Stored benchmark artifacts; this command does not rerun models or alter metrics.",
        },
        "retrieval": {
            "mode": serving["mode"],
            "recall_at_10": serving["recall_at_10"],
            "mrr_at_10": serving["mrr_at_10"],
            "ndcg_at_10": serving["ndcg_at_10"],
        },
        "historical_baseline": {
            "fact_coverage": historical_summary.get("mean_fact_coverage_doc_hybrid"),
            "routing_accuracy": historical_summary.get("routing_accuracy"),
        },
        "final_holdout": {
            "synthesizer": "v8",
            "questions": len(items),
            "manual_supported_claims": supported_claims,
            "total_claims": total_claims,
            "fact_coverage": fact_coverage,
            "complete_answers": complete_answers,
            "complete_answer_rate": complete_answers / len(items),
            "unsupported_claim_answers": unsupported_claim_answers,
            "route_accuracy": route_accuracy,
            "gold_evidence_recall": evidence_recall,
            "hybrid_sql_query_accuracy": sql_query_accuracy,
            "hybrid_sql_value_accuracy": sql_value_accuracy,
            "conservative_partial_flags": sum(row["abstained"] for row in items),
            "silent_incomplete_answers": silent_incomplete,
        },
        "controlled_incomplete_evidence": {"recall": partial_recall, "total": len(partial_cases)},
        "prior_incomplete_regressions": {"complete": regression_complete, "total": len(regressions)},
        "abstention": {
            "recall": abstain_recall,
            "correctly_abstained": correctly_abstained,
            "total": len(abstain_items),
        },
        "measured_quality_gate": {
            "target": FACT_COVERAGE_TARGET,
            "criteria": criteria,
            "status": production_gate,
        },
        "production_gate": {
            "status": "NOT_MET", "target": "public_internet",
            "reason": "Public staging, HTTPS, target-host load/recovery and actual-user validation are unverified. See scripts/verify_public_readiness.py and docs/PUBLIC_DEPLOYMENT.md.",
        },
    }
    print(json.dumps(output, indent=2))
    if args.require_production_gate and output["production_gate"]["status"] != "PASS":
        return 1
    if args.require_fact_coverage_target and fact_coverage < FACT_COVERAGE_TARGET:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
