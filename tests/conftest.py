import os
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_DATABASE = Path(__file__).parent / "test_catalog.db"
if TEST_DATABASE.exists():
    TEST_DATABASE.unlink()
os.environ["LLM_HUB_DATABASE_URL"] = f"sqlite:///{TEST_DATABASE.as_posix()}"
os.environ["LLM_HUB_SEED_ON_STARTUP"] = "true"
os.environ["LLM_HUB_CURSOR_SECRET"] = "test-cursor-secret"
os.environ["LLM_HUB_ADMIN_API_KEY"] = "test-admin-key"

from llm_hub.catalog import measurements  # noqa: E402
from llm_hub.database import engine  # noqa: E402
from llm_hub.main import app  # noqa: E402

# Independent measurements are refreshed daily; tests read a fixed copy instead.
measurements.MEASUREMENTS_DIR = Path(__file__).parent / "fixtures" / "measurements"


@pytest.fixture(scope="session")
def client() -> Generator[TestClient, None, None]:
    with TestClient(app) as test_client:
        yield test_client
    engine.dispose()
    if TEST_DATABASE.exists():
        TEST_DATABASE.unlink()

