"""Structured JSON logging with secret redaction.

All log records, from structlog and from the standard library (httpx, uvicorn,
SQLAlchemy, ...), pass through the same processor chain and are rendered as one
JSON object per line. A redaction processor masks values under sensitive keys,
bearer tokens, passwords in URLs, and any secret value registered at runtime.
"""

from __future__ import annotations

import logging
import re
import sys
import threading
from collections import OrderedDict
from collections.abc import Iterable
from typing import IO, Any

import structlog
from structlog.typing import EventDict, Processor, WrappedLogger

__all__ = ["REDACTED", "configure_logging", "redact", "register_secret", "scrub_text"]

REDACTED = "[REDACTED]"

_SENSITIVE_KEY = re.compile(
    r"token|secret|password|passwd|authorization|api[_-]?key|dsn|cookie|credential",
    re.IGNORECASE,
)
_BEARER = re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9\-._~+/]+=*")
_URL_PASSWORD = re.compile(r"(://[^:/@\s]+:)[^@\s]+(@)")

_MIN_SECRET_LENGTH = 6
_MAX_ROTATING_SECRETS = 64

_secrets_lock = threading.Lock()
# Configured secrets (client secret, DSNs, heartbeat URL) are few and must never be
# forgotten. Rotating values (access tokens) arrive hourly forever, so only those live
# in a bounded, least-recently-registered-first structure.
_static_secrets: set[str] = set()
_rotating_secrets: OrderedDict[str, None] = OrderedDict()


def register_secret(value: str | None, *, rotating: bool = False) -> None:
    """Mask every future occurrence of ``value`` in log output.

    ``rotating=True`` is for short-lived values such as access tokens: only the newest
    ``_MAX_ROTATING_SECRETS`` of them are kept. Static secrets are kept for the life of
    the process.
    """
    if not value or len(value) < _MIN_SECRET_LENGTH:
        return
    with _secrets_lock:
        if not rotating:
            _static_secrets.add(value)
            _rotating_secrets.pop(value, None)
            return
        if value in _static_secrets:
            return
        _rotating_secrets[value] = None
        _rotating_secrets.move_to_end(value)
        while len(_rotating_secrets) > _MAX_ROTATING_SECRETS:
            _rotating_secrets.popitem(last=False)


def _current_secrets() -> tuple[str, ...]:
    with _secrets_lock:
        # Longest first, so a secret containing another one is masked as a whole.
        return tuple(sorted((*_static_secrets, *_rotating_secrets), key=len, reverse=True))


def _scrub_text(text: str, secrets: Iterable[str]) -> str:
    for secret in secrets:
        if secret in text:
            text = text.replace(secret, REDACTED)
    text = _BEARER.sub(rf"\1 {REDACTED}", text)
    return _URL_PASSWORD.sub(rf"\1{REDACTED}\2", text)


def scrub_text(text: str) -> str:
    """Mask registered secrets, bearer tokens and URL passwords in ``text``.

    The same masking the log processor applies, for free text leaving the process
    by other routes (e.g. stored error messages served by the API).
    """
    return _scrub_text(text, _current_secrets())


def _scrub(value: Any, secrets: tuple[str, ...]) -> Any:
    if isinstance(value, str):
        return _scrub_text(value, secrets)
    if isinstance(value, dict):
        return {k: _scrub_item(k, v, secrets) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return type(value)(_scrub(v, secrets) for v in value)
    return value


def _scrub_item(key: Any, value: Any, secrets: tuple[str, ...]) -> Any:
    # Counters such as ``auth_refreshes`` are harmless; only mask non-scalar or text values.
    if (
        isinstance(key, str)
        and _SENSITIVE_KEY.search(key)
        and value is not None
        and not isinstance(value, bool | int | float)
    ):
        return REDACTED
    return _scrub(value, secrets)


def redact(_logger: WrappedLogger, _method: str, event_dict: EventDict) -> EventDict:
    """structlog processor that masks secrets anywhere in the event."""
    secrets = _current_secrets()
    for key in list(event_dict):
        event_dict[key] = _scrub_item(key, event_dict[key], secrets)
    return event_dict


def _drop_color_message(_logger: WrappedLogger, _method: str, event_dict: EventDict) -> EventDict:
    # uvicorn duplicates its message with ANSI codes under this key.
    event_dict.pop("color_message", None)
    return event_dict


def _add_release(release: str) -> Processor:
    def add_release(_logger: WrappedLogger, _method: str, event_dict: EventDict) -> EventDict:
        event_dict.setdefault("release", release)
        return event_dict

    return add_release


def configure_logging(
    level: str = "INFO",
    *,
    stream: IO[str] | None = None,
    json: bool = True,
    secrets: Iterable[str | None] = (),
    release: str | None = None,
) -> None:
    """Route structlog and stdlib logging to ``stream`` (default stderr) as redacted JSON.

    ``secrets`` are registered for value-based redaction (client secret, DSNs, ...).
    ``release`` (the deployed git SHA) is added to every line when given.
    """
    for secret in secrets:
        register_secret(secret)

    shared: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        _drop_color_message,
        redact,
    ]
    if release:
        shared.append(_add_release(release))
    renderer: Processor = (
        structlog.processors.JSONRenderer() if json else structlog.dev.ConsoleRenderer()
    )

    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared,
        processors=[structlog.stdlib.ProcessorFormatter.remove_processors_meta, redact, renderer],
    )
    handler = logging.StreamHandler(stream or sys.stderr)
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())

    # httpx logs every request URL at INFO; keep it quiet unless debugging.
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
