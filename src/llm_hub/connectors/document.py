import httpx

from llm_hub.config import get_settings
from llm_hub.connectors.base import CandidateModel, FetchResult
from llm_hub.connectors.security import validate_official_url


class OfficialDocumentConnector:
    """Monitors official pages without inferring unsupported model facts from prose."""

    parser_version = "official-document-presence-v1"
    monitor_only = True

    def __init__(self, *, url: str, official_domains: list[str]) -> None:
        self.url = url
        self.official_domains = official_domains

    def fetch(self, etag: str | None, last_modified: str | None) -> FetchResult:
        validate_official_url(self.url, self.official_domains)
        headers = {"Accept": "text/html,application/xhtml+xml,application/json;q=0.9"}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        settings = get_settings()
        with httpx.Client(
            timeout=settings.fetch_timeout_seconds,
            follow_redirects=False,
            max_redirects=0,
        ) as client:
            response = client.get(self.url, headers=headers)
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").lower()
            allowed_types = ("text/html", "application/json", "application/xhtml")
            if not any(item in content_type for item in allowed_types):
                raise ValueError("Official document returned an unsupported content type.")
            if len(response.content) > settings.max_fetch_bytes:
                raise ValueError("Source response exceeds configured size limit.")
            return FetchResult(
                body=response.content,
                content_type=content_type,
                etag=response.headers.get("etag"),
                last_modified=response.headers.get("last-modified"),
                status_code=response.status_code,
            )

    def parse(self, result: FetchResult) -> list[CandidateModel]:
        return []
