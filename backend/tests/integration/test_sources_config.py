"""Settings parsing and client construction from settings."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from windiq.config import Settings
from windiq.sources import WindIQApiClient

REQUIRED = {
    "WINDIQ_CLIENT_ID": "wiq_test",
    "WINDIQ_CLIENT_SECRET": "very-secret-value",
    "DATABASE_URL": "postgresql+psycopg://u:p@localhost:5433/windiq",
}


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for key in (
        "SYNC_INTERVAL_SECONDS",
        "GAP_POLICY",
        "CORS_ORIGINS",
        "LOG_LEVEL",
        "HEARTBEAT_URL",
        "FULL_RESYNC_INTERVAL_HOURS",
    ):
        monkeypatch.delenv(key, raising=False)
    for key, value in REQUIRED.items():
        monkeypatch.setenv(key, value)
    return monkeypatch


def test_defaults_and_secret_masking(env: pytest.MonkeyPatch) -> None:
    settings = Settings(_env_file=None)
    assert settings.sync_interval_seconds == 300
    assert settings.gap_policy == "extrapolate"
    assert settings.heartbeat_url is None
    assert "very-secret-value" not in repr(settings)
    assert "very-secret-value" in settings.secret_values()


def test_parsing(env: pytest.MonkeyPatch) -> None:
    env.setenv("CORS_ORIGINS", "https://a.example, https://b.example")
    env.setenv("GAP_POLICY", "measured_only")
    env.setenv("LOG_LEVEL", "debug")
    env.setenv("HEARTBEAT_URL", "")
    env.setenv("WINDIQ_API_BASE_URL", "https://api.test/")
    settings = Settings(_env_file=None)
    assert settings.cors_origins == ["https://a.example", "https://b.example"]
    assert settings.gap_policy == "measured_only"
    assert settings.log_level == "DEBUG"
    assert settings.heartbeat_url is None
    assert settings.windiq_api_base_url == "https://api.test"


def test_invalid_gap_policy(env: pytest.MonkeyPatch) -> None:
    env.setenv("GAP_POLICY", "guess")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_client_from_settings(env: pytest.MonkeyPatch) -> None:
    settings = Settings(_env_file=None)
    with WindIQApiClient.from_settings(settings) as client:
        assert client.stats.requests == 0


def test_full_resync_interval(env: pytest.MonkeyPatch) -> None:
    assert Settings(_env_file=None).full_resync_interval_hours == 24
    env.setenv("FULL_RESYNC_INTERVAL_HOURS", "6")
    assert Settings(_env_file=None).full_resync_interval_hours == 6
    env.setenv("FULL_RESYNC_INTERVAL_HOURS", "0")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
