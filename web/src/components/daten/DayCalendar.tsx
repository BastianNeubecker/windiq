import { de } from "@/content/de";
import type { QualityData } from "@/lib/api/schemas";
import { affectedDays, dayLevel, filledHours, longestOutage, monthRows, type MonthRow } from "@/lib/domain/calendar";
import { fmtDate, fmtHours, fmtNumber, monthLabel, tpl } from "@/lib/format";
import { Panel } from "../ui";
import s from "./DayCalendar.module.css";

const HEADER_DAYS = new Set([1, 5, 10, 15, 20, 25, 31]);

/** "Dez 2025" for the first and last row (the window starts and ends in the same month), else "Jan". */
export function rowLabel(rows: MonthRow[], i: number): string {
  const l = monthLabel(rows[i]!.month);
  const repeated = rows.some((r, j) => j !== i && r.month.slice(5) === rows[i]!.month.slice(5));
  return repeated ? `${l.short} ${l.year}` : l.short;
}

function SummaryTable({ rows }: { rows: MonthRow[] }) {
  return (
    <div className="visually-hidden">
      <table>
        <caption>{de.daten.calTableCaption}</caption>
        <thead>
          <tr>
            <th scope="col">{de.daten.calColMonth}</th>
            <th scope="col">{de.daten.calColDays}</th>
            <th scope="col">{de.daten.calColHours}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.month}>
              <th scope="row">{monthLabel(r.month).long}</th>
              <td>{fmtNumber(r.affectedDays)}</td>
              <td>{fmtHours(r.filledHours)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Desktop: one box per day, one row per month. */
export function DayCalendar({ q }: { q: QualityData }) {
  const rows = monthRows(q.days);
  const affected = affectedDays(q.days);
  return (
    <Panel as="figure" className={s.panel}>
      <figcaption className="visually-hidden">{de.daten.calCaption}</figcaption>
      <div className={s.grid} aria-hidden="true">
        <span />
        {Array.from({ length: 31 }, (_, i) => (
          <span key={i} className={s.dayNum}>
            {HEADER_DAYS.has(i + 1) ? i + 1 : ""}
          </span>
        ))}
        {rows.map((r, i) => (
          <Row key={r.month} row={r} label={rowLabel(rows, i)} />
        ))}
      </div>
      <div className={s.legend}>
        <ul className={s.keys}>
          <li>
            <span className={`${s.swatch} ${s.l0}`} aria-hidden="true" />
            {de.daten.legAllValid}
          </li>
          <li>
            <span className={`${s.swatch} ${s.l1}`} aria-hidden="true" />
            {de.daten.legFew}
          </li>
          <li>
            <span className={`${s.swatch} ${s.l2}`} aria-hidden="true" />
            {de.daten.legMany}
          </li>
        </ul>
        <p className={s.count}>
          {tpl(de.daten.affected, { n: fmtNumber(affected), total: fmtNumber(q.days.length) })}
        </p>
      </div>
      <SummaryTable rows={rows} />
    </Panel>
  );
}

function Row({ row, label }: { row: MonthRow; label: string }) {
  return (
    <>
      <span className={s.month}>{label}</span>
      {Array.from({ length: 31 }, (_, i) => {
        if (i >= row.daysInMonth) return <span key={i} />;
        const d = row.cells[i];
        if (!d) return <span key={i} />;
        const n = filledHours(d);
        return (
          <span
            key={i}
            className={`${s.cell} ${s[`l${dayLevel(d)}`]}`}
            title={`${fmtDate(d.date)}: ${n === 0 ? "alle Stunden gültig" : `${fmtHours(n)} ergänzt`}`}
          />
        );
      })}
    </>
  );
}

/** Mobile: filled hours per month as horizontal bars; the month with the longest outage in navy. */
export function MonthGaps({ q }: { q: QualityData }) {
  const rows = monthRows(q.days);
  const outage = longestOutage(q.days);
  const max = Math.max(1, ...rows.map((r) => r.filledHours));
  return (
    <figure>
      <figcaption className="visually-hidden">{de.daten.calTableCaption}</figcaption>
      <Panel className={s.mobilePanel}>
        <ul className={s.mrows}>
          {rows.map((r, i) => {
            const heavy = outage !== null && outage.from.slice(0, 7) === r.month;
            return (
              <li key={r.month} className={s.mrow}>
                <span className={s.mlabel}>{rowLabel(rows, i)}</span>
                <span className={s.mtrack} aria-hidden="true">
                  <span
                    className={`${s.mbar} ${heavy ? s.mbarHeavy : ""}`}
                    style={{ width: `${Math.max(3, (r.filledHours / max) * 100)}%` }}
                  />
                </span>
                <span className={s.mvalue}>{fmtHours(r.filledHours)}</span>
              </li>
            );
          })}
        </ul>
      </Panel>
    </figure>
  );
}
