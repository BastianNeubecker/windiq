# Review guidelines

Applies to human reviewers and the automated Claude reviewer. WindIQ computes annual energy
yield (P50/P90) from live met-mast data, so a wrong number is worse than a crash. Reliability
first, then correctness, security, tests. Keep comments few, concrete and actionable.

## Severity labels

- **[blocker]**: wrong results, data loss, security issue, unsafe migration, crash on a
  realistic path, calculation change without tests. Must be fixed before merge.
- **[important]**: reliability or correctness risk, missing test for new behaviour, unclear
  units or time handling. Fix or justify in the PR.
- **[nit]**: small clarity issue. Optional. At most a handful.

## What to check

**Units are explicit.** Wind speed is m/s internally (km/h converted once, at parse time);
power kW, energy MWh, heights m, losses and uncertainty as fractions (0.03, not 3).
Names or types carry the unit (`wind_speed_ms`, `energy_mwh`). Flag implicit conversions,
magic numbers and thresholds that are not named constants.

**`windiq.core` stays pure.** No DB, HTTP, filesystem, clock or env access in `core/`;
inputs in, results out, deterministic. IO belongs in `sources/`, `ingest/`, `calc/`, `db/`,
`api/`.

**Every calculation change needs tests.** Changes to parsing, quality flags, shear, power
curve, window, gap policy, losses or uncertainty need unit tests; if results move, update
the golden test deliberately and explain the delta in the PR. Property tests (P90 <= P50,
energy >= 0, curve monotonic) must keep passing.

**UTC everywhere.** Timezone-aware datetimes only, normalised to UTC at the boundary; no
naive `datetime.now()`. Watch hour bucketing, the 8760 h window `(latest - 8760h, latest]`,
duplicate hours with different offsets, and month boundaries.

**Secrets are never logged.** Client secret, tokens, `DATABASE_URL`, Sentry DSN and
heartbeat URL stay `SecretStr` and out of logs, errors, API responses and test output.
No new secrets in code, fixtures or workflow files.

**Migrations are reviewed.** Every model change has an Alembic migration; check upgrade
*and* downgrade, locking/backfill on existing data, nullable/default changes, and that the
migration matches the models. Never edit a migration that is already on `main`.

**Reliability.** Upstream API returns 503/429 and inconsistent data: retries need backoff,
deadlines and `Retry-After`; ingest must stay idempotent (re-running a sync changes nothing);
the API must keep serving the last good calculation when the source fails. Look for
swallowed exceptions, unbounded loops or queries, missing timeouts and partial writes
without a transaction.

**Security.** Input validation on API parameters, no SQL built from strings, CORS limited to
configured origins, containers run as non-root, CI permissions minimal.

**Tests.** New behaviour has tests at the right level (unit for `core`, respx-mocked client
tests, `db`-marked tests against Postgres for persistence). Tests are deterministic: no real
network (except `live`-marked), no wall-clock sleeps, no order dependence.

## Do not comment on

- Formatting, import order, line length: ruff enforces them.
- Type annotations mypy already checks, unless a type is wrong in a way mypy cannot see.
- Personal style preferences, naming bikesheds, or "consider adding a comment".
- Code not changed in the PR, unless the change breaks it.
- Generated files, `uv.lock` contents, and suggestions to add dependencies.
- Praise or summaries of what the code does inside inline comments.
