from datetime import date

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from llm_hub.connectors.base import CandidateAssessment, CandidateModel
from llm_hub.database import Base
from llm_hub.models import ChangeEvent, Provider, Source
from llm_hub.pipeline.publisher import Publisher
from llm_hub.pipeline.validation import validate_batch, validate_candidate


def test_empty_batch_is_quarantined_instead_of_removing_records() -> None:
    issues = validate_batch([], previous_count=28)
    assert issues
    assert "empty result" in issues[0].message


def test_large_batch_drop_is_quarantined() -> None:
    candidate = CandidateModel(
        provider_slug="openai",
        external_id="model-1",
        display_name="Model 1",
        family_name="Model",
        source_url="https://api.openai.com/v1/models",
    )
    issues = validate_batch([candidate], previous_count=10)
    assert issues
    assert "50 percent" in issues[0].message


def test_candidate_requires_official_evidence_and_valid_lifecycle() -> None:
    candidate = CandidateModel(
        provider_slug="openai",
        external_id="gpt-example",
        display_name="GPT Example",
        family_name="GPT",
        source_url="https://untrusted.example/models",
        lifecycle_status="available",
        release_date=date(2026, 1, 1),
    )
    issues = validate_candidate(candidate, ["openai.com"])
    assert {issue.field for issue in issues} == {"lifecycle_status", "source_url"}


def test_candidate_rejects_uncontrolled_capability_dimensions() -> None:
    candidate = CandidateModel(
        provider_slug="openai",
        external_id="gpt-example",
        display_name="GPT Example",
        family_name="GPT",
        source_url="https://api.openai.com/v1/models",
        model_type="chatbot",
        input_modalities=["telepathy"],
        capabilities=[CandidateAssessment(id="magic")],
        offering_features=[CandidateAssessment(id="web_browsing")],
    )
    issues = validate_candidate(candidate, ["openai.com"])
    assert {issue.field for issue in issues} == {
        "model_type",
        "input_modalities",
        "capabilities",
        "offering_features",
    }


def test_candidate_rejects_invalid_parameter_counts() -> None:
    candidate = CandidateModel(
        provider_slug="openai",
        external_id="gpt-example",
        display_name="GPT Example",
        family_name="GPT",
        source_url="https://api.openai.com/v1/models",
        total_parameters=10,
        active_parameters=20,
    )
    issues = validate_candidate(candidate, ["openai.com"])
    assert {issue.field for issue in issues} == {"active_parameters"}


def test_capability_only_change_counts_as_published_update() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        provider = Provider(
            slug="example",
            name="Example",
            website_url="https://example.com",
        )
        session.add(provider)
        session.flush()
        source = Source(
            provider_id=provider.id,
            slug="example-models",
            name="Example models",
            source_type="api",
            url="https://example.com/models",
            official_domains=["example.com"],
        )
        session.add(source)
        session.commit()

        initial = CandidateModel(
            provider_slug="example",
            external_id="example-1",
            display_name="Example 1",
            family_name="Example",
            source_url=source.url,
            capabilities=[CandidateAssessment(id="reasoning")],
        )
        assert Publisher(session).publish(source, [initial]) == (1, 0)

        changed = CandidateModel(
            provider_slug="example",
            external_id="example-1",
            display_name="Example 1",
            family_name="Example",
            source_url=source.url,
            capabilities=[CandidateAssessment(id="reasoning", status="limited")],
        )
        assert Publisher(session).publish(source, [changed]) == (0, 1)
        event = session.scalar(
            select(ChangeEvent).where(
                ChangeEvent.event_type == "capability_changed",
                ChangeEvent.field_name == "reasoning",
                ChangeEvent.current_value == {"status": "limited", "basis": "provider_declared"},
            )
        )
        assert event is not None

