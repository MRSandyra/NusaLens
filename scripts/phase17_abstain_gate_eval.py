"""Measure end-to-end abstention on the out-of-scope cases in golden.jsonl."""
import argparse
import json
from pathlib import Path

import nusalens.pipeline as pipeline_module
from nusalens.config import PROJECT_ROOT
from nusalens.pipeline import Pipeline


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=PROJECT_ROOT / "eval" / "golden.jsonl")
    parser.add_argument("--out", type=Path,
                        default=PROJECT_ROOT / "reports" / "raw" / "19_abstain_gate_v7.json")
    parser.add_argument("--version", default=None,
                        help="override the active synthesizer version for this gate run")
    args = parser.parse_args()
    dataset = args.dataset if args.dataset.is_absolute() else PROJECT_ROOT / args.dataset
    items = [json.loads(line) for line in dataset.read_text(encoding="utf-8").splitlines()
             if line.strip()]
    items = [item for item in items if item.get("type") == "ABSTAIN"]
    if not items:
        raise ValueError(f"no ABSTAIN items found in {dataset}")

    results = []
    original_synthesize = pipeline_module.synthesize
    if args.version:
        pipeline_module.synthesize = lambda question, chunks: original_synthesize(
            question, chunks, version=args.version,
        )
    pipeline = Pipeline(device="cpu")
    pipeline._log = lambda result: None
    try:
        for index, item in enumerate(items, start=1):
            answer = pipeline.answer(item["question"])
            results.append({
                "qid": item["qid"],
                "question": item["question"],
                "expected_route": "ABSTAIN",
                "route": answer.route,
                "abstained": answer.abstained,
                "route_correct": answer.route == "ABSTAIN",
                "abstain_correct": answer.abstained,
            })
            print(f"[{index}/{len(items)}] {item['qid']} route={answer.route} "
                  f"abstained={answer.abstained}", flush=True)
    finally:
        pipeline._pool.close()
        pipeline_module.synthesize = original_synthesize

    correct = sum(row["abstain_correct"] for row in results)
    output = {
        "benchmark": "golden out-of-scope abstention gate",
        "dataset": str(dataset.relative_to(PROJECT_ROOT)),
        "synthesizer_version": args.version,
        "n_items": len(results),
        "abstain_recall": correct / len(results),
        "correctly_abstained": correct,
        "total": len(results),
        "results": results,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")
    print(json.dumps({key: output[key] for key in (
        "benchmark", "n_items", "abstain_recall", "correctly_abstained", "total"
    )}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
