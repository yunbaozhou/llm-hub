import copy
import importlib.util
import json
import re
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import httpx
import pytest
from fastapi.testclient import TestClient

from llm_hub import web
from llm_hub.catalog import history
from llm_hub.config import get_settings

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/build_pages_demo.py"
spec = importlib.util.spec_from_file_location("build_pages_demo_history", SCRIPT)
assert spec and spec.loader
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)

ATOM = {"atom": history.ATOM_NAMESPACE}
SITE = "https://example.github.io/llm-hub"
TODAY = "2026-12-25"
MODEL_KEYS = ("id", "slug", "name", "provider", "provider_name")


def model(number: int, **fields: Any) -> dict[str, Any]:
    return {
        "id": f"model-{number}",
        "slug": f"maker-model-{number}",
        "name": f"Model {number}",
        "provider": "maker",
        "provider_name": "Maker",
        "summary": {"en": "A model.", "zh": "一个模型。"},
        "status": "active",
        "verified": "2026-12-01",
        "retires": None,
        "replaced_by": None,
        "context": 200_000,
        "price": {
            "currency": "USD",
            "tiers": [
                {"name": "standard", "conditions": {}, "input": 1.5, "cached": 0.15, "output": 6.0},
                {"name": "long", "conditions": {}, "input": 3.0, "cached": 0.3, "output": 9.0},
            ],
            "verified": "2026-12-01",
        },
        "strengths": [{"dimension": "coding", "basis": "benchmark"}],
        "benchmarks": [{"id": "eci", "score": 140.0}],
        "index": 140.0,
        **fields,
    }


def catalog(models: list[dict[str, Any]], today: str = TODAY) -> dict[str, Any]:
    return {"generated_at": f"{today}T01:47:00+00:00", "today": today, "models": models}


def ten() -> list[dict[str, Any]]:
    return [model(number) for number in range(10)]


def changed(mutate: Any) -> list[dict[str, Any]]:
    """The events after applying ``mutate`` to the first of ten otherwise equal models."""
    before, after = ten(), ten()
    mutate(after[0])
    return history.diff_catalogs(catalog(before, "2026-12-24"), catalog(after))


def first_tier(entry: dict[str, Any]) -> dict[str, Any]:
    return entry["price"]["tiers"][0]


def event(number: int, date: str, kind: str = "status_changed", after: str = "deprecated") -> dict:
    before, now = ten(), ten()
    now[number]["status" if kind == "status_changed" else "retires"] = after
    (found,) = history.diff_catalogs(catalog(before), catalog(now, date))
    assert found["type"] == kind
    return found


PRICE = {"currency": "USD", "input": 1.5, "output": 6.0, "cached": 0.15}
FIELD_CHANGES = [
    ("status_changed", lambda m: m.update(status="deprecated"), "active", "deprecated"),
    ("retirement_set", lambda m: m.update(retires="2027-03-01"), None, "2027-03-01"),
    ("replacement_set", lambda m: m.update(replaced_by="model-9"), None, "model-9"),
    ("context_changed", lambda m: m.update(context=1_000_000), 200_000, 1_000_000),
    ("price_changed", lambda m: first_tier(m).update(input=1.2), PRICE, {**PRICE, "input": 1.2}),
    ("price_changed", lambda m: first_tier(m).update(output=5), PRICE, {**PRICE, "output": 5.0}),
    (
        "price_changed",
        lambda m: first_tier(m).update(cached=None),
        PRICE,
        {**PRICE, "cached": None},
    ),
    (
        "price_changed",
        lambda m: m["price"].update(currency="CNY"),
        PRICE,
        {**PRICE, "currency": "CNY"},
    ),
    ("price_changed", lambda m: m.update(price=None), PRICE, None),
]


@pytest.mark.parametrize(("kind", "mutate", "before", "after"), FIELD_CHANGES)
def test_a_changed_field_is_one_event(kind: str, mutate: Any, before: Any, after: Any) -> None:
    (found,) = changed(mutate)

    assert found["type"] == kind and found["type"] in history.EVENT_TYPES
    assert (found["before"], found["after"]) == (before, after)
    assert found["date"] == TODAY
    assert found["model"] == {key: model(0)[key] for key in MODEL_KEYS}
    assert set(found) == {"id", "date", "type", "model", "before", "after", "summary"}
    assert all("Model 0" in found["summary"][lang] for lang in ("en", "zh"))
    assert history.valid_event(found)


def test_a_value_that_moves_appears_or_is_withdrawn_is_reported() -> None:
    before, after = ten(), ten()
    before[0].update(retires="2027-03-01", replaced_by="model-9", price=None, context=None)
    after[0].update(retires="2027-06-01", replaced_by="model-8")
    before[1].update(retires="2027-03-01", replaced_by="model-9")
    found = {
        (item["model"]["slug"], item["type"]): (item["before"], item["after"])
        for item in history.diff_catalogs(catalog(before), catalog(after))
    }

    assert found == {
        ("maker-model-0", "retirement_set"): ("2027-03-01", "2027-06-01"),
        ("maker-model-0", "replacement_set"): ("model-9", "model-8"),
        ("maker-model-0", "price_changed"): (None, PRICE),
        ("maker-model-0", "context_changed"): (None, 200_000),
        ("maker-model-1", "retirement_set"): ("2027-03-01", None),
        ("maker-model-1", "replacement_set"): ("model-9", None),
    }


def test_added_and_removed_models_are_reported() -> None:
    before, after = ten(), ten()
    gone = before.pop()
    after[-1] = model(42, status="preview")
    found = {
        item["type"]: item
        for item in history.diff_catalogs(catalog(before + [gone]), catalog(after))
    }

    assert set(found) == {"model_added", "model_removed"}
    added, removed = found["model_added"], found["model_removed"]
    assert added["model"]["slug"] == "maker-model-42"
    assert added["before"] is None and added["after"] == {"status": "preview"}
    assert removed["model"]["slug"] == gone["slug"]
    assert removed["before"] == {"status": "active"} and removed["after"] is None
    assert history.valid_event(added) and history.valid_event(removed)


def test_summaries_are_short_sentences_built_from_the_values() -> None:
    def summary(mutate: Any) -> dict[str, str]:
        (found,) = changed(mutate)
        return found["summary"]

    status = summary(lambda m: m.update(status="deprecated"))
    assert status["zh"] == "Model 0 的状态从「可用」变为「已废弃」"
    assert status["en"] == "Model 0 status changed from active to deprecated"
    price = summary(lambda m: first_tier(m).update(input=1.2))
    assert price["zh"] == "Model 0 输入价格从 $1.50 调整为 $1.20（每百万 tokens）"
    assert price["en"] == "Model 0 input price changed from $1.50 to $1.20 (per million tokens)"
    both = summary(lambda m: first_tier(m).update(input=1.2, output=0.075))
    assert (
        "输入价格从 $1.50 调整为 $1.20" in both["zh"]
        and "输出价格从 $6.00 调整为 $0.075" in both["zh"]
    )
    assert "2027-03-01" in summary(lambda m: m.update(retires="2027-03-01"))["zh"]
    assert "100 万" in summary(lambda m: m.update(context=1_000_000))["zh"]
    assert "1,000,000" in summary(lambda m: m.update(context=1_000_000))["en"]
    assert "¥" in summary(lambda m: m["price"].update(currency="CNY"))["zh"]


def test_status_words_match_the_ones_the_pages_use() -> None:
    assert history.STATUS_ZH == {key: text["zh"] for key, text in web.STATUS_LABELS.items()}
    assert set(history.TYPE_ZH) == set(history.TYPE_EN) == set(history.EVENT_TYPES)


def test_unchanged_models_and_noisy_fields_produce_nothing() -> None:
    assert history.diff_catalogs(catalog(ten(), "2026-12-24"), catalog(ten())) == []

    def noise(entry: dict[str, Any]) -> None:
        entry.update(
            index=151.5,
            benchmarks=[{"id": "eci", "score": 151.5}],
            strengths=[],
            verified="2026-12-24",
            summary={"en": "Rewritten.", "zh": "改写过。"},
            name="Model 0 (renamed)",
            fresh="aging",
        )
        entry["price"]["verified"] = "2026-12-24"
        entry["price"]["tiers"][1]["input"] = 99.0
        first_tier(entry)["input"] = 1.50

    assert changed(noise) == []


def test_ids_depend_on_the_change_and_not_on_the_day() -> None:
    def deprecate(entry: dict[str, Any]) -> None:
        entry["status"] = "deprecated"

    (first,) = changed(deprecate)
    after = ten()
    deprecate(after[0])
    (again,) = history.diff_catalogs(catalog(ten()), catalog(after, "2027-01-03"))
    (other,) = changed(lambda m: m.update(status="retired"))
    (elsewhere,) = history.diff_catalogs(
        catalog(ten()), catalog([*ten()[:1], model(1, status="deprecated"), *ten()[2:]])
    )

    assert again["date"] == "2027-01-03" != first["date"]
    assert again["id"] == first["id"]
    assert len({first["id"], other["id"], elsewhere["id"]}) == 3
    assert first["id"] == history.event_id(
        "status_changed", "maker-model-0", "active", "deprecated"
    )


@pytest.mark.parametrize(
    ("kept", "extra", "trusted"), [(9, 1, True), (6, 4, True), (5, 5, False), (1, 9, False)]
)
def test_a_catalog_that_mostly_differs_is_not_trusted(kept: int, extra: int, trusted: bool) -> None:
    # ``extra`` of all the models seen exist in one document only: 4 of 10 is still believed.
    small = [model(number) for number in range(kept)]
    large = [*copy.deepcopy(small), *(model(100 + number) for number in range(extra))]
    large[0]["status"] = "deprecated"

    grown = [item["type"] for item in history.diff_catalogs(catalog(small), catalog(large))]
    shrunk = [item["type"] for item in history.diff_catalogs(catalog(large), catalog(small))]

    assert trusted == (extra / (kept + extra) <= history.MAX_CHURN)
    if trusted:
        assert sorted(grown) == ["model_added"] * extra + ["status_changed"]
        assert sorted(shrunk) == ["model_removed"] * extra + ["status_changed"]
    else:
        assert grown == [] and shrunk == []


def test_renamed_slugs_or_an_empty_side_report_nothing() -> None:
    renamed = [{**item, "slug": f"new-{item['slug']}", "status": "retired"} for item in ten()]

    assert history.diff_catalogs(catalog(ten()), catalog(renamed)) == []
    assert history.diff_catalogs(catalog([]), catalog(ten())) == []
    assert history.diff_catalogs(catalog(ten()), catalog([])) == []
    # Without the day of the new document there is nothing to date an event with.
    changed_without_day = {"models": [model(0, status="retired"), *ten()[1:]]}
    assert history.diff_catalogs(catalog(ten()), changed_without_day) == []


@pytest.mark.parametrize(
    "broken", [{}, {"models": None}, {"models": "gone"}, {"models": [1, {"name": "x"}]}, [], None]
)
def test_a_broken_previous_document_reports_nothing(broken: Any) -> None:
    assert history.diff_catalogs(broken, catalog(ten())) == []
    assert history.diff_catalogs(catalog(ten()), broken) == []


def test_merge_keeps_one_event_per_id_newest_first_and_capped() -> None:
    oldest, middle, newest = event(1, "2026-12-01"), event(2, "2026-12-10"), event(3, "2026-12-20")
    repeat = event(2, "2026-12-25")
    assert repeat["id"] == middle["id"] and repeat["date"] != middle["date"]

    merged = history.merge_history([middle, oldest], [newest, repeat])

    assert [item["id"] for item in merged] == [newest["id"], middle["id"], oldest["id"]]
    assert [item["date"] for item in merged] == sorted(
        (item["date"] for item in merged), reverse=True
    )
    # Computing the same difference again on a later day does not move the recorded date.
    assert merged[1]["date"] == "2026-12-10"
    assert history.merge_history(merged, merged) == merged
    assert history.merge_history([], [oldest, oldest]) == [oldest]

    many = [
        event(
            number % 10,
            f"2026-{1 + number // 28:02d}-{1 + number % 28:02d}",
            "retirement_set",
            f"2030-{number}",
        )
        for number in range(40)
    ]
    capped = history.merge_history(many[:25], many[25:], limit=7)
    assert len({item["id"] for item in many}) == 40
    assert len(capped) == 7
    assert capped == sorted(many, key=lambda item: item["date"], reverse=True)[:7]
    assert len(history.merge_history(many, [])) == 40 <= history.HISTORY_LIMIT


def test_a_change_that_happens_again_after_being_undone_is_recorded_again() -> None:
    def status(value: str, old: str, date: str) -> dict[str, Any]:
        before, after = ten(), ten()
        before[0]["status"], after[0]["status"] = old, value
        (found,) = history.diff_catalogs(catalog(before), catalog(after, date))
        return found

    deprecated = status("deprecated", "active", "2026-12-01")
    restored = status("active", "deprecated", "2026-12-10")
    again = status("deprecated", "active", "2026-12-25")
    assert again["id"] == deprecated["id"]

    merged = history.merge_history([restored, deprecated], [again])

    assert [(item["date"], item["after"]) for item in merged] == [
        ("2026-12-25", "deprecated"),
        ("2026-12-10", "active"),
    ]
    assert len({item["id"] for item in merged}) == len(merged)


def test_only_well_formed_events_are_read_from_a_file() -> None:
    good = event(1, "2026-12-01")
    broken = [
        None,
        "text",
        {},
        {**good, "id": ""},
        {**good, "date": "yesterday"},
        {**good, "type": "score_changed"},
        {**good, "model": {**good["model"], "slug": "../../etc"}},
        {**good, "model": {"slug": "x"}},
        {**good, "summary": {"en": "only english"}},
        {**good, "before": {"nested": True}},
        {**good, "type": "price_changed", "before": {"currency": "USD", "input": "free"}},
        {**good, "type": "context_changed", "before": "big", "after": 1},
    ]

    assert history.events_from({"events": [*broken, good]}) == [good]
    assert history.events_from([good, *broken]) == [good]
    assert history.events_from({"events": "none"}) == [] and history.events_from(None) == []
    document = json.dumps({"generated_at": "2026-12-25T01:47:00+00:00", "events": [good]})
    assert history.parse_document(document) == ([good], "2026-12-25T01:47:00Z")
    assert history.parse_document("{not json") == ([], None)
    assert history.parse_document(json.dumps({"generated_at": "soon", "events": []})) == ([], None)
    grouped = history.group_by_date([event(2, "2026-12-01"), good, event(3, "2026-12-20")])
    assert [(day["date"], len(day["events"])) for day in grouped] == [
        ("2026-12-20", 1),
        ("2026-12-01", 2),
    ]


def parse_feed(text: str) -> ElementTree.Element:
    assert text.startswith('<?xml version="1.0" encoding="utf-8"?>')
    feed = ElementTree.fromstring(text.encode("utf-8"))
    assert feed.tag == f"{{{history.ATOM_NAMESPACE}}}feed"
    return feed


def check_feed(feed: ElementTree.Element, events: list[dict[str, Any]], site: str) -> None:
    """The rules every feed follows, whatever the events are."""
    timestamp = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(Z|[+-]\d{2}:\d{2})")
    for name in ("id", "title", "updated"):
        assert feed.findtext(f"atom:{name}", namespaces=ATOM)
    assert timestamp.fullmatch(feed.findtext("atom:updated", namespaces=ATOM) or "")
    assert feed.findtext("atom:author/atom:name", namespaces=ATOM)
    links = {item.get("rel"): item.get("href") for item in feed.findall("atom:link", ATOM)}
    assert links == {"self": f"{site}/feed.xml", "alternate": f"{site}/changes"}

    entries = feed.findall("atom:entry", ATOM)
    assert len(entries) == len(events)
    assert len({entry.findtext("atom:id", namespaces=ATOM) for entry in entries}) == len(events)
    for entry, item in zip(entries, events, strict=True):
        assert item["id"] in (entry.findtext("atom:id", namespaces=ATOM) or "")
        assert entry.findtext("atom:title", namespaces=ATOM) == item["summary"]["zh"]
        assert entry.findtext("atom:summary", namespaces=ATOM) == item["summary"]["en"]
        assert entry.findtext("atom:updated", namespaces=ATOM) == f"{item['date']}T00:00:00Z"
        assert entry.find("atom:category", ATOM).get("term") == item["type"]
        (link,) = entry.findall("atom:link", ATOM)
        if item["type"] == "model_removed":
            assert link.get("href") == f"{site}/changes#c-{item['id']}"
        else:
            assert link.get("href") == f"{site}/models/{item['model']['slug']}"


def test_atom_feed_is_valid_xml_with_one_entry_per_event() -> None:
    before, after = ten(), ten()
    before[0]["name"] = after[0]["name"] = 'R&D <"Tiny"> \x0b模型'
    after[0]["status"] = "deprecated"
    first_tier(after[1])["input"] = 1.2
    before.append(model(77))
    after.append(model(78))
    events = history.diff_catalogs(catalog(before), catalog(after))
    assert {item["type"] for item in events} >= {"model_added", "model_removed", "price_changed"}

    text = history.atom_feed(events, SITE + "/", "2026-12-25T01:47:00+00:00")
    feed = parse_feed(text)

    check_feed(
        feed,
        [
            {
                **item,
                "summary": {
                    lang: sentence.replace("\x0b", "") for lang, sentence in item["summary"].items()
                },
            }
            for item in events
        ],
        SITE,
    )
    assert "&amp;" in text and "&lt;" in text and "\x0b" not in text
    assert feed.findtext("atom:updated", namespaces=ATOM) == "2026-12-25T01:47:00Z"
    check_feed(parse_feed(history.atom_feed([], SITE, "2026-12-25T01:47:00+00:00")), [], SITE)


def reply(routes: dict[str, tuple[int, Any]], seen: list[str]) -> httpx.MockTransport:
    """A site that answers each address with a status and a body or a redirect target."""

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        status, content = routes[str(request.url)]
        if 300 <= status < 400:
            return httpx.Response(status, headers={"location": content})
        return httpx.Response(status, text=content)

    return httpx.MockTransport(handler)


def test_fetch_reads_https_only_and_never_follows_a_redirect_to_another_host() -> None:
    seen: list[str] = []
    transport = reply(
        {
            "https://site.example/api/catalog.json": (200, '{"models": []}'),
            "https://site.example/moved": (301, "/api/catalog.json"),
            "https://site.example/away": (302, "https://other.example/api/catalog.json"),
            "https://site.example/down": (302, "http://site.example/api/catalog.json"),
            "https://site.example/port": (302, "https://site.example:8443/api/catalog.json"),
            "https://site.example/loop": (302, "/loop"),
            "https://site.example/missing": (404, ""),
            "https://site.example/page": (200, "<html>"),
        },
        seen,
    )

    assert demo.fetch_json("https://site.example/api/catalog.json", transport) == {"models": []}
    assert demo.fetch_json("https://site.example/moved", transport) == {"models": []}
    for refused in ("away", "down", "port", "loop", "missing", "page"):
        with pytest.raises((ValueError, httpx.HTTPError)):
            demo.fetch_json(f"https://site.example/{refused}", transport)
    before = list(seen)
    for unsafe in ("http://site.example/api/catalog.json", "file:///etc/passwd", "site.example"):
        with pytest.raises(ValueError):
            demo.fetch_json(unsafe, transport)

    assert seen == before
    assert all(url.startswith("https://site.example/") for url in seen)
    assert demo.FETCH_SECONDS == 20


def published(client: TestClient) -> dict[str, Any]:
    return client.get("/v1/catalog").json()


def test_a_failed_fetch_never_loses_recorded_events(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    now = published(client)
    recorded = [event(1, "2026-11-01"), event(2, "2026-11-02")]
    earlier = copy.deepcopy(now)
    earlier["models"] = earlier["models"][1:]
    calls: list[str] = []

    def fetch(fail: tuple[str, ...]) -> Any:
        def fake(url: str) -> Any:
            calls.append(url)
            if url.endswith(fail):
                raise httpx.ConnectError("unreachable")
            return earlier if url.endswith("/api/catalog.json") else {"events": recorded}

        return fake

    monkeypatch.delenv(demo.PREVIOUS_SITE_ENV, raising=False)
    monkeypatch.setattr(demo, "fetch_json", fetch(()))
    unset = demo.history_document(now, "https://default.example")
    assert unset == {
        "generated_at": now["generated_at"],
        "site": "https://default.example",
        "events": [],
    }
    assert calls == []

    monkeypatch.setenv(demo.PREVIOUS_SITE_ENV, SITE + "/")
    both = demo.history_document(now, "https://default.example")
    assert both["site"] == SITE
    assert {f"{SITE}/api/catalog.json", f"{SITE}/api/changes.json"} == set(calls)
    assert [item["type"] for item in both["events"]] == ["model_added", *["status_changed"] * 2]
    assert both["events"][1:] == sorted(recorded, key=lambda item: item["date"], reverse=True)
    assert "could not read" not in capsys.readouterr().err

    monkeypatch.setattr(demo, "fetch_json", fetch(("/api/catalog.json",)))
    assert demo.history_document(now, "x")["events"] == both["events"][1:]
    assert "catalog.json" in capsys.readouterr().err

    # The recorded history is there but unreadable: stop, or deploying would erase it.
    monkeypatch.setattr(demo, "fetch_json", fetch(("/api/changes.json",)))
    with pytest.raises(demo.HistoryUnavailable):
        demo.history_document(now, "x")

    # Not there yet (the first build with this feature): start an empty history.
    def first_run(url: str) -> Any:
        if url.endswith("/api/changes.json"):
            request = httpx.Request("GET", url)
            raise httpx.HTTPStatusError(
                "missing", request=request, response=httpx.Response(404, request=request)
            )
        return earlier

    monkeypatch.setattr(demo, "fetch_json", first_run)
    assert demo.history_document(now, "x")["events"] == both["events"][:1]
    assert capsys.readouterr().err.count("could not read") == 1

    monkeypatch.setattr(demo, "fetch_json", lambda url: ["not", "a", "catalog"])
    assert demo.history_document(now, "x")["events"] == []


def test_build_records_what_differs_from_the_published_site(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = published(client)
    earlier = copy.deepcopy(now)
    priced = next(
        item
        for item in earlier["models"]
        if item["price"] and isinstance(item["price"]["tiers"][0]["input"], int | float)
    )
    new_rate = priced["price"]["tiers"][0]["input"]
    priced["price"]["tiers"][0]["input"] = old_rate = round(new_rate * 2 + 1, 4)
    absent = next(item for item in earlier["models"] if item["slug"] != priced["slug"])
    earlier["models"].remove(absent)
    ghost = {
        **copy.deepcopy(priced),
        "slug": "ghost-maker-ghost-1",
        "id": "ghost-1",
        "name": "Ghost <1>",
    }
    earlier["models"].append(ghost)
    for item in earlier["models"]:
        item["index"], item["verified"], item["strengths"] = 1.0, "2020-01-01", []
    recorded = event(1, "2020-02-02")

    def fake(url: str) -> Any:
        assert url.startswith(SITE + "/api/")
        if url.endswith("/api/catalog.json"):
            return earlier
        return {"generated_at": "2020-02-02T00:00:00+00:00", "site": SITE, "events": [recorded]}

    monkeypatch.setattr(demo, "OUTPUT", tmp_path)
    monkeypatch.setattr(demo, "fetch_json", fake)
    monkeypatch.setenv(demo.PREVIOUS_SITE_ENV, SITE)
    demo.main()

    document = json.loads((tmp_path / "api" / "changes.json").read_text(encoding="utf-8"))
    built = json.loads((tmp_path / "api" / "catalog.json").read_text(encoding="utf-8"))
    assert set(document) == {"generated_at", "site", "events"}
    assert document["site"] == SITE and document["generated_at"] == built["generated_at"]
    events = document["events"]
    assert all(history.valid_event(item) for item in events)
    assert events[-1] == recorded
    found = {(item["type"], item["model"]["slug"]): item for item in events[:-1]}
    assert set(found) == {
        ("model_added", absent["slug"]),
        ("model_removed", ghost["slug"]),
        ("price_changed", priced["slug"]),
    }
    assert all(item["date"] == built["today"] for item in found.values())
    price = found["price_changed", priced["slug"]]
    assert (price["before"]["input"], price["after"]["input"]) == (old_rate, new_rate)
    assert price["model"]["name"] == priced["name"] in price["summary"]["zh"]

    check_feed(parse_feed((tmp_path / "feed.xml").read_text(encoding="utf-8")), events, SITE)

    base = demo.BASE_PATH
    page = (tmp_path / "changes" / "index.html").read_text(encoding="utf-8")
    assert "<h1>变更</h1>" in page
    for item in events:
        assert f'id="c-{item["id"]}"' in page
        assert item["date"] in page
    assert page.count('<tr id="c-') == len(events)
    # Models are linked to their profile; a model that is gone has no page to link to.
    assert f'href="{base}/models/{absent["slug"]}"' in page
    assert f'href="{base}/models/{priced["slug"]}"' in page
    assert ghost["slug"] not in page and "Ghost &lt;1&gt;" in page
    assert page.index(built["today"]) < page.index(recorded["date"])
    for target in re.findall(r'(?:src|href)="([^"#]+)', page):
        if target.startswith("https://"):
            continue
        resolved = tmp_path / target.removeprefix(base).split("?")[0].strip("/")
        assert target.startswith(base + "/"), target
        assert resolved.is_file() or (resolved / "index.html").is_file(), target
    assert f'href="{base}/feed.xml"' in page and f'href="{base}/changes"' in page

    settings = get_settings()
    assert (settings.base_path, settings.static_site, settings.history_path) == ("", False, None)


def test_changes_page_and_feed_read_the_configured_file(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    empty = client.get("/changes")
    assert empty.status_code == 200
    assert "<h1>变更</h1>" in empty.text and "<title>变更 ·" in empty.text
    # Nothing recorded yet: the page says how the service records and how to start from a file.
    assert "还没有记录到变更" in empty.text and "LLM_HUB_HISTORY_PATH" in empty.text
    assert "<table" not in empty.text
    feed = client.get("/feed.xml")
    assert feed.headers["content-type"] == "application/atom+xml"
    check_feed(parse_feed(feed.text), [], settings.public_base_url.rstrip("/"))

    known = published(client)["models"][0]
    listed = {**event(1, "2026-12-20"), "model": {key: known[key] for key in MODEL_KEYS}}
    events = [listed, event(2, "2026-12-20"), event(3, "2026-12-01")]
    path = tmp_path / "changes.json"
    path.write_text(
        json.dumps({"generated_at": "2026-12-21T00:00:00+00:00", "events": events}), "utf-8"
    )
    monkeypatch.setattr(settings, "history_path", str(path))

    page = client.get("/changes").text
    assert "还没有记录到变更" not in page
    assert page.count('<tr id="c-') == 3 and page.count('class="day"') == 2
    assert page.index("2026-12-20") < page.index("2026-12-01")
    assert f'href="/models/{known["slug"]}"' in page and known["name"] in page
    assert "已废弃" in page and "可用" in page
    # The content security policy allows neither inline styles nor inline scripts.
    assert "style=" not in page and "<style" not in page
    assert all("src=" in tag for tag in re.findall(r"<script[^>]*>", page))
    assert (
        '<link rel="alternate" type="application/atom+xml" title="LLM Hub 变更" href="/feed.xml">'
        in page
    )
    assert '<a href="/changes">变更</a>' in page
    feed = client.get("/feed.xml")
    check_feed(parse_feed(feed.text), events, settings.public_base_url.rstrip("/"))
    assert parse_feed(feed.text).findtext("atom:updated", namespaces=ATOM) == "2026-12-21T00:00:00Z"

    path.write_text(json.dumps({"events": []}), "utf-8")
    recorded_nothing = client.get("/changes").text
    assert "下一次包含变更的构建" in recorded_nothing and "<table" not in recorded_nothing
    path.write_text("{broken", "utf-8")
    assert client.get("/changes").status_code == 200 and client.get("/feed.xml").status_code == 200
    monkeypatch.setattr(settings, "history_path", str(tmp_path / "missing.json"))
    assert client.get("/changes").status_code == 200


def test_data_files_are_documented_for_people_and_agents(client: TestClient) -> None:
    developers = client.get("/developers").text
    # The static site's index for agents lists its data files; the service's lists its API.
    settings = get_settings()
    settings.static_site = True
    try:
        llms = client.get("/llms.txt").text
    finally:
        settings.static_site = False
    assert "api/changes.json" not in client.get("/llms.txt").text
    for name in ("/api/changes.json", "/feed.xml"):
        assert f"{web.PUBLIC_SITE}{name}" in developers
        assert f"{web.PUBLIC_SITE}{name}" in llms.split("## MCP")[0]
