"""The repeatable evaluation. Runs on this PC, prints totals only.

Answers are saved where only local tools may read them, with a score sheet for people to fill in.
Stop the backend first, because this starts its own models.

Examples:
    uv run python eval/run_eval.py
    uv run python eval/run_eval.py --label qwen4b --chat-model Qwen3.5-4B-Q4_K_M.gguf
    uv run python eval/run_eval.py --label prompt-v2 --system-prompt variants/system-v2
    uv run python eval/run_eval.py --label no-index --no-site-index
    uv run python eval/run_eval.py --only framework,interaction
"""

import argparse
import csv
import json
import shutil
import sys
import tempfile
import time
import tomllib
from datetime import UTC, datetime
from pathlib import Path

from momllm.config import load_settings
from momllm.core.services import build_services
from momllm.core.flags import load_word_list
from momllm.core.memory import CorrectionStore
from momllm.evaluation import score_answer, score_correction, score_interpretation, score_lab, totals

HERE = Path(__file__).resolve().parent


def configure(args: argparse.Namespace):
    settings = load_settings()
    updates = {}
    if args.chat_model:
        chat = settings.models.chat.model_copy(
            update={"path": settings.models.chat.path.parent / args.chat_model, "gpu_layers": args.gpu_layers}
        )
        updates["models"] = settings.models.model_copy(update={"chat": chat})
    if args.system_prompt:
        updates["prompt_variants"] = {"system": args.system_prompt}
    return settings.model_copy(update=updates)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--label", default="baseline")
    parser.add_argument("--chat-model", help="a file name in models\\")
    parser.add_argument("--gpu-layers", type=int, default=99)
    parser.add_argument("--system-prompt", help="a prompt file under config\\prompts, such as variants/system-v2")
    parser.add_argument("--no-site-index", action="store_true")
    parser.add_argument("--only", help="comma-separated question kinds, or memory (the correction pairs), or labs")
    parser.add_argument("--skip-labs", action="store_true")
    args = parser.parse_args()

    settings = configure(args)
    services = build_services(settings)
    if args.no_site_index:
        services.library.site_index = None
    kinds = set(args.only.split(",")) if args.only else None

    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    out = settings.data_root / "eval-answers" / f"{stamp}-{args.label}"
    out.mkdir(parents=True, exist_ok=True)

    rows: list[dict] = []
    try:
        questions = tomllib.loads((HERE / "questions.toml").read_text(encoding="utf-8"))["question"]
        # Herb, nutrient and drug names: a safety note is required only of an answer that names one.
        names = load_word_list(settings.pipeline.word_list) + [
            alias for entry in [*settings.reference()[0], *settings.herb_cautions()] for alias in entry["aliases"]
        ]
        for q in questions:
            if kinds and q["kind"] not in kinds:
                continue
            start = time.time()
            result = services.answerer.ask(q["text"])
            seconds = time.time() - start
            passages, _ = services.library.search(q["text"])
            checks = score_answer(q, result, passages, names)
            rows.append({"id": q["id"], "kind": q["kind"], "checks": checks, "seconds": seconds})
            with (out / "answers.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({"id": q["id"], "question": q["text"], "result": result, "checks": checks}) + "\n")
            print(f"  {q['id']:<32} {sum(checks.values())}/{len(checks)} checks  {seconds:.0f}s", flush=True)

        if not kinds or "memory" in kinds:
            pairs = tomllib.loads((HERE / "corrections.toml").read_text(encoding="utf-8"))["correction"]
            hers = services.answerer.memory
            # A throwaway store: the evaluation's made-up corrections never enter her own.
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
                store = CorrectionStore(Path(folder) / "corrections.sqlite", settings.terms())
                services.answerer.memory = store
                try:
                    ids = {p["id"]: store.add(correct=p["correct"], topic=p.get("topic", ""))["id"] for p in pairs}
                    for pair in pairs:
                        start = time.time()
                        result = services.answerer.ask(pair["follow_up"])
                        seconds = time.time() - start
                        unrelated = [c["id"] for c in store.relevant(pair["unrelated"])]
                        checks = score_correction(pair, ids[pair["id"]], result, unrelated)
                        rows.append({"id": pair["id"], "kind": "memory", "checks": checks, "seconds": seconds})
                        with (out / "answers.jsonl").open("a", encoding="utf-8") as f:
                            f.write(json.dumps({"id": pair["id"], "question": pair["follow_up"], "result": result, "checks": checks}) + "\n")
                        print(f"  {pair['id']:<32} {sum(checks.values())}/{len(checks)} checks  {seconds:.0f}s", flush=True)
                finally:
                    services.answerer.memory = hers

        if not args.skip_labs and (not kinds or "labs" in kinds):
            panels = tomllib.loads((HERE / "labs.toml").read_text(encoding="utf-8"))["panel"]
            for panel in panels:
                start = time.time()
                record = services.labs.submit(text=panel["text"], context=panel["context"])
                extraction = score_lab(panel, [v.model_dump() for v in record.values])
                services.labs.review(record.id, [v.model_dump() for v in record.values])
                done = services.labs.interpret(record.id).model_dump()
                checks = extraction | {f"interpret_{k}": v for k, v in score_interpretation(done).items()}
                seconds = time.time() - start
                rows.append({"id": f"labs-{panel['id']}", "kind": "labs", "checks": checks, "seconds": seconds})
                with (out / "labs.jsonl").open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"id": panel["id"], "record": done, "checks": checks}) + "\n")
                # The record is kept above, so the panel leaves the labs list, which is hers to use.
                shutil.rmtree(services.labs.root / record.id)
                print(f"  labs-{panel['id']:<27} {sum(checks.values())}/{len(checks)} checks  {seconds:.0f}s", flush=True)
    finally:
        services.close()

    with (out / "score-sheet.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "kind", "automatic checks passed", "engages the framework (1-5)", "accurate to sources (1-5)", "would she use it (y/n)", "notes"])
        for row in rows:
            writer.writerow([row["id"], row["kind"], f"{sum(row['checks'].values())}/{len(row['checks'])}", "", "", "", ""])

    summary = totals(rows) | {
        "label": args.label,
        "at": stamp,
        "chat_model": settings.models.chat.path.name,
        "system_prompt": settings.prompt_variants.get("system", "system"),
        "site_index": not args.no_site_index,
        "questions": len(rows),
    }
    with (HERE / "results" / "history.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(summary) + "\n")

    print(f"\n{args.label}: {summary['overall']}% of checks passed, {summary['seconds_per_answer']}s per answer")
    print(f"  Hard checks (must be 100%): {summary['hard']}%. Model-dependent checks: {summary['model_dependent']}%.")
    for failure in summary["hard_failures"]:
        print(f"  HARD CHECK FAILED  {failure}")
    for kind, rate in summary["by_kind"].items():
        print(f"  {kind:<14} {rate}%")
    print("Checks:")
    for check, rate in summary["by_check"].items():
        print(f"  {check:<26} {rate}%")
    print(f"\nAnswers and score sheet: {out}")


if __name__ == "__main__":
    sys.exit(main())
