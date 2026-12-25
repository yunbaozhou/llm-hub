from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from llm_hub.api.security import hash_api_key
from llm_hub.connectors.security import UnsafeSourceUrl, validate_official_url


def test_content_security_policy_allows_every_provider_logo_source(
    client: TestClient,
) -> None:
    policy = client.get("/").headers["content-security-policy"]
    providers = client.get("/v1/providers", params={"limit": 50}).json()["data"]

    assert "img-src 'self' data: https://cdn.simpleicons.org" in policy
    assert "img-src https:" not in policy
    for provider in providers:
        logo = urlsplit(provider["logo_url"])
        if logo.scheme:
            assert f"{logo.scheme}://{logo.netloc}" in policy
        else:
            # A local file, or none at all: pages then show the provider's initial.
            assert not provider["logo_url"] or provider["logo_url"].startswith(
                "/static/provider-logos/"
            )


def test_api_keys_are_one_way_hashed() -> None:
    raw = "llmh_live_example"
    digest = hash_api_key(raw)
    assert raw not in digest
    assert len(digest) == 64


@pytest.mark.parametrize(
    "url",
    [
        "http://api.openai.com/v1/models",
        "https://evil.example/v1/models",
        "https://openai.com.evil.example/v1/models",
    ],
)
def test_source_url_must_use_https_and_registered_domain(url: str) -> None:
    with pytest.raises(UnsafeSourceUrl):
        validate_official_url(url, ["openai.com"])

