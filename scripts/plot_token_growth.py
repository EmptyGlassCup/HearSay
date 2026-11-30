"""
Plot the token-growth study (from scripts/measure_token_growth.py) as a black-background
figure: mean reasoning+output tokens vs dependency depth for a thinking LLM, with the
per-seed spread as error bars, against HearSay's flat zero cost.

Run:  python scripts/plot_token_growth.py [path/to/token_growth.jsonl]
      (defaults to eval/results/token_growth.jsonl)
"""
import json
import sys
from pathlib import Path
from statistics import mean, pstdev

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

DEFAULT = Path(__file__).resolve().parents[1] / "eval" / "results" / "token_growth.jsonl"


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    by_depth = {}
    for r in rows:
        by_depth.setdefault(r["depth"], []).append(r["output_tokens"])
    depths = sorted(by_depth)
    means = [mean(by_depth[d]) for d in depths]
    stds = [pstdev(by_depth[d]) if len(by_depth[d]) > 1 else 0.0 for d in depths]

    plt.style.use("dark_background")
    fig, ax = plt.subplots(figsize=(9, 5.5))
    fig.patch.set_facecolor("#000000")
    ax.set_facecolor("#000000")
    ax.grid(True, color="#333333", linewidth=0.6)
    ax.tick_params(colors="#ffffff")
    for spine in ax.spines.values():
        spine.set_color("#ffffff")

    # LLM cost with spread
    ax.errorbar(depths, means, yerr=stds, marker="o", color="#d29922", linewidth=2,
                capsize=4, ecolor="#8a6d1a", label="LLM (reasoning enabled): mean \u00b1 spread")
    # HearSay flat zero
    ax.plot(depths, [0] * len(depths), marker="o", color="#3fb950", linewidth=2,
            label="HearSay (structural): 0 tokens")

    ax.set_title("Cost of propagating a retraction vs reasoning depth", color="#ffffff", fontsize=13)
    ax.set_xlabel("dependency depth", color="#ffffff")
    ax.set_ylabel("reasoning + output tokens", color="#ffffff")
    ax.legend(facecolor="#111111", edgecolor="#444444", labelcolor="#ffffff")
    fig.tight_layout()

    out = path.with_suffix(".png")
    fig.savefig(out, dpi=150, facecolor="#000000")
    print(f"Saved plot to {out}")
    print("Per-depth means:", {d: round(m) for d, m in zip(depths, means)})


if __name__ == "__main__":
    main()
