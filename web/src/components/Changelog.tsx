import { de } from "@/content/de";
import type { ChangelogData, ChangelogEntry, HistoryData } from "@/lib/api/schemas";
import { changelogView, describeChange, p50Deltas } from "@/lib/domain/changelog";
import { fmtDate, fmtNumber, fmtShortDateTime, fmtSigned, tpl } from "@/lib/format";
import { Notice } from "./ui";
import s from "./Changelog.module.css";

export function changelogSubtitle(history: HistoryData | null, changelog: ChangelogData | null): string | null {
  const pts = history?.points ?? [];
  if (pts.length > 0 && pts[0]!.calculation_id === 1) {
    return tpl(de.changelog.subtitle, { n: fmtNumber(pts[pts.length - 1]!.calculation_id), date: fmtDate(pts[0]!.computed_at) });
  }
  const n = pts.length || changelog?.entries.length || 0;
  return n > 0 ? tpl(de.changelog.subtitleRecent, { n: fmtNumber(n) }) : null;
}

export function Changelog({
  history,
  changelog,
}: {
  history: HistoryData | null;
  changelog: ChangelogData | null;
}) {
  const entries = changelog?.entries ?? [];
  const points = history?.points ?? [];
  if (entries.length === 0 && points.length === 0) return <Notice>{de.changelog.empty}</Notice>;

  return (
    <div className={s.layout}>
      {points.length > 0 ? <DeltaChart history={points} /> : null}
      {entries.length > 0 ? <ChangeTable entries={entries} single={entries.length === 1} /> : null}
    </div>
  );
}

function DeltaChart({ history }: { history: HistoryData["points"] }) {
  const bars = p50Deltas(history, 40);
  const deltas = bars.map((b) => b.delta ?? 0);
  const maxUp = Math.max(0.5, ...deltas);
  const maxDown = Math.max(0.25, ...deltas.map((d) => -d));
  const plusH = 90;
  const minusH = Math.max(14, Math.min(60, (maxDown / maxUp) * plusH));
  const first = history[0]!;
  const last = history[history.length - 1]!;
  const change = last.p50_mwh - first.p50_mwh;
  const direction = Math.abs(change) < 0.5 ? de.changelog.stayed : change > 0 ? de.changelog.rose : de.changelog.fell;
  const firstBar = bars[0]!;
  const lastBar = bars[bars.length - 1]!;

  return (
    <figure className={s.chart}>
      <figcaption className={s.kicker}>{de.changelog.deltaTitle}</figcaption>
      <div
        className={s.deltas}
        role="img"
        aria-label={`${tpl(de.changelog.deltaAria, { n: bars.length })} ${bars
          .filter((b) => b.delta !== null)
          .slice(-10)
          .map((b) => `Rechnung ${b.id}: ${fmtSigned(b.delta!, 2)} MWh`)
          .join("; ")}`}
      >
        <span className={s.scaleLabel}>{fmtSigned(maxUp, 0)}</span>
        <div className={s.plus} style={{ height: plusH }}>
          {bars.map((b, i) => (
            <span key={b.id} className={s.slot}>
              {b.delta === null ? (
                <span className={s.start} />
              ) : b.delta > 0 ? (
                <span
                  className={s.up}
                  data-latest={i === bars.length - 1 || undefined}
                  style={{ height: `max(1px, ${(b.delta / maxUp) * 100}%)` }}
                />
              ) : null}
            </span>
          ))}
        </div>
        <div className={s.zero} />
        <div className={s.minus} style={{ height: minusH }}>
          {bars.map((b) => (
            <span key={b.id} className={s.slot}>
              {b.delta !== null && b.delta < 0 ? (
                <span className={s.down} style={{ height: `max(1px, ${(-b.delta / maxDown) * 100}%)` }} />
              ) : null}
            </span>
          ))}
        </div>
      </div>
      <div className={s.axis} aria-hidden="true">
        <span>
          #{firstBar.id} · {fmtShortDateTime(firstBar.computedAt)}
        </span>
        <span>
          #{lastBar.id} · {fmtShortDateTime(lastBar.computedAt)}
        </span>
      </div>
      <p className={s.note}>
        {tpl(de.changelog.note, {
          direction,
          first: fmtNumber(first.p50_mwh),
          "first-id": first.calculation_id,
          last: fmtNumber(last.p50_mwh),
        })}
      </p>
    </figure>
  );
}

function Row({ e, latest }: { e: ChangelogEntry; latest?: boolean }) {
  const c = describeChange(e);
  return (
    <tr data-latest={latest || undefined}>
      <th scope="row" className={s.id}>
        #{e.calculation_id}
      </th>
      <td className={s.time}>{fmtShortDateTime(e.computed_at)}</td>
      <td className={s.cause}>
        {c.label}
        {c.detail ? ` · ${c.detail}` : ""}
      </td>
      <td className={s.n} data-strong>
        {fmtNumber(e.p50_mwh)}
      </td>
      <td className={s.n} data-neg={(e.delta_p50_mwh ?? 0) < 0 || undefined}>
        {e.delta_p50_mwh === null ? "–" : fmtSigned(e.delta_p50_mwh, 2)}
      </td>
      <td className={s.n}>{fmtNumber(e.p90_mwh)}</td>
      <td className={s.n} data-muted>
        {e.delta_p90_mwh === null ? "–" : fmtSigned(e.delta_p90_mwh, 2)}
      </td>
    </tr>
  );
}

function ChangeTable({ entries, single }: { entries: ChangelogEntry[]; single: boolean }) {
  const view = changelogView(entries, 6);
  return (
    <div className={s.tableWrap}>
      <table className={s.table}>
        <caption className="visually-hidden">{de.changelog.heading}</caption>
        <thead>
          <tr>
            <th scope="col">{de.changelog.colCalculation}</th>
            <th scope="col">{de.changelog.colTime}</th>
            <th scope="col">{de.changelog.colCause}</th>
            <th scope="col" className={s.n}>
              {de.changelog.colP50}
            </th>
            <th scope="col" className={s.n}>
              {de.changelog.colDeltaP50}
            </th>
            <th scope="col" className={s.n}>
              {de.changelog.colP90}
            </th>
            <th scope="col" className={s.n}>
              {de.changelog.colDeltaP90}
            </th>
          </tr>
        </thead>
        <tbody>
          {view.shown.map((e, i) => (
            <Row key={e.calculation_id} e={e} latest={i === 0} />
          ))}
          {view.omitted ? (
            <tr className={s.omitted}>
              <td colSpan={7}>
                {tpl(de.changelog.omitted, {
                  from: view.omitted.from,
                  to: view.omitted.to,
                  min: fmtNumber(view.omitted.minP50),
                  max: fmtNumber(view.omitted.maxP50),
                })}
              </td>
            </tr>
          ) : null}
          {view.initial ? <Row e={view.initial} /> : null}
        </tbody>
      </table>
      {single ? <p className={s.note}>{de.changelog.single}</p> : null}
    </div>
  );
}
