from pathlib import Path
import runpy

GATE = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/verify_local_operations.py"))


def test_pass_flag_cannot_replace_measured_five_user_rows():
    assert not GATE["valid_waves"]({"passed": True, "waves": []})
    wave = {"users": [{"case": "DOC", "elapsed_s": 1, "attempts": [{"http_status": 200, "correct": True}]} for _ in range(5)]}
    assert GATE["valid_waves"]({"waves": [wave] * 3}, True)
    assert not GATE["valid_waves"]({"waves": [wave] * 3})
    wave["users"][0]["elapsed_s"] = 31
    assert not GATE["valid_waves"]({"waves": [wave] * 3}, True)


def test_empty_pressure_or_launcher_only_memory_cannot_pass():
    assert not GATE["valid_pressure"]({"passed": True, "rows": []})
    assert not GATE["valid_soak"]({"passed": True, "elapsed_s": 600, "rows": [], "memory": {"api_cpu_seconds": 0}})
    assert not GATE["valid_recovery"]({"passed": True, "dependency_faults": []})


def test_overload_queue_expiry_is_distinct_from_immediate_rejection_and_nominal_slo():
    rows = []
    for level in [2, 4, 8]:
        for number in range(1, 4):
            batch = [{"http_status": 200, "correct": True, "elapsed_s": 25} for _ in range(min(level, 4))]
            if level == 8:
                batch[0]["elapsed_s"] = 30.5
                batch += [{"http_status": 503, "retry_after": "5", "elapsed_s": .02,
                           "rejection_code": "capacity_full"} for _ in range(3)]
                batch += [{"http_status": 503, "retry_after": "5", "elapsed_s": 24,
                           "rejection_code": "queue_wait_expired"}]
            rows.extend({**row, "concurrency": level, "round": number} for row in batch)
    assert GATE["valid_pressure"]({"rows": rows})
    rows[0]["elapsed_s"] = 30.01
    assert not GATE["valid_pressure"]({"rows": rows})
    rows[0]["elapsed_s"] = 25
    rows[-1]["elapsed_s"] = 26.01
    assert not GATE["valid_pressure"]({"rows": rows})
