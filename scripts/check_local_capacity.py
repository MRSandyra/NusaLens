"""Repeat capacity measurements with the load generator initialized before timing.

Creating one TLS certificate store per simultaneous HTTP request consumes client CPU
on Windows even for plain loopback HTTP. A shared prebuilt HTTP client avoids that
generator startup cost and preserves real concurrent network/API/model execution.
"""
from collections import Counter
import hashlib
import json
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

import check_local_operations as original
from local_validation_runtime import ROOT, isolated_runtime, source_identity


def main():
    output = ROOT / "reports/raw/102_local_capacity.json"
    if output.exists():
        raise SystemExit("Preserve existing capacity evidence")
    protocol = ROOT / "eval/local_operations_v1.json"
    budgets = json.loads(protocol.read_text(encoding="utf-8"))
    result = {"identity": source_identity(), "protocol_sha256": hashlib.sha256(protocol.read_bytes()).hexdigest(),
              "budgets": budgets, "scope": "Real loopback capacity, prebuilt thread-safe HTTP client, one active job and four queued, preloaded models. No response cache or mocked inference.",
              "reason_for_repetition": "The earlier generator constructed a fresh SSL context in each timed request, introducing concurrent client initialization overhead. Original failed measurements are preserved in 100_local_operations.json.",
              "cleanup": {}, "phases": {}, "public_production_gate": "NOT_MET"}
    def save():
        output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    save()
    try:
        with isolated_runtime(result["cleanup"]) as runtime, httpx.Client(
                base_url=runtime.url, headers=runtime.headers, trust_env=False,
                limits=httpx.Limits(max_connections=32, max_keepalive_connections=16), timeout=35) as client:
            def request(name):
                start = time.monotonic()
                row = {"case": name}
                try:
                    response = client.post("/ask", json={"question": original.CASES[name][0]})
                    body = response.json()
                    row.update(http_status=response.status_code, retry_after=response.headers.get("Retry-After"),
                               route=body.get("route"), status=body.get("status"), stages=body.get("per_stage_latency_ms", {}))
                    _, route, status, required = original.CASES[name]
                    row["correct"] = (response.status_code == 200 and body.get("route") == route
                                      and body.get("status") == status and (required is None or required in body.get("answer", "").lower())
                                      and (route not in {"DOC", "HYBRID"} or bool(body.get("evidence_chunks"))))
                except Exception as exc:
                    row.update(http_status=0, error_type=type(exc).__name__)
                row["elapsed_s"] = round(time.monotonic() - start, 4)
                return row
            warmup = [request(case) for case in original.CASES]
            result["phases"]["warmup"] = {"passed": all(row.get("correct") for row in warmup), "rows": warmup}
            for title, cases in [("five_mixed", ["DOC", "SQL", "HYBRID", "DOC", "SQL"]),
                                 ("five_document", ["DOC"] * 5)]:
                rows = []
                for wave in range(3):
                    barrier = threading.Barrier(5)
                    def user(name):
                        barrier.wait(timeout=10)
                        return request(name)
                    with ThreadPoolExecutor(max_workers=5) as pool:
                        batch = list(pool.map(user, cases))
                    rows.extend({**row, "wave": wave + 1} for row in batch)
                    print(title, wave + 1, [(r["http_status"], r["elapsed_s"]) for r in batch], flush=True)
                result["phases"][title] = {"rows": rows, "summary": original.describe(rows),
                    "passed": all(r.get("correct") and r["elapsed_s"] <= 30 for r in rows)}
                save()
            rows = []
            for concurrency in budgets["concurrency_levels"]:
                for number in range(budgets["burst_rounds"]):
                    barrier = threading.Barrier(concurrency)
                    def burst(_):
                        barrier.wait(timeout=10)
                        return request("DOC")
                    with ThreadPoolExecutor(max_workers=concurrency) as pool:
                        batch = list(pool.map(burst, range(concurrency)))
                    rows.extend({**row, "concurrency": concurrency, "round": number + 1} for row in batch)
                    print("pooled burst", concurrency, dict(Counter(r["http_status"] for r in batch)), flush=True)
            summary = original.describe(rows)
            result["phases"]["bursts"] = {"summary": summary, "rows": rows, "passed": all(
                (r.get("correct") and r["elapsed_s"] <= 30) or (r["http_status"] == 503 and r.get("retry_after")
                and r["elapsed_s"] <= budgets["busy_response_p95_max_seconds"]) for r in rows)}
            accepted = [r["elapsed_s"] for p in result["phases"].values() for r in p["rows"] if r["http_status"] == 200]
            result["overall_p95_s"] = sorted(accepted)[math.ceil(.95 * len(accepted)) - 1]
    except Exception as exc:
        result["error_type"] = type(exc).__name__
    finally:
        result["source_unchanged"] = source_identity() == result["identity"]
        result["capacity_gate"] = "PASS" if ("error_type" not in result and len(result["phases"]) == 4
            and result["source_unchanged"] and all(p["passed"] for p in result["phases"].values())
            and all(result["cleanup"].values())) else "NOT_MET"
        save()
    print(result["capacity_gate"], flush=True)
    return int(result["capacity_gate"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
