"""Routes only: validate the request, call the backend, return the result."""

import logging
import secrets
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, Cookie, Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from momllm.api.sessions import SESSION_COOKIE, SESSION_HOURS, Sessions
from momllm.config import ConfigError, Settings
from momllm.core.errors import AppError, NotAllowed
from momllm.core.jobs import Priority
from momllm.core.keys import ensure_secret
from momllm.core.notes import Status
from momllm.core.protocols import summary, view
from momllm.core.services import Services, build_services

log = logging.getLogger("momllm")

RESULT_JOBS = {"add-book", "research", "protocol", "labs", "interpret"}
CHAT_CONTEXT_TURNS = 3  # earlier turns a follow-up sees


class ReviewedText(BaseModel):
    text: str | None = None
    client: str | None = None  # a name or initials she gives the note, kept only in its record


class Question(BaseModel):
    question: str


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


class Disagreement(BaseModel):
    feedback: str
    section: str = ""


class ApproveProtocol(BaseModel):
    accept_flags: bool = False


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

    @api.post("/chats")
    def start_chat(body: Question) -> dict:
        """Starts a chat with its first question, names it, and answers."""
        def work() -> dict:
            answer = services.answerer.ask(body.question)
            chat_id = services.chats.create(services.answerer.title(body.question))
            services.chats.add_turn(chat_id, body.question, answer)
            return services.chats.get(chat_id)
        return services.jobs.run("ask", work, Priority.QUESTION)

    @api.get("/chats/{chat_id}")
    def chat(chat_id: str) -> dict:
        return services.chats.get(chat_id)

    @api.post("/chats/{chat_id}/ask")
    def ask_in_chat(chat_id: str, body: Question) -> dict:
        def work() -> dict:
            history = services.chats.history(chat_id, CHAT_CONTEXT_TURNS)
            services.chats.add_turn(chat_id, body.question, services.answerer.ask(body.question, history))
            return services.chats.get(chat_id)
        services.chats.get(chat_id)  # a missing chat is refused before the model starts
        return services.jobs.run("ask", work, Priority.QUESTION)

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
            "view": view(found, services.settings.protocols.table_sections()),
            "article": services.protocols.article(name),
            "file": str(services.protocols.folder(name) / "protocol.html"),
            "versions": services.protocols.versions(name),
            "is_draft": services.protocols.is_draft(name),
        }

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
        return job("interpret", lambda: services.labs.interpret(lab_id).model_dump())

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
