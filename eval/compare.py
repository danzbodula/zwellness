"""Compares builds question by question over their saved runs. Reads totals only; starts no model.

One run is a coin toss on the checks that move with the model's wording, so run each build at least five times under
one label, then compare the labels. Hard checks must pass in every run.

Examples:
    uv run python eval/compare.py before after
    uv run python eval/compare.py before after --all     # also the checks both builds always pass
"""

import argparse
import json
import sys
from pathlib import Path

from momllm.evaluation import HARD_CHECKS, compare

HERE = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("labels", nargs="+", help="the --label of each build's runs")
    parser.add_argument("--all", action="store_true", help="also show checks that every run of every build passed")
    args = parser.parse_args()

    history = HERE / "results" / "history.jsonl"
    runs = [json.loads(line) for line in history.read_text(encoding="utf-8").splitlines() if line.strip()]
    for label in args.labels:
        count = sum(1 for run in runs if run.get("label") == label and "by_question" in run)
        print(f"{label}: {count} runs" + ("  (fewer than five: not enough to compare)" if count < 5 else ""))

    print(f"\n{'question: check':<58}" + "".join(f"{label:>20}" for label in args.labels))
    for key, by_label in compare(runs, args.labels).items():
        always = all(score.split("/")[0] == score.split("/")[1] for score in by_label.values())
        if always and not args.all:
            continue
        hard = "  HARD" if key.split(": ", 1)[1] in HARD_CHECKS else ""
        print(f"{key:<58}" + "".join(f"{by_label.get(label, '-'):>20}" for label in args.labels) + hard)


if __name__ == "__main__":
    sys.exit(main())
