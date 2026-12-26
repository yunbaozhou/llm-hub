"""Annual subscriptions: the API and MCP ask for a key, the pages stay free."""

import argparse
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from llm_hub import subscriptions
from llm_hub.cli import manage_subscriptions
from llm_hub.config import get_settings
from llm_hub.database import SessionLocal
from llm_hub.i18n import CJK
from llm_hub.models import Subscription

ADMIN = {"X-Admin-Key": "test-admin-key"}
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "tests", "version": "1"},
    },
}


@pytest.fixture
def keyed() -> Iterator[None]:
    """The service as deployed for customers: /v1 and /mcp need a subscription key."""
    settings = get_settings()
    settings.require_api_key = True
    yield
    settings.require_api_key = None


def subscribe(client: TestClient, email: str = "buyer@example.com") -> tuple[str, str]:
    created = client.post(
        "/admin/api/subscriptions", headers=ADMIN, json={"email": email, "name": "Acme"}
    )
    assert created.status_code == 201
    body = created.json()
    return body["subscription"]["id"], body["api_key"]


def move_end(subscription_id: str, days: int) -> None:
    with SessionLocal() as session:
        found = session.get(Subscription, subscription_id)
        assert found
        found.expires_at = datetime.now(UTC) + timedelta(days=days)
        session.commit()


def test_without_a_key_the_api_and_mcp_refuse_and_the_pages_answer(
    client: TestClient, keyed: None
) -> None:
    refused = client.get("/v1/check?model=gpt-4.1")
    assert refused.status_code == 401
    assert refused.json()["error"]["code"] == "unauthorized"
    assert client.get("/v1/catalog", headers={"X-API-Key": "llmhub_unknown"}).status_code == 401
    assert client.post("/mcp", json=INITIALIZE, headers=MCP_HEADERS).status_code == 401
    for page in ("/", "/cost", "/lifecycle", "/models", "/pricing", "/en/pricing"):
        assert client.get(page, headers={"Accept": "text/html"}).status_code == 200, page


def test_a_subscription_runs_for_a_year_and_its_key_opens_the_api_and_mcp(
    client: TestClient, keyed: None
) -> None:
    subscription_id, key = subscribe(client)
    assert key.startswith(subscriptions.KEY_PREFIX)

    answer = client.get("/v1/check?model=gpt-4.1", headers={"X-API-Key": key})
    assert answer.status_code == 200 and answer.json()["found"]
    a_year = (datetime.now(UTC) + timedelta(days=364)).date().isoformat()
    assert answer.headers["X-Subscription-Expires"] > a_year
    # A subscriber's answer is not for a shared cache.
    assert answer.headers["Cache-Control"].startswith("private")
    # The same key as a bearer token, and on the MCP endpoint.
    assert (
        client.get("/v1/strengths", headers={"Authorization": f"Bearer {key}"}).status_code == 200
    )
    started = client.post("/mcp", json=INITIALIZE, headers={**MCP_HEADERS, "X-API-Key": key})
    assert started.status_code == 200

    account = client.get("/v1/subscription", headers={"X-API-Key": key}).json()
    assert account["plan"] == "annual" and account["state"] == "active"
    assert account["days_left"] in (365, 366)
    assert account["requests_today"] >= 3

    listed = client.get("/admin/api/subscriptions", headers=ADMIN).json()["data"]
    mine = next(item for item in listed if item["id"] == subscription_id)
    assert mine["requests_last_30_days"] >= 3 and mine["keys"] == [
        {"prefix": key[:12], "active": True}
    ]
    # The key itself is never listed.
    assert key not in str(listed)


def test_an_ended_subscription_is_refused_until_it_is_renewed(
    client: TestClient, keyed: None
) -> None:
    subscription_id, key = subscribe(client, "lapsed@example.com")
    move_end(subscription_id, -2)

    ended = client.get("/v1/check?model=gpt-4.1", headers={"X-API-Key": key})
    assert ended.status_code == 402
    assert ended.json()["error"]["code"] == "subscription_inactive"
    assert "ended on" in ended.json()["error"]["message"]
    mcp = client.post("/mcp", json=INITIALIZE, headers={**MCP_HEADERS, "X-API-Key": key})
    assert mcp.status_code == 402

    renewed = client.post(f"/admin/api/subscriptions/{subscription_id}/renew", headers=ADMIN)
    summary = renewed.json()["subscription"]
    # A lapsed subscription starts its new year today, not on the day it lapsed.
    assert summary["state"] == "active" and summary["days_left"] in (365, 366)
    assert client.get("/v1/check?model=gpt-4.1", headers={"X-API-Key": key}).status_code == 200


def test_renewing_early_adds_the_year_to_the_time_left(client: TestClient, keyed: None) -> None:
    subscription_id, _ = subscribe(client, "early@example.com")
    move_end(subscription_id, 30)
    renewed = client.post(f"/admin/api/subscriptions/{subscription_id}/renew", headers=ADMIN)
    assert renewed.json()["subscription"]["days_left"] in range(394, 398)


def test_cancelling_stops_access_and_a_new_key_replaces_the_old_one(
    client: TestClient, keyed: None
) -> None:
    subscription_id, key = subscribe(client, "leaving@example.com")
    cancelled = client.post(f"/admin/api/subscriptions/{subscription_id}/cancel", headers=ADMIN)
    assert cancelled.json()["subscription"]["state"] == "cancelled"
    refused = client.get("/v1/strengths", headers={"X-API-Key": key})
    assert refused.status_code == 402 and "cancelled" in refused.json()["error"]["message"]

    client.post(f"/admin/api/subscriptions/{subscription_id}/renew", headers=ADMIN)
    replaced = client.post(f"/admin/api/subscriptions/{subscription_id}/keys", headers=ADMIN)
    new_key = replaced.json()["api_key"]
    assert new_key != key
    assert client.get("/v1/strengths", headers={"X-API-Key": key}).status_code == 401
    assert client.get("/v1/strengths", headers={"X-API-Key": new_key}).status_code == 200


def test_subscriptions_are_managed_with_the_admin_key_only(client: TestClient) -> None:
    assert client.get("/admin/api/subscriptions").status_code == 401
    assert (
        client.post("/admin/api/subscriptions", json={"email": "x@example.com"}).status_code == 401
    )
    wrong = client.post("/admin/api/subscriptions", headers=ADMIN, json={"email": "nobody"})
    assert wrong.status_code == 422
    missing = client.post("/admin/api/subscriptions/none/renew", headers=ADMIN)
    assert missing.status_code == 404


def test_the_command_line_creates_lists_and_renews(
    client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    manage_subscriptions(
        argparse.Namespace(action="create", email="Shell@Example.com", name="CLI", note=None)
    )
    printed = capsys.readouterr().out
    assert "shell@example.com" in printed and subscriptions.KEY_PREFIX in printed
    manage_subscriptions(argparse.Namespace(action="renew", subscription="shell@example.com"))
    assert "active" in capsys.readouterr().out
    manage_subscriptions(argparse.Namespace(action="list"))
    assert "shell@example.com\tactive" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        manage_subscriptions(argparse.Namespace(action="cancel", subscription="nobody@example.com"))


def test_an_open_deployment_needs_no_key_and_says_so(client: TestClient) -> None:
    assert client.get("/v1/check?model=gpt-4.1").status_code == 200
    assert client.get("/v1/subscription").json()["plan"] == "open"


def test_production_asks_for_a_key_unless_told_otherwise() -> None:
    settings = get_settings()
    before = settings.environment
    try:
        settings.environment = "production"
        assert settings.api_key_required
        settings.require_api_key = False
        assert not settings.api_key_required
    finally:
        settings.environment, settings.require_api_key = before, None
    assert not settings.api_key_required


def test_the_pages_explain_the_subscription_in_both_languages(
    client: TestClient, keyed: None
) -> None:
    html = {"Accept": "text/html"}
    for page in ("/", "/developers", "/pricing"):
        chinese = client.get(page, headers=html).text
        english = client.get("/en/" if page == "/" else f"/en{page}", headers=html).text
        assert "X-API-Key" in chinese and "X-API-Key" in english, page
        assert "/pricing" in chinese and "/en/pricing" in english, page
        # The free data files of the static site are not offered by a subscription service.
        assert "api/catalog.json" not in chinese and "api/catalog.json" not in english, page
        body = english.split('id="lang-switch"')[0] + english.split("</header>", 1)[1]
        assert not CJK.search(body), (page, CJK.search(body))
    index = client.get("/llms.txt").text
    assert "X-API-Key" in index and "/pricing" in index and "api/catalog.json" not in index
    # A model page no longer links to the API as if it were free to read.
    model = client.get("/models/openai-gpt-6-2-sol", headers=html).text
    assert "/v1/models/" not in model
