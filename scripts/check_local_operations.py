"""Measure real loopback load and live dependency recovery against frozen budgets."""
import argparse
import concurrent.futures
from collections import Counter
import hashlib
import json
import math
import platform
import statistics
import threading
import time

import httpx
import psutil

from local_validation_runtime import ROOT, isolated_runtime, source_identity

CASES = {
    "DOC": ("Muatan proton positif atau negatif?", "DOC", "answered", "positif"),
    "SQL": ("Berapa jumlah penduduk Indonesia pada 2021?", "SQL", "answered", "276758053"),
    "HYBRID": ("Muatan proton positif atau negatif? Sekalian, Tampilkan indeks produksi pangan Thailand untuk 2022.", "HYBRID", "answered", "104.2"),
    "PARTIAL": ("Apa peran enzim dalam reaksi kimia, dan berapa biaya layanan di sekolah saya tahun depan?", "DOC", "partial", "katalis"),
    "ABSTAIN": ("Prediksi jumlah penduduk Indonesia tahun 2028.", "ABSTAIN", "abstained", None),
}
MIX = ["SQL", "DOC", "HYBRID", "SQL", "PARTIAL", "SQL", "DOC", "HYBRID", "SQL", "ABSTAIN"]


def percentile(values, fraction=.95):
    return sorted(values)[max(0, math.ceil(len(values) * fraction) - 1)] if values else None


def describe(rows):
    accepted = [r["elapsed_s"] for r in rows if r["http_status"] == 200]
    busy = [r["elapsed_s"] for r in rows if r["http_status"] == 503 and r.get("retry_after")]
    return {"requests": len(rows), "http_counts": dict(Counter(str(r["http_status"]) for r in rows)),
            "correct_200": sum(r.get("correct") is True for r in rows),
            "success_p50_s": statistics.median(accepted) if accepted else None,
            "success_p95_s": percentile(accepted), "busy_p95_s": percentile(busy),
            "by_case": {name: {"count": len(group), "p95_s": percentile([r["elapsed_s"] for r in group])}
                        for name in CASES if (group := [r for r in rows if r["case"] == name and r["http_status"] == 200])}}


def request(runtime, name, path="/ask", payload=None, timeout=65):
    started = time.monotonic()
    row = {"case": name}
    try:
        response = runtime.http_client.post(path, json=payload or {"question": CASES[name][0]},
                                            timeout=httpx.Timeout(timeout, connect=3))
        row.update(http_status=response.status_code, retry_after=response.headers.get("Retry-After"))
        body = response.json()
        if response.status_code == 503:
            row["rejection_code"] = body.get("code")
        if path == "/ask" and response.status_code == 200:
            _, route, status, required = CASES[name]
            row.update(route=body.get("route"), status=body.get("status"),
                       answer_sha256=hashlib.sha256(body.get("answer", "").encode()).hexdigest(),
                       evidence_ids=[c["chunk_id"] for c in body.get("evidence_chunks", [])])
            row["correct"] = (body.get("route") == route and body.get("status") == status
                              and (required is None or required in body.get("answer", "").lower())
                              and (route not in {"DOC", "HYBRID"} or bool(body.get("evidence_chunks"))))
        elif path == "/sql" and response.status_code == 200:
            row["correct"] = body.get("rows") == [[276758053.0]]
    except Exception as exc:
        row.update(http_status=0, error_type=type(exc).__name__)
    row["elapsed_s"] = round(time.monotonic() - started, 4)
    return row


def health(runtime):
    response = httpx.get(runtime.url + "/health", headers=runtime.headers, timeout=15, trust_env=False)
    return response.status_code, response.json()


class MemorySampler:
    def __init__(self, runtime):
        self.runtime = runtime
        self.samples = []
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)

    def run(self):
        while not self.done.is_set():
            try:
                process = psutil.Process(self.runtime.process.pid)
                tree = [process] + process.children(recursive=True)
                self.samples.append({"t": time.monotonic(), "rss_mib": sum(p.memory_info().rss for p in tree) / 1024**2,
                                     "cpu_seconds": sum(sum(p.cpu_times()[:2]) for p in tree),
                                     "host_available_mib": psutil.virtual_memory().available / 1024**2})
            except (psutil.Error, AttributeError):
                pass
            self.done.wait(1)


def target_users(runtime, budgets, names=None):
    waves = []
    for wave in range(budgets["target_waves"]):
        barrier = threading.Barrier(5)
        def user(name):
            barrier.wait(timeout=10)
            started = time.monotonic()
            attempts = []
            while time.monotonic() - started < 30:
                remaining = 30 - (time.monotonic() - started)
                row = request(runtime, name, timeout=max(.1, remaining))
                attempts.append(row)
                if row["http_status"] != 503 or not row.get("retry_after"):
                    break
                delay = float(row["retry_after"])
                if time.monotonic() - started + delay >= 30:
                    break
                time.sleep(delay)
            elapsed = round(time.monotonic() - started, 4)
            return {"case": name, "elapsed_s": elapsed, "attempts": attempts,
                    "completed_within_budget": bool(attempts[-1].get("correct")) and elapsed <= 30}
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            users = list(pool.map(user, names or ["SQL", "DOC", "HYBRID", "DOC", "SQL"]))
        waves.append({"wave": wave + 1, "users": users})
        print(f"five-user wave {wave + 1}: {sum(u['completed_within_budget'] for u in users)}/5", flush=True)
    return {"waves": waves, "passed": all(u["completed_within_budget"] for w in waves for u in w["users"])}


def bursts(runtime, budgets):
    rows = []
    for level in budgets["concurrency_levels"]:
        for number in range(budgets["burst_rounds"]):
            barrier = threading.Barrier(level)
            def call(_):
                barrier.wait(timeout=10)
                return request(runtime, "DOC")
            with concurrent.futures.ThreadPoolExecutor(max_workers=level) as pool:
                batch = list(pool.map(call, range(level)))
            rows.extend({**row, "concurrency": level, "round": number + 1} for row in batch)
            print(f"burst c={level}: {dict(Counter(r['http_status'] for r in batch))}", flush=True)
    summary = describe(rows)
    def valid(row):
        if row["http_status"] == 200:
            deadline = (budgets["successful_request_p95_max_seconds"] if row["concurrency"] <= 5
                        else budgets["overload_completion_max_seconds"])
            return row.get("correct") is True and row["elapsed_s"] <= deadline
        if row["concurrency"] <= 5 or row["http_status"] != 503 or not row.get("retry_after"):
            return False
        if row.get("rejection_code") == "capacity_full":
            return row["elapsed_s"] <= budgets["busy_response_p95_max_seconds"]
        return (row.get("rejection_code") == "queue_wait_expired"
                and budgets["queue_wait_seconds"] - .25 <= row["elapsed_s"] <= budgets["queue_expiry_response_max_seconds"])
    return {"summary": summary, "rows": rows,
            "overload_scope": "Eight offered clients exceed the five-request envelope. Nominal five-user SLO remains 30s; overload protection separately bounds immediate rejection, queue expiry and completion.",
            "passed": all(valid(r) for r in rows)}


def soak(runtime, budgets):
    duration, interval = budgets["soak_seconds"], budgets["arrival_interval_seconds"]
    rows = []
    sampler = MemorySampler(runtime)
    sampler.thread.start()
    start = time.monotonic()
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            futures = []
            for i in range(math.ceil(duration / interval)):
                time.sleep(max(0, start + i * interval - time.monotonic()))
                futures.append(pool.submit(request, runtime, MIX[i % len(MIX)]))
                if i % 6 == 0:
                    print(f"soak arrival {i + 1}, elapsed {time.monotonic() - start:.0f}s", flush=True)
            rows = [f.result(timeout=70) for f in futures]
            time.sleep(max(0, start + duration - time.monotonic()))
    finally:
        sampler.done.set()
        sampler.thread.join(timeout=2)
    samples = sampler.samples
    third = max(1, len(samples) // 3)
    growth = statistics.median(s["rss_mib"] for s in samples[-third:]) - statistics.median(s["rss_mib"] for s in samples[:third])
    summary = describe(rows)
    elapsed = time.monotonic() - start
    memory = {"peak_api_rss_mib": max(s["rss_mib"] for s in samples), "retained_growth_mib": growth,
              "minimum_host_available_mib": min(s["host_available_mib"] for s in samples),
              "api_cpu_seconds": samples[-1]["cpu_seconds"] - samples[0]["cpu_seconds"],
              "scope": "Owned API process tree RSS/CPU including the Windows interpreter child; shared Ollama/GPU memory is excluded."}
    return {"elapsed_s": round(elapsed, 3), "offered_requests_per_minute": 60 / interval,
            "completed_per_minute": len(rows) * 60 / elapsed, "summary": summary, "memory": memory,
            "rows": rows, "samples": [{**s, "t": round(s["t"] - start, 3)} for s in samples],
            "passed": all(r["http_status"] == 200 and r.get("correct") for r in rows)
                      and summary["success_p95_s"] <= budgets["successful_request_p95_max_seconds"]
                      and memory["peak_api_rss_mib"] <= budgets["api_rss_max_mib"]
                      and growth <= budgets["retained_rss_growth_max_mib"]}


def recovery(runtime, budgets):
    rows = []
    query = {"sql": "SELECT value FROM v_indicator_series WHERE country_name='Indonesia' AND indicator_name='Population, total' AND year=2021"}
    for name, proxy in [("model", runtime.model), ("database", runtime.db)]:
        for mode in ["reset", "blackhole"]:
            proxy.fault(mode)
            try:
                began = time.monotonic()
                status, body = health(runtime)
                failed = request(runtime, "DOC" if name == "model" else "SQL",
                                 path="/ask" if name == "model" else "/sql",
                                 payload=None if name == "model" else query, timeout=20)
                detection = time.monotonic() - began
            finally:
                proxy.fault("allow")
            started = time.monotonic()
            probe = request(runtime, "DOC")
            numeric = request(runtime, "SQL", path="/sql", payload=query)
            elapsed = time.monotonic() - started
            rows.append({"dependency": name, "fault": mode, "health_http": status,
                         "health_status": body.get("status"), "during_fault": failed,
                         "detection_and_rejection_s": round(detection, 3), "after_restore": [probe, numeric],
                         "recovery_s": round(elapsed, 3), "api_restarted": False,
                         "passed": status == 200 and body.get("status") == "degraded"
                         and failed["http_status"] == 503 and detection <= budgets["dependency_failure_max_seconds"]
                         and bool(probe.get("correct")) and bool(numeric.get("correct"))
                         and elapsed <= budgets["recovery_max_seconds"]})
            print(f"recovery {name}/{mode}: {rows[-1]['passed']}", flush=True)
    runtime.model.interrupted.clear()
    runtime.model.interrupt_generation = True
    interrupted = request(runtime, "DOC")
    recovered = request(runtime, "DOC")
    midflight = {"generation_connection_interrupted": runtime.model.interrupted.is_set(),
                 "response": interrupted, "recovered": recovered,
                 "passed": runtime.model.interrupted.is_set() and interrupted["http_status"] == 200
                 and interrupted.get("status") in {"partial", "abstained"} and bool(recovered.get("correct"))}
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(request, runtime, "DOC")
        time.sleep(.5)
        started = time.monotonic()
        runtime.stop(crash=True)
        lost = pending.result(timeout=10)
    runtime.start()
    restored = request(runtime, "DOC")
    numeric = request(runtime, "SQL", path="/sql", payload=query)
    crash = {"interrupted_request": lost, "after_restart": [restored, numeric],
             "recovery_s": round(time.monotonic() - started, 3),
             "passed": lost["http_status"] == 0 and bool(restored.get("correct")) and bool(numeric.get("correct"))
             and time.monotonic() - started <= budgets["recovery_max_seconds"]}
    return {"dependency_faults": rows, "inflight_model_failure": midflight, "api_process_crash": crash,
            "passed": all(r["passed"] for r in rows) and midflight["passed"] and crash["passed"]}


def rate_recovery(runtime, budgets):
    statuses = []
    with httpx.Client(base_url=runtime.url, headers=runtime.headers, timeout=10, trust_env=False) as client:
        for _ in range(31):
            statuses.append(client.get("/openapi.json").status_code)
        start = time.monotonic()
        time.sleep(budgets["rate_window_wait_seconds"])
        after = client.get("/openapi.json").status_code
    return {"burst_statuses": statuses, "after_window_status": after,
            "wait_s": round(time.monotonic() - start, 3), "passed": 429 in statuses
            and all(s in {200, 429} for s in statuses) and after == 200}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="reports/raw/100_local_operations.json")
    parser.add_argument("--target-only", action="store_true")
    parser.add_argument("--protocol", default="eval/local_operations_v2.json")
    parser.add_argument("--fail-fast", action="store_true")
    args = parser.parse_args()
    output = ROOT / args.out
    if output.exists():
        raise SystemExit("Preserve existing evidence; choose a new --out filename")
    protocol = ROOT / args.protocol
    budgets = json.loads(protocol.read_text(encoding="utf-8"))
    identity = source_identity()
    result = {"scope": budgets["scope"], "identity": identity, "protocol": str(protocol.relative_to(ROOT)),
              "runtime_profile": {"public_mode": True, "active_workers": 2, "queued_requests": 3,
                                  "cpu_inference_threads": 4, "reranker_batch_size": 15, "queue_wait_seconds": 24, "preload_models": True,
                                  "dependency_path": "loopback TCP proxies, IPv4"},
              "protocol_sha256": hashlib.sha256(protocol.read_bytes()).hexdigest(),
              "budgets": budgets, "host": {"system": platform.system(), "logical_cpus": psutil.cpu_count(),
              "ram_gib": round(psutil.virtual_memory().total / 1024**3, 2)},
              "phases": {}, "cleanup": {}, "local_operations_gate": "IN_PROGRESS",
              "public_production_gate": "NOT_MET"}
    def checkpoint():
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    checkpoint()
    try:
        with isolated_runtime(result["cleanup"]) as runtime, httpx.Client(
                base_url=runtime.url, headers=runtime.headers, timeout=65, trust_env=False,
                limits=httpx.Limits(max_connections=32, max_keepalive_connections=16)) as client:
            runtime.http_client = client
            warm = [request(runtime, name) for name in CASES]
            result["phases"]["warmup"] = {"rows": warm, "passed": all(r.get("correct") and r["elapsed_s"] <= budgets["warmup_max_seconds"] for r in warm)}
            checkpoint()
            phases = [("five_users", target_users)] if args.target_only else [
                ("five_users", target_users), ("five_document", lambda r, b: target_users(r, b, ["DOC"] * 5)),
                ("bursts", bursts), ("soak", soak),
                ("recovery", recovery), ("rate_recovery", rate_recovery)]
            for name, function in phases:
                try:
                    result["phases"][name] = function(runtime, budgets)
                except Exception as exc:
                    result["phases"][name] = {"passed": False, "error_type": type(exc).__name__}
                checkpoint()
                print(name, result["phases"][name]["passed"], flush=True)
                if args.fail_fast and not result["phases"][name]["passed"]:
                    break
    except Exception as exc:
        result["runner_error_type"] = type(exc).__name__
    finally:
        result["source_unchanged"] = source_identity() == identity
        good = (not args.target_only and "runner_error_type" not in result and result["source_unchanged"]
                and len(result["phases"]) == 7 and all(p["passed"] for p in result["phases"].values())
                and all(result["cleanup"].values()))
        result["local_operations_gate"] = "PASS" if good else ("PARTIAL_RUN" if args.target_only else "NOT_MET")
        checkpoint()
    print(json.dumps({"gate": result["local_operations_gate"], "phases": {k: v["passed"] for k, v in result["phases"].items()}}, indent=2))
    return int(not all(p["passed"] for p in result["phases"].values()) or "runner_error_type" in result)


if __name__ == "__main__":
    raise SystemExit(main())
