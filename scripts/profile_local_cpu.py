"""Measure CPU reranking thread choices without changing corpus, models or ranking depth."""
import json
from statistics import median
import time

import torch

from local_validation_runtime import ROOT
from nusalens.config import settings
from nusalens.retrieval.hybrid_search import HybridSearcher, rrf_fusion


def main():
    output = ROOT / "reports/raw/118_cpu_thread_profile.json"
    if output.exists():
        raise SystemExit("Preserve existing CPU profiling evidence")
    default = torch.get_num_threads()
    searcher = HybridSearcher(settings.db_dsn, device="cpu")
    queries = ["Muatan proton positif atau negatif?", "Apa peran enzim dalam reaksi kimia?", "Apa itu internet?"]
    candidates = {q: rrf_fusion(searcher.dense.search(q, k=50), searcher.sparse.search(q, k=50)) for q in queries}
    results = []
    for threads in dict.fromkeys([default, 1, 2, 4, 8]):
        torch.set_num_threads(threads)
        rows = []
        for query in queries:
            searcher._rerank_scored(query, candidates[query], k=8, k_rerank=15)
            for _ in range(2):
                began = time.monotonic()
                hits = searcher._rerank_scored(query, candidates[query], k=8, k_rerank=15)
                rows.append({"query": query, "elapsed_s": round(time.monotonic() - began, 4),
                             "ids": [hit.chunk_id for hit, score in hits]})
        result = {"threads": threads, "median_s": median(r["elapsed_s"] for r in rows),
                  "maximum_s": max(r["elapsed_s"] for r in rows), "rows": rows}
        results.append(result)
        output.write_text(json.dumps({"default_threads": default, "results": results}, indent=2) + "\n", encoding="utf-8")
        print(threads, result["median_s"], result["maximum_s"], flush=True)
    reference = results[0]["rows"]
    for result in results:
        result["same_rankings"] = all(row["ids"] == ref["ids"] for row, ref in zip(result["rows"], reference))
    output.write_text(json.dumps({"default_threads": default, "results": results,
                                 "scope": "Three fixed real candidate sets, unchanged top15 depth and model. A performance experiment, not semantic acceptance."}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
