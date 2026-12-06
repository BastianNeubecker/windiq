"""Per-client token-bucket rate limiting (windiq.api.ratelimit)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.types import ASGIApp
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from windiq.api.ratelimit import RateLimit, RateLimitMiddleware, client_key

PUBLIC_IP = "203.0.113.7"
OTHER_IP = "198.51.100.9"
CADDY = "172.31.250.2"


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make_app(clock: FakeClock, **overrides: object) -> tuple[FastAPI, RateLimitMiddleware]:
    app = FastAPI()

    @app.get("/api/v1/yield")
    def _yield() -> dict[str, str]:
        return {"ok": "yes"}

    @app.get("/api/v1/measurements")
    def _measurements() -> dict[str, str]:
        return {"ok": "yes"}

    @app.get("/healthz")
    def _healthz() -> dict[str, str]:
        return {"status": "ok"}

    kwargs: dict[str, object] = {
        "default": RateLimit(per_minute=60, burst=3),
        "strict": RateLimit(per_minute=6, burst=2),
        "strict_prefixes": ("/api/v1/measurements",),
        "exempt_paths": ("/healthz", "/readyz"),
        "clock": clock,
        **overrides,
    }
    middleware = RateLimitMiddleware(app, **kwargs)  # type: ignore[arg-type]
    app.state.limiter = middleware
    return app, middleware


def client_for(app: ASGIApp, host: str = PUBLIC_IP) -> TestClient:
    return TestClient(app, client=(host, 40000))


def test_burst_then_429_with_retry_after() -> None:
    clock = FakeClock()
    _, limiter = make_app(clock)
    client = client_for(limiter)
    assert [client.get("/api/v1/yield").status_code for _ in range(3)] == [200, 200, 200]
    blocked = client.get("/api/v1/yield")
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"] == "1"  # 1 token per second
    assert blocked.headers["cache-control"] == "no-store"
    assert blocked.json() == {"detail": "rate limit exceeded"}


def test_tokens_refill_over_time() -> None:
    clock = FakeClock()
    _, limiter = make_app(clock)
    client = client_for(limiter)
    for _ in range(3):
        client.get("/api/v1/yield")
    assert client.get("/api/v1/yield").status_code == 429
    clock.now += 1.0
    assert client.get("/api/v1/yield").status_code == 200
    assert client.get("/api/v1/yield").status_code == 429
    clock.now += 60.0  # refills only up to the burst size
    assert [client.get("/api/v1/yield").status_code for _ in range(4)] == [200, 200, 200, 429]


def test_measurements_have_a_stricter_bucket() -> None:
    clock = FakeClock()
    _, limiter = make_app(clock, default=RateLimit(per_minute=600, burst=100))
    client = client_for(limiter)
    assert client.get("/api/v1/measurements").status_code == 200
    assert client.get("/api/v1/measurements").status_code == 200
    blocked = client.get("/api/v1/measurements")
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"] == "10"  # 6 per minute
    # The other endpoints are still available to the same client.
    assert client.get("/api/v1/yield").status_code == 200


def test_clients_are_limited_independently() -> None:
    clock = FakeClock()
    _, limiter = make_app(clock)
    first, second = client_for(limiter, PUBLIC_IP), client_for(limiter, OTHER_IP)
    for _ in range(3):
        first.get("/api/v1/yield")
    assert first.get("/api/v1/yield").status_code == 429
    assert second.get("/api/v1/yield").status_code == 200


@pytest.mark.parametrize("host", ["127.0.0.1", "172.18.0.5", "10.1.2.3", "192.168.1.1", "::1"])
def test_internal_clients_are_exempt(host: str) -> None:
    """The Next.js server (internal Docker network) and local probes are never limited."""
    clock = FakeClock()
    _, limiter = make_app(clock)
    client = client_for(limiter, host)
    assert all(client.get("/api/v1/measurements").status_code == 200 for _ in range(20))
    assert limiter.tracked == 0


def test_probe_paths_are_exempt() -> None:
    clock = FakeClock()
    _, limiter = make_app(clock)
    client = client_for(limiter)
    assert all(client.get("/healthz").status_code == 200 for _ in range(20))


def test_number_of_buckets_is_bounded() -> None:
    clock = FakeClock()
    _, limiter = make_app(clock, max_buckets=5)
    for i in range(50):
        client_for(limiter, f"203.0.113.{i}").get("/api/v1/yield")
    assert limiter.tracked == 5


def test_forwarded_client_ip_is_used_behind_the_trusted_proxy() -> None:
    """With uvicorn's proxy headers (trusted: Caddy only) the bucket is the real client's."""
    clock = FakeClock()
    _, limiter = make_app(clock)
    behind_caddy = ProxyHeadersMiddleware(limiter, trusted_hosts=CADDY)  # type: ignore[arg-type]
    caddy = client_for(behind_caddy, CADDY)  # type: ignore[arg-type]
    for _ in range(3):
        assert caddy.get("/api/v1/yield", headers={"x-forwarded-for": PUBLIC_IP}).status_code == 200
    assert caddy.get("/api/v1/yield", headers={"x-forwarded-for": PUBLIC_IP}).status_code == 429
    # A different visitor through the same proxy has its own bucket ...
    assert caddy.get("/api/v1/yield", headers={"x-forwarded-for": OTHER_IP}).status_code == 200
    # ... and a spoofed private address from an untrusted peer is not believed.
    direct = client_for(behind_caddy, OTHER_IP)  # type: ignore[arg-type]
    for _ in range(2):
        direct.get("/api/v1/yield", headers={"x-forwarded-for": "10.0.0.1"})
    assert direct.get("/api/v1/yield", headers={"x-forwarded-for": "10.0.0.1"}).status_code == 429


@pytest.mark.parametrize(
    ("host", "key"),
    [
        ("203.0.113.7", "203.0.113.7"),
        ("2001:db8:1:2:3:4:5:6", "2001:db8:1:2::/64"),
        ("::ffff:203.0.113.7", "203.0.113.7"),
        ("testclient", "testclient"),
    ],
)
def test_client_key(host: str, key: str) -> None:
    assert client_key(host) == key
