"""Generate paired synthesizer answers for the manually annotated groundedness pilot."""
import argparse
import json
from pathlib import Path

import pandas as pd

from nusalens.agents.synthesizer import synthesize
from nusalens.config import PROJECT_ROOT


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--versions", nargs="+", default=["v1", "v5"])
    parser.add_argument("--out", type=Path,
                        default=PROJECT_ROOT / "reports" / "raw" / "15_grounded_v2_pilot.json")
    args = parser.parse_args()

    items = [json.loads(line) for line in (PROJECT_ROOT / "eval" / "grounded_v2.jsonl")
             .read_text(encoding="utf-8").splitlines() if line.strip()]
    chunks = pd.read_parquet(PROJECT_ROOT / "data" / "gold" / "chunks.parquet",
                             columns=["chunk_id", "text"]).set_index("chunk_id")["text"]

    results = {}
    for version in args.versions:
        results[version] = []
        for n, item in enumerate(items, start=1):
            context = []
            for chunk_id in item["evidence_chunk_ids"]:
                if chunk_id not in chunks.index:
                    raise ValueError(f"missing benchmark evidence chunk: {chunk_id}")
                context.append({"chunk_id": chunk_id, "text": str(chunks.loc[chunk_id])})
            if item.get("sql_result"):
                sql = item["sql_result"]
                context.append({"chunk_id": "sql_result",
                                "text": f"{sql['label']}: {sql['value']}"})

            result = synthesize(item["question"], context, version=version)
            results[version].append({
                "qid": item["qid"], "type": item["type"], "question": item["question"],
                "required_claims": item["required_claims"],
                "evidence_chunk_ids": item["evidence_chunk_ids"],
                "sql_result": item.get("sql_result"),
                "answer": result.answer,
                "review": {
                    "claim_present_and_supported": [None] * len(item["required_claims"]),
                    "unsupported_claim_present": None,
                    "notes": "",
                },
            })
            print(f"[{version} {n}/{len(items)}] {item['qid']} done", flush=True)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({
        "benchmark": "grounded_v2 pilot",
        "n_items": len(items),
        "versions": args.versions,
        "scoring": "Manual claim-level review required; no lexical proxy or LLM judge is used.",
        "results": results,
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
