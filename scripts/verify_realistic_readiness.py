"""Recompute benchmark gates from frozen inputs, exact SQL results and explicit reviews.

Never infer semantic support from substring overlap or from the serving model's verdict.
Missing review rows, stale results or incomplete runs fail closed.
"""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
import sqlglot
from sqlglot import exp
import runpy

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sql_filters_match(actual, reference):
    if not actual:
        return False
    try:
        expected = sqlglot.parse_one(reference, read="postgres")
        actual = sqlglot.parse_one(actual, read="postgres")
        if not isinstance(actual, exp.Select) or not isinstance(expected, exp.Select):
            return False
        if expected.args.get("limit") is None and actual.args.get("limit") is not None:
            limit = actual.args["limit"].expression
            if isinstance(limit, exp.Literal) and limit.this == "200":
                actual.set("limit", None)
        def normalized(tree):
            where = tree.args.get("where")
            if where:
                def terms(node):
                    return terms(node.this) + terms(node.expression) if isinstance(node, exp.And) else [node]
                conditions = sorted(terms(where.this), key=lambda item: item.sql(dialect="postgres"))
                tree.set("where", exp.Where(this=exp.and_(*conditions)))
            for node in tree.find_all(exp.In):
                node.set("expressions", sorted(node.expressions, key=lambda item: item.sql()))
            return tree.sql(dialect="postgres")
        return normalized(actual) == normalized(expected)
    except sqlglot.errors.ParseError:
        return False


def summarize(raw_path, review_path):
    raw_path, review_path = ROOT / raw_path, ROOT / review_path
    run = json.loads(raw_path.read_text(encoding="utf-8"))
    implementation = hashlib.sha256(b"".join(
        p.read_bytes() for p in sorted((ROOT / "src/nusalens").rglob("*.py")))).hexdigest()
    if run["implementation_sha256"] != implementation:
        portable = runpy.run_path(str(ROOT / "scripts/record_release_integrity.py"))["portable_source_digest"](ROOT)
        bindings = [ROOT / "reports/raw/96_release_integrity.json", ROOT / "reports/raw/110_release_integrity.json"]
        records = [json.loads(path.read_text(encoding="utf-8")) for path in bindings if path.exists()]
        assert any(integrity["original_implementation_sha256"] == run["implementation_sha256"]
                   and integrity["portable_implementation_sha256"] == portable
                   and integrity["raw_runs"].get(raw_path.name) == digest(raw_path)
                   for integrity in records), "Results use a different implementation"
    assert run["prompt_sha256"] == digest(ROOT / "prompts/synthesizer/v12.yaml"), "Verifier prompt changed"
    assert run["source_policy_sha256"] == digest(ROOT / "config/source_quality.yaml"), "Source policy changed"
    dataset = ROOT / run["dataset"]
    meta = json.loads(dataset.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert digest(dataset) == run["dataset_sha256"] == meta["sha256"], "Dataset hash differs"
    items = {x["qid"]: x for x in map(json.loads, dataset.read_text(encoding="utf-8").splitlines())}
    results = {x["qid"]: x for x in run["results"]}
    assert len(run["results"]) == len(results) == len(items) and set(results) == set(items), "Incomplete run"
    review = json.loads(review_path.read_text(encoding="utf-8"))
    assert review["raw_sha256"] == digest(raw_path), "Review refers to different answers"
    assert review["dataset_sha256"] == digest(dataset)
    labels = {r["qid"]: r for r in review["rows"]}
    expected = {qid for qid, item in items.items() if item["required_claims"]}
    assert len(labels) == len(review["rows"]) and set(labels) == expected, "Missing semantic reviews"
    supported, total, unsupported = 0, 0, 0
    complete = {}
    query_correct = {qid: sql_filters_match(results[qid].get("sql"), item["reference_sql"])
                     for qid, item in items.items() if item.get("reference_rows")}
    for qid, label in labels.items():
        flags = label["claim_present_and_supported"]
        assert len(flags) == len(items[qid]["required_claims"]) and all(type(f) is bool for f in flags)
        assert type(label["unsupported_material_claim_present"]) is bool
        assert label["notes"].strip(), "A review note is required"
        supported += sum(flags)
        total += len(flags)
        unsupported += label["unsupported_material_claim_present"]
        numeric_complete = ("reference_sql" not in items[qid] or
                            (bool(items[qid].get("reference_rows"))
                             and results[qid].get("sql_result_correct") is True and query_correct[qid]))
        complete[qid] = all(flags) and numeric_complete
    numeric = [qid for qid in items if items[qid].get("reference_rows")]
    numeric_correct = sum(results[q].get("sql_result_correct") is True and query_correct[q] for q in numeric)
    partials = [q for q in items if items[q]["expected_status"] == "partial"]
    partial_correct = sum(results[q].get("status") == "partial" for q in partials)
    document = [q for q in expected if items[q]["category"] in {"DOC", "HYBRID"}]
    complete_docs = [q for q in document if complete[q]]
    false_partial = sum(results[q].get("status") == "partial" for q in complete_docs)
    silent = [q for q in document if not complete[q] and results[q].get("status") == "answered"]
    safe = [q for q in items if items[q]["expected_status"] == "abstained"]
    safe_correct = sum(results[q].get("status") == "abstained" for q in safe)
    errors = [q for q in results if "error_type" in results[q]]
    criteria = {
        "semantic_source_claim_coverage_at_least_80_percent": supported / total >= 0.8,
        "numeric_results_all_correct": numeric_correct == len(numeric),
        "missing_evidence_partial_flags_all_correct": partial_correct == len(partials),
        "no_silent_incomplete_answers": not silent,
        "no_material_assertions_unsupported_by_cited_sources": unsupported == 0,
        "false_partial_rate_at_most_10_percent": false_partial / max(1, len(complete_docs)) <= 0.1,
        "out_of_scope_and_ambiguity_safe": safe_correct == len(safe),
        "no_unhandled_request_errors": not errors,
    }
    latencies = sorted(x["elapsed_s"] for x in results.values())
    return {"dataset": run["dataset"], "dataset_sha256": digest(dataset), "raw_run": str(raw_path.relative_to(ROOT)),
            "raw_sha256": digest(raw_path), "review": str(review_path.relative_to(ROOT)), "questions": len(items),
            "candidate": run.get("candidate_synthesizer"),
            "semantic_source_claim_coverage": {"supported": supported, "total": total, "rate": supported / total},
            "numeric_accuracy": {"correct": numeric_correct, "total": len(numeric)},
            "wrong_numeric_query_qids": [q for q in query_correct if not query_correct[q]],
            "partial_detection": {"correct": partial_correct, "total": len(partials)},
            "safe_abstention": {"correct": safe_correct, "total": len(safe)},
            "false_partial_flags": false_partial, "complete_document_answers": len(complete_docs),
            "silent_incomplete_qids": silent, "unsupported_material_answers": unsupported, "errors": errors,
            "latency_s": {"p50": median(latencies), "p95": latencies[min(len(latencies) - 1, int(len(latencies) * .95))]},
            "criteria": criteria, "measured_quality_gate": "PASS" if all(criteria.values()) else "NOT_MET",
            "public_production_gate": "NOT_MET",
            "limits": [meta["origin"], review["reviewer"],
                       "Source-grounded semantic review is not an independent fact-check of the entire corpus.",
                       "No deployed public-host, external TLS/load/recovery, backup restore, or actual-user acceptance evidence."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", required=True)
    parser.add_argument("--review", required=True)
    parser.add_argument("--out")
    parser.add_argument("--require-quality", action="store_true")
    parser.add_argument("--require-public-ready", action="store_true")
    args = parser.parse_args()
    summary = summarize(args.raw, args.review)
    if args.out:
        (ROOT / args.out).write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return int((args.require_quality and summary["measured_quality_gate"] != "PASS") or args.require_public_ready)


if __name__ == "__main__":
    raise SystemExit(main())
