"""The tools the model may call. Everything here is local: asking for research only records a request."""

import json

from momllm.core.errors import AppError
from momllm.core.library import Library, Passage
from momllm.core.protocols import Claim, Protocol, ProtocolLibrary, Section, slugify, to_tool_text

MAX_PASSAGES = 12
PROTOCOL_TEXT_LIMIT = 6000


def source_of(passage: Passage) -> str:
    place = f"p. {passage.page}" if passage.page else passage.section
    place = "" if not place or passage.title.startswith(place) else f", {place}"
    label = f" ({passage.evidence})" if passage.evidence else ""
    return f"{passage.title}{place}{label}"


def _function(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


TEXT = {"type": "string"}
SEARCH = _function(
    "fp_search", "Search her shelves and books. Returns numbered passages to cite.",
    {"query": TEXT, "shelf": TEXT}, ["query"],
)  # fmt: skip
PROTOCOLS = _function(
    "fp_protocols", "Read saved protocols. Give a name for one, or none to list them.", {"name": TEXT}, []
)
RESEARCH = _function(
    "fp_protocol",
    "Ask for outside research on a generic topic. She decides whether it runs. Never include patient details.",
    {"query": TEXT, "focus": TEXT},
    ["query"],
)
SAVE = _function(
    "fp_save", "Save a new draft protocol, as bullet points, for her to review.", {"name": TEXT, "content": TEXT},
    ["name", "content"],
)  # fmt: skip


MIN_ABOUT = 2  # with fewer passages on the subject than this, all are kept rather than answering from one


def about_the_subject(passages: list) -> list:
    """Drops passages that hold none of the question's subject words. A Long COVID lung-pattern article ranked for a
    question about fatigue after meals once set an answer's wrong TCM pattern."""
    kept = [p for p in passages if p.subject > 0]
    return kept if len(kept) >= MIN_ABOUT else passages


class LocalTools:
    """Passages keep one numbering across a whole conversation, so citations stay valid."""

    def __init__(self, library: Library, protocols: ProtocolLibrary, allow_save: bool = False) -> None:
        self.library = library
        self.protocols = protocols
        self.allow_save = allow_save  # off for labs and chat, because its drafts sit outside the patient lock
        self.passages: list[Passage] = []
        self.research_requests: list[str] = []
        self.calls: list[str] = []  # which tools the model chose, for the evaluation
        self.covered = False

    def schemas(self) -> list[dict]:
        return [SEARCH, PROTOCOLS, RESEARCH] + ([SAVE] if self.allow_save else [])

    def call(self, name: str, arguments: str) -> str:
        self.calls.append(name)
        try:
            args = json.loads(arguments or "{}")
            handlers = {"fp_search": self.fp_search, "fp_protocols": self.fp_protocols, "fp_protocol": self.fp_protocol}
            if self.allow_save:
                handlers["fp_save"] = self.fp_save
            if name not in handlers:
                return f"There is no tool called {name}."
            return handlers[name](**args)
        except (TypeError, ValueError):
            return "Those tool arguments weren't valid."
        except AppError as e:
            return e.message

    def fp_search(self, query: str, shelf: str | None = None) -> str:
        if len(self.passages) >= MAX_PASSAGES:
            return "You have enough passages. Write your answer now."
        found, covered = self.library.search(query, shelf)
        self.covered = self.covered or covered
        found = about_the_subject(found)
        fresh = [p for p in found if not any(p.text == known.text for known in self.passages)]
        start = len(self.passages) + 1
        self.passages += fresh
        if not fresh:
            return "No new passages were found."
        return passage_block(fresh, start)

    def fp_protocols(self, name: str | None = None) -> str:
        if name:
            matches = self.protocols.search(name)
            if not matches:
                return "No saved protocol matches that."
            return to_tool_text(matches[0])[:PROTOCOL_TEXT_LIMIT]
        items = self.protocols.list()
        return "\n".join(f"{p.name} ({p.status})" for p in items) or "The library is empty."

    def fp_protocol(self, query: str, focus: str | None = None) -> str:
        self.research_requests.append(f"{query} {focus}".strip() if focus else query)
        return "Noted. She'll decide whether this research runs. Continue with what you have."

    def fp_save(self, name: str, content: str) -> str:
        """Only ever makes a draft. She decides what enters the library."""
        slug = slugify(name)
        if self.protocols.is_saved(slug) or self.protocols.is_draft(slug):
            return "A protocol with that name already exists."
        claims = [
            Claim(text=line.lstrip("-* ").strip(), flags=["no_citation"])
            for line in content.splitlines()
            if line.strip()
        ]
        self.protocols.save_draft(
            Protocol(name=slug, title=name, topic=name, sections=[Section(heading="Draft", claims=claims)])
        )
        return f"Saved as a draft called {slug}. She'll decide whether it goes in the library."


def passage_block(passages: list[Passage], start: int = 1) -> str:
    blocks = [
        f'<passage number="{n}" source="{source_of(p)}">\n{p.text}\n</passage>'
        for n, p in enumerate(passages, start=start)
    ]
    return "\n\n".join(blocks)
