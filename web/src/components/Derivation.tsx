import { de } from "@/content/de";
import type { YieldData } from "@/lib/api/schemas";
import {
  buildWaterfall,
  axisScale,
  gapRuleComparison,
  totalLossFraction,
  p90Discount,
  type Step,
} from "@/lib/domain/derivation";
import { fmtNumber, fmtPercent, fmtSigned, MINUS, NBSP, tpl } from "@/lib/format";
import { LegendItem, TableDetails } from "./ui";
import s from "./Derivation.module.css";

type StepText = { name: string; sub?: string; long: string; mobile?: string };

function stepText(step: Step, y: YieldData): StepText {
  const t = de.derivation.steps;
  switch (step.kind) {
    case "measured":
      return { ...t.measured, sub: tpl(t.measured.sub, { valid: fmtNumber(y.valid_hours) }) };
    case "gap":
      if (y.gap_policy === "fill") {
        const hours = y.gap_fill
          ? y.gap_fill.interpolated_hours + y.gap_fill.month_filled_hours
          : y.hours_in_window - y.valid_hours;
        return { ...t.fill, sub: tpl(t.fill.sub, { hours: fmtNumber(hours) }) };
      }
      return {
        ...t.gap,
        sub: tpl(t.gap.sub, { expected: fmtNumber(y.hours_in_window), valid: fmtNumber(y.valid_hours) }),
      };
    case "total":
      return t.gross;
    case "loss": {
      const known = (t as Record<string, StepText | undefined>)[step.key];
      const pct = `${MINUS}${fmtNumber((step.fraction ?? 0) * 100, 0)}${NBSP}%`;
      const name = known?.name ?? step.key;
      return { name, sub: pct, long: `${known?.long ?? step.key} ${pct}`, mobile: `${name} ${pct}` };
    }
    case "net":
      return t.net;
    case "uncertainty":
      return t.uncertainty;
    case "p90":
      return t.p90;
  }
}

function fmtStepValue(step: Step): string {
  return step.kind === "measured" || step.kind === "total" || step.kind === "net" || step.kind === "p90"
    ? fmtNumber(step.value)
    : fmtSigned(step.value);
}

/** Parts of the gap filling as [label, MWh]: interpolation of short gaps, then month means. */
function fillParts(y: YieldData): [string, number][] {
  const g = y.gap_fill;
  if (!g) return [];
  const t = de.derivation;
  const month =
    g.fallback_hours > 0
      ? tpl(t.fillMonthFallback, { hours: fmtNumber(g.month_filled_hours), fallback: fmtNumber(g.fallback_hours) })
      : tpl(t.fillMonth, { hours: fmtNumber(g.month_filled_hours) });
  return [
    [tpl(t.fillInterpolated, { hours: fmtNumber(g.interpolated_hours) }), g.interpolated_mwh],
    [month, g.month_filled_mwh],
  ];
}

/** Gap-fill breakdown and the three gap rules side by side; the headline rule is marked. */
function GapRules({ y }: { y: YieldData }) {
  const rows = gapRuleComparison(y);
  if (rows.length === 0) return null;
  const t = de.derivation;
  const label = {
    measured_only: t.compareMeasured,
    extrapolated: tpl(t.compareExtrapolated, {
      expected: fmtNumber(y.hours_in_window),
      valid: fmtNumber(y.valid_hours),
    }),
    filled: t.compareFilled,
  };
  const parts = y.gap_policy === "fill" ? fillParts(y) : [];
  return (
    <div className={s.compare}>
      {parts.length > 0 ? (
        <ul className={s.fillParts}>
          {parts.map(([part, mwh]) => (
            <li key={part}>
              <span>{part}</span>
              <span className={s.num}>
                {fmtSigned(mwh)}
                {NBSP}MWh
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      <table className={s.compareTable}>
        <caption>{t.compareCaption}</caption>
        <thead>
          <tr>
            <th scope="col">{t.compareRule}</th>
            <th scope="col">{t.compareGross}</th>
            <th scope="col">{t.compareP50}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key} data-used={r.used || undefined}>
              <th scope="row">
                {label[r.key]}
                {r.used ? <span className={s.used}> · {t.compareUsed}</span> : null}
              </th>
              <td>{fmtNumber(r.grossMwh)}</td>
              <td>{fmtNumber(r.p50Mwh)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Derivation({ y }: { y: YieldData }) {
  const steps = buildWaterfall(y);
  const max = Math.max(...steps.map((x) => x.high));
  const { ticks, top } = axisScale(max, 4);
  const pct = (v: number) => `${(v / top) * 100}%`;
  const losses = y.headline.loss_chain;
  const formulaFactors = losses.map((l) => fmtNumber(1 - l.fraction, 2)).join(" · ");
  const descriptionTemplate =
    y.gap_policy === "fill"
      ? de.derivation.chartDescriptionFill
      : y.gap_policy === "extrapolate"
        ? de.derivation.chartDescription
        : de.derivation.chartDescriptionMeasured;
  const description = tpl(descriptionTemplate, {
    measured: fmtNumber(y.gross_measured_mwh),
    gross: fmtNumber(y.headline.gross_mwh),
    p50: fmtNumber(y.headline.p50_mwh),
    p90: fmtNumber(y.headline.p90_mwh),
  });

  return (
    <div className={s.layout}>
      <div className={s.notes}>
        <p className={s.intro}>
          {y.gap_policy === "fill"
            ? de.derivation.introFill
            : y.gap_policy === "extrapolate"
              ? de.derivation.intro
              : de.derivation.introMeasuredOnly}
        </p>
        <p className={s.losses}>{tpl(de.derivation.losses, { total: fmtPercent(totalLossFraction(y)) })}</p>
        <div className={s.formulas}>
          <code>AEP netto = AEP brutto · {formulaFactors}</code>
          <code>P90 = P50 · (1 − 1,282 · U)</code>
          <code>
            U = {fmtPercent(y.uncertainty)} → Abschlag {fmtPercent(p90Discount(y), 2)} von P50
          </code>
        </div>
        <GapRules y={y} />
        <div className={s.legend}>
          <LegendItem kind="measured">{de.derivation.legendMeasured}</LegendItem>
          {y.gap_policy !== "measured_only" ? (
            <LegendItem kind="gap">
              {y.gap_policy === "fill" ? de.derivation.legendFill : de.derivation.legendGap}
            </LegendItem>
          ) : null}
          <LegendItem kind="loss">{de.derivation.legendLoss}</LegendItem>
          <LegendItem kind="outline">{de.derivation.legendUncertainty}</LegendItem>
        </div>
        <p className={s.rounding}>{de.derivation.rounding}</p>
      </div>

      <figure className={s.figure}>
        <figcaption className={s.axisTitle}>{de.derivation.axis}</figcaption>
        {/* Desktop: vertical waterfall */}
        <div className={s.chart} role="img" aria-label={description}>
          <div className={s.plot}>
            {ticks.map((t) => (
              <div key={t} className={s.gridline} data-zero={t === 0 || undefined} style={{ bottom: pct(t) }}>
                <span className={s.tick}>{fmtNumber(t)}</span>
              </div>
            ))}
            <div className={s.columns}>
              {steps.map((st) => (
                <div key={st.key} className={s.column}>
                  <span
                    className={s.bar}
                    data-kind={st.kind}
                    style={{ bottom: pct(st.low), height: `max(2px, ${pct(st.high - st.low)})` }}
                  />
                  <span className={s.value} data-kind={st.kind} style={{ bottom: `calc(${pct(st.high)} + 6px)` }}>
                    {fmtStepValue(st)}
                  </span>
                  {st.kind === "gap" || st.kind === "loss" || st.kind === "uncertainty" ? (
                    <span className={s.connector} style={{ bottom: pct(st.kind === "gap" ? st.high : st.low) }} />
                  ) : null}
                </div>
              ))}
            </div>
          </div>
          <div className={s.categories}>
            {steps.map((st) => {
              const t = stepText(st, y);
              return (
                <div key={st.key} className={s.category} data-strong={["total", "net", "p90"].includes(st.kind) || undefined}>
                  <span className={s.catName}>{t.name}</span>
                  {t.sub ? <span className={s.catSub}>{t.sub}</span> : null}
                </div>
              );
            })}
          </div>
        </div>

        {/* Mobile: horizontal waterfall */}
        <div className={s.rows} aria-hidden="true">
          {steps.map((st) => {
            const t = stepText(st, y);
            return (
              <div key={st.key} className={s.row} data-strong={["total", "net", "p90"].includes(st.kind) || undefined}>
                <span className={s.rowLabel}>{t.mobile ?? t.name}</span>
                <span className={s.track}>
                  <span
                    className={s.hbar}
                    data-kind={st.kind}
                    style={{ left: pct(st.low), width: `max(2px, ${pct(st.high - st.low)})` }}
                  />
                </span>
                <span className={s.rowValue} data-kind={st.kind}>
                  {fmtStepValue(st)}
                </span>
              </div>
            );
          })}
        </div>

        <TableDetails summary={de.derivation.tableShow}>
          <table>
            <caption className="visually-hidden">{description}</caption>
            <thead>
              <tr>
                <th scope="col">{de.derivation.tableStep}</th>
                <th scope="col">{de.derivation.tableChange}</th>
                <th scope="col">{de.derivation.tableResult}</th>
              </tr>
            </thead>
            <tbody>
              {steps.flatMap((st) => {
                const t = stepText(st, y);
                const isLevel = ["measured", "total", "net", "p90"].includes(st.kind);
                const row = (
                  <tr key={st.key}>
                    <th scope="row">{t.long}</th>
                    <td data-num>{isLevel ? "" : fmtSigned(st.value)}</td>
                    <td data-num>{fmtNumber(isLevel ? st.value : st.low === st.high ? st.high : st.value < 0 ? st.low : st.high)}</td>
                  </tr>
                );
                if (st.kind !== "gap" || y.gap_policy !== "fill") return [row];
                return [
                  row,
                  ...fillParts(y).map(([part, mwh]) => (
                    <tr key={part}>
                      <th scope="row">{tpl(de.derivation.fillPart, { part })}</th>
                      <td data-num>{fmtSigned(mwh)}</td>
                      <td data-num />
                    </tr>
                  )),
                ];
              })}
            </tbody>
          </table>
        </TableDetails>
      </figure>
    </div>
  );
}
