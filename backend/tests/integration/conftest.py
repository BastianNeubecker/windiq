"""Shared fixtures for integration tests; registers the opt-in ``live`` marker."""

from __future__ import annotations

import os
import random
from collections.abc import Callable, Iterator
from typing import Any

import pytest
import respx
from pydantic import SecretStr

from windiq.sources.windiq_api import RetryPolicy, ThrottlePolicy, WindIQApiClient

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
