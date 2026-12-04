import Link from "next/link";
import { de, STATUS_PAGE_URL } from "@/content/de";
import { SITE } from "@/content/site";
import type { StatusData, YieldData } from "@/lib/api/schemas";
import { ROLES, type Role } from "@/lib/domain/roles";
import { fmtDateTime, fmtNumber, fmtTime, NBSP, tpl } from "@/lib/format";
import s from "./Header.module.css";

export type PillState = "ok" | "degraded" | "down" | "stale" | "unknown";

export function pillState(status: StatusData | null, y: YieldData | null): PillState {
  if (status?.stale || y?.stale) return "stale";
  if (!status) return "unknown";
  return status.status;
}

function pillText(state: PillState, status: StatusData | null, y: YieldData | null): string {
  switch (state) {
    case "ok":
      return de.header.statusOk;
    case "degraded":
      return de.header.statusDegraded;
    case "down":
      return de.header.statusDown;
    case "stale": {
      const since = status?.stale_since ?? y?.stale_since;
      return since ? tpl(de.header.statusStale, { "stale-time": fmtTime(since) }) : de.state.staleTitle;
    }
    default:
      return de.header.statusUnknown;
  }
}

export function Header({
  role,
  y,
  status,
}: {
  role: Role;
  y: YieldData | null;
  status: StatusData | null;
}) {
  const state = pillState(status, y);
  const mastId = y?.master_versions.mast?.external_id;
  const calcLine =
    y && status?.newest_measurement_at
      ? tpl(de.header.calculation, {
          "computed-time": fmtTime(y.computed_at),
          "measurement-time": fmtTime(status.newest_measurement_at),
        })
      : y
        ? tpl(de.header.calculationFull, {
            "calculation-id": y.calculation_id,
            "computed-date": fmtDateTime(y.computed_at).split(",")[0]!,
            "computed-time": fmtTime(y.computed_at),
          })
        : null;
  const checked = status
    ? tpl(de.header.checked, {
        "checked-date": fmtDateTime(status.checked_at).split(",")[0]!,
        "checked-time": fmtTime(status.checked_at),
      })
    : de.header.statusUnknown;

  return (
    <header className={s.bar}>
      <div className={s.inner}>
        <div className={s.brandRow}>
          <a className={s.brand} href="#ergebnis" aria-label={`${de.header.brand}, ${de.page.skipLink}`}>
            <Waves />
            <span className={s.wordmark}>WINDIQ</span>
          </a>
          <span className={s.divider} aria-hidden="true" />
          <div className={s.mast}>
            <span className={s.mastName}>
              {SITE.mastName}
              {mastId ? ` · ${mastId}` : ""}
            </span>
            {y ? (
              <span className={s.turbine}>
                {tpl(de.header.turbineLine, {
                  rated: `${fmtNumber(y.rated_power_kw / 1000, 1)}${NBSP}MW`,
                  hub: `${fmtNumber(y.hub_height_m)}${NBSP}m`,
                })}
              </span>
            ) : null}
            {calcLine ? <span className={s.calcMobile}>{calcLine}</span> : null}
          </div>
          <a
            className={`${s.pill} ${s.pillMobile}`}
            data-state={state}
            href={STATUS_PAGE_URL}
            rel="noopener noreferrer"
            target="_blank"
            title={checked}
            aria-label={`${pillText(state, status, y)}. ${de.header.statusLinkLabel}`}
          >
            <span className={s.dot} aria-hidden="true" />
            {pillText(state, status, y)}
          </a>
        </div>

        <nav className={s.roles} aria-label={de.roles.label}>
          <ul>
            {ROLES.map((r) => (
              <li key={r}>
                <Link
                  href={r === "uebersicht" ? "/" : `/?sicht=${r}`}
                  aria-current={r === role ? "page" : undefined}
                  className={s.role}
                  scroll={false}
                  prefetch={false}
                >
                  {de.roles[r].label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>

        <div className={s.right}>
          {calcLine ? <span className={s.calc}>{calcLine}</span> : null}
          <a
            className={s.pill}
            data-state={state}
            href={STATUS_PAGE_URL}
            rel="noopener noreferrer"
            target="_blank"
            title={checked}
            aria-label={`${pillText(state, status, y)}. ${de.header.statusLinkLabel}`}
          >
            <span className={s.dot} aria-hidden="true" />
            {pillText(state, status, y)}
          </a>
        </div>
      </div>
    </header>
  );
}

function Waves() {
  return (
    <svg className={s.waves} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <g fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
        <path d="M2 7c2-1.6 4-1.6 6 0s4 1.6 6 0 4-1.6 6 0 1.4.9 2 .6" />
        <path d="M2 12c2-1.6 4-1.6 6 0s4 1.6 6 0 4-1.6 6 0 1.4.9 2 .6" />
        <path d="M2 17c2-1.6 4-1.6 6 0s4 1.6 6 0 4-1.6 6 0 1.4.9 2 .6" />
      </g>
    </svg>
  );
}
