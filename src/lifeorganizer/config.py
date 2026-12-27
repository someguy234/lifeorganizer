"""Application configuration via environment variables and .env files."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_GOOGLE_AI_MODEL = "google:gemini-helium"


def normalize_ai_model(model: str) -> str:
    """Normalize provider aliases (e.g. google-gla:, gemini:, bare gemini-*) for pydantic-ai."""
    cleaned = (model or "").strip()
    if not cleaned:
        return cleaned
    if ":" in cleaned:
        provider, rest = cleaned.split(":", 1)
        if provider.lower() in {"google-gla", "gemini"}:
            return f"google:{rest}"
        return cleaned
    if cleaned.lower().startswith("gemini"):
        return f"google:{cleaned}"
    return cleaned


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
    ANTHROPIC_API_KEY, GOOGLE_API_KEY, GEMINI_API_KEY, GROQ_API_KEY) directly from os.environ.
    """
    target = env_path if env_path is not None else resolve_env_file()
    if target is None or not target.is_file():
        return None
    for key, val in dotenv_values(target).items():
        if key and val is not None and val.strip() != "" and not os.environ.get(key, "").strip():
            os.environ[key] = val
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
    vaults_dir: Path = Field(default=Path("data/vaults"), validation_alias="LIFEORG_VAULTS_DIR")
    host: str = Field(default="127.0.0.1", validation_alias="LIFEORG_HOST")
    port: int = Field(default=8765, validation_alias="LIFEORG_PORT")
    api_token: str | None = Field(default=None, validation_alias="LIFEORG_API_TOKEN")
    session_days: int = Field(default=30, ge=1, le=365, validation_alias="LIFEORG_SESSION_DAYS")
    frontend_dist: Path | None = Field(default=None, validation_alias="LIFEORG_FRONTEND_DIST")

    # Automatic backups
    backup_enabled: bool = Field(default=False, validation_alias="LIFEORG_BACKUP_ENABLED")
    backup_dir: Path = Field(default=Path("data/backups"), validation_alias="LIFEORG_BACKUP_DIR")
    backup_interval_hours: float = Field(
        default=24.0, gt=0, validation_alias="LIFEORG_BACKUP_INTERVAL_HOURS"
    )
    backup_keep: int = Field(default=14, ge=1, validation_alias="LIFEORG_BACKUP_KEEP")
    backup_on_start: bool = Field(default=True, validation_alias="LIFEORG_BACKUP_ON_START")
    backup_mirror_dir: Path | None = Field(
        default=None, validation_alias="LIFEORG_BACKUP_MIRROR_DIR"
    )
    gdrive_folder_id: str | None = Field(
        default=None, validation_alias="LIFEORG_GDRIVE_FOLDER_ID"
    )
    gdrive_service_account_file: Path | None = Field(
        default=None, validation_alias="LIFEORG_GDRIVE_SERVICE_ACCOUNT_FILE"
    )
    gdrive_client_id: str | None = Field(
        default=None, validation_alias="LIFEORG_GDRIVE_CLIENT_ID"
    )
    gdrive_client_secret: str | None = Field(
        default=None, validation_alias="LIFEORG_GDRIVE_CLIENT_SECRET"
    )
    gdrive_refresh_token: str | None = Field(
        default=None, validation_alias="LIFEORG_GDRIVE_REFRESH_TOKEN"
    )

    # AI Extraction Agent
    extractor_backend: Literal["pydantic_ai", "cli_agent"] = Field(
        default="pydantic_ai", validation_alias="LIFEORG_EXTRACTOR_BACKEND"
    )
    ai_model: str = Field(
        default="anthropic:claude-sonnet-4-5", validation_alias="LIFEORG_AI_MODEL"
    )
    ask_model: str | None = Field(
        default=None, validation_alias="LIFEORG_ASK_MODEL"
    )
    anthropic_api_key: str | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")
    openai_api_key: str | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    google_api_key: str | None = Field(default=None, validation_alias="GOOGLE_API_KEY")
    gemini_api_key: str | None = Field(default=None, validation_alias="GEMINI_API_KEY")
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

    @field_validator(
        "api_token",
        "ask_model",
        "anthropic_api_key",
        "openai_api_key",
        "google_api_key",
        "gemini_api_key",
        "groq_api_key",
        "gdrive_folder_id",
        "gdrive_client_id",
        "gdrive_client_secret",
        "gdrive_refresh_token",
        "notion_api_key",
        mode="before",
    )
    @classmethod
    def _empty_str_to_none(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @model_validator(mode="after")
    def _resolve_ai_model(self) -> Settings:
        if (
            "ai_model" not in self.model_fields_set
            and not self.anthropic_api_key
            and not self.openai_api_key
            and self.effective_google_api_key
        ):
            self.ai_model = DEFAULT_GOOGLE_AI_MODEL
        self.ai_model = normalize_ai_model(self.ai_model)
        if self.ask_model:
            self.ask_model = normalize_ai_model(self.ask_model)
        return self

    @property
    def effective_ask_model(self) -> str:
        return normalize_ai_model(self.ask_model or self.ai_model)

    @property
    def effective_google_api_key(self) -> str | None:
        return self.google_api_key or self.gemini_api_key

    @property
    def sqlite_url(self) -> str:
        return f"sqlite:///{self.db_path}"

    @property
    def auth_required(self) -> bool:
        return bool(self.api_token and self.api_token.strip())

    @property
    def gdrive_configured(self) -> bool:
        if not self.gdrive_folder_id:
            return False
        if self.gdrive_service_account_file:
            return True
        return bool(
            self.gdrive_client_id and self.gdrive_client_secret and self.gdrive_refresh_token
        )

    def export_provider_env(self) -> None:
        """Ensure AI provider API keys from Settings are visible in os.environ for pydantic-ai."""
        for env_name, value in (
            ("OPENAI_API_KEY", self.openai_api_key),
            ("ANTHROPIC_API_KEY", self.anthropic_api_key),
            ("GOOGLE_API_KEY", self.google_api_key),
            ("GEMINI_API_KEY", self.gemini_api_key),
            ("GROQ_API_KEY", self.groq_api_key),
        ):
            if value and value.strip() and not os.environ.get(env_name, "").strip():
                os.environ[env_name] = value.strip()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    load_env_into_environ()
    settings = Settings()
    settings.export_provider_env()
    return settings
