from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from llm_hub.database import Base
from llm_hub.models import (
    Channel,
    FieldEvidence,
    ModelVersion,
    Offering,
    OfferingPriceSchedule,
    OfferingPriceTier,
    Provider,
    Source,
)
from llm_hub.pipeline.airelease_import import import_snapshot, parse_model_markdown

MODEL_PAGE = """# GPT Test

GPT Test is an AI model released by OpenAI.

## Facts

| Field | Value |
| --- | --- |
| Model | GPT Test |
| Developer | OpenAI |
| Release date | Monday, Oct 20 2026 |
| Licensing | Closed |
| Parameters | 2.5B |
| Context window | 128k |

## API pricing

All rates in USD per 1,000,000 tokens, pay-as-you-go.

| Tier | Input | Cached input | Output |
| --- | --- | --- | --- |
| All documented contexts | $1.25 | $0.125 | $10.00 |

Verified October 19, 2026 against the first-party source: https://openai.com/pricing

## About GPT Test

GPT Test is a test model description.

---

Canonical page: https://aireleasetracker.com/model/openai/gpt-test
"""


def test_parser_extracts_model_facts_and_pricing() -> None:
    parsed = parse_model_markdown(MODEL_PAGE, Path("model/openai/gpt-test.md"))
    assert parsed.name == "GPT Test"
    assert parsed.context_window == 128_000
    assert parsed.total_parameters == 2_500_000_000
    assert parsed.description == "GPT Test is a test model description."
    assert parsed.price_tiers[0].rates["cached_input_rate"] == 0.125


def test_snapshot_import_is_idempotent(tmp_path: Path) -> None:
    model_dir = tmp_path / "model" / "openai"
    model_dir.mkdir(parents=True)
    (model_dir / "gpt-test.md").write_text(MODEL_PAGE, encoding="utf-8")

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        provider = Provider(
            slug="openai",
            name="OpenAI",
            website_url="https://openai.com",
        )
        session.add(provider)
        session.flush()
        session.add(
            Channel(
                provider_id=provider.id,
                slug="openai-native",
                name="OpenAI API",
                channel_type="native",
                base_url="https://api.openai.com",
            )
        )
        session.commit()

        first = import_snapshot(session, tmp_path)
        second = import_snapshot(session, tmp_path)

        assert (first.created, first.prices) == (1, 0)
        assert (second.created, second.updated, second.prices) == (0, 1, 0)
        assert session.scalar(select(func.count()).select_from(ModelVersion)) == 1
        assert session.scalar(select(func.count()).select_from(Source)) == 1
        assert session.scalar(select(func.count()).select_from(FieldEvidence)) == 6
        assert session.scalar(select(func.count()).select_from(Offering)) == 0
        assert session.scalar(select(func.count()).select_from(OfferingPriceSchedule)) == 0
        assert session.scalar(select(func.count()).select_from(OfferingPriceTier)) == 0
    engine.dispose()
