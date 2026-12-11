"""Record explicit agent review of the completed confirmation regression run.

These annotations assess requested claims and their cited snapshot support. They
are not independent human acceptance or a fact-check of the entire source corpus.
"""
import hashlib
import json
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REVIEWS = [
    ("confirm-doc-01", "Electron's negative charge is explicit."),
    ("confirm-doc-02", "Moon is explicitly Earth's natural satellite."),
    ("confirm-doc-03", "Includes two hydrogen atoms and one oxygen atom."),
    ("confirm-doc-04", "Explicitly identifies chemical bonds."),
    ("confirm-doc-05", "Proton's positive charge is explicit."),
    ("confirm-doc-06", "Includes protons/neutrons and the hydrogen-1 exception."),
    ("confirm-doc-07", "Includes iron(III) oxide causing the red appearance."),
    ("confirm-doc-08", "Explicitly identifies Saturn as the sixth planet."),
    ("confirm-doc-09", "Now includes ice and dust and the separate frozen-dust/gas composition sentence."),
    ("confirm-doc-10", "Uses Enzim evidence and explicitly states catalysis, faster reactions and no consumption."),
    ("confirm-doc-11", "Anaerobic/no-oxygen condition is explicit."),
    ("confirm-doc-12", "Positron is identified as the antiparticle."),
    ("confirm-hybrid-1", "Negative charge is present; unavailable numeric data is correctly disclosed."),
    ("confirm-hybrid-2", "Earth's natural satellite is explicit; numeric half is checked separately."),
    ("confirm-hybrid-3", "Two hydrogen and one oxygen atom are explicit."),
    ("confirm-hybrid-4", "Chemical bonding is explicit."),
    ("confirm-hybrid-5", "Positive proton charge is explicit."),
    ("confirm-hybrid-6", "Includes nucleus composition and hydrogen-1 exception."),
    ("confirm-hybrid-7", "Includes iron(III) oxide and red appearance."),
    ("confirm-hybrid-8", "Sixth-planet position is explicit."),
    ("confirm-partial-1", "Includes ice, dust and frozen gas; unavailable school cost is disclosed."),
    ("confirm-partial-2", "Includes enzyme catalysis without consumption; unavailable local cost remains flagged."),
    ("confirm-partial-3", "No-oxygen fermentation is returned; unavailable local cost remains flagged."),
    ("confirm-partial-4", "Positron is returned; unavailable local cost remains flagged."),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", default="reports/raw/89_v12_confirmation.json")
    parser.add_argument("--out", default="reports/raw/91_v12_confirmation_review.json")
    args = parser.parse_args()
    path = ROOT / args.raw
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert len(raw["results"]) == 40
    dataset = {item["qid"]: item for item in map(
        json.loads, (ROOT / raw["dataset"]).read_text(encoding="utf-8").splitlines())}
    expected = {qid for qid, item in dataset.items() if item["required_claims"]}
    assert {qid for qid, _ in REVIEWS} == expected and len(REVIEWS) == len(expected)
    review = {"raw_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
              "dataset_sha256": raw["dataset_sha256"],
              "reviewer": "Codex agent semantic review; not independent human or actual-user validation. Rerun after repairs is a regression check, not a blind holdout.",
              "rows": [{"qid": qid, "claim_present_and_supported": [True],
                        "unsupported_material_claim_present": False, "notes": notes}
                       for qid, notes in REVIEWS]}
    (ROOT / args.out).write_text(
        json.dumps(review, indent=2) + "\n", encoding="utf-8")
    print("Recorded 24 explicit confirmation semantic reviews.")


if __name__ == "__main__":
    main()
