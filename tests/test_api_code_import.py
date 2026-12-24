import json
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from llm_hub.database import Base
from llm_hub.models import (
    Channel,
    FieldEvidence,
    ModelCapability,
    ModelFamily,
    ModelVersion,
    Offering,
    OfferingFeature,
    OfferingPriceSchedule,
    Provider,
    Source,
)
from llm_hub.pipeline.api_code_import import import_api_codes


def test_official_api_code_import_is_idempotent(tmp_path: Path) -> None:
    records = tmp_path / "codes.json"
    records.write_text(
        json.dumps(
            {
                "records": [
                    {
                        "provider": "example",
                        "model_external_id": "release-slug",
                        "display_name": "Example 1.0",
                        "api_model_id": "example-1-0",
                        "id_type": "fixed",
                        "status": "active",
                        "source_url": "https://example.com/docs/models",
                        "input_modalities": ["text", "image"],
                        "output_modalities": ["text"],
                        "context_window": 128000,
                        "max_output_tokens": 8192,
                        "license_name": "Apache-2.0",
                        "capabilities": ["reasoning", "multilingual"],
                        "offering_features": ["tool_calling", "structured_output"],
                        "use_cases": ["coding", "vision_understanding"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        provider = Provider(slug="example", name="Example", website_url="https://example.com")
        session.add(provider)
        session.flush()
        family = ModelFamily(provider_id=provider.id, slug="example", name="Example")
        channel = Channel(
            provider_id=provider.id,
            slug="example-native",
            name="Example API",
            channel_type="native",
        )
        session.add_all([family, channel])
        session.flush()
        session.add(
            ModelVersion(
                provider_id=provider.id,
                family_id=family.id,
                external_id="release-slug",
                slug="example-release-slug",
                display_name="Example 1.0",
                version_name="Example 1.0",
                lifecycle_status="unknown",
                model_type="unknown",
                weight_access="unknown",
                use_cases=[],
                confidence="medium",
            )
        )
        session.commit()

        first = import_api_codes(session, records)
        second = import_api_codes(session, records)

        offering = session.scalar(select(Offering))
        assert (first.created, second.updated) == (1, 1)
        assert offering is not None
        assert offering.api_model_id == "example-1-0"
        assert offering.id_type == "fixed"
        assert offering.model_version.input_modalities == ["text", "image"]
        assert offering.model_version.output_modalities == ["text"]
        assert offering.model_version.context_window == 128000
        assert offering.model_version.max_output_tokens == 8192
        assert offering.model_version.license_name == "Apache-2.0"
        assert offering.model_version.use_cases == [
            {"id": "coding", "basis": "provider_declared"},
            {"id": "vision_understanding", "basis": "provider_declared"},
        ]
        assert session.scalar(select(func.count()).select_from(Offering)) == 1
        assert session.scalar(select(func.count()).select_from(FieldEvidence)) == 7
        assert session.scalar(select(func.count()).select_from(ModelCapability)) == 2
        assert session.scalar(select(func.count()).select_from(OfferingFeature)) == 2
    engine.dispose()


def test_import_replaces_tracker_slug_and_moves_price(tmp_path: Path) -> None:
    records = tmp_path / "codes.json"
    records.write_text(
        json.dumps(
            {
                "records": [
                    {
                        "provider": "example",
                        "model_external_id": "release-slug",
                        "display_name": "Example 1.0",
                        "api_model_id": "callable-code",
                        "id_type": "alias",
                        "status": "active",
                        "source_url": "https://example.com/docs/models",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        provider = Provider(slug="example", name="Example", website_url="https://example.com")
        session.add(provider)
        session.flush()
        family = ModelFamily(provider_id=provider.id, slug="example", name="Example")
        channel = Channel(
            provider_id=provider.id,
            slug="example-native",
            name="Example API",
            channel_type="native",
        )
        session.add_all([family, channel])
        session.flush()
        version = ModelVersion(
            provider_id=provider.id,
            family_id=family.id,
            external_id="release-slug",
            slug="example-release-slug",
            display_name="Example 1.0",
            version_name="Example 1.0",
            lifecycle_status="unknown",
            model_type="unknown",
            weight_access="unknown",
            use_cases=[],
            confidence="medium",
        )
        source = Source(
            provider_id=provider.id,
            slug="tracker-price-example",
            name="Tracker price",
            source_type="pricing",
            url="https://example.com/pricing",
            official_domains=["example.com"],
            adapter="airelease_snapshot_pricing",
        )
        session.add_all([version, source])
        session.flush()
        placeholder = Offering(
            model_version_id=version.id,
            channel_id=channel.id,
            api_model_id="release-slug",
            id_type="channel",
            status="unknown",
        )
        session.add(placeholder)
        session.flush()
        session.add(
            OfferingPriceSchedule(
                offering_id=placeholder.id,
                source_id=source.id,
                currency="USD",
                unit_tokens=1_000_000,
            )
        )
        session.commit()

        stats = import_api_codes(session, records)

        offering = session.scalar(select(Offering))
        schedule = session.scalar(select(OfferingPriceSchedule))
        assert (stats.created, stats.prices_moved, stats.removed_unverified) == (1, 1, 1)
        assert offering is not None and offering.api_model_id == "callable-code"
        assert schedule is not None and schedule.offering_id == offering.id
        assert session.scalar(select(func.count()).select_from(Offering)) == 1
    engine.dispose()


def test_price_stays_on_first_official_code_when_model_has_aliases(tmp_path: Path) -> None:
    records = tmp_path / "codes.json"
    common = {
        "provider": "example",
        "model_external_id": "release-slug",
        "display_name": "Example 1.0",
        "status": "active",
        "source_url": "https://example.com/docs/models",
    }
    records.write_text(
        json.dumps(
            {
                "records": [
                    {**common, "api_model_id": "preferred-code", "id_type": "fixed"},
                    {**common, "api_model_id": "moving-alias", "id_type": "alias"},
                ]
            }
        ),
        encoding="utf-8",
    )
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        provider = Provider(slug="example", name="Example", website_url="https://example.com")
        session.add(provider)
        session.flush()
        family = ModelFamily(provider_id=provider.id, slug="example", name="Example")
        channel = Channel(
            provider_id=provider.id,
            slug="example-native",
            name="Example API",
            channel_type="native",
        )
        session.add_all([family, channel])
        session.flush()
        version = ModelVersion(
            provider_id=provider.id,
            family_id=family.id,
            external_id="release-slug",
            slug="example-release-slug",
            display_name="Example 1.0",
            version_name="Example 1.0",
            lifecycle_status="unknown",
            model_type="unknown",
            weight_access="unknown",
            use_cases=[],
            confidence="medium",
        )
        source = Source(
            provider_id=provider.id,
            slug="tracker-price-example",
            name="Tracker price",
            source_type="pricing",
            url="https://example.com/pricing",
            official_domains=["example.com"],
            adapter="airelease_snapshot_pricing",
        )
        session.add_all([version, source])
        session.flush()
        placeholder = Offering(
            model_version_id=version.id,
            channel_id=channel.id,
            api_model_id="release-slug",
            id_type="channel",
            status="unknown",
        )
        session.add(placeholder)
        session.flush()
        session.add(
            OfferingPriceSchedule(
                offering_id=placeholder.id,
                source_id=source.id,
                currency="USD",
                unit_tokens=1_000_000,
            )
        )
        session.commit()

        first = import_api_codes(session, records)
        second = import_api_codes(session, records)

        schedule = session.scalar(select(OfferingPriceSchedule))
        assert schedule is not None
        assert schedule.offering.api_model_id == "preferred-code"
        assert (first.prices_moved, second.prices_moved) == (1, 0)
    engine.dispose()
