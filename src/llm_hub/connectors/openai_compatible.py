import json
from collections.abc import Callable

import httpx

from llm_hub.config import get_settings
from llm_hub.connectors.base import CandidateModel, FetchResult
from llm_hub.connectors.security import validate_official_url


class OpenAICompatibleConnector:
    parser_version = "openai-compatible-v1"
    monitor_only = False

    def __init__(
        self,
        *,
        provider_slug: str,
        url: str,
        official_domains: list[str],
        api_key: str,
        name_resolver: Callable[[str], str] | None = None,
    ) -> None:
        self.provider_slug = provider_slug
        self.url = url
        self.official_domains = official_domains
        self.api_key = api_key
        self.name_resolver = name_resolver or (lambda value: value)

    def fetch(self, etag: str | None, last_modified: str | None) -> FetchResult:
        validate_official_url(self.url, self.official_domains)
        headers = {"Authorization": f"Bearer {self.api_key}", "Accept": "application/json"}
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
            if len(response.content) > settings.max_fetch_bytes:
                raise ValueError("Source response exceeds configured size limit.")
            return FetchResult(
                body=response.content,
                content_type=response.headers.get("content-type", ""),
                etag=response.headers.get("etag"),
                last_modified=response.headers.get("last-modified"),
                status_code=response.status_code,
            )

    def parse(self, result: FetchResult) -> list[CandidateModel]:
        payload = json.loads(result.body)
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise ValueError("Expected an OpenAI-compatible object containing a data list.")
        candidates: list[CandidateModel] = []
        for record in payload["data"]:
            if not isinstance(record, dict) or not isinstance(record.get("id"), str):
                continue
            model_id = record["id"]
            candidates.append(
                CandidateModel(
                    provider_slug=self.provider_slug,
                    external_id=model_id,
                    display_name=self.name_resolver(model_id),
                    family_name=self.name_resolver(model_id),
                    source_url=self.url,
                    lifecycle_status="active",
                    raw=record,
                )
            )
        return candidates

