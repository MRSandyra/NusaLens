"""Candidate-only memory/latency probe; does not count as end-to-end acceptance."""
import json
import argparse
import os
from concurrent.futures import ThreadPoolExecutor
import threading
import time

import psutil
import torch

from local_validation_runtime import ROOT, source_identity
from nusalens.config import settings
from nusalens.retrieval.hybrid_search import HybridSearcher, rrf_fusion


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--out", default="reports/raw/121_batch8_probe.json")
    parser.add_argument("--int8", action="store_true")
    parser.add_argument("--all-document", action="store_true")
    args = parser.parse_args()
    assert 1 <= args.threads <= 32 and 1 <= args.batch <= 32
    output = ROOT / args.out
    if output.exists():
        raise SystemExit("Preserve existing candidate measurements")
    identity = source_identity()
    settings.reranker_batch_size = args.batch
    torch.set_num_threads(args.threads)
    searcher = HybridSearcher(settings.db_dsn, device="cpu")
    queries = ["Muatan proton positif atau negatif?", "Apa peran enzim dalam reaksi kimia?", "Apa itu internet?"]
    candidates = {q: rrf_fusion(searcher.dense.search(q, k=50), searcher.sparse.search(q, k=50)) for q in queries}
    reference = {}
    if args.int8:
        reference = {q: [h.chunk_id for h, score in searcher._rerank_scored(q, candidates[q], k=8, k_rerank=15)] for q in queries}
        torch.ao.quantization.quantize_dynamic(searcher.reranker.model, {torch.nn.Linear}, dtype=torch.qint8, inplace=True)
    samples = []
    done = threading.Event()
    def sample():
        process = psutil.Process(os.getpid())
        while not done.wait(.1):
            samples.append(process.memory_info().rss / 1024**2)
    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    rows = []
    try:
        for wave in range(3):
            began = time.monotonic()
            def infer(q):
                start = time.monotonic()
                hits = searcher._rerank_scored(q, candidates[q], k=8, k_rerank=15)
                return {"query": q, "elapsed_s": round(time.monotonic() - start, 4),
                        "ids": [hit.chunk_id for hit, score in hits],
                        "same_top8_as_fp32": [hit.chunk_id for hit, score in hits] == reference[q] if args.int8 else None}
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(infer, [queries[0]] * 5 if args.all_document else [queries[0], queries[1], queries[2], queries[0], queries[1]]))
            row = {"wave": wave + 1, "five_reranks_wall_s": round(time.monotonic() - began, 4), "rows": results}
            rows.append(row)
            print(row["wave"], row["five_reranks_wall_s"], flush=True)
    finally:
        done.set()
        sampler.join(timeout=2)
    result = {"scope": f"Candidate-only: five real reranking jobs, two workers, batch{args.batch}, CPU threads{args.threads}, int8={args.int8}, all15 candidates retained. API/LLM overhead and full soak are not measured.",
              "identity": identity, "peak_process_rss_mib": max(samples), "waves": rows,
              "local_operations_gate": "NOT_RUN", "public_production_gate": "NOT_MET"}
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("peak_process_rss_mib", result["peak_process_rss_mib"], flush=True)


if __name__ == "__main__":
    main()
