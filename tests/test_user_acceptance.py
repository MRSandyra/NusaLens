import importlib.util
import json
import hashlib
import copy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("acceptance", ROOT / "scripts/user_acceptance.py")
uat = importlib.util.module_from_spec(spec)
spec.loader.exec_module(uat)
PROTOCOL = json.loads((ROOT / "eval/user_acceptance_v1.json").read_text(encoding="utf-8"))


def test_empty_user_evidence_never_passes():
    result = uat.evaluate(PROTOCOL, [], [], {}, [], [], [])
    assert result["user_acceptance_gate"] == "NOT_MET"
    assert result["public_production_gate"] == "NOT_MET"
    assert not result["criteria"]["response_latency"]


def natural_questions():
    # Unit-test fixtures only, never actual-user acceptance evidence.
    participants = [{"participant_id": f"P{i:02}", "consent": True, "target_role": "test fixture"} for i in range(1, 6)]
    questions = [{"qid": f"test-{i}-{j}", "participant_id": f"P{i:02}", "origin": "participant",
                  "question": f"Fixture question {i}/{j}", "task_goal": "test fixture"}
                 for i in range(1, 6) for j in range(10)]
    return participants, questions


def test_agent_authored_questions_cannot_be_substituted_for_participant_questions():
    participants, questions = natural_questions()
    assert not uat.validate_questions(PROTOCOL, participants, questions)
    questions[0]["origin"] = "agent"
    assert uat.validate_questions(PROTOCOL, participants, questions)


def test_consent_duplicates_and_sample_concentration_are_checked():
    participants, questions = natural_questions()
    participants[0]["consent"] = False
    questions[1]["question"] = questions[0]["question"]
    for row in questions[:30]:
        row["participant_id"] = "P01"
    issues = uat.validate_questions(PROTOCOL, participants, questions)
    assert any("consent" in i for i in issues)
    assert any("duplicate questions" in i for i in issues)
    assert any("dominates" in i for i in issues)


def test_unreviewed_capture_and_automatic_reviewers_fail_closed():
    participants, questions = natural_questions()
    capture = {"completed": True, "responses": [
        {"qid": q["qid"], "question": q["question"], "elapsed_s": 1, "http_status": 200,
         "body": {"status": "answered"}} for q in questions]}
    result = uat.evaluate(PROTOCOL, participants, questions, capture, [],
                          [{"reviewer_id": "agent", "is_human": False}], [])
    assert result["user_acceptance_gate"] == "NOT_MET"
    assert any("human reviewer" in issue for issue in result["issues"])
    assert result["claims"]["supported"] == 0


def reviewed_fixture():
    participants, questions = natural_questions()
    capture, ratings, reviews = {"completed": True, "responses": []}, [], []
    reviewers = [{"reviewer_id": name, "is_human": True, "attestation": PROTOCOL["reviewer_attestation"]}
                 for name in ["R01", "R02"]]
    for i, question in enumerate(questions):
        route = "DOC" if i < 15 else "SQL" if i < 30 else "HYBRID" if i < 45 else "ABSTAIN"
        status = "partial" if i < 5 else "abstained" if i >= 45 else "answered"
        row = {"qid": question["qid"], "question": question["question"], "http_status": 200,
               "body": {"status": status}, "elapsed_s": 1}
        capture["responses"].append(row)
        hashed = hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        ratings.append({"qid": question["qid"], "participant_id": question["participant_id"],
                        "response_sha256": hashed, "authored_question": True, "read_answer_and_sources": True,
                        "task_success": True, "usefulness_1_to_5": 5, "notes": "Unit-test fixture only"})
        for name in ["R01", "R02"]:
            reviews.append({"qid": question["qid"], "reviewer_id": name, "response_sha256": hashed,
                            "question_route": route, "expected_status": status, "answer_complete": status == "answered",
                            "unsupported_material_claim": False, "required_claims": [] if status == "abstained" else [
                                {"claim": "Fixture", "source_checked": "Unit-test fixture only",
                                 "supported_by_cited_evidence": True, "factually_correct": True}],
                            "unanswered_parts": ["Fixture"] if status == "partial" else [],
                            "numeric_values_and_filters_correct": True,
                            "numeric_reference_check": "Unit-test fixture only", "notes": "Unit-test fixture only"})
    return [PROTOCOL, participants, questions, capture, ratings, reviewers, reviews]


def test_complete_schema_can_pass_acceptance_without_clearing_host_gate():
    result = uat.evaluate(*reviewed_fixture())
    assert result["user_acceptance_gate"] == "PASS"
    assert result["public_production_gate"] == "NOT_MET"


def test_changed_answer_or_disagreeing_review_is_not_accepted():
    changed = copy.deepcopy(reviewed_fixture())
    changed[3]["responses"][0]["body"]["status"] = "answered"
    assert uat.evaluate(*changed)["user_acceptance_gate"] == "NOT_MET"
    disputed = reviewed_fixture()
    disputed[-1][0]["required_claims"][0]["factually_correct"] = False
    assert uat.evaluate(*disputed)["user_acceptance_gate"] == "NOT_MET"


def test_null_text_is_missing_evidence_instead_of_the_word_none():
    participants, questions = natural_questions()
    participants[0]["target_role"] = None
    questions[0]["task_goal"] = None
    assert uat.validate_questions(PROTOCOL, participants, questions)
    missing_rating = reviewed_fixture()
    missing_rating[4][0]["notes"] = None
    assert uat.evaluate(*missing_rating)["user_acceptance_gate"] == "NOT_MET"
    missing_source = reviewed_fixture()
    for review in missing_source[-1][:2]:
        review["required_claims"][0]["source_checked"] = None
    assert uat.evaluate(*missing_source)["user_acceptance_gate"] == "NOT_MET"


def test_natural_overlap_between_participants_is_retained():
    participants, questions = natural_questions()
    questions[10]["question"] = questions[0]["question"]
    assert not uat.validate_questions(PROTOCOL, participants, questions)
