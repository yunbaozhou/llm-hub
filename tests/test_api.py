from datetime import UTC, date, datetime
from decimal import Decimal
from urllib.parse import urlparse

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from llm_hub.catalog.flagships import load_flagship_files
from llm_hub.database import SessionLocal
from llm_hub.models import (
    ModelVersion,
    Offering,
    OfferingPriceSchedule,
    OfferingPriceTier,
    Provider,
    Source,
)
from llm_hub.seed import ADDITIONAL_MODELS, PROVIDERS, VERIFIED_AT, seed_catalog


def test_home_page_picks_models_by_task(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "直接给你答案" in response.text
    assert 'id="desk-form"' in response.text
    # The service keeps the catalog: a page carries a token for its queries, not a data address.
    assert 'data-token="' in response.text and "data-catalog" not in response.text

    picked = client.get("/", params={"strength": ["coding", "agentic"]})
    assert picked.status_code == 200
    assert "代码工程 + 长程智能体" in picked.text
    assert "claude-opus-5-6" in picked.text
    assert "style=" not in picked.text  # the page CSP forbids inline styles


def test_providers_index_page(client: TestClient) -> None:
    response = client.get("/providers")
    assert response.status_code == 200
    assert 'class="makers"' in response.text
    assert "/providers/openai" in response.text


def test_developers_page_documents_api_and_mcp(client: TestClient) -> None:
    response = client.get("/developers")
    assert response.status_code == 200
    assert "recommend_models" in response.text
    assert "/v1/recommendations" in response.text
    assert 'id="console-form"' in response.text

    for legacy_path in ("/api", "/docs/api"):
        redirect = client.get(legacy_path, follow_redirects=False)
        assert redirect.status_code == 307
        assert redirect.headers["location"] == "/developers"


def test_provider_catalog_covers_global_vendors(client: TestClient) -> None:
    response = client.get("/v1/providers", params={"limit": 50})
    assert response.status_code == 200
    payload = response.json()
    # New providers arrive with new data files; the count only has a floor.
    assert len(payload["data"]) >= 25
    slugs = {provider["slug"] for provider in payload["data"]}
    assert {
        "openai",
        "anthropic",
        "google",
        "meta",
        "deepseek",
        "tencent",
        "bytedance",
        "moonshot-ai",
        "ibm",
        "tii",
        "lg-ai-research",
    } <= slugs
    # A logo is a local file, an allowed remote icon, or absent (pages then show an initial).
    assert all(
        not provider["logo_url"]
        or provider["logo_url"].startswith(("/static/provider-logos/", "https://"))
        for provider in payload["data"]
    )
    assert all(provider["description"] for provider in payload["data"])


FLAGSHIP_COUNT = sum(len(item["models"]) for item in load_flagship_files())


def test_bootstrap_catalog_has_versions_and_is_idempotent(client: TestClient) -> None:
    with SessionLocal() as session:
        provider_count = session.scalar(select(func.count()).select_from(Provider))
        version_count = session.scalar(select(func.count()).select_from(ModelVersion))
        # Floors, not exact counts: a data file may add a provider, or describe a model
        # the seed already holds, in which case the record is updated in place.
        assert provider_count >= 25
        assert FLAGSHIP_COUNT <= version_count <= (
            len(PROVIDERS) + len(ADDITIONAL_MODELS) + FLAGSHIP_COUNT
        )

        seed_catalog(session)

        assert session.scalar(select(func.count()).select_from(Provider)) == provider_count
        assert session.scalar(select(func.count()).select_from(ModelVersion)) == version_count


def test_bootstrap_facts_use_registered_official_domains() -> None:
    providers = {item["slug"]: item for item in PROVIDERS}
    models = [*PROVIDERS, *ADDITIONAL_MODELS]

    for provider in PROVIDERS:
        hostname = (urlparse(provider["source"]).hostname or "").lower()
        assert any(
            hostname == domain or hostname.endswith(f".{domain}") for domain in provider["domains"]
        )

    for model in models:
        provider = providers[model.get("provider", model.get("slug"))]
        assert date.fromisoformat(model["release_date"]) <= VERIFIED_AT.date()
        assert provider["source"].startswith("https://")


def test_provider_has_dedicated_api_and_page(client: TestClient) -> None:
    detail = client.get("/v1/providers/openai")
    assert detail.status_code == 200
    payload = detail.json()
    assert payload["slug"] == "openai"
    assert payload["logo_url"] == "/static/provider-logos/openai.svg"
    assert payload["description"].startswith("ChatGPT 与 GPT 系列的开发者")
    assert payload["models"][0]["provider"]["slug"] == "openai"
    assert payload["models"][0]["provider"]["logo_url"] == payload["logo_url"]
    assert payload["sources"][0]["url"].startswith("https://")

    logo = client.get(payload["logo_url"])
    assert logo.status_code == 200
    assert logo.headers["content-type"] == "image/svg+xml"

    page = client.get("/providers/openai")
    assert page.status_code == 200
    assert "当前模型" in page.text
    assert "历史记录" in page.text
    assert "/models/openai-gpt-6-2-sol" in page.text


def test_unknown_provider_returns_not_found(client: TestClient) -> None:
    response = client.get("/v1/providers/not-a-provider")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_model_filter_and_detail_preserve_evidence(client: TestClient) -> None:
    response = client.get(
        "/v1/model-versions",
        params={"provider": "openai", "offering_feature": "tool_calling"},
    )
    assert response.status_code == 200
    model = next(item for item in response.json()["data"] if item["display_name"] == "GPT-4.1")
    assert model["provider"]["slug"] == "openai"
    assert model["provider"]["logo_url"] == "/static/provider-logos/openai.svg"
    assert model["capabilities"] == []
    assert model["offerings"][0]["api_model_id"] == "gpt-4.1"
    assert model["offerings"][0]["features"][0]["basis"] == "provider_declared"
    assert model["input_modalities"] == ["text", "image"]
    assert model["output_modalities"] == ["text"]
    assert model["limits"]["context_window"] == 1_047_576
    assert model["parameters"] == {"total": None, "active": None}
    # A price here is optional, but one that is recorded names its currency.
    assert all(schedule["currency"] for schedule in model["offerings"][0]["pricing"])
    assert model["distribution"]["weight_access"] == "unknown"

    detail = client.get(f"/v1/model-versions/{model['id']}")
    assert detail.status_code == 200
    assert {item["field_name"] for item in detail.json()["evidence"]} >= {
        "release_date",
        "api_model_id",
        "lifecycle_status",
    }


def test_model_detail_exposes_temporal_offering_pricing(client: TestClient) -> None:
    with SessionLocal() as session:
        model = session.scalar(
            select(ModelVersion).where(ModelVersion.external_id == "gpt-4.1")
        )
        assert model is not None
        offering = session.scalar(
            select(Offering).where(Offering.model_version_id == model.id)
        )
        source = session.scalar(
            select(Source).where(Source.provider_id == model.provider_id)
        )
        assert offering is not None and source is not None
        schedule = OfferingPriceSchedule(
            offering_id=offering.id,
            source_id=source.id,
            currency="USD",
            unit_tokens=1_000_000,
            effective_from=datetime(2026, 10, 20, tzinfo=UTC),
            verified_at=datetime(2026, 10, 20, tzinfo=UTC),
        )
        schedule.tiers.append(
            OfferingPriceTier(
                position=0,
                name="default",
                conditions={},
                input_rate=Decimal("2.00"),
                cached_input_rate=Decimal("0.50"),
                output_rate=Decimal("8.00"),
            )
        )
        session.add(schedule)
        session.commit()
        schedule_id = schedule.id
        model_id = model.id

    response = client.get(f"/v1/model-versions/{model_id}")
    assert response.status_code == 200
    pricing = response.json()["offerings"][0]["pricing"][0]
    assert pricing["id"] == schedule_id
    assert pricing["unit_tokens"] == 1_000_000
    assert pricing["tiers"][0]["input_rate"] == "2.00000000"
    assert pricing["tiers"][0]["cached_input_rate"] == "0.50000000"
    assert pricing["tiers"][0]["output_rate"] == "8.00000000"

    with SessionLocal() as session:
        persisted = session.get(OfferingPriceSchedule, schedule_id)
        assert persisted is not None
        session.delete(persisted)
        session.commit()


def test_model_dimensions_are_independently_filterable(client: TestClient) -> None:
    response = client.get(
        "/v1/model-versions",
        params={
            "capability": "reasoning",
            "input_modality": "image",
            "model_type": "generative",
        },
    )
    assert response.status_code == 200
    assert response.json()["data"]
    assert all(
        any(item["id"] == "reasoning" for item in model["capabilities"])
        and "image" in model["input_modalities"]
        for model in response.json()["data"]
    )

    open_weight = client.get("/v1/model-versions", params={"weight_access": "open"})
    assert open_weight.status_code == 200
    assert open_weight.json()["data"]
    assert all(
        model["distribution"]["weight_access"] == "open" for model in open_weight.json()["data"]
    )


def test_unknown_capability_is_rejected(client: TestClient) -> None:
    response = client.get("/v1/model-versions", params={"capability": "magic"})
    assert response.status_code == 422
    assert "Unsupported model capability" in response.json()["error"]["message"]


def test_openapi_exposes_separate_dimension_filters(client: TestClient) -> None:
    response = client.get("/v1/openapi.json")
    assert response.status_code == 200
    parameters = response.json()["paths"]["/v1/model-versions"]["get"]["parameters"]
    names = {parameter["name"] for parameter in parameters}
    assert {
        "model_type",
        "capability",
        "offering_feature",
        "input_modality",
        "output_modality",
        "use_case",
        "weight_access",
    } <= names


def test_seek_cursor_returns_distinct_pages(client: TestClient) -> None:
    first = client.get("/v1/providers", params={"limit": 2}).json()
    assert first["page"]["has_more"] is True
    second = client.get(
        "/v1/providers",
        params={"limit": 2, "cursor": first["page"]["next_cursor"]},
    ).json()
    first_ids = {item["id"] for item in first["data"]}
    second_ids = {item["id"] for item in second["data"]}
    assert first_ids.isdisjoint(second_ids)


def test_invalid_cursor_uses_stable_error_envelope(client: TestClient) -> None:
    response = client.get("/v1/providers", params={"cursor": "not-a-cursor"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_cursor"
    assert response.json()["error"]["request_id"].startswith("req_")


def test_changes_endpoint_is_incremental(client: TestClient) -> None:
    response = client.get("/v1/changes", params={"limit": 5})
    assert response.status_code == 200
    assert response.json()["data"]
    assert {item["event_type"] for item in response.json()["data"]} <= {
        "model_discovered",
        "lifecycle_changed",
    }
    discovered = client.get("/v1/changes", params={"event_type": "model_discovered", "limit": 5})
    assert all(item["event_type"] == "model_discovered" for item in discovered.json()["data"])


def test_successful_api_responses_support_conditional_etags(client: TestClient) -> None:
    first = client.get("/v1/health")
    assert first.status_code == 200
    assert first.headers["etag"]
    second = client.get("/v1/health", headers={"If-None-Match": first.headers["etag"]})
    assert second.status_code == 304
    assert second.content == b""
