"""Reads a chat message for a web address she wants saved, or a blog she wants gone through.

No network code. Chats can mention clients, so only the address this finds is handed on, never the message.
"""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

URL = re.compile(r"https?://[^\s<>\"'“”‘’]+", re.IGNORECASE)
SAVE_WORDS = re.compile(
    r"\b(save|saving|keep|remember|memory|memorize|library|shelve|add|store|bookmark|hold on to)\b|like this",
    re.IGNORECASE,
)
CRAWL_WORDS = re.compile(
    r"\b(go(ing)? through|crawl|all (of )?(the |its |their )?(blog )?(posts|articles)|every (post|article)|"
    r"each (post|article)|whole (blog|site|archive)|the (blog|archive)|start saving|posts on)\b",
    re.IGNORECASE,
)
NEWEST = re.compile(r"\b(?:newest|latest|last|recent|first|top)\s+(\d{1,3})\b", re.IGNORECASE)


@dataclass
class LinkRequest:
    kind: str  # "save" one page, or "crawl" a blog and save its posts
    url: str
    latest: int = 0  # 0 means every post


def is_listing(url: str) -> bool:
    """A site's home page or its blog listing, rather than one post."""
    path = urlsplit(url).path.strip("/").lower()
    return path in {"", "blog", "posts", "articles", "news"} or path.endswith(("/blog", "/page"))


SAVED_WORDS = {"indexed": "Saved", "replaced": "Updated", "already saved": "Already in your library:"}


def link_answer(text: str, **extra) -> dict:
    """A chat turn for a save or a crawl, shaped like an answer so the chat shows it the same way."""
    return {
        "answer": text, "safety_note": "", "covered": True, "notice": "", "citations": [], "uncited": False, "dose_checks": [],
        "corrections_applied": [], "research_requests": [], "tools_called": [], "suggested_search": "",
    } | extra  # fmt: skip


def saved_answer(saved: dict) -> dict:
    lead = SAVED_WORDS.get(saved["status"], "Saved")
    text = f"{lead} **{saved['title']}**, on your {saved['shelf']} shelf."
    if saved["category"] == "unknown":
        text += " The site isn't in your site list, so it's marked as an unrated website."
    return link_answer(text, web_save=saved)


def crawl_answer(crawl: dict) -> dict:
    host = urlsplit(crawl["url"]).hostname or crawl["url"]
    which = f"the newest {crawl['latest']} posts" if crawl["latest"] else "every post"
    text = (
        f"Going through the blog at **{host}** and saving {which} to your library. Each one is put on a shelf as "
        "it's saved. You can keep asking questions while it works."
    )
    return link_answer(text, crawl_id=crawl["id"])


def failed_answer(request: "LinkRequest", why: str) -> dict:
    lead = "That blog couldn't be gone through." if request.kind == "crawl" else "That page couldn't be saved."
    return link_answer(f"{lead} {why}", web_error=why, web_url=request.url)


def chat_title(request: LinkRequest) -> str:
    host = (urlsplit(request.url).hostname or "").removeprefix("www.")
    return f"Blog from {host}" if request.kind == "crawl" else f"Saved page from {host}"


def read_request(message: str) -> LinkRequest | None:
    """A save or crawl request, or None for an ordinary question. A message that is only an address saves it."""
    found = URL.search(message or "")
    if not found:
        return None
    url = found.group(0).rstrip(".,;:!?)]}")
    words = (message[: found.start()] + " " + message[found.end() :]).strip()
    newest = NEWEST.search(words)
    latest = int(newest.group(1)) if newest else 0
    if CRAWL_WORDS.search(words) or (is_listing(url) and (SAVE_WORDS.search(words) or not words)):
        return LinkRequest("crawl", url, latest)
    if SAVE_WORDS.search(words) or not words:
        return LinkRequest("save", url)
    return None
