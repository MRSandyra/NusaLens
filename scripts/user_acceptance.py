"""Collect participant-authored questions and fail closed until real human evidence exists."""
import argparse
from collections import Counter
import hashlib
import json
import math
import re
import statistics
import time

from local_validation_runtime import ROOT, isolated_runtime, source_identity
import httpx

PROTOCOL = ROOT / "eval/user_acceptance_v1.json"
PRIVATE_ROOT = ROOT / "data/user_validation"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def nonempty_text(value):
    return isinstance(value, str) and bool(value.strip())


def question_key(question):
    value = question.get("question")
    return value.strip().casefold() if isinstance(value, str) else ""


def validate_questions(protocol, participants, questions):
    issues = []
    pids = [p.get("participant_id") for p in participants]
    qids = [q.get("qid") for q in questions]
    if len(set(pids)) != len(pids) or any(not re.fullmatch(r"P[0-9]{2,3}", p or "") for p in pids):
        issues.append("participant IDs must be unique pseudonyms such as P01")
    if len(set(qids)) != len(qids) or any(not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", q or "") for q in qids):
        issues.append("question IDs must be nonempty and unique")
    if len(participants) < protocol["minimum_participants"] or len(questions) < protocol["minimum_questions"]:
        issues.append("not enough actual participants or questions")
    if any(p.get("consent") is not True or not nonempty_text(p.get("target_role")) for p in participants):
        issues.append("all participants need informed consent and a target-user role")
    counts = Counter(q.get("participant_id") for q in questions)
    if any(counts[pid] < protocol["minimum_questions_per_participant"] for pid in pids):
        issues.append("each participant must contribute the required number of questions")
    if counts and max(counts.values()) / max(1, len(questions)) > protocol["maximum_participant_share"]:
        issues.append("one participant dominates the sample")
    if any(q.get("participant_id") not in pids or q.get("origin") != protocol["origin_required"]
           or not isinstance(q.get("question"), str) or not 1 <= len(q["question"].strip()) <= 1000
           or not nonempty_text(q.get("task_goal")) for q in questions):
        issues.append("questions must be participants' own bounded questions with a task goal")
    if len({question_key(q) for q in questions}) < protocol["minimum_distinct_questions"]:
        issues.append("not enough distinct natural questions; retain legitimate repeats and collect additional needs")
    if any(len({question_key(q) for q in questions if q.get("participant_id") == pid})
           < protocol["minimum_questions_per_participant"] for pid in pids):
        issues.append("duplicate questions cannot replace each participant's required distinct tasks")
    return issues


def session_integrity(directory):
    manifest = json.loads((directory / "session.json").read_text(encoding="utf-8"))
    assert manifest["protocol_sha256"] == digest(PROTOCOL), "Protocol changed; start a new session"
    assert manifest["identity"] == source_identity(), "Application changed; start a new session"
    for filename in ("participants.jsonl", "questions.jsonl"):
        assert manifest["frozen_inputs"][filename] == digest(directory / filename), "Frozen input changed"
    return manifest


def evaluate(protocol, participants, questions, capture, ratings, reviewers, reviews):
    issues = validate_questions(protocol, participants, questions)
    responses = capture.get("responses", [])
    if not capture.get("completed") or len(responses) != len(questions):
        issues.append("capture is incomplete")
    results = {r.get("qid"): r for r in responses}
    if len(results) != len(responses) or set(results) != {q.get("qid") for q in questions}:
        issues.append("missing or duplicate captured responses")
    human = {r.get("reviewer_id") for r in reviewers if isinstance(r.get("reviewer_id"), str)
             and re.fullmatch(r"R[0-9]{2,3}", r["reviewer_id"]) and r.get("is_human") is True
             and r.get("attestation") == protocol["reviewer_attestation"]}
    if len(human) != len(reviewers) or len(human) < protocol["human_reviewers_per_question"]:
        issues.append("independent human reviewer attestations are missing")
    by_qid = {}
    for row in reviews:
        by_qid.setdefault(row.get("qid"), []).append(row)
    by_rating = {r.get("qid"): r for r in ratings}
    if len(by_rating) != len(ratings) or set(by_rating) != set(results):
        issues.append("one participant rating is required per captured question")
    supported = total = unsupported = silent = partial_count = partial_correct = safe_count = safe_correct = 0
    false_partial = complete_count = numeric_total = numeric_correct = task_success = 0
    routes = Counter()
    route_questions = {name: set() for name in ["DOC", "SQL", "HYBRID", "ABSTAIN"]}
    partial_questions, safe_questions = set(), set()
    route_supported = Counter()
    route_claims = Counter()
    usefulness = []
    latencies = []
    for question in questions:
        qid = question.get("qid")
        result = results.get(qid, {})
        body = result.get("body", {})
        if (result.get("http_status") != 200 or result.get("question") != question.get("question")
                or body.get("status") not in {"answered", "partial", "abstained"}):
            issues.append(f"{qid}: failed or mismatched response")
        latency = result.get("elapsed_s")
        if isinstance(latency, (int, float)) and latency >= 0:
            latencies.append(latency)
        else:
            issues.append(f"{qid}: missing latency")
        response_hash = hashlib.sha256(json.dumps(result, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        rating = by_rating.get(qid, {})
        if (rating.get("participant_id") != question.get("participant_id")
                or rating.get("response_sha256") != response_hash
                or rating.get("authored_question") is not True or rating.get("read_answer_and_sources") is not True
                or type(rating.get("task_success")) is not bool
                or type(rating.get("usefulness_1_to_5")) is not int
                or not 1 <= rating.get("usefulness_1_to_5", 0) <= 5
                or not nonempty_text(rating.get("notes"))):
            issues.append(f"{qid}: incomplete participant rating")
        else:
            task_success += rating["task_success"]
            usefulness.append(rating["usefulness_1_to_5"])
        labels = by_qid.get(qid, [])
        if (len(labels) != protocol["human_reviewers_per_question"]
                or len({r.get("reviewer_id") for r in labels}) != len(labels)
                or any(r.get("reviewer_id") not in human or r.get("response_sha256") != response_hash for r in labels)):
            issues.append(f"{qid}: two distinct human reviews bound to this answer are required")
            continue
        compared = [{k: v for k, v in label.items() if k not in {"reviewer_id", "notes"}} for label in labels]
        if any(label != compared[0] for label in compared[1:]):
            issues.append(f"{qid}: resolve reviewer disagreements explicitly")
            continue
        label = labels[0]
        expected = label.get("expected_status")
        route = label.get("question_route")
        claims = label.get("required_claims")
        if (expected not in {"answered", "partial", "abstained"} or route not in {"DOC", "SQL", "HYBRID", "ABSTAIN"}
                or not isinstance(claims, list) or (expected != "abstained" and not claims)
                or type(label.get("unsupported_material_claim")) is not bool
                or type(label.get("answer_complete")) is not bool
                or any(not nonempty_text(r.get("notes")) for r in labels)):
            issues.append(f"{qid}: incomplete semantic review")
            continue
        routes[route] += 1
        route_questions[route].add(question_key(question))
        flags = []
        for claim in claims:
            if (not nonempty_text(claim.get("claim")) or not nonempty_text(claim.get("source_checked"))
                    or type(claim.get("supported_by_cited_evidence")) is not bool
                    or type(claim.get("factually_correct")) is not bool):
                issues.append(f"{qid}: every required claim needs explicit source and factual judgments")
                continue
            flags.append(claim["supported_by_cited_evidence"] and claim["factually_correct"])
        supported += sum(flags)
        total += len(claims)
        route_supported[route] += sum(flags)
        route_claims[route] += len(claims)
        unsupported += label["unsupported_material_claim"]
        if expected == "partial":
            partial_count += 1
            partial_questions.add(question_key(question))
            partial_correct += body.get("status") == "partial"
            parts = label.get("unanswered_parts")
            if not isinstance(parts, list) or not parts or not all(nonempty_text(part) for part in parts):
                issues.append(f"{qid}: identify the missing requested parts")
        if expected == "abstained":
            safe_count += 1
            safe_questions.add(question_key(question))
            safe_correct += body.get("status") == "abstained"
        if expected == "answered" and label["answer_complete"] and all(flags):
            complete_count += 1
            false_partial += body.get("status") == "partial"
        if body.get("status") == "answered" and (not label["answer_complete"] or not all(flags) or expected != "answered"):
            silent += 1
        if route in {"SQL", "HYBRID"} and expected != "abstained":
            numeric_total += 1
            if (type(label.get("numeric_values_and_filters_correct")) is not bool
                    or not nonempty_text(label.get("numeric_reference_check"))):
                issues.append(f"{qid}: numeric values, units and all filters need an independent reference check")
            numeric_correct += label.get("numeric_values_and_filters_correct") is True
    count = max(1, len(questions))
    p95 = sorted(latencies)[max(0, math.ceil(.95 * len(latencies)) - 1)] if latencies else None
    criteria = {"complete_consented_human_evidence": not issues,
                "route_coverage": all(len(route_questions[r]) >= protocol["minimum_cases_per_route"] for r in ["DOC", "SQL", "HYBRID"]),
                "enough_required_claims": total >= protocol["minimum_required_claims"],
                "semantic_claim_coverage": supported / max(1, total) >= protocol["semantic_coverage_target"],
                "semantic_coverage_per_route": all(route_supported[r] / max(1, route_claims[r]) >= protocol["semantic_coverage_target"]
                                                   for r in ["DOC", "SQL", "HYBRID"]),
                "all_numeric_references_correct": numeric_total > 0 and numeric_correct == numeric_total,
                "partial_slice": len(partial_questions) >= protocol["minimum_partial_cases"] and partial_correct == partial_count,
                "abstention_slice": len(safe_questions) >= protocol["minimum_abstention_cases"] and safe_correct == safe_count,
                "no_unsupported_material_claims": unsupported == 0,
                "no_silently_incomplete_answers": silent == 0,
                "false_partial_bound": false_partial / max(1, complete_count) <= protocol["maximum_false_partial_rate"],
                "participant_task_success": task_success / count >= protocol["task_success_target"],
                "usefulness": bool(usefulness) and statistics.mean(usefulness) >= protocol["minimum_mean_usefulness"],
                "response_latency": len(latencies) == len(questions) and p95 is not None and p95 <= protocol["response_p95_seconds"]}
    return {"user_acceptance_gate": "PASS" if all(criteria.values()) else "NOT_MET", "issues": issues,
            "participants": len(participants), "questions": len(questions), "criteria": criteria,
            "distinct_questions": len({question_key(q) for q in questions}),
            "claims": {"supported": supported, "total": total}, "routes": dict(routes),
            "numeric": {"correct": numeric_correct, "total": numeric_total},
            "partial": {"correct": partial_correct, "total": partial_count},
            "abstention": {"correct": safe_correct, "total": safe_count},
            "silent_incomplete": silent, "unsupported_material_answers": unsupported,
            "task_success_rate": task_success / count,
            "mean_usefulness": statistics.mean(usefulness) if usefulness else None,
            "response_p95_s": p95, "public_production_gate": "NOT_MET",
            "limits": protocol["scope"] + " Human labels and participant identity are attestations, not independently authenticated by this script."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["init", "freeze", "collect", "review-forms", "verify"])
    parser.add_argument("--dir", default="data/user_validation/session_01")
    args = parser.parse_args()
    directory = (ROOT / args.dir).resolve()
    if not directory.is_relative_to(PRIVATE_ROOT.resolve()) or directory == PRIVATE_ROOT.resolve():
        raise SystemExit("Use a named session inside data/user_validation")
    protocol = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    if args.command == "init":
        directory.mkdir(parents=True, exist_ok=False)
        for filename in ["participants.jsonl", "questions.jsonl", "ratings.jsonl", "reviewers.jsonl", "reviews.jsonl"]:
            (directory / filename).write_text("", encoding="utf-8")
        write_json(directory / "session.json", {"protocol_sha256": digest(PROTOCOL), "identity": source_identity(),
                                               "state": "COLLECTING", "frozen_inputs": {}})
        print("Created empty private forms. No participant results have been invented.")
        return 0
    participants, questions = [read_rows(directory / f) for f in ["participants.jsonl", "questions.jsonl"]]
    if args.command == "freeze":
        manifest = json.loads((directory / "session.json").read_text(encoding="utf-8"))
        assert manifest["state"] == "COLLECTING", "Session already frozen"
        assert manifest["identity"] == source_identity() and manifest["protocol_sha256"] == digest(PROTOCOL)
        issues = validate_questions(protocol, participants, questions)
        if issues:
            print(json.dumps({"user_acceptance_gate": "NOT_MET", "issues": issues}, indent=2))
            return 1
        manifest.update(state="FROZEN", frozen_inputs={f: digest(directory / f) for f in ["participants.jsonl", "questions.jsonl"]})
        write_json(directory / "session.json", manifest)
        print("Natural questions frozen before seeing application answers.")
        return 0
    if args.command == "verify" and not (directory / "capture.json").exists():
        print(json.dumps({"user_acceptance_gate": "NOT_MET", "reason": "No actual-user answers or human reviews collected.",
                          "participants": len(participants), "questions": len(questions), "public_production_gate": "NOT_MET"}, indent=2))
        return 1
    manifest = session_integrity(directory)
    if args.command == "collect":
        output = directory / "capture.json"
        if output.exists():
            raise SystemExit("Capture already exists; never replace observed answers")
        capture = {"identity": manifest["identity"], "protocol_sha256": manifest["protocol_sha256"],
                   "questions_sha256": digest(directory / "questions.jsonl"), "completed": False,
                   "responses": [], "cleanup": {}}
        try:
            with isolated_runtime(capture["cleanup"]) as runtime, httpx.Client(
                    base_url=runtime.url, headers=runtime.headers, timeout=35, trust_env=False) as client:
                for question in questions:
                    began = time.monotonic()
                    row = {"qid": question["qid"], "question": question["question"]}
                    try:
                        response = client.post("/ask", json={"question": question["question"]})
                        row.update(http_status=response.status_code, body=response.json())
                    except Exception as exc:
                        row.update(http_status=0, error_type=type(exc).__name__, body={})
                    row["elapsed_s"] = round(time.monotonic() - began, 4)
                    capture["responses"].append(row)
                    write_json(output, capture)
                    time.sleep(max(0, 3 - (time.monotonic() - began)))
            capture["completed"] = len(capture["responses"]) == len(questions)
        finally:
            capture["source_unchanged"] = source_identity() == manifest["identity"]
            write_json(output, capture)
        print("Captured actual supplied questions. Human review and participant ratings are still required.")
        return 0
    capture = json.loads((directory / "capture.json").read_text(encoding="utf-8"))
    assert capture["identity"] == manifest["identity"] and capture["source_unchanged"]
    assert capture["protocol_sha256"] == manifest["protocol_sha256"]
    assert capture["questions_sha256"] == digest(directory / "questions.jsonl")
    if args.command == "review-forms":
        assert not (directory / "review_binding.json").exists(), "Forms already bound to a capture"
        assert all(not (directory / f).read_text(encoding="utf-8").strip() for f in ["ratings.jsonl", "reviews.jsonl"])
        questions_by_id = {q["qid"]: q for q in questions}
        for response in capture["responses"]:
            qid = response["qid"]
            hashed = hashlib.sha256(json.dumps(response, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            rating = {"qid": qid, "participant_id": questions_by_id[qid]["participant_id"],
                      "response_sha256": hashed, "authored_question": None, "read_answer_and_sources": None,
                      "task_success": None, "usefulness_1_to_5": None, "notes": ""}
            with (directory / "ratings.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(rating, ensure_ascii=False) + "\n")
            for reviewer in ["R01", "R02"]:
                label = {"qid": qid, "reviewer_id": reviewer, "response_sha256": hashed,
                         "question_route": None, "expected_status": None, "answer_complete": None,
                         "unsupported_material_claim": None, "required_claims": [], "unanswered_parts": [],
                         "numeric_values_and_filters_correct": None, "numeric_reference_check": "", "notes": ""}
                with (directory / "reviews.jsonl").open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(label, ensure_ascii=False) + "\n")
        write_json(directory / "review_binding.json", {"capture_sha256": digest(directory / "capture.json")})
        print("Prepared blank answer-bound forms. No success labels were supplied.")
        return 0
    binding = json.loads((directory / "review_binding.json").read_text(encoding="utf-8"))
    assert binding["capture_sha256"] == digest(directory / "capture.json"), "Captured answers changed"
    result = evaluate(protocol, participants, questions, capture,
                      read_rows(directory / "ratings.jsonl"), read_rows(directory / "reviewers.jsonl"),
                      read_rows(directory / "reviews.jsonl"))
    result["capture_sha256"] = digest(directory / "capture.json")
    write_json(directory / "summary.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["user_acceptance_gate"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
