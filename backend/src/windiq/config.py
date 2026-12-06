"""Application settings from environment variables or the repo-root ``.env``."""

from __future__ import annotations

import ipaddress
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from windiq.api.ratelimit import DEFAULT_EXEMPT_NETWORKS

__all__ = ["DEV_RELEASE", "REPO_ROOT", "GapPolicy", "LogLevel", "Settings", "get_settings"]

# backend/src/windiq/config.py -> repo root
REPO_ROOT = Path(__file__).resolve().parents[3]

GapPolicy = Literal["fill", "extrapolate", "measured_only"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

DEV_RELEASE = "dev"
"""Release name when ``WINDIQ_RELEASE`` is unset (local runs, tests)."""

_RELEASE_PATTERN = r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$"


class Settings(BaseSettings):
    """Runtime configuration. Secrets are ``SecretStr`` and never rendered in repr or logs."""

    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Upstream API
    windiq_api_base_url: str = "https://windiq-mock-api.sliplane.app"
    windiq_client_id: str
    windiq_client_secret: SecretStr
    windiq_http_timeout_seconds: float = Field(default=15.0, gt=0)
    windiq_max_attempts: int = Field(default=6, ge=1)
    windiq_retry_deadline_seconds: float = Field(default=180.0, gt=0)
    windiq_page_size: int = Field(default=500, ge=1, le=500)

    # Storage
    database_url: SecretStr

    # Worker / domain
    sync_interval_seconds: int = Field(default=300, ge=10)
    full_resync_interval_hours: float = Field(default=24.0, gt=0)
    gap_policy: GapPolicy = "fill"

    # Operations
    heartbeat_url: SecretStr | None = None
    sentry_dsn: SecretStr | None = None
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    # Per-client rate limits of the API (see windiq.api.ratelimit). /api/v1/measurements
    # additionally draws from the smaller "measurements" bucket.
    rate_limit_enabled: bool = True
    rate_limit_per_minute: float = Field(default=120.0, gt=0)
    rate_limit_burst: int = Field(default=60, ge=1)
    rate_limit_measurements_per_minute: float = Field(default=10.0, gt=0)
    rate_limit_measurements_burst: int = Field(default=10, ge=1)
    # Clients never limited: loopback and private ranges (the web container, healthchecks).
    rate_limit_exempt_networks: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: list(DEFAULT_EXEMPT_NETWORKS)
    )
    log_level: LogLevel = "INFO"
    # Deployed image tag (git SHA), injected by docker-compose.prod.yml from IMAGE_TAG. Tags
    # error events and log lines and is reported by /healthz and /api/v1/status.
    release: str = Field(
        default=DEV_RELEASE,
        validation_alias="windiq_release",
        pattern=_RELEASE_PATTERN,
    )

    @field_validator("windiq_api_base_url")
    @classmethod
    def _strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator("cors_origins", "rate_limit_exempt_networks", mode="before")
    @classmethod
    def _split_origins(cls, value: Any) -> Any:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("rate_limit_exempt_networks")
    @classmethod
    def _valid_networks(cls, value: list[str]) -> list[str]:
        for network in value:
            ipaddress.ip_network(network, strict=False)  # ValueError -> validation error
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper_level(cls, value: Any) -> Any:
        return value.upper() if isinstance(value, str) else value

    @field_validator("release", mode="before")
    @classmethod
    def _default_release(cls, value: Any) -> Any:
        if value is None or (isinstance(value, str) and not value.strip()):
            return DEV_RELEASE
        return value.strip() if isinstance(value, str) else value

    @field_validator("heartbeat_url", "sentry_dsn", mode="before")
    @classmethod
    def _empty_to_none(cls, value: Any) -> Any:
        return None if isinstance(value, str) and not value.strip() else value

    def secret_values(self) -> list[str]:
        """All configured secret strings, for log redaction."""
        values = [self.windiq_client_secret, self.database_url, self.heartbeat_url, self.sentry_dsn]
        return [v.get_secret_value() for v in values if v is not None]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings, loaded once."""
    return Settings()
