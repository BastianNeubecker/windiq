"""HTTP API over a seeded database."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from tests.integration.fakes import START, FakeSource, row, rows
from windiq.api.app import create_app
from windiq.api.health import (
    CONSECUTIVE_FAILURES_DEGRADED,
    MEASUREMENT_AGE_DEGRADED,
    NO_SUCCESS_DOWN,
    STALE_AFTER,
)
from windiq.calc import run_calculation
from windiq.config import Settings
from windiq.core import GapPolicy
from windiq.db.models import Calculation, IngestRun, Measurement
from windiq.ingest import run_ingest
from windiq.sources import SourceUnavailableError

pytestmark = pytest.mark.db

T0 = START + timedelta(hours=72)  # one hour after the newest measurement hour (71)
RELEASE = "3f2c1d0e9b8a7f6e5d4c3b2a1f0e9d8c7b6a5f4e"


def settings(database_url: str) -> Settings:
    return Settings(
        windiq_client_id="test",
        windiq_client_secret=SecretStr("test-secret"),
        database_url=SecretStr(database_url),
        cors_origins=["http://localhost:3000"],
        heartbeat_url=None,
        sentry_dsn=None,
        windiq_release=RELEASE,
    )


def at(moment: datetime) -> Callable[[], datetime]:
    return lambda: moment


@pytest.fixture
def source() -> FakeSource:
    return FakeSource(measurements=rows(72))


@pytest.fixture
def make_client(database_url: str, engine: Engine) -> Callable[[datetime], TestClient]:
    def build(now: datetime = T0 + timedelta(minutes=1)) -> TestClient:
        app = create_app(settings(database_url), engine=engine, clock=at(now), configure_logs=False)
        return TestClient(app)

    return build


def seed(factory: sessionmaker[Session], source: FakeSource, now: datetime = T0) -> None:
    run_ingest(factory, source, clock=at(now))
    run_calculation(factory, GapPolicy.EXTRAPOLATE, clock=at(now))


def fail_run(factory: sessionmaker[Session], source: FakeSource, now: datetime) -> None:
    source.fail_after_pages = 0
    with pytest.raises(SourceUnavailableError):
        run_ingest(factory, source, clock=at(now))
    source.fail_after_pages = None


def test_no_calculation_yet(
    factory: sessionmaker[Session], make_client: Callable[..., TestClient]
) -> None:
    client = make_client()
    response = client.get("/api/v1/yield")
    assert response.status_code == 503
    assert response.headers["retry-after"] == "60"
    status = client.get("/api/v1/status").json()
    assert status["status"] == "down"
    assert "no successful sync yet" in status["reasons"]


def test_yield(
    factory: sessionmaker[Session], source: FakeSource, make_client: Callable[..., TestClient]
) -> None:
    seed(factory, source)
    body = make_client().get("/api/v1/yield").json()

    assert body["calculation_id"] == 1
    assert body["cause"] == "initial"
    assert body["stale"] is False
    assert body["stale_since"] is None
    assert body["valid_hours"] == 72
    assert body["p50_mwh"] == body["headline"]["p50_mwh"] == body["extrapolated"]["p50_mwh"]
    assert body["p90_mwh"] < body["p50_mwh"]
    assert body["measured_only"]["p50_mwh"] < body["p50_mwh"]
    assert [s["name"] for s in body["headline"]["loss_chain"]] == [
        "availability",
        "electrical",
        "wake",
    ]
    assert body["losses"] == {"availability": 0.03, "electrical": 0.02, "wake": 0.06}
    assert body["master_versions"]["turbine"] == {"external_id": "T-1", "version": 49}
    assert body["hub_height_m"] == 140


def test_yield_fill_policy_exposes_all_variants_and_breakdown(
    factory: sessionmaker[Session], make_client: Callable[..., TestClient]
) -> None:
    data = [r for i, r in enumerate(rows(72)) if i not in (10, 11, 40, 41, 42, 43)]
    run_ingest(factory, FakeSource(measurements=data), clock=at(T0))
    run_calculation(factory, GapPolicy.FILL, clock=at(T0))
    client = make_client()

    body = client.get("/api/v1/yield").json()
    assert body["gap_policy"] == "fill"
    assert body["p50_mwh"] == body["headline"]["p50_mwh"] == body["filled"]["p50_mwh"]
    assert body["gross_filled_mwh"] == pytest.approx(body["filled"]["gross_mwh"])
    gap = body["gap_fill"]
    assert gap["interpolated_hours"] == 2  # the 2 h run; the 4 h run is month-filled
    assert gap["month_filled_hours"] == 8760 - 66 - 2
    assert gap["fallback_hours"] == gap["month_filled_hours"]  # 66 h: every pool too small
    assert len(gap["month_pools"]) == 12
    assert body["measured_only"]["gross_mwh"] <= body["filled"]["gross_mwh"]
    monthly = client.get("/api/v1/yield/monthly").json()["months"]
    assert monthly[-1]["filled_hours"] == 6
    assert monthly[-1]["filled_mwh"] > 0


def test_snapshot_before_method_v2_is_still_served(
    factory: sessionmaker[Session], source: FakeSource, make_client: Callable[..., TestClient]
) -> None:
    seed(factory, source)
    with factory() as s, s.begin():
        calc = s.get(Calculation, 1)
        assert calc is not None
        old = {
            k: v
            for k, v in calc.result.items()
            if k not in {"filled", "gross_filled_mwh", "gap_fill"}
        }
        old["monthly"] = [
            {k: v for k, v in m.items() if not k.startswith("filled")} for m in old["monthly"]
        ]
        calc.result = old
    client = make_client()

    body = client.get("/api/v1/yield").json()
    assert body["filled"] is None
    assert body["gap_fill"] is None
    assert body["gross_filled_mwh"] is None
    monthly = client.get("/api/v1/yield/monthly").json()["months"]
    assert monthly[-1]["filled_hours"] is None


def test_distribution_endpoints(
    factory: sessionmaker[Session], source: FakeSource, make_client: Callable[..., TestClient]
) -> None:
    seed(factory, source)
    client = make_client()

    monthly = client.get("/api/v1/yield/monthly").json()["months"]
    assert monthly[-1] == {
        "month": "2026-01",
        "valid_hours": 72,
        "gross_measured_mwh": pytest.approx(monthly[-1]["gross_measured_mwh"]),
        "filled_hours": 0,
        "filled_mwh": 0.0,
    }
    assert sum(m["filled_hours"] for m in monthly) == 8760 - 72
    curve = client.get("/api/v1/yield/power-curve").json()
    assert curve["cut_in_ms"] == 3
    assert len(curve["curve"]) == 26
    assert sum(b["hours"] for b in curve["bins"]) == 72
    rose = client.get("/api/v1/yield/wind-rose").json()["sectors"]
    assert len(rose) == 12
    assert sum(s["hours"] for s in rose) == 72


def test_quality_grid(
    factory: sessionmaker[Session], make_client: Callable[..., TestClient]
) -> None:
    data = rows(72)
    data[5] = row(5, -999.0)
    data[30] = row(30, 30.0, unit="km/h")
    data[40] = row(40, 7.0, version=2)
    del data[50]
    seed(factory, FakeSource(measurements=data))

    body = make_client().get("/api/v1/quality").json()

    assert body["flag_counts"]["sentinel"] == 1
    assert body["flag_counts"]["converted_unit"] == 1
    assert body["funnel"]["hours_present"] == 71
    assert body["funnel"]["valid_hours"] == 70
    assert body["funnel"]["invalid_hours"] == 1
    assert body["funnel"]["hours_missing"] == 8760 - 71
    days = {d["date"]: d for d in body["days"]}
    assert len(days) == 365  # window ends at midnight: exactly 365 full days
    assert sum(d["expected_hours"] for d in body["days"]) == 8760
    assert days["2026-01-01"] == {
        "date": "2026-01-01",
        "expected_hours": 24,
        "valid": 23,
        "invalid": 1,
        "missing": 0,
        "corrected": 0,
    }
    assert days["2026-01-02"]["corrected"] == 1
    assert days["2026-01-03"]["missing"] == 1
    assert days["2025-06-01"]["missing"] == 24


def test_changelog_and_history(
    factory: sessionmaker[Session], source: FakeSource, make_client: Callable[..., TestClient]
) -> None:
    seed(factory, source)
    source.measurements[10] = row(10, 12.0, version=2, updated_at=T0)
    seed(factory, source, now=T0 + timedelta(minutes=5))
    client = make_client(T0 + timedelta(minutes=6))

    entries = client.get("/api/v1/changelog").json()["entries"]
    assert [e["cause"] for e in entries] == ["revised_measurements", "initial"]
    assert entries[0]["delta_p50_mwh"] == pytest.approx(
        entries[0]["p50_mwh"] - entries[1]["p50_mwh"]
    )
    assert entries[0]["details"] == {"revised_hours": 1}
    assert entries[0]["previous_calculation_id"] == entries[1]["calculation_id"]

    points = client.get("/api/v1/history").json()["points"]
    assert [p["calculation_id"] for p in points] == [1, 2]
    assert client.get("/api/v1/changelog?limit=1").json()["entries"][0]["calculation_id"] == 2
    assert client.get("/api/v1/changelog?limit=0").status_code == 422


def test_measurements_bounded(
    factory: sessionmaker[Session], source: FakeSource, make_client: Callable[..., TestClient]
) -> None:
    seed(factory, source)
    client = make_client()

    default = client.get("/api/v1/measurements").json()
    assert default["count"] == 72
    assert default["to"] == "2026-01-04T00:00:00Z"
    window = client.get(
        "/api/v1/measurements",
        params={"from": "2026-01-01T10:00:00Z", "to": "2026-01-01T12:00:00Z"},
    ).json()
    assert [m["ts_utc"] for m in window["items"]] == [
        "2026-01-01T10:00:00Z",
        "2026-01-01T11:00:00Z",
    ]
    assert window["items"][0]["valid"] is True

    too_long = client.get(
        "/api/v1/measurements",
        params={"from": "2025-12-01T00:00:00Z", "to": "2026-01-01T00:00:01Z"},
    )
    assert too_long.status_code == 422
    assert too_long.json()["detail"] == "range exceeds 31 days"
    month = client.get(
        "/api/v1/measurements",
        params={"from": "2025-12-04T00:00:00Z", "to": "2026-01-04T00:00:00Z"},
    )
    assert month.status_code == 200
    assert month.json()["count"] == 72
    naive = client.get("/api/v1/measurements", params={"from": "2026-01-01T00:00:00"})
    assert naive.status_code == 422
    reversed_range = client.get(
        "/api/v1/measurements",
        params={"from": "2026-01-02T00:00:00Z", "to": "2026-01-01T00:00:00Z"},
    )
    assert reversed_range.status_code == 422


def test_status_ok(factory: sessionmaker[Session], make_client: Callable[..., TestClient]) -> None:
    year = FakeSource(measurements=rows(8760), page_size=5000)
    now = START + timedelta(hours=8760)
    seed(factory, year, now)
    body = make_client(now + timedelta(minutes=1)).get("/api/v1/status").json()
    assert body["status"] == "ok"
    assert body["reasons"] == []
    assert body["database"] == "ok"
    assert body["last_run"]["status"] == "ok"
    assert body["consecutive_failures"] == 0
    assert body["newest_measurement_age_s"] == pytest.approx(3660)
    assert body["calculation_id"] == 1
    assert body["thresholds"]["consecutive_failures_degraded"] == CONSECUTIVE_FAILURES_DEGRADED
    assert body["version"] == RELEASE


def test_status_degraded_on_old_measurements(
    factory: sessionmaker[Session], source: FakeSource, make_client: Callable[..., TestClient]
) -> None:
    seed(factory, source)
    later = START + timedelta(hours=71) + MEASUREMENT_AGE_DEGRADED + timedelta(minutes=1)
    run_ingest(factory, source, clock=at(later))  # fresh sync, but nothing new upstream
    body = make_client(later).get("/api/v1/status").json()
    assert body["status"] == "degraded"
    assert "newest measurement is older than 2 h" in body["reasons"]
    assert body["stale"] is False


def test_failed_run_marks_yield_stale(
    factory: sessionmaker[Session], source: FakeSource, make_client: Callable[..., TestClient]
) -> None:
    seed(factory, source)
    failed_at = T0 + timedelta(minutes=5)
    fail_run(factory, source, failed_at)
    client = make_client(T0 + timedelta(minutes=6))

    body = client.get("/api/v1/yield").json()
    assert body["calculation_id"] == 1  # last good calculation is still served
    assert body["stale"] is True
    assert body["stale_since"] == "2026-01-04T00:05:00Z"
    status = client.get("/api/v1/status").json()
    # A single failure is not degraded yet (only the low test coverage is reported).
    assert not any("consecutive" in reason for reason in status["reasons"])
    assert status["consecutive_failures"] == 1


def test_status_degraded_after_repeated_failures(
    factory: sessionmaker[Session], source: FakeSource, make_client: Callable[..., TestClient]
) -> None:
    seed(factory, source)
    for i in range(CONSECUTIVE_FAILURES_DEGRADED):
        fail_run(factory, source, T0 + timedelta(minutes=5 * (i + 1)))
    body = make_client(T0 + timedelta(minutes=20)).get("/api/v1/status").json()
    assert body["status"] == "degraded"
    assert f"{CONSECUTIVE_FAILURES_DEGRADED} consecutive failed runs" in body["reasons"]
    assert body["stale"] is True
    assert body["failed_runs_24h"] == CONSECUTIVE_FAILURES_DEGRADED


def test_status_down_without_recent_success(
    factory: sessionmaker[Session], source: FakeSource, make_client: Callable[..., TestClient]
) -> None:
    seed(factory, source)
    now = T0 + NO_SUCCESS_DOWN + timedelta(minutes=1)
    client = make_client(now)
    body = client.get("/api/v1/status").json()
    assert body["status"] == "down"
    assert body["reasons"][0] == "no successful sync for more than 6 h"
    yield_body = client.get("/api/v1/yield").json()
    assert yield_body["stale"] is True
    assert yield_body["stale_since"] == "2026-01-04T00:00:00Z"


def test_stale_after_quiet_period(
    factory: sessionmaker[Session], source: FakeSource, make_client: Callable[..., TestClient]
) -> None:
    seed(factory, source)
    body = make_client(T0 + STALE_AFTER + timedelta(seconds=1)).get("/api/v1/yield").json()
    assert body["stale"] is True


def test_database_down(database_url: str) -> None:
    broken = create_engine("postgresql+psycopg://nobody:x@127.0.0.1:1/none", pool_pre_ping=False)
    app = create_app(settings(database_url), engine=broken, configure_logs=False)
    client = TestClient(app)
    assert client.get("/healthz").json() == {"status": "ok", "version": RELEASE}
    ready = client.get("/readyz")
    assert ready.status_code == 503
    status = client.get("/api/v1/status")
    assert status.status_code == 503
    assert status.json()["status"] == "down"
    assert status.json()["reasons"] == ["database unavailable"]
    assert status.json()["version"] == RELEASE
    assert client.get("/api/v1/yield").status_code == 503


def test_readyz_and_cors(
    factory: sessionmaker[Session], make_client: Callable[..., TestClient]
) -> None:
    client = make_client()
    assert client.get("/readyz").json() == {"status": "ready", "database": "ok"}
    allowed = client.get("/healthz", headers={"Origin": "http://localhost:3000"})
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
    other = client.get("/healthz", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in other.headers


def test_openapi_documents_endpoints(make_client: Callable[..., TestClient]) -> None:
    paths = make_client().get("/openapi.json").json()["paths"]
    for path in (
        "/api/v1/yield",
        "/api/v1/yield/monthly",
        "/api/v1/yield/power-curve",
        "/api/v1/yield/wind-rose",
        "/api/v1/quality",
        "/api/v1/history",
        "/api/v1/changelog",
        "/api/v1/measurements",
        "/api/v1/status",
        "/api/v1/runs",
        "/healthz",
        "/readyz",
    ):
        assert path in paths


def test_openapi_documents_version(make_client: Callable[..., TestClient]) -> None:
    schemas = make_client().get("/openapi.json").json()["components"]["schemas"]
    for name in ("StatusResponse", "Liveness"):
        version = schemas[name]["properties"]["version"]
        assert "git commit SHA" in version["description"]
        assert "version" in schemas[name]["required"]


def test_low_coverage_is_flagged_and_degrades_status(
    factory: sessionmaker[Session], source: FakeSource, make_client: Callable[..., TestClient]
) -> None:
    seed(factory, source)  # 72 h of 8760: far below the extrapolation threshold
    client = make_client()

    body = client.get("/api/v1/yield").json()
    assert body["coverage_sufficient"] is False
    assert any("coverage" in w for w in body["warnings"])

    status = client.get("/api/v1/status").json()
    assert status["status"] == "degraded"
    assert any("coverage 0.8%" in reason for reason in status["reasons"])
    assert status["thresholds"]["min_coverage_for_extrapolation"] == 0.9


def test_future_timestamp_does_not_move_window(
    factory: sessionmaker[Session], make_client: Callable[..., TestClient]
) -> None:
    data = [*rows(72), row(24 * 40, 9.0)]  # one stray row 40 days ahead
    seed(factory, FakeSource(measurements=data))
    client = make_client()

    body = client.get("/api/v1/yield").json()
    assert body["window_end"] == "2026-01-04T00:00:00Z"
    assert body["valid_hours"] == 72
    assert body["future_rows"] == 1
    assert any("future" in w for w in body["warnings"])
    status = client.get("/api/v1/status").json()
    assert status["newest_measurement_at"] == "2026-01-03T23:00:00Z"
    items = client.get("/api/v1/measurements").json()["items"]
    assert items[-1]["ts_utc"] == "2026-01-03T23:00:00Z"


def test_future_flag_is_reassessed_once_the_time_has_come(
    factory: sessionmaker[Session], source: FakeSource
) -> None:
    source.measurements.append(row(80, 9.0))  # 9 h ahead of T0
    seed(factory, source)
    hour = START + timedelta(hours=80)
    with factory() as s:
        stored = s.get(Measurement, ("MM-1", hour))
        assert stored is not None
        assert (stored.quality_flag, stored.wind_speed_ms) == ("future_timestamp", None)

    run_ingest(factory, source, clock=at(hour))
    with factory() as s:
        stored = s.get(Measurement, ("MM-1", hour))
        assert stored is not None
        assert (stored.quality_flag, stored.wind_speed_ms) == ("ok", 9.0)


def test_read_endpoints_are_cacheable_and_compressed(
    factory: sessionmaker[Session], source: FakeSource, make_client: Callable[..., TestClient]
) -> None:
    seed(factory, source)
    client = make_client()

    for path in ("/api/v1/yield", "/api/v1/measurements", "/api/v1/quality", "/api/v1/history"):
        response = client.get(path, headers={"Accept-Encoding": "gzip"})
        assert response.status_code == 200, path
        assert response.headers["cache-control"] == "public, max-age=60", path
    big = client.get("/api/v1/measurements", headers={"Accept-Encoding": "gzip"})
    assert big.headers["content-encoding"] == "gzip"
    assert client.get("/api/v1/status").headers["cache-control"] == "no-store"
    assert client.get("/api/v1/runs").headers["cache-control"] == "no-store"
    assert client.get("/healthz").headers["cache-control"] == "no-store"


def test_errors_are_not_cached(
    factory: sessionmaker[Session], make_client: Callable[..., TestClient]
) -> None:
    response = make_client().get("/api/v1/yield")
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"


def test_runs_newest_first_with_24h_summary(
    factory: sessionmaker[Session], source: FakeSource, make_client: Callable[..., TestClient]
) -> None:
    with factory() as s, s.begin():  # an old run outside the 24 h window
        s.add(
            IngestRun(
                started_at=T0 - timedelta(days=2),
                finished_at=T0 - timedelta(days=2) + timedelta(seconds=3),
                status="ok",
                trigger="worker",
                http_requests=7,
            )
        )
    seed(factory, source)
    fail_run(factory, source, T0 + timedelta(minutes=5))
    client = make_client(T0 + timedelta(minutes=6))

    response = client.get("/api/v1/runs")
    assert response.status_code == 200
    body = response.json()
    items = body["items"]
    assert [r["status"] for r in items] == ["failed", "ok", "ok"]
    assert items[0]["started_at"] == "2026-01-04T00:05:00Z"
    assert items[0]["error_message"].startswith("SourceUnavailableError")
    assert items[0]["duration_s"] == 0
    assert items[2]["duration_s"] == 3
    assert items[1]["trigger"]
    assert items[1]["sync_mode"] in ("incremental", "full")
    # One shared type: /status ``last_run`` has exactly the same fields as an item.
    status = client.get("/api/v1/status").json()
    assert status["last_run"] == items[0]

    summary = body["summary_24h"]
    assert set(summary) == {
        "runs",
        "failed",
        "http_requests",
        "http_errors",
        "retries",
        "new_calculations",
    }
    assert (summary["runs"], summary["failed"], summary["new_calculations"]) == (2, 1, 1)
    assert summary["runs"] == status["runs_24h"]
    assert summary["failed"] == status["failed_runs_24h"]
    assert summary["http_requests"] == status["http_requests_24h"]
    assert summary["retries"] == status["retries_24h"]


def test_runs_limit_and_running_run(
    factory: sessionmaker[Session], make_client: Callable[..., TestClient]
) -> None:
    with factory() as s, s.begin():
        for i in range(25):
            s.add(IngestRun(started_at=T0 + timedelta(minutes=i), status="ok", trigger="worker"))
        s.add(IngestRun(started_at=T0 + timedelta(minutes=30), status="running", trigger="worker"))
    client = make_client(T0 + timedelta(minutes=31))

    items = client.get("/api/v1/runs").json()["items"]
    assert len(items) == 20
    assert items[0]["status"] == "running"
    assert items[0]["finished_at"] is None
    assert items[0]["duration_s"] is None
    started = [r["started_at"] for r in items]
    assert started == sorted(started, reverse=True)
    assert len(client.get("/api/v1/runs?limit=100").json()["items"]) == 26
    assert len(client.get("/api/v1/runs?limit=1").json()["items"]) == 1
    for bad in ("0", "101", "x"):
        response = client.get(f"/api/v1/runs?limit={bad}")
        assert response.status_code == 422, bad
        assert response.headers["cache-control"] == "no-store"


def test_runs_mask_secrets_in_error_messages(
    factory: sessionmaker[Session], make_client: Callable[..., TestClient]
) -> None:
    leak = (
        "ConnectError: postgresql://windiq:hunter2pass@db:5432/x "
        "Authorization: Bearer abc.def-ghi " + "x" * 5000
    )
    with factory() as s, s.begin():
        s.add(
            IngestRun(
                started_at=T0,
                finished_at=T0 + timedelta(seconds=1),
                status="failed",
                trigger="worker",
                error_message=leak,
                calculation_error="token Bearer zzz.yyy",
            )
        )
    item = make_client().get("/api/v1/runs").json()["items"][0]
    for text in (item["error_message"], item["calculation_error"]):
        assert "hunter2pass" not in text
        assert "abc.def-ghi" not in text
        assert "zzz.yyy" not in text
        assert "[REDACTED]" in text
    assert len(item["error_message"]) <= 2000


def test_runs_cut_sql_from_stored_database_errors(
    factory: sessionmaker[Session], make_client: Callable[..., TestClient]
) -> None:
    """Runs recorded by older releases may hold SQLAlchemy's full statement text."""
    stored = (
        "DataError: (psycopg.errors.NumericValueOutOfRange) integer out of range\n"
        "[SQL: INSERT INTO measurement_revision (mast_id) VALUES (%(mast_id_m0)s)]\n"
        "[parameters: {'mast_id_m0': 'MM-1'}]"
    )
    with factory() as s, s.begin():
        s.add(
            IngestRun(
                started_at=T0,
                finished_at=T0 + timedelta(seconds=1),
                status="failed",
                trigger="worker",
                error_message=stored,
            )
        )
    item = make_client().get("/api/v1/runs").json()["items"][0]
    assert item["error_message"] == (
        "DataError: (psycopg.errors.NumericValueOutOfRange) integer out of range"
    )


def test_rate_limit_is_wired_into_the_app(
    factory: sessionmaker[Session], source: FakeSource, database_url: str, engine: Engine
) -> None:
    seed(factory, source)
    limited = settings(database_url).model_copy(
        update={"rate_limit_measurements_burst": 2, "rate_limit_burst": 5}
    )
    app = create_app(limited, engine=engine, clock=at(T0), configure_logs=False)
    client = TestClient(app, client=("203.0.113.7", 40000))

    assert [client.get("/api/v1/measurements").status_code for _ in range(3)] == [200, 200, 429]
    blocked = client.get("/api/v1/measurements")
    assert blocked.headers["retry-after"] == "6"  # 10 per minute
    # Every request also draws from the default bucket (burst 5): one token left.
    assert [client.get("/api/v1/yield").status_code for _ in range(2)] == [200, 429]
    assert all(client.get("/healthz").status_code == 200 for _ in range(10))
    assert all(client.get("/readyz").status_code == 200 for _ in range(10))
    # The Next.js server reaches the API over the internal Docker network: never limited.
    web = TestClient(app, client=("172.20.0.4", 40000))
    assert all(web.get("/api/v1/measurements").status_code == 200 for _ in range(10))


def test_rate_limit_can_be_disabled(database_url: str, engine: Engine) -> None:
    off = settings(database_url).model_copy(update={"rate_limit_enabled": False})
    app = create_app(off, engine=engine, clock=at(T0), configure_logs=False)
    client = TestClient(app, client=("203.0.113.7", 40000))
    assert all(client.get("/healthz").status_code == 200 for _ in range(200))
    assert all(client.get("/api/v1/history").status_code == 200 for _ in range(70))
