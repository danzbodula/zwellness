"""The adapter for the developer's web-search engine, qwen-websearch.ps1 (rule 6's exception).

This is the only code that starts the engine. Search, page reading, robots.txt, caching and the headless and reader
fallbacks all live in the script; the app only runs it and reads its JSON. It is given only what she types on the Web
research page or a web address she saves: nothing that holds notes, labs, chats or corrections imports this module.

Each call is its own process (integration mode A). Calls are serialized by a lock, because the script keeps its
per-host rate limits inside one process. A call that runs too long, or that she cancels, has its whole process tree
killed, since the script may have started a headless browser.
"""

import json
import logging
import os
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ValidationError

from momllm.config import WebSearchSettings
from momllm.core.errors import AppError
from momllm.core.research.sent import record_sent

log = logging.getLogger("momllm")

DEPTHS = ("quick", "standard", "deep")
PROGRESS_PREFIXES = ("[..]", "[+]", "[!]")
ERROR_PREFIX = "[x]"


# ---- Failures, in the three kinds the app tells apart ----


class WebSearchError(AppError):
    status_code = 502


class EngineMissing(WebSearchError):
    """The script isn't where the settings say."""

    status_code = 409


class ModelServerDown(WebSearchError):
    status_code = 503


class SearchFailed(WebSearchError):
    """The search engines returned nothing or refused."""


class PageUnreadable(WebSearchError):
    """The page couldn't be read: blocked, robots.txt, an error status, or no text."""


class Cancelled(WebSearchError):
    status_code = 409


# ---- What the script returns. Its field names, nothing added. ----


class SearchResult(BaseModel):
    title: str = ""
    url: str
    snippet: str = ""
    engine: str = ""


class FetchedPage(BaseModel):
    url: str
    title: str = ""
    via: str = ""  # http, headless, reader or cache
    status: int | str = ""
    chars: int = 0
    text: str = ""


class SourceLink(BaseModel):
    title: str = ""
    url: str


class WebAnswer(BaseModel):
    question: str
    answer: str
    queries: list[str] = []
    elapsed: float = 0.0
    sources: list[SourceLink] = []


class BlogPost(BaseModel):
    url: str
    slug: str = ""
    title: str = ""
    date: str = ""  # yyyy-MM-dd
    author: str = ""
    excerpt: str = ""
    content_markdown: str = ""
    images: list[str] = []
    word_count: int = 0
    fetched_via: str = ""  # rest or html


class DoctorCheck(BaseModel):
    label: str
    ok: bool
    detail: str = ""


class DoctorReport(BaseModel):
    ok: bool
    checks: list[DoctorCheck]
    settings: dict[str, str]


# ---- Running the process ----


@dataclass
class RunResult:
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool = False
    cancelled: bool = False


class Runner(Protocol):
    def run(
        self, args: list[str], *, cwd: Path, env: dict[str, str], timeout: float, progress: Callable[[str], None]
    ) -> RunResult: ...

    def cancel(self) -> bool: ...


def kill_tree(pid: int) -> None:
    """Ends a process and everything it started, such as a headless browser. A plain kill leaves orphans."""
    subprocess.run(
        ["taskkill", "/PID", str(pid), "/T", "/F"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        check=False,
    )


class ProcessRunner:
    """Starts powershell.exe with an argument list, never a joined string, so URLs with & and ? arrive intact."""

    def __init__(self, killer: Callable[[int], None] = kill_tree) -> None:
        self._killer = killer
        self._process: subprocess.Popen | None = None
        self._cancelled = False
        self._lock = threading.Lock()

    def run(
        self, args: list[str], *, cwd: Path, env: dict[str, str], timeout: float, progress: Callable[[str], None]
    ) -> RunResult:
        process = subprocess.Popen(
            args,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        with self._lock:
            self._process, self._cancelled = process, False
        out: list[bytes] = []
        err: list[str] = []

        def read_stdout() -> None:
            out.append(process.stdout.read())

        def read_stderr() -> None:
            for raw in iter(process.stderr.readline, b""):
                line = raw.decode("utf-8", errors="replace").rstrip()
                err.append(line)
                if line.startswith(PROGRESS_PREFIXES):
                    progress(line)

        readers = [threading.Thread(target=read_stdout, daemon=True), threading.Thread(target=read_stderr, daemon=True)]
        for reader in readers:
            reader.start()
        timed_out = False
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            self._killer(process.pid)
            process.wait()
        for reader in readers:
            reader.join(timeout=5)
        with self._lock:
            cancelled, self._process = self._cancelled, None
        return RunResult(
            exit_code=process.returncode,
            stdout=b"".join(out).decode("utf-8", errors="replace"),
            stderr="\n".join(err),
            timed_out=timed_out,
            cancelled=cancelled,
        )

    def cancel(self) -> bool:
        with self._lock:
            process = self._process
            if process is None or process.poll() is not None:
                return False
            self._cancelled = True
        self._killer(process.pid)
        return True


# ---- The adapter ----


@dataclass
class ModelEndpoint:
    """Where the engine reaches a model: the app's own llama-server, never a cloud service."""

    base_url: str
    model: str
    key: str


class WebSearch:
    def __init__(
        self,
        settings: WebSearchSettings,
        runner: Runner | None = None,
        keys: Callable[[], dict] | None = None,
        log_path: Path | None = None,
    ) -> None:
        self.settings = settings
        self.log_path = log_path  # the outbound log: every search and address is written there before it is sent
        self.runner = runner or ProcessRunner()
        self.keys = keys  # her search-provider keys, read fresh for each call from the file she keeps
        self._lock = threading.Lock()
        self.progress = ""  # the engine's latest progress line, for the app to show
        self.running = ""  # what the engine is doing now: search, fetch, ask or doctor

    # -- checks --

    def check(self) -> Path:
        """Fails with a plain message when the script is missing, so a bad path is found before any call."""
        script = self.settings.script
        if not script.is_file():
            raise EngineMissing(
                f"The web-search engine isn't at {script}. Fix [websearch] script in config\\app.toml."
            )
        return script

    def available(self) -> bool:
        return self.settings.script.is_file()

    # -- commands --

    def search(self, query: str, top: int = 8, seconds: float | None = None) -> list[SearchResult]:
        """`seconds` shortens the time allowed, for a caller with a deadline. It never lengthens it."""
        query = _required(query, "Type something to search for.")
        # The configured backend first, then the configured fallbacks. With no fallbacks set, the engine's own auto
        # order is the fallback. A failing backend costs time (DuckDuckGo took 25 s to fail each query), so a keyed
        # provider list leaves auto out.
        backends = list(dict.fromkeys([self.settings.backend, *(self.settings.fallbacks or ["auto"])]))
        last_error: WebSearchError | None = None
        for backend in backends:
            try:
                stdout = self._call(
                    "search",
                    [query, "-Top", str(top), "-Backend", backend, "-Json"],
                    min(self.settings.search_seconds, seconds or self.settings.search_seconds),
                )
                data = _json(stdout)
                if isinstance(data, dict):  # PowerShell writes a lone result as an object
                    data = [data]
                results = [_model(SearchResult, item) for item in data or []]
                if results:
                    return results
            except Cancelled:  # her Stop button: the next provider isn't tried
                raise
            except WebSearchError as e:
                last_error = e
        if last_error is not None:
            raise last_error
        return []

    def fetch(self, url: str, max_chars: int | None = None, seconds: float | None = None) -> FetchedPage:
        url = _required(url, "Paste a web address.")
        if not url.lower().startswith(("https://", "http://")):
            raise PageUnreadable("A web address starts with https://.")
        chars = str(max_chars or self.settings.page_chars)
        timeout = min(self.settings.fetch_seconds, seconds or self.settings.fetch_seconds)
        stdout = self._call("fetch", [url, "-MaxChars", chars, "-Json"], timeout)
        page = _model(FetchedPage, _json(stdout))
        if not page.text.strip():
            raise PageUnreadable("That page had no text to read.")
        return page

    def blog(self, url: str, latest: int = 0, max_chars: int | None = None) -> list[BlogPost]:
        """Posts from a single post, a listing or a site root, newest first. The engine finds the archive
        (WordPress first, then the pages). An address with no posts gives an empty list, not an error."""
        url = _required(url, "Paste a web address.")
        if not url.lower().startswith(("https://", "http://")):
            raise PageUnreadable("A web address starts with https://.")
        args = [url, "-MaxChars", str(max_chars or self.settings.page_chars), "-Json"]
        if latest > 0:
            args[1:1] = ["-Latest", str(latest)]
        stdout = self._call("blog", args, self.settings.blog_seconds)
        if not stdout.strip():
            return []
        data = _json(stdout)
        if isinstance(data, dict):  # PowerShell writes a lone post as an object
            data = [data]
        return [_model(BlogPost, item) for item in data or []]

    def ask(self, question: str, depth: str, endpoint: ModelEndpoint) -> WebAnswer:
        question = _required(question, "Type a question.")
        if depth not in DEPTHS:
            raise WebSearchError(f"Depth must be one of: {', '.join(DEPTHS)}.")
        timeout = self.settings.ask_seconds.get(depth, 240)
        stdout = self._call("ask", [question, "-Depth", depth, "-Json"], timeout, endpoint)
        return _model(WebAnswer, _json(stdout))

    def doctor(self, endpoint: ModelEndpoint | None = None) -> DoctorReport:
        stdout = self._call("doctor", [], self.settings.doctor_seconds, endpoint)
        return parse_doctor(stdout)

    def cancel(self) -> bool:
        """Stops the running call and anything it started. True when something was running."""
        return self.runner.cancel()

    # -- the one place a process starts --

    def _call(self, command: str, extra: list[str], timeout: float, endpoint: ModelEndpoint | None = None) -> str:
        script = self.check()
        args = [
            "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), command, *extra,
        ]  # fmt: skip
        env = dict(os.environ)
        if self.settings.backend:
            env["SEARCH_BACKEND"] = self.settings.backend
        # Her provider keys go in the environment, never the arguments, so they don't show in a process list.
        keys = self.keys() if self.keys else {}
        for name, variable in (("brave", "BRAVE_API_KEY"), ("tavily", "TAVILY_API_KEY")):
            if keys.get(name):
                env[variable] = keys[name]
        if endpoint:
            # The key goes in the environment, not the arguments, so it never shows in a process list.
            env |= {"QWEN_BASE_URL": endpoint.base_url, "QWEN_MODEL": endpoint.model, "QWEN_API_KEY": endpoint.key}
        self._record(command, extra)
        with self._lock:
            self.running, self.progress = command, ""
            try:
                result = self.runner.run(args, cwd=script.parent, env=env, timeout=timeout, progress=self._progress)
            finally:
                self.running = ""
        log.info("Web search engine: %s finished with exit code %s", command, result.exit_code)
        if result.cancelled:
            raise Cancelled("Stopped.")
        if result.timed_out:
            raise _classify(command, f"The web search took longer than {int(timeout)} seconds, so it was stopped.")
        if result.exit_code != 0:
            raise _classify(command, _last_error(result.stderr))
        return result.stdout

    def _record(self, command: str, extra: list[str]) -> None:
        """Writes what is about to leave to the outbound log. The engine check sends nothing she typed."""
        if self.log_path is None or command == "doctor" or not extra:
            return
        entry: dict[str, str] = {"url" if command in {"fetch", "blog"} else "query": extra[0], "via": command}
        if "-Backend" in extra:
            entry["provider"] = extra[extra.index("-Backend") + 1]
        record_sent(self.log_path, **entry)

    def _progress(self, line: str) -> None:
        self.progress = line.removeprefix("[..]").removeprefix("[+]").removeprefix("[!]").strip()


def _required(text: str, message: str) -> str:
    text = (text or "").strip()
    if not text:
        raise WebSearchError(message)
    return text


def _json(stdout: str):
    try:
        return json.loads(stdout.lstrip("﻿"))
    except json.JSONDecodeError as e:
        raise WebSearchError("The web-search engine sent back something that wasn't readable.") from e


def _model(kind: type[BaseModel], data) -> BaseModel:
    try:
        return kind.model_validate(data)
    except ValidationError as e:
        raise WebSearchError("The web-search engine sent back something that wasn't readable.") from e


def _last_error(stderr: str) -> str:
    lines = [line[len(ERROR_PREFIX) :].strip() for line in stderr.splitlines() if line.startswith(ERROR_PREFIX)]
    return lines[-1] if lines else "The web-search engine stopped without saying why."


MODEL_DOWN_SIGNS = ("model call failed", "model endpoint", "/models", "/chat/completions")
SEARCH_SIGNS = ("search backends failed", "no search results", "api_key is not set", "searxng_url")


def _classify(command: str, message: str) -> WebSearchError:
    """Sorts a failure into model server down, search failure or page-read failure, for the app to explain."""
    lowered = message.lower()
    short = message.splitlines()[0][:300]
    if command in {"ask", "doctor"} and any(sign in lowered for sign in MODEL_DOWN_SIGNS):
        return ModelServerDown(f"The model server is unreachable. {short}")
    if any(sign in lowered for sign in SEARCH_SIGNS) or command == "search":
        return SearchFailed(f"The web search didn't work. {short}")
    if command in {"fetch", "blog"}:
        return PageUnreadable(f"That page couldn't be read. {short}")
    return WebSearchError(short)


def parse_doctor(stdout: str) -> DoctorReport:
    """The doctor's text report as checks. Lines naming a key are left out."""
    checks: list[DoctorCheck] = []
    found: dict[str, str] = {}
    for line in stdout.splitlines():
        stripped = line.strip()
        if stripped.startswith("[ok]") or stripped.startswith("[FAIL]"):
            ok = stripped.startswith("[ok]")
            checks.append(DoctorCheck(label=stripped.split("]", 1)[1].strip(), ok=ok))
        elif checks and line.startswith("         ") and stripped:
            checks[-1].detail = stripped[:300]
        elif not checks and stripped and "key" not in stripped.lower():
            name, _, value = stripped.partition(" ")
            if name in {"endpoint", "model", "browser", "reader", "robots.txt", "powershell"}:
                found[name] = value.strip()
    return DoctorReport(ok=bool(checks) and all(c.ok for c in checks), checks=checks, settings=found)
