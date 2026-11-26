"""Runtime configuration.

Defaults are the offline demo: mock data, mock model, no network. Live providers
turn on only when an operator sets the matching variables and passes `--live`.
"""

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from fieldnote.copy import SENDER_BRIDGE, SENDER_GENERIC, UNSUBSCRIBE_LINE


def default_fixtures_dir() -> Path:
    candidates = [
        Path.cwd() / "fixtures",
        Path(__file__).resolve().parents[2] / "fixtures",
    ]
    for candidate in candidates:
        if (candidate / "manifest.json").exists():
            return candidate
    return Path.cwd() / "fixtures"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FIELDNOTE_",
        env_file=".env",
        extra="ignore",
    )

    data_mode: str = "mock"
    llm_provider: str = "mock"
    fixtures_dir: Path = Field(default_factory=default_fixtures_dir)
    cache_dir: Path = Path("build/cache")
    cache_ttl_seconds: int = 86_400
    http_timeout_seconds: float = 20.0
    github_min_interval_seconds: float = 1.0
    apollo_min_interval_seconds: float = 0.5
    youtube_min_interval_seconds: float = 0.5
    podcast_min_interval_seconds: float = 0.5
    user_agent: str = "fieldnote/0.1 (public-research-brief; +https://example.com/fieldnote)"
    github_token: str | None = None
    apollo_api_key: str | None = None
    youtube_api_key: str | None = None
    youtube_oauth_token: str | None = None
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-3-5-haiku-latest"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.1"
    sender_name: str = "Samira Qureshi"
    sender_title: str = "Founder"
    sender_company: str = "Harborline"
    sender_bridge: str = SENDER_BRIDGE
    sender_generic: str = SENDER_GENERIC
    unsubscribe_line: str = UNSUBSCRIBE_LINE
    eval_fail_under: float = 0.85
    log_pii: bool = False

    def force_offline(self) -> "Settings":
        return self.model_copy(update={"data_mode": "mock", "llm_provider": "mock"})
