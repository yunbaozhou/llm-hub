import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PACKAGE_ROOT = Path(__file__).resolve().parent
_CHECKOUT = PACKAGE_ROOT.parents[1]
# In a source checkout data lives beside pyproject.toml; once installed, in the working directory.
PROJECT_ROOT = _CHECKOUT if (_CHECKOUT / "pyproject.toml").exists() else Path.cwd()
if PROJECT_ROOT != _CHECKOUT:
    # Installed (for example via `uvx llm-hub mcp`): keep data in one per-user folder.
    try:
        _home = Path(os.environ.get("LLM_HUB_HOME", Path.home() / ".llm-hub"))
        _home.mkdir(parents=True, exist_ok=True)
        PROJECT_ROOT = _home
    except OSError:
        pass


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_prefix="LLM_HUB_",
        extra="ignore",
    )

    app_name: str = "LLM Hub"
    environment: str = "development"
    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'llm_hub.db').as_posix()}"
    redis_url: str = "redis://localhost:6379/0"
    cursor_secret: str = "local-development-cursor-secret"
    bootstrap_api_key: str | None = None
    admin_api_key: str | None = None
    provider_api_keys: dict[str, str] = Field(default_factory=dict)
    require_api_key: bool = False
    rate_limit_per_minute: int = Field(default=120, ge=1, le=10_000)
    snapshot_directory: Path = PROJECT_ROOT / "var" / "snapshots"
    seed_on_startup: bool = True
    public_base_url: str = "http://127.0.0.1:8000"
    base_path: str = ""
    static_site: bool = False
    # A changes.json written by the static site build; the /changes page and /feed.xml read it.
    history_path: str | None = None
    mcp_allowed_hosts: list[str] = Field(default_factory=list)
    max_fetch_bytes: int = 5_000_000
    fetch_timeout_seconds: float = 20.0

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
