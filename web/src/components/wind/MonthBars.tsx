import { de } from "@/content/de";
import type { MonthlyData } from "@/lib/api/schemas";
import { classifyMonths, type MonthRow } from "@/lib/domain/monthly";
import { fmtHours, fmtNumber, monthLabel, tpl } from "@/lib/format";
import { Panel, Responsive } from "../ui";
import s from "./MonthBars.module.css";

const total = (r: MonthRow) => r.grossMwh + r.filledMwh;

function shortLabel(r: MonthRow): string {
  const l = monthLabel(r.month);
  return r.partial ? `${l.short} ${l.year2}` : l.short;
}

const pad = (n: number) => String(n).padStart(2, "0");

/** "06.–31.12.2025" and "01.–06.12.2026" for the cut months at both ends of the window. */
export function partialRanges(windowStart: string, windowEnd: string) {
  const ws = new Date(windowStart);
  const lastHour = new Date(Date.parse(windowEnd) - 3_600_000);
  const monthEnd = new Date(Date.UTC(ws.getUTCFullYear(), ws.getUTCMonth() + 1, 0)).getUTCDate();
  const first = `${pad(ws.getUTCDate())}.–${monthEnd}.${pad(ws.getUTCMonth() + 1)}.${ws.getUTCFullYear()}`;
  const last = `01.–${pad(lastHour.getUTCDate())}.${pad(lastHour.getUTCMonth() + 1)}.${lastHour.getUTCFullYear()}`;
  return { first, last, day: `${pad(ws.getUTCDate())}.${pad(ws.getUTCMonth() + 1)}.` };
}

/** Subtitle: strongest vs. weakest full month. */
export function monthlySubtitle(rows: MonthRow[]): string {
  const full = rows.filter((r) => r.partial === null && total(r) > 0);
  if (full.length < 2) return de.wind.monthlySubPlain;
  const max = full.reduce((a, b) => (total(b) > total(a) ? b : a));
  const min = full.reduce((a, b) => (total(b) < total(a) ? b : a));
  return tpl(de.wind.monthlySub, {
    max: monthLabel(max.month).longName,
    min: monthLabel(min.month).longName,
    ratio: fmtNumber(total(max) / total(min), 1),
  });
}

export function largestFill(rows: MonthRow[]): MonthRow | null {
  const r = rows.filter((x) => x.filledHours > 0).reduce<MonthRow | null>((a, b) => (!a || b.filledHours > a.filledHours ? b : a), null);
  return r;
}

export function MonthBars({ data }: { data: MonthlyData }) {
  const rows = classifyMonths(data.months, data.window_start, data.window_end);
  const max = Math.max(1, ...rows.map(total));
  const top = max * 1.12;
  const big = largestFill(rows);
  const ranges = partialRanges(data.window_start, data.window_end);
  const hasFill = rows.some((r) => r.filledMwh > 0);

  const desktop = (
    <div aria-hidden="true">
      <p className={s.unit}>{de.wind.monthlyUnit}</p>
      <div className={s.plot}>
        {rows.map((r) => (
          <div key={r.month} className={`${s.col} ${r.partial ? s.partial : ""}`}>
            <span className={s.stack} style={{ height: `${(total(r) / top) * 100}%` }}>
              <span className={s.value}>{fmtNumber(total(r))}</span>
              {r.filledMwh > 0 ? <span className={s.filled} style={{ flexGrow: r.filledMwh }} /> : null}
              <span className={s.measured} style={{ flexGrow: Math.max(r.grossMwh, 0.0001) }} />
            </span>
          </div>
        ))}
      </div>
      <div className={s.labels}>
        {rows.map((r) => (
          <span key={r.month} className={r.partial ? s.labelMuted : undefined}>
            {shortLabel(r)}
          </span>
        ))}
      </div>
    </div>
  );

  const mobile = (
    <ul className={s.mrows} aria-hidden="true">
      {rows.map((r) => (
        <li key={r.month} className={`${s.mrow} ${r.partial ? s.partial : ""}`}>
          <span className={s.mlabel}>{shortLabel(r)}</span>
          <span className={s.mtrack}>
            <span className={s.mstack} style={{ width: `${(total(r) / max) * 100}%` }}>
              <span className={s.measured} style={{ flexGrow: Math.max(r.grossMwh, 0.0001) }} />
              {r.filledMwh > 0 ? <span className={s.filled} style={{ flexGrow: r.filledMwh }} /> : null}
            </span>
          </span>
          <span className={s.mvalue}>{fmtNumber(total(r))}</span>
        </li>
      ))}
    </ul>
  );

  return (
    <Panel as="figure" className={s.panel}>
      <figcaption className="visually-hidden">{de.wind.monthlyCaption}</figcaption>
      <Responsive desktop={desktop} mobile={mobile} />
      <div className={s.legend}>
        <ul className={s.keys}>
          <li>
            <span className={`${s.swatch} ${s.measured}`} aria-hidden="true" />
            {de.wind.legMeasured}
          </li>
          {hasFill ? (
            <li>
              <span className={`${s.swatch} ${s.filled}`} aria-hidden="true" />
              <span className={s.long}>{de.wind.legFilled}</span>
              <span className={s.short}>
                {big
                  ? tpl(de.wind.legFilledShort, { month: monthLabel(big.month).longName, hours: fmtHours(big.filledHours) })
                  : de.wind.legFilled}
              </span>
            </li>
          ) : null}
          {rows.some((r) => r.partial) ? (
            <li>
              <span className={`${s.swatch} ${s.swatchPartial}`} aria-hidden="true" />
              <span className={s.long}>{tpl(de.wind.legPartial, ranges)}</span>
              <span className={s.short}>{tpl(de.wind.legPartialShort, ranges)}</span>
            </li>
          ) : null}
        </ul>
        {big ? (
          <p className={`${s.hint} ${s.long}`}>
            {tpl(de.wind.largestFill, { month: monthLabel(big.month).longName, hours: fmtHours(big.filledHours) })}
          </p>
        ) : null}
      </div>
      <div className="visually-hidden">
        <table>
          <caption>{de.wind.monthlyCaption}</caption>
          <thead>
            <tr>
              <th scope="col">{de.wind.colMonth}</th>
              <th scope="col">{de.wind.colMeasured}</th>
              <th scope="col">{de.wind.colFilled}</th>
              <th scope="col">{de.wind.colTotal}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.month}>
                <th scope="row">
                  {monthLabel(r.month).long}
                  {r.partial ? ` (${de.wind.partial})` : ""}
                </th>
                <td>{`${fmtNumber(r.grossMwh)} MWh`}</td>
                <td>{`${fmtNumber(r.filledMwh)} MWh, ${fmtHours(r.filledHours)}`}</td>
                <td>{`${fmtNumber(total(r))} MWh`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
