"""Capture real pipeline results without changing questions, answers or stored history."""
import argparse
import hashlib
import json
import time
from collections import Counter
from dataclasses import asdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

from nusalens.pipeline import Pipeline
import nusalens.pipeline as pipeline_module

ROOT = Path(__file__).resolve().parents[1]


def normalized_cell(value):
    if value is None:
        return None
    try:
        return str(Decimal(str(value)).normalize())
    except InvalidOperation:
        return str(value).casefold()


def sql_matches(item, columns, rows):
    expected = item.get("reference_rows")
    if expected is None:
        return None
    # Align by names when available, accepting additional descriptive columns but never
    # dropping reference rows or numeric values. Otherwise preserve the exact row shape.
    wanted = item["reference_columns"]
    if all(name in columns for name in wanted):
        indexes = [columns.index(name) for name in wanted]
        actual = [[row[i] for i in indexes] for row in rows]
    else:
        actual = rows
    return Counter(tuple(normalized_cell(c) for c in r) for r in expected) == Counter(
        tuple(normalized_cell(c) for c in r) for r in actual)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default="eval/realistic_v1.jsonl")
    parser.add_argument("--out", required=True)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--synthesizer")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    path = ROOT / args.dataset
    dataset_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    meta = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert dataset_hash == meta["sha256"], "Frozen dataset hash mismatch"
    items = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    total_items = len(items)
    if args.limit:
        items = items[:args.limit]
    output = ROOT / args.out
    if output.exists() and not args.resume:
        raise SystemExit("Output exists; use a new filename to preserve the original run.")
    report = json.loads(output.read_text(encoding="utf-8")) if args.resume and output.exists() else {
        "dataset": args.dataset, "dataset_sha256": dataset_hash, "results": [],
        "implementation_sha256": hashlib.sha256(b"".join(
            p.read_bytes() for p in sorted((ROOT / "src/nusalens").rglob("*.py")))).hexdigest(),
        "config_sha256": hashlib.sha256((ROOT / "config/settings.yaml").read_bytes()).hexdigest(),
        "review_scope": "Results await explicit semantic review; no phrase-matching fact score.",
        "candidate_synthesizer": args.synthesizer or "configured default",
        "total_dataset_items": total_items, "selected_items": len(items),
    }
    assert report["dataset_sha256"] == dataset_hash
    current_implementation = hashlib.sha256(b"".join(
        p.read_bytes() for p in sorted((ROOT / "src/nusalens").rglob("*.py")))).hexdigest()
    if args.resume and report["implementation_sha256"] != current_implementation:
        raise SystemExit("Cannot resume after implementation changes; preserve this run and start a new output.")
    report["prompt_sha256"] = hashlib.sha256((ROOT / "prompts/synthesizer/v12.yaml").read_bytes()).hexdigest()
    report["source_policy_sha256"] = hashlib.sha256((ROOT / "config/source_quality.yaml").read_bytes()).hexdigest()
    seen = {r["qid"] for r in report["results"]}
    pipeline = Pipeline(device="cpu")
    if args.synthesizer:
        original_synthesis = pipeline_module.synthesize
        pipeline_module.synthesize = lambda question, chunks: original_synthesis(
            question, chunks, version=args.synthesizer)
    pipeline._log = lambda result: None  # Keep simulated evaluation out of real query history.
    sql_last = {}
    original_ask = pipeline.text2sql.ask

    def capture(question):
        result = original_ask(question)
        sql_last["columns"] = result.columns
        return result

    pipeline.text2sql.ask = capture
    try:
        for n, item in enumerate(items, 1):
            if item["qid"] in seen:
                continue
            started = time.monotonic()
            sql_last.clear()
            try:
                result = pipeline.answer(item["question"])
                row = {"qid": item["qid"], **asdict(result), "status": result.status,
                       "elapsed_s": round(time.monotonic() - started, 3),
                       "sql_columns": sql_last.get("columns", []),
                       "sql_result_correct": sql_matches(item, sql_last.get("columns", []), result.sql_rows),
                       "status_correct": result.status == item["expected_status"],
                       "semantic_review": None}
            except Exception as exc:
                row = {"qid": item["qid"], "error_type": type(exc).__name__,
                       "elapsed_s": round(time.monotonic() - started, 3), "semantic_review": None}
            report["results"].append(row)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
            print(f"[{n}/{len(items)}] {item['qid']} {row.get('status', row.get('error_type'))} "
                  f"expected={item['expected_status']} sql={row.get('sql_result_correct')} {row['elapsed_s']}s", flush=True)
    finally:
        pipeline._pool.close()


if __name__ == "__main__":
    main()
