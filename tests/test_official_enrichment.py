import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from llm_hub.api.schemas import UseCaseRead
from llm_hub.database import Base
from llm_hub.models import (
    ChangeEvent,
    FieldEvidence,
    ModelCapability,
    ModelFamily,
    ModelVersion,
    Provider,
    Source,
)

SCRIPT = Path(__file__).resolve().parents[1] / "docs/data-completeness/enrich_catalog.py"
spec = importlib.util.spec_from_file_location("official_enrichment", SCRIPT)
assert spec is not None and spec.loader is not None
enrichment = importlib.util.module_from_spec(spec)
spec.loader.exec_module(enrichment)


def test_enrichment_retains_conflicts_and_is_idempotent() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        provider = Provider(slug="example", name="Example", website_url="https://example.com")
        session.add(provider)
        session.flush()
        family = ModelFamily(provider_id=provider.id, slug="example", name="Example")
        session.add(family)
        session.flush()
        model = ModelVersion(
            provider_id=provider.id, family_id=family.id, external_id="release",
            slug="example-release", display_name="Release", version_name="Release",
            context_window=1000, lifecycle_status="unknown",
        )
        session.add(model)
        session.commit()
        fact = {
            "provider": "example", "model_external_id": "release",
            "field": "max_output_tokens", "value": 512,
            "verified_at": "2026-10-22T00:00:00+00:00",
            "source_url": "https://example.com/models/release", "quote": "512 output tokens",
        }
        first = enrichment.apply_facts(session, [fact])
        second = enrichment.apply_facts(session, [fact])
        conflicts: list[dict] = []
        conflict = enrichment.apply_facts(
            session, [{**fact, "field": "context_window", "value": 2000}], conflicts,
        )
        assert first["fields_filled"] == 1
        assert second == {"unchanged": 1}
        assert conflict == {"conflicts_preserved": 1}
        assert conflicts[0]["existing"] == 1000
        assert model.context_window == 1000
        assert model.max_output_tokens == 512
        assert session.scalar(select(func.count()).select_from(FieldEvidence)) == 1
        assert session.scalar(select(func.count()).select_from(ChangeEvent)) == 1
        with pytest.raises(ValueError, match="Unknown model"):
            enrichment.apply_facts(session, [{**fact, "model_external_id": "release-alias"}])
        with pytest.raises(ValueError, match="positive integer"):
            enrichment.apply_facts(session, [{**fact, "value": True}])
        with pytest.raises(ValueError, match="Unsupported use case"):
            enrichment.apply_facts(session, [{**fact, "field": "use_cases", "value": ["invented"]}])
        enrichment.apply_facts(session, [{
            **fact, "field": "use_cases",
            "value": [{"id": "coding", "basis": "provider_declared"}],
        }])
        assert UseCaseRead.model_validate(model.use_cases[0]).id == "coding"
        enrichment.apply_facts(session, [{
            **fact, "field": "capability", "value": "reasoning",
            "source_type": "third_party_catalog", "basis": "editorial",
        }])
        capability = session.scalar(select(ModelCapability))
        source = session.get(Source, capability.source_id)
        assert capability.basis == "editorial"
        assert source.source_type == "third_party_catalog"
        assert source.official_domains == []
        assert source.enabled is False
        evidence = session.scalar(select(FieldEvidence).where(
            FieldEvidence.source_id == source.id,
        ))
        assert evidence.confidence == "medium"
    engine.dispose()
