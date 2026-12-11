"""Render measured local operational evidence without changing any raw artifacts."""
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]


def p95(values):
    return sorted(values)[math.ceil(.95 * len(values)) - 1]


def main():
    current = json.loads((ROOT / "reports/raw/127_local_operations_nominal_overload.json").read_text(encoding="utf-8"))
    assert current["local_operations_gate"] == "PASS"
    figure, axes = plt.subplots(1, 2, figsize=(12, 4.6))
    samples = current["phases"]["soak"]["samples"]
    axes[0].plot([s["t"] / 60 for s in samples], [s["rss_mib"] / 1024 for s in samples],
                 label="Measured API RSS", color="#246e96", linewidth=1.6)
    axes[0].axhline(6, color="#a82727", linestyle="--", linewidth=1, label="User-approved 6 GiB budget")
    axes[0].axhline(4, color="#777777", linestyle=":", linewidth=1, label="Earlier 4 GiB requirement")
    axes[0].set(xlabel="Elapsed soak time (minutes)", ylabel="Owned API process tree RSS (GiB)",
                title="Memory during the 10-minute soak", ylim=(0, 6.5))
    axes[0].legend(frameon=False, fontsize=8)
    phases = current["phases"]
    latencies = [p95([u["elapsed_s"] for w in phases[name]["waves"] for u in w["users"]])
                 for name in ["five_users", "five_document"]]
    latencies += [p95([r["elapsed_s"] for r in phases["bursts"]["rows"] if r["http_status"] == 200 and r["concurrency"] == 8]),
                  p95([r["elapsed_s"] for r in phases["soak"]["rows"]])]
    bars = axes[1].bar(["5 mixed", "5 document", "Overload accepted", "Nominal soak"], latencies,
                      color=["#246e96", "#246e96", "#b56a25", "#246e96"], width=.6)
    axes[1].axhline(30, color="#a82727", linestyle="--", linewidth=1)
    axes[1].bar_label(bars, labels=[f"{value:.2f}s" for value in latencies], padding=4, fontsize=9)
    axes[1].scatter([2], [54], marker="_", color="#b56a25", s=180)
    axes[1].text(2, 55, "overload budget 54s", ha="center", fontsize=8, color="#b56a25")
    axes[1].set(ylabel="p95 response time (seconds)", title="30s nominal target; overload measured separately", ylim=(0, 60))
    for axis in axes:
        axis.spines[["top", "right"]].set_visible(False)
        axis.grid(axis="y", alpha=.18)
        axis.set_axisbelow(True)
    figure.suptitle("NusaLens — controlled local validation", fontsize=15, x=.08, ha="left")
    figure.text(.08, .025, "Real local models/data; simulated requests. Shared database/Ollama/GPU memory excluded. 6 GiB is an approved resource envelope, not a memory reduction.", fontsize=8, color="#555555")
    figure.tight_layout(rect=(0, .07, 1, .93))
    target = ROOT / "reports/figures/22_local_operations.png"
    figure.savefig(target, dpi=160)
    plt.close(figure)
    print(target.relative_to(ROOT))


if __name__ == "__main__":
    main()
