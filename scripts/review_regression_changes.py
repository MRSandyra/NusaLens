"""Expose answer/evidence differences for manual review; never infer review labels."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ["summary", "status", "sources", "evidence_chunks", "sql", "sql_rows", "sql_columns"]


def main():
    pairs = [("88_v12_release_benchmark.json", "105_release_after_queue.json", 120),
             ("89_v12_confirmation.json", "106_confirmation_after_queue.json", 40)]
    cohorts = []
    for old_name, new_name, expected in pairs:
        old_path, new_path = [ROOT / "reports/raw" / name for name in [old_name, new_name]]
        old, new = [json.loads(path.read_text(encoding="utf-8")) for path in [old_path, new_path]]
        old_rows, new_rows = [{r["qid"]: r for r in run["results"]} for run in [old, new]]
        assert len(new["results"]) == len(new_rows) == expected and set(old_rows) == set(new_rows), "Incomplete or duplicate results"
        assert old["dataset_sha256"] == new["dataset_sha256"], "Different datasets"
        differences = []
        for qid, row in new_rows.items():
            changed = [key for key in FIELDS if row.get(key) != old_rows[qid].get(key)]
            if changed:
                differences.append({"qid": qid, "changed_fields": changed,
                                    "before": {key: old_rows[qid].get(key) for key in changed},
                                    "after": {key: row.get(key) for key in changed}})
        cohorts.append({"old_run": old_name, "new_run": new_name,
                        "new_raw_sha256": hashlib.sha256(new_path.read_bytes()).hexdigest(),
                        "questions": expected, "identical_answer_and_evidence_rows": expected - len(differences),
                        "differences": differences})
    result = {"purpose": "Manual review aid. No semantic, factual or human-acceptance labels are inferred.", "cohorts": cohorts}
    (ROOT / "reports/raw/128_regression_comparison.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps([{k: v for k, v in cohort.items() if k != "differences"} for cohort in cohorts], indent=2))


if __name__ == "__main__":
    main()
