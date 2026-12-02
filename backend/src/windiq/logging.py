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
from collections import deque
from collections.abc import Iterable
from typing import IO, Any

import structlog
from structlog.typing import EventDict, Processor, WrappedLogger

__all__ = ["REDACTED", "configure_logging", "redact", "register_secret"]

REDACTED = "[REDACTED]"

_SENSITIVE_KEY = re.compile(
    r"token|secret|password|passwd|authorization|api[_-]?key|dsn|cookie|credential",
    re.IGNORECASE,
)
_BEARER = re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9\-._~+/]+=*")
_URL_PASSWORD = re.compile(r"(://[^:/@\s]+:)[^@\s]+(@)")

_MIN_SECRET_LENGTH = 6
_MAX_REGISTERED_SECRETS = 64

_secrets_lock = threading.Lock()
_registered_secrets: deque[str] = deque(maxlen=_MAX_REGISTERED_SECRETS)


def register_secret(value: str | None) -> None:
    """Mask every future occurrence of ``value`` in log output (e.g. a fresh access token)."""
    if not value or len(value) < _MIN_SECRET_LENGTH:
        return
    with _secrets_lock:
        if value not in _registered_secrets:
            _registered_secrets.append(value)


def _scrub_text(text: str, secrets: Iterable[str]) -> str:
    for secret in secrets:
        if secret in text:
            text = text.replace(secret, REDACTED)
    text = _BEARER.sub(rf"\1 {REDACTED}", text)
    return _URL_PASSWORD.sub(rf"\1{REDACTED}\2", text)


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
    with _secrets_lock:
        secrets = tuple(_registered_secrets)
    for key in list(event_dict):
        event_dict[key] = _scrub_item(key, event_dict[key], secrets)
    return event_dict


def _drop_color_message(_logger: WrappedLogger, _method: str, event_dict: EventDict) -> EventDict:
    # uvicorn duplicates its message with ANSI codes under this key.
    event_dict.pop("color_message", None)
    return event_dict


def configure_logging(
    level: str = "INFO",
    *,
    stream: IO[str] | None = None,
    json: bool = True,
    secrets: Iterable[str | None] = (),
) -> None:
    """Route structlog and stdlib logging to ``stream`` (default stderr) as redacted JSON.

    ``secrets`` are registered for value-based redaction (client secret, DSNs, ...).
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
