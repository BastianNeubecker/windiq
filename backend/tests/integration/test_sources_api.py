"""WindIQApiClient against a respx-mocked API with fault injection."""

from __future__ import annotations

import gzip
import json
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta, timezone

import httpx
import pytest
import respx

from tests.integration.conftest import FakeClock, token_response
from windiq.sources import (
    MeasurementSource,
    RetryPolicy,
    SourceAuthError,
    SourceProtocolError,
    SourceRequestError,
    SourceUnavailableError,
    WindIQApiClient,
)

ClientFactory = Callable[..., WindIQApiClient]

MAST = {
    "id": "WIQ-MM-01",
    "name": "Messmast Spreewald",
    "latitude": 51.87,
    "longitude": 14.04,
    "measurement_height_m": 100,
    "operator": "WindIQ",
    "commissioned_at": "2023-04-01",
}
TURBINE = {
    "id": "WIQ-T36",
    "name": "Ref",
    "rated_power_kw": 3600,
    "hub_height_m": 140,
    "rotor_diameter_m": 136,
    "cut_in_wind_speed_ms": 3.0,
    "cut_out_wind_speed_ms": 25.0,
    "power_curve": [{"wind_speed_ms": 3.0, "power_kw": 55.0}],
    "version": 49,
    "updated_at": "2026-12-02T08:00:00Z",
}
SITE = {
    "id": "WIQ-SITE-01",
    "name": "Windpark",
    "mast_id": "WIQ-MM-01",
    "shear_exponent": 0.2,
    "losses": {"availability": 0.03, "electrical": 0.02, "wake": 0.06},
    "uncertainty": 0.1,
    "version": 49,
    "updated_at": "2026-12-02T08:00:00Z",
}


def row(hour: int, speed: float | str | None = 6.5) -> dict[str, object]:
    return {
        "timestamp": f"2026-10-20T{hour:02d}:00:00Z",
        "wind_speed": speed,
        "unit": "m/s",
        "wind_direction_deg": 240,
        "version": 1,
        "updated_at": f"2026-10-20T{hour:02d}:05:00Z",
    }


def page(rows: list[object], cursor: str | None = None) -> dict[str, object]:
    return {"data": rows, "next_cursor": cursor}


def mock_auth(api: respx.MockRouter, *tokens: str) -> respx.Route:
    responses = [httpx.Response(200, json=token_response(t)) for t in tokens or ("tok-1-abcdefgh",)]
    return api.post("/auth/token").mock(side_effect=responses)


# --- auth -------------------------------------------------------------------


def test_token_is_cached_across_requests(api: respx.MockRouter, make_client: ClientFactory) -> None:
    auth = mock_auth(api)
    mast = api.get("/v1/mast").respond(200, json=MAST)
    client = make_client()

    client.fetch_mast()
    client.fetch_mast()

    assert auth.call_count == 1
    assert mast.call_count == 2
    assert mast.calls.last.request.headers["Authorization"] == "Bearer tok-1-abcdefgh"
    sent = auth.calls.last.request.read()
    assert b'"grant_type":"client_credentials"' in sent


def test_token_refreshed_60s_before_expiry(
    api: respx.MockRouter, make_client: ClientFactory, clock: FakeClock
) -> None:
    auth = mock_auth(api, "tok-1-abcdefgh", "tok-2-abcdefgh")
    mast = api.get("/v1/mast").respond(200, json=MAST)
    client = make_client()

    client.fetch_mast()
    clock.now += 3600 - 61  # still valid
    client.fetch_mast()
    assert auth.call_count == 1
    clock.now += 2  # within the 60 s margin
    client.fetch_mast()

    assert auth.call_count == 2
    assert mast.calls.last.request.headers["Authorization"] == "Bearer tok-2-abcdefgh"
    assert client.stats.auth_refreshes == 2


def test_401_triggers_single_reauth(api: respx.MockRouter, make_client: ClientFactory) -> None:
    auth = mock_auth(api, "tok-1-abcdefgh", "tok-2-abcdefgh")
    mast = api.get("/v1/mast").mock(
        side_effect=[
            httpx.Response(401, json={"detail": "expired"}),
            httpx.Response(200, json=MAST),
        ]
    )
    client = make_client()

    assert client.fetch_mast().id == "WIQ-MM-01"
    assert auth.call_count == 2
    assert mast.calls[1].request.headers["Authorization"] == "Bearer tok-2-abcdefgh"


def test_persistent_401_fails_after_one_reauth(
    api: respx.MockRouter, make_client: ClientFactory
) -> None:
    auth = mock_auth(api, "tok-1-abcdefgh", "tok-2-abcdefgh")
    mast = api.get("/v1/mast").respond(401, json={"detail": "nope"})

    with pytest.raises(SourceAuthError, match="401"):
        make_client().fetch_mast()
    assert auth.call_count == 2
    assert mast.call_count == 2


def test_invalid_client_is_auth_error_without_retry(
    api: respx.MockRouter, make_client: ClientFactory
) -> None:
    auth = api.post("/auth/token").respond(401, json={"detail": "invalid_client"})

    with pytest.raises(SourceAuthError):
        make_client().fetch_mast()
    assert auth.call_count == 1


def test_token_endpoint_503_is_retried(
    api: respx.MockRouter, make_client: ClientFactory, clock: FakeClock
) -> None:
    api.post("/auth/token").mock(
        side_effect=[
            httpx.Response(503),
            httpx.Response(503),
            httpx.Response(200, json=token_response()),
        ]
    )
    api.get("/v1/mast").respond(200, json=MAST)
    client = make_client()

    client.fetch_mast()
    assert client.stats.retries == 2
    assert len(clock.sleeps) == 2


def test_malformed_token_payload(api: respx.MockRouter, make_client: ClientFactory) -> None:
    api.post("/auth/token").respond(200, json={"access_token": "tok-x-abcdefgh"})
    with pytest.raises(SourceProtocolError, match="token endpoint") as exc_info:
        make_client().fetch_mast()
    assert "tok-x" not in str(exc_info.value)


# --- retries ----------------------------------------------------------------


def test_503_series_then_success(
    api: respx.MockRouter, make_client: ClientFactory, clock: FakeClock
) -> None:
    mock_auth(api)
    api.get("/v1/site").mock(
        side_effect=[httpx.Response(503)] * 3 + [httpx.Response(200, json=SITE)]
    )
    client = make_client()

    site = client.fetch_site()

    assert site.version == 49
    assert client.stats.retries == 3
    assert client.stats.errors_by_kind["503"] == 3
    assert client.stats.requests == 5  # 1 auth + 4 site
    # full jitter: each delay within [0, base * 2**(n-1)]
    for n, delay in enumerate(clock.sleeps, start=1):
        assert 0 <= delay <= 0.5 * 2 ** (n - 1)


def test_503_forever_raises_after_max_attempts(
    api: respx.MockRouter, make_client: ClientFactory
) -> None:
    mock_auth(api)
    route = api.get("/v1/turbine").respond(503)
    client = make_client(retry=RetryPolicy(max_attempts=4, deadline_seconds=600))

    with pytest.raises(SourceUnavailableError, match="after 4 attempts") as exc_info:
        client.fetch_turbine()
    assert route.call_count == 4
    assert exc_info.value.attempts == 4
    assert exc_info.value.last_status == 503
    assert client.stats.retries == 3


def test_deadline_stops_retrying_early(
    api: respx.MockRouter, make_client: ClientFactory, clock: FakeClock
) -> None:
    mock_auth(api)
    route = api.get("/v1/turbine").mock(
        return_value=httpx.Response(503, headers={"Retry-After": "40"})
    )
    client = make_client(retry=RetryPolicy(max_attempts=10, deadline_seconds=100))

    with pytest.raises(SourceUnavailableError, match="deadline"):
        client.fetch_turbine()
    assert route.call_count == 3  # 0s, 40s, 80s; next would end at 120s
    assert clock.sleeps == [40.0, 40.0]


def test_429_honours_retry_after(
    api: respx.MockRouter, make_client: ClientFactory, clock: FakeClock
) -> None:
    mock_auth(api)
    api.get("/v1/mast").mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "7"}),
            httpx.Response(200, json=MAST),
        ]
    )
    client = make_client()

    client.fetch_mast()

    assert clock.sleeps == [7.0]
    assert client.stats.errors_by_kind["429"] == 1


def test_429_retry_after_http_date(
    api: respx.MockRouter, make_client: ClientFactory, clock: FakeClock
) -> None:
    mock_auth(api)
    when = (datetime.now(UTC) + timedelta(seconds=30)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    api.get("/v1/mast").mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": when}),
            httpx.Response(200, json=MAST),
        ]
    )

    make_client().fetch_mast()

    assert len(clock.sleeps) == 1
    assert 25 <= clock.sleeps[0] <= 31


@pytest.mark.parametrize(
    "error",
    [httpx.ConnectError("refused"), httpx.ReadTimeout("slow"), httpx.RemoteProtocolError("eof")],
)
def test_transport_errors_are_retried(
    api: respx.MockRouter, make_client: ClientFactory, error: Exception
) -> None:
    mock_auth(api)
    api.get("/v1/mast").mock(side_effect=[error, error, httpx.Response(200, json=MAST)])
    client = make_client()

    client.fetch_mast()

    assert client.stats.retries == 2
    kind = "timeout" if isinstance(error, httpx.TimeoutException) else "transport_error"
    assert client.stats.errors_by_kind[kind] == 2


def test_connection_error_forever(api: respx.MockRouter, make_client: ClientFactory) -> None:
    mock_auth(api)
    api.get("/v1/mast").mock(side_effect=httpx.ConnectError("refused"))
    client = make_client(retry=RetryPolicy(max_attempts=3))

    with pytest.raises(SourceUnavailableError, match="ConnectError"):
        client.fetch_mast()


def test_non_retryable_4xx(api: respx.MockRouter, make_client: ClientFactory) -> None:
    mock_auth(api)
    route = api.get("/v1/measurements").respond(422, json={"detail": []})
    client = make_client()

    with pytest.raises(SourceRequestError) as exc_info:
        next(client.iter_measurement_pages())
    assert exc_info.value.status_code == 422
    assert route.call_count == 1


# --- throttling -------------------------------------------------------------


def test_throttles_when_rate_limit_low(
    api: respx.MockRouter, make_client: ClientFactory, clock: FakeClock
) -> None:
    mock_auth(api)
    api.get("/v1/mast").mock(
        side_effect=[
            httpx.Response(
                200, json=MAST, headers={"X-RateLimit-Limit": "60", "X-RateLimit-Remaining": "3"}
            ),
            httpx.Response(
                200, json=MAST, headers={"X-RateLimit-Limit": "60", "X-RateLimit-Remaining": "0"}
            ),
            httpx.Response(
                200, json=MAST, headers={"X-RateLimit-Limit": "60", "X-RateLimit-Remaining": "40"}
            ),
            httpx.Response(200, json=MAST),
        ]
    )
    client = make_client()

    for _ in range(4):
        client.fetch_mast()

    assert clock.sleeps == [1.0, 60.0]
    assert client.stats.throttle_sleeps == 2


# --- pagination -------------------------------------------------------------


def test_pagination_follows_cursor(api: respx.MockRouter, make_client: ClientFactory) -> None:
    mock_auth(api)
    route = api.get("/v1/measurements").mock(
        side_effect=[
            httpx.Response(200, json=page([row(0), row(1)], "c1")),
            httpx.Response(503),
            httpx.Response(200, json=page([row(2)], "c2")),
            httpx.Response(200, json=page([row(3)], None)),
        ]
    )
    client = make_client(page_size=2)

    pages = list(client.iter_measurement_pages())

    assert [len(p.data) for p in pages] == [2, 1, 1]
    params = [dict(call.request.url.params) for call in route.calls]
    assert params[0] == {"limit": "2"}
    assert params[2] == {"limit": "2", "cursor": "c1"}
    assert params[3] == {"limit": "2", "cursor": "c2"}


def test_iter_measurements_flattens(api: respx.MockRouter, make_client: ClientFactory) -> None:
    mock_auth(api)
    api.get("/v1/measurements").mock(
        side_effect=[
            httpx.Response(200, json=page([row(0), row(1)], "c1")),
            httpx.Response(200, json=page([row(2)], None)),
        ]
    )
    rows = list(make_client().iter_measurements())
    assert [r.timestamp for r in rows] == [
        "2026-10-20T00:00:00Z",
        "2026-10-20T01:00:00Z",
        "2026-10-20T02:00:00Z",
    ]


def test_updated_since_and_since_params(api: respx.MockRouter, make_client: ClientFactory) -> None:
    mock_auth(api)
    route = api.get("/v1/measurements").respond(200, json=page([], None))
    client = make_client()

    cest = timezone(timedelta(hours=2))
    list(client.iter_measurement_pages(updated_since=datetime(2026, 12, 2, 10, 50, tzinfo=cest)))
    list(client.iter_measurement_pages(since=datetime(2026, 1, 1, tzinfo=UTC)))

    first, second = (dict(c.request.url.params) for c in route.calls)
    assert first == {"limit": "500", "updated_since": "2026-12-02T08:50:00Z"}
    assert second == {"limit": "500", "since": "2026-01-01T00:00:00Z"}


def test_naive_datetime_rejected(make_client: ClientFactory) -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        next(make_client().iter_measurement_pages(since=datetime(2026, 1, 1)))


def test_repeated_cursor_is_detected(api: respx.MockRouter, make_client: ClientFactory) -> None:
    mock_auth(api)
    api.get("/v1/measurements").respond(200, json=page([row(0)], "same"))

    with pytest.raises(SourceProtocolError, match="pagination loop"):
        list(make_client().iter_measurement_pages())


# --- malformed payloads -----------------------------------------------------


def test_malformed_json(api: respx.MockRouter, make_client: ClientFactory) -> None:
    mock_auth(api)
    api.get("/v1/measurements").respond(
        200, content=b'{"data": [', headers={"content-type": "application/json"}
    )

    with pytest.raises(SourceProtocolError, match="malformed JSON from /v1/measurements"):
        next(make_client().iter_measurement_pages())


def test_html_error_page_with_200(api: respx.MockRouter, make_client: ClientFactory) -> None:
    mock_auth(api)
    api.get("/v1/mast").respond(200, text="<html>gateway</html>")
    with pytest.raises(SourceProtocolError, match="malformed JSON"):
        make_client().fetch_mast()


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ([], "must be a JSON object"),
        ({"items": []}, "no 'data' list"),
        ({"data": [], "next_cursor": 5}, "next_cursor"),
    ],
)
def test_unexpected_page_shape(
    api: respx.MockRouter, make_client: ClientFactory, payload: object, message: str
) -> None:
    mock_auth(api)
    api.get("/v1/measurements").respond(200, json=payload)
    with pytest.raises(SourceProtocolError, match=message):
        next(make_client().iter_measurement_pages())


def test_unexpected_master_data_shape(api: respx.MockRouter, make_client: ClientFactory) -> None:
    mock_auth(api)
    api.get("/v1/turbine").respond(200, json={**TURBINE, "power_curve": "n/a"})
    with pytest.raises(SourceProtocolError, match="unexpected payload shape from /v1/turbine"):
        make_client().fetch_turbine()


def test_bad_rows_are_rejected_not_fatal(api: respx.MockRouter, make_client: ClientFactory) -> None:
    mock_auth(api)
    bad_ts = {**row(1), "timestamp": "2026-10-20 01:00"}  # no offset
    no_version = {k: v for k, v in row(2).items() if k != "version"}
    api.get("/v1/measurements").respond(200, json=page([row(0), bad_ts, no_version, "junk"]))

    (result,) = make_client().iter_measurement_pages()

    assert len(result.data) == 1
    assert [r.index for r in result.rejected] == [1, 2, 3]
    assert "timestamp" in result.rejected[0].reason
    assert "version" in result.rejected[1].reason


# --- master data ------------------------------------------------------------


def test_fetch_master_data(api: respx.MockRouter, make_client: ClientFactory) -> None:
    mock_auth(api)
    api.get("/v1/mast").respond(200, json={**MAST, "new_field": 1})
    api.get("/v1/turbine").respond(200, json=TURBINE)
    api.get("/v1/site").respond(200, json=SITE)
    client = make_client()

    master = client.fetch_master_data()

    assert isinstance(client, MeasurementSource)
    assert master.mast.measurement_height_m == 100.0
    assert master.mast.source_payload["new_field"] == 1
    assert master.turbine.power_curve[0].power_kw == 55.0
    assert master.turbine.updated_at_parsed == datetime(2026, 12, 2, 8, tzinfo=UTC)
    assert master.site.losses.wake == 0.06
    assert client.stats.snapshot()["requests"] == 4


def test_reset_stats(api: respx.MockRouter, make_client: ClientFactory) -> None:
    mock_auth(api)
    api.get("/v1/mast").respond(200, json=MAST)
    client = make_client()
    client.fetch_mast()

    previous = client.reset_stats()

    assert previous.requests == 2
    assert client.stats.requests == 0


# --- response size and time bounds -------------------------------------------


def _chunks(total: int, size: int = 1024) -> Iterator[bytes]:
    for _ in range(total // size):
        yield b" " * size


def test_declared_oversized_response_is_rejected(
    api: respx.MockRouter, make_client: ClientFactory
) -> None:
    mock_auth(api)
    route = api.get("/v1/measurements").respond(200, content=b" " * 5000)
    with pytest.raises(SourceProtocolError, match="exceeds 4096 bytes"):
        next(make_client(max_response_bytes=4096).iter_measurement_pages())
    assert route.call_count == 1  # not retried: the next attempt would get the same body


def test_streamed_oversized_response_is_rejected(
    api: respx.MockRouter, make_client: ClientFactory
) -> None:
    """No Content-Length (chunked): the cap is enforced while reading."""
    mock_auth(api)
    api.get("/v1/measurements").mock(
        side_effect=lambda _request: httpx.Response(200, content=_chunks(100_000))
    )
    client = make_client(max_response_bytes=10_000)
    with pytest.raises(SourceProtocolError, match="exceeds 10000 bytes"):
        next(client.iter_measurement_pages())
    assert client.stats.errors_by_kind["response_too_large"] == 1


def test_compressed_response_is_capped_after_decoding(
    api: respx.MockRouter, make_client: ClientFactory
) -> None:
    mock_auth(api)
    bomb = gzip.compress(b" " * 200_000)
    assert len(bomb) < 10_000
    api.get("/v1/measurements").respond(200, content=bomb, headers={"content-encoding": "gzip"})
    with pytest.raises(SourceProtocolError, match="exceeds 10000 bytes"):
        next(make_client(max_response_bytes=10_000).iter_measurement_pages())


def test_compressed_response_within_cap_is_decoded(
    api: respx.MockRouter, make_client: ClientFactory
) -> None:
    mock_auth(api)
    body = json.dumps(page([row(0), row(1)])).encode()
    api.get("/v1/measurements").respond(
        200,
        content=gzip.compress(body),
        headers={"content-encoding": "gzip", "content-type": "application/json"},
    )
    result = next(make_client().iter_measurement_pages())
    assert len(result.data) == 2


def test_slowly_dribbling_response_hits_the_deadline(
    api: respx.MockRouter, make_client: ClientFactory, clock: FakeClock
) -> None:
    """httpx's timeout is per read; the per-attempt deadline bounds the whole body."""
    mock_auth(api)

    def dribble() -> Iterator[bytes]:
        for _ in range(10):
            clock.now += 20.0  # each chunk arrives just within the read timeout
            yield b" "

    route = api.get("/v1/measurements").mock(
        side_effect=lambda _request: httpx.Response(200, content=dribble())
    )
    client = make_client(
        request_deadline_seconds=60.0, retry=RetryPolicy(max_attempts=2, deadline_seconds=600)
    )
    with pytest.raises(SourceUnavailableError, match="last: ReadTimeout"):
        next(client.iter_measurement_pages())
    assert route.call_count == 2  # treated like a timeout: retried
    assert client.stats.errors_by_kind["timeout"] == 2
