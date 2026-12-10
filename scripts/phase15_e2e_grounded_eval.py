"""Run a grounded benchmark through live routing, retrieval, SQL, and synthesis."""
import argparse
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

import nusalens.pipeline as pipeline_module
from nusalens.config import PROJECT_ROOT
from nusalens.pipeline import Pipeline


def sql_query_matches(sql: str | None, expected: dict) -> bool:
    if not sql:
        return False
    label = expected.get("label", "")
    label_match = re.fullmatch(r"(.+),\s+([^,]+?)\s+(\d{4})", label,
                               re.IGNORECASE)
    if not label_match:
        return False
    expected_indicator, expected_country, expected_year = label_match.groups()
    indicators = re.findall(r"\bindicator_name\s*=\s*'([^']+)'", sql, re.IGNORECASE)
    countries = re.findall(r"\bcountry_name\s*=\s*'([^']+)'", sql, re.IGNORECASE)
    years = re.findall(r"\byear\s*=\s*(\d{4})\b", sql, re.IGNORECASE)
    where_match = re.search(r"\bwhere\b(.*?)(?:\border\s+by\b|\blimit\b|$)",
                            sql, re.IGNORECASE | re.DOTALL)
    if not where_match:
        return False
    order_match = re.search(r"\border\s+by\s+(.+?)(?:\blimit\b|$)",
                            sql, re.IGNORECASE | re.DOTALL)
    if order_match and not re.fullmatch(
        r"\s*(?:year|v_indicator_series\.year)\s+(?:asc|desc)?\s*",
        order_match.group(1), re.IGNORECASE,
    ):
        return False
    conditions = re.split(
        r"\s+AND\s+(?=(?:country_name|indicator_name|year)\s*=)",
        where_match.group(1).strip(), flags=re.IGNORECASE,
    )
    parsed = []
    for condition in conditions:
        match = re.fullmatch(r"\s*(country_name|indicator_name|year)\s*=\s*(?:'([^']*)'|(\d{4}))\s*",
                             condition, re.IGNORECASE)
        if not match:
            return False
        column, string_value, numeric_value = match.groups()
        parsed.append((column.lower(), string_value if string_value is not None else numeric_value))
    if len(parsed) != 3 or len({column for column, _ in parsed}) != 3:
        return False
    filters = dict(parsed)
    return (
        re.search(r"\bfrom\s+v_indicator_series\b", sql, re.IGNORECASE) is not None
        and filters.get("country_name", "").casefold() == expected_country.casefold()
        and filters.get("indicator_name", "").casefold() == expected_indicator.casefold()
        and filters.get("year") == expected_year
    )


def sql_value_matches(expected_value: str, returned_values: set[str]) -> bool:
    try:
        expected_decimal = Decimal(str(expected_value))
    except InvalidOperation:
        return str(expected_value) in returned_values
    for value in returned_values:
        try:
            if Decimal(str(value)) == expected_decimal:
                return True
        except InvalidOperation:
            continue
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--versions", nargs="+", default=["v1", "v5"])
    parser.add_argument("--dataset", type=Path,
                        default=PROJECT_ROOT / "eval" / "grounded_v2.jsonl")
    parser.add_argument("--out", type=Path,
                        default=PROJECT_ROOT / "reports" / "raw" / "15_grounded_v2_e2e.json")
    args = parser.parse_args()
    dataset_path = args.dataset if args.dataset.is_absolute() else PROJECT_ROOT / args.dataset
    items = [json.loads(line) for line in dataset_path.read_text(encoding="utf-8").splitlines()
             if line.strip()]
    original_synthesize = pipeline_module.synthesize
    results = {version: [] for version in args.versions}
    last_synthesis = {}

    def write_checkpoint() -> None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({
            "benchmark": f"{dataset_path.stem.replace('_', ' ')} end-to-end benchmark",
            "dataset": str(dataset_path.relative_to(PROJECT_ROOT)),
            "n_items": len(items),
            "versions": args.versions,
            "scoring": "Review route, retrieved evidence, required claims, SQL value, and unsupported claims manually.",
            "results": results,
        }, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")

    try:
        for version in args.versions:
            def capture_synthesis(question, chunks, _version=version):
                result = original_synthesize(question, chunks, version=_version)
                last_synthesis['latest'] = result.citations
                last_synthesis['chunks'] = chunks
                return result

            pipeline_module.synthesize = capture_synthesis
            pipeline = Pipeline(device="cpu")
            pipeline._log = lambda result: None  # Keep evaluation calls out of user query_log.
            try:
                for n, item in enumerate(items, start=1):
                    result = pipeline.answer(item["question"])
                    expected_sql = item.get("sql_result")
                    returned_sql_values = {
                        str(value)
                        for sql_row in result.sql_rows
                        for value in (sql_row if isinstance(sql_row, (list, tuple)) else [sql_row])
                    }
                    results[version].append({
                        "qid": item["qid"], "expected_route": item["type"],
                        "route": result.route, "route_correct": result.route == item["type"],
                        "question": item["question"],
                        "required_claims": item["required_claims"],
                        "retrieved_chunk_ids": result.retrieved_chunk_ids,
                        "gold_chunk_retrieved": bool(
                            set(item["evidence_chunk_ids"]) & set(result.retrieved_chunk_ids)
                        ),
                        "answer": result.summary,
                        "synthesis_evidence_chunk_ids": last_synthesis.pop('latest', []),
                        "synthesis_input_chunks": last_synthesis.pop('chunks', []),
                        "abstained": result.abstained,
                        "sql": result.sql,
                        "sql_rows": result.sql_rows,
                        "expected_sql_result": expected_sql,
                        "sql_value_correct": (
                            sql_value_matches(expected_sql["value"], returned_sql_values)
                            if expected_sql else None
                        ),
                        "sql_query_correct": (
                            sql_query_matches(result.sql, expected_sql) if expected_sql else None
                        ),
                        "sql_result_correct": (
                            sql_value_matches(expected_sql["value"], returned_sql_values)
                            and sql_query_matches(result.sql, expected_sql)
                            if expected_sql else None
                        ),
                        "review": {
                            "claim_present_and_supported": [None] * len(item["required_claims"]),
                            "unsupported_claim_present": None,
                            "notes": "",
                        },
                    })
                    write_checkpoint()
                    print(f"[{version} {n}/{len(items)}] {item['qid']} route={result.route} "
                          f"retrieved={len(result.retrieved_chunk_ids)} done", flush=True)
            finally:
                pipeline._pool.close()
    finally:
        pipeline_module.synthesize = original_synthesize

    write_checkpoint()
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
