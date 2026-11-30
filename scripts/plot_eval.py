"""
Plot an evaluation results file (from scripts/run_eval.py) as a black-background figure.

Two panels: mean error vs depth (correctness) and mean tokens vs depth (cost), for the three
systems (hearsay / llm_direct / llm_cot). Saves a PNG next to the results file.

Run:  python scripts/plot_eval.py [path/to/eval_<ts>.json]
      (defaults to the most recent eval_*.json in eval/results/)
"""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # headless; just write a file
import matplotlib.pyplot as plt

RESULTS_DIR = Path(__file__).resolve().parents[1] / "eval" / "results"

# White-on-black theme. One distinct colour per system; hearsay highlighted.
COLORS = {"hearsay": "#3fb950", "llm_direct": "#58a6ff", "llm_cot": "#d29922"}
LABELS = {"hearsay": "HearSay (structural)",
          "llm_direct": "LLM, no reasoning",
          "llm_cot": "LLM, chain-of-thought"}


def _latest_results() -> Path:
    files = sorted(RESULTS_DIR.glob("eval_*.json"))
    if not files:
        raise SystemExit("No eval_*.json in eval/results/. Run scripts/run_eval.py first.")
    return files[-1]


def _series(aggregates, system, key):
    rows = sorted((a for a in aggregates if a["system"] == system), key=lambda a: a["depth"])
    xs = [a["depth"] for a in rows]
    ys = [a[key] if a[key] is not None else float("nan") for a in rows]
    return xs, ys


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else _latest_results()
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    aggregates = data["aggregates"]

    plt.style.use("dark_background")
    fig, (ax_err, ax_tok) = plt.subplots(1, 2, figsize=(13, 5))
    fig.patch.set_facecolor("#000000")

    for ax in (ax_err, ax_tok):
        ax.set_facecolor("#000000")
        ax.grid(True, color="#333333", linewidth=0.6)
        ax.tick_params(colors="#ffffff")
        for spine in ax.spines.values():
            spine.set_color("#ffffff")

    for system in ("hearsay", "llm_direct", "llm_cot"):
        c = COLORS[system]
        xe, ye = _series(aggregates, system, "mean_error")
        ax_err.plot(xe, ye, marker="o", color=c, label=LABELS[system], linewidth=2)
        xt, yt = _series(aggregates, system, "mean_tokens")
        ax_tok.plot(xt, yt, marker="o", color=c, label=LABELS[system], linewidth=2)

    ax_err.set_title("Correctness: mean error vs reasoning depth", color="#ffffff")
    ax_err.set_xlabel("dependency depth", color="#ffffff")
    ax_err.set_ylabel("mean error (orphaned + missing claims)", color="#ffffff")

    ax_tok.set_title("Cost: mean tokens to propagate a retraction", color="#ffffff")
    ax_tok.set_xlabel("dependency depth", color="#ffffff")
    ax_tok.set_ylabel("mean total tokens", color="#ffffff")

    for ax in (ax_err, ax_tok):
        leg = ax.legend(facecolor="#111111", edgecolor="#444444", labelcolor="#ffffff")

    fig.suptitle("HearSay vs single-LLM baselines", color="#ffffff", fontsize=14)
    fig.tight_layout(rect=(0, 0, 1, 0.96))

    out = Path(path).with_suffix(".png")
    fig.savefig(out, dpi=150, facecolor="#000000")
    print(f"Saved plot to {out}")


if __name__ == "__main__":
    main()
