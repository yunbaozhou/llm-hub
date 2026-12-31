"""What changed for the models a caller uses: the briefing, saved watchlists, and delivery."""

import copy
import hashlib
import hmac
import json
import socket
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from llm_hub import watchlists
from llm_hub.catalog import history, recorded
from llm_hub.catalog.intel import IntelService
from llm_hub.config import get_settings
from llm_hub.database import SessionLocal
from llm_hub.models import CatalogEvent, CatalogSnapshot, Subscription, Watchlist

ADMIN = {"X-Admin-Key": "test-admin-key"}
HOOK = "https://hooks.example.com/llm-hub"


@pytest.fixture
def keyed() -> Iterator[None]:
    settings = get_settings()
    settings.require_api_key = True
    yield
    settings.require_api_key = None


@pytest.fixture
def clean_history(client: TestClient) -> Iterator[None]:
    """Recorded events and watchlists made by a test do not leak into the next one."""
    yield
    with SessionLocal() as session:
        session.execute(delete(CatalogEvent))
        session.execute(delete(Watchlist))
        document = IntelService(session).catalog()
        session.get(CatalogSnapshot, 1).document = history.snapshot(document)
        session.commit()


@pytest.fixture
def public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Host names resolve without a network: *.internal to a private address, the rest public."""

    def lookup(host: str, port: int, *args: Any, **kwargs: Any) -> list[Any]:
        address = "10.0.0.7" if host.endswith(".internal") else "93.184.216.34"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))]

    monkeypatch.setattr(watchlists.socket, "getaddrinfo", lookup)


def subscribe(client: TestClient, email: str) -> tuple[str, dict[str, str]]:
    created = client.post("/admin/api/subscriptions", headers=ADMIN, json={"email": email}).json()
    return created["subscription"]["id"], {"X-API-Key": created["api_key"]}


def catalog_models() -> list[dict[str, Any]]:
    """Straight from the database: the API may be asking for a key in the test at hand."""
    with SessionLocal() as session:
        return IntelService(session).catalog()["models"]


def leaving(client: TestClient) -> dict[str, Any]:
    return next(
        model for model in catalog_models() if model["status"] == "deprecated" and model["retires"]
    )


def in_service(client: TestClient) -> dict[str, Any]:
    return next(
        model for model in catalog_models() if model["status"] == "active" and model["price"]
    )


def add_event(kind: str, model: dict[str, Any], identity: str) -> None:
    today = datetime.now(UTC).date().isoformat()
    payload = {
        "id": identity,
        "date": today,
        "type": kind,
        "model": {key: model[key] for key in ("id", "slug", "name", "provider", "provider_name")},
        "before": None,
        "after": None,
        "summary": {"en": f"{model['name']} {kind}", "zh": f"{model['name']} {kind}"},
    }
    with SessionLocal() as session:
        session.add(CatalogEvent(id=identity, date=today, payload=payload))
        session.commit()


def test_the_service_records_what_changed_between_two_looks(
    client: TestClient, clean_history: None
) -> None:
    with SessionLocal() as session:
        document = IntelService(session).catalog()
        assert recorded.record(session, document) == []
        assert session.get(CatalogSnapshot, 1) is not None

        changed = copy.deepcopy(document)
        target = next(model for model in changed["models"] if model["price"])
        target["price"]["tiers"][0]["input"] += 1.5
        other = next(model for model in changed["models"] if model["status"] == "active")
        other["status"] = "deprecated"
        found = recorded.record(session, changed)
        assert {event["type"] for event in found} >= {"price_changed", "status_changed"}
        # The same look twice adds nothing; the events are kept and served with the catalog.
        assert recorded.record(session, changed) == []
        stored = recorded.events(session)
        assert {event["id"] for event in found} == {event["id"] for event in stored}
        carried = IntelService(session).catalog()["changes"]
        assert [event["id"] for event in carried] == [event["id"] for event in stored]

    page = client.get("/changes").text
    assert target["name"] in page and page.count('<tr id="c-') == len(found)
    assert target["name"] in client.get("/feed.xml").text


def test_only_recent_changes_travel_with_the_catalog() -> None:
    old = {"id": "a", "date": "2026-01-01", "type": "price_changed"}
    new = {"id": "b", "date": "2026-12-20", "type": "price_changed"}
    assert history.recent([old, new], "2026-12-31") == [new]
    many = [{"id": f"{n:04}", "date": "2026-12-30", "type": "x"} for n in range(400)]
    kept = history.recent(many, "2026-12-31")
    assert len(kept) == history.RECENT_LIMIT and kept[0]["id"] == "0399"


def test_the_briefing_covers_the_callers_models_in_its_language(
    client: TestClient, clean_history: None
) -> None:
    old, current = leaving(client), in_service(client)
    add_event("price_changed", current, "evt-price")
    add_event("price_changed", old, "evt-other")
    names = f"{old['id']},{current['id']},not-a-model"
    body = client.get("/v1/briefing", params={"models": names, "lang": "zh"}).json()
    assert body["attention"] and "需要处理" in body["headline"]
    items = {item["query"]: item for item in body["items"]}
    assert set(items) == {old["id"], current["id"], "not-a-model"}
    first = items[old["id"]]["findings"][0]
    assert first["code"] == "deprecated" and old["retires"] in first["message"]
    assert "目录里没有" in items["not-a-model"]["findings"][0]["message"]
    told = [f for f in items[current["id"]]["findings"] if f["code"] == "changed"]
    assert len(told) == 1 and current["name"] in told[0]["message"]

    # Nothing before `since`; a date in the future leaves no recorded change.
    tomorrow = (datetime.now(UTC) + timedelta(days=1)).date().isoformat()
    later = client.get("/v1/briefing", params={"models": names, "since": tomorrow}).json()
    assert not [f for item in later["items"] for f in item["findings"] if f["code"] == "changed"]
    assert later["since"] == tomorrow and "need action" in later["headline"]

    assert client.get("/v1/briefing").status_code == 422
    too_many = ",".join(f"m{n}" for n in range(watchlists.MAX_MODELS + 1))
    assert client.get("/v1/briefing", params={"models": too_many}).status_code == 422
    assert client.get("/v1/briefing", params={"models": "a", "since": "soon"}).status_code == 422


def test_routes_accept_endpoints_and_models_that_did_not_answer(client: TestClient) -> None:
    models = [
        m["id"] for m in client.get("/v1/catalog").json()["models"] if m["status"] == "active"
    ]
    pool = models[:6]
    shared = client.get(
        "/v1/routes",
        params={"models": ",".join(pool), "endpoint": f"gateway={','.join(pool)}", "lang": "zh"},
    ).json()
    warning = next(item for item in shared["warnings"] if item["code"] == "single_endpoint")
    assert "gateway" in warning["message"] and "接口地址" in warning["message"]
    assert shared["primary"]["placement"] == ["按规则排第一。"]
    assert all(step["placement"] and step["rank"] for step in shared["fallbacks"])
    assert set(shared["orders"]) == {"quality", "balanced", "budget"}

    without = client.get(
        "/v1/routes", params={"models": ",".join(pool), "unreachable": pool[0], "lang": "en"}
    ).json()
    out = next(item for item in without["excluded"] if item["reason"] == "unreachable")
    assert out["query"] == pool[0] and "Did not answer" in out["message"]
    assert pool[0] not in [without["primary"]["query"], *[s["query"] for s in without["fallbacks"]]]
    bad = client.get("/v1/routes", params={"models": pool[0], "endpoint": "nolabel"})
    assert bad.status_code == 422


def test_a_watchlist_belongs_to_a_subscription(
    client: TestClient, keyed: None, public_dns: None, clean_history: None
) -> None:
    _, key = subscribe(client, "watcher@example.com")
    assert client.get("/v1/watchlist", headers=key).status_code == 404
    old = leaving(client)
    saved = client.put(
        "/v1/watchlist",
        headers=key,
        json={
            "models": [old["id"], " ", old["id"], "gpt-6.2-sol"],
            "webhook_url": HOOK,
            "lang": "zh",
        },
    )
    assert saved.status_code == 200
    body = saved.json()
    assert body["models"] == [old["id"], "gpt-6.2-sol"] and body["webhook_url"] == HOOK
    secret = body["webhook_secret"]
    assert len(secret) >= 32
    # The secret is shown when the webhook is set, not when the list is read or re-saved.
    assert "webhook_secret" not in client.get("/v1/watchlist", headers=key).json()
    again = client.put(
        "/v1/watchlist", headers=key, json={"models": ["gpt-6.2-sol"], "webhook_url": HOOK}
    ).json()
    assert "webhook_secret" not in again and again["models"] == ["gpt-6.2-sol"]

    # The briefing without `models` reviews the saved list.
    brief = client.get("/v1/briefing", headers=key).json()
    assert [item["query"] for item in brief["items"]] == ["gpt-6.2-sol"]

    for url in (
        "http://hooks.example.com/x",
        "https://db.internal/x",
        "https://u:p@hooks.example.com/x",
    ):
        refused = client.put(
            "/v1/watchlist", headers=key, json={"models": ["a"], "webhook_url": url}
        )
        assert refused.status_code == 422, url
    assert client.put("/v1/watchlist", headers=key, json={"models": []}).status_code == 422
    mail = client.put("/v1/watchlist", headers=key, json={"models": ["a"], "email": True}).json()
    assert mail["email"] and "no mail server" in mail["note"] and mail["webhook_url"] is None

    assert client.delete("/v1/watchlist", headers=key).status_code == 204
    assert client.get("/v1/watchlist", headers=key).status_code == 404


def test_without_a_subscription_there_is_no_watchlist(client: TestClient) -> None:
    assert client.get("/v1/watchlist").status_code == 403
    assert client.put("/v1/watchlist", json={"models": ["a"]}).status_code == 403


def test_a_briefing_is_sent_once_and_again_only_for_news(
    client: TestClient, keyed: None, public_dns: None, clean_history: None
) -> None:
    owner, key = subscribe(client, "told@example.com")
    old, current = leaving(client), in_service(client)
    client.put(
        "/v1/watchlist",
        headers=key,
        json={"models": [old["id"], current["id"]], "webhook_url": HOOK, "lang": "zh"},
    )
    sent: list[tuple[str, str, dict[str, Any]]] = []

    def webhook(url: str, secret: str, payload: dict[str, Any]) -> None:
        sent.append((url, secret, payload))

    def run(**options: Any) -> list[dict[str, Any]]:
        with SessionLocal() as session:
            return [
                r
                for r in watchlists.notify(session, webhook=webhook, **options)
                if r["subscription"] == owner
            ]

    # A dry run reports and sends nothing; the real run sends the current state once.
    assert run(dry_run=True)[0]["sent"] == [] and not sent
    first = run()
    assert first[0]["sent"] == ["webhook"] and len(sent) == 1
    url, secret, payload = sent[0]
    assert url == HOOK and len(secret) >= 32 and payload["event"] == "briefing"
    assert payload["attention"] and "需要处理" in payload["headline"]
    assert payload["items"][0]["findings"][0]["code"] == "deprecated"
    assert run() == [] and len(sent) == 1

    # A recorded change to a watched model is news; one to another model is not.
    stranger = next(
        m
        for m in catalog_models()
        if m["slug"] not in (old["slug"], current["slug"])
        and m["provider"] != current["provider"]
        and m["provider"] != old["provider"]
    )
    add_event("context_changed", stranger, "evt-stranger")
    assert run() == []
    add_event("price_changed", current, "evt-watched")
    second = run()
    assert second[0]["new"] == 1 and len(sent) == 2
    findings = [
        f for item in sent[1][2]["items"] for f in item["findings"] if f["code"] == "changed"
    ]
    assert [f["type"] for f in findings] == ["price_changed"]
    assert run() == []

    with SessionLocal() as session:
        saved = session.get(Watchlist, owner)
        assert saved.last_notified_at and saved.last_error is None and saved.told


def test_a_failed_delivery_is_kept_for_the_next_run_and_lapsed_subscribers_are_skipped(
    client: TestClient, keyed: None, public_dns: None, clean_history: None
) -> None:
    owner, key = subscribe(client, "flaky@example.com")
    client.put(
        "/v1/watchlist", headers=key, json={"models": [leaving(client)["id"]], "webhook_url": HOOK}
    )
    calls = []

    def failing(url: str, secret: str, payload: dict[str, Any]) -> None:
        calls.append(url)
        raise watchlists.WatchlistError("The webhook answered HTTP 500.")

    def run(webhook: Any) -> list[dict[str, Any]]:
        with SessionLocal() as session:
            return [
                r for r in watchlists.notify(session, webhook=webhook) if r["subscription"] == owner
            ]

    report = run(failing)[0]
    assert report["sent"] == [] and "HTTP 500" in report["problems"][0]
    assert "HTTP 500" in client.get("/v1/watchlist", headers=key).json()["last_error"]
    # Nothing was marked as told, so the next run tries again and succeeds.
    delivered: list[str] = []
    assert run(lambda url, secret, payload: delivered.append(url))[0]["sent"] == ["webhook"]
    assert client.get("/v1/watchlist", headers=key).json()["last_error"] is None

    with SessionLocal() as session:
        session.get(Watchlist, owner).told = []
        session.get(Subscription, owner).expires_at = datetime.now(UTC) - timedelta(days=1)
        session.commit()
    assert run(failing) == [] and len(calls) == 1


def test_mail_goes_to_the_subscription_address_when_a_server_is_configured(
    client: TestClient, keyed: None, clean_history: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "smtp_url", "smtp://user:p%40ss@mail.example.com:2525")
    monkeypatch.setattr(settings, "mail_from", "LLM Hub <hub@example.com>")
    owner, key = subscribe(client, "reader@example.com")
    old = leaving(client)
    saved = client.put("/v1/watchlist", headers=key, json={"models": [old["id"]], "email": True})
    assert "note" not in saved.json()

    letters = []
    with SessionLocal() as session:
        reports = watchlists.notify(
            session, mail=lambda to, subject, text: letters.append((to, subject, text))
        )
    assert [r["sent"] for r in reports if r["subscription"] == owner] == [["email"]]
    to, subject, text = letters[0]
    assert to == "reader@example.com" and subject.startswith("LLM Hub: 1 models checked")
    assert old["name"] in text and old["retires"] in text and text.rstrip().endswith("/lifecycle")

    # The real sender: STARTTLS, the decoded password, one message.
    seen: dict[str, Any] = {}

    class Server:
        def __init__(self, host: str, port: int, timeout: int) -> None:
            seen["address"] = (host, port)

        def __enter__(self) -> "Server":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def starttls(self) -> None:
            seen["tls"] = True

        def login(self, user: str, password: str) -> None:
            seen["login"] = (user, password)

        def send_message(self, message: Any) -> None:
            seen["message"] = message

    monkeypatch.setattr(watchlists.smtplib, "SMTP", Server)
    watchlists.send_mail("reader@example.com", "Subject", "Body")
    assert seen["address"] == ("mail.example.com", 2525) and seen["tls"]
    assert seen["login"] == ("user", "p@ss")
    assert seen["message"]["To"] == "reader@example.com" and seen["message"]["Subject"] == "Subject"


def test_a_webhook_is_signed_and_never_sent_inside_the_network(
    public_dns: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = b'{"event":"briefing"}'
    expected = "sha256=" + hmac.new(b"secret", body, hashlib.sha256).hexdigest()
    assert watchlists.signature("secret", body) == expected

    posted: dict[str, Any] = {}

    class Client:
        def __init__(self, **options: Any) -> None:
            posted["options"] = options

        def __enter__(self) -> "Client":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def post(self, url: str, content: bytes, headers: dict[str, str]) -> Any:
            posted.update(url=url, content=content, headers=headers)
            return type("Response", (), {"status_code": posted.get("answer", 200)})()

    monkeypatch.setattr(watchlists.httpx, "Client", Client)
    watchlists.send_webhook(HOOK, "secret", {"event": "briefing", "headline": "标题"})
    assert posted["options"]["follow_redirects"] is False
    assert posted["headers"][watchlists.SIGNATURE_HEADER] == watchlists.signature(
        "secret", posted["content"]
    )
    assert json.loads(posted["content"])["headline"] == "标题"

    posted["answer"] = 302
    with pytest.raises(watchlists.WatchlistError, match="HTTP 302"):
        watchlists.send_webhook(HOOK, "secret", {})
    posted.clear()
    with pytest.raises(watchlists.WatchlistError, match="public internet"):
        watchlists.send_webhook("https://db.internal/hook", "secret", {})
    assert "url" not in posted
