import hashlib
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from threading import Lock

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from llm_hub.config import get_settings
from llm_hub.database import get_session
from llm_hub.models import ApiKey


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode()).hexdigest()


def require_api_key(
    request: Request,
    x_api_key: str | None = Header(default=None),
    session: Session = Depends(get_session),
) -> ApiKey | None:
    settings = get_settings()
    if not settings.require_api_key:
        return None
    if not x_api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API key required")
    key = session.scalar(
        select(ApiKey).where(
            ApiKey.key_hash == hash_api_key(x_api_key), ApiKey.is_active.is_(True)
        )
    )
    if not key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")
    key.last_used_at = datetime.now(timezone.utc)
    session.commit()
    request.state.api_key_id = key.id
    request.state.api_key_rate_limit = key.requests_per_minute
    return key


class RateLimiter:
    def __init__(self) -> None:
        self._requests: dict[str, deque[datetime]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, identity: str, limit: int) -> int:
        now = datetime.now(timezone.utc)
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

