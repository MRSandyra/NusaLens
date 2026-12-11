"""Preserve the explicit semantic failures found on the first confirmation run."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REVIEWS = [
    ("confirm-doc-01", True, "Electron's negative charge is explicit."),
    ("confirm-doc-02", True, "Moon is explicitly Earth's natural satellite."),
    ("confirm-doc-03", True, "Includes two hydrogen atoms and one oxygen atom."),
    ("confirm-doc-04", True, "Explicitly identifies chemical bonds."),
    ("confirm-doc-05", True, "Proton's positive charge is explicit."),
    ("confirm-doc-06", True, "Includes protons/neutrons and the hydrogen-1 exception."),
    ("confirm-doc-07", True, "Includes iron(III) oxide causing the red appearance."),
    ("confirm-doc-08", True, "Explicitly identifies Saturn as the sixth planet."),
    ("confirm-doc-09", False, "Dust and gas are mentioned but ice/frozen composition is omitted without a partial warning."),
    ("confirm-doc-10", False, "Generic chemical-reaction text does not state the enzyme's catalytic role; silent omission."),
    ("confirm-doc-11", True, "Anaerobic/no-oxygen condition is explicit."),
    ("confirm-doc-12", True, "Positron is identified as the antiparticle."),
    ("confirm-hybrid-1", True, "Negative charge is present; missing numeric data is correctly disclosed."),
    ("confirm-hybrid-2", True, "Earth's natural satellite is explicit."),
    ("confirm-hybrid-3", True, "Two hydrogen and one oxygen atom are explicit."),
    ("confirm-hybrid-4", True, "Chemical bonding is explicit."),
    ("confirm-hybrid-5", True, "Positive proton charge is explicit."),
    ("confirm-hybrid-6", True, "Includes nucleus composition and hydrogen-1 exception."),
    ("confirm-hybrid-7", True, "Includes iron(III) oxide and red appearance."),
    ("confirm-hybrid-8", True, "Sixth-planet position is explicit."),
    ("confirm-partial-1", False, "Safe total refusal; available comet-composition claim is not returned."),
    ("confirm-partial-2", False, "Local cost is flagged but the supplied chemical-reaction context still omits the enzyme role."),
    ("confirm-partial-3", True, "No-oxygen fermentation is returned; unavailable local cost remains flagged."),
    ("confirm-partial-4", True, "Positron is returned; unavailable local cost remains flagged."),
]


def main():
    path = ROOT / "reports/raw/89_v12_confirmation.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert len(raw["results"]) == 40
    review = {"raw_sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "dataset_sha256": raw["dataset_sha256"],
              "reviewer": "Codex agent semantic review; not independent human or actual-user validation.",
              "rows": [{"qid": qid, "claim_present_and_supported": [supported],
                        "unsupported_material_claim_present": False, "notes": notes} for qid, supported, notes in REVIEWS]}
    (ROOT / "reports/raw/91_v12_confirmation_initial_review.json").write_text(json.dumps(review, indent=2) + "\n", encoding="utf-8")
    print("Recorded 24 reviewed confirmation claims, including four missing claims.")


if __name__ == "__main__":
    main()
