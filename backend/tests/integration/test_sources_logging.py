"""Secrets and tokens never reach log output."""

from __future__ import annotations

import io
import json
import logging
from collections.abc import Callable, Iterator

import httpx
import pytest
import respx
import structlog
from structlog.testing import capture_logs

from tests.integration.conftest import CLIENT_SECRET, token_response
from windiq.logging import REDACTED, configure_logging, register_secret
from windiq.sources import WindIQApiClient

ClientFactory = Callable[..., WindIQApiClient]

TOKEN_1 = "eyJhbGciOi.first-token-value"
TOKEN_2 = "eyJhbGciOi.second-token-value"
MAST = {"id": "WIQ-MM-01", "measurement_height_m": 100}


@pytest.fixture
def log_stream() -> Iterator[io.StringIO]:
    stream = io.StringIO()
    configure_logging("DEBUG", stream=stream)
    yield stream
    structlog.reset_defaults()
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(logging.WARNING)


def run_noisy_flow(api: respx.MockRouter, make_client: ClientFactory) -> WindIQApiClient:
    """Token fetch, 503 retry, 401 re-auth, 429: exercises every log statement."""
    api.post("/auth/token").mock(
        side_effect=[
            httpx.Response(503),
            httpx.Response(200, json=token_response(TOKEN_1)),
            httpx.Response(200, json=token_response(TOKEN_2)),
        ]
    )
    api.get("/v1/mast").mock(
        side_effect=[
            httpx.Response(401, json={"detail": "token expired"}),
            httpx.Response(429, headers={"Retry-After": "1", "X-RateLimit-Remaining": "0"}),
            httpx.Response(200, json=MAST),
        ]
    )
    client = make_client()
    client.fetch_mast()
    return client


def test_secrets_absent_from_json_logs(
    api: respx.MockRouter, make_client: ClientFactory, log_stream: io.StringIO
) -> None:
    run_noisy_flow(api, make_client)
    output = log_stream.getvalue()

    events = [json.loads(line)["event"] for line in output.splitlines()]
    assert {"auth_token_acquired", "auth_token_rejected", "http_retry"} <= set(events)
    for secret in (CLIENT_SECRET, TOKEN_1, TOKEN_2, "first-token", "second-token"):
        assert secret not in output


def test_client_events_never_carry_secrets(
    api: respx.MockRouter, make_client: ClientFactory
) -> None:
    # capture_logs bypasses the redaction processor: the client itself must not log secrets.
    with capture_logs() as events:
        run_noisy_flow(api, make_client)
    dump = repr(events)
    assert events
    for secret in (CLIENT_SECRET, TOKEN_1, TOKEN_2):
        assert secret not in dump


def test_redaction_processor_masks_leaks(log_stream: io.StringIO) -> None:
    register_secret("runtime-registered-secret")
    log = structlog.get_logger("test")
    log.info(
        "leaky",
        client_secret="plain",
        headers={"Authorization": "Bearer abc.def"},
        note="value runtime-registered-secret here",
        dsn_count=3,
    )
    logging.getLogger("stdlib").warning(
        "connecting to postgresql://windiq:hunter2@db:5432/windiq with Bearer xyz.123"
    )
    lines = [json.loads(line) for line in log_stream.getvalue().splitlines()]

    leaky, stdlib = lines
    assert leaky["client_secret"] == REDACTED
    assert leaky["headers"]["Authorization"] == REDACTED
    assert leaky["note"] == f"value {REDACTED} here"
    assert leaky["dsn_count"] == 3
    assert "hunter2" not in stdlib["event"]
    assert "xyz.123" not in stdlib["event"]
    assert stdlib["level"] == "warning"


def test_exception_messages_do_not_contain_secrets(
    api: respx.MockRouter, make_client: ClientFactory
) -> None:
    api.post("/auth/token").respond(200, json=token_response(TOKEN_1))
    api.get("/v1/mast").respond(401)
    with pytest.raises(Exception) as exc_info:  # noqa: PT011
        make_client().fetch_mast()
    assert TOKEN_1 not in str(exc_info.value)
    assert CLIENT_SECRET not in str(exc_info.value)


def test_configured_secrets_survive_many_token_rotations(log_stream: io.StringIO) -> None:
    client_secret = "static-client-secret-value"
    db_url = "postgresql+psycopg://windiq:db-password-123@db:5432/windiq"
    heartbeat = "https://hc.example/ping/0f1e2d3c-heartbeat"
    configure_logging("DEBUG", stream=log_stream, secrets=[client_secret, db_url, heartbeat])
    for i in range(200):  # ~8 days of hourly access tokens
        register_secret(f"access-token-{i:05d}-abcdef", rotating=True)

    structlog.get_logger("test").info(
        "leaky",
        note=f"{client_secret} | {db_url} | {heartbeat}",
        newest="access-token-00199-abcdef",
        oldest="access-token-00000-abcdef",
    )
    event = json.loads(log_stream.getvalue().splitlines()[-1])

    assert event["note"] == f"{REDACTED} | {REDACTED} | {REDACTED}"
    assert event["newest"] == REDACTED
    # Rotated-out tokens have long expired; only a bounded number are remembered.
    assert event["oldest"] == "access-token-00000-abcdef"


def test_release_is_bound_on_every_line(log_stream: io.StringIO) -> None:
    release = "3f2c1d0e9b8a7f6e5d4c3b2a1f0e9d8c7b6a5f4e"
    configure_logging("INFO", stream=log_stream, release=release)
    structlog.get_logger("test").info("from_structlog")
    logging.getLogger("uvicorn.error").warning("from stdlib")
    lines = [json.loads(line) for line in log_stream.getvalue().splitlines()]
    assert [line["event"] for line in lines] == ["from_structlog", "from stdlib"]
    assert all(line["release"] == release for line in lines)


def test_stored_error_is_masked_before_truncation() -> None:
    from windiq.ingest.service import MAX_ERROR_MESSAGE_LENGTH, _truncate

    secret = "straddling-secret-value"
    register_secret(secret)
    # The secret starts just before the cut, so truncating first would keep a raw prefix.
    message = "x" * (MAX_ERROR_MESSAGE_LENGTH - 5) + secret
    stored = _truncate(message)
    assert len(stored) <= MAX_ERROR_MESSAGE_LENGTH
    assert secret[:5] not in stored[-10:]
    assert REDACTED[:5] in stored
