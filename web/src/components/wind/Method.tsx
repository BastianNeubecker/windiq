import { de } from "@/content/de";
import type { PowerCurveData, YieldData } from "@/lib/api/schemas";
import { powerCurveBars, ratedSpeed } from "@/lib/domain/wind";
import { fmtNumber, fmtPercent, fmtSpeed, NBSP, tpl } from "@/lib/format";
import { Panel } from "../ui";
import s from "./Method.module.css";

const mw = (kw: number) => `${fmtNumber(kw / 1000, 1)}${NBSP}MW`;
const speed0 = (v: number) => fmtSpeed(v, 0);

export function PowerCurve({ pc }: { pc: PowerCurveData }) {
  const bars = powerCurveBars(pc);
  const max = Math.max(1, pc.rated_power_kw, ...bars.map((b) => b.powerKw));
  const rated = ratedSpeed(pc);
  return (
    <Panel as="figure" className={s.pcPanel}>
      <div className={s.pcHead}>
        <figcaption className={s.pcTitle}>
          {de.wind.pcTitle}
          <span className="visually-hidden">: {de.wind.pcCaption}</span>
        </figcaption>
        <p className={s.pcUnit} aria-hidden="true">
          {de.wind.pcUnit}
        </p>
      </div>
      <div className={s.pcPlot} aria-hidden="true">
        {bars.map((b) => (
          <span
            key={b.speed}
            className={`${s.pcBar} ${b.mark ? s.pcMark : ""}`}
            style={{ height: `${(b.powerKw / max) * 92}%` }}
          />
        ))}
      </div>
      <div className={s.pcAxis} aria-hidden="true">
        {bars.map((b) => (
          <span key={b.speed}>{b.speed === 0 || b.mark ? b.speed : ""}</span>
        ))}
      </div>
      <ul className={s.keys}>
        <li>
          <span className={s.keyValue}>{speed0(pc.cut_in_ms)}</span>
          <span className={s.keyText}>{de.wind.pcCutIn}</span>
        </li>
        {rated !== null ? (
          <li>
            <span className={s.keyValue}>{speed0(rated)}</span>
            <span className={s.keyText}>{tpl(de.wind.pcRated, { rated: mw(pc.rated_power_kw) })}</span>
          </li>
        ) : null}
        <li>
          <span className={s.keyValue}>{speed0(pc.cut_out_ms)}</span>
          <span className={s.keyText}>{de.wind.pcCutOut}</span>
        </li>
      </ul>
      <div className="visually-hidden">
        <table>
          <caption>{de.wind.pcCaption}</caption>
          <thead>
            <tr>
              <th scope="col">{de.wind.pcColSpeed}</th>
              <th scope="col">{de.wind.pcColPower}</th>
            </tr>
          </thead>
          <tbody>
            {pc.curve.map((p) => (
              <tr key={p.wind_speed_ms}>
                <td>{fmtSpeed(p.wind_speed_ms, 1)}</td>
                <td>{`${fmtNumber(p.power_kw)} kW`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

export function assumptionItems(y: YieldData, pc: PowerCurveData | null) {
  const pct = (f: number) => fmtPercent(f, 0);
  const chain = y.headline.loss_chain.map((l) => `× ${fmtNumber(1 - l.fraction, 2)}`).join(" ");
  const u = fmtNumber(y.uncertainty, 2);
  const rated = pc ? ratedSpeed(pc) : null;
  const mv = y.master_versions;
  return {
    powerCurve:
      pc && rated !== null
        ? tpl(de.wind.vPowerCurve, {
            cutIn: speed0(pc.cut_in_ms),
            rated: mw(pc.rated_power_kw),
            ratedAt: speed0(rated),
            cutOut: speed0(pc.cut_out_ms),
          })
        : null,
    losses: tpl(de.wind.vLosses, {
      a: pct(y.losses.availability),
      e: pct(y.losses.electrical),
      w: pct(y.losses.wake),
      chain,
    }),
    lossesShort: tpl(de.wind.vLossesShort, { a: pct(y.losses.availability), e: pct(y.losses.electrical), w: pct(y.losses.wake) }),
    uncertainty: tpl(de.wind.vUncertainty, { u: pct(y.uncertainty) }),
    uncertaintyShort: tpl(de.wind.vUncertaintyShort, { u: pct(y.uncertainty) }),
    p90: tpl(de.wind.vP90, { u }),
    p90Factor: tpl(de.wind.vP90Factor, { f: fmtNumber(1 - 1.2816 * y.uncertainty, 3) }),
    figures: tpl(de.wind.vFigures, {
      flh: fmtNumber(y.headline.full_load_hours),
      cf: fmtPercent(y.headline.capacity_factor),
    }),
    master:
      mv.mast && mv.site && mv.turbine
        ? tpl(de.wind.vMaster, { mast: mv.mast.version, site: mv.site.version, turbine: mv.turbine.version })
        : null,
  };
}

export function Assumptions({ y, pc }: { y: YieldData; pc: PowerCurveData | null }) {
  const a = assumptionItems(y, pc);
  return (
    <Panel className={s.assumptions}>
      <dl>
        {a.powerCurve ? (
          <div className={`${s.item} ${s.mobileOnly}`}>
            <dt>{de.wind.kPowerCurve}</dt>
            <dd>{a.powerCurve}</dd>
          </div>
        ) : null}
        <div className={s.item}>
          <dt>{de.wind.kLosses}</dt>
          <dd>
            <span className={s.long}>{a.losses}</span>
            <span className={s.short}>{a.lossesShort}</span>
          </dd>
        </div>
        <div className={s.item}>
          <dt>{de.wind.kUncertainty}</dt>
          <dd>
            <span className={s.long}>{a.uncertainty}</span>
            <span className={s.short}>{a.uncertaintyShort}</span>
          </dd>
        </div>
        <div className={s.item}>
          <dt>{de.wind.kP90}</dt>
          <dd className={s.mono}>
            {a.p90}
            <span className={s.long}>
              <br />
              {a.p90Factor}
            </span>
          </dd>
        </div>
        <div className={s.item}>
          <dt>{de.wind.kFigures}</dt>
          <dd>{a.figures}</dd>
        </div>
        {a.master ? (
          <div className={`${s.item} ${s.desktopOnly}`}>
            <dt>{de.wind.kMaster}</dt>
            <dd>{a.master}</dd>
          </div>
        ) : null}
      </dl>
    </Panel>
  );
}

export function Limits() {
  return (
    <div className={s.limits}>
      <h3 className={s.limitsLabel}>{de.wind.limitsLabel}</h3>
      <ul className={s.limitList}>
        {de.wind.limits.map((l) => (
          <li key={l}>{l}</li>
        ))}
      </ul>
    </div>
  );
}
