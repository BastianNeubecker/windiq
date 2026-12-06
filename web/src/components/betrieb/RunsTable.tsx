import { de } from "@/content/de";
import type { Run } from "@/lib/api/schemas";
import { runDuration, runOutcome } from "@/lib/domain/runs";
import { fmtNumber, fmtSeconds, fmtTime, tpl } from "@/lib/format";
import { Note, Responsive } from "../ui";
import s from "./Betrieb.module.css";

const SHOWN = 6;

function kind(run: Run): string {
  if (run.sync_mode === "incremental") return de.betrieb.kindIncremental;
  if (run.sync_mode === "full") return de.betrieb.kindFull;
  return run.sync_mode ?? "–";
}

function calc(run: Run, latestCreatedId: number | null, calcId: number | null): { text: string; tone: "new" | "fail" | "plain" } {
  const o = runOutcome(run);
  if (o === "failed") return { text: de.betrieb.runFailed, tone: "fail" };
  if (o === "running") return { text: de.betrieb.runRunning, tone: "plain" };
  if (o === "calcFailed") return { text: de.betrieb.calcFailed, tone: "fail" };
  if (o === "created") {
    return {
      text: run.id === latestCreatedId && calcId != null ? tpl(de.betrieb.calcCreatedId, { id: calcId }) : de.betrieb.calcCreated,
      tone: "new",
    };
  }
  return { text: de.betrieb.calcUnchanged, tone: "plain" };
}

export function runsNote(runs: Run[]): string {
  const ok = runs.filter((r) => {
    const o = runOutcome(r);
    return o !== "failed" && o !== "calcFailed";
  }).length;
  const retries = runs.reduce((a, r) => a + (r.retries ?? 0), 0);
  const base =
    ok === runs.length
      ? tpl(de.betrieb.runsNoteAllOk, { n: runs.length })
      : tpl(de.betrieb.runsNoteSome, { ok, n: runs.length });
  if (retries === 0) return base;
  return `${base} ${tpl(retries === 1 ? de.betrieb.runsNoteRetries : de.betrieb.runsNoteRetriesMany, { n: fmtNumber(retries) })}`;
}

/** The newest runs; the latest run that created a calculation is labelled with the served calculation id. */
export function RunsTable({ runs, calcId }: { runs: Run[]; calcId: number | null }) {
  const shown = runs.slice(0, SHOWN);
  const latestCreated = runs.find((r) => runOutcome(r) === "created")?.id ?? null;
  const rows = shown.map((r) => ({ r, c: calc(r, latestCreated, calcId), d: runDuration(r) }));

  const desktop = (
    <table className={s.runs}>
      <caption className="visually-hidden">{tpl(de.betrieb.runsCaption, { n: shown.length })}</caption>
      <thead>
        <tr>
          <th scope="col">{de.betrieb.colRun}</th>
          <th scope="col">{de.betrieb.colStart}</th>
          <th scope="col">{de.betrieb.colKind}</th>
          <th scope="col" className={s.num}>
            {de.betrieb.colNew}
          </th>
          <th scope="col">{de.betrieb.colCalc}</th>
          <th scope="col" className={s.num}>
            {de.betrieb.colDuration}
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map(({ r, c, d }) => (
          <tr key={r.id} className={c.tone === "new" ? s.rowNew : undefined}>
            <th scope="row" className={s.mono}>
              {r.id}
            </th>
            <td className={s.mono}>{fmtTime(r.started_at)}</td>
            <td>{kind(r)}</td>
            <td className={`${s.num} ${s.mono}`}>{r.rows_new ?? "–"}</td>
            <td className={c.tone === "fail" ? s.fail : undefined}>{c.text}</td>
            <td className={`${s.num} ${s.mono}`}>{d !== null ? fmtSeconds(d) : "–"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );

  const mobile = (
    <ul className={s.runList}>
      {rows.map(({ r, c, d }) => (
        <li key={r.id}>
          <div>
            <p className={s.mono}>{`#${r.id} · ${fmtTime(r.started_at)}`}</p>
            <p className={s.runKind}>
              {kind(r)}
              {r.rows_new ? ` · ${tpl(r.rows_new === 1 ? de.betrieb.newHours : de.betrieb.newHoursMany, { n: r.rows_new })}` : ""}
            </p>
          </div>
          <div className={s.runRight}>
            <p className={c.tone === "new" ? s.calcNew : c.tone === "fail" ? s.fail : undefined}>{c.text}</p>
            <p className={`${s.mono} ${s.subtle}`}>{d !== null ? fmtSeconds(d) : "–"}</p>
          </div>
        </li>
      ))}
    </ul>
  );

  return (
    <>
      <Responsive desktop={desktop} mobile={mobile} />
      <Note>{runsNote(shown)}</Note>
    </>
  );
}
