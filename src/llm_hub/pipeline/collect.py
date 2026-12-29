"""Collect evidence from official pages and check the catalog's recorded facts against it.

``llm-hub collect`` reads the official pages registered in the data files
(``data/flagships/*.json`` and ``data/lifecycle/*.json``), keeps a snapshot of
each, and reports, for every curated model:

* whether each recorded price, context window and output limit can be seen on
  an official page (``confirmed``), is contradicted by the numbers printed next
  to the model there (``mismatch``), or was not found (``unseen``);
* model ids printed on those pages that the catalog does not hold;
* deprecation wording next to a model that has no notice on record;
* which pages changed since the last run, and the lines that changed.

The collector never edits a data file and never infers a fact from prose. It
gathers what the pages say, with the address and the line, so that whoever
maintains the catalog (a person or an agent) reads less and guesses nothing.
See ``docs/data-collection.md``.
"""

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from llm_hub.catalog.flagships import DATA_DIRECTORY as FLAGSHIP_DIRECTORY
from llm_hub.catalog.lifecycle import DATA_DIRECTORY as LIFECYCLE_DIRECTORY
from llm_hub.config import get_settings
from llm_hub.connectors.pages import (
    PARSER_VERSION,
    Line,
    PageFetcher,
    PageUnavailable,
    to_lines,
)
from llm_hub.pipeline.release_watch import normalize
from llm_hub.pipeline.snapshot import FileSnapshotStore

CONFIRMED = "confirmed"
MISMATCH = "mismatch"
UNSEEN = "unseen"
# How a value was found, strongest first: under the matching column of the model's table
# row; anywhere on a line naming only that model; on the model's own documentation page.
BASES = ("column", "line", "page")
SECTION_LIMIT = 15
_CURRENCIES = {
    "$": "USD", "usd": "USD", "美元": "USD", "us$": "USD",
    "¥": "CNY", "￥": "CNY", "元": "CNY", "cny": "CNY", "rmb": "CNY",
    "€": "EUR", "eur": "EUR",
}  # fmt: skip
_NUMBER = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_MONEY = re.compile(
    rf"(?P<lead>US\$|[$¥￥€])\s*(?P<a>{_NUMBER})"
    rf"|(?P<b>{_NUMBER})\s*(?P<trail>元|美元|USD|CNY|RMB|EUR)",
    re.IGNORECASE,
)
_SCALED = re.compile(
    rf"(?<![\w.])(?P<value>{_NUMBER})\s*(?P<unit>百万|万|million|k|m)(?![a-z])", re.IGNORECASE
)
_PLAIN = re.compile(rf"(?<![\w.,])(?P<value>{_NUMBER})(?![\w]|[.,]\d)")
_SCALES: dict[str, tuple[int, ...]] = {
    "k": (1_000, 1_024),
    "m": (1_000_000, 1_048_576),
    "million": (1_000_000, 1_048_576),
    "百万": (1_000_000, 1_048_576),
    "万": (10_000,),
}
_COLUMNS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    # field -> (words a matching header contains, words that rule a header out)
    "input": (("input", "输入", "prompt"), ("cach", "缓存", "write", "写入")),
    "cached_input": (("cach", "缓存"), ("write", "写入", "storage", "存储")),
    "output": (("output", "输出", "completion"), ("max", "最大", "limit")),
    "context_window": (
        ("context", "上下文"),
        ("input", "output", "输入", "输出", "price", "价格", "write", "写入"),
    ),
    "max_output_tokens": (("max output", "output limit", "最大输出", "max tokens"), ()),
}
_LIFECYCLE_WORDS = re.compile(
    r"deprecat|retire|sunset|shut\s?down|discontinu|end[- ]of[- ]life|no longer available"
    r"|下线|弃用|废弃|停止服务|停用|退役",
    re.IGNORECASE,
)
_ANY_ID = re.compile(
    r"(?<![A-Za-z0-9_.-])[A-Za-z][A-Za-z0-9]*(?:[-.][A-Za-z0-9]+)+(?![A-Za-z0-9_-])"
)
_ID_TOKEN = re.compile(r"(?<![a-z0-9_./-])[a-z][a-z0-9]*(?:[-.][a-z0-9]+)+(?![a-z0-9_/-])")


@dataclass(frozen=True)
class Fact:
    """One recorded value that an official page can confirm."""

    field: str  # "price.standard.input", "context_window", "notice.retirement_at"
    kind: str  # "input", "cached_input", "output", "context_window", "max_output_tokens", "date"
    value: float = 0.0
    currency: str | None = None
    day: date | None = None

    @property
    def is_price(self) -> bool:
        return self.currency is not None

    @property
    def recorded(self) -> float | int | str:
        if self.day:
            return self.day.isoformat()
        return self.value if self.is_price else int(self.value)


@dataclass(frozen=True)
class ModelFacts:
    id: str
    name: str
    aliases: tuple[str, ...]
    status: str
    doc_url: str | None
    facts: tuple[Fact, ...]
    notice_recorded: bool


@dataclass(frozen=True)
class Target:
    key: str
    name: str
    url: str
    # The one model this page documents, when it is registered as that model's own page.
    own_model: str | None = None


@dataclass
class ProviderPlan:
    slug: str
    name: str
    verified_at: str
    domains: list[str]
    targets: list[Target]
    models: list[ModelFacts]


@dataclass
class Finding:
    status: str = UNSEEN
    basis: str | None = None
    url: str | None = None
    quote: str | None = None


@dataclass
class PageResult:
    key: str
    name: str
    url: str
    status: str = "ok"
    reason: str | None = None
    detail: str | None = None
    final_url: str | None = None
    change: str | None = None  # "first_seen", "changed" or "unchanged"
    text_hash: str | None = None
    lines: int = 0
    models_mentioned: int = 0
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)


@dataclass
class ProviderReport:
    slug: str
    name: str
    verified_at: str
    pages: list[PageResult] = field(default_factory=list)
    models: list[dict[str, Any]] = field(default_factory=list)
    unknown_ids: list[dict[str, str]] = field(default_factory=list)
    lifecycle_signals: list[dict[str, Any]] = field(default_factory=list)

    def count(self, status: str) -> int:
        return sum(
            1 for model in self.models for fact in model["facts"] if fact["status"] == status
        )

    @property
    def pages_read(self) -> int:
        return sum(1 for page in self.pages if page.status == "ok")

    @property
    def fully_confirmed(self) -> bool:
        """Every recorded number of every current model was seen on a page read in this run."""
        facts = [
            fact
            for model in self.models
            if model["status"] not in {"retired"}
            for fact in model["facts"]
        ]
        return bool(facts) and all(fact["status"] == CONFIRMED for fact in facts)


@dataclass
class CollectReport:
    generated_at: datetime
    providers: list[ProviderReport] = field(default_factory=list)

    @property
    def has_findings(self) -> bool:
        """Something on an official page disagrees with the record. Unknown ids are leads only."""
        return any(
            provider.count(MISMATCH)
            or any(not signal["recorded"] for signal in provider.lifecycle_signals)
            for provider in self.providers
        )

    def summary(self) -> dict[str, Any]:
        pages = [page for provider in self.providers for page in provider.pages]
        return {
            "providers": len(self.providers),
            "pages": {
                "read": sum(1 for page in pages if page.status == "ok"),
                "failed": sum(1 for page in pages if page.status != "ok"),
                "changed": sum(1 for page in pages if page.change == "changed"),
            },
            "facts": {
                status: sum(provider.count(status) for provider in self.providers)
                for status in (CONFIRMED, MISMATCH, UNSEEN)
            },
            "unknown_ids": sum(len(provider.unknown_ids) for provider in self.providers),
            "lifecycle_signals": sum(
                1
                for provider in self.providers
                for signal in provider.lifecycle_signals
                if not signal["recorded"]
            ),
        }

    def as_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at.isoformat(),
            "parser_version": PARSER_VERSION,
            "has_findings": self.has_findings,
            "summary": self.summary(),
            "providers": [
                {
                    "provider": provider.slug,
                    "name": provider.name,
                    "verified_at": provider.verified_at,
                    "fully_confirmed": provider.fully_confirmed,
                    "pages": [page.__dict__ for page in provider.pages],
                    "models": provider.models,
                    "unknown_ids": provider.unknown_ids,
                    "lifecycle_signals": provider.lifecycle_signals,
                }
                for provider in self.providers
            ],
        }

    def as_markdown(self, limit: int = SECTION_LIMIT) -> str:
        return _markdown(self, limit)


# --- what to read -------------------------------------------------------------------------


def load_plans(
    flagship_directory: Path = FLAGSHIP_DIRECTORY,
    lifecycle_directory: Path = LIFECYCLE_DIRECTORY,
    providers: Iterable[str] | None = None,
) -> list[ProviderPlan]:
    """One plan per curated provider: its official pages and the facts on record."""
    wanted = set(providers or ())
    notices: dict[str, dict[str, Any]] = {}
    for path in sorted(lifecycle_directory.glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        notices[document["provider"]] = document
    plans = []
    for path in sorted(flagship_directory.glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        slug = document["provider"]["slug"]
        if wanted and slug not in wanted:
            continue
        plans.append(build_plan(document, notices.get(slug)))
    missing = wanted - {plan.slug for plan in plans}
    if missing:
        raise ValueError(f"no data file for provider(s): {', '.join(sorted(missing))}")
    return plans


def build_plan(document: dict[str, Any], lifecycle: dict[str, Any] | None = None) -> ProviderPlan:
    provider = document["provider"]
    defaults = document.get("defaults", {})
    notices = {notice["model"]: notice for notice in (lifecycle or {}).get("notices", [])}
    models = [
        _model_facts({**defaults, **model}, notices.get(model["id"]))
        for model in document["models"]
    ]
    curated = {model.id for model in models}
    # Older records that only a lifecycle notice speaks about are checked too.
    models += [
        _model_facts({"id": model_id, "name": model_id, "status": notice["status"]}, notice)
        for model_id, notice in notices.items()
        if model_id not in curated
    ]
    targets: dict[str, Target] = {}
    for key, source in document.get("sources", {}).items():
        if source.get("kind") != "independent":
            targets.setdefault(source["url"], Target(key, source["name"], source["url"]))
    for label, entry in (("lifecycle", "source"), ("lifecycle_price", "price_source")):
        source = (lifecycle or {}).get(entry)
        if source:
            targets.setdefault(source["url"], Target(label, source["name"], source["url"]))
    owners: dict[str, list[str]] = {}
    for model in models:
        if model.doc_url:
            owners.setdefault(model.doc_url, []).append(model.id)
    for url, ids in owners.items():
        own = ids[0] if len(ids) == 1 else None
        known = targets.get(url)
        targets[url] = Target(
            known.key if known else f"doc:{ids[0]}",
            known.name if known else f"{ids[0]} documentation",
            url,
            own_model=own,
        )
    hosts = {urlsplit(target.url).hostname or "" for target in targets.values()}
    hosts.add(urlsplit(provider.get("website", "")).hostname or "")
    return ProviderPlan(
        slug=provider["slug"],
        name=provider["name"],
        verified_at=document["verified_at"],
        domains=sorted(host for host in hosts if host),
        targets=list(targets.values()),
        models=models,
    )


def _model_facts(item: dict[str, Any], notice: dict[str, Any] | None) -> ModelFacts:
    facts: list[Fact] = []
    pricing = item.get("pricing") or {}
    tiers = list(pricing.get("tiers", []))
    currency = pricing.get("currency", "USD")
    if not tiers and notice and notice.get("price"):
        # A notice carries a price only where the curated profile has none.
        tiers, currency = [{"name": "notice", **notice["price"]}], notice["price"]["currency"]
    for tier in tiers:
        for kind in ("input", "cached_input", "output"):
            if isinstance(tier.get(kind), int | float):
                facts.append(
                    Fact(
                        f"price.{tier.get('name', 'standard')}.{kind}",
                        kind,
                        float(tier[kind]),
                        currency,
                    )
                )
    for kind in ("context_window", "max_output_tokens"):
        if isinstance(item.get(kind), int):
            facts.append(Fact(kind, kind, float(item[kind])))
    for kind in ("deprecated_at", "retirement_at"):
        recorded = (notice or {}).get(kind) or item.get(kind)
        if recorded:
            facts.append(Fact(f"notice.{kind}", "date", day=date.fromisoformat(recorded[:10])))
    noticed = notice is not None
    aliases = tuple(
        extra["api_model_id"]
        for extra in item.get("offerings_extra", [])
        if "api_model_id" in extra
    )
    return ModelFacts(
        id=item["id"],
        name=item["name"],
        aliases=aliases,
        status=item.get("status", "active"),
        doc_url=item.get("doc_url"),
        facts=tuple(facts),
        notice_recorded=noticed
        or bool(item.get("deprecated_at") or item.get("retirement_at"))
        or item.get("status") in {"deprecated", "retired"},
    )


# --- reading numbers ----------------------------------------------------------------------


def _number(text: str) -> float:
    return float(text.replace(",", ""))


def money_values(text: str) -> list[tuple[float, str | None]]:
    """Amounts printed in ``text`` with their currency; bare numbers when none is marked."""
    marked: list[tuple[float, str | None]] = []
    for match in _MONEY.finditer(text):
        symbol = (match.group("lead") or match.group("trail")).lower()
        marked.append((_number(match.group("a") or match.group("b")), _CURRENCIES.get(symbol)))
    if marked:
        return marked
    return [(_number(match.group("value")), None) for match in _PLAIN.finditer(text)]


def token_values(text: str) -> set[float]:
    """Token counts printed in ``text``: "1,048,576", "128K" (as 128,000 and 131,072), "100 万"."""
    values: set[float] = set()
    for match in _SCALED.finditer(text):
        for scale in _SCALES[match.group("unit").lower()]:
            values.add(round(_number(match.group("value")) * scale))
    for match in _PLAIN.finditer(text):
        value = _number(match.group("value"))
        if value >= 1_000:
            values.add(value)
    return values


_MONTHS = (
    "january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december",
)  # fmt: skip


def date_spellings(day: date) -> list[str]:
    """The ways documentation prints a date, lower-cased."""
    month = _MONTHS[day.month - 1]
    return [
        day.isoformat(),
        f"{day.year}/{day.month:02d}/{day.day:02d}",
        f"{day.year}.{day.month:02d}.{day.day:02d}",
        f"{month} {day.day}, {day.year}",
        f"{month[:3]} {day.day}, {day.year}",
        f"{month} {day.day:02d}, {day.year}",
        f"{month[:3]} {day.day:02d}, {day.year}",
        f"{day.day} {month} {day.year}",
        f"{day.day} {month[:3]} {day.year}",
        f"{day.year}年{day.month}月{day.day}日",
        f"{day.year} 年 {day.month} 月 {day.day} 日",
    ]


def _strip_ids(text: str) -> str:
    """Remove id-shaped tokens so that the digits in "gpt-5.5" are not read as a number."""
    return _ANY_ID.sub(" ", text)


def _carries(fact: Fact, text: str) -> bool | None:
    """True if ``text`` prints the fact's value, False if it prints other values, None if none."""
    if fact.day:
        lowered = text.lower()
        return True if any(spelling in lowered for spelling in date_spellings(fact.day)) else None
    text = _strip_ids(text)
    if fact.is_price:
        amounts = money_values(text)
        if not amounts:
            return None
        return any(
            abs(amount - fact.value) < 1e-9 and currency in {None, fact.currency}
            for amount, currency in amounts
        )
    counts = token_values(text)
    if not counts:
        return None
    return fact.value in counts


def _column_cells(fact: Fact, line: Line) -> list[str] | None:
    """The row's cells under headers that name this fact; None when no header does."""
    if fact.kind not in _COLUMNS or not line.headers or len(line.headers) != len(line.cells):
        return None
    wanted, excluded = _COLUMNS[fact.kind]
    cells = [
        cell
        for header, cell in zip(line.headers, line.cells, strict=True)
        if any(word in header.lower() for word in wanted)
        and not any(word in header.lower() for word in excluded)
    ]
    return cells or None


# --- finding models on a page -------------------------------------------------------------


@dataclass(frozen=True)
class _Mention:
    model: str
    by: str  # "id" or "name"
    line: Line


class _Matcher:
    def __init__(self, models: list[ModelFacts]) -> None:
        self.patterns: list[tuple[re.Pattern[str], str, str]] = []
        for model in models:
            for identifier in (model.id, *model.aliases):
                self.patterns.append((self._pattern(identifier, False), model.id, "id"))
            self.patterns.append((self._pattern(model.name, True), model.id, "name"))

    @staticmethod
    def _pattern(text: str, loose: bool) -> re.Pattern[str]:
        return re.compile(
            rf"(?<![A-Za-z0-9_.-]){re.escape(text)}(?![A-Za-z0-9_-])(?!\.\d)",
            re.IGNORECASE if loose else 0,
        )

    def mentions(self, line: Line) -> list[_Mention]:
        spans: list[tuple[int, int, str, str]] = []
        for pattern, model, by in self.patterns:
            for match in pattern.finditer(line.text):
                spans.append((match.start(), match.end(), model, by))
        # "GPT-5.5" inside "GPT-5.5 Pro" is the longer model, not both.
        kept = [
            span
            for span in spans
            if not any(
                other[0] <= span[0]
                and span[1] <= other[1]
                and (other[1] - other[0]) > (span[1] - span[0])
                for other in spans
            )
        ]
        best: dict[str, str] = {}
        for _, _, model, by in kept:
            if by == "id" or model not in best:
                best[model] = by
        return [_Mention(model, by, line) for model, by in best.items()]

    def subject(self, line: Line, mentions: list[_Mention] | None = None) -> _Mention | None:
        """The one model a line is about, if that is clear.

        A table row is about the model named in its first cell (other cells may name a
        replacement or a comparison); any other line must name exactly one model.
        """
        if line.cells:
            first = self.mentions(Line(line.cells[0]))
            if len(first) == 1:
                return _Mention(first[0].model, first[0].by, line)
            if first:
                return None
        found = self.mentions(line) if mentions is None else mentions
        return found[0] if len(found) == 1 else None


def unknown_ids(lines: list[Line], models: list[ModelFacts]) -> dict[str, str]:
    """Id-shaped tokens that start like this provider's ids and are not in the catalog."""
    known = {normalize(name) for model in models for name in (model.id, *model.aliases)}
    prefixes = set()
    for model in models:
        for identifier in (model.id, *model.aliases):
            match = re.match(r"[a-z]{3,}", identifier)
            if match and "/" not in identifier:
                prefixes.add(match.group(0))
    found: dict[str, str] = {}
    for line in lines:
        for match in _ID_TOKEN.finditer(line.text):
            token = match.group(0).rstrip(".-")
            head = re.match(r"[a-z]+", token)
            if not head or head.group(0) not in prefixes or not any(c.isdigit() for c in token):
                continue
            if normalize(token) in known or token in found:
                continue
            found[token] = line.text
    return found


# --- checking one provider ----------------------------------------------------------------


def check_page(
    target: Target, lines: list[Line], models: list[ModelFacts]
) -> tuple[dict[tuple[str, str], Finding], int]:
    """Findings for every (model, fact) this page speaks to, and how many models it names."""
    matcher = _Matcher(models)
    by_id = {model.id: model for model in models}
    single: dict[str, list[_Mention]] = {}
    named: set[str] = set()
    for line in lines:
        mentions = matcher.mentions(line)
        named.update(mention.model for mention in mentions)
        subject = matcher.subject(line, mentions)
        if subject:
            single.setdefault(subject.model, []).append(subject)
    findings: dict[tuple[str, str], Finding] = {}
    for model_id, mentions in single.items():
        # A page that prints the id anywhere is judged by its id lines, not by the looser name.
        if any(mention.by == "id" for mention in mentions):
            mentions = [mention for mention in mentions if mention.by == "id"]
        facts = by_id[model_id].facts
        for fact in facts:
            # The same kind of price in the model's other tiers: a row that prints one of
            # those is about that tier and does not count against this one.
            siblings = [other for other in facts if other.kind == fact.kind and other != fact]
            finding = _judge(fact, siblings, [mention.line for mention in mentions], target.url)
            if finding:
                findings[(model_id, fact.field)] = finding
    if target.own_model and target.own_model in by_id:
        for fact in by_id[target.own_model].facts:
            key = (target.own_model, fact.field)
            if findings.get(key, Finding()).status == CONFIRMED or fact.kind not in _COLUMNS:
                continue
            wanted, excluded = _COLUMNS[fact.kind]
            for line in lines:
                lowered = line.text.lower()
                if not any(word in lowered for word in wanted):
                    continue
                if fact.is_price and not any(c for _, c in money_values(line.text)):
                    continue
                if _carries(fact, _without(lowered, excluded, wanted)):
                    findings[key] = Finding(CONFIRMED, "page", target.url, _quote(line.text))
                    break
    return findings, len(named)


def _without(text: str, excluded: tuple[str, ...], wanted: tuple[str, ...]) -> str:
    """Drop the clauses of a prose line that speak about another field (for example cache)."""
    clauses = re.split(r"[;，；、。·•]|,\s", text)
    kept = [
        clause
        for clause in clauses
        if any(word in clause for word in wanted) and not any(word in clause for word in excluded)
    ]
    return " ".join(kept)


def _judge(fact: Fact, siblings: list[Fact], lines: list[Line], url: str) -> Finding | None:
    contradicted: Finding | None = None
    for line in lines:
        aligned = bool(line.headers) and len(line.headers) == len(line.cells)
        cells = _column_cells(fact, line)
        if cells is not None:
            verdicts = [_carries(fact, cell) for cell in cells]
            if any(verdicts):
                return Finding(CONFIRMED, "column", url, _quote(line.text))
            other_tier = any(_carries(other, cell) for other in siblings for cell in cells)
            if any(verdict is False for verdict in verdicts) and not other_tier:
                contradicted = contradicted or Finding(MISMATCH, "column", url, _quote(line.text))
            continue
        if aligned and fact.kind in _COLUMNS:
            # A table whose headers do not name this fact says nothing about it.
            continue
        verdict = _carries(fact, line.text)
        if verdict:
            return Finding(CONFIRMED, "line", url, _quote(line.text))
        # Without headers only a row of marked prices is firm enough to count against a record.
        if (
            verdict is False
            and line.cells
            and fact.is_price
            and any(currency for _, currency in money_values(_strip_ids(line.text)))
            and not any(_carries(other, line.text) for other in siblings)
        ):
            contradicted = contradicted or Finding(MISMATCH, "line", url, _quote(line.text))
    return contradicted


def _quote(text: str, limit: int = 240) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _better(current: Finding | None, new: Finding) -> bool:
    if current is None or current.status == UNSEEN:
        return True
    if new.status == CONFIRMED:
        return current.status != CONFIRMED or BASES.index(new.basis or "page") < BASES.index(
            current.basis or "page"
        )
    return False


# --- running ------------------------------------------------------------------------------


class PageState:
    """Remembers the text of each page between runs, to say what changed."""

    def __init__(self, path: Path, store: FileSnapshotStore) -> None:
        self.path = path
        self.store = store
        try:
            self.known: dict[str, dict[str, str]] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.known = {}

    def record(self, result: PageResult, text: str, moment: datetime) -> None:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        result.text_hash = digest
        previous = self.known.get(result.url)
        if previous is None:
            result.change = "first_seen"
        elif previous["text_hash"] == digest:
            result.change = "unchanged"
        else:
            result.change = "changed"
            try:
                before = self.store.get(previous["text_hash"]).decode("utf-8").splitlines()
            except OSError:
                before = []
            after = text.splitlines()
            if before:
                old, new = set(before), set(after)
                result.added = [_quote(line) for line in after if line not in old][:SECTION_LIMIT]
                result.removed = [_quote(line) for line in before if line not in new][
                    :SECTION_LIMIT
                ]
        self.store.put(text.encode("utf-8"))
        self.known[result.url] = {"text_hash": digest, "read_at": moment.isoformat()}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.known, indent=1, sort_keys=True), encoding="utf-8")


def collect(
    plans: list[ProviderPlan],
    fetcher: PageFetcher | None = None,
    *,
    supplied: dict[str, bytes] | None = None,
    state: PageState | None = None,
    now: datetime | None = None,
) -> CollectReport:
    """Read every planned page (or only the ``supplied`` ones) and check the recorded facts.

    A page that cannot be read is reported and changes nothing else: its facts stay
    ``unseen``, which is not evidence against them.
    """
    now = now or datetime.now(UTC)
    report = CollectReport(generated_at=now)
    for plan in plans:
        targets = plan.targets
        if supplied is not None:
            registered = {target.url: target for target in plan.targets}
            targets = [
                registered.get(url, Target("supplied", "supplied page", url))
                for url in supplied
                if _registered(url, plan.domains)
            ]
            if not targets:
                continue
        report.providers.append(_collect_provider(plan, targets, fetcher, supplied, state, now))
    if state:
        state.save()
    return report


def _registered(url: str, domains: list[str]) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return any(host == domain or host.endswith(f".{domain}") for domain in domains)


def _collect_provider(
    plan: ProviderPlan,
    targets: list[Target],
    fetcher: PageFetcher | None,
    supplied: dict[str, bytes] | None,
    state: PageState | None,
    now: datetime,
) -> ProviderReport:
    result = ProviderReport(plan.slug, plan.name, plan.verified_at)
    findings: dict[tuple[str, str], Finding] = {}
    unknown: dict[str, dict[str, str]] = {}
    signals: dict[tuple[str, str], dict[str, Any]] = {}
    matcher = _Matcher(plan.models)
    by_id = {model.id: model for model in plan.models}
    for target in targets:
        page = PageResult(target.key, target.name, target.url)
        result.pages.append(page)
        try:
            if supplied is not None:
                body, content_type = supplied[target.url], _guess_type(supplied[target.url])
            elif fetcher is None:
                raise PageUnavailable("offline", "no fetcher was given")
            else:
                fetched = fetcher.fetch(target.url, plan.domains)
                body, content_type = fetched.body, fetched.content_type
                page.final_url = fetched.final_url
        except PageUnavailable as error:
            page.status, page.reason, page.detail = "failed", error.reason, error.detail[:300]
            continue
        except httpx.HTTPError as error:
            page.status, page.reason = "failed", "network"
            page.detail = f"{type(error).__name__}: {error}"[:300]
            continue
        lines = to_lines(body, content_type)
        page.lines = len(lines)
        if state:
            state.record(page, "\n".join(line.text for line in lines), now)
        found, page.models_mentioned = check_page(target, lines, plan.models)
        for key, finding in found.items():
            if _better(findings.get(key), finding):
                findings[key] = finding
        for token, quote in unknown_ids(lines, plan.models).items():
            unknown.setdefault(token, {"id": token, "url": target.url, "quote": _quote(quote)})
        for line in lines:
            if not _LIFECYCLE_WORDS.search(f"{line.text} {' '.join(line.headers)}"):
                continue
            subject = matcher.subject(line)
            if subject and subject.by == "id":
                model = by_id[subject.model]
                signals.setdefault(
                    (model.id, target.url),
                    {
                        "model": model.id,
                        "recorded": model.notice_recorded,
                        "url": target.url,
                        "quote": _quote(line.text),
                    },
                )
    for model in plan.models:
        facts = []
        for fact in model.facts:
            finding = findings.get((model.id, fact.field), Finding())
            facts.append(
                {
                    "field": fact.field,
                    "recorded": fact.recorded,
                    "currency": fact.currency,
                    "status": finding.status,
                    "basis": finding.basis,
                    "url": finding.url,
                    "quote": finding.quote,
                }
            )
        result.models.append(
            {"id": model.id, "name": model.name, "status": model.status, "facts": facts}
        )
    result.unknown_ids = sorted(unknown.values(), key=lambda item: item["id"])
    result.lifecycle_signals = sorted(
        signals.values(), key=lambda item: (item["recorded"], item["model"])
    )
    return result


def _guess_type(body: bytes) -> str:
    head = body[:300].lstrip().lower()
    return "text/html" if head.startswith((b"<!doctype", b"<html")) else "text/markdown"


def default_state() -> PageState:
    snapshots = get_settings().snapshot_directory
    return PageState(snapshots.parent / "collect" / "pages.json", FileSnapshotStore(snapshots))


def default_fetcher(client: httpx.Client) -> PageFetcher:
    return PageFetcher(client=client, max_bytes=get_settings().max_fetch_bytes)


# --- report text --------------------------------------------------------------------------


def _capped(rows: list[str], limit: int) -> list[str]:
    if len(rows) <= limit:
        return rows
    return rows[:limit] + [f"… and {len(rows) - limit} more (see the JSON report)."]


def _cell(text: str | None) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ")


def _markdown(report: CollectReport, limit: int) -> str:
    summary = report.summary()
    lines = [
        f"Official pages read {report.generated_at:%Y-%m-%d %H:%M} UTC: "
        f"{summary['pages']['read']} read, {summary['pages']['failed']} not read, "
        f"{summary['pages']['changed']} changed since the last run. "
        f"Recorded numbers: {summary['facts'][CONFIRMED]} confirmed, "
        f"{summary['facts'][MISMATCH]} contradicted, {summary['facts'][UNSEEN]} not seen.",
        "",
        "The collector quotes pages; it does not decide. Read the quoted line and the page "
        "before changing a data file.",
        "",
        "| Provider | Pages read | Confirmed | Contradicted | Not seen | Every number confirmed |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for provider in report.providers:
        lines.append(
            f"| {provider.slug} | {provider.pages_read}/{len(provider.pages)} "
            f"| {provider.count(CONFIRMED)} | {provider.count(MISMATCH)} "
            f"| {provider.count(UNSEEN)} | {'yes' if provider.fully_confirmed else 'no'} |"
        )
    lines.append("")

    rows = [
        f"| {provider.slug} | `{model['id']}` | {fact['field']} | "
        f"{fact['recorded']}{' ' + fact['currency'] if fact['currency'] else ''} "
        f"| {_cell(fact['quote'])} | {fact['url']} |"
        for provider in report.providers
        for model in provider.models
        for fact in model["facts"]
        if fact["status"] == MISMATCH
    ]
    lines += ["## Recorded numbers the official page contradicts", ""]
    if rows:
        lines += [
            "The model's own table row prints other numbers. Either the record is out of date "
            "or the row is about something else (another tier, region or mode).",
            "",
            "| Provider | Model | Field | On record | Line on the page | Page |",
            "| --- | --- | --- | --- | --- | --- |",
            *_capped(rows, limit),
        ]
    else:
        lines.append("None.")
    lines.append("")

    rows = [
        f"| {provider.slug} | `{signal['model']}` | {_cell(signal['quote'])} | {signal['url']} |"
        for provider in report.providers
        for signal in provider.lifecycle_signals
        if not signal["recorded"]
    ]
    lines += ["## Deprecation wording next to a model with no notice on record", ""]
    if rows:
        lines += [
            "| Provider | Model | Line on the page | Page |",
            "| --- | --- | --- | --- |",
            *_capped(rows, limit),
        ]
    else:
        lines.append("None.")
    lines.append("")

    rows = [
        f"| {provider.slug} | `{item['id']}` | {_cell(item['quote'])} | {item['url']} |"
        for provider in report.providers
        for item in provider.unknown_ids
    ]
    lines += ["## Ids on official pages that the catalog does not hold", ""]
    if rows:
        lines += [
            "Leads only: many are other products (image, audio, embedding) or dated snapshots.",
            "",
            "| Provider | Id | Line on the page | Page |",
            "| --- | --- | --- | --- |",
            *_capped(rows, limit),
        ]
    else:
        lines.append("None.")
    lines.append("")

    changed = [
        (provider, page)
        for provider in report.providers
        for page in provider.pages
        if page.change == "changed"
    ]
    lines += ["## Pages that changed since the last run", ""]
    if changed:
        for provider, page in changed[:limit]:
            lines.append(f"- {provider.slug}: {page.url}")
            lines += [f"  - added: {_cell(text)}" for text in page.added[:5]]
            lines += [f"  - removed: {_cell(text)}" for text in page.removed[:5]]
        if len(changed) > limit:
            lines.append(f"- … and {len(changed) - limit} more (see the JSON report).")
    else:
        lines.append("None.")
    lines.append("")

    rows = [
        f"| {provider.slug} | {page.url} | {page.reason} | {_cell(page.detail)} |"
        for provider in report.providers
        for page in provider.pages
        if page.status != "ok"
    ]
    lines += ["## Pages not read", ""]
    if rows:
        lines += [
            "Read these another way (for example an agent's own fetch tool). A page that was "
            "not read says nothing about the record.",
            "",
            "| Provider | Page | Reason | Detail |",
            "| --- | --- | --- | --- |",
            *_capped(rows, limit),
        ]
    else:
        lines.append("None.")
    lines.append("")
    return "\n".join(lines)


__all__ = [
    "CONFIRMED",
    "MISMATCH",
    "UNSEEN",
    "CollectReport",
    "PageState",
    "ProviderPlan",
    "Target",
    "build_plan",
    "check_page",
    "collect",
    "default_fetcher",
    "default_state",
    "load_plans",
    "money_values",
    "token_values",
    "unknown_ids",
]
