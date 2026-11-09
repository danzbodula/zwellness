"""Practice test for the cross-vetted source checker (D32). Stop the API first: this starts its own models.

Usage: uv run python eval/run_vetting.py [--label <name>] [--role chat|writer]
Prints totals and the ids of any misses. Appends the totals to eval\\results\\vetting-history.jsonl.
"""

import argparse
import json
import time
import tomllib
from datetime import UTC, datetime
from pathlib import Path

from momllm.config import load_settings
from momllm.core.services import build_services

HERE = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--label", default="baseline")
    parser.add_argument("--role", default="chat", choices=["chat", "writer"])
    args = parser.parse_args()

    pairs = tomllib.loads((HERE / "vetting.toml").read_text(encoding="utf-8"))["pair"]
    services = build_services(load_settings())
    rows = []
    try:
        for pair in pairs:
            started = time.monotonic()
            got, _ = services.vetter.judge(pair["statement"], pair["passage"], pair.get("question", ""), role=args.role)
            rows.append((pair["id"], pair["expect"], got, time.monotonic() - started))
    finally:
        services.close()

    called = [r for r in rows if r[2] == "supports"]
    wanted = [r for r in rows if r[1] == "supports"]
    precision = 100 * sum(r[1] == "supports" for r in called) / max(1, len(called))
    recall = 100 * sum(r[2] == "supports" for r in wanted) / max(1, len(wanted))
    contradicts = [r for r in rows if r[1] == "contradicts"]
    totals = {
        "label": args.label, "role": args.role, "at": datetime.now(UTC).strftime("%Y%m%d-%H%M%S"), "pairs": len(rows),
        "accuracy": round(100 * sum(r[1] == r[2] for r in rows) / len(rows), 1),
        "supports_precision": round(precision, 1), "supports_recall": round(recall, 1),
        "contradicts_recall": round(100 * sum(r[2] == "contradicts" for r in contradicts) / max(1, len(contradicts)), 1),
        "seconds_per_check": round(sum(r[3] for r in rows[1:]) / max(1, len(rows) - 1), 2),  # the first call loads the model
        "false_supports": [r[0] for r in called if r[1] != "supports"],
        "misses": [f"{r[0]}: {r[2]}" for r in rows if r[1] != r[2]],
    }  # fmt: skip
    print(json.dumps(totals, indent=1))
    with (HERE / "results" / "vetting-history.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(totals) + "\n")


if __name__ == "__main__":
    main()
