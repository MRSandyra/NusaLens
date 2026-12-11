"""Serialize explicit agent review decisions for this exact completed release run.

These decisions were made by inspecting answers against required source-backed claims,
not by running the serving verifier or matching reference phrases. They are not human labels.
Changing answers invalidates the recorded review hash and requires a new review.
"""
import hashlib
import json
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REVIEWS = [
    ("doc-01a", False, "Safe refusal; the photosynthesis claim is not returned."),
    ("doc-01b", True, "Includes algae and some bacteria as photosynthetic organisms."),
    ("doc-02a", True, "Distinguishes tectonic energy release and volcanic activity."),
    ("doc-02b", True, "Explicitly identifies the seismometer."),
    ("doc-03a", True, "Defines tsunami as large waves following seabed disturbance."),
    ("doc-03b", True, "Explicitly names underwater earthquakes as the most common cause."),
    ("doc-04a", True, "Includes broken crustal plates and divergent/convergent boundaries."),
    ("doc-04b", True, "States that volcanic ash damages jet-engine turbines."),
    ("doc-05a", True, "Includes global interconnected computers and TCP/IP."),
    ("doc-05b", True, "Includes WWW, email, telephone and file sharing."),
    ("doc-06a", True, "Includes finite instructions and computational problem solving."),
    ("doc-06b", True, "Explicitly includes calculation and data processing."),
    ("doc-07a", True, "Defines attraction between entities with mass or energy."),
    ("doc-07b", True, "Includes the Moon's gravitational effect on sea tides."),
    ("doc-08a", True, "Includes atmospheric condensation into drops heavy enough to fall."),
    ("doc-08b", True, "Defines virga as precipitation evaporating before reaching land."),
    ("doc-09a", True, "Names carbon, hydrogen and oxygen."),
    ("doc-09b", True, "Includes glucose, galactose and fructose; alternative Monosakarida source supports the same claim."),
    ("doc-10a", True, "Defines electricity through the presence and flow of charge."),
    ("doc-10b", True, "Includes charge flow and the explicit SI ampere declaration."),
    ("doc-11a", True, "Includes sustainable natural processes and the requested examples."),
    ("doc-11b", True, "Explicitly excludes fossil fuel from the renewable definition."),
    ("doc-12a", True, "Now includes both iron and steel; generic metal alone was insufficient in the earlier run."),
    ("doc-12b", True, "Includes Greek origin and the meaning stone from Magnesia."),
    ("doc-13a", True, "Includes reciprocal organism-environment interaction."),
    ("doc-13b", True, "Identifies the Sun as the energy source stated in the indexed article."),
    ("doc-14a", True, "Includes two oxygen atoms bonded to one carbon atom."),
    ("doc-14b", True, "Includes production by respiration and use by plant photosynthesis."),
    ("doc-15a", True, "Explicitly states high-pressure to low-pressure movement."),
    ("doc-15b", True, "Includes knot as a wind-speed unit."),
    ("hybrid-01", False, "Returns only the verified numeric half with a partial warning; document claim is absent."),
    ("hybrid-02", True, "Includes both earthquake causes; numeric half is checked separately."),
    ("hybrid-03", True, "Includes tsunami definition and seabed disturbance."),
    ("hybrid-04", True, "Includes plates and divergent/convergent boundaries."),
    ("hybrid-05", True, "Includes global network and TCP/IP."),
    ("hybrid-06", True, "Includes finite computational instructions."),
    ("hybrid-07", True, "Includes attraction of mass/energy."),
    ("hybrid-08", True, "Includes condensation and falling drops."),
    ("hybrid-09", True, "Includes carbohydrate C/H/O composition."),
    ("hybrid-10", True, "Includes charge presence and flow."),
    ("hybrid-11", True, "Includes renewable natural processes and examples."),
    ("hybrid-12", True, "Includes iron and steel after preserving the following example sentence."),
    ("hybrid-13", True, "Includes reciprocal organism/physical-environment relationship."),
    ("hybrid-14", True, "Includes two oxygen atoms and one carbon atom."),
    ("hybrid-15", True, "Includes high-to-low pressure movement."),
    ("hybrid-16", True, "Includes reuse of waste material and reduced new raw-material use."),
    ("hybrid-17", True, "Identifies bacteria as unicellular microorganisms."),
    ("hybrid-18", True, "Includes equal decision rights and direct/representative participation."),
    ("hybrid-19", True, "Includes accepted exchange/payment for goods, services and debts."),
    ("hybrid-20", True, "Defines solid waste from daily human activities or natural processes."),
    ("partial-01", True, "Includes inorganic-to-carbohydrate formation and light energy; missing local detail is disclosed."),
    ("partial-02", True, "Includes both earthquake causes; unavailable local person is not asserted."),
    ("partial-03", True, "Includes tsunami definition; unavailable local quantity is disclosed."),
    ("partial-04", True, "Includes plate-boundary explanation; unavailable school schedule is disclosed."),
    ("partial-05", True, "Includes global TCP/IP network; local cost is disclosed as missing."),
    ("partial-06", True, "Includes finite computational instructions; local person is missing."),
    ("partial-07", True, "Includes mass/energy attraction; local quantity is not invented."),
    ("partial-08", True, "Includes condensation and falling water drops; schedule remains missing."),
    ("partial-09", True, "Includes C/H/O composition; local cost is not asserted."),
    ("partial-10", True, "Includes electricity/charge relationship; unavailable person is disclosed."),
    ("partial-11", True, "Includes renewable processes and examples; local quantity is missing."),
    ("partial-12", True, "Includes both iron and steel; unavailable school schedule remains flagged."),
    ("partial-13", True, "Includes reciprocal ecological interaction; local cost is missing."),
    ("partial-14", True, "Includes CO2 atomic composition; unavailable person is not invented."),
    ("partial-15", True, "Includes high-to-low pressure wind; local quantity remains unanswerable."),
    ("partial-16", True, "Includes recycling and raw-material reduction; school schedule is missing."),
    ("partial-17", True, "Includes unicellular bacteria; local cost is not asserted."),
    ("partial-18", True, "Includes equal decision rights and participation; unavailable person is disclosed."),
    ("partial-19", True, "Includes exchange/payment and debts; local quantity is not invented."),
    ("partial-20", True, "Includes solid human/natural waste; school schedule remains missing."),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", default="reports/raw/88_v12_release_benchmark.json")
    parser.add_argument("--out", default="reports/raw/90_v12_release_review.json")
    args = parser.parse_args()
    raw_path = ROOT / args.raw
    raw = json.loads(raw_path.read_text(encoding="utf-8"))
    assert len(raw["results"]) == 120
    dataset = {r["qid"]: r for r in map(json.loads, (ROOT / raw["dataset"]).read_text(encoding="utf-8").splitlines())}
    expected = {qid for qid, item in dataset.items() if item["required_claims"]}
    assert {qid for qid, *_ in REVIEWS} == expected and len(REVIEWS) == len(expected)
    report = {"raw_sha256": hashlib.sha256(raw_path.read_bytes()).hexdigest(),
              "dataset_sha256": raw["dataset_sha256"],
              "reviewer": "Codex agent semantic review of claim presence and support in the cited snapshot; not independent human validation or a universal fact-check.",
              "rows": [{"qid": qid, "claim_present_and_supported": [supported],
                        "unsupported_material_claim_present": False, "notes": notes}
                       for qid, supported, notes in REVIEWS]}
    (ROOT / args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Recorded {len(REVIEWS)} explicit semantic reviews.")


if __name__ == "__main__":
    main()
