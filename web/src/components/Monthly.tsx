import { de } from "@/content/de";
import type { MonthlyData, QualityData } from "@/lib/api/schemas";
import { findGaps } from "@/lib/domain/calendar";
import { axisScale } from "@/lib/domain/derivation";
import { classifyMonths, meanOfFullMonths, type MonthRow } from "@/lib/domain/monthly";
import { fmtNumber, monthLabel, tpl } from "@/lib/format";
import { LegendItem, Notice, TableDetails } from "./ui";
import s from "./Monthly.module.css";

function dayMonth(iso: string) {
  return `${iso.slice(8, 10)}.${iso.slice(5, 7)}.`;
}

function shortLabel(r: MonthRow, i: number, n: number) {
  const l = monthLabel(r.month);
  // Year on the first, last and January bars, like the design ("Dez 25", "Jan 26", …).
  return i === 0 || i === n - 1 || l.index === 0 ? `${l.short} ${l.year2}` : l.short;
}

export function Monthly({ data, quality }: { data: MonthlyData; quality: QualityData | null }) {
  const rows = classifyMonths(data.months, data.window_start, data.window_end);
  if (rows.length === 0) return <Notice>{de.monthly.empty}</Notice>;
  const mean = meanOfFullMonths(rows);
  // The filled share is shown only when the headline uses the fill policy.
  const showFilled = data.gap_policy === "fill" && rows.some((r) => r.filledMwh > 0);
  const filled = (r: MonthRow) => (showFilled ? r.filledMwh : 0);
  const max = Math.max(...rows.map((r) => r.grossMwh + filled(r)), mean?.mean ?? 0);
  const { ticks, top } = axisScale(max, 3);
  const pct = (v: number) => `${(v / top) * 100}%`;

  // Whole missing days inside a month (e.g. a source outage) are marked "Lücke".
  const gaps = quality ? findGaps(quality.days) : [];
  const gapMonths = new Set(gaps.map((g) => g.from.slice(0, 7)));
  const partials = rows.filter((r) => r.partial !== null);
  const fullRows = rows.filter((r) => r.partial === null);
  const maxRow = fullRows.reduce<MonthRow | null>((a, r) => (!a || r.grossMwh > a.grossMwh ? r : a), null);
  const minRow = fullRows.reduce<MonthRow | null>((a, r) => (!a || r.grossMwh < a.grossMwh ? r : a), null);
  const description =
    maxRow && minRow
      ? tpl(de.monthly.chartDescription, {
          max: monthLabel(maxRow.month).long,
          "max-value": fmtNumber(maxRow.grossMwh),
          min: monthLabel(minRow.month).long,
          "min-value": fmtNumber(minRow.grossMwh),
        })
      : de.monthly.axis;

  const partialNote =
    partials.length >= 2
      ? tpl(de.monthly.partialNote, {
          first: monthLabel(partials[0]!.month).long,
          last: monthLabel(partials[partials.length - 1]!.month).long,
        })
      : partials.length === 1
        ? tpl(de.monthly.partialNoteOne, { month: monthLabel(partials[0]!.month).long })
        : null;

  const tooltip = (r: MonthRow) =>
    tpl(
      r.partial ? de.monthly.tooltipPartial : filled(r) > 0 ? de.monthly.tooltipFilled : de.monthly.tooltip,
      {
        month: monthLabel(r.month).long,
        gross: fmtNumber(r.grossMwh),
        valid: fmtNumber(r.validHours),
        filled: fmtNumber(r.filledMwh),
        hours: fmtNumber(r.filledHours),
      },
    );

  const sub = (r: MonthRow) =>
    r.partial === "start"
      ? de.monthly.partialStart
      : r.partial === "current"
        ? de.monthly.partialCurrent
        : gapMonths.has(r.month)
          ? de.monthly.gapShort
          : null;

  return (
    <div className={s.wrap}>
      <p className={s.axisTitle}>{showFilled ? de.monthly.axisFill : de.monthly.axis}</p>
      <div className={s.chart} role="img" aria-label={description}>
        <div className={s.plot}>
          {ticks.map((t) => (
            <div key={t} className={s.gridline} data-zero={t === 0 || undefined} style={{ bottom: pct(t) }}>
              <span className={s.tick}>{fmtNumber(t)}</span>
            </div>
          ))}
          <div className={s.bars}>
            {rows.map((r) => (
              <div key={r.month} className={s.col} title={tooltip(r)}>
                <span className={s.bar} data-partial={r.partial ?? undefined} style={{ height: pct(r.grossMwh) }} />
                {filled(r) > 0 ? (
                  <span className={s.filled} style={{ bottom: pct(r.grossMwh), height: pct(filled(r)) }} />
                ) : null}
                <span
                  className={s.value}
                  data-partial={r.partial ?? undefined}
                  data-max={r === maxRow || undefined}
                  style={{ bottom: `calc(${pct(r.grossMwh + filled(r))} + 4px)` }}
                >
                  {fmtNumber(r.grossMwh)}
                </span>
              </div>
            ))}
          </div>
          {mean ? <div className={s.mean} style={{ bottom: pct(mean.mean) }} /> : null}
        </div>
        <div className={s.labels}>
          {rows.map((r, i) => {
            const sb = sub(r);
            return (
              <div key={r.month} className={s.label}>
                <span>{shortLabel(r, i, rows.length)}</span>
                {sb ? (
                  <span className={s.labelSub} data-gap={sb === de.monthly.gapShort || undefined}>
                    {sb}
                  </span>
                ) : null}
              </div>
            );
          })}
        </div>
      </div>

      {/* Mobile: horizontal bars */}
      <ul className={s.list} aria-hidden="true">
        {rows.map((r, i) => {
          const sb = sub(r);
          return (
            <li key={r.month} className={s.item}>
              <span className={s.itemLabel}>{shortLabel(r, i, rows.length)}</span>
              <span className={s.track}>
                <span className={s.hbar} data-partial={r.partial ?? undefined} style={{ width: pct(r.grossMwh) }} />
                {filled(r) > 0 ? (
                  <span className={s.hfilled} style={{ left: pct(r.grossMwh), width: pct(filled(r)) }} />
                ) : null}
                {mean ? <span className={s.hmean} style={{ left: pct(mean.mean) }} /> : null}
              </span>
              <span className={s.itemValue} data-partial={r.partial ?? undefined}>
                {sb ? <span className={s.itemSub} data-gap={sb === de.monthly.gapShort || undefined}>{sb} </span> : null}
                {fmtNumber(r.grossMwh)}
              </span>
            </li>
          );
        })}
      </ul>

      <div className={s.notes}>
        {partialNote ? <p>{partialNote}</p> : null}
        {gaps.map((g) => (
          <p key={g.from}>
            {tpl(showFilled ? de.monthly.gapNoteFill : de.monthly.gapNote, {
              month: monthLabel(g.from.slice(0, 7)).longName,
              from: dayMonth(g.from),
              to: `${dayMonth(g.to)}${g.to.slice(0, 4)}`,
            })}
          </p>
        ))}
      </div>

      <div className={s.legend}>
        <LegendItem kind="ink">{de.monthly.legendFull}</LegendItem>
        <LegendItem kind="dashed">{de.monthly.legendPartial}</LegendItem>
        {showFilled ? <LegendItem kind="gap">{de.monthly.legendFilled}</LegendItem> : null}
        {mean ? (
          <LegendItem kind="meanLine">
            {mean.count > 1
              ? tpl(de.monthly.legendMean, {
                  mean: fmtNumber(mean.mean),
                  from: monthLabel(mean.from).longName,
                  to: monthLabel(mean.to).longName,
                })
              : tpl(de.monthly.legendMeanOne, { mean: fmtNumber(mean.mean) })}
          </LegendItem>
        ) : null}
      </div>

      <TableDetails summary={de.monthly.tableShow}>
        <table>
          <thead>
            <tr>
              <th scope="col">{de.monthly.colMonth}</th>
              <th scope="col">{de.monthly.colEnergy}</th>
              <th scope="col">{de.monthly.colHours}</th>
              {showFilled ? <th scope="col">{de.monthly.colFilled}</th> : null}
              <th scope="col">{de.monthly.colNote}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.month}>
                <th scope="row">{monthLabel(r.month).long}</th>
                <td data-num>{fmtNumber(r.grossMwh)}</td>
                <td data-num>{fmtNumber(r.validHours)}</td>
                {showFilled ? <td data-num>{fmtNumber(r.filledMwh)}</td> : null}
                <td>{r.partial ? de.monthly.partialLabel : gapMonths.has(r.month) ? de.monthly.gapShort : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableDetails>
    </div>
  );
}
