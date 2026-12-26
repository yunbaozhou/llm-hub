from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from threading import Lock

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from llm_hub import subscriptions
from llm_hub.config import get_settings
from llm_hub.database import get_session
from llm_hub.models import ApiKey
from llm_hub.subscriptions import hash_api_key

__all__ = ["hash_api_key", "rate_limiter", "require_api_key"]


def require_api_key(
    request: Request,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    session: Session = Depends(get_session),
) -> ApiKey | None:
    """The subscription key behind a /v1 request. Open when the service does not require one."""
    settings = get_settings()
    if not settings.api_key_required:
        return None
    raw_key = x_api_key or (authorization or "").removeprefix("Bearer ").strip() or None
    key, reason = subscriptions.authenticate(session, raw_key)
    if reason:
        status_code, message = subscriptions.refusal(key, reason)
        raise HTTPException(status_code=status_code, detail=message)
    assert key is not None
    request.state.api_key_id = key.id
    request.state.api_key_rate_limit = key.requests_per_minute
    if key.subscription is not None:
        request.state.subscription_expires = (
            subscriptions.as_utc(key.subscription.expires_at).date().isoformat()
        )
    return key


class RateLimiter:
    def __init__(self) -> None:
        self._requests: dict[str, deque[datetime]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, identity: str, limit: int) -> int:
        now = datetime.now(UTC)
        cutoff = now - timedelta(minutes=1)
        with self._lock:
            entries = self._requests[identity]
            while entries and entries[0] < cutoff:
                entries.popleft()
            if len(entries) >= limit:
                raise HTTPException(status_code=429, detail="Rate limit exceeded")
            entries.append(now)
            return max(0, limit - len(entries))


rate_limiter = RateLimiter()
