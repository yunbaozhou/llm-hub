import importlib.util
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from llm_hub.database import Base
from llm_hub.models import (
    ChangeEvent,
    Channel,
    FieldEvidence,
    ModelFamily,
    ModelVersion,
    Offering,
    OfferingFeature,
    Provider,
)

SCRIPT = Path(__file__).resolve().parents[1] / "docs/data-completeness/official_round3.py"
spec = importlib.util.spec_from_file_location("official_round3", SCRIPT)
assert spec and spec.loader
round3 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(round3)


def test_card_metadata_does_not_infer_input_or_thinking_from_languages() -> None:
    card = "---\nlanguage:\n- en\n- fr\npipeline_tag: text-generation\nlicense: mit\n---\n"
    facts = round3.metadata_facts(card)
    assert ("capability", "multilingual", "language:\n- en\n- fr") in facts
    assert not any(field == "input_modalities" for field, _, _ in facts)
    assert not any(field == "capability" and value == "reasoning" for field, value, _ in facts)
    restricted = round3.metadata_facts(
        card + "This model is not intended to support multilingual use.",
    )
    assert not any(field == "capability" for field, _, _ in restricted)


def test_parameter_table_matches_exact_repository_and_not_example_generation() -> None:
    text = (
        "| Model | #Total Params | #Activated Params | Context |\n"
        "| Other | 671B | 37B | 128K |\n"
        "| Release | 1.6T | 49B | 1M |\n"
        "max_new_tokens=8192\n- Type: Causal Language Model with Vision Encoder\n"
    )
    facts = round3.declaration_facts(text, "Release")
    assert any(field == "total_parameters" and value == 1600000000000 for field, value, _ in facts)
    assert any(field == "active_parameters" and value == 49000000000 for field, value, _ in facts)
    assert not any(field in {"max_output_tokens", "input_modalities"} for field, _, _ in facts)
    unmatched = round3.declaration_facts(text, "Releas")
    assert not any(field == "active_parameters" for field, _, _ in unmatched)


def test_claude_uses_own_default_and_not_comparison_or_batch_beta_limits() -> None:
    text = (
        "Context window: 200K tokens · Max output: 64K tokens\n"
        "| Other model | 1M | 128K |\n"
        "| Max output (Batch API, beta) | 300K tokens |\n"
        "| Input → output | Text and images → text |\n"
    )
    facts = round3.claude_specs(text)
    assert any(field == "max_output_tokens" and value == 64000 for field, value, _ in facts)
    assert any(field == "context_window" and value == 200000 for field, value, _ in facts)


def test_google_does_not_treat_input_limit_as_context_or_preview_as_supported() -> None:
    text = (
        "Input token limit\n1,048,576\nOutput token limit\n65,536 (default), 1M (long decode)\n"
        "Thinking\nNot supported\nFunction calling\nSupported\n"
        "Batch API\nSupported (Preview)\n"
    )
    facts = round3.google_specs(text)
    assert facts == [("offering_feature", "tool_calling", "Function calling\nSupported")]


def test_features_respect_native_binding_existing_status_and_retry() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    importer = round3.load_script("enrich_catalog")
    with Session(engine) as session:
        provider = Provider(slug="example", name="Example", website_url="https://example.com")
        session.add(provider)
        session.flush()
        family = ModelFamily(provider_id=provider.id, slug="example", name="Example")
        native = Channel(
            provider_id=provider.id, slug="native", name="Native", channel_type="native",
        )
        cloud = Channel(provider_id=provider.id, slug="cloud", name="Cloud", channel_type="cloud")
        session.add_all([family, native, cloud])
        session.flush()
        model = ModelVersion(provider_id=provider.id, family_id=family.id, external_id="release",
                             slug="release", display_name="Release", version_name="Release",
                             lifecycle_status="unknown")
        session.add(model)
        session.flush()
        offering = Offering(model_version_id=model.id, channel_id=native.id,
                            api_model_id="api-release", status="unknown")
        session.add_all([offering, Offering(model_version_id=model.id, channel_id=cloud.id,
                                          api_model_id="cloud-only", status="unknown")])
        session.flush()
        fact = {"provider": "example", "model_external_id": "release", "field": "offering_feature",
                "value": "batch", "api_target": "api-release", "quote": "Batch API supported",
                "source_url": "https://example.com/model",
                "verified_at": "2026-10-22T00:00:00+00:00"}
        assert round3.apply_features(session, importer, [fact]) == {"offering_features_added": 1}
        assert round3.retain_evidence(session, importer, [fact]) == 1
        assert round3.apply_features(session, importer, [fact]) == {"feature_unchanged": 1}
        assert round3.retain_evidence(session, importer, [fact]) == 0
        assert round3.apply_features(session, importer, [{**fact, "api_target": "cloud-only"}]) == {
            "feature_native_binding_missing": 1,
        }
        feature = session.scalar(select(OfferingFeature))
        feature.status = "unsupported"
        session.flush()
        assert round3.apply_features(session, importer, [fact]) == {
            "feature_conflicts_preserved": 1,
        }
        assert feature.status == "unsupported"
        assert session.scalar(select(func.count()).select_from(ChangeEvent)) == 1
        assert session.scalar(select(func.count()).select_from(FieldEvidence)) == 1
    engine.dispose()
