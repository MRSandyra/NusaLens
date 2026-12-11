"""Combine unchanged local operational evidence; never certify a public host."""
import hashlib
import json
from pathlib import Path
import runpy
import math
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
source_identity = runpy.run_path(str(ROOT / "scripts/local_validation_runtime.py"))["source_identity"]


def valid_waves(section, document_only=False):
    waves = section.get("waves", [])
    return len(waves) == 3 and all(
        len(wave.get("users", [])) == 5
        and Counter(user["case"] for user in wave["users"]) == (Counter({"DOC": 5}) if document_only else Counter({"DOC": 2, "SQL": 2, "HYBRID": 1}))
        and all(user.get("attempts") and user["attempts"][-1].get("http_status") == 200
                and user["attempts"][-1].get("correct") is True and 0 <= user["elapsed_s"] <= 30
                for user in wave["users"]) for wave in waves)


def valid_pressure(section, budgets=None):
    budgets = budgets or {"overload_completion_max_seconds": 54, "queue_wait_seconds": 24,
                          "queue_expiry_response_max_seconds": 26}
    rows = section.get("rows", [])
    if len(rows) != 42:
        return False
    for level in [2, 4, 8]:
        for number in range(1, 4):
            group = [r for r in rows if r.get("concurrency") == level and r.get("round") == number]
            if len(group) != level:
                return False
            if level <= 5:
                if not all(r["http_status"] == 200 and r.get("correct") is True and 0 <= r["elapsed_s"] <= 30 for r in group):
                    return False
                continue
            full = [r for r in group if r.get("rejection_code") == "capacity_full"]
            expired = [r for r in group if r.get("rejection_code") == "queue_wait_expired"]
            answered = [r for r in group if r["http_status"] == 200]
            if len(full) != 3 or len(expired) + len(answered) != 5:
                return False
            if not all(r["http_status"] == 503 and r.get("retry_after") and 0 <= r["elapsed_s"] <= 2 for r in full):
                return False
            if not all(r["http_status"] == 503 and r.get("retry_after") and
                       budgets["queue_wait_seconds"] - .25 <= r["elapsed_s"] <= budgets["queue_expiry_response_max_seconds"] for r in expired):
                return False
            if not all(r.get("correct") is True and 0 <= r["elapsed_s"] <= budgets["overload_completion_max_seconds"] for r in answered):
                return False
    return True


def valid_soak(section, max_rss_mib=4096):
    rows = section.get("rows", [])
    memory = section.get("memory", {})
    return (len(rows) == 60 and section.get("elapsed_s", 0) >= 600
            and all(r["http_status"] == 200 and r.get("correct") is True and r["elapsed_s"] >= 0 for r in rows)
            and sorted(r["elapsed_s"] for r in rows)[math.ceil(.95 * len(rows)) - 1] <= 30
            and 0 < memory.get("peak_api_rss_mib", 0) <= max_rss_mib
            and memory.get("retained_growth_mib", float("inf")) <= 256
            and memory.get("api_cpu_seconds", 0) > 0 and len(section.get("samples", [])) >= 590)


def valid_recovery(section):
    faults = section.get("dependency_faults", [])
    if {(r["dependency"], r["fault"]) for r in faults} != {(d, f) for d in ["model", "database"] for f in ["reset", "blackhole"]} or len(faults) != 4:
        return False
    def recovered(rows):
        return len(rows) == 2 and all(r["http_status"] == 200 and r.get("correct") is True for r in rows)
    if not all(r["health_http"] == 200 and r["health_status"] == "degraded" and r["during_fault"]["http_status"] == 503
               and r["detection_and_rejection_s"] <= 15 and r["api_restarted"] is False
               and recovered(r["after_restore"]) and r["recovery_s"] <= 60 for r in faults):
        return False
    interrupted, crash = section.get("inflight_model_failure", {}), section.get("api_process_crash", {})
    return (interrupted.get("generation_connection_interrupted") is True
            and interrupted["response"]["http_status"] == 200 and interrupted["response"]["status"] in {"partial", "abstained"}
            and interrupted["recovered"]["http_status"] == 200 and interrupted["recovered"].get("correct") is True
            and crash["interrupted_request"]["http_status"] == 0 and recovered(crash["after_restart"])
            and crash["recovery_s"] <= 60)


def summarize():
    def read(name):
        return json.loads((ROOT / "reports/raw" / name).read_text(encoding="utf-8"))
    baseline = read("127_local_operations_nominal_overload.json")
    restore = read("103_local_backup_restore.json")
    preparation = read("104_user_acceptance_preparation.json")
    current = source_identity()
    protocol_file = ROOT / "eval/local_operations_v5.json"
    protocol = hashlib.sha256(protocol_file.read_bytes()).hexdigest()
    budgets = json.loads(protocol_file.read_text(encoding="utf-8"))
    same = baseline["identity"] == current
    migration_dir = ROOT / "src/nusalens/warehouse/migrations"
    schema_hash = hashlib.sha256(b"".join(p.name.encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n")
                                         for p in sorted(migration_dir.glob("*.sql")))).hexdigest()
    phases = baseline["phases"]
    wanted = {"warmup", "five_users", "five_document", "bursts", "soak", "recovery", "rate_recovery"}
    criteria = {"same_current_application": same,
                "same_frozen_budgets": baseline["protocol_sha256"] == protocol,
                "full_original_run_and_cleanup": set(phases) == wanted and baseline["source_unchanged"]
                 and baseline["cleanup"].get("owned_api_and_proxies_stopped") is True
                 and baseline["cleanup"].get("temporary_roles_removed") is True,
                "warmup_and_five_user_waves": phases.get("warmup", {}).get("passed") is True
                 and valid_waves(phases.get("five_users", {})) and valid_waves(phases.get("five_document", {}), True),
                "ten_minute_soak": valid_soak(phases.get("soak", {}), budgets["api_rss_max_mib"]),
                "live_recovery": valid_recovery(phases.get("recovery", {})),
                "rate_window_recovers": phases.get("rate_recovery", {}).get("passed") is True,
                "bounded_pressure": valid_pressure(phases.get("bursts", {}), budgets),
                "encrypted_full_backup_restore": restore.get("local_backup_restore_gate") == "PASS"
                 and restore.get("migrations_sha256") == schema_hash
                 and len(restore["checks"]) == 9 and all(restore["checks"].values())
                 and bool(restore["source_manifest"]["tables"])
                 and restore["source_manifest"] == restore["restored_manifest"] and restore["restore_and_verification_s"] <= 300,
                "real_user_protocol_prepared": preparation.get("prepared") is True
                 and preparation["protocol_sha256"] == hashlib.sha256((ROOT / preparation["protocol"]).read_bytes()).hexdigest()}
    return {"identity": current, "local_operations_gate": "PASS" if all(criteria.values()) else "NOT_MET",
            "criteria": criteria,
            "previous_failed_runs": ["reports/raw/101_initial_five_users.json", "reports/raw/100_local_operations.json", "reports/raw/102_local_capacity.json", "reports/raw/116_local_operations_after_recovery.json"],
            "five_mixed": phases["five_users"],
            "five_document": phases["five_document"],
            "pressure": phases["bursts"]["summary"],
            "soak": {k: v for k, v in phases["soak"].items() if k not in {"rows", "samples"}},
            "recovery": phases["recovery"],
            "backup_restore_s": restore.get("restore_and_verification_s"),
            "user_acceptance_gate": preparation["user_acceptance_gate"],
            "public_production_gate": "NOT_MET",
            "limits": ["User-approved 6 GiB API RSS profile, two active model requests, three queued, four CPU inference threads and FP32 batch size fifteen. Ten minutes is a short soak, not a long-duration reliability guarantee.",
                       "TCP link reset/blackhole and one interrupted generation, not a restart of the shared DB/model services.",
                       "Backup restored on the same local cluster; off-host retention/key management and disaster recovery remain unverified.",
                       "No actual participants yet; no external HTTPS or target-host capacity/recovery/rollback/monitoring evidence."]}


if __name__ == "__main__":
    print(json.dumps(summarize(), ensure_ascii=False, indent=2))
