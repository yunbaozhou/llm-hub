"""Change history without a database: diff the published catalog against the new one.

Every build of the static site compares the catalog document it is about to publish
with the one that is already public. The differences that matter for a decision (a
model appeared or disappeared, changed status, got a retirement date or a replacement,
changed price or context window) become events. Everything here is a pure function of
its arguments; fetching and writing files belong to the caller.
"""

import hashlib
import json
import math
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from itertools import groupby
from typing import Any
from urllib.parse import quote
from xml.etree import ElementTree

EVENT_TYPES = (
    "model_added",
    "model_removed",
    "status_changed",
    "retirement_set",
    "replacement_set",
    "price_changed",
    "context_changed",
)
# Above this share of models added or removed the previous document is not trusted:
# a changed schema or a truncated file would otherwise flood the history.
MAX_CHURN = 0.4
HISTORY_LIMIT = 500
ATOM_NAMESPACE = "http://www.w3.org/2005/Atom"
ATOM_TYPE = "application/atom+xml"
FEED_TITLE = "LLM Hub 变更"

TYPE_ZH = {
    "model_added": "新增",
    "model_removed": "移除",
    "status_changed": "状态",
    "retirement_set": "下线日期",
    "replacement_set": "官方替代",
    "price_changed": "价格",
    "context_changed": "上下文窗口",
}
TYPE_EN = {
    "model_added": "Added",
    "model_removed": "Removed",
    "status_changed": "Status",
    "retirement_set": "Retirement date",
    "replacement_set": "Official replacement",
    "price_changed": "Price",
    "context_changed": "Context window",
}
STATUS_ZH = {
    "announced": "已公布",
    "preview": "预览",
    "active": "可用",
    "legacy": "旧版",
    "deprecated": "已废弃",
    "retired": "已下线",
    "unknown": "待确认",
}
CURRENCY_SYMBOLS = {"USD": "$", "CNY": "¥", "EUR": "€"}
# The compared rates of the first price tier, with the words used in summaries.
PRICE_FIELDS = (
    ("input", "input", "输入"),
    ("output", "output", "输出"),
    ("cached", "cached input", "缓存输入"),
)
_MODEL_KEYS = ("id", "slug", "name", "provider", "provider_name")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_UNSAFE_SLUG = re.compile(r"[\s/\\?#]")
_NOT_XML = re.compile("[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def diff_catalogs(old: dict[str, Any], new: dict[str, Any]) -> list[dict[str, Any]]:
    """Events that turn the ``old`` catalog document into the ``new`` one, matched by slug.

    Scores, strengths, verification dates and texts are ignored on purpose. When more
    than 40% of the models seen in either document would be reported as added or
    removed, nothing is reported at all.
    """
    before, after = _models(old), _models(new)
    date = str(new.get("today") or "")[:10] if isinstance(new, dict) else ""
    if not after or not _DATE.fullmatch(date):
        return []
    added = [slug for slug in after if slug not in before]
    removed = [slug for slug in before if slug not in after]
    if len(added) + len(removed) > MAX_CHURN * len(before.keys() | after.keys()):
        return []

    events = [_event("model_added", after[slug], None, _state(after[slug]), date) for slug in added]
    events += [
        _event("model_removed", before[slug], _state(before[slug]), None, date) for slug in removed
    ]
    for slug, entry in after.items():
        if slug not in before:
            continue
        for kind, read in _WATCHED:
            was, now = read(before[slug]), read(entry)
            if was != now:
                events.append(_event(kind, entry, was, now, date))
    return events


# What a catalog document carries along as ``changes``: recent events only.
RECENT_DAYS = 120
RECENT_LIMIT = 300
_SNAPSHOT_KEYS = (*_MODEL_KEYS, "status", "retires", "replaced_by", "price", "context")


def recent(
    events: list[dict[str, Any]], today: str, days: int = RECENT_DAYS
) -> list[dict[str, Any]]:
    """The newest events, for a catalog document: at most ``RECENT_LIMIT`` of the last ``days``."""
    try:
        start = (datetime.fromisoformat(today[:10]) - timedelta(days=days)).date().isoformat()
    except ValueError:
        start = ""
    kept = [event for event in events if str(event.get("date", "")) >= start]
    kept.sort(key=lambda event: (event["date"], event["id"]), reverse=True)
    return kept[:RECENT_LIMIT]


def snapshot(document: dict[str, Any]) -> dict[str, Any]:
    """The part of a catalog document that ``diff_catalogs`` reads, to compare against later."""
    return {
        "today": document.get("today"),
        "models": [
            {key: model.get(key) for key in _SNAPSHOT_KEYS} for model in document.get("models", [])
        ],
    }


def merge_history(
    previous: list[dict[str, Any]], new: list[dict[str, Any]], limit: int = HISTORY_LIMIT
) -> list[dict[str, Any]]:
    """Recorded events plus new ones: newest first, one event per id, at most ``limit``.

    A new event whose id equals the latest recorded event for the same model and type
    is the same diff computed again, so the recorded one (and its date) stays. If the
    model changed in between and then changed back, the new event is a real recurrence
    and replaces the older record with that id.
    """
    latest: dict[tuple[str, str], str] = {}
    for event in sorted(previous, key=lambda item: item["date"], reverse=True):
        latest.setdefault(_subject(event), event["id"])
    fresh = [event for event in new if latest.get(_subject(event)) != event["id"]]
    recurring = {event["id"] for event in fresh}
    kept = [event for event in previous if event["id"] not in recurring]

    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for event in sorted(fresh + kept, key=lambda item: item["date"], reverse=True):
        if event["id"] not in seen:
            seen.add(event["id"])
            merged.append(event)
    return merged[: max(limit, 0)]


def valid_event(event: Any) -> bool:
    """Whether a value read from a file has the shape the page and the feed rely on."""
    if not isinstance(event, dict):
        return False
    model, summary = event.get("model"), event.get("summary")
    return (
        isinstance(event.get("id"), str)
        and bool(event["id"])
        and isinstance(event.get("date"), str)
        and bool(_DATE.fullmatch(event["date"]))
        and event.get("type") in EVENT_TYPES
        and isinstance(model, dict)
        and all(isinstance(model.get(key), str) for key in _MODEL_KEYS)
        and bool(model["slug"])
        and not _UNSAFE_SLUG.search(model["slug"])
        and isinstance(summary, dict)
        and all(isinstance(summary.get(lang), str) for lang in ("en", "zh"))
        and _valid_values(event["type"], event.get("before"), event.get("after"))
    )


def events_from(document: Any) -> list[dict[str, Any]]:
    """The usable events of a ``changes.json`` document (or a bare list of events)."""
    rows = document.get("events") if isinstance(document, dict) else document
    return [event for event in rows if valid_event(event)] if isinstance(rows, list) else []


def parse_document(text: str) -> tuple[list[dict[str, Any]], str | None]:
    """Events and generation time of a ``changes.json`` text; unreadable text has neither."""
    try:
        document = json.loads(text)
    except ValueError:
        return [], None
    generated_at = document.get("generated_at") if isinstance(document, dict) else None
    try:
        moment = _timestamp(generated_at) if isinstance(generated_at, str) else None
    except ValueError:
        moment = None
    return events_from(document), moment


def group_by_date(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Events as the page lists them: one group per day, newest day first."""
    ordered = sorted(events, key=lambda item: item["date"], reverse=True)
    return [
        {"date": date, "events": list(rows)}
        for date, rows in groupby(ordered, key=lambda item: item["date"])
    ]


def atom_feed(events: list[dict[str, Any]], site_url: str, generated_at: str | datetime) -> str:
    """The events as an Atom 1.0 document. Titles are Chinese, summaries English."""
    site = site_url.rstrip("/")
    feed = ElementTree.Element("feed", {"xmlns": ATOM_NAMESPACE, "xml:lang": "zh-CN"})
    _child(feed, "id", f"{site}/feed.xml")
    _child(feed, "title", FEED_TITLE)
    _child(
        feed,
        "subtitle",
        "Models added, removed, deprecated, given a retirement date, repriced or resized.",
        {"xml:lang": "en"},
    )
    _child(feed, "updated", _timestamp(generated_at))
    _child(feed, "link", None, {"rel": "self", "type": ATOM_TYPE, "href": f"{site}/feed.xml"})
    _child(feed, "link", None, {"rel": "alternate", "type": "text/html", "href": f"{site}/changes"})
    _child(_child(feed, "author"), "name", "LLM Hub")
    for event in events:
        model = event["model"]
        # A removed model has no profile page any more; its entry points at the record.
        target = (
            f"{site}/changes#c-{quote(event['id'], safe='')}"
            if event["type"] == "model_removed"
            else f"{site}/models/{quote(model['slug'], safe='')}"
        )
        entry = _child(feed, "entry")
        _child(entry, "id", f"urn:llm-hub:change:{quote(event['id'], safe='')}")
        _child(entry, "title", event["summary"]["zh"])
        _child(entry, "updated", f"{event['date']}T00:00:00Z")
        _child(entry, "link", None, {"rel": "alternate", "type": "text/html", "href": target})
        _child(entry, "category", None, {"term": event["type"]})
        _child(entry, "summary", event["summary"]["en"], {"xml:lang": "en"})
    ElementTree.indent(feed)
    body = ElementTree.tostring(feed, encoding="unicode")
    return f'<?xml version="1.0" encoding="utf-8"?>\n{body}\n'


def event_id(kind: str, slug: str, before: Any, after: Any) -> str:
    """Stable across days: the same change to the same model always gets the same id."""
    canonical = json.dumps(
        [kind, slug, before, after], sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def money(value: float | None, currency: str | None) -> str:
    """Rates with at least two decimals, the way a price list prints them: $1.50, $0.075."""
    if value is None:
        return "—"
    digits = f"{value:.4f}".rstrip("0")
    whole, _, fraction = digits.partition(".")
    code = currency or ""
    symbol = CURRENCY_SYMBOLS.get(code, f"{code} " if code else "")
    return f"{symbol}{whole}.{fraction.ljust(2, '0')}"


def tokens_zh(value: int) -> str:
    """Token counts the way Chinese readers say them: 1,050,000 -> 105 万."""
    if value >= 10_000:
        return f"{value / 10_000:.1f}".rstrip("0").rstrip(".") + " 万"
    return f"{value:,}"


def _models(document: Any) -> dict[str, dict[str, Any]]:
    rows = document.get("models") if isinstance(document, dict) else None
    if not isinstance(rows, list):
        return {}
    return {
        row["slug"]: row
        for row in rows
        if isinstance(row, dict) and isinstance(row.get("slug"), str) and row["slug"]
    }


def _text(value: Any) -> str | None:
    return str(value) if value not in (None, "") else None


def _count(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return int(value) if math.isfinite(value) and value > 0 else None


def _rate(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return float(value)


def _price(entry: dict[str, Any]) -> dict[str, Any] | None:
    """The first tier of the listed price, the one the site shows as the headline."""
    price = entry.get("price")
    if not isinstance(price, dict):
        return None
    tiers = price.get("tiers")
    if not isinstance(tiers, list) or not tiers or not isinstance(tiers[0], dict):
        return None
    return {
        "currency": _text(price.get("currency")),
        **{field: _rate(tiers[0].get(field)) for field, _, _ in PRICE_FIELDS},
    }


def _state(entry: dict[str, Any]) -> dict[str, Any]:
    return {"status": _text(entry.get("status"))}


def _field(name: str, convert: Callable[[Any], Any]) -> Callable[[dict[str, Any]], Any]:
    return lambda entry: convert(entry.get(name))


# What is compared for a model present in both documents, in the order it is reported.
_WATCHED: tuple[tuple[str, Callable[[dict[str, Any]], Any]], ...] = (
    ("status_changed", _field("status", _text)),
    ("retirement_set", _field("retires", _text)),
    ("replacement_set", _field("replaced_by", _text)),
    ("price_changed", _price),
    ("context_changed", _field("context", _count)),
)


def _subject(event: dict[str, Any]) -> tuple[str, str]:
    return event["type"], event["model"]["slug"]


def _event(kind: str, entry: dict[str, Any], before: Any, after: Any, date: str) -> dict[str, Any]:
    model = {key: str(entry.get(key) or "") for key in _MODEL_KEYS}
    model["name"] = model["name"] or model["slug"]
    return {
        "id": event_id(kind, model["slug"], before, after),
        "date": date,
        "type": kind,
        "model": model,
        "before": before,
        "after": after,
        "summary": _summary(kind, model, before, after),
    }


def _summary(kind: str, model: dict[str, str], before: Any, after: Any) -> dict[str, str]:
    name = model["name"]
    if kind == "model_added":
        maker = model["provider_name"] or model["provider"]
        status = after["status"] or "unknown"
        return {
            "en": f"{name} ({maker}) was added to the catalog with status {status}",
            "zh": f"新增模型 {name}（{maker}），状态为「{_status_zh(status)}」",
        }
    if kind == "model_removed":
        return {"en": f"{name} was removed from the catalog", "zh": f"{name} 已从目录移除"}
    if kind == "status_changed":
        return {
            "en": f"{name} status changed from {before or 'unknown'} to {after or 'unknown'}",
            "zh": f"{name} 的状态从「{_status_zh(before)}」变为「{_status_zh(after)}」",
        }
    if kind == "retirement_set":
        return _appeared(
            before,
            after,
            en=(
                f"{name} retirement date set to {after}",
                f"{name} retirement date moved from {before} to {after}",
                f"{name} retirement date withdrawn (was {before})",
            ),
            zh=(
                f"{name} 的下线日期定为 {after}",
                f"{name} 的下线日期从 {before} 改为 {after}",
                f"{name} 的下线日期已撤销（原为 {before}）",
            ),
        )
    if kind == "replacement_set":
        return _appeared(
            before,
            after,
            en=(
                f"{name} official replacement set to {after}",
                f"{name} official replacement changed from {before} to {after}",
                f"{name} official replacement withdrawn (was {before})",
            ),
            zh=(
                f"{name} 的官方替代定为 {after}",
                f"{name} 的官方替代从 {before} 改为 {after}",
                f"{name} 的官方替代已撤销（原为 {before}）",
            ),
        )
    if kind == "context_changed":
        return _appeared(
            before,
            after,
            en=(
                f"{name} context window listed as {after or 0:,} tokens",
                f"{name} context window changed from {before or 0:,} to {after or 0:,} tokens",
                f"{name} context window no longer listed (was {before or 0:,} tokens)",
            ),
            zh=(
                f"{name} 的上下文窗口收录为 {tokens_zh(after or 0)} tokens",
                f"{name} 的上下文窗口从 {tokens_zh(before or 0)} tokens 调整为 "
                f"{tokens_zh(after or 0)} tokens",
                f"{name} 的上下文窗口不再收录（原为 {tokens_zh(before or 0)} tokens）",
            ),
        )
    return _price_summary(name, before, after)


def _appeared(
    before: Any, after: Any, *, en: tuple[str, str, str], zh: tuple[str, str, str]
) -> dict[str, str]:
    """Pick the wording for a value that appeared, changed or went away."""
    case = 0 if before is None else 2 if after is None else 1
    return {"en": en[case], "zh": zh[case]}


def _price_summary(
    name: str, before: dict[str, Any] | None, after: dict[str, Any] | None
) -> dict[str, str]:
    if before is None or after is None:
        listed = after or before or {}
        en, zh = _price_list(listed)
        if before is None:
            return {
                "en": f"{name} price listed: {en} (per million tokens)",
                "zh": f"{name} 开始收录价格：{zh}（每百万 tokens）",
            }
        return {
            "en": f"{name} price no longer listed (was {en} per million tokens)",
            "zh": f"{name} 的价格不再收录（原为{zh}，每百万 tokens）",
        }
    if before["currency"] != after["currency"]:
        en, zh = _price_list(after)
        return {
            "en": f"{name} price currency changed from {before['currency']} to "
            f"{after['currency']}, now {en} (per million tokens)",
            "zh": f"{name} 的计价币种从 {before['currency']} 改为 {after['currency']}，"
            f"现为{zh}（每百万 tokens）",
        }
    en_parts: list[str] = []
    zh_parts: list[str] = []
    for field, en_label, zh_label in PRICE_FIELDS:
        was, now = before[field], after[field]
        if was == now:
            continue
        old, new = money(was, before["currency"]), money(now, after["currency"])
        if was is None:
            en_parts.append(f"{en_label} price listed as {new}")
            zh_parts.append(f"{zh_label}价格收录为 {new}")
        elif now is None:
            en_parts.append(f"{en_label} price no longer listed (was {old})")
            zh_parts.append(f"{zh_label}价格不再收录（原为 {old}）")
        else:
            en_parts.append(f"{en_label} price changed from {old} to {new}")
            zh_parts.append(f"{zh_label}价格从 {old} 调整为 {new}")
    return {
        "en": f"{name} {', '.join(en_parts)} (per million tokens)",
        "zh": f"{name} {'，'.join(zh_parts)}（每百万 tokens）",
    }


def _price_list(price: dict[str, Any]) -> tuple[str, str]:
    """Every listed rate of one price, in English and Chinese."""
    rates = [
        (en_label, zh_label, money(price[field], price["currency"]))
        for field, en_label, zh_label in PRICE_FIELDS
        if price.get(field) is not None
    ]
    return (
        ", ".join(f"{en_label} {amount}" for en_label, _, amount in rates),
        "、".join(f"{zh_label} {amount}" for _, zh_label, amount in rates),
    )


def _status_zh(status: str | None) -> str:
    return STATUS_ZH.get(status or "unknown", status or STATUS_ZH["unknown"])


def _valid_values(kind: str, before: Any, after: Any) -> bool:
    """Before and after have the type the page formats for this kind of event."""

    def optional(value: Any, check: Any) -> bool:
        return value is None or check(value)

    def text(value: Any) -> bool:
        return isinstance(value, str)

    def state(value: Any) -> bool:
        return isinstance(value, dict) and optional(value.get("status"), text)

    def price(value: Any) -> bool:
        return (
            isinstance(value, dict)
            and optional(value.get("currency"), text)
            and all(
                optional(value.get(field), lambda rate: _rate(rate) is not None)
                for field, _, _ in PRICE_FIELDS
            )
        )

    if kind == "model_added":
        return before is None and state(after)
    if kind == "model_removed":
        return state(before) and after is None
    if kind == "price_changed":
        return optional(before, price) and optional(after, price)
    if kind == "context_changed":
        return optional(before, lambda value: _count(value) is not None) and optional(
            after, lambda value: _count(value) is not None
        )
    return optional(before, text) and optional(after, text)


def _timestamp(value: str | datetime) -> str:
    """An RFC 3339 timestamp, as Atom requires."""
    moment = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    if moment.tzinfo is None:
        return moment.isoformat(timespec="seconds") + "Z"
    return moment.isoformat(timespec="seconds").replace("+00:00", "Z")


def _child(
    parent: ElementTree.Element,
    tag: str,
    text: str | None = None,
    attributes: dict[str, str] | None = None,
) -> ElementTree.Element:
    element = ElementTree.SubElement(parent, tag, attributes or {})
    if text is not None:
        # Characters XML 1.0 cannot carry would make the whole feed unreadable.
        element.text = _NOT_XML.sub("", text)
    return element
