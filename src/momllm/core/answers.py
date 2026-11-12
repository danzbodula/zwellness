"""Answers questions from her shelves and protocols, with citations."""

from collections.abc import Callable
import json
import re

from momllm.config import Settings
from momllm.core.agent import Agent
from momllm.core.chats import tidy_title
from momllm.core.claims import cited_numbers, strip_citations, tidy_general_labels
from momllm.core.formatting import tidy_answer
from momllm.core.doses import check_doses
from momllm.core.hedging import drop_untraced_doses
from momllm.core.library import Library, Passage
from momllm.core.llm import ModelClient
from momllm.core.memory import CorrectionStore, corrections_block, corrections_shown
from momllm.core.protocols import HARM, ProtocolLibrary, view
from momllm.core.terms import is_small_talk, query_terms
from momllm.core.tools import LocalTools, passage_block, source_of

NOT_COVERED = "Your library doesn't cover this. This is a general answer, not checked against your sources."
FOLLOW_UP_WORDS = 4  # fewer meaningful words than this, and a question is searched with the one before it
EARLIER_ANSWER_CHARS = 1500  # each earlier answer is cut to this, to keep prompts near 8K tokens
PROTOCOL_EXCERPT = 400  # each protocol source, cut to this: a protocol has up to about 25 sources
CHAT_TURNS_FOR_PROTOCOL = 2
SAFETY_HEADING = re.compile(r"^[#*\s]*safety and evidence", re.IGNORECASE | re.MULTILINE)
SAFETY_LINE = re.compile(r"^[#*\s]*safety and evidence[\s:*]*$", re.IGNORECASE)
RULE = re.compile(r"^\s*([*_-])\1{2,}\s*$")
# "Remember that…" and "Correction:" lead into what to keep; "From now on, …" is kept whole.
REMEMBER = re.compile(
    r"^\s*(?:please\s+)?(?:(?:remember(?:\s+this)?(?:\s+that)?|correction|note this)\s*[:,\-–]?\s+|(?P<keep>from now on\b))(?P<rest>.+)$",
    re.IGNORECASE | re.DOTALL,
)


LATEX_TEXT = re.compile(r"\\(?:text|mathrm|textbf)\{([^}]*)\}")
LATEX_SYMBOL = re.compile(r"\\[a-zA-Z]+")


def plain(text: str) -> str:
    """Removes the math formatting small models sometimes add, such as $19 \\text{ uIU/mL}$."""
    def unwrap(match: re.Match) -> str:
        inner = match.group(1)
        if not re.search(r"[\\^{]", inner):
            return match.group(0)  # plain dollar amounts stay as they are
        inner = LATEX_TEXT.sub(r"\1", inner).replace("\\%", "%")
        inner = LATEX_SYMBOL.sub("", inner).replace("^", "").replace("{", "").replace("}", "")
        return " ".join(inner.split())

    return re.sub(r"\$([^$\n]{1,80})\$", unwrap, text)


def _tidy(lines: list[str]) -> str:
    return plain("\n".join(line for line in lines if not RULE.match(line))).strip()


def split_safety_note(text: str) -> tuple[str, str]:
    """Separates the safety note. Headings and divider lines are dropped, because the front end adds its own."""
    match = SAFETY_HEADING.search(text)
    if not match:
        return drop_filler(_tidy(text.splitlines())), ""
    answer = drop_filler(_tidy(text[: match.start()].splitlines()))
    note = _tidy([line for line in text[match.start() :].splitlines() if not SAFETY_LINE.match(line)])
    note = "\n".join(line for line in note.splitlines() if not EMPTY_CAUTION.search(line)).strip()
    return answer, note


# What small models add that Claude wouldn't: a closing paragraph that restates the body in the third person, a
# sentence arguing with a "premise" she never stated, a whole sentence in bold, and safety bullets that only say
# nothing was found.
FILLER_PARAGRAPH = re.compile(r"^\s*(?:a|the) (?:holistic )?practitioner (?:would|should|might|will)\b", re.IGNORECASE)
PREMISE_SENTENCE = re.compile(r"(?<![^\s])[^.!?\n]*\bpremise\b[^.!?\n]*[.!?]\s*", re.IGNORECASE)
EMPTY_CAUTION = re.compile(
    r"not (?:explicitly )?(?:mentioned|listed|detailed|specified|provided|discussed) in the (?:passages|sources)|"
    r"\bno (?:specific )?(?:herbs?|cautions?|interactions?|contraindications?) (?:were|are|is) (?:suggested|listed|mentioned|given)|"
    r"\bnone (?:are )?listed\b|more research is needed|\bFDA\b|\bnot (?:covered|specified|listed|provided)\b|"
    r"\bno specific\b|\bno (?:dangerous|known|significant) interactions?\b",
    re.IGNORECASE,
)


def drop_filler(answer: str) -> str:
    paragraphs = re.split(r"\n\s*\n", answer)
    kept = [p for p in paragraphs if not FILLER_PARAGRAPH.match(p)] or paragraphs
    kept = [PREMISE_SENTENCE.sub("", p).strip() if not p.lstrip().startswith("|") else p for p in kept]
    kept = [unbold_sentences(p) for p in kept]
    kept = [soften_watch_out(p) for p in kept]
    return "\n\n".join(p for p in kept if p).strip()


def unbold_sentences(text: str) -> str:
    """Unbolds a whole sentence in bold. Markers are paired strictly left to right within a line and a table cell,
    so a closing ** is never joined to the next opening one."""
    def fix(segment: str) -> str:
        parts = segment.split("**")
        if len(parts) % 2 == 0:  # an unpaired marker would show as "**": the line's markers are dropped
            return segment.replace("**", "")
        for i in range(1, len(parts), 2):
            if len(parts[i].split()) > 8:
                parts[i] = f"\0{parts[i]}\0"  # marked for unbolding
        joined = "".join(p if i % 2 == 0 or p.startswith("\0") else f"**{p}**" for i, p in enumerate(parts))
        return joined.replace("\0", "")

    lines = []
    for line in text.split("\n"):
        cells = line.split("|") if line.lstrip().startswith("|") else [line]
        lines.append("|".join(fix(c) for c in cells))
    return "\n".join(lines)


def soften_watch_out(text: str) -> str:
    """A "Watch out:" line that names no harm (an interaction, a contraindication, a population at risk, a dose
    limit) becomes a plain sentence, so the one boxed caution always means something."""
    def fix(match: re.Match) -> str:
        return match.group(0) if HARM.search(match.group(2)) else match.group(2)

    # Only the label is matched, never the "**" that opens the next bold word (eating it left a stray "**").
    return re.sub(WATCH_OUT_LABEL, fix, text, flags=re.IGNORECASE | re.MULTILINE)


WATCH_OUT_LABEL = r"^(\s*(?:\*\*watch out\s*(?::\s*\*\*|\*\*\s*:)|watch out\s*:)\s*)(.+)$"


# One extra line of layout guidance by kind of question, as the answer critic suggested (a small model follows one
# concrete hint better than a list of rules). The first that matches is used, so the narrow kinds come first.
QUESTION_HINTS = [
    (r"\b(culpeper|according to|did \w+ (?:say|recommend|describe|write)|what does (?:the|her|my) book)",
     "This asks what a book says: give the author's own uses first, grouped by use, citing the book before any website. No steps and no Watch out unless the herb carries a real risk."),
    (r"\b(differ|differentiate|distinguish|tell (?:them |it )?apart|vs\.?|versus|compared? (?:to|with))\b",
     "This compares things: use a table with one column for each, and make the last row the key test that tells them apart. Then a bold line **What I'd check** with up to three numbered steps."),
    (r"\b(?:which|what)\b[^?]*\bavoid\b|\bavoid\b[^?]*\b(?:herbs?|supplements?|remedies)\b",
     "This asks what to avoid: open with one line naming the main groups to avoid and why, in bold. Then a table with columns Herb or group, Why to avoid, and Exceptions, using every herb your passages name, with no dose column. Each row must be an herb, supplement or remedy: leave out diets, fasting and anything else the question didn't ask about. Never say her sources don't cover this when your passages name any. Any Watch out line must be about something the question asks about, not another kind of treatment."),
    (r"\b(safe|together|alongside|with (?:my |her |a )?(?:meds?|medication|drug)|interact)",
     "This is about an interaction: your first line names the interaction itself (what happens when they're combined) and your verdict, in bold. Then the mechanism as bullets, then a bold line **What to monitor** with numbered steps. No table of benefits."),
    (r"\b(lab|level|ferritin|insulin|glucose|a1c|tsh|cortisol|vitamin d|b12|crp|marker|range|result)\b",
     "This is about a lab result: say in bold how far the value is from her functional range (given after the passages, when she has one), give a small table of the usual lab range against her functional target, then a bold line **What I'd do first** with up to three numbered steps."),
    (r"\b(tcm|chinese medicine|pattern|qi|yin|yang|spleen|liver|kidney|damp)\b",
     "This is TCM: name the pattern first in bold, then the signs that confirm it (tongue and pulse), then a short table against the patterns it's often confused with."),
    (r"\b(ayurved|vata|pitta|kapha|dosha|agni)\b",
     "This is Ayurveda: name the qualities to balance first, then numbered steps in order: routine, diet, oils, then herbs."),
    (r"\b(which|what) (?:herbs?|supplements?|remedies)\b|\bherbs? for\b",
     "This asks for options: use a table with columns Herb, Best picture, Preparation, Dose, so she can compare them."),
    (r"\b(actions?|energetics|properties|virtues|uses)\b",
     "This asks about an herb: give its energetics first in one bold line, then a table with columns Action and What it's used for, where Action uses herbal action words (nervine relaxant, antispasmodic, carminative and so on). No steps."),
]


def question_hint(question: str) -> str:
    for pattern, hint in QUESTION_HINTS:
        if re.search(pattern, question, re.IGNORECASE):
            return hint
    return ""


MY_PROTOCOL = re.compile(r"\b(?:my|our|her|the saved)\b[^?.]{0,60}\bprotocols?\b", re.IGNORECASE)


def functional_ranges_for(question: str, ranges: list) -> str:
    """Her own functional ranges for the markers a question names, so a lab answer can say how far a value is from
    them instead of leaving the table empty. They're her settings, not a source, and labelled as hers."""
    lowered = question.lower()
    lines = []
    for r in ranges:
        names = [r.name, *r.aliases]
        if not any(re.search(rf"\b{re.escape(a.lower())}\b", lowered) for a in names):
            continue
        band = f"{r.low:g}–{r.high:g} {r.units[0]}"
        value = marker_value(lowered, names)
        if value is None:  # "insulin resistance" names a marker but gives no value: no lab table belongs in it
            continue
        # Worked out here, not by the model: a small model once called a TSH of 3.1 "within range" above a table that
        # said it was over the 1-2 target.
        where = "BELOW" if value < r.low else "ABOVE" if value > r.high else "WITHIN"
        lines.append(f"- {r.name} {value:g}: {where} the functional range ({band})")
    if not lines:
        return ""
    return (
        "Her functional ranges, compared in code (her own settings, not a source: call it \"your functional range\", "
        "with no source number). State each comparison exactly as given and never contradict it. The values are her "
        "client's, not hers:\n" + "\n".join(lines)
    )


def marker_value(text: str, names: list[str]) -> float | None:
    """The number written right after a marker's name, like "ferritin 22" or "TSH of 3.1". A date is not a value:
    "TSH on 3/14" gives none."""
    for name in sorted(names, key=len, reverse=True):
        match = re.search(rf"\b{re.escape(name.lower())}\b\D{{0,12}}?(\d+(?:\.\d+)?)(?!\d|[/-]\d)", text)
        if match:
            return float(match.group(1))
    return None


EXCERPT_CHARS = 900  # enough of the passage to check a point against, shown on her own screen only


def excerpt(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= EXCERPT_CHARS else text[:EXCERPT_CHARS].rsplit(" ", 1)[0] + " …"


def citation_list(reply: str, passages: list[Passage]) -> list[dict]:
    return [
        {
            "number": n,
            "source": source_of(passages[n - 1]),
            "title": passages[n - 1].title,
            "page": passages[n - 1].page,
            "section": passages[n - 1].section,
            "evidence": passages[n - 1].evidence,
            "url": passages[n - 1].url,
            "excerpt": excerpt(passages[n - 1].text),
        }
        for n in cited_numbers(reply, len(passages))
    ]


def small_talk_answer(reply: str) -> dict:
    """The app's own reply to a greeting. Nothing was searched and no model wrote it, so it has no sources to cite
    and nothing to check."""
    return {
        "answer": reply, "safety_note": "", "covered": True, "notice": "", "citations": [], "uncited": False,
        "dose_checks": [], "corrections_applied": [], "corrections": [], "research_requests": [], "tools_called": [],
        "suggested_search": "",
    }  # fmt: skip


class Answerer:
    def __init__(
        self,
        settings: Settings,
        library: Library,
        protocols: ProtocolLibrary,
        memory: CorrectionStore,
        models: ModelClient,
    ) -> None:
        self.settings = settings
        self.library = library
        self.protocols = protocols
        self.memory = memory
        self.models = models
        self.agent = Agent(models, settings.agent.max_steps)

    def title(self, question: str) -> str:
        """Names a chat from its first question, in three to six words, as Claude does."""
        messages = [
            {"role": "system", "content": self.settings.prompt("chat_title")},
            {"role": "user", "content": f"<question>\n{question}\n</question>"},
        ]
        try:
            name = tidy_title(self.models.chat(messages, max_tokens=20, temperature=0.2))
        except Exception:  # a name isn't worth failing the answer for; the words of the question stand in
            name = ""
        if not name or len(name.split()) > 8:
            name = tidy_title(" ".join(question.split()[:6]))
        return name

    def remember(self, question: str) -> dict | None:
        """"Remember that…", "Correction: …" or "From now on, …" in chat is a correction to keep, not a question."""
        match = REMEMBER.match(question)
        if not match:
            return None
        said = match["rest"].strip() if not match["keep"] else question.strip()
        if len(said.split()) < 3:
            return None
        item = self.memory.add(correct=said)
        return {
            "answer": f"Remembered: “{said}”\n\nIt outranks every other source from now on. You'll find it under Your corrections, where you can change or forget it.",
            "safety_note": "",
            "covered": True,
            "notice": "",
            "citations": [],
            "uncited": False,
            "dose_checks": [],
            "corrections_applied": [],
            "corrections": [],
            "research_requests": [],
            "tools_called": [],
            "suggested_search": "",
            "remembered": item["id"],
        }

    def ask_protocol(self, name: str, question: str, history: list[dict] | None = None) -> dict:
        """A question about one protocol, the draft if there is one, answered from its own points and sources. The
        sources are numbered as on her screen, so a citation mark jumps to the right one."""
        protocol = self.protocols.get(name)
        shown = view(protocol, set())
        article = [f"# {protocol.title}"]
        for heading, points in [("Summary", shown["glance"]), *((s["heading"], s["points"]) for s in shown["sections"])]:
            if points:
                article.append(f"\n## {heading}")
                for p in points:
                    parts = [p["text"], *(f"{k}: {p[k]}" for k in ("target", "dose", "caution") if p.get(k))]
                    marks = "".join(f"[{n}]" for n in p["sources"])
                    article.append(f"- {p['label'] + ': ' if p['label'] else ''}{'. '.join(parts)} {marks}".rstrip())
        passages = [
            Passage(title=s["title"], page=s["page"], section=s["section"], text=excerpt(s["excerpt"] or s["title"])[:PROTOCOL_EXCERPT],
                    similarity=1.0, evidence=s["evidence"], url=s["url"])
            for s in shown["sources"]
        ]  # fmt: skip
        corrections = self.memory.relevant(f"{protocol.topic} {question}")
        style = self.settings.prompt("answer_style")
        if hint := question_hint(question):
            style = f"{style}\n\nFor this question: {hint}"
        system = "\n\n".join(
            filter(None, [self.settings.prompt("system"), self.settings.prompt("protocol_ask"), style,
                          corrections_block(corrections)])
        )  # fmt: skip
        earlier = []
        for turn in (history or [])[-CHAT_TURNS_FOR_PROTOCOL:]:
            earlier += [
                {"role": "user", "content": f"Question: {turn['question']}"},
                {"role": "assistant", "content": turn["answer"][:EARLIER_ANSWER_CHARS]},
            ]
        user = f"<protocol>\n{chr(10).join(article)}\n</protocol>\n\n{passage_block(passages)}\n\nQuestion: {question}"
        reply = self.models.chat(
            [{"role": "system", "content": system}, *earlier, {"role": "user", "content": user}],
            max_tokens=1200,
            temperature=0.3,
        )
        answer, safety_note = split_safety_note(tidy_general_labels(reply))
        answer = tidy_answer(answer)  # the safety note goes out as the model wrote it (D35)
        citations = citation_list(reply, passages)
        return {
            "answer": answer,
            "safety_note": safety_note,
            "covered": True,
            "notice": "",
            "citations": citations,
            "uncited": not citations,
            "dose_checks": check_doses(
                f"{answer}\n{safety_note}", {n: p.text for n, p in enumerate(passages, 1)}, given=f"{question}\n{chr(10).join(article)}"
            ),
            "corrections_applied": [c["id"] for c in corrections],
            "corrections": corrections_shown(corrections),
            "research_requests": [],
            "tools_called": [],
            "suggested_search": "",
        }

    def handout(self, question: str, answer: dict) -> str:
        """A plain-language page she can hand a client, rewritten from this answer on this PC. It holds no amount the
        answer doesn't, because a model simplifying a page can change a number."""
        source = f"{answer.get('answer', '')}\n\n{answer.get('safety_note', '')}"
        reply = self.models.chat(
            [
                {"role": "system", "content": self.settings.prompt("handout")},
                {"role": "user", "content": f"Question she asked: {question}\n\n<answer>\n{source}\n</answer>"},
            ],
            max_tokens=900,
            temperature=0.3,
        )
        return drop_untraced_doses(strip_citations(reply), source).strip()

    def ask(self, question: str, history: list[dict] | None = None, step: Callable[[str], None] | None = None) -> dict:
        """Answers one question. `history` holds the chat's earlier turns, so a follow-up keeps its thread. `step` is
        told each stage as it starts, in plain words with no question or passage text, for the chat to show."""
        step = step or (lambda text: None)
        if (kept := self.remember(question)) is not None:
            return kept
        if is_small_talk(question, self.settings.terms()):
            return small_talk_answer(self.settings.terms().small_talk_reply)
        history = history or []
        # No fp_save in chat: a draft is made only when she presses the button, and then inside the lock.
        tools = LocalTools(self.library, self.protocols, allow_save=False)
        # A short follow-up ("and the dose?") is searched together with the question before it.
        query = question
        if history and len(query_terms(question)) < FOLLOW_UP_WORDS:
            query = f"{history[-1]['question']} {question}"
        step("Searching your books and saved pages")
        found = tools.fp_search(query)  # always search first, so grounding doesn't depend on the model
        if tools.covered:
            count = len(tools.passages)
            step(f"Reading {count} {'passage' if count == 1 else 'passages'} from your library")
        else:
            step("Nothing in your library covers this")
        if MY_PROTOCOL.search(question):  # her own protocol is opened in code too, not left to the model's choice
            opened = tools.call("fp_protocols", json.dumps({"name": question}))
            if not opened.startswith("No saved protocol"):
                found = f"Her saved protocol:\n<protocol>\n{opened}\n</protocol>\n\n{found}"
        corrections = self.memory.relevant(query)
        if corrections:
            step("Keeping to your correction" if len(corrections) == 1 else f"Keeping to your {len(corrections)} corrections")
        instructions = self.settings.prompt("grounded" if tools.covered else "general")
        style = self.settings.prompt("answer_style")  # laid out as Claude would: answer first, tables, bold, one caution
        if hint := question_hint(question):
            style = f"{style}\n\nFor this question: {hint}"
        system ="\n\n".join(filter(None, [self.settings.prompt("system"), instructions, style, corrections_block(corrections)]))
        ranges = functional_ranges_for(question, self.settings.functional_ranges())
        grounded = tools.covered or found.startswith("Her saved protocol")
        user = f"{found}\n\nQuestion: {question}" if grounded else f"Question: {question}"
        if ranges:
            user = f"{user}\n\n{ranges}"
        earlier = []
        for turn in history:
            earlier += [
                {"role": "user", "content": f"Question: {turn['question']}"},
                {"role": "assistant", "content": turn["answer"][:EARLIER_ANSWER_CHARS]},
            ]

        step("Writing the answer")
        reply = self.agent.run([{"role": "system", "content": system}, *earlier, {"role": "user", "content": user}], tools)
        step("Checking each dose against its source")
        if not tools.covered:
            reply = strip_citations(reply)
        answer, safety_note = split_safety_note(tidy_general_labels(reply))
        # Layout only. No dose or caution is added in code, and the safety note goes out as the model wrote it (D35).
        answer = tidy_answer(answer)
        citations = citation_list(f"{reply}\n{answer}", tools.passages) if tools.covered else []
        return {
            "answer": answer,
            "safety_note": safety_note,
            "covered": tools.covered,
            "notice": "" if tools.covered else NOT_COVERED,
            "citations": citations,
            "uncited": tools.covered and not citations,
            # Marked for her to check, never changed: a dose with no source, or one its cited passage doesn't hold (D35).
            "dose_checks": check_doses(
                f"{answer}\n{safety_note}",
                {n: p.text for n, p in enumerate(tools.passages, 1)} if tools.covered else {},
                # What she typed needs no source, and neither does a dose from her own correction.
                given=" ".join([question, *(turn["question"] for turn in history), *(c["correct"] for c in corrections)]),
            ),
            "corrections_applied": [c["id"] for c in corrections],
            "corrections": corrections_shown(corrections),
            "research_requests": tools.research_requests,
            "tools_called": tools.calls,
            "suggested_search": "" if tools.covered else " ".join(query_terms(question)[:5]),
        }
