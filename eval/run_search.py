"""A repeatable test of Search mode: real searches and real pages, the same questions each time.

Prints totals and per-question marks only. The answers and the pages read go to eval-answers\\ under the data folder.

    uv run python eval/run_search.py --label baseline
    uv run python eval/run_search.py --label again --only ssri-withdrawal,mcas
"""

import argparse
import json
import re
import time
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import httpx

from momllm.config import load_settings
from momllm.core.hedging import mentions_dose
from momllm.core.terms import Terms

HERE = Path(__file__).resolve().parent
REFERENCE_TITLE = "(Z Wellness reference)"
QUESTION_SECONDS = 600


def named_treatments(answer: str, settings) -> int:
    """How many herbs, nutrients or formulas from the reference and cautions lists the answer names."""
    lowered = answer.lower()
    entries = [*settings.reference()[0], *settings.herb_cautions()]
    found = {e["name"] for e in entries if any(re.search(rf"\b{re.escape(a.lower())}\b", lowered) for a in e["aliases"])}
    return len(found)


def on_topic(question: str, title: str, text: str, settings) -> bool:
    """The page holds the question's longest subject word, or two of its subject words."""
    terms = Terms(question, settings.terms())
    subject = [w for w in terms.words if w not in terms.config.framing] or terms.words
    if not subject:
        return True
    held = terms.subject_matches(f"{title} {text}")
    return max(subject, key=len) in held or len(held) >= 2


def score(question: str, result: dict, read: int, settings) -> dict:
    answer = result.get("answer", "")
    web = result.get("web") or {}
    cited = [s for s in result.get("web_sources", []) if REFERENCE_TITLE not in s.get("title", "")]
    off = [s["title"][:80] for s in cited if not on_topic(question, s.get("title", ""), s.get("text", ""), settings)]
    concrete = mentions_dose(answer) or named_treatments(answer, settings) >= 2
    return {
        "usable": web.get("verdict") != "none" and bool(answer.strip()) and not answer.lower().startswith("i couldn't"),
        "concrete": concrete,
        "dose": mentions_dose(answer),
        "verdict": web.get("verdict"),
        "rounds": web.get("rounds"),
        "searches": len(web.get("queries") or []),
        "pages_read": read,
        "pages_cited": len(cited),
        "off_topic": off,
        "has_safety_note": bool(result.get("safety_note")),
    }


def ask(client: httpx.Client, question: str) -> dict:
    """One question in its own Search chat, as she would ask it. A failure is a result, and the run goes on."""
    chat = client.post("/chats", json={"question": question, "mode": "web"}).json()
    deadline = time.monotonic() + QUESTION_SECONDS
    while time.monotonic() < deadline:
        chat = client.get(f"/chats/{chat['id']}").json()
        if chat["turns"] and not chat.get("working"):
            return chat["turns"][-1]["answer"]
        if any(p.get("state") in ("failed", "interrupted") for p in chat.get("pending", [])):
            break
        time.sleep(3)
    return {"answer": "", "web": {"verdict": "none"}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--label", default="baseline")
    parser.add_argument("--only", help="comma-separated question ids")
    args = parser.parse_args()

    settings = load_settings()
    # Through the running backend, so the PC holds one copy of the models rather than two.
    client = httpx.Client(
        base_url=f"http://127.0.0.1:{settings.api.port}",
        headers={"Authorization": f"Bearer {settings.api_token_path.read_text(encoding='utf-8').strip()}"},
        timeout=60,
    )
    questions =tomllib.loads((HERE / "search_questions.toml").read_text(encoding="utf-8"))["question"]
    wanted = set(args.only.split(",")) if args.only else None

    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    out = settings.data_root / "eval-answers" / f"{stamp}-{args.label}-search"
    out.mkdir(parents=True, exist_ok=True)

    rows: list[dict] = []
    for q in questions:
        if wanted and q["id"] not in wanted:
            continue
        started = time.time()
        result = ask(client, q["text"])
        seconds = time.time() - started
        read = (result.get("web") or {}).get("read") or []
        marks = score(q["text"], result, len(read), settings) | {"id": q["id"], "seconds": round(seconds)}
        rows.append(marks)
        with (out / "answers.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"id": q["id"], "question": q["text"], "marks": marks, "read": read, "result": result}) + "\n")
        print(
            f"  {q['id']:<24} {'usable' if marks['usable'] else 'DEAD END':<9} {'concrete' if marks['concrete'] else 'vague':<9}"
            f"{marks['verdict'] or '-':<11} rounds {marks['rounds']}  off-topic {len(marks['off_topic'])}  {marks['seconds']}s",
            flush=True,
        )

    total = {
        "label": args.label,
        "at": stamp,
        "questions": len(rows),
        "usable": sum(r["usable"] for r in rows),
        "concrete": sum(r["concrete"] for r in rows),
        "with_dose": sum(r["dose"] for r in rows),
        "off_topic_citations": sum(len(r["off_topic"]) for r in rows),
        "slowest_seconds": max((r["seconds"] for r in rows), default=0),
        "mean_seconds": round(sum(r["seconds"] for r in rows) / max(len(rows), 1)),
        "marks": {r["id"]: [r["usable"], r["concrete"]] for r in rows},
    }
    with (HERE / "results" / "search-history.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(total) + "\n")
    print(json.dumps({k: v for k, v in total.items() if k != "marks"}))
    print(f"Answers: {out}")


if __name__ == "__main__":
    main()
