"""Per-client token-bucket rate limiting as a small, in-process ASGI middleware.

The API runs as a single uvicorn process, so buckets live in memory: no Redis and no
custom Caddy build. Clients are keyed by ``scope["client"]``, which uvicorn's proxy
header handling has already set to the real client IP (``X-Forwarded-For`` is only
trusted from Caddy, see ``FORWARDED_ALLOW_IPS`` in ``deploy/docker-compose.prod.yml``).
IPv6 clients are keyed by their /64, since one host usually controls a whole /64.

Exempt: the probe paths and clients from exempt networks (loopback and private ranges by
default: the Next.js server reaches the API over the internal Docker network and must not
be throttled on behalf of all its visitors; real visitors arrive through Caddy with their
public address). Memory is bounded: at most ``max_buckets`` buckets, least recently seen
evicted first.
"""

from __future__ import annotations

import ipaddress
import json
import math
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from starlette.types import ASGIApp, Receive, Scope, Send

__all__ = ["DEFAULT_EXEMPT_NETWORKS", "Bucket", "RateLimit", "RateLimitMiddleware", "client_key"]

DEFAULT_EXEMPT_NETWORKS = (
    "127.0.0.0/8",
    "::1/128",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "fc00::/7",
)

type IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


@dataclass(frozen=True, slots=True)
class RateLimit:
    """``per_minute`` sustained requests with bursts of up to ``burst``."""

    per_minute: float
    burst: int

    @property
    def rate(self) -> float:
        """Tokens per second."""
        return self.per_minute / 60.0


@dataclass(slots=True)
class Bucket:
    tokens: float
    updated: float

    def take(self, limit: RateLimit, now: float) -> float:
        """Consume one token; return 0 if allowed, else the seconds until one is available."""
        self.tokens = min(limit.burst, self.tokens + (now - self.updated) * limit.rate)
        self.updated = now
        if self.tokens >= 1.0:
            self.tokens -= 1.0
            return 0.0
        return (1.0 - self.tokens) / limit.rate


def client_key(host: str) -> str:
    """Bucket key for a client address: the IPv4 address, or the /64 of an IPv6 address."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.IPv6Network((address, 64), strict=False))
    return str(address)


class RateLimitMiddleware:
    """Answer 429 with ``Retry-After`` once a client exceeds its bucket.

    Requests whose path starts with one of ``strict_prefixes`` draw from a second, smaller
    bucket in addition to the default one. Not thread-safe by design: ASGI middleware runs
    on the event loop thread.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        default: RateLimit,
        strict: RateLimit,
        strict_prefixes: Iterable[str] = (),
        exempt_paths: Iterable[str] = (),
        exempt_networks: Iterable[str] = DEFAULT_EXEMPT_NETWORKS,
        max_buckets: int = 20_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.app = app
        self.default = default
        self.strict = strict
        self.strict_prefixes = tuple(strict_prefixes)
        self.exempt_paths = frozenset(exempt_paths)
        self.exempt_networks: tuple[IPNetwork, ...] = tuple(
            ipaddress.ip_network(n, strict=False) for n in exempt_networks
        )
        self.max_buckets = max_buckets
        self.clock = clock
        self._buckets: OrderedDict[tuple[str, str], Bucket] = OrderedDict()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path: str = scope["path"]
        client = scope.get("client")
        host = client[0] if client else ""
        if path in self.exempt_paths or self._exempt(host):
            await self.app(scope, receive, send)
            return
        key = client_key(host)
        now = self.clock()
        wait = self._take(key, "default", self.default, now)
        if not wait and path.startswith(self.strict_prefixes):
            wait = self._take(key, "strict", self.strict, now)
        if wait:
            await _too_many_requests(send, wait)
            return
        await self.app(scope, receive, send)

    def _exempt(self, host: str) -> bool:
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            return False
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
            address = address.ipv4_mapped
        return any(address in network for network in self.exempt_networks)

    def _take(self, key: str, kind: str, limit: RateLimit, now: float) -> float:
        bucket = self._buckets.get((key, kind))
        if bucket is None:
            bucket = Bucket(tokens=float(limit.burst), updated=now)
            self._buckets[(key, kind)] = bucket
            while len(self._buckets) > self.max_buckets:
                self._buckets.popitem(last=False)
        else:
            self._buckets.move_to_end((key, kind))
        return bucket.take(limit, now)

    @property
    def tracked(self) -> int:
        """Number of buckets currently held (for tests and diagnostics)."""
        return len(self._buckets)


async def _too_many_requests(send: Send, wait: float) -> None:
    body = json.dumps({"detail": "rate limit exceeded"}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 429,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"retry-after", str(max(1, math.ceil(wait))).encode()),
                (b"cache-control", b"no-store"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
