"""Answers questions from her shelves and protocols, with citations."""

import re

from momllm.config import Settings
from momllm.core.agent import Agent
from momllm.core.chats import tidy_title
from momllm.core.claims import cited_numbers, strip_citations, tidy_general_labels
from momllm.core.library import Library, Passage
from momllm.core.llm import ModelClient
from momllm.core.memory import CorrectionStore, corrections_block
from momllm.core.protocols import ProtocolLibrary
from momllm.core.terms import query_terms
from momllm.core.tools import LocalTools, source_of

NOT_COVERED = "Your library doesn't cover this. This is a general answer, not checked against your sources."
FOLLOW_UP_WORDS = 4  # fewer meaningful words than this, and a question is searched with the one before it
EARLIER_ANSWER_CHARS = 1500  # each earlier answer is cut to this, to keep prompts near 8K tokens
SAFETY_HEADING = re.compile(r"^[#*\s]*safety and evidence", re.IGNORECASE | re.MULTILINE)
SAFETY_LINE = re.compile(r"^[#*\s]*safety and evidence[\s:*]*$", re.IGNORECASE)
RULE = re.compile(r"^\s*([*_-])\1{2,}\s*$")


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
        return _tidy(text.splitlines()), ""
    answer = _tidy(text[: match.start()].splitlines())
    note = _tidy([line for line in text[match.start() :].splitlines() if not SAFETY_LINE.match(line)])
    return answer, note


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
        }
        for n in cited_numbers(reply, len(passages))
    ]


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

    def ask(self, question: str, history: list[dict] | None = None) -> dict:
        """Answers one question. `history` holds the chat's earlier turns, so a follow-up keeps its thread."""
        history = history or []
        tools = LocalTools(self.library, self.protocols, allow_save=True)
        # A short follow-up ("and the dose?") is searched together with the question before it.
        query = question
        if history and len(query_terms(question)) < FOLLOW_UP_WORDS:
            query = f"{history[-1]['question']} {question}"
        found = tools.fp_search(query)  # always search first, so grounding doesn't depend on the model
        corrections = self.memory.relevant(query)
        instructions = self.settings.prompt("grounded" if tools.covered else "general")
        system = "\n\n".join(filter(None, [self.settings.prompt("system"), instructions, corrections_block(corrections)]))
        user = f"{found}\n\nQuestion: {question}" if tools.covered else f"Question: {question}"
        earlier = []
        for turn in history:
            earlier += [
                {"role": "user", "content": f"Question: {turn['question']}"},
                {"role": "assistant", "content": turn["answer"][:EARLIER_ANSWER_CHARS]},
            ]

        reply = self.agent.run([{"role": "system", "content": system}, *earlier, {"role": "user", "content": user}], tools)
        if not tools.covered:
            reply = strip_citations(reply)
        answer, safety_note = split_safety_note(tidy_general_labels(reply))
        citations = citation_list(reply, tools.passages) if tools.covered else []
        return {
            "answer": answer,
            "safety_note": safety_note,
            "covered": tools.covered,
            "notice": "" if tools.covered else NOT_COVERED,
            "citations": citations,
            "uncited": tools.covered and not citations,
            "corrections_applied": [c["id"] for c in corrections],
            "research_requests": tools.research_requests,
            "tools_called": tools.calls,
            "suggested_search": "" if tools.covered else " ".join(query_terms(question)[:5]),
        }
