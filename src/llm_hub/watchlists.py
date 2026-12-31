"""Watchlists: the models a subscriber uses, and word sent when something changes for them.

A subscriber saves the ids of the models it calls and where to be told: a webhook, the
subscription's email address, or both. ``notify`` (run once a day) reviews each list and
sends a briefing only when there is something that list has not been told yet: a model
newly deprecated or retired, a retirement coming within 30 and then 7 days, a change of
price or status, a clearly better option appearing, a new model from a provider in use.
"""

import hashlib
import hmac
import ipaddress
import json
import secrets
import smtplib
import socket
from collections.abc import Callable
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any
from urllib.parse import unquote, urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from llm_hub import subscriptions
from llm_hub.catalog import engine, recorded
from llm_hub.catalog.intel import IntelService, localize_review
from llm_hub.config import get_settings
from llm_hub.models import ApiKey, Subscription, Watchlist

MAX_MODELS = 100
MAX_ID = 200
WEBHOOK_TIMEOUT = 8.0
# A retirement is announced again when it comes this close (days).
REMINDERS = (30, 7)
SIGNATURE_HEADER = "X-LLM-Hub-Signature"


class WatchlistError(ValueError):
    pass


def subscription_of(session: Session, key_id: str | None) -> Subscription | None:
    key = session.get(ApiKey, key_id) if key_id else None
    return key.subscription if key else None


def for_key(session: Session, key_id: str | None) -> Watchlist | None:
    owner = subscription_of(session, key_id)
    return session.get(Watchlist, owner.id) if owner else None


def check_webhook(url: str) -> str:
    """A webhook must be an https address on the public internet."""
    parsed = urlsplit(url.strip())
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise WatchlistError("A webhook must be an https:// address without credentials in it.")
    if len(url) > 500:
        raise WatchlistError("A webhook address may be at most 500 characters.")
    try:
        found = socket.getaddrinfo(parsed.hostname, parsed.port or 443, type=socket.SOCK_STREAM)
    except OSError as problem:
        raise WatchlistError("The webhook's host name does not resolve.") from problem
    for result in found:
        if not ipaddress.ip_address(result[4][0]).is_global:
            raise WatchlistError("A webhook must be reachable on the public internet.")
    return url.strip()


def save(
    session: Session,
    owner: Subscription,
    models: list[str],
    webhook_url: str | None = None,
    email: bool = False,
    lang: str = "en",
) -> tuple[Watchlist, str | None]:
    """Create or replace a subscription's watchlist. Returns it and, when a webhook was just
    added, the secret its messages are signed with (shown this once)."""
    names = list(dict.fromkeys(name.strip() for name in models if name and name.strip()))
    if not names:
        raise WatchlistError("A watchlist needs at least one model id.")
    if len(names) > MAX_MODELS or any(len(name) > MAX_ID for name in names):
        raise WatchlistError(f"A watchlist holds at most {MAX_MODELS} model ids.")
    if lang not in ("en", "zh"):
        raise WatchlistError("lang is en or zh.")
    address = check_webhook(webhook_url) if webhook_url else None
    current = session.get(Watchlist, owner.id)
    if current is None:
        current = Watchlist(subscription_id=owner.id, told=[])
        session.add(current)
    secret = None
    if address and (current.webhook_url != address or not current.webhook_secret):
        secret = current.webhook_secret = secrets.token_hex(24)
    if not address:
        current.webhook_secret = None
    current.models, current.webhook_url = names, address
    current.email, current.lang = bool(email), lang
    session.commit()
    return current, secret


def remove(session: Session, owner: Subscription) -> bool:
    current = session.get(Watchlist, owner.id)
    if current is None:
        return False
    session.delete(current)
    session.commit()
    return True


def describe(watchlist: Watchlist) -> dict[str, Any]:
    notified = watchlist.last_notified_at
    return {
        "models": list(watchlist.models),
        "webhook_url": watchlist.webhook_url,
        "email": watchlist.email,
        "lang": watchlist.lang,
        "last_notified": subscriptions.as_utc(notified).isoformat(timespec="seconds")
        if notified
        else None,
        "last_error": watchlist.last_error,
    }


def news_keys(review: dict[str, Any]) -> set[str]:
    """One key per thing worth telling once: a state a model is in, or a recorded event."""
    keys = set()
    for item in review["items"]:
        subject = item["model"]["slug"] if item["model"] else item["query"].lower()
        for finding in item["findings"]:
            code = finding["code"]
            if code == "changed":
                keys.add(f"{subject}:changed:{finding['type']}:{finding['date']}")
            elif code == "deprecated":
                left = finding.get("days_left")
                near = [days for days in REMINDERS if left is not None and left <= days]
                keys.add(f"{subject}:deprecated:{min(near) if near else 'far'}")
            elif code in ("successor", "cheaper_peer"):
                keys.add(f"{subject}:{code}:{finding['model']['slug']}")
            else:
                keys.add(f"{subject}:{code}")
    for entry in review["new_models"]:
        keys.add(f"new:{entry['model']['slug']}")
    return keys


def signature(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def send_webhook(url: str, secret: str, payload: dict[str, Any]) -> None:
    """POST the briefing. The address is checked again at send time, and redirects are not
    followed, so a list cannot be pointed at something inside the network later."""
    check_webhook(url)
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "llm-hub-watchlist/1",
        SIGNATURE_HEADER: signature(secret, body),
    }
    with httpx.Client(timeout=WEBHOOK_TIMEOUT, follow_redirects=False) as client:
        response = client.post(url, content=body, headers=headers)
    if response.status_code >= 300:
        raise WatchlistError(f"The webhook answered HTTP {response.status_code}.")


def mail_configured() -> bool:
    settings = get_settings()
    return bool(settings.smtp_url and settings.mail_from)


def send_mail(to: str, subject: str, text: str) -> None:
    settings = get_settings()
    server = urlsplit(settings.smtp_url)
    if server.scheme not in ("smtp", "smtps") or not server.hostname:
        raise WatchlistError("LLM_HUB_SMTP_URL must look like smtp://user:password@host:587.")
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = settings.mail_from, to, subject
    message.set_content(text)
    secure = server.scheme == "smtps"
    connect = smtplib.SMTP_SSL if secure else smtplib.SMTP
    with connect(server.hostname, server.port or (465 if secure else 587), timeout=20) as link:
        if not secure:
            link.starttls()
        if server.username:
            link.login(unquote(server.username), unquote(server.password or ""))
        link.send_message(message)


def as_text(briefing: dict[str, Any], site: str) -> str:
    """The briefing as plain text, for mail."""
    lines = [briefing["headline"], ""]
    for item in briefing["items"]:
        if not item["findings"]:
            continue
        name = item["model"]["name"] if item["model"] else item["query"]
        lines.append(f"{name} ({item['query']})")
        lines += [f"  - {finding['message']}" for finding in item["findings"]]
        lines.append("")
    if briefing["new_models"]:
        lines += [entry["message"] for entry in briefing["new_models"]] + [""]
    lines.append(f"{site}/lifecycle")
    return "\n".join(lines)


def notify(
    session: Session,
    webhook: Callable[[str, str, dict[str, Any]], None] = send_webhook,
    mail: Callable[[str, str, str], None] = send_mail,
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    """Review every active subscription's watchlist and send what it has not been told.

    Returns one report per watchlist that had news: who, how many new items, and how the
    delivery went. A failed delivery is tried again on the next run.
    """
    document = IntelService(session).catalog()
    if recorded.record(session, document):
        document = IntelService(session).catalog()
    site = get_settings().public_base_url.rstrip("/")
    now = datetime.now(UTC)
    reports = []
    rows = session.execute(
        select(Watchlist, Subscription).join(
            Subscription, Subscription.id == Watchlist.subscription_id
        )
    ).all()
    for watchlist, owner in rows:
        if subscriptions.state(owner, now) != "active":
            continue
        wants_mail = watchlist.email and mail_configured()
        if not watchlist.webhook_url and not wants_mail:
            continue
        models, today, changes = document["models"], document["today"], document["changes"]
        keys = news_keys(engine.review(models, list(watchlist.models), today, changes))
        fresh = keys - set(watchlist.told or [])
        if not fresh:
            continue
        since = (
            subscriptions.as_utc(watchlist.last_notified_at).date().isoformat()
            if watchlist.last_notified_at
            else None
        )
        review = engine.review(models, list(watchlist.models), today, changes, since)
        briefing = localize_review(review, watchlist.lang)
        report = {"subscription": owner.id, "email": owner.email, "new": len(fresh), "sent": []}
        problems = []
        if not dry_run:
            if watchlist.webhook_url:
                try:
                    webhook(
                        watchlist.webhook_url,
                        watchlist.webhook_secret or "",
                        {
                            "event": "briefing",
                            "sent_at": now.isoformat(timespec="seconds"),
                            **briefing,
                        },
                    )
                    report["sent"].append("webhook")
                except (WatchlistError, httpx.HTTPError) as problem:
                    problems.append(f"webhook: {problem}"[:300])
            if wants_mail:
                try:
                    mail(owner.email, f"LLM Hub: {briefing['headline']}", as_text(briefing, site))
                    report["sent"].append("email")
                except (WatchlistError, OSError, smtplib.SMTPException) as problem:
                    problems.append(f"email: {type(problem).__name__}"[:300])
            watchlist.last_error = "; ".join(problems) or None
            if report["sent"]:
                watchlist.told = sorted(keys)
                watchlist.last_notified_at = now
            session.commit()
        report["problems"] = problems
        reports.append(report)
    return reports
