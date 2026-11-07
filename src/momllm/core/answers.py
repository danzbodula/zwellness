"""Answers questions from her shelves and protocols, with citations."""

import re

from momllm.config import Settings
from momllm.core.agent import Agent
from momllm.core.claims import cited_numbers, strip_citations
from momllm.core.library import Library, Passage
from momllm.core.llm import ModelClient
from momllm.core.memory import CorrectionStore, corrections_block
from momllm.core.protocols import ProtocolLibrary
from momllm.core.tools import LocalTools, source_of

NOT_COVERED = "Your library doesn't cover this. This is a general answer, not checked against your sources."
SAFETY_HEADING = re.compile(r"^[#*\s]*safety and evidence", re.IGNORECASE | re.MULTILINE)


def split_safety_note(text: str) -> tuple[str, str]:
    match = SAFETY_HEADING.search(text)
    if not match:
        return text.strip(), ""
    return text[: match.start()].strip(), text[match.start() :].strip()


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
        self.agent = Agent(models, settings.agent.max_steps)

    def ask(self, question: str) -> dict:
        tools = LocalTools(self.library, self.protocols, allow_save=True)
        found = tools.fp_search(question)  # always search first, so grounding doesn't depend on the model
        corrections = self.memory.relevant(question)
        instructions = self.settings.prompt("grounded" if tools.covered else "general")
        system = "\n\n".join(filter(None, [self.settings.prompt("system"), instructions, corrections_block(corrections)]))
        user = f"{found}\n\nQuestion: {question}" if tools.covered else f"Question: {question}"

        reply = self.agent.run([{"role": "system", "content": system}, {"role": "user", "content": user}], tools)
        if not tools.covered:
            reply = strip_citations(reply)
        answer, safety_note = split_safety_note(reply)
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
        }
