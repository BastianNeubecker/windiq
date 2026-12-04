import { de, REPOSITORY_URL, STATUS_PAGE_URL } from "@/content/de";
import type { RunsData, StatusData, YieldData } from "@/lib/api/schemas";
import { describeChange } from "@/lib/domain/changelog";
import { runDuration, runOutcome } from "@/lib/domain/runs";
import { statusReasons } from "@/lib/domain/status";
import { fmtAge, fmtDate, fmtNumber, fmtPercent, fmtSeconds, fmtTime, NBSP, tpl } from "@/lib/format";
import { Field, Notice } from "./ui";
import s from "./Operations.module.css";

const DAY_S = 86_400;

export function Operations({
  status,
  runs,
  y,
}: {
  status: StatusData | null;
  runs: RunsData | null;
  y: YieldData | null;
}) {
  if (!status) {
    return (
      <div className={s.layout}>
        <div className={s.main}>
          <Notice>{de.operations.unavailable}</Notice>
          <Links />
        </div>
      </div>
    );
  }
  const reasons = statusReasons(status);
  const lr = status.last_run ?? null;
  const lrDuration = lr ? runDuration(lr) : null;
  const errors = status.error_rate_24h != null ? Math.round(status.error_rate_24h * status.http_requests_24h) : null;
  const cadence = status.runs_24h > 0 ? DAY_S / status.runs_24h : null;
  const mv = y?.master_versions;
  const sha = status.version ?? "";
  const shortSha = /^[0-9a-f]{40}$/.test(sha) ? sha.slice(0, 7) : sha || "–";
  const calcCause = y ? describeChange({ cause: y.cause, causes: [], details: {} }).label : null;

  return (
    <div className={s.layout}>
      <div className={s.main}>
        <div className={s.statusHead}>
          <span className={s.square} data-state={status.status} aria-hidden="true" />
          <h3 className={s.statusTitle}>
            {tpl(de.operations.statusTitle, { status: de.operations.status[status.status] ?? status.status })}
          </h3>
          <span className={s.checked}>
            {tpl(de.operations.checked, { date: fmtDate(status.checked_at), time: fmtTime(status.checked_at) })}
          </span>
        </div>
        {reasons.length === 0 ? (
          <p className={s.desc}>{de.operations.okDescription}</p>
        ) : (
          <ul className={s.reasons}>
            {reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        )}

        <div className={s.grid}>
          <Field
            label={de.operations.lastRun}
            value={lr ? fmtTime(lr.started_at) : "–"}
            unit={lr ? "UTC" : undefined}
            sub={
              lr
                ? tpl(de.operations.lastRunSub, {
                    date: fmtDate(lr.started_at),
                    duration: lrDuration === null ? de.operations.run.running : fmtSeconds(lrDuration),
                    requests: fmtNumber(lr.http_requests ?? 0),
                  })
                : de.state.missingValue
            }
          />
          <Field
            label={de.operations.newest}
            value={status.newest_measurement_age_s != null ? fmtAge(status.newest_measurement_age_s) : "–"}
            unit={status.newest_measurement_age_s != null ? de.operations.old : undefined}
            sub={
              status.newest_measurement_at
                ? tpl(de.operations.newestSub, { time: fmtTime(status.newest_measurement_at) })
                : de.state.missingValue
            }
          />
          <Field
            label={de.operations.calculation}
            value={status.calculation_age_s != null ? fmtAge(status.calculation_age_s) : "–"}
            unit={status.calculation_age_s != null ? de.operations.old : undefined}
            sub={
              status.calculation_id != null
                ? tpl(de.operations.calculationSub, { id: status.calculation_id, cause: calcCause ?? "–" })
                : de.state.noCalculationTitle
            }
          />
          <Field
            label={de.operations.runs24}
            value={fmtNumber(status.runs_24h)}
            sub={tpl(de.operations.runs24Sub, { n: fmtNumber(status.failed_runs_24h) })}
          />
          <Field
            label={de.operations.retries24}
            value={fmtNumber(status.retries_24h)}
            sub={
              status.failed_runs_24h === 0
                ? de.operations.retries24SubOk
                : tpl(de.operations.retries24Sub, { n: fmtNumber(status.failed_runs_24h) })
            }
          />
          <Field
            label={de.operations.errorRate}
            value={status.error_rate_24h != null ? fmtNumber(status.error_rate_24h * 100, 1) : "–"}
            unit={status.error_rate_24h != null ? "%" : undefined}
            sub={tpl(de.operations.errorRateSub, { n: fmtNumber(status.http_requests_24h) })}
          />
          <Field
            label={de.operations.version}
            value={<span title={sha}>{shortSha}</span>}
            sub={sha ? tpl(de.operations.versionSub, { sha: sha.slice(0, 12) }) : undefined}
          />
          <Field
            label={de.operations.master}
            value={mv?.site ? `v${mv.site.version}` : "–"}
            sub={
              mv
                ? tpl(de.operations.masterSub, {
                    mast: mv.mast?.version ?? "–",
                    site: mv.site?.version ?? "–",
                    turbine: mv.turbine?.version ?? "–",
                  })
                : undefined
            }
          />
          <Field
            label={de.operations.cadence}
            value={cadence ? `≈${NBSP}${fmtNumber(cadence / 60)}` : "–"}
            unit={cadence ? "min" : undefined}
            sub={tpl(de.operations.cadenceSub, { n: fmtNumber(status.runs_24h) })}
          />
        </div>
        <Links />
      </div>

      <div className={s.side}>
        {runs ? <RunsTable runs={runs} /> : null}
        <div className={s.requests}>
          <div className={s.reqHead}>
            <span className={s.reqLabel}>{de.operations.requestsTitle}</span>
            <span className={s.reqValue}>{fmtNumber(status.http_requests_24h)}</span>
          </div>
          <div className={s.reqBar} aria-hidden="true">
            <span
              style={{
                width: `${status.http_requests_24h > 0 && errors != null ? 100 - (errors / status.http_requests_24h) * 100 : 100}%`,
              }}
            />
          </div>
          {errors != null && errors > 0 ? (
            <p className={s.reqErrors}>
              {tpl(status.failed_runs_24h === 0 ? de.operations.requestsErrors : de.operations.requestsErrorsPlain, {
                n: fmtNumber(errors),
                rate: fmtPercent(status.error_rate_24h ?? 0),
              })}
            </p>
          ) : null}
        </div>
        <div className={s.rules}>
          <p className={s.kicker}>{de.operations.rulesTitle}</p>
          {status.thresholds?.measurement_age_degraded_s != null &&
          status.thresholds.consecutive_failures_degraded != null ? (
            <p>
              {tpl(de.operations.rulesDegraded, {
                age: fmtAge(status.thresholds.measurement_age_degraded_s),
                n: status.thresholds.consecutive_failures_degraded,
              })}
            </p>
          ) : null}
          {status.thresholds?.no_success_down_s != null ? (
            <p>{tpl(de.operations.rulesDown, { age: fmtAge(status.thresholds.no_success_down_s) })}</p>
          ) : null}
          {status.thresholds?.stale_after_s != null ? (
            <p>{tpl(de.operations.rulesStale, { age: fmtAge(status.thresholds.stale_after_s) })}</p>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function Links() {
  return (
    <p className={s.links}>
      <a href={STATUS_PAGE_URL} rel="noopener noreferrer" target="_blank">
        {de.operations.statusLink}
        <span className="visually-hidden"> {de.common.externalLink}</span>
        <ArrowIcon />
      </a>
      <a href={REPOSITORY_URL} rel="noopener noreferrer" target="_blank">
        {de.operations.repoLink}
        <span className="visually-hidden"> {de.common.externalLink}</span>
        <ArrowIcon />
      </a>
    </p>
  );
}

function ArrowIcon() {
  return (
    <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false" className={s.arrow}>
      <rect width="16" height="16" fill="currentColor" />
      <path d="M5 11 L11 5 M6.5 5 H11 V9.5" stroke="#F4F5F1" strokeWidth="1.6" fill="none" />
    </svg>
  );
}

function RunsTable({ runs }: { runs: RunsData }) {
  const sum = runs.summary_24h;
  if (runs.items.length === 0) return <p className={s.desc}>{de.operations.runsEmpty}</p>;
  return (
    <div className={s.runs}>
      <p className={s.kicker}>{de.operations.runsTitle}</p>
      <table className={s.table}>
        <caption className="visually-hidden">{tpl(de.operations.runsCaption, { n: runs.items.length })}</caption>
        <thead>
          <tr>
            <th scope="col">{de.operations.colStart}</th>
            <th scope="col">{de.operations.colResult}</th>
            <th scope="col" className={s.n}>
              {de.operations.colDuration}
            </th>
            <th scope="col" className={s.n}>
              <abbr title="Neue Stunden">{de.operations.colNew}</abbr>
            </th>
            <th scope="col" className={s.n}>
              <abbr title="Korrigierte Stunden">{de.operations.colRevised}</abbr>
            </th>
            <th scope="col" className={s.n}>
              <abbr title="API-Anfragen">{de.operations.colRequests}</abbr>
            </th>
            <th scope="col" className={s.n}>
              <abbr title="Neuversuche">{de.operations.colRetries}</abbr>
            </th>
          </tr>
        </thead>
        <tbody>
          {runs.items.map((r) => {
            const o = runOutcome(r);
            const d = runDuration(r);
            const err = r.error_message ?? r.calculation_error ?? undefined;
            return (
              <tr key={r.id} data-outcome={o}>
                <th scope="row" className={s.mono}>
                  {fmtTime(r.started_at)}
                </th>
                <td className={s.result} title={err}>
                  {de.operations.run[o]}
                </td>
                <td className={s.n}>{d === null ? "–" : fmtSeconds(d)}</td>
                <td className={s.n} data-zero={!r.rows_new || undefined}>
                  {r.rows_new ?? "–"}
                </td>
                <td className={s.n} data-zero={!r.rows_revised || undefined}>
                  {r.rows_revised ?? "–"}
                </td>
                <td className={s.n}>{r.http_requests ?? "–"}</td>
                <td className={s.n} data-zero={!r.retries || undefined} data-warn={(r.retries ?? 0) > 0 || undefined}>
                  {r.retries ?? "–"}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {sum && sum.runs != null ? (
        <p className={s.summary}>
          {tpl(de.operations.runsSummary, {
            runs: fmtNumber(sum.runs),
            failed: fmtNumber(sum.failed ?? 0),
            retries: fmtNumber(sum.retries ?? 0),
            requests: fmtNumber(sum.http_requests ?? 0),
            rate: sum.http_requests ? fmtPercent((sum.http_errors ?? 0) / sum.http_requests) : "–",
          })}
        </p>
      ) : null}
    </div>
  );
}
