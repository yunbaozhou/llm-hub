import os
from pathlib import Path

import sqlalchemy as sa
from alembic.config import Config

from alembic import command
from llm_hub.config import get_settings


def test_fresh_database_migrates_to_active_publication_state() -> None:
    database_path = Path("tests/.migration-test.db").resolve()
    database_path.unlink(missing_ok=True)
    config = Config("alembic.ini")
    previous_database_url = os.environ["LLM_HUB_DATABASE_URL"]
    os.environ["LLM_HUB_DATABASE_URL"] = f"sqlite:///{database_path.as_posix()}"
    get_settings.cache_clear()
    engine = None

    try:
        command.upgrade(config, "head")
        engine = sa.create_engine(f"sqlite:///{database_path.as_posix()}")
        columns = {
            column["name"]
            for column in sa.inspect(engine).get_columns("model_versions")
        }
        indexes = {
            index["name"] for index in sa.inspect(engine).get_indexes("model_versions")
        }
        assert "is_active" in columns
        assert "total_parameters" in columns
        assert "active_parameters" in columns
        assert "ix_model_versions_is_active" in indexes
        assert sa.inspect(engine).has_table("offering_price_schedules")
        assert sa.inspect(engine).has_table("offering_price_tiers")
        assert "summary_zh" in columns
        assert "replaced_by" in columns
        assert sa.inspect(engine).has_table("model_strengths")
        assert sa.inspect(engine).has_table("benchmark_results")
    finally:
        if engine is not None:
            engine.dispose()
        os.environ["LLM_HUB_DATABASE_URL"] = previous_database_url
        get_settings.cache_clear()
        database_path.unlink(missing_ok=True)
