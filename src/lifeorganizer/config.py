"""Application configuration via environment variables and .env files."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parents[2]


def resolve_env_file() -> Path | None:
    """Locate .env in the current working directory first, falling back to the repo root."""
    cwd_env = Path.cwd() / ".env"
    if cwd_env.is_file():
        return cwd_env
    root_env = _PROJECT_ROOT / ".env"
    if root_env.is_file():
        return root_env
    return None


def load_env_into_environ(env_path: Path | None = None) -> Path | None:
    """Export non-empty .env entries into os.environ (without overriding shell env vars).

    Third-party SDKs like pydantic-ai read provider API keys (e.g. OPENAI_API_KEY,
    ANTHROPIC_API_KEY, GEMINI_API_KEY, GROQ_API_KEY) directly from os.environ.
    """
    target = env_path if env_path is not None else resolve_env_file()
    if target is None or not target.is_file():
        return None
    for key, val in dotenv_values(target).items():
        if key and val is not None and val.strip() != "":
            os.environ.setdefault(key, val)
    return target


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(resolve_env_file() or ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Storage & server
    db_path: Path = Field(default=Path("data/lifeorganizer.db"), validation_alias="LIFEORG_DB_PATH")
    cache_dir: Path = Field(default=Path("data/cache"), validation_alias="LIFEORG_CACHE_DIR")
    host: str = Field(default="127.0.0.1", validation_alias="LIFEORG_HOST")
    port: int = Field(default=8765, validation_alias="LIFEORG_PORT")
    api_token: str | None = Field(default=None, validation_alias="LIFEORG_API_TOKEN")

    # AI Extraction Agent
    extractor_backend: Literal["pydantic_ai", "cli_agent"] = Field(
        default="pydantic_ai", validation_alias="LIFEORG_EXTRACTOR_BACKEND"
    )
    ai_model: str = Field(
        default="anthropic:claude-sonnet-4-5", validation_alias="LIFEORG_AI_MODEL"
    )
    anthropic_api_key: str | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")
    openai_api_key: str | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    cli_agent_cmd: str = Field(default="claude", validation_alias="LIFEORG_CLI_AGENT_CMD")
    cli_agent_timeout_sec: int = Field(default=180, validation_alias="LIFEORG_CLI_AGENT_TIMEOUT")
    max_agent_turns: int = Field(
        default=20, ge=1, validation_alias="LIFEORG_MAX_AGENT_TURNS"
    )
    max_tool_calls: int = Field(
        default=40, ge=0, validation_alias="LIFEORG_MAX_TOOL_CALLS"
    )

    # Category auto-creation policy
    auto_create_categories: Literal["enabled", "review_required", "disabled"] = Field(
        default="enabled", validation_alias="LIFEORG_AUTO_CREATE_CATEGORIES"
    )

    # Search & GitHub Repo Discovery
    github_token: str | None = Field(default=None, validation_alias="GITHUB_TOKEN")
    brave_search_api_key: str | None = Field(default=None, validation_alias="BRAVE_SEARCH_API_KEY")
    tavily_api_key: str | None = Field(default=None, validation_alias="TAVILY_API_KEY")

    # Audio transcription
    transcription_backend: Literal["auto", "api", "local", "disabled"] = Field(
        default="auto", validation_alias="LIFEORG_TRANSCRIPTION_BACKEND"
    )
    groq_api_key: str | None = Field(default=None, validation_alias="GROQ_API_KEY")

    # Platform auth / optional fallbacks
    instagram_cookies_file: Path | None = Field(
        default=None, validation_alias="LIFEORG_INSTAGRAM_COOKIES_FILE"
    )
    x_cookies_file: Path | None = Field(default=None, validation_alias="LIFEORG_X_COOKIES_FILE")
    enable_agent_reach: bool = Field(
        default=False, validation_alias="LIFEORG_ENABLE_AGENT_REACH"
    )

    # Bluesky feed sync
    bluesky_handle: str | None = Field(default=None, validation_alias="LIFEORG_BLUESKY_HANDLE")
    bluesky_app_password: str | None = Field(
        default=None, validation_alias="LIFEORG_BLUESKY_APP_PASSWORD"
    )

    # Optional Notion sync
    notion_api_key: str | None = Field(default=None, validation_alias="NOTION_API_KEY")

    # Worker config
    worker_concurrency: int = Field(default=2, validation_alias="LIFEORG_WORKER_CONCURRENCY")
    worker_poll_interval_sec: float = Field(
        default=1.5, validation_alias="LIFEORG_WORKER_POLL_INTERVAL"
    )

    @property
    def sqlite_url(self) -> str:
        return f"sqlite:///{self.db_path}"

    def export_provider_env(self) -> None:
        """Ensure AI provider API keys from Settings are visible in os.environ for pydantic-ai."""
        for env_name, value in (
            ("OPENAI_API_KEY", self.openai_api_key),
            ("ANTHROPIC_API_KEY", self.anthropic_api_key),
            ("GROQ_API_KEY", self.groq_api_key),
        ):
            if value and value.strip():
                os.environ.setdefault(env_name, value.strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    load_env_into_environ()
    settings = Settings()
    settings.export_provider_env()
    return settings
