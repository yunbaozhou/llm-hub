import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from llm_hub.database import Base
from llm_hub.models import ChangeEvent, Channel, ModelFamily, ModelVersion, Offering, Provider

SCRIPT = Path(__file__).resolve().parents[1] / "docs/data-completeness/cross_catalogs.py"
spec = importlib.util.spec_from_file_location("cross_catalogs", SCRIPT)
assert spec is not None and spec.loader is not None
catalogs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(catalogs)


def test_canonical_alias_cannot_enrich_an_older_release() -> None:
    dev = {"deepseek": {"models": {
        "deepseek-v4-flash": {
            "canonical_model_id": "deepseek/deepseek-v4.1-flash-1017",
            "limit": {"output": 393216},
        },
    }}}
    assert catalogs.candidates("deepseek", "deepseek-v4-flash", dev, {"data": []}, {}) == []
    rows = catalogs.candidates("deepseek", "deepseek-v4.1-flash-1017", dev, {"data": []}, {})
    assert len(rows) == 1


def test_aggregator_limit_and_other_vendor_are_not_native_facts() -> None:
    router = {"data": [{
        "id": "deepseek/exact-release", "context_length": 1000,
        "top_provider": {"max_completion_tokens": 100},
        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
    }]}
    lite = {"exact-release": {"litellm_provider": "openai", "max_output_tokens": 200}}
    rows = catalogs.candidates("deepseek", "exact-release", {}, router, lite)
    assert len(rows) == 1
    assert "max_output_tokens" not in rows[0]["values"]
    assert "context_window" not in rows[0]["values"]


def test_api_discovery_preserves_ownership_and_unknown_service_status() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        provider = Provider(slug="example", name="Example", website_url="https://example.com")
        session.add(provider)
        session.flush()
        family = ModelFamily(provider_id=provider.id, slug="example", name="Example")
        channel = Channel(provider_id=provider.id, slug="example-native", name="Native")
        session.add_all([family, channel])
        session.flush()
        versions = [ModelVersion(
            provider_id=provider.id, family_id=family.id, external_id=name,
            slug=name, display_name=name, version_name=name, lifecycle_status="unknown",
        ) for name in ("old", "new")]
        session.add_all(versions)
        session.flush()
        session.add(Offering(
            model_version_id=versions[0].id, channel_id=channel.id,
            api_model_id="alias", status="active",
        ))
        session.commit()
        fact = {
            "provider": "example", "model_external_id": "new", "value": "alias",
            "source_url": "https://models.dev/api.json",
        }
        assert catalogs.apply_api_ids(session, [fact]) == {"api_binding_conflicts_preserved": 1}
        fact["value"] = "new-callable-id"
        assert catalogs.apply_api_ids(session, [fact]) == {"api_ids_added": 1}
        assert catalogs.apply_api_ids(session, [fact]) == {"api_unchanged": 1}
        offering = session.scalar(select(Offering).where(Offering.api_model_id == fact["value"]))
        assert offering.status == "unknown"
        assert offering.id_type == "channel"
        assert offering.valid_from is None
        assert session.scalar(select(func.count()).select_from(ChangeEvent)) == 1
    engine.dispose()


def test_disagreement_blocks_field_and_one_catalog_is_insufficient(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    dev = {"deepseek": {"models": {"release": {
        "reasoning": False, "modalities": {"input": ["image"], "output": ["text"]},
    }}}}
    router = {"data": [{
        "id": "deepseek/release", "supported_parameters": ["reasoning"],
        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
    }]}
    manifest = {name: {"url": "https://example.com/" + name,
                       "fetched_at": "2026-10-22T00:00:00+00:00"}
                for name in ("models-dev", "openrouter")}
    monkeypatch.setattr(catalogs, "load_catalogs", lambda: (dev, router, {}, manifest))
    with Session(engine) as session:
        provider = Provider(slug="deepseek", name="DeepSeek", website_url="https://deepseek.com")
        session.add(provider)
        session.flush()
        family = ModelFamily(provider_id=provider.id, slug="family", name="Family")
        session.add(family)
        session.flush()
        session.add(ModelVersion(
            provider_id=provider.id, family_id=family.id, external_id="release", slug="release",
            display_name="Release", version_name="Release", lifecycle_status="unknown",
        ))
        session.flush()
        facts, review = catalogs.build_facts(session)
        assert {fact["field"] for fact in facts} == {"output_modalities", "model_type"}
        assert {item["field"] for item in review["disagreements"]} == {
            "reasoning", "input_modalities",
        }
        router["data"] = []
        facts, _ = catalogs.build_facts(session)
        assert facts == []
    engine.dispose()
