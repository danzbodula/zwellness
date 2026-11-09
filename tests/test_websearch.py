"""The web-search engine adapter and saved web pages. A fake process runner stands in for the script: no network,
no model. Tests that need the live engine are manual (see TRY-IT.md)."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from momllm.core.research.web import FALLBACK_SHELF, clean_title, trim_tail
from momllm.core.research.websearch import (
    Cancelled,
    EngineMissing,
    ModelEndpoint,
    ModelServerDown,
    PageUnreadable,
    ProcessRunner,
    RunResult,
    SearchFailed,
    WebSearch,
    WebSearchError,
    parse_doctor,
)
from momllm.core.services import build_services

ENDPOINT = ModelEndpoint("http://127.0.0.1:8931/v1", "qwen3.5-9b", "made-up-key")


class FakeRunner:
    def __init__(self, result: RunResult | None = None, progress: list[str] | None = None) -> None:
        self.result = result or RunResult(0, "[]", "")
        self.progress_lines = progress or []
        self.calls: list[dict] = []
        self.cancelled = False

    def run(self, args, *, cwd, env, timeout, progress) -> RunResult:
        self.calls.append({"args": args, "cwd": cwd, "env": env, "timeout": timeout})
        for line in self.progress_lines:
            progress(line)
        return self.result

    def cancel(self) -> bool:
        self.cancelled = True
        return True


@pytest.fixture
def script(tmp_path: Path) -> Path:
    path = tmp_path / "engine" / "qwen-websearch.ps1"
    path.parent.mkdir()
    path.write_text("# stand-in", encoding="utf-8")
    return path


def engine(settings, script: Path, runner: FakeRunner) -> WebSearch:
    return WebSearch(settings.websearch.model_copy(update={"script": script}), runner)


def page_json(text: str = "Low ferritin and orthostatic symptoms. " * 20, url: str = "https://example.org/post") -> str:
    return json.dumps({"url": url, "title": "A made-up post", "via": "http", "status": 200, "chars": len(text), "text": text})


# ---- The process contract ----


def test_search_parses_results(settings, script):
    stdout = json.dumps([
        {"title": "One", "url": "https://a.example/1", "snippet": "s", "engine": "bing"},
        {"title": "Two", "url": "https://b.example/2", "snippet": "", "engine": "bing"},
    ])  # fmt: skip
    runner = FakeRunner(RunResult(0, stdout, "[..] searching: made up"))
    results = engine(settings, script, runner).search("made up topic")
    assert [r.url for r in results] == ["https://a.example/1", "https://b.example/2"]
    call = runner.calls[0]
    assert call["args"][:6] == ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    assert call["args"][6:] == ["search", "made up topic", "-Top", "8", "-Backend", settings.websearch.backend, "-Json"]
    assert call["cwd"] == script.parent
    assert call["timeout"] == settings.websearch.search_seconds


def test_a_lone_search_result_is_still_a_list(settings, script):
    stdout = json.dumps({"title": "One", "url": "https://a.example/1", "snippet": "", "engine": "ddg"})
    assert len(engine(settings, script, FakeRunner(RunResult(0, stdout, ""))).search("x")) == 1


def test_arguments_go_as_a_list_so_urls_arrive_intact(settings, script):
    url = "https://example.org/page?a=1&b=2"
    runner = FakeRunner(RunResult(0, page_json(url=url), ""))
    engine(settings, script, runner).fetch(url)
    args = runner.calls[0]["args"]
    assert isinstance(args, list)
    assert args[args.index("fetch") + 1] == url


def test_failure_takes_the_last_error_line(settings, script):
    stderr = "[..] reading page\n[x] first problem\n[x] could not read https://example.org/x. HTTP 403"
    runner = FakeRunner(RunResult(1, "", stderr))
    with pytest.raises(PageUnreadable, match="HTTP 403"):
        engine(settings, script, runner).fetch("https://example.org/x")


def test_malformed_json_is_a_plain_error(settings, script):
    with pytest.raises(WebSearchError, match="wasn't readable"):
        engine(settings, script, FakeRunner(RunResult(0, "{not json", ""))).search("x")


def test_timeout_is_reported(settings, script):
    runner = FakeRunner(RunResult(1, "", "", timed_out=True))
    with pytest.raises(SearchFailed, match="took longer"):
        engine(settings, script, runner).search("x")


def test_search_failure_is_its_own_kind(settings, script):
    runner = FakeRunner(RunResult(1, "", "[x] All search backends failed. bing: 429"))
    with pytest.raises(SearchFailed):
        engine(settings, script, runner).search("x")


def test_model_server_down_is_its_own_kind(settings, script):
    stderr = "[..] planning searches\n[x] Model call failed at http://127.0.0.1:8931/v1/chat/completions: refused"
    with pytest.raises(ModelServerDown, match="model server is unreachable"):
        engine(settings, script, FakeRunner(RunResult(1, "", stderr))).ask("what is it?", "quick", ENDPOINT)


def test_cancel_is_reported(settings, script):
    with pytest.raises(Cancelled):
        engine(settings, script, FakeRunner(RunResult(1, "", "", cancelled=True))).search("x")


def test_utf8_answer_survives(settings, script):
    answer = "Ashwagandha – withanolides; 黄芪 (huáng qí) [1]"
    stdout = json.dumps({"question": "q", "answer": answer, "queries": ["a"], "elapsed": 1.3,
                         "sources": [{"title": "T", "url": "https://example.org"}]}, ensure_ascii=False)  # fmt: skip
    runner = FakeRunner(RunResult(0, "\ufeff" + stdout, ""))
    result = engine(settings, script, runner).ask("q", "standard", ENDPOINT)
    assert result.answer == answer
    assert runner.calls[0]["timeout"] == settings.websearch.ask_seconds["standard"]


def test_the_model_key_goes_in_the_environment_not_the_arguments(settings, script):
    stdout = json.dumps({"question": "q", "answer": "a", "sources": []})
    runner = FakeRunner(RunResult(0, stdout, ""))
    engine(settings, script, runner).ask("q", "deep", ENDPOINT)
    call = runner.calls[0]
    assert "made-up-key" not in " ".join(call["args"])
    assert call["env"]["QWEN_API_KEY"] == "made-up-key"
    assert call["env"]["QWEN_BASE_URL"] == ENDPOINT.base_url
    assert call["timeout"] == settings.websearch.ask_seconds["deep"]


def test_progress_lines_are_kept(settings, script):
    seen = []
    runner = FakeRunner(RunResult(0, "[]", ""), progress=["[..] searching: made up"])
    web = engine(settings, script, runner)
    original = web._progress
    web._progress = lambda line: (seen.append(line), original(line))
    web.search("made up")
    assert web.progress == "searching: made up"


def test_missing_script_is_a_clear_error(settings, tmp_path):
    web = WebSearch(settings.websearch.model_copy(update={"script": tmp_path / "nope.ps1"}), FakeRunner())
    with pytest.raises(EngineMissing, match="isn't at"):
        web.search("x")
    assert not web.available()


def test_doctor_report_is_parsed_and_keys_left_out():
    stdout = """
qwen-websearch doctor
  endpoint     http://127.0.0.1:8931/v1
  model        qwen3.5-9b
  api key      sk-made-up

  [ok]   model server reachable
         qwen3.5-9b
  [FAIL] search backend bing
         HTTP 429
"""
    report = parse_doctor(stdout)
    assert [c.ok for c in report.checks] == [True, False]
    assert report.checks[1].detail == "HTTP 429"
    assert not report.ok
    assert "sk-made-up" not in json.dumps(report.model_dump())


# ---- The real runner: timeout and cancel kill the whole process tree ----


def test_timeout_kills_the_process_tree(tmp_path):
    killed: list[int] = []

    def killer(pid: int) -> None:
        killed.append(pid)
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, check=False)

    runner = ProcessRunner(killer)
    result = runner.run(
        [sys.executable, "-c", "import time; time.sleep(30)"], cwd=tmp_path, env=None, timeout=1, progress=lambda _: None
    )
    assert result.timed_out and len(killed) == 1


def test_real_runner_decodes_utf8_and_streams_progress(tmp_path):
    code = (
        "import sys; sys.stderr.buffer.write('[..] lecture: café\\n'.encode()); sys.stderr.flush();"
        "sys.stdout.buffer.write('{\"a\": \"黄芪 – ok\"}'.encode())"
    )
    seen: list[str] = []
    result = ProcessRunner().run([sys.executable, "-c", code], cwd=tmp_path, env=None, timeout=30, progress=seen.append)
    assert json.loads(result.stdout) == {"a": "黄芪 – ok"}
    assert seen == ["[..] lecture: café"]


# ---- Saving a page ----


def test_saving_a_page_shelves_labels_and_indexes_it(settings, models, script):
    runner = FakeRunner(RunResult(0, page_json(url="https://chriskresser.com/made-up-post/"), ""))
    services = build_services(settings, models, web_engine=engine(settings, script, runner))
    models.category = "conditions"
    result = services.web.save_page("https://chriskresser.com/made-up-post/")
    assert result["shelf"] == "Conditions"
    assert result["category"] == "holistic"  # from the site directory, not the page
    assert result["status"] == "indexed" and result["chunks"] > 0
    book = next(b for b in services.library.books() if b["url"] == "https://chriskresser.com/made-up-post/")
    assert book["shelf"] == "Conditions" and book["format"] == "web"
    assert (settings.books_dir / result["file"]).exists()
    prompt = models.chats[-1][-1]["content"]
    assert "<page>" in prompt and "Reply with exactly one of:" in prompt


def test_an_unknown_site_is_unrated_and_odd_replies_go_to_websites(settings, models, script):
    runner = FakeRunner(RunResult(0, page_json(url="https://made-up-blog.example/post"), ""))
    services = build_services(settings, models, web_engine=engine(settings, script, runner))
    models.category = "something else"
    result = services.web.save_page("https://made-up-blog.example/post")
    assert result["category"] == "unknown"
    assert result["shelf"] == FALLBACK_SHELF


def test_saving_the_same_page_twice_is_not_a_duplicate(settings, models, script):
    runner = FakeRunner(RunResult(0, page_json(), ""))
    services = build_services(settings, models, web_engine=engine(settings, script, runner))
    services.web.save_page("https://example.org/post")
    assert services.web.save_page("https://example.org/post")["status"] == "already saved"
    runner.result = RunResult(0, page_json(text="An updated made-up post about iron. " * 20), "")
    assert services.web.save_page("https://example.org/post")["status"] == "replaced"
    assert sum(b["url"] == "https://example.org/post" for b in services.library.books()) == 1
    assert len(list(settings.books_dir.glob("web-*.md"))) == 1


def test_share_and_related_posts_are_trimmed():
    body = "A made-up paragraph about iron.\n" * 20
    tail = "#### Share:\n## Related Posts\n###\nAnother post\nOctober 1, 2025\nTeaser text\nRead More »\n"
    assert trim_tail(body + tail) == body.rstrip()
    early = "## Share this\n" + body  # a share heading near the top is left alone
    assert trim_tail(early) == early


def test_a_trailing_site_name_is_dropped_from_the_title():
    host = "joyfulhearthousecalls.com"
    assert clean_title("POTS or Low Ferritin - Joyful Heart House Calls", host) == "POTS or Low Ferritin"
    assert clean_title("Iron – a made-up guide", host) == "Iron – a made-up guide"


def test_a_page_with_no_text_is_refused(settings, models, script):
    runner = FakeRunner(RunResult(0, page_json(text=" "), ""))
    services = build_services(settings, models, web_engine=engine(settings, script, runner))
    with pytest.raises(PageUnreadable):
        services.web.save_page("https://example.org/empty")


def test_only_web_addresses_are_fetched(settings, script):
    runner = FakeRunner()
    with pytest.raises(PageUnreadable):
        engine(settings, script, runner).fetch("C:/Windows/notepad.exe")
    assert runner.calls == []


def test_ask_releases_the_writer_model(settings, models, script):
    stdout = json.dumps({"question": "q", "answer": "a [1]", "sources": [{"title": "T", "url": "https://chriskresser.com/x"}]})
    services = build_services(settings, models, web_engine=engine(settings, script, FakeRunner(RunResult(0, stdout, ""))))
    released = []
    services.web._endpoint = lambda: ENDPOINT
    services.web._release = lambda: released.append(True)
    result = services.web.ask("q", "quick")
    assert result["sources"][0]["category"] == "holistic"
    assert released == [True]


def test_api_saves_a_page_through_a_job(settings, models, script):
    from fastapi.testclient import TestClient

    from momllm.api.app import create_app
    from momllm.core.keys import ensure_secret

    runner = FakeRunner(RunResult(0, page_json(), ""))
    services = build_services(settings, models, web_engine=engine(settings, script, runner))
    client = TestClient(create_app(settings, services))
    headers = {"Authorization": f"Bearer {ensure_secret(settings.api_token_path)}"}
    job = client.post("/web/pages", json={"url": "https://example.org/post"}, headers=headers).json()
    services.jobs.wait_until_idle()
    found = client.get(f"/jobs/{job['id']}", headers=headers).json()
    assert found["state"] == "done" and found["result"]["shelf"]
    assert client.get("/web/status", headers=headers).json()["available"] is True


# ---- Blogs: the engine's blog command, crawls, and requests in chat ----

from momllm.core.links import read_request  # noqa: E402
from momllm.core.research.web import slugify  # noqa: E402
from momllm.core.research.websearch import BlogPost  # noqa: E402


def blog_json(count: int = 2) -> str:
    posts = [
        {"url": f"https://made-up-blog.example/post-{i}/", "slug": f"post-{i}", "title": f"Made-up post {i} – café notes",
         "date": f"2025-10-0{i + 1}", "author": "", "excerpt": "x", "content_markdown": f"Made-up text number {i} about iron. " * 30,
         "images": [], "word_count": 180 + i, "fetched_via": "rest"}
        for i in range(count)
    ]  # fmt: skip
    return json.dumps(posts, ensure_ascii=False)


def test_blog_posts_are_parsed(settings, script):
    runner = FakeRunner(RunResult(0, blog_json(2), ""))
    posts = engine(settings, script, runner).blog("https://made-up-blog.example/", latest=5)
    assert [p.date for p in posts] == ["2025-10-01", "2025-10-02"]
    assert posts[1].word_count == 181 and "café" in posts[0].title
    args = runner.calls[0]["args"]
    assert args[args.index("blog") + 1 :][:3] == ["https://made-up-blog.example/", "-Latest", "5"]
    assert runner.calls[0]["timeout"] == settings.websearch.blog_seconds


def test_an_empty_archive_is_not_an_error(settings, script):
    assert engine(settings, script, FakeRunner(RunResult(0, "[]", ""))).blog("https://example.com/") == []
    assert engine(settings, script, FakeRunner(RunResult(0, "", ""))).blog("https://example.com/") == []


def test_a_blog_failure_is_shown_word_for_word(settings, script):
    runner = FakeRunner(RunResult(1, "", "[x] could not read https://example.com/blog/. HTTP 404"))
    with pytest.raises(PageUnreadable, match="HTTP 404"):
        engine(settings, script, runner).blog("https://example.com/blog/")


def test_file_names_are_cleaned():
    assert slugify("OMAD – What the heck is that?") == "omad-what-the-heck-is-that"
    assert slugify("Café: vitamin B’s role") == "cafe-vitamin-bs-role"


@pytest.mark.parametrize(
    ("message", "kind", "url", "latest"),
    [
        ("I like this post, save it to your memory https://joyfulhearthousecalls.com/b-supplements-health/",
         "save", "https://joyfulhearthousecalls.com/b-supplements-health/", 0),
        ("https://example.org/a-post/", "save", "https://example.org/a-post/", 0),
        ("Start going through the blog posts at https://joyfulhearthousecalls.com/blog/ and saving them",
         "crawl", "https://joyfulhearthousecalls.com/blog/", 0),
        ("save the newest 5 posts from https://example.org/", "crawl", "https://example.org/", 5),
    ],
)  # fmt: skip
def test_chat_requests_are_read(message, kind, url, latest):
    request = read_request(message)
    assert (request.kind, request.url, request.latest) == (kind, url, latest)


def test_an_ordinary_question_with_a_link_is_left_alone():
    assert read_request("What does https://example.org/a-post/ say about ferritin?") is None
    assert read_request("How do I tell POTS from low ferritin?") is None


def crawl_services(settings, models, script, runner):
    services = build_services(settings, models, web_engine=engine(settings, script, runner))
    return services


def finish(services, crawl_id: str, timeout: float = 20) -> dict:
    import time

    deadline = time.monotonic() + timeout
    while (record := services.web.crawl(crawl_id))["state"] in {"reading", "saving"}:
        assert time.monotonic() < deadline, record
        time.sleep(0.05)
    return record


def test_a_crawl_saves_every_post_with_dated_files(settings, models, script):
    services = crawl_services(settings, models, script, FakeRunner(RunResult(0, blog_json(2), "")))
    record = finish(services, services.web.start_crawl("https://made-up-blog.example/")["id"])
    assert record["state"] == "done" and record["total"] == 2 and record["saved"] == 2
    assert record["words"] == 361 and record["via"] == ["rest"]
    names = sorted(p.name for p in settings.books_dir.glob("*.md"))
    assert names[0].startswith("2025-10-01-made-up-post-0-cafe-notes-")
    copy = (settings.books_dir / names[0]).read_text(encoding="utf-8")
    assert copy.startswith("---\ntitle: ") and "date: 2025-10-01" in copy and "source: https://made-up-blog.example/post-0/" in copy
    again = finish(services, services.web.start_crawl("https://made-up-blog.example/")["id"])
    assert again["already"] == 2 and again["saved"] == 0


def test_an_empty_crawl_ends_with_no_posts(settings, models, script):
    services = crawl_services(settings, models, script, FakeRunner(RunResult(0, "[]", "")))
    record = finish(services, services.web.start_crawl("https://example.com/")["id"])
    assert record["state"] == "done" and record["total"] == 0


def test_a_failed_crawl_keeps_the_engines_words(settings, models, script):
    runner = FakeRunner(RunResult(1, "", "[x] could not read https://example.com/. HTTP 503"))
    services = crawl_services(settings, models, script, runner)
    record = finish(services, services.web.start_crawl("https://example.com/")["id"])
    assert record["state"] == "failed" and "HTTP 503" in record["error"]


def test_a_stopped_crawl_ends_cleanly(settings, models, script):
    services = crawl_services(settings, models, script, FakeRunner(RunResult(1, "", "", cancelled=True)))
    record = finish(services, services.web.start_crawl("https://example.com/")["id"])
    assert record["state"] == "stopped"


def test_chat_saves_a_link_and_starts_a_crawl(settings, models, script):
    from fastapi.testclient import TestClient

    from momllm.api.app import create_app
    from momllm.core.keys import ensure_secret

    runner = FakeRunner(RunResult(0, blog_json(1), ""))
    services = crawl_services(settings, models, script, runner)
    client = TestClient(create_app(settings, services))
    headers = {"Authorization": f"Bearer {ensure_secret(settings.api_token_path)}"}

    chat = client.post("/chats", json={"question": "I like this post, save it to your memory https://made-up-blog.example/post-0/"}, headers=headers).json()
    answer = chat["turns"][0]["answer"]
    assert answer["web_save"]["date"] == "2025-10-01" and "Saved" in answer["answer"]
    assert chat["title"] == "Saved page from made-up-blog.example"
    sent = runner.calls[-1]["args"]
    assert "save it to your memory" not in " ".join(sent)  # only the address leaves, never the chat's words

    chat = client.post(f"/chats/{chat['id']}/ask", json={"question": "now go through https://made-up-blog.example/blog/ and save the posts"}, headers=headers).json()
    crawl_id = chat["turns"][-1]["answer"]["crawl_id"]
    assert finish(services, crawl_id)["state"] == "done"
    assert client.get(f"/web/crawls/{crawl_id}", headers=headers).json()["total"] == 1


def test_the_library_build_keeps_only_holistic_sites(settings, models, script):
    search = json.dumps([
        {"title": "A made-up holistic article", "url": "https://chriskresser.com/made-up-insulin/", "snippet": "", "engine": "bing"},
        {"title": "A made-up news article", "url": "https://news.example.com/insulin/", "snippet": "", "engine": "bing"},
        {"title": "A home page", "url": "https://drjockers.com/", "snippet": "", "engine": "bing"},
    ])  # fmt: skip

    class Runner(FakeRunner):
        def run(self, args, *, cwd, env, timeout, progress):
            self.calls.append({"args": args})
            command = args[6]
            if command == "search":
                return RunResult(0, search, "")
            if command == "blog":
                return RunResult(0, "[]", "")
            return RunResult(0, page_json(url=args[7]), "")

    services = crawl_services(settings, models, script, Runner())
    record = finish(services, services.web.start_build(["insulin resistance"], per_topic=3)["id"])
    assert record["state"] == "done"
    assert [p["url"] for p in record["posts"]] == ["https://chriskresser.com/made-up-insulin/"]
    assert record["posts"][0]["topic"] == "insulin resistance" and record["saved"] == 1
    searched = [c["args"] for c in services.web.engine.runner.calls if c["args"][6] == "search"]
    assert searched[0][7] == "insulin resistance"  # only the topic's words go out


def test_provider_keys_go_in_the_environment_not_the_arguments(settings, script):
    runner = FakeRunner(RunResult(0, "[]", ""))
    web = WebSearch(settings.websearch.model_copy(update={"script": script}), runner,
                    keys=lambda: {"brave": "made-up-brave", "tavily": "made-up-tavily"})  # fmt: skip
    web.search("made up")
    call = runner.calls[0]
    assert call["env"]["BRAVE_API_KEY"] == "made-up-brave" and call["env"]["TAVILY_API_KEY"] == "made-up-tavily"
    assert "made-up" not in " ".join(call["args"])
