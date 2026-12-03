"""Optional error reporting via Sentry."""

from __future__ import annotations

import sentry_sdk

from windiq.config import Settings

__all__ = ["init_sentry"]


def init_sentry(settings: Settings, component: str) -> bool:
    """Initialise Sentry if a DSN is configured; return whether it was enabled."""
    if settings.sentry_dsn is None:
        return False
    sentry_sdk.init(
        dsn=settings.sentry_dsn.get_secret_value(),
        # sentry-sdk 3 replaced send_default_pii with data_collection: no user data, no bodies.
        data_collection={"user_info": False, "http_bodies": []},
        traces_sample_rate=0.0,
        # The environment comes from SENTRY_ENVIRONMENT (read by sentry-sdk itself).
        release=settings.release,
        server_name=component,
    )
    sentry_sdk.set_tag("component", component)
    return True
