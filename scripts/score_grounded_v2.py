"""Score manually reviewed outputs from phase15_grounded_eval.py."""
import argparse
import json
from pathlib import Path


def score_version(rows: list[dict]) -> dict:
    total_claims = supported_claims = passed_items = unsupported_items = 0
    sql_rows = [row for row in rows if row.get("sql_value_correct") is not None]
    sql_query_rows = [row for row in rows if row.get("sql_query_correct") is not None]
    sql_result_rows = [row for row in rows if row.get("sql_result_correct") is not None]
    for row in rows:
        review = row.get("review", {})
        claims = review.get("claim_present_and_supported", [])
        if len(claims) != len(row["required_claims"]):
            raise ValueError(f"{row['qid']}: claim review count does not match rubric")
        unsupported = review.get("unsupported_claim_present")
        if any(value is None for value in claims) or unsupported is None:
            raise ValueError(f"{row['qid']}: manual review is incomplete")
        total_claims += len(claims)
        supported_claims += sum(value is True for value in claims)
        unsupported_items += unsupported is True
        passed_items += all(value is True for value in claims) and unsupported is False
    return {
        "n_items": len(rows),
        "required_claim_coverage": supported_claims / total_claims if total_claims else 0.0,
        "required_claims_supported": supported_claims,
        "required_claims_total": total_claims,
        "complete_and_grounded_item_rate": passed_items / len(rows) if rows else 0.0,
        "unsupported_claim_items": unsupported_items,
        "manual_review_complete": True,
        "route_accuracy": sum(row.get("route_correct") is True for row in rows) / len(rows) if rows else 0.0,
        "gold_chunk_recall": sum(row.get("gold_chunk_retrieved") is True for row in rows) / len(rows) if rows else 0.0,
        "sql_value_accuracy": (
            sum(row.get("sql_value_correct") is True for row in sql_rows) / len(sql_rows)
            if sql_rows else None
        ),
        "sql_query_accuracy": (
            sum(row.get("sql_query_correct") is True for row in sql_query_rows) / len(sql_query_rows)
            if sql_query_rows else None
        ),
        "sql_result_accuracy": (
            sum(row.get("sql_result_correct") is True for row in sql_result_rows) / len(sql_result_rows)
            if sql_result_rows else None
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path,
                        help="reviewed JSON produced by phase15_grounded_eval.py")
    args = parser.parse_args()
    data = json.loads(args.artifact.read_text(encoding="utf-8"))
    summary = {version: score_version(rows) for version, rows in data["results"].items()}
    print(json.dumps({"benchmark": data.get("benchmark"), "summary": summary},
                     indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
