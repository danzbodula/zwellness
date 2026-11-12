"""Turns a downloaded page into plain text. No network code."""

import re
from html.parser import HTMLParser

MIN_PAGE_CHARS = 300


class _Stripper(HTMLParser):
    SKIP = {"script", "style", "nav", "footer", "header", "form", "aside", "noscript"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skipping = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in self.SKIP:
            self._skipping += 1

    def handle_data(self, data: str) -> None:
        if not self._skipping:
            self.parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP and self._skipping:
            self._skipping -= 1
        if tag in {"p", "li", "h1", "h2", "h3", "h4", "tr", "div"}:
            self.parts.append("\n\n")


def strip_html(text: str) -> str:
    stripper = _Stripper()
    stripper.feed(text)
    return re.sub(r"\n{3,}", "\n\n", "".join(stripper.parts)).strip()
