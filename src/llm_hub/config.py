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
    # /v1 and /mcp need a subscription key. Unset: required in production, open elsewhere.
    require_api_key: bool | None = None
    rate_limit_per_minute: int = Field(default=120, ge=1, le=10_000)
    # The pages' own queries (/web/...) are free and limited per visitor address.
    web_rate_limit_per_minute: int = Field(default=120, ge=1, le=10_000)
    page_token_hours: int = Field(default=12, ge=1, le=168)
    # Shown on /pricing: what a year costs and where to buy it (an address or a link).
    subscription_price: str = ""
    subscription_contact: str = ""
    # Mail for watchlist briefings: smtp://user:password@host:587 (STARTTLS) or
    # smtps://user:password@host:465, and the address the mail comes from. Unset: no mail.
    smtp_url: str = ""
    mail_from: str = ""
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

    @property
    def api_key_required(self) -> bool:
        if self.require_api_key is None:
            return self.is_production
        return self.require_api_key


@lru_cache
def get_settings() -> Settings:
    return Settings()
