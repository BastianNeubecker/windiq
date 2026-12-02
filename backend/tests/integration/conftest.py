"""Shared fixtures for integration tests; registers the opt-in ``live`` marker."""

from __future__ import annotations

import os
import random
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import respx
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import Engine, create_engine, make_url, text
from sqlalchemy.orm import Session, sessionmaker

from windiq.config import REPO_ROOT
from windiq.db.models import Base
from windiq.db.session import make_engine, make_session_factory
from windiq.sources.windiq_api import RetryPolicy, ThrottlePolicy, WindIQApiClient

BACKEND_DIR = Path(__file__).resolve().parents[2]

BASE_URL = "https://api.test"
CLIENT_ID = "wiq_test_client"
CLIENT_SECRET = "s3cr3t-client-value-xyz"


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "live: talks to the real WindIQ API (opt-in: WINDIQ_LIVE=1 or -m live)"
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if os.environ.get("WINDIQ_LIVE") == "1" or "live" in (config.getoption("-m") or ""):
        return
    skip = pytest.mark.skip(reason="live API test; set WINDIQ_LIVE=1 or use -m live")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)


class FakeClock:
    """Monotonic clock advanced only by the injected sleep."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def api() -> Iterator[respx.MockRouter]:
    with respx.mock(base_url=BASE_URL, assert_all_called=False) as router:
        yield router


def token_response(token: str = "tok-1-abcdefgh", expires_in: int = 3600) -> dict[str, Any]:
    return {"access_token": token, "token_type": "Bearer", "expires_in": expires_in}


@pytest.fixture
def make_client(clock: FakeClock) -> Iterator[Callable[..., WindIQApiClient]]:
    created: list[WindIQApiClient] = []

    def factory(**overrides: Any) -> WindIQApiClient:
        kwargs: dict[str, Any] = {
            "base_url": BASE_URL,
            "client_id": CLIENT_ID,
            "client_secret": SecretStr(CLIENT_SECRET),
            "retry": RetryPolicy(max_attempts=5, deadline_seconds=600),
            "throttle": ThrottlePolicy(),
            "sleep": clock.sleep,
            "clock": clock.time,
            "rng": random.Random(42),
        }
        kwargs.update(overrides)
        client = WindIQApiClient(**kwargs)
        created.append(client)
        return client

    yield factory
    for client in created:
        client.close()


# --- PostgreSQL ---------------------------------------------------------------


class _DbSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    database_url: str | None = None


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    """A fresh, migrated database per test session; dropped afterwards."""
    base = os.environ.get("DATABASE_URL") or _DbSettings().database_url
    if not base:
        pytest.skip("DATABASE_URL not set")
    admin_url = make_url(base)
    name = f"windiq_test_{uuid.uuid4().hex[:10]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
    except Exception as exc:  # pragma: no cover - depends on the environment
        admin.dispose()
        pytest.skip(f"PostgreSQL not reachable: {type(exc).__name__}")
    url = admin_url.set(database=name).render_as_string(hide_password=False)
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    config.attributes["configure_logging"] = False
    command.upgrade(config, "head")
    try:
        yield url
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture(scope="session")
def engine(database_url: str) -> Iterator[Engine]:
    eng = make_engine(database_url)
    yield eng
    eng.dispose()


@pytest.fixture
def factory(engine: Engine) -> sessionmaker[Session]:
    """Session factory over an emptied database."""
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    return make_session_factory(engine)
