"""Synchronous client for the WindIQ measurement API.

Handles OAuth client-credentials tokens (cached, refreshed 60 s before expiry,
re-acquired once on 401), retries with exponential backoff and full jitter for
5xx/429/network errors (honouring ``Retry-After``), proactive throttling on
``X-RateLimit-Remaining``, and cursor pagination. Every response body is streamed with a
size cap (``max_response_bytes``) and a wall-clock deadline per attempt
(``request_deadline_seconds``; httpx's own timeout only bounds each single read).
Counters for metrics live in ``WindIQApiClient.stats``. Tokens and secrets are never logged.
"""

from __future__ import annotations

import random
import time
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from types import TracebackType
from typing import TYPE_CHECKING, Any, Self, TypeVar

import httpx
import structlog
from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError

from windiq.logging import register_secret
from windiq.sources.base import (
    MasterData,
    MeasurementPage,
    RawMast,
    RawMeasurement,
    RawSite,
    RawTurbine,
    SourceAuthError,
    SourceProtocolError,
    SourceRequestError,
    SourceUnavailableError,
)

if TYPE_CHECKING:
    from windiq.config import Settings

__all__ = ["RequestStats", "RetryPolicy", "ThrottlePolicy", "WindIQApiClient"]

_log = structlog.get_logger(__name__)

_ModelT = TypeVar("_ModelT", bound=BaseModel)

TOKEN_PATH = "/auth/token"  # noqa: S105  # URL path, not a secret
MAST_PATH = "/v1/mast"
TURBINE_PATH = "/v1/turbine"
SITE_PATH = "/v1/site"
MEASUREMENTS_PATH = "/v1/measurements"

MAX_PAGE_SIZE = 500
TOKEN_REFRESH_MARGIN_SECONDS = 60.0
MAX_RESPONSE_BYTES = 10 * 1024 * 1024
"""Cap on a decoded response body. A full page of 500 rows is about 80 KB."""
REQUEST_DEADLINE_SECONDS = 60.0
"""Wall-clock limit for one attempt (headers and body), against slowly dribbling bodies."""


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Retry budget for one logical request.

    ``max_attempts`` counts all attempts including the first. ``deadline_seconds``
    bounds the total time spent including sleeps; a retry that would overrun it
    is not attempted.
    """

    max_attempts: int = 6
    base_delay_seconds: float = 0.5
    max_delay_seconds: float = 30.0
    deadline_seconds: float = 180.0

    def backoff(self, attempt: int, rng: random.Random) -> float:
        """Full-jitter delay after the given (1-based) failed attempt."""
        ceiling = min(self.max_delay_seconds, self.base_delay_seconds * 2 ** (attempt - 1))
        return rng.uniform(0.0, ceiling)


@dataclass(frozen=True, slots=True)
class ThrottlePolicy:
    """Slow down before hitting the rate limit.

    When ``X-RateLimit-Remaining`` drops to ``low_watermark`` or below, the next
    request waits ``window_seconds / limit``; at zero it waits a full window.
    """

    low_watermark: int = 5
    window_seconds: float = 60.0

    def delay(self, remaining: int, limit: int | None) -> float:
        """Seconds to wait before the next request, given the last rate-limit headers."""
        if remaining > self.low_watermark:
            return 0.0
        if remaining <= 0:
            return self.window_seconds
        return self.window_seconds / max(limit or 60, 1)


@dataclass(slots=True)
class RequestStats:
    """Per-run HTTP counters for metrics and the ``ingest_run`` record."""

    requests: int = 0
    retries: int = 0
    auth_refreshes: int = 0
    throttle_sleeps: int = 0
    throttle_seconds: float = 0.0
    responses_by_status: Counter[str] = field(default_factory=Counter)
    errors_by_kind: Counter[str] = field(default_factory=Counter)

    @property
    def errors(self) -> int:
        """Failed attempts: HTTP status >= 400 plus timeouts and transport errors."""
        return sum(self.errors_by_kind.values())

    def snapshot(self) -> dict[str, Any]:
        """Plain-dict copy suitable for logging or JSON storage."""
        return {
            "requests": self.requests,
            "retries": self.retries,
            "errors": self.errors,
            "auth_refreshes": self.auth_refreshes,
            "throttle_sleeps": self.throttle_sleeps,
            "throttle_seconds": round(self.throttle_seconds, 3),
            "responses_by_status": dict(self.responses_by_status),
            "errors_by_kind": dict(self.errors_by_kind),
        }


class _TokenResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    access_token: str
    token_type: str = "Bearer"  # noqa: S105
    expires_in: float


@dataclass(slots=True)
class _Token:
    value: str
    refresh_at: float


def _format_query_time(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        msg = "since/updated_since must be timezone-aware"
        raise ValueError(msg)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _parse_retry_after(value: str | None) -> float | None:
    """Parse ``Retry-After`` as seconds or HTTP date; ``None`` if absent or invalid."""
    if value is None:
        return None
    value = value.strip()
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


def _parse_int_header(headers: Mapping[str, str], name: str) -> int | None:
    raw = headers.get(name)
    if raw is None:
        return None
    try:
        return int(raw.strip())
    except ValueError:
        return None


class WindIQApiClient:
    """``MeasurementSource`` backed by the WindIQ HTTP API.

    Not thread-safe; use one instance per worker. ``http_client``/``transport``,
    ``sleep``, ``clock`` and ``rng`` are injectable for tests.
    """

    def __init__(
        self,
        *,
        base_url: str,
        client_id: str,
        client_secret: SecretStr,
        http_client: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout: float | httpx.Timeout = 15.0,
        retry: RetryPolicy | None = None,
        throttle: ThrottlePolicy | None = None,
        page_size: int = MAX_PAGE_SIZE,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
        request_deadline_seconds: float = REQUEST_DEADLINE_SECONDS,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        rng: random.Random | None = None,
    ) -> None:
        if not 1 <= page_size <= MAX_PAGE_SIZE:
            msg = f"page_size must be between 1 and {MAX_PAGE_SIZE}"
            raise ValueError(msg)
        self._base_url = base_url.rstrip("/")
        self._client_id = client_id
        self._client_secret = client_secret
        register_secret(client_secret.get_secret_value())
        self._owns_http = http_client is None
        self._http = http_client or httpx.Client(
            transport=transport,
            timeout=timeout,
            headers={"Accept": "application/json", "User-Agent": "windiq-backend"},
        )
        self._retry = retry or RetryPolicy()
        self._throttle = throttle or ThrottlePolicy()
        self._page_size = page_size
        self._max_response_bytes = max_response_bytes
        self._request_deadline = request_deadline_seconds
        self._sleep = sleep
        self._clock = clock
        self._rng = rng or random.Random()  # noqa: S311  # jitter, not crypto
        self._token: _Token | None = None
        self._pending_throttle = 0.0
        self.stats = RequestStats()

    @classmethod
    def from_settings(cls, settings: Settings, **overrides: Any) -> WindIQApiClient:
        """Build a client from application settings; keyword overrides win."""
        kwargs: dict[str, Any] = {
            "base_url": settings.windiq_api_base_url,
            "client_id": settings.windiq_client_id,
            "client_secret": settings.windiq_client_secret,
            "timeout": settings.windiq_http_timeout_seconds,
            "retry": RetryPolicy(
                max_attempts=settings.windiq_max_attempts,
                deadline_seconds=settings.windiq_retry_deadline_seconds,
            ),
            "page_size": settings.windiq_page_size,
        }
        kwargs.update(overrides)
        return cls(**kwargs)

    # --- lifecycle ----------------------------------------------------------

    def close(self) -> None:
        """Close the underlying HTTP client if this instance created it."""
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def reset_stats(self) -> RequestStats:
        """Return the counters collected so far and start a fresh set."""
        previous, self.stats = self.stats, RequestStats()
        return previous

    # --- MeasurementSource --------------------------------------------------

    def fetch_mast(self) -> RawMast:
        """Return the mast master data."""
        return self._get_model(MAST_PATH, RawMast)

    def fetch_turbine(self) -> RawTurbine:
        """Return the turbine master data incl. power curve."""
        return self._get_model(TURBINE_PATH, RawTurbine)

    def fetch_site(self) -> RawSite:
        """Return the site master data."""
        return self._get_model(SITE_PATH, RawSite)

    def fetch_master_data(self) -> MasterData:
        """Return mast, turbine and site together."""
        return MasterData(
            mast=self.fetch_mast(), turbine=self.fetch_turbine(), site=self.fetch_site()
        )

    def iter_measurement_pages(
        self,
        *,
        since: datetime | None = None,
        updated_since: datetime | None = None,
        page_size: int | None = None,
        max_pages: int = 10_000,
    ) -> Iterator[MeasurementPage]:
        """Yield pages following ``next_cursor`` until it is null.

        ``since`` filters by measurement time, ``updated_since`` by change time (the
        API then sorts by ``updated_at``). A repeated cursor or more than
        ``max_pages`` pages raises ``SourceProtocolError``.
        """
        params: dict[str, str | int] = {"limit": page_size or self._page_size}
        if since is not None:
            params["since"] = _format_query_time(since)
        if updated_since is not None:
            params["updated_since"] = _format_query_time(updated_since)

        seen: set[str] = set()
        for page_number in range(1, max_pages + 1):
            response = self._request("GET", MEASUREMENTS_PATH, params=params)
            page = MeasurementPage.from_payload(self._decode_json(response, MEASUREMENTS_PATH))
            if page.rejected:
                _log.warning(
                    "measurement_rows_rejected",
                    page=page_number,
                    rejected=len(page.rejected),
                    accepted=len(page.data),
                    first_reason=page.rejected[0].reason,
                )
            yield page
            if page.next_cursor is None:
                return
            if page.next_cursor in seen:
                msg = "pagination loop: API returned a cursor that was already visited"
                raise SourceProtocolError(msg)
            seen.add(page.next_cursor)
            params["cursor"] = page.next_cursor
        msg = f"pagination exceeded {max_pages} pages"
        raise SourceProtocolError(msg)

    def iter_measurements(
        self,
        *,
        since: datetime | None = None,
        updated_since: datetime | None = None,
    ) -> Iterator[RawMeasurement]:
        """Flatten ``iter_measurement_pages`` into single rows (rejected rows are skipped)."""
        for page in self.iter_measurement_pages(since=since, updated_since=updated_since):
            yield from page.data

    # --- internals ----------------------------------------------------------

    def _get_model(self, path: str, model: type[_ModelT]) -> _ModelT:
        payload = self._decode_json(self._request("GET", path), path)
        try:
            return model.model_validate(payload)
        except ValidationError as exc:
            raise SourceProtocolError(_describe_validation(path, exc)) from None

    def _decode_json(self, response: httpx.Response, path: str) -> Any:
        try:
            return response.json()
        except ValueError:
            content_type = response.headers.get("content-type", "unknown")
            msg = (
                f"malformed JSON from {path} (status {response.status_code}, "
                f"content-type {content_type}, {len(response.content)} bytes)"
            )
            raise SourceProtocolError(msg) from None

    def _access_token(self) -> str:
        if self._token is None or self._clock() >= self._token.refresh_at:
            self._token = self._authenticate()
        return self._token.value

    def _authenticate(self) -> _Token:
        body = {
            "client_id": self._client_id,
            "client_secret": self._client_secret.get_secret_value(),
            "grant_type": "client_credentials",
        }
        response = self._send_with_retry("POST", TOKEN_PATH, json=body)
        if response.status_code in (400, 401, 403):
            msg = f"authentication rejected by API (status {response.status_code})"
            raise SourceAuthError(msg)
        if response.status_code >= 400:
            msg = f"token request failed (status {response.status_code})"
            raise SourceRequestError(msg, status_code=response.status_code)
        try:
            token = _TokenResponse.model_validate(response.json())
        except (ValueError, ValidationError):
            # Deliberately no payload details: the body may contain a token.
            msg = "token endpoint returned an unexpected payload"
            raise SourceProtocolError(msg) from None
        register_secret(token.access_token, rotating=True)
        self.stats.auth_refreshes += 1
        margin = min(TOKEN_REFRESH_MARGIN_SECONDS, token.expires_in / 2)
        _log.info("auth_token_acquired", expires_in_s=token.expires_in)
        return _Token(token.access_token, self._clock() + token.expires_in - margin)

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, str | int] | None = None,
    ) -> httpx.Response:
        """Authenticated request with one re-auth on 401; raises on any final error status."""
        for auth_attempt in (1, 2):
            headers = {"Authorization": f"Bearer {self._access_token()}"}
            response = self._send_with_retry(method, path, params=params, headers=headers)
            if response.status_code != 401:
                break
            self._token = None
            if auth_attempt == 1:
                _log.info("auth_token_rejected", path=path)
        if response.status_code == 401:
            msg = f"API rejected a freshly issued token for {path} (status 401)"
            raise SourceAuthError(msg)
        if response.status_code >= 400:
            msg = f"{method} {path} failed with status {response.status_code}"
            raise SourceRequestError(msg, status_code=response.status_code)
        return response

    def _send_with_retry(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, str | int] | None = None,
        headers: Mapping[str, str] | None = None,
        json: Any = None,
    ) -> httpx.Response:
        """Send with retries on 5xx, 429 and transport errors; return the final response."""
        started = self._clock()
        url = f"{self._base_url}{path}"
        for attempt in range(1, self._retry.max_attempts + 1):
            self._wait_for_throttle()
            self.stats.requests += 1
            retry_after: float | None = None
            last_status: int | None = None
            try:
                response = self._send_bounded(
                    self._http.build_request(method, url, params=params, headers=headers, json=json)
                )
            except httpx.TransportError as exc:
                reason = "timeout" if isinstance(exc, httpx.TimeoutException) else "transport_error"
                self.stats.errors_by_kind[reason] += 1
                detail = type(exc).__name__
            else:
                status = response.status_code
                self.stats.responses_by_status[str(status)] += 1
                if status >= 400:
                    self.stats.errors_by_kind[str(status)] += 1
                self._note_rate_limit(response.headers)
                _log.debug(
                    "http_response", method=method, path=path, status=status, attempt=attempt
                )
                if status != 429 and status < 500:
                    return response
                reason = f"status_{status}"
                detail = reason
                last_status = status
                if status in (429, 503):
                    retry_after = _parse_retry_after(response.headers.get("retry-after"))

            elapsed = self._clock() - started
            if attempt >= self._retry.max_attempts:
                msg = f"{method} {path} failed after {attempt} attempts (last: {detail})"
                raise SourceUnavailableError(msg, attempts=attempt, last_status=last_status)
            delay = (
                retry_after if retry_after is not None else self._retry.backoff(attempt, self._rng)
            )
            if elapsed + delay > self._retry.deadline_seconds:
                msg = (
                    f"{method} {path} gave up after {attempt} attempts: next retry in "
                    f"{delay:.1f}s would exceed the {self._retry.deadline_seconds:.0f}s deadline "
                    f"(last: {detail})"
                )
                raise SourceUnavailableError(msg, attempts=attempt, last_status=last_status)
            self.stats.retries += 1
            _log.warning(
                "http_retry",
                method=method,
                path=path,
                reason=reason,
                attempt=attempt,
                delay_s=round(delay, 3),
                retry_after=retry_after is not None,
            )
            self._sleep(delay)
        raise AssertionError("unreachable")  # pragma: no cover

    def _send_bounded(self, request: httpx.Request) -> httpx.Response:
        """Send and read the body within the size cap and the per-attempt deadline.

        Too large raises ``SourceProtocolError`` (not retried: the next attempt would get
        the same body); over the deadline raises ``httpx.ReadTimeout`` (retried like any
        timeout). Returns a fully read response.
        """
        deadline = self._clock() + self._request_deadline
        path = request.url.path
        response = self._http.send(request, stream=True)
        try:
            declared = _parse_int_header(response.headers, "content-length")
            if declared is not None and declared > self._max_response_bytes:
                raise self._too_large(path, declared)
            chunks: list[bytes] = []
            size = 0
            for chunk in response.iter_bytes():  # decoded: also bounds gzip bombs
                size += len(chunk)
                if size > self._max_response_bytes:
                    raise self._too_large(path, size)
                if self._clock() > deadline:
                    msg = (
                        f"response from {path} exceeded the {self._request_deadline:.0f}s deadline"
                    )
                    raise httpx.ReadTimeout(msg, request=request)
                chunks.append(chunk)
        finally:
            response.close()
        # Rebuild with the decoded body; drop headers that described the encoded one.
        headers = [
            (k, v)
            for k, v in response.headers.raw
            if k.lower() not in (b"content-encoding", b"content-length", b"transfer-encoding")
        ]
        return httpx.Response(
            response.status_code,
            headers=headers,
            content=b"".join(chunks),
            request=request,
            extensions=response.extensions,
        )

    def _too_large(self, path: str, size: int) -> SourceProtocolError:
        self.stats.errors_by_kind["response_too_large"] += 1
        return SourceProtocolError(
            f"response from {path} exceeds {self._max_response_bytes} bytes (got {size}+)"
        )

    def _note_rate_limit(self, headers: Mapping[str, str]) -> None:
        remaining = _parse_int_header(headers, "x-ratelimit-remaining")
        if remaining is None:
            return
        delay = self._throttle.delay(remaining, _parse_int_header(headers, "x-ratelimit-limit"))
        self._pending_throttle = max(self._pending_throttle, delay)
        if delay > 0:
            _log.info("rate_limit_throttle", remaining=remaining, delay_s=round(delay, 3))

    def _wait_for_throttle(self) -> None:
        delay, self._pending_throttle = self._pending_throttle, 0.0
        if delay > 0:
            self.stats.throttle_sleeps += 1
            self.stats.throttle_seconds += delay
            self._sleep(delay)


def _describe_validation(path: str, exc: ValidationError) -> str:
    errors = exc.errors(include_input=False, include_url=False)
    fields = ", ".join(sorted({".".join(str(p) for p in e["loc"]) or "<root>" for e in errors}))
    return f"unexpected payload shape from {path}: {len(errors)} error(s) at {fields}"
