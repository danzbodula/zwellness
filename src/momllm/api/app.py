"""Routes only: validate the request, call the backend, return the result."""

import logging
import secrets
import threading
import traceback
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Cookie, Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from momllm.api.sessions import SESSION_COOKIE, SESSION_HOURS, Sessions
from momllm.config import ConfigError, Settings
from momllm.core.answer_drafts import draft_from_answer
from momllm.core.errors import AppError, NotAllowed, NotFound
from momllm.core.jobs import Priority
from momllm.core.links import LinkRequest, chat_title, crawl_answer, failed_answer, read_request, saved_answer
from momllm.core.keys import ensure_secret
from momllm.core.memory import corrections_shown
from momllm.core.notes import Status
from momllm.core.protocols import summary, view
from momllm.core.reference import dose_cards
from momllm.core.research.sent import read_sent
from momllm.core.services import Services, build_services

log = logging.getLogger("momllm")

RESULT_JOBS = {"add-book", "reindex", "research", "protocol", "labs", "interpret", "web-save", "web-ask", "web-doctor"}
CHAT_CONTEXT_TURNS = 3  # earlier turns a follow-up sees


class ReviewedText(BaseModel):
    text: str | None = None
    client: str | None = None  # a name or initials she gives the note, kept only in its record


class Question(BaseModel):
    question: str
    mode: Literal["sources", "web"] = "sources"  # web means Search mode: the question goes to the web engine
    # Searches she was shown and tapped to send, when one held a word that could be a name. Search mode only.
    approved: list[str] = Field(default_factory=list, max_length=8)


class BookFile(BaseModel):
    path: str
    shelf: str = "Books"
    label: str = "book"
    url: str = ""


class SearchProposal(BaseModel):
    query: str
    sources: list[str] | None = None


class ProtocolRequest(BaseModel):
    topic: str
    focus: str = ""


class ProtocolQuestion(BaseModel):
    question: str
    history: list[dict] = []  # earlier questions and answers on the page, for follow-ups; nothing is kept


class Disagreement(BaseModel):
    feedback: str
    section: str = ""


class ApproveProtocol(BaseModel):
    accept_flags: bool = False


class LabUpload(BaseModel):
    filename: str
    data: str  # the file, base64
    context: str = ""
    client: str = ""


class BookUpload(BaseModel):
    filename: str
    data: str  # the file, base64
    shelf: str = "Books"
    label: str = "book"


class LabSubmission(BaseModel):
    text: str | None = None
    path: str | None = None
    context: str = ""
    client: str = ""


class ReviewedLabs(BaseModel):
    values: list[dict] | None = None


class SourceSetting(BaseModel):
    lean: int | None = None
    block: str | None = None
    allow: str | None = None
    unknown_sites: bool | None = None


class CrawlRequest(BaseModel):
    sites: list[str] | None = None
    max_posts: int | None = None


class NewCorrection(BaseModel):
    correct: str
    wrong: str = ""
    topic: str = ""
    protocol: str | None = None


class CorrectionEdit(BaseModel):
    correct: str
    wrong: str | None = None


class WebPage(BaseModel):
    url: str


class WebQuestion(BaseModel):
    question: str
    depth: str = "standard"


class WebQuery(BaseModel):
    query: str


class Grade(BaseModel):
    grade: str  # good, bad, or "" to clear
    note: str = ""


class LibraryBuild(BaseModel):
    topics: list[str] | None = None  # None means her topic list in config\library_topics.toml
    per_topic: int | None = None


class BlogCrawl(BaseModel):
    url: str
    latest: int = 0  # 0 means every post


class Password(BaseModel):
    password: str


class ChatTitle(BaseModel):
    title: str


def _watch_inbox(services: Services, stop: threading.Event) -> None:
    while not stop.wait(services.settings.pipeline.watch_seconds):
        try:
            services.pipeline.scan_inbox()
        except AppError as e:
            log.warning("Inbox watcher: %s", e.message)


ROUTE_ERROR = "Something went wrong on this PC. Try again, and tell the developer if it keeps happening."
UI_DIST = Path(__file__).resolve().parents[3] / "ui" / "dist"


def create_app(settings: Settings, services: Services | None = None, ui: Path = UI_DIST) -> FastAPI:
    services = services or build_services(settings)
    token = ensure_secret(settings.api_token_path)
    sessions = Sessions(settings)

    def check_token(
        authorization: str = Header(default=""), session: str | None = Cookie(default=None, alias=SESSION_COOKIE)
    ) -> None:
        # 127.0.0.1 is reachable by every account on this PC, so localhost alone isn't enough.
        # The CLI sends the token. The app in her browser sends the session from her password login.
        if secrets.compare_digest(authorization, f"Bearer {token}"):
            return
        if session and sessions.valid(session):
            return
        raise HTTPException(status_code=401, detail="Please sign in.")

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        stop = threading.Event()
        services.chats.interrupt_all()
        if settings.pipeline.watch_inbox and settings.environment.hardening_passed:
            threading.Thread(target=_watch_inbox, args=(services, stop), daemon=True).start()
        yield
        stop.set()
        services.close()

    # The interactive docs load from a CDN, so they stay off.
    app = FastAPI(
        title="Z Wellness",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        telemetry={"auto_configure": False},
        lifespan=lifespan,
    )
    api = APIRouter(dependencies=[Depends(check_token)])

    @app.post("/login")
    def login(body: Password, response: Response) -> dict:
        session = sessions.sign_in(body.password)
        response.set_cookie(
            SESSION_COOKIE, session, httponly=True, samesite="strict", max_age=SESSION_HOURS * 3600
        )
        return {"signed_in": True}

    @app.post("/logout")
    def logout(response: Response, session: str | None = Cookie(default=None, alias=SESSION_COOKIE)) -> dict:
        if session:
            sessions.sign_out(session)
        response.delete_cookie(SESSION_COOKIE)
        return {"signed_in": False}

    @app.exception_handler(AppError)
    async def app_error(_: Request, e: AppError) -> JSONResponse:
        return JSONResponse(status_code=e.status_code, content={"detail": e.message})

    @app.exception_handler(ConfigError)
    async def config_error(_: Request, e: ConfigError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(e)})

    @app.middleware("http")
    async def keep_errors_out_of_the_log(request: Request, call_next) -> Response:
        # An unexpected error's message can quote what it choked on, and the server would write it and the whole
        # traceback to the log (rule 11). Only the kind of error and the place in the code are logged.
        try:
            return await call_next(request)
        except Exception as e:  # noqa: BLE001
            route = getattr(request.scope.get("route"), "path", "an unmatched address")
            frame = traceback.extract_tb(e.__traceback__)[-1]
            where = f"{Path(frame.filename).name}:{frame.lineno} in {frame.name}"
            log.error("Route error: %s on %s %s, at %s", type(e).__name__, request.method, route, where)
            return JSONResponse(status_code=500, content={"detail": ROUTE_ERROR})

    def job(kind: str, task) -> dict:
        return services.jobs.submit(kind, task).public()

    @api.post("/notes/scan")
    def scan() -> dict:
        return services.pipeline.scan_inbox()

    @api.get("/notes")
    def list_notes(status: Status | None = None, category: str | None = None) -> list[dict]:
        return [n.model_dump() for n in services.store.list(status, category)]

    @api.get("/notes/{note_id}")
    def get_note(note_id: str) -> dict:
        note = services.store.get(note_id).model_dump()
        return note | {"transcription": services.store.read_transcription(note_id)}

    @api.get("/notes/{note_id}/image")
    def get_image(note_id: str) -> FileResponse:
        return FileResponse(services.store.image_path(services.store.get(note_id)))

    @api.post("/notes/{note_id}/open-review")
    def open_review(note_id: str) -> dict:
        services.pipeline.open_review(note_id)
        return {"opened": True}

    @api.put("/notes/{note_id}/transcription")
    def save_transcription(note_id: str, body: ReviewedText) -> dict:
        return services.pipeline.approve(note_id, body.text, body.client).model_dump()

    @api.post("/notes/{note_id}/categorize")
    def categorize(note_id: str) -> dict:
        services.pipeline.require_reviewed(note_id)
        return job("categorize", lambda: services.pipeline.categorize(note_id))

    @api.post("/notes/{note_id}/summarize")
    def summarize(note_id: str) -> dict:
        services.pipeline.require_reviewed(note_id)
        return job("summarize", lambda: services.pipeline.summarize(note_id))

    @api.post("/ask")
    def ask(body: Question) -> dict:
        return services.jobs.run("ask", lambda: services.answerer.ask(body.question), Priority.QUESTION)

    @api.get("/chats")
    def chats() -> list[dict]:
        return services.chats.list()

    def link_turn(request: LinkRequest) -> dict:
        """A link she wants saved, or a blog she wants gone through. Only the address goes to the web engine."""
        try:
            if request.kind == "crawl":
                return crawl_answer(services.web.start_crawl(request.url, request.latest))
            saved = services.jobs.run("web-save", lambda: services.web.save_link(request.url), Priority.QUESTION)
            return saved_answer(saved)
        except AppError as e:
            return failed_answer(request, e.message)

    def answer_later(turn_id: str, chat_id: str, question: str, mode: str, approved: list[str] | None = None) -> None:
        """Writes the answer on the GPU worker. This bridge lives in the API because chats may not import research:
        the web engine is handed only the question, never the chat."""

        def step(text: str) -> None:
            services.steps.add(turn_id, text)

        def work() -> None:
            if not services.chats.is_working(turn_id):  # the chat was deleted while this waited its turn
                services.steps.clear(turn_id)
                return
            try:
                first = not services.chats.get(chat_id)["turns"]
                if mode == "web":
                    answer = services.web.answer_for_chat(question, approved or None, step=step)
                    # Her corrections on this subject are looked up here, after Search returns, and shown beside the
                    # answer. Search never receives them (rule 6), so none is marked as applied.
                    answer = answer | {"corrections": corrections_shown(services.memory.relevant(question))}
                    title = answer.get("title") or question
                else:
                    answer = services.answerer.ask(question, services.chats.history(chat_id, CHAT_CONTEXT_TURNS), step=step)
                    title = services.answerer.title(question) if first else ""
                if first:
                    services.chats.retitle(chat_id, title)
                services.chats.finish_turn(turn_id, answer)
            except Exception as e:
                # Only an AppError's message is written for her; other exception text can carry note content.
                services.chats.fail_turn(turn_id, e.message if isinstance(e, AppError) else "Something went wrong. Try again.")
                raise
            finally:
                services.steps.clear(turn_id)

        step("Reading your question")
        services.jobs.submit("ask", work, Priority.QUESTION)

    def chat_view(chat_id: str) -> dict:
        """A chat, with the steps each waiting answer has reached so far."""
        found = services.chats.get(chat_id)
        found["pending"] = [waiting | {"steps": services.steps.get(waiting["id"])} for waiting in found["pending"]]
        return found

    def begin_answer(chat_id: str, question: str, mode: str, approved: list[str] | None = None) -> dict:
        """Saves the question and returns at once, so she can leave the chat and come back to it."""
        answer_later(services.chats.start_turn(chat_id, question, mode), chat_id, question, mode, approved)
        return chat_view(chat_id)

    @api.post("/chats")
    def start_chat(body: Question) -> dict:
        """Starts a chat named after its question, then names it properly when the answer is written."""
        if (request := read_request(body.question)) is not None:
            answer = link_turn(request)
            chat_id = services.chats.create(chat_title(request))
            services.chats.add_turn(chat_id, body.question, answer)
            return services.chats.get(chat_id)

        return begin_answer(services.chats.create(body.question), body.question, body.mode, body.approved)

    @api.get("/chats/{chat_id}")
    def chat(chat_id: str) -> dict:
        return chat_view(chat_id)

    @api.post("/chats/{chat_id}/ask")
    def ask_in_chat(chat_id: str, body: Question) -> dict:
        if (request := read_request(body.question)) is not None:
            services.chats.get(chat_id)
            services.chats.add_turn(chat_id, body.question, link_turn(request))
            return services.chats.get(chat_id)

        return begin_answer(chat_id, body.question, body.mode, body.approved)

    @api.post("/chats/{chat_id}/retry")
    def retry_answer(chat_id: str) -> dict:
        """Try again, after an answer failed or a restart interrupted it."""
        turn = services.chats.restart_turn(chat_id)
        answer_later(turn["id"], chat_id, turn["question"], turn["mode"])
        return chat_view(chat_id)

    @api.post("/chats/{chat_id}/turns/{turn_id}/expand")
    def expand_turn(chat_id: str, turn_id: str) -> dict:
        """The "whole protocol" button: a longer reading of the same saved web sources, never a new search."""
        chat = services.chats.get(chat_id)
        turn = next((t for t in chat["turns"] if t["id"] == turn_id), None)
        if turn is None:
            raise NotFound("That answer doesn't exist.")
        answer = turn["answer"]
        if answer.get("mode") != "web":
            raise NotAllowed("Only a web answer can be expanded.")
        if not answer.get("web_sources") and not answer.get("citations"):
            raise NotAllowed("That answer has no saved sources to expand from.")

        def work() -> dict:
            text = services.web.expand_answer(turn["question"], answer)
            return services.chats.set_expansion(chat_id, turn_id, text)

        return services.jobs.run("web-expand", work, Priority.QUESTION)

    def _turn(chat_id: str, turn_id: str) -> tuple[dict, dict]:
        chat = services.chats.get(chat_id)
        turn = next((t for t in chat["turns"] if t["id"] == turn_id), None)
        if turn is None:
            raise NotFound("That answer doesn't exist.")
        return chat, turn

    @api.post("/chats/{chat_id}/turns/{turn_id}/handout")
    def handout_turn(chat_id: str, turn_id: str) -> dict:
        """A plain-language page for her client, rewritten from the answer on this PC. No search."""
        _, turn = _turn(chat_id, turn_id)

        def work() -> dict:
            return services.chats.set_handout(chat_id, turn_id, services.answerer.handout(turn["question"], turn["answer"]))

        return services.jobs.run("handout", work, Priority.QUESTION)

    @api.post("/chats/{chat_id}/turns/{turn_id}/draft")
    def draft_turn(chat_id: str, turn_id: str) -> dict:
        """Saves the answer as a protocol draft. It enters the library only if she keeps it."""
        chat, turn = _turn(chat_id, turn_id)
        return summary(draft_from_answer(turn["question"], chat["title"], turn["answer"], services.protocols))

    @api.get("/reference")
    def reference() -> dict:
        """The dose lookup: the starter reference with each entry's cautions."""
        entries, label = services.settings.reference()
        return {"label": label, "entries": dose_cards(entries, services.settings.herb_cautions())}

    @api.put("/chats/{chat_id}")
    def rename_chat(chat_id: str, body: ChatTitle) -> dict:
        return services.chats.rename(chat_id, body.title)

    @api.delete("/chats/{chat_id}")
    def delete_chat(chat_id: str) -> dict:
        services.chats.delete(chat_id)
        return {"deleted": True}

    @api.get("/books")
    def books() -> list[dict]:
        return services.library.books()

    @api.post("/books")
    def add_book(body: BookFile) -> dict:
        return job(
            "add-book", lambda: services.library.add_book(Path(body.path), body.shelf, body.label, body.url)
        )

    @api.post("/books/reindex")
    def reindex_books() -> dict:
        """Embeds every passage again with its heading and re-reads authors. Counts only; nothing leaves this PC."""
        return job("reindex", services.library.reindex)

    @api.post("/books/upload")
    def upload_book(body: BookUpload) -> dict:
        return job("add-book", lambda: services.library.add_upload(body.filename, body.data, body.shelf, body.label))

    @api.get("/sources")
    def sources() -> dict:
        return services.desk.sites.listing()

    @api.put("/sources")
    def change_sources(body: SourceSetting) -> dict:
        sites = services.desk.sites
        if body.lean is not None:
            sites.set_lean(body.lean)
        if body.block:
            sites.block(body.block)
        if body.allow:
            sites.allow(body.allow)
        if body.unknown_sites is not None:
            sites.set_unknown(body.unknown_sites)
        return sites.listing()

    @api.get("/sites/crawl")
    def crawl_status() -> dict:
        return services.crawler.status()

    @api.post("/sites/crawl")
    def start_crawl(body: CrawlRequest) -> dict:
        return services.crawler.start(body.sites, body.max_posts)

    @api.post("/research/proposals")
    def propose(body: SearchProposal) -> dict:
        return services.desk.propose(body.query, body.sources)

    @api.get("/research/proposals")
    def proposals(status: str | None = None) -> list[dict]:
        return services.desk.list(status)

    @api.get("/research/proposals/{proposal_id}")
    def proposal(proposal_id: str) -> dict:
        return services.desk.get(proposal_id)

    @api.post("/research/proposals/{proposal_id}/dismiss")
    def dismiss_search(proposal_id: str) -> dict:
        return services.desk.dismiss(proposal_id)

    @api.post("/research/proposals/{proposal_id}/approve")
    def approve_search(proposal_id: str) -> dict:
        services.desk.claim(proposal_id)
        return job("research", lambda: services.desk.run(proposal_id))

    @api.get("/research/sent")
    def sent_searches() -> list[dict]:
        """Everything that left this PC, newest first: search words and page addresses, never what came back."""
        return read_sent(settings.research_log)

    # ---- Web research: the developer's web-search engine, given only what she types or a page she saves ----

    @api.post("/web/pages")
    def save_web_page(body: WebPage) -> dict:
        services.web.engine.check()  # a missing engine is reported before the job starts
        return job("web-save", lambda: services.web.save_link(body.url))

    @api.post("/web/crawls")
    def start_crawl(body: BlogCrawl) -> dict:
        return services.web.start_crawl(body.url, body.latest)

    @api.get("/reviews")
    def reviews() -> list[dict]:
        return services.reviews.list()

    @api.get("/reviews/{run_id}")
    def review(run_id: str) -> dict:
        return services.reviews.get(run_id)

    @api.put("/reviews/{run_id}/items/{item_id}")
    def grade_answer(run_id: str, item_id: str, body: Grade) -> dict:
        return services.reviews.grade(run_id, item_id, body.grade, body.note)

    @api.get("/web/topics")
    def library_topics() -> dict:
        return services.web.topics()

    @api.post("/web/build")
    def build_library(body: LibraryBuild) -> dict:
        return services.web.start_build(body.topics, body.per_topic)

    @api.get("/web/crawls/{crawl_id}")
    def crawl(crawl_id: str) -> dict:
        return services.web.crawl(crawl_id)

    @api.post("/web/crawls/{crawl_id}/stop")
    def stop_crawl(crawl_id: str) -> dict:
        return services.web.stop_crawl(crawl_id)

    @api.post("/web/search")
    def web_search(body: WebQuery) -> list[dict]:
        return services.web.search(body.query)  # no model, so it doesn't wait for the GPU queue

    @api.post("/web/ask")
    def web_ask(body: WebQuestion) -> dict:
        services.web.engine.check()
        return job("web-ask", lambda: services.web.ask(body.question, body.depth))

    @api.post("/web/doctor")
    def web_doctor() -> dict:
        services.web.engine.check()
        return job("web-doctor", services.web.doctor)

    @api.get("/web/status")
    def web_status() -> dict:
        return services.web.status()

    @api.post("/web/cancel")
    def web_cancel() -> dict:
        return services.web.cancel()

    @api.post("/protocols/build")
    def build_protocol(body: ProtocolRequest) -> dict:
        return services.builder.plan(body.topic, body.focus)

    @api.post("/protocols/build/{build_id}/write")
    def write_protocol(build_id: str) -> dict:
        return job("protocol", lambda: services.builder.write(build_id).model_dump())

    @api.get("/protocols")
    def protocols() -> dict:
        return {
            "saved": [summary(p) for p in services.protocols.list()],
            "drafts": [summary(p) for p in services.protocols.drafts()],
        }

    @api.get("/protocols/refresh/due")
    def refresh_due() -> list[dict]:
        return [summary(p) for p in services.builder.due()]

    @api.get("/protocols/builds")
    def open_builds() -> list[dict]:
        return services.builder.open_builds()

    @api.delete("/protocols/builds/{build_id}")
    def set_aside_build(build_id: str) -> dict:
        services.builder.set_aside(build_id)
        return {"set_aside": True}

    @api.post("/protocols/refresh/{build_id}/finish")
    def finish_refresh(build_id: str) -> dict:
        return job("protocol", lambda: services.builder.finish_refresh(build_id))

    @api.get("/protocols/{name}")
    def protocol(name: str) -> dict:
        found = services.protocols.get(name)
        return summary(found) | {
            "view": view(found, services.settings.protocols.table_sections(), services.settings.protocols.by_heading()),
            "article": services.protocols.article(name),
            "file": str(services.protocols.folder(name) / "protocol.html"),
            "versions": services.protocols.versions(name),
            "is_draft": services.protocols.is_draft(name),
        }

    @api.post("/protocols/{name}/ask")
    def ask_about_protocol(name: str, body: ProtocolQuestion) -> dict:
        services.protocols.get(name)  # a missing protocol is refused before the model starts
        return services.jobs.run(
            "ask", lambda: services.answerer.ask_protocol(name, body.question, body.history), Priority.QUESTION
        )

    @api.post("/protocols/{name}/keep")
    def keep_protocol(name: str, body: ApproveProtocol) -> dict:
        return summary(services.protocols.keep(name, body.accept_flags))

    @api.delete("/protocols/{name}/draft")
    def discard_draft(name: str) -> dict:
        services.protocols.discard(name)
        return {"discarded": True}

    @api.post("/protocols/{name}/refresh")
    def plan_refresh(name: str) -> dict:
        return services.builder.plan_refresh(name)

    @api.post("/protocols/{name}/disagree")
    def disagree(name: str, body: Disagreement) -> dict:
        return services.jobs.run(
            "disagree", lambda: services.builder.disagree(name, body.feedback, body.section), Priority.QUESTION
        )

    @api.post("/protocols/{name}/revise")
    def revise(name: str) -> dict:
        return job("protocol", lambda: services.builder.revise(name).model_dump())

    @api.post("/labs")
    def submit_labs(body: LabSubmission) -> dict:
        return job("labs", lambda: services.labs.submit(body.text, body.path, body.context, body.client).model_dump())

    @api.post("/labs/upload")
    def upload_labs(body: LabUpload) -> dict:
        return job("labs", lambda: services.labs.submit_upload(body.filename, body.data, body.context, body.client).model_dump())

    @api.get("/labs")
    def list_labs() -> list[dict]:
        return [{"id": r.id, "status": r.status, "created_at": r.created_at, "context": r.context, "client": r.client} for r in services.labs.list()]

    @api.get("/labs/{lab_id}")
    def get_labs(lab_id: str) -> dict:
        return services.labs.get(lab_id).model_dump()

    @api.put("/labs/{lab_id}/values")
    def review_labs(lab_id: str, body: ReviewedLabs) -> dict:
        return services.labs.review(lab_id, body.values).model_dump()

    @api.post("/labs/{lab_id}/interpret")
    def interpret_labs(lab_id: str) -> dict:
        if services.labs.get(lab_id).status not in {"reviewed", "interpreted"}:
            raise NotAllowed("These labs haven't been reviewed yet, so they can't be interpreted.")
        return job("interpret", lambda: services.interpret_labs(lab_id).model_dump())

    @api.get("/clients")
    def clients() -> list[dict]:
        return services.clients()

    @api.get("/clients/{name}")
    def client(name: str) -> dict:
        return services.client(name)

    @api.get("/corrections")
    def corrections() -> list[dict]:
        return services.memory.list()

    @api.get("/corrections/similar")
    def similar_corrections(text: str) -> list[dict]:
        return services.memory.similar(text)

    @api.post("/corrections")
    def add_correction(body: NewCorrection) -> dict:
        item = services.memory.add(body.correct, body.wrong, body.topic, body.protocol)
        if body.protocol:
            services.protocols.mark_needs_update(body.protocol, body.correct)
        return item

    @api.put("/corrections/{correction_id}")
    def edit_correction(correction_id: str, body: CorrectionEdit) -> dict:
        return services.memory.update(correction_id, body.correct, body.wrong)

    @api.delete("/corrections/{correction_id}")
    def delete_correction(correction_id: str) -> dict:
        services.memory.delete(correction_id)
        return {"deleted": True}

    @api.get("/jobs/{job_id}")
    def get_job(job_id: str) -> dict:
        found = services.jobs.get(job_id)
        return found.public() | {"result": found.result if found.kind in RESULT_JOBS else None}

    @api.get("/status")
    def status() -> dict:
        return services.status()

    app.include_router(api)

    # The app's files are public, like a login page. Every data route above needs a sign-in.
    if (ui / "index.html").exists():
        app.mount("/", StaticFiles(directory=ui, html=True), name="app")

    return app
