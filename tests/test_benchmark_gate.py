import hashlib
import importlib.util
import json
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("realistic_gate", ROOT / "scripts/verify_realistic_readiness.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


@pytest.fixture
def evidence(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    dataset = tmp_path / "eval/cases.jsonl"
    write(dataset, {"qid": "q1", "question": "Apa itu sensor?", "category": "DOC",
                    "expected_status": "answered", "required_claims": ["Sensor mendeteksi suhu."]})
    write(dataset.with_suffix(".meta.json"), {"sha256": gate.digest(dataset), "origin": "test"})
    for path in ["prompts/synthesizer/v12.yaml", "config/source_quality.yaml"]:
        write(tmp_path / path, {})
    raw = {"dataset": "eval/cases.jsonl", "dataset_sha256": gate.digest(dataset),
           "implementation_sha256": hashlib.sha256(b"").hexdigest(),
           "prompt_sha256": gate.digest(tmp_path / "prompts/synthesizer/v12.yaml"),
           "source_policy_sha256": gate.digest(tmp_path / "config/source_quality.yaml"),
           "results": [{"qid": "q1", "status": "answered", "elapsed_s": 1}]}
    write(tmp_path / "raw.json", raw)
    review = {"raw_sha256": gate.digest(tmp_path / "raw.json"), "dataset_sha256": gate.digest(dataset),
              "reviewer": "test", "rows": [{"qid": "q1", "claim_present_and_supported": [True],
              "unsupported_material_claim_present": False, "notes": "Reviewed."}]}
    write(tmp_path / "review.json", review)
    return raw, review


def test_missing_semantic_review_fails_closed(evidence):
    _, review = evidence
    review["rows"] = []
    write(gate.ROOT / "review.json", review)
    with pytest.raises(AssertionError, match="Missing semantic"):
        gate.summarize("raw.json", "review.json")


def test_unsupported_claim_cannot_pass_coverage_or_silent_omission_gate(evidence):
    _, review = evidence
    review["rows"][0]["claim_present_and_supported"] = [False]
    write(gate.ROOT / "review.json", review)
    summary = gate.summarize("raw.json", "review.json")
    assert summary["measured_quality_gate"] == "NOT_MET"
    assert summary["silent_incomplete_qids"] == ["q1"]
    assert summary["semantic_source_claim_coverage"]["rate"] == 0


def test_stale_answer_review_is_rejected(evidence):
    raw, _ = evidence
    raw["results"][0]["status"] = "partial"
    write(gate.ROOT / "raw.json", raw)
    with pytest.raises(AssertionError, match="different answers"):
        gate.summarize("raw.json", "review.json")


def test_local_quality_pass_does_not_open_public_production_gate(evidence):
    summary = gate.summarize("raw.json", "review.json")
    assert summary["measured_quality_gate"] == "PASS"
    assert summary["public_production_gate"] == "NOT_MET"


def test_missing_numeric_half_does_not_make_a_correct_partial_warning_false(evidence):
    raw, review = evidence
    dataset = gate.ROOT / "eval/cases.jsonl"
    item = json.loads(dataset.read_text(encoding="utf-8"))
    item.update(category="HYBRID", expected_status="partial", reference_sql="SELECT value FROM v_indicator_series", reference_rows=[])
    write(dataset, item)
    write(dataset.with_suffix(".meta.json"), {"sha256": gate.digest(dataset), "origin": "test"})
    raw["dataset_sha256"] = gate.digest(dataset)
    raw["results"][0].update(status="partial", sql_result_correct=True)
    write(gate.ROOT / "raw.json", raw)
    review.update(raw_sha256=gate.digest(gate.ROOT / "raw.json"), dataset_sha256=gate.digest(dataset))
    write(gate.ROOT / "review.json", review)
    summary = gate.summarize("raw.json", "review.json")
    assert summary["false_partial_flags"] == 0
    assert summary["partial_detection"] == {"correct": 1, "total": 1}


def test_equal_numeric_values_do_not_hide_wrong_country_or_year_filters():
    reference = "SELECT value FROM v_indicator_series WHERE country_name='Indonesia' AND year=2022"
    assert gate.sql_filters_match("SELECT value FROM v_indicator_series WHERE year=2022 AND country_name='Indonesia' LIMIT 200", reference)
    assert not gate.sql_filters_match("SELECT value FROM v_indicator_series WHERE year=2022 AND country_name='Vietnam' LIMIT 200", reference)
    assert not gate.sql_filters_match("SELECT value FROM v_indicator_series WHERE year=2021 AND country_name='Indonesia' LIMIT 200", reference)


def test_portable_source_identity_accepts_only_line_ending_changes(tmp_path):
    portable = runpy.run_path(str(ROOT / "scripts/record_release_integrity.py"))["portable_source_digest"]
    source = tmp_path / "src/nusalens/example.py"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"value = 1\r\n")
    before = portable(tmp_path)
    source.write_bytes(b"value = 1\n")
    assert portable(tmp_path) == before
    source.write_bytes(b"value = 2\n")
    assert portable(tmp_path) != before
