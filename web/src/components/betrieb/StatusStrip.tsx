import { de } from "@/content/de";
import type { StatusData } from "@/lib/api/schemas";
import { fmtAgo, fmtNumber, fmtWhen, tpl } from "@/lib/format";
import s from "./Betrieb.module.css";

export function StatusStrip({ st, now }: { st: StatusData | null; now: number }) {
  const b = de.betrieb;
  const word = st ? { ok: b.statusOk, degraded: b.statusDegraded, down: b.statusDown }[st.status] : b.statusUnknown;
  const tone = st ? { ok: "ok", degraded: "amber", down: "red" }[st.status] : "neutral";
  const run = st?.last_run ?? null;
  const ago = run ? fmtAgo((now - Date.parse(run.started_at)) / 1000) : null;
  const failed = st ? (st.failed_runs_24h > 0 ? tpl(b.runsFailed, { n: fmtNumber(st.failed_runs_24h) }) : b.runsNoneFailed) : null;
  return (
    <dl className={s.strip} data-testid="status-strip">
      <div className={s.stat}>
        <dt>{b.sStatus}</dt>
        <dd className={s.statValue}>
          <span className={`${s.dot} ${s[`dot_${tone}`]}`} aria-hidden="true" />
          {word}
        </dd>
      </div>
      <div className={s.stat}>
        <dt>{b.sLastRun}</dt>
        <dd className={s.statValue}>
          {run && ago ? (
            <>
              <span className={s.long}>{tpl(b.lastRun, { ago, id: run.id })}</span>
              <span className={s.short}>{ago}</span>
            </>
          ) : (
            "–"
          )}
        </dd>
      </div>
      <div className={s.stat}>
        <dt>{b.sNewest}</dt>
        <dd className={s.statValue}>{st?.newest_measurement_at ? fmtWhen(st.newest_measurement_at, now) : "–"}</dd>
      </div>
      <div className={s.stat}>
        <dt>{b.sRuns}</dt>
        <dd className={s.statValue}>
          <span className={s.long}>{st ? fmtNumber(st.runs_24h) : "–"}</span>
          <span className={s.short}>
            {st ? `${fmtNumber(st.runs_24h)} · ${tpl(b.runsFailed, { n: fmtNumber(st.failed_runs_24h) })}` : "–"}
          </span>
        </dd>
        {failed ? <dd className={`${s.statNote} ${s.long}`}>{failed}</dd> : null}
      </div>
    </dl>
  );
}
