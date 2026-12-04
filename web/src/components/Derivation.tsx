import { de } from "@/content/de";
import type { YieldData } from "@/lib/api/schemas";
import { buildWaterfall, axisScale, totalLossFraction, Z_P90, type Step } from "@/lib/domain/derivation";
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

export function Derivation({ y }: { y: YieldData }) {
  const steps = buildWaterfall(y);
  const max = Math.max(...steps.map((x) => x.high));
  const { ticks, top } = axisScale(max, 4);
  const pct = (v: number) => `${(v / top) * 100}%`;
  const losses = y.headline.loss_chain;
  const formulaFactors = losses.map((l) => fmtNumber(1 - l.fraction, 2)).join(" · ");
  const description = tpl(de.derivation.chartDescription, {
    measured: fmtNumber(y.gross_measured_mwh),
    gross: fmtNumber(y.headline.gross_mwh),
    p50: fmtNumber(y.headline.p50_mwh),
    p90: fmtNumber(y.headline.p90_mwh),
  });

  return (
    <div className={s.layout}>
      <div className={s.notes}>
        <p className={s.intro}>
          {y.gap_policy === "extrapolate" ? de.derivation.intro : de.derivation.introMeasuredOnly}
        </p>
        <p className={s.losses}>{tpl(de.derivation.losses, { total: fmtPercent(totalLossFraction(y)) })}</p>
        <div className={s.formulas}>
          <code>AEP netto = AEP brutto · {formulaFactors}</code>
          <code>P90 = P50 · (1 − 1,282 · U)</code>
          <code>
            U = {fmtPercent(y.uncertainty)} → Abschlag {fmtPercent(Z_P90 * y.uncertainty, 2)} von P50
          </code>
        </div>
        <div className={s.legend}>
          <LegendItem kind="measured">{de.derivation.legendMeasured}</LegendItem>
          {y.gap_policy === "extrapolate" ? <LegendItem kind="gap">{de.derivation.legendGap}</LegendItem> : null}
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
              {steps.map((st) => {
                const t = stepText(st, y);
                const isLevel = ["measured", "total", "net", "p90"].includes(st.kind);
                return (
                  <tr key={st.key}>
                    <th scope="row">{t.long}</th>
                    <td data-num>{isLevel ? "" : fmtSigned(st.value)}</td>
                    <td data-num>{fmtNumber(isLevel ? st.value : st.low === st.high ? st.high : st.value < 0 ? st.low : st.high)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </TableDetails>
      </figure>
    </div>
  );
}
