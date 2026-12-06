import { de } from "@/content/de";
import type { YieldData } from "@/lib/api/schemas";
import { fmtNumber, fmtSpeed, NBSP, tpl } from "@/lib/format";
import s from "./FormulaRow.module.css";

export function FormulaRow({ y }: { y: YieldData }) {
  const vm = y.mean_wind_speed_measured_ms;
  const vh = y.mean_wind_speed_hub_ms;
  const factor = (y.hub_height_m / y.measurement_height_m) ** y.shear_exponent;
  const m = (h: number) => `${fmtNumber(h)}${NBSP}m`;
  return (
    <dl className={s.row}>
      <div className={s.cell}>
        <dt className={s.label}>{de.wind.fMast}</dt>
        <dd className={s.value}>{vm != null ? fmtSpeed(vm) : "–"}</dd>
        <dd className={s.note}>{tpl(de.wind.fMastNote, { h: m(y.measurement_height_m) })}</dd>
      </div>
      <div className={s.cell}>
        <dt className={s.label}>
          {de.wind.fAlpha} <span className={s.greek}>α</span>
        </dt>
        <dd className={s.value}>{fmtNumber(y.shear_exponent, 2)}</dd>
        <dd className={s.note}>{de.wind.fAlphaNote}</dd>
      </div>
      <div className={`${s.cell} ${s.wide}`}>
        <dt className={s.label}>{de.wind.fFormula}</dt>
        <dd className={s.formula}>
          {tpl(de.wind.fFormulaValue, { hh: fmtNumber(y.hub_height_m), mh: fmtNumber(y.measurement_height_m) })}
        </dd>
        <dd className={s.note}>{tpl(de.wind.fFormulaNote, { factor: fmtNumber(factor, 3) })}</dd>
      </div>
      <div className={s.cell}>
        <dt className={s.label}>{de.wind.fHub}</dt>
        <dd className={s.value}>
          <span className={s.dot} aria-hidden="true" />
          {vh != null ? fmtSpeed(vh) : "–"}
        </dd>
        <dd className={s.note}>{m(y.hub_height_m)}</dd>
      </div>
    </dl>
  );
}
