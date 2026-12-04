import { de } from "@/content/de";
import type { QualityData } from "@/lib/api/schemas";
import { findGaps, worstDay } from "@/lib/domain/calendar";
import { fmtDate, fmtNumber, fmtPercent, MINUS, monthLabel, tpl } from "@/lib/format";
import { QualityCalendar } from "./QualityCalendar";
import { LegendItem, Notice, Swatch, TableDetails, type SwatchKind } from "./ui";
import s from "./Quality.module.css";

const REJECT_ORDER = ["sentinel", "missing", "negative", "implausible", "unparseable", "unknown_unit", "future_timestamp"];
const KEEP_ORDER = ["converted_unit", "parsed_string"];

function deDate(iso: string) {
  return `${iso.slice(8, 10)}.${iso.slice(5, 7)}.${iso.slice(0, 4)}`;
}

interface Finding {
  key: string;
  group: string;
  swatch: SwatchKind;
  label: string;
  count: string;
  action: string;
}

export function findings(q: QualityData): Finding[] {
  const f = de.quality.flags;
  const out: Finding[] = [];
  const missingTotal = fmtNumber(q.funnel.hours_missing);
  const gaps = findGaps(q.days);
  let gapHours = 0;
  for (const g of gaps) {
    gapHours += g.hours;
    out.push({
      key: `gap-${g.from}`,
      group: de.quality.groupMissing,
      swatch: "missing",
      label: tpl(de.quality.gapLabel, { month: monthLabel(g.from.slice(0, 7)).longName }),
      count: `${fmtNumber(g.hours)} h`,
      action:
        g.days > 1
          ? tpl(de.quality.gapAction, { from: `${g.from.slice(8, 10)}.`, to: deDate(g.to), missing: missingTotal })
          : tpl(de.quality.gapActionOne, { from: deDate(g.from), missing: missingTotal }),
    });
  }
  const rest = q.funnel.hours_missing - gapHours;
  if (rest > 0) {
    out.push({
      key: "missing-rest",
      group: de.quality.groupMissing,
      swatch: "red1",
      label: de.quality.otherMissingLabel,
      count: `${fmtNumber(rest)} h`,
      action: tpl(de.quality.otherMissingAction, { missing: missingTotal }),
    });
  }
  const valid = new Set(q.valid_flags);
  const flagKeys = Object.keys(q.flag_counts).filter((k) => k !== "ok");
  const ordered = [
    ...REJECT_ORDER.filter((k) => flagKeys.includes(k)),
    ...flagKeys.filter((k) => !REJECT_ORDER.includes(k) && !KEEP_ORDER.includes(k) && !valid.has(k)),
  ];
  for (const k of ordered) {
    const n = q.flag_counts[k] ?? 0;
    if (n === 0) continue;
    out.push({
      key: k,
      group: de.quality.groupRejected,
      swatch: "red2",
      label: f[k]?.label ?? k,
      count: fmtNumber(n),
      action: f[k]?.action ?? "",
    });
  }
  for (const k of [...KEEP_ORDER, ...flagKeys.filter((x) => valid.has(x) && !KEEP_ORDER.includes(x))]) {
    const n = q.flag_counts[k] ?? 0;
    if (n === 0) continue;
    out.push({ key: k, group: de.quality.groupKept, swatch: "blue3", label: f[k]?.label ?? k, count: fmtNumber(n), action: f[k]?.action ?? "" });
  }
  if (q.funnel.duplicates_resolved > 0) {
    out.push({
      key: "duplicates",
      group: de.quality.groupKept,
      swatch: "valid",
      label: f.duplicates!.label,
      count: fmtNumber(q.funnel.duplicates_resolved),
      action: f.duplicates!.action,
    });
  }
  const corrected = q.days.reduce((a, d) => a + d.corrected, 0);
  if (corrected > 0) {
    out.push({
      key: "corrected",
      group: de.quality.groupKept,
      swatch: "blue3",
      label: f.corrected!.label,
      count: `${fmtNumber(corrected)} h`,
      action: f.corrected!.action,
    });
  }
  return out;
}

export function Quality({ q }: { q: QualityData }) {
  if (q.days.length === 0) return <Notice>{de.quality.empty}</Notice>;
  const fn = q.funnel;
  const coverage = fn.hours_in_window > 0 ? fn.valid_hours / fn.hours_in_window : 0;
  const worst = worstDay(q.days);
  const rows = findings(q);
  const presentPct = fn.hours_in_window > 0 ? (fn.hours_present / fn.hours_in_window) * 100 : 0;
  const validPct = fn.hours_in_window > 0 ? (fn.valid_hours / fn.hours_in_window) * 100 : 0;
  const equation = `${fmtNumber(fn.hours_in_window)} ${MINUS} ${fmtNumber(fn.hours_missing)} ${MINUS} ${fmtNumber(fn.invalid_hours)} = ${fmtNumber(fn.valid_hours)} h`;

  return (
    <div className={s.wrap}>
      <div className={s.top}>
        <div className={s.calendar}>
          <p className={s.kicker}>
            {tpl(de.quality.calendarTitle, { from: fmtDate(q.window_start), to: fmtDate(q.window_end) })}
          </p>
          <QualityCalendar
            days={q.days}
            initial={worst?.date ?? null}
            legend={
              <div className={s.legend}>
                <LegendItem kind="valid" square>
                  {de.quality.legendValid}
                </LegendItem>
                <span className={s.scaleItem}>
                  <Swatch kind="red1" square />
                  <Swatch kind="red2" square />
                  <Swatch kind="red3" square />
                  <span>{de.quality.legendRejected}</span>
                </span>
                <span className={s.scaleItem}>
                  <Swatch kind="blue1" square />
                  <Swatch kind="blue2" square />
                  <Swatch kind="blue3" square />
                  <span>{de.quality.legendCorrected}</span>
                </span>
                <LegendItem kind="missing" square>
                  {de.quality.legendMissing}
                </LegendItem>
                <span className={s.scale}>{de.quality.legendScale}</span>
              </div>
            }
          />
          <p className={s.note}>{de.quality.note}</p>
        </div>

        <div className={s.funnel}>
          <div className={s.equationMobile}>
            <p className={s.equationBig}>{equation}</p>
            <p className={s.note}>
              {tpl(de.quality.equationSub, {
                coverage: fmtPercent(coverage),
                missing: fmtNumber(fn.hours_missing),
                invalid: fmtNumber(fn.invalid_hours),
              })}
            </p>
          </div>
          <div className={s.funnelBody}>
            <p className={s.kicker}>{de.quality.funnelTitle}</p>
            <FunnelBar label={de.quality.funnelExpected} value={fn.hours_in_window} pct={100} cut={0} />
            <FunnelBar
              label={de.quality.funnelPresent}
              value={fn.hours_present}
              pct={presentPct}
              cut={100 - presentPct}
              cutText={tpl(de.quality.funnelMissing, { n: fmtNumber(fn.hours_missing) })}
            />
            <FunnelBar
              label={de.quality.funnelValid}
              value={fn.valid_hours}
              pct={validPct}
              cut={presentPct - validPct}
              cutText={tpl(de.quality.funnelInvalid, { n: fmtNumber(fn.invalid_hours) })}
            />
            <p className={s.equation}>
              {equation}
              <span aria-hidden="true"> · </span>
              <span className="visually-hidden">, Abdeckung </span>
              {fmtPercent(coverage)}
            </p>
            <p className={s.note}>{de.quality.funnelHelp}</p>
          </div>
        </div>
      </div>

      <table className={s.table}>
        <caption className="visually-hidden">{de.quality.heading}</caption>
        <thead>
          <tr>
            <th scope="col" className={s.colGroup}>
              {de.quality.colGroup}
            </th>
            <th scope="col">{de.quality.colFinding}</th>
            <th scope="col" className={s.num}>
              {de.quality.colCount}
            </th>
            <th scope="col" className={s.colAction}>
              {de.quality.colAction}
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key}>
              <td className={s.colGroup}>{r.group}</td>
              <th scope="row" className={s.finding}>
                <Swatch kind={r.swatch} square />
                <span>{r.label}</span>
              </th>
              <td className={s.num}>{r.count}</td>
              <td className={s.colAction}>{r.action}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <td className={s.colGroup} />
            <th scope="row" className={s.finding}>
              {de.quality.validTotal}
            </th>
            <td className={s.num}>{fmtNumber(fn.valid_hours)} h</td>
            <td className={s.colAction}>{tpl(de.quality.validTotalAction, { coverage: fmtPercent(coverage) })}</td>
          </tr>
        </tfoot>
      </table>

      <TableDetails summary={de.quality.tableShow}>
        <table>
          <thead>
            <tr>
              <th scope="col">{de.quality.colDate}</th>
              <th scope="col">{de.quality.colValid}</th>
              <th scope="col">{de.quality.colInvalid}</th>
              <th scope="col">{de.quality.colMissingH}</th>
              <th scope="col">{de.quality.colCorrected}</th>
            </tr>
          </thead>
          <tbody>
            {q.days
              .filter((d) => d.invalid + d.missing + d.corrected > 0)
              .map((d) => (
                <tr key={d.date}>
                  <th scope="row">{deDate(d.date)}</th>
                  <td data-num>
                    {d.valid}/{d.expected_hours}
                  </td>
                  <td data-num>{d.invalid}</td>
                  <td data-num>{d.missing}</td>
                  <td data-num>{d.corrected}</td>
                </tr>
              ))}
          </tbody>
        </table>
      </TableDetails>
    </div>
  );
}

function FunnelBar({
  label,
  value,
  pct,
  cut,
  cutText,
}: {
  label: string;
  value: number;
  pct: number;
  cut: number;
  cutText?: string;
}) {
  return (
    <div className={s.fRow}>
      <div className={s.fHead}>
        <span className={s.fLabel}>{label}</span>
        <span className={s.fValue}>{fmtNumber(value)} h</span>
      </div>
      <div className={s.fBar} aria-hidden="true">
        <span className={s.fRest} style={{ width: `${pct}%` }} />
        {cut > 0 ? <span className={s.fCut} style={{ width: `max(3px, ${cut}%)` }} /> : null}
      </div>
      {cutText ? <p className={s.fCutText}>{`${MINUS} ${cutText}`}</p> : null}
    </div>
  );
}
