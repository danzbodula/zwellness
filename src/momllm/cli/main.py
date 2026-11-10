"""The momllm command. Every command except serve calls the local API."""

import subprocess
import sys
import time
from pathlib import Path

import httpx
import typer

from momllm.config import ConfigError, Settings, load_settings

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Local assistant for clinical notes and her books.")

ASK_TIMEOUT_SECONDS = 900


def _fail(message: str) -> typer.Exit:
    typer.secho(message, fg=typer.colors.RED, err=True)
    return typer.Exit(code=1)


def _settings() -> Settings:
    try:
        return load_settings()
    except ConfigError as e:
        raise _fail(str(e)) from e


def _call(method: str, path: str, timeout: float = 60, **kwargs) -> dict | list:
    settings = _settings()
    if not settings.api_token_path.exists():
        raise _fail("The backend hasn't started yet. Run: momllm serve")
    token = settings.api_token_path.read_text(encoding="utf-8").strip()
    url = f"http://{settings.api.host}:{settings.api.port}{path}"
    try:
        response = httpx.request(
            method, url, headers={"Authorization": f"Bearer {token}"}, timeout=timeout, **kwargs
        )
    except httpx.ConnectError as e:
        raise _fail("The backend isn't running. Run: momllm serve") from e
    except httpx.TimeoutException as e:
        raise _fail("The backend took too long to answer.") from e
    if response.status_code >= 400:
        raise _fail(response.json().get("detail", "That didn't work."))
    return response.json()


def _wait(job_ids: list[str]) -> list[dict]:
    finished = []
    for job_id in job_ids:
        while True:
            job = _call("GET", f"/jobs/{job_id}")
            if job["state"] in ("done", "failed"):
                finished.append(job)
                break
            time.sleep(1)
    return finished


@app.command()
def serve() -> None:
    """Start the local API on 127.0.0.1."""
    settings = _settings()
    typer.echo(f"Starting on {settings.api.host}:{settings.api.port} ({settings.env_name}). Press Ctrl+C to stop.")
    subprocess.run([sys.executable, "-m", "momllm.api"], check=False)


@app.command()
def scan() -> None:
    """Process the inbox and wait for both readers."""
    result = _call("POST", "/notes/scan")
    typer.echo(f"Accepted {result['accepted']} scan(s). Skipped {result['skipped']} unsupported file(s).")
    failed = [j for j in _wait(result["jobs"]) if j["state"] == "failed"]
    for job in failed:
        typer.secho(job["error"], fg=typer.colors.RED)
    typer.echo("Done. Run 'momllm notes' to see what's ready for review.")


@app.command()
def notes(status: str | None = None, category: str | None = None) -> None:
    """List notes by ID, status and category."""
    params = {k: v for k, v in {"status": status, "category": category}.items() if v}
    for note in _call("GET", "/notes", params=params):
        typer.echo(f"{note['id']}  {note['status']:<12} {note['category'] or '-':<20} {len(note['flags'])} flag(s)")


@app.command()
def review(note_id: str) -> None:
    """Open the scan and transcription side by side, then approve the corrected text."""
    note = _call("GET", f"/notes/{note_id}")
    _call("POST", f"/notes/{note_id}/open-review")
    typer.echo("The scan and transcription are open. Correct the text, save it, then come back here.")
    for flag in note["flags"]:
        detail = f" ({flag['detail']})" if flag["detail"] else ""
        typer.echo(f"  Check: {flag['word']}{detail} [{flag['reason']}]")
    if typer.confirm("Is the saved transcription correct?"):
        _call("PUT", f"/notes/{note_id}/transcription", json={})
        typer.echo("Marked as reviewed.")
    else:
        typer.echo("Not approved. Nothing changed.")


@app.command()
def summarize(note_id: str) -> None:
    """Categorize and summarize a reviewed note."""
    job = _call("POST", f"/notes/{note_id}/summarize")
    finished = _wait([job["id"]])[0]
    if finished["state"] == "failed":
        raise _fail(finished["error"])
    note = _call("GET", f"/notes/{note_id}")
    typer.echo(f"Category: {note['category']}\n\n{note['summary']}")


@app.command()
def ask(question: str) -> None:
    """Answer a question from her books, with citations."""
    result = _call("POST", "/ask", json={"question": question}, timeout=ASK_TIMEOUT_SECONDS)
    if result["notice"]:
        typer.secho(result["notice"] + "\n", fg=typer.colors.YELLOW)
    typer.echo(result["answer"])
    if result["safety_note"]:
        typer.secho("\nSafety and evidence", bold=True)
        typer.echo(result["safety_note"])
    if result["citations"]:
        typer.echo("\nSources:")
        for citation in result["citations"]:
            typer.echo(f"  [{citation['number']}] {citation['source']}")
    if result["uncited"]:
        typer.secho("\nThe model cited no passages, so check this answer against her books.", fg=typer.colors.YELLOW)
    if result["suggested_search"]:
        typer.echo(f'\nTo research it: momllm fp "{result["suggested_search"]}"')


def _finish(job: dict) -> dict:
    finished = _wait([job["id"]])[0]
    if finished["state"] == "failed":
        raise _fail(finished["error"])
    return finished["result"]


def _confirm_one(proposal: dict) -> bool:
    typer.echo(f'\nSearch for: "{proposal["query"]}"')
    typer.echo(f"Sources: {', '.join(proposal['sources'])}")
    typer.echo("Only these words leave this computer.")
    return typer.confirm("Send this search?")


def _approve_searches(proposals: list[dict]) -> int:
    """Shows the exact words of every search. Nothing goes out unless she says yes to each."""
    if not proposals:
        typer.echo("No searches were proposed.")
        return 0
    chosen = proposals
    if len(proposals) > 1:
        typer.echo(f"\n{len(proposals)} searches are proposed. Only these words leave this computer:")
        for proposal in proposals:
            typer.echo(f'  "{proposal["query"]}"')
        typer.echo(f"Sources: {', '.join(proposals[0]['sources'])}")
        if not typer.confirm("Send all of them?"):
            chosen = [p for p in proposals if _confirm_one(p)]
    elif not _confirm_one(proposals[0]):
        chosen = []
    jobs = [_call("POST", f"/research/proposals/{p['id']}/approve")["id"] for p in chosen]
    for job in _wait(jobs):
        if job["state"] == "failed":
            typer.secho(job["error"], fg=typer.colors.RED)
            continue
        for source, outcome in job["result"]["results"].items():
            found = len(outcome["titles"])
            line = f"  {source}: {found} result(s)" if outcome["status"] == "ok" else f"  {source}: {outcome['reason']}"
            typer.echo(line)
    return len(jobs)


sources_app = typer.Typer(help="Choose which sources research uses.", invoke_without_command=True)
app.add_typer(sources_app, name="sources")

KNOB = {0: "conventional only", 3: "conventional first", 5: "balanced", 7: "holistic first", 10: "holistic only"}


def _show_sources(listing: dict) -> None:
    prefs = listing["prefs"]
    lean = prefs["lean"]
    name = KNOB.get(lean) or ("leans conventional" if lean < 5 else "leans holistic")
    typer.echo(f"Holistic lean: {lean}/10 ({name}). Unknown websites: {'on' if prefs['unknown_sites'] else 'off'}.")
    if prefs["blocked"]:
        typer.echo(f"Blocked: {', '.join(prefs['blocked'])}")
    typer.echo("\nSources:")
    for s in listing["sources"]:
        state = "on " if s["weight"] > 0 else "off"
        typer.echo(f"  {state} {s['name']:<16} {s['category']:<13} {s['label']}")
    typer.echo("\nWebsites (* = searched directly):")
    for s in sorted(listing["sites"], key=lambda s: (s["category"], s["name"])):
        state = "on " if s["weight"] > 0 else "off"
        mark = "*" if s["searchable"] else " "
        typer.echo(f"  {state}{mark} {s['category']:<13} {s['name']:<32} {s['label']}")
    typer.echo("\nChange with: momllm sources lean <0-10>, momllm sources block <name>, momllm sources allow <name>")


@sources_app.callback()
def sources_list(ctx: typer.Context) -> None:
    """Show every source and website, and whether it's on."""
    if ctx.invoked_subcommand is None:
        _show_sources(_call("GET", "/sources"))


@sources_app.command("lean")
def sources_lean(value: int) -> None:
    """Turn the knob: 0 = conventional only, 5 = balanced, 10 = holistic only."""
    _show_sources(_call("PUT", "/sources", json={"lean": value}))


@sources_app.command("block")
def sources_block(name: str) -> None:
    """Block a source, a website, or a whole category such as contested."""
    _show_sources(_call("PUT", "/sources", json={"block": name}))


@sources_app.command("allow")
def sources_allow(name: str) -> None:
    """Allow a source, website or category again."""
    _show_sources(_call("PUT", "/sources", json={"allow": name}))


@sources_app.command("unknown")
def sources_unknown(on: bool) -> None:
    """Whether web search may read websites that aren't in the directory."""
    _show_sources(_call("PUT", "/sources", json={"unknown_sites": on}))


@app.command()
def crawl(site: list[str] = typer.Option(None, help="Only these sites"), max_posts: int | None = None) -> None:
    """Download holistic sites' articles so searches run on this PC. Sends no search words."""
    listing = _call("GET", "/sources")
    sites = site or [s["name"] for s in listing["sites"] if s["searchable"] and s["weight"] > 0 and s["name"] != "en.wikipedia.org"]
    typer.echo(f"This downloads articles from {len(sites)} holistic website(s): {', '.join(sites)}")
    typer.echo("No search words are sent. It waits between requests and follows each site's robots.txt.")
    typer.echo("The first download takes a while. Later ones fetch only what changed.")
    if not typer.confirm("Start the download?"):
        typer.echo("Nothing was downloaded.")
        return
    _call("POST", "/sites/crawl", json={"sites": site or None, "max_posts": max_posts})
    last = -1
    while True:
        state = _call("GET", "/sites/crawl")
        if state["saved"] != last:
            typer.echo(f"  {state['saved']} article(s) so far")
            last = state["saved"]
        if not state["running"]:
            break
        time.sleep(5)
    typer.echo("\nDone:")
    for domain, progress in state["sites"].items():
        typer.echo(f"  {domain:<32} {progress['saved']:>5} new or changed  {progress['status']}")
    typer.echo(f"Articles in the local index: {state['index']['pages']}")


@app.command()
def fp(topic: str) -> None:
    """Quick search, such as: momllm fp "MCAS mast cell". You approve the exact words first."""
    proposal = _call("POST", "/research/proposals", json={"query": topic})
    if _approve_searches([proposal]):
        done = _call("GET", f"/research/proposals/{proposal['id']}")
        for source, outcome in done["results"].items():
            for title in outcome["titles"]:
                typer.echo(f"  [{source}] {title}")
        typer.echo("Saved to the shelves.")


@app.command()
def protocol(topic: str, focus: str = "") -> None:
    """Research a topic and write a protocol article. You approve every search."""
    plan = _call("POST", "/protocols/build", json={"topic": topic, "focus": focus})
    _approve_searches(plan["proposals"])
    typer.echo("\nWriting the protocol. This runs offline from what's on the shelves.")
    result = _finish(_call("POST", f"/protocols/build/{plan['build_id']}/write"))
    _show_protocol(result["name"])


def _show_protocol(name: str) -> None:
    found = _call("GET", f"/protocols/{name}")
    typer.echo(found["article"])
    typer.echo(f"Claims to check: {found['flagged_claims']}. Readable copy: {found['file']}")
    if found["is_draft"]:
        _offer_save(name, found["flagged_claims"])


def _offer_save(name: str, flagged: int) -> None:
    """Nothing enters the library without her yes."""
    typer.echo(f"To disagree first: momllm disagree {name} \"what's wrong\"")
    if not typer.confirm("Save this to your protocol library?"):
        typer.echo("Left as a draft. Nothing was added to the library.")
        return
    accept = bool(flagged) and typer.confirm(f"{flagged} claim(s) still need checking. Save anyway?")
    if flagged and not accept:
        typer.echo("Left as a draft.")
        return
    result = _call("POST", f"/protocols/{name}/keep", json={"accept_flags": accept})
    typer.echo(f"Saved to your library: {result['name']}, version {result['version']}.")


@app.command("protocol-ask")
def protocol_ask(name: str, question: str) -> None:
    """Ask a question about one protocol (its draft, if there is one), answered from its own points and sources."""
    result = _call("POST", f"/protocols/{name}/ask", timeout=ASK_TIMEOUT_SECONDS, json={"question": question})
    typer.echo(result["answer"])
    if result["safety_note"]:
        typer.echo(f"\nSafety and evidence\n{result['safety_note']}")
    for c in result["citations"]:
        typer.echo(f"[{c['number']}] {c['title']}  ({c['evidence']})")


@app.command()
def protocols(name: str | None = None) -> None:
    """List the library and drafts, or read one."""
    if name:
        _show_protocol(name)
        return
    listing = _call("GET", "/protocols")
    for group, items in (("Library", listing["saved"]), ("Drafts", listing["drafts"])):
        typer.echo(f"{group}:")
        for item in items:
            typer.echo(f"  {item['name']:<36} v{item['version']}  researched {item['last_researched'][:10] or 'never'}")


@app.command()
def refresh(name: str | None = None) -> None:
    """Re-research saved protocols that are due, and offer any update for review."""
    due = [{"name": name}] if name else _call("GET", "/protocols/refresh/due")
    if not due:
        typer.echo("Everything was researched within the last month.")
        return
    for item in due:
        typer.echo(f"\nRe-researching {item['name']}. You approve each search.")
        plan = _call("POST", f"/protocols/{item['name']}/refresh")
        _approve_searches(plan["proposals"])
        result = _finish(_call("POST", f"/protocols/refresh/{plan['build_id']}/finish"))
        typer.echo(f"New sources: {result['new_sources']}")
        if not result["draft"]:
            typer.echo("Nothing new. The saved protocol is unchanged.")
            continue
        for change in result["changes"]:
            typer.echo(f"  {change}")
        _show_protocol(item["name"])


@app.command()
def discard(name: str) -> None:
    """Throw away a draft. The saved version, if any, stays."""
    _call("DELETE", f"/protocols/{name}/draft")
    typer.echo("Draft discarded.")


@app.command()
def disagree(name: str, feedback: str, section: str = "") -> None:
    """Disagree with a draft. It's remembered, alternatives are researched, and the draft is rewritten."""
    result = _call("POST", f"/protocols/{name}/disagree", json={"feedback": feedback, "section": section}, timeout=300)
    typer.echo("Saved to memory. Here are alternative searches:")
    _approve_searches(result["proposals"])
    _finish(_call("POST", f"/protocols/{name}/revise"))
    _show_protocol(name)


@app.command()
def labs(file: Path | None = None, text: str | None = None, context: str = "") -> None:
    """Submit labs as a text PDF, a text file, or typed values, and extract them for review."""
    body = {"text": text, "path": str(file.resolve()) if file else None, "context": context}
    record = _finish(_call("POST", "/labs", json=body))
    _show_values(record)
    typer.echo(f"\nIf these are right, run: momllm labs-ok {record['id']}")


def _show_values(record: dict) -> None:
    for v in record["values"]:
        warning = "" if v["in_source"] else "  NOT FOUND IN SOURCE"
        typer.echo(f"  {v['name']}: {v['value']} {v['unit']} [{v['reference_range']}] {v['position']}{warning}")


@app.command("labs-ok")
def labs_ok(lab_id: str) -> None:
    """Confirm the extracted values are right."""
    _call("PUT", f"/labs/{lab_id}/values", json={})
    typer.echo(f"Reviewed. Now run: momllm interpret {lab_id}")


@app.command()
def interpret(lab_id: str) -> None:
    """Interpret reviewed labs, offline, with suggested treatments."""
    record = _finish(_call("POST", f"/labs/{lab_id}/interpret"))
    if record["notice"]:
        typer.secho(record["notice"] + "\n", fg=typer.colors.YELLOW)
    typer.echo(record["interpretation"])
    if record["safety_note"]:
        typer.secho("\nSafety and evidence", bold=True)
        typer.echo(record["safety_note"])
    for citation in record["citations"]:
        typer.echo(f"  [{citation['number']}] {citation['source']}")
    for flag in record["flags"]:
        typer.secho(f"Check: {flag}", fg=typer.colors.YELLOW)
    for topic in record["research_suggestions"]:
        typer.echo(f'Suggested research topic: "{topic}". To run it: momllm fp "{topic}"')


@app.command()
def correct(what_is_right: str, wrong: str = "", topic: str = "", protocol_name: str | None = None) -> None:
    """Teach it a correction. It applies to every later answer."""
    body = {"correct": what_is_right, "wrong": wrong, "topic": topic, "protocol": protocol_name}
    item = _call("POST", "/corrections", json=body)
    typer.echo(f"Remembered as {item['id']}.")


@app.command()
def memory() -> None:
    """List her corrections."""
    for item in _call("GET", "/corrections"):
        typer.echo(f"{item['id']}  {item['topic'] or '-'}: {item['correct']}")


@app.command()
def forget(correction_id: str) -> None:
    """Delete a correction."""
    _call("DELETE", f"/corrections/{correction_id}")
    typer.echo("Forgotten.")


@app.command("add-book")
def add_book(path: Path, shelf: str = "Books", label: str = "book", url: str = "") -> None:
    """Add a book or saved page to a shelf. Reports the file name and counts only."""
    body = {"path": str(path.resolve()), "shelf": shelf, "label": label, "url": url}
    job = _call("POST", "/books", json=body)
    finished = _wait([job["id"]])[0]
    if finished["state"] == "failed":
        raise _fail(finished["error"])
    result = finished["result"]
    typer.echo(f"{result['file']}: {result['status']}, {result['chunks']} chunks")
    if result.get("error"):
        typer.secho(result["error"], fg=typer.colors.RED)


@app.command()
def reindex() -> None:
    """Bring the library's index up to date after an upgrade. Reports counts only."""
    finished = _wait([_call("POST", "/books/reindex")["id"]])[0]
    if finished["state"] == "failed":
        raise _fail(finished["error"])
    typer.echo(f"Reindexed {finished['result']['books']} books, {finished['result']['chunks']} passages.")


web_app = typer.Typer(no_args_is_help=True, help="Web research and saved web pages, through the web-search engine.")
app.add_typer(web_app, name="web")


def _web_job(path: str, body: dict | None = None) -> dict:
    """Starts a web job and shows the engine's progress until it ends. Ctrl+C stops the engine too."""
    job = _call("POST", path, json=body or {})
    last = ""
    try:
        while True:
            found = _call("GET", f"/jobs/{job['id']}")
            if found["state"] in ("done", "failed"):
                break
            progress = _call("GET", "/web/status")["progress"]
            if progress and progress != last:
                typer.secho(f"  {progress}", fg=typer.colors.BRIGHT_BLACK)
                last = progress
            time.sleep(1)
    except KeyboardInterrupt:
        _call("POST", "/web/cancel")
        raise _fail("Stopped.") from None
    if found["state"] == "failed":
        raise _fail(found["error"])
    return found["result"]


@web_app.command("save")
def web_save(url: str) -> None:
    """Save a web page to her library: it's read, put on a shelf and labeled from the site directory."""
    result = _web_job("/web/pages", {"url": url})
    typer.echo(f"{result['title']}")
    typer.echo(f"  Shelf: {result['shelf']}.  Label: {result['evidence']}.  Site: {result['site']}")
    typer.echo(f"  {result['status']}, {result['chunks']} chunks, {result['chars']} characters, read via {result['via']}")
    typer.echo(f"  {result['url']}")


@web_app.command("search")
def web_search(query: str) -> None:
    """Search the web. Shows titles and addresses."""
    for number, item in enumerate(_call("POST", "/web/search", timeout=120, json={"query": query}), 1):
        typer.echo(f"[{number}] {item['title']}")
        typer.echo(f"    {item['url']}  ({item['evidence']})")


@web_app.command("ask")
def web_ask(question: str, depth: str = typer.Option("standard", help="quick, standard or deep")) -> None:
    """Ask a question the engine researches on the web, with numbered sources."""
    result = _web_job("/web/ask", {"question": question, "depth": depth})
    typer.echo(result["answer"])
    typer.echo("")
    for number, source in enumerate(result["sources"], 1):
        typer.echo(f"[{number}] {source['title']}  {source['url']}  ({source['evidence']})")


@web_app.command("doctor")
def web_doctor() -> None:
    """Check the web-search engine: model, search, browser and page reading."""
    result = _web_job("/web/doctor")
    for name, value in result["settings"].items():
        typer.echo(f"  {name:<11} {value}")
    for check in result["checks"]:
        mark = typer.style("ok  ", fg=typer.colors.GREEN) if check["ok"] else typer.style("FAIL", fg=typer.colors.RED)
        typer.echo(f"  {mark} {check['label']}" + (f"  ({check['detail']})" if check["detail"] else ""))
    typer.echo("Ready." if result["ok"] else "Some checks failed.")


@web_app.command("build")
def web_build(topic: list[str] = typer.Option(None, help="Only these topics"), per_topic: int | None = None) -> None:
    """Build the library from her topic list: holistic sites only, each article saved and shelved. Ctrl+C stops it."""
    crawl = _call("POST", "/web/build", json={"topics": topic or None, "per_topic": per_topic})
    shown, searching = 0, ""
    try:
        while True:
            crawl = _call("GET", f"/web/crawls/{crawl['id']}")
            if crawl.get("searching") and crawl["searching"] != searching:
                searching = crawl["searching"]
                typer.secho(f"  finding articles on {searching}", fg=typer.colors.BRIGHT_BLACK)
            for post in crawl["posts"][shown:]:
                if post["status"] in ("waiting", "saving"):
                    break
                typer.echo(f"  {post['topic'][:24]:<24}  {post['title'][:52]:<52}  {post['status']}  {post['shelf']}")
                shown += 1
            if crawl["state"] not in ("reading", "saving"):
                break
            time.sleep(1)
    except KeyboardInterrupt:
        _call("POST", f"/web/crawls/{crawl['id']}/stop")
        raise _fail("Stopped.") from None
    typer.echo(f"{crawl['total']} articles: {crawl['saved']} saved, {crawl['already']} already saved, {crawl['failed']} failed.")


@web_app.command("blog")
def web_blog(url: str, newest: int = typer.Option(0, help="Only the newest N posts; 0 for all")) -> None:
    """Go through a blog and save every post, showing each one as it's saved. Ctrl+C stops it."""
    crawl = _call("POST", "/web/crawls", json={"url": url, "latest": newest})
    shown = 0
    try:
        while True:
            crawl = _call("GET", f"/web/crawls/{crawl['id']}")
            for post in crawl["posts"][shown:]:
                if post["status"] in ("waiting", "saving"):
                    break
                label = {"saved": "saved", "already saved": "already saved", "failed": "FAILED"}[post["status"]]
                typer.echo(f"  {post['date']}  {post['title'][:60]:<60}  {label}  {post['shelf']}")
                shown += 1
            if crawl["state"] not in ("reading", "saving"):
                break
            time.sleep(1)
    except KeyboardInterrupt:
        _call("POST", f"/web/crawls/{crawl['id']}/stop")
        raise _fail("Stopped.") from None
    if crawl["state"] == "failed":
        raise _fail(crawl["error"])
    typer.echo(
        f"{crawl['total']} posts, {crawl['words']} words. {crawl['saved']} saved, {crawl['already']} already saved, "
        f"{crawl['failed']} failed. {crawl['state'].capitalize()}."
    )


@web_app.command("cancel")
def web_cancel() -> None:
    """Stop the web search that's running."""
    typer.echo("Stopped." if _call("POST", "/web/cancel")["cancelled"] else "Nothing was running.")


@app.command("set-password")
def set_password_command() -> None:
    """Set the password for the app. Typed here, never shown, stored only as a hash."""
    from momllm.passwords import set_password

    password = typer.prompt("New app password", hide_input=True, confirmation_prompt=True)
    try:
        set_password(_settings(), password)
    except ValueError as e:
        raise _fail(str(e)) from e
    typer.echo("Password set. Restart the backend if it's running.")


@app.command()
def status() -> None:
    """Show health, queue and counts."""
    result = _call("GET", "/status")
    typer.echo(f"Environment:  {result['environment']}")
    typer.echo(f"Real data:    {'allowed' if result['real_data_allowed'] else 'not allowed yet'}")
    typer.echo(f"Model loaded: {result['loaded_model'] or 'none'}")
    typer.echo(f"Jobs waiting: {result['jobs_waiting']}")
    typer.echo(f"Notes:        {result['notes']}")
    typer.echo(f"Sources:      {result['sources']}")
    if result["sources"].get("needs_reindex"):
        typer.secho("The library's index is from an earlier version. Run: momllm reindex", fg=typer.colors.YELLOW)
    typer.echo(f"Protocols:    {result['protocols']}")
    typer.echo(f"Labs:         {result['labs']}")
    typer.echo(f"Corrections:  {result['corrections']}")
    typer.echo(f"Holistic lean: {result['holistic_lean']}/10. Web search: {result['web_search']}. Web engine: {result['web_engine']}.")
    index = result["site_index"]
    when = index["last_download"][:10] or "never"
    busy = " (downloading now)" if index["downloading"] else ""
    typer.echo(f"Local site index: {index['articles']} articles, last downloaded {when}{busy}.")
    if index["due"] and not index["downloading"]:
        typer.secho("The site index is over a month old. Run: momllm crawl", fg=typer.colors.YELLOW)
    if result["protocols"]["due_for_research"]:
        typer.secho(f"{result['protocols']['due_for_research']} protocol(s) are due for re-research. Run: momllm refresh", fg=typer.colors.YELLOW)
