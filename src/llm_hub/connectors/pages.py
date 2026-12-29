"""Fetch one official documentation page and turn it into lines of text.

This connector does two things and nothing else: it downloads a page from a
host registered for the provider (every redirect is checked against the same
list), and it converts HTML or Markdown into plain lines in which a table row
keeps its cells and its column headers. What those lines mean is decided in
``llm_hub.pipeline.collect``.
"""

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from llm_hub.connectors.security import UnsafeSourceUrl, validate_official_url

USER_AGENT = "llm-hub-collector/1 (+https://github.com/yunbaozhou/llm-hub)"
PARSER_VERSION = "official-page-lines-v1"
MAX_REDIRECTS = 4
ALLOWED_TYPES = ("text/html", "application/xhtml", "text/markdown", "text/plain", "text/x-markdown")
_SKIPPED = {"script", "style", "noscript", "svg", "template", "head"}
_BLOCKS = {
    "p", "div", "section", "article", "li", "ul", "ol", "br", "hr", "pre", "blockquote",
    "h1", "h2", "h3", "h4", "h5", "h6", "dt", "dd", "table", "header", "footer", "main",
}  # fmt: skip
_SPACE = re.compile(r"[ \t\r\f\v\u00a0]+")
_MD_SEPARATOR = re.compile(r"^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?$")

Validator = Callable[[str, list[str]], str]


class PageUnavailable(Exception):
    """The page could not be read. ``reason`` is a short machine-readable word."""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(detail)
        self.reason = reason
        self.detail = detail


@dataclass(frozen=True)
class Line:
    """One line of page text. A table row also carries its cells and column headers."""

    text: str
    cells: tuple[str, ...] = ()
    headers: tuple[str, ...] = ()


@dataclass(frozen=True)
class FetchedPage:
    url: str
    final_url: str
    status_code: int
    content_type: str
    body: bytes
    elapsed_ms: int
    redirects: tuple[str, ...] = ()


@dataclass
class PageFetcher:
    """Downloads pages politely: registered hosts only, robots.txt honoured, one host at a pace."""

    client: httpx.Client
    validator: Validator = validate_official_url
    max_bytes: int = 5_000_000
    pause_seconds: float = 1.0
    respect_robots: bool = True
    sleep: Callable[[float], None] = time.sleep
    _robots: dict[str, RobotFileParser | None] = field(default_factory=dict)
    _last_request: dict[str, float] = field(default_factory=dict)
    _unreachable: set[str] = field(default_factory=set)

    def fetch(self, url: str, allowed_domains: list[str]) -> FetchedPage:
        started = time.monotonic()
        current = url
        hops: list[str] = []
        for _ in range(MAX_REDIRECTS + 1):
            host = urlsplit(current).netloc
            if host in self._unreachable:
                # One timeout per host is enough for a run.
                raise PageUnavailable("network", f"{host} could not be reached earlier in this run")
            try:
                self._check(current, allowed_domains)
                response = self._get(current)
            except PageUnavailable as error:
                if error.reason == "network":
                    self._unreachable.add(host)
                raise
            except httpx.TransportError as error:
                self._unreachable.add(host)
                raise PageUnavailable(
                    "network", f"{current}: {type(error).__name__}: {error}"
                ) from error
            if response.status_code in {301, 302, 303, 307, 308}:
                target = response.headers.get("location")
                if not target:
                    raise PageUnavailable("redirect", f"{current} redirected without a location")
                current = urljoin(current, target)
                hops.append(current)
                continue
            return self._page(url, current, response, hops, started)
        raise PageUnavailable("redirect", f"{url} redirected more than {MAX_REDIRECTS} times")

    def _check(self, url: str, allowed_domains: list[str]) -> None:
        try:
            self.validator(url, allowed_domains)
        except UnsafeSourceUrl as error:
            raise PageUnavailable("not_registered", f"{url}: {error}") from error
        except OSError as error:
            raise PageUnavailable("network", f"{url}: {error}") from error
        if self.respect_robots and not self._robots_allow(url):
            raise PageUnavailable("robots", f"{url} is disallowed by the site's robots.txt")

    def _robots_allow(self, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            rules: RobotFileParser | None = None
            try:
                response = self._get(f"{origin}/robots.txt")
                if response.status_code == 200 and len(response.content) <= 500_000:
                    rules = RobotFileParser()
                    rules.parse(response.text.splitlines())
            except httpx.TransportError:
                # The host itself cannot be reached; the caller reports that once.
                raise
            except httpx.HTTPError:
                rules = None
            # No readable robots.txt means the site states no restriction.
            self._robots[origin] = rules
        rules = self._robots[origin]
        return rules is None or rules.can_fetch(USER_AGENT, url)

    def _get(self, url: str) -> httpx.Response:
        host = urlsplit(url).netloc
        waited = time.monotonic() - self._last_request.get(host, 0.0)
        if host in self._last_request and waited < self.pause_seconds:
            self.sleep(self.pause_seconds - waited)
        try:
            return self.client.get(
                url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "text/markdown, text/html;q=0.9, text/plain;q=0.8",
                },
                follow_redirects=False,
            )
        finally:
            self._last_request[host] = time.monotonic()

    def _page(
        self, url: str, final_url: str, response: httpx.Response, hops: list[str], started: float
    ) -> FetchedPage:
        if response.status_code != 200:
            raise PageUnavailable("http_status", f"{final_url} answered {response.status_code}")
        content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
        if not any(content_type.startswith(item) for item in ALLOWED_TYPES):
            raise PageUnavailable("content_type", f"{final_url} is {content_type or 'untyped'}")
        if len(response.content) > self.max_bytes:
            raise PageUnavailable("too_large", f"{final_url} exceeds {self.max_bytes} bytes")
        return FetchedPage(
            url=url,
            final_url=final_url,
            status_code=response.status_code,
            content_type=content_type,
            body=response.content,
            elapsed_ms=int((time.monotonic() - started) * 1000),
            redirects=tuple(hops),
        )


def decode(body: bytes) -> str:
    for encoding in ("utf-8", "gb18030"):
        try:
            return body.decode(encoding)
        except UnicodeDecodeError:
            continue
    return body.decode("utf-8", errors="replace")


def to_lines(body: bytes | str, content_type: str = "text/html") -> list[Line]:
    """Page text as lines. HTML is stripped of markup; Markdown tables keep their cells."""
    text = decode(body) if isinstance(body, bytes) else body
    looks_like_html = "html" in content_type or text.lstrip()[:200].lower().startswith(
        ("<!doctype", "<html")
    )
    return _html_lines(text) if looks_like_html else _markdown_lines(text)


def _clean(text: str) -> str:
    return _SPACE.sub(" ", text).strip()


def _markdown_lines(text: str) -> list[Line]:
    lines: list[Line] = []
    headers: tuple[str, ...] = ()
    raw = text.splitlines()
    for index, original in enumerate(raw):
        line = _clean(original)
        if not line:
            headers = ()
            continue
        if _MD_SEPARATOR.match(line):
            continue
        if line.startswith("|") or (line.count("|") >= 2 and headers):
            cells = tuple(
                _clean(cell.replace("`", "").replace("**", ""))
                for cell in line.strip("|").split("|")
            )
            following = _clean(raw[index + 1]) if index + 1 < len(raw) else ""
            if _MD_SEPARATOR.match(following):
                headers = cells
                lines.append(Line(" | ".join(cells), cells, ()))
            else:
                lines.append(Line(" | ".join(cells), cells, headers))
            continue
        headers = ()
        lines.append(Line(line))
    return lines


@dataclass
class _Table:
    headers: tuple[str, ...] = ()
    row: list[str] | None = None
    cell: list[str] | None = None
    in_head: bool = False
    header_cells: int = 0


class _HtmlLines(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[Line] = []
        self._skip = 0
        self._text: list[str] = []
        self._tables: list[_Table] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIPPED:
            self._skip += 1
            return
        if self._skip:
            return
        table = self._tables[-1] if self._tables else None
        if tag == "table":
            self._flush()
            self._tables.append(_Table())
        elif tag == "thead" and table:
            table.in_head = True
        elif tag == "tr" and table:
            table.row = []
            table.header_cells = 0
        elif tag in {"td", "th"} and table and table.row is not None:
            table.cell = []
            if tag == "th":
                table.header_cells += 1
        elif tag == "br" and table and table.cell is not None:
            table.cell.append(" ")
        elif tag in _BLOCKS and not (table and table.row is not None):
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIPPED:
            self._skip = max(0, self._skip - 1)
            return
        if self._skip:
            return
        table = self._tables[-1] if self._tables else None
        if tag in {"td", "th"} and table and table.cell is not None and table.row is not None:
            table.row.append(_clean("".join(table.cell)))
            table.cell = None
        elif tag == "tr" and table and table.row is not None:
            cells = tuple(table.row)
            # A header row sits in <thead> or consists of <th> cells only.
            is_header = table.in_head or (bool(cells) and table.header_cells == len(cells))
            table.row = None
            if not any(cells):
                return
            if is_header and not table.headers:
                table.headers = cells
                self.lines.append(Line(" | ".join(cells), cells, ()))
            else:
                self.lines.append(Line(" | ".join(cells), cells, table.headers))
        elif tag == "thead" and table:
            table.in_head = False
        elif tag == "table" and table:
            self._tables.pop()
        elif tag in _BLOCKS and not (table and table.row is not None):
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        table = self._tables[-1] if self._tables else None
        if table and table.cell is not None:
            table.cell.append(data)
        elif not (table and table.row is not None):
            self._text.append(data)

    def _flush(self) -> None:
        text = _clean("".join(self._text))
        self._text = []
        if text:
            self.lines.append(Line(text))

    def close(self) -> None:
        super().close()
        self._flush()


def _html_lines(text: str) -> list[Line]:
    parser = _HtmlLines()
    parser.feed(text)
    parser.close()
    return parser.lines


__all__ = [
    "PARSER_VERSION",
    "USER_AGENT",
    "FetchedPage",
    "Line",
    "PageFetcher",
    "PageUnavailable",
    "to_lines",
]
