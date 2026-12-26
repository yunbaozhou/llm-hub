"""Annual subscriptions to the API and the MCP endpoint.

There is one plan: a year of access, paid up front. A subscription owns its API keys;
a key works while the subscription is neither expired nor cancelled. Payment happens
outside this service: the owner records it by creating or renewing a subscription
(``llm-hub subscription ...`` or the admin API), which is also when the key is shown.
"""

import hashlib
import secrets
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from llm_hub.config import get_settings
from llm_hub.models import ApiKey, ApiUsage, Subscription

KEY_PREFIX = "llmhub_"
PLAN = "annual"


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode()).hexdigest()


def as_utc(value: datetime) -> datetime:
    """SQLite hands timestamps back without a zone; they are stored in UTC."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def a_year_after(moment: datetime) -> datetime:
    try:
        return moment.replace(year=moment.year + 1)
    except ValueError:  # 29 February
        return moment.replace(year=moment.year + 1, day=28)


def state(subscription: Subscription, now: datetime | None = None) -> str:
    """``active``, ``expired`` or ``cancelled``."""
    if subscription.cancelled_at is not None:
        return "cancelled"
    return "expired" if as_utc(subscription.expires_at) <= (now or datetime.now(UTC)) else "active"


def _new_key(session: Session, subscription: Subscription) -> str:
    raw_key = KEY_PREFIX + secrets.token_urlsafe(32)
    session.add(
        ApiKey(
            name=subscription.email,
            key_prefix=raw_key[:12],
            key_hash=hash_api_key(raw_key),
            requests_per_minute=get_settings().rate_limit_per_minute,
            subscription=subscription,
        )
    )
    return raw_key


def create(
    session: Session, email: str, name: str = "", note: str | None = None
) -> tuple[Subscription, str]:
    """Start a year of access. Returns the subscription and its key, shown this once."""
    email = email.strip().lower()
    if "@" not in email or len(email) > 254:
        raise ValueError("A subscription needs the customer's email address.")
    now = datetime.now(UTC)
    subscription = Subscription(
        email=email,
        name=name.strip(),
        plan=PLAN,
        starts_at=now,
        expires_at=a_year_after(now),
        note=note,
    )
    session.add(subscription)
    raw_key = _new_key(session, subscription)
    session.commit()
    return subscription, raw_key


def renew(session: Session, subscription: Subscription) -> Subscription:
    """Add a year: from the current end while it is running, from today once it has
    lapsed or was cancelled (a cancellation gives up the time that was left)."""
    now = datetime.now(UTC)
    running = state(subscription, now) == "active"
    subscription.expires_at = a_year_after(as_utc(subscription.expires_at) if running else now)
    subscription.cancelled_at = None
    session.commit()
    return subscription


def cancel(session: Session, subscription: Subscription) -> Subscription:
    subscription.cancelled_at = datetime.now(UTC)
    session.commit()
    return subscription


def replace_key(session: Session, subscription: Subscription) -> str:
    """Issue a new key and switch off the earlier ones (a leaked or lost key)."""
    for key in subscription.keys:
        key.is_active = False
    raw_key = _new_key(session, subscription)
    session.commit()
    return raw_key


def find(session: Session, reference: str) -> Subscription | None:
    """By id, or by email (the most recent one for that address)."""
    found = session.get(Subscription, reference)
    if found:
        return found
    return session.scalar(
        select(Subscription)
        .where(Subscription.email == reference.strip().lower())
        .order_by(Subscription.created_at.desc())
    )


def authenticate(session: Session, raw_key: str | None) -> tuple[ApiKey | None, str | None]:
    """The key behind a request, or why it is refused: ``invalid``, ``expired``, ``cancelled``.

    A key without a subscription (the bootstrap key) never expires. A request that gets
    through is counted for the day.
    """
    if not raw_key:
        return None, "invalid"
    key = session.scalar(
        select(ApiKey).where(ApiKey.key_hash == hash_api_key(raw_key), ApiKey.is_active.is_(True))
    )
    if key is None:
        return None, "invalid"
    now = datetime.now(UTC)
    if key.subscription is not None:
        current = state(key.subscription, now)
        if current != "active":
            return key, current
    key.last_used_at = now
    usage = session.get(ApiUsage, (key.id, now.date()))
    if usage is None:
        session.add(ApiUsage(key_id=key.id, day=now.date(), requests=1))
    else:
        usage.requests += 1
    session.commit()
    return key, None


def refusal(key: ApiKey | None, reason: str) -> tuple[int, str]:
    """Status code and message for a refused request."""
    if reason == "invalid" or key is None or key.subscription is None:
        return 401, "A valid API key is required. Send it in the X-API-Key header."
    ended = as_utc(key.subscription.expires_at).date().isoformat()
    if reason == "cancelled":
        return 402, "This subscription was cancelled. Renew it to keep using the API."
    return 402, f"This subscription ended on {ended}. Renew it to keep using the API."


def requests_since(session: Session, key_ids: list[str], since: date) -> int:
    if not key_ids:
        return 0
    return int(
        session.scalar(
            select(func.coalesce(func.sum(ApiUsage.requests), 0)).where(
                ApiUsage.key_id.in_(key_ids), ApiUsage.day >= since
            )
        )
        or 0
    )


def describe(session: Session, subscription: Subscription) -> dict[str, Any]:
    """A subscription as the admin API and the command line show it. Never the key itself."""
    now = datetime.now(UTC)
    expires = as_utc(subscription.expires_at)
    key_ids = [key.id for key in subscription.keys]
    used = [as_utc(key.last_used_at) for key in subscription.keys if key.last_used_at]
    return {
        "id": subscription.id,
        "email": subscription.email,
        "name": subscription.name,
        "plan": subscription.plan,
        "state": state(subscription, now),
        "starts": as_utc(subscription.starts_at).date().isoformat(),
        "expires": expires.date().isoformat(),
        "days_left": max((expires.date() - now.date()).days, 0),
        "note": subscription.note,
        "keys": [
            {"prefix": key.key_prefix, "active": key.is_active}
            for key in sorted(subscription.keys, key=lambda item: as_utc(item.created_at))
        ],
        "last_used": max(used).date().isoformat() if used else None,
        "requests_last_30_days": requests_since(session, key_ids, now.date() - timedelta(days=30)),
    }


def account(session: Session, key: ApiKey | None) -> dict[str, Any]:
    """What a caller learns about its own access (``GET /v1/subscription``)."""
    today = datetime.now(UTC).date()
    if key is None:
        return {"plan": "open", "state": "active", "expires": None, "days_left": None}
    usage = {
        "requests_today": requests_since(session, [key.id], today),
        "requests_last_30_days": requests_since(session, [key.id], today - timedelta(days=30)),
        "requests_per_minute": key.requests_per_minute,
    }
    if key.subscription is None:
        return {"plan": "internal", "state": "active", "expires": None, "days_left": None, **usage}
    summary = describe(session, key.subscription)
    return {
        "plan": summary["plan"],
        "state": summary["state"],
        "starts": summary["starts"],
        "expires": summary["expires"],
        "days_left": summary["days_left"],
        **usage,
    }
