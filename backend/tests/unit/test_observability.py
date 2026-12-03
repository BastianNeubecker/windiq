"""init_sentry wiring: enabled only with a DSN, release and privacy settings passed through."""

from __future__ import annotations

from typing import Any

import pytest
import sentry_sdk

from windiq import observability
from windiq.config import Settings

REQUIRED = {
    "WINDIQ_CLIENT_ID": "wiq_test",
    "WINDIQ_CLIENT_SECRET": "very-secret-value",
    "DATABASE_URL": "postgresql+psycopg://u:p@localhost:5433/windiq",
}


@pytest.fixture
def captured(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    for key in ("SENTRY_DSN", "WINDIQ_RELEASE"):
        monkeypatch.delenv(key, raising=False)
    for key, value in REQUIRED.items():
        monkeypatch.setenv(key, value)
    calls: dict[str, Any] = {}
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: calls.update(kw))
    monkeypatch.setattr(sentry_sdk, "set_tag", lambda *a: None)
    return calls


def test_disabled_without_dsn(captured: dict[str, Any]) -> None:
    assert observability.init_sentry(Settings(_env_file=None), "api") is False
    assert captured == {}


def test_release_and_privacy_passed_to_sentry(
    captured: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SENTRY_DSN", "https://key@example.invalid/1")
    monkeypatch.setenv("WINDIQ_RELEASE", "abc1234")
    assert observability.init_sentry(Settings(_env_file=None), "worker") is True
    assert captured["release"] == "abc1234"
    assert captured["server_name"] == "worker"
    assert captured["data_collection"]["user_info"] is False
    assert captured["traces_sample_rate"] == 0.0
