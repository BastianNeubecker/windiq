import { de } from "@/content/de";
import type { YieldData } from "@/lib/api/schemas";
import { buildWaterfall, type Step } from "@/lib/domain/derivation";
import { fmtNumber, fmtPercent, fmtSigned, MINUS, NBSP, tpl } from "@/lib/format";
import { Panel, Responsive } from "../ui";
import s from "./Waterfall.module.css";

const LOSS_LABEL: Record<string, string> = {
  availability: de.waterfall.availability,
  electrical: de.waterfall.electrical,
  wake: de.waterfall.wake,
};

function label(step: Step, y: YieldData): { name: string; detail: string | null } {
  switch (step.kind) {
    case "measured":
      return { name: de.waterfall.measured, detail: null };
    case "gap":
      return { name: y.gap_policy === "extrapolate" ? de.waterfall.gapExtrapolated : de.waterfall.gap, detail: null };
    case "total":
      return { name: de.waterfall.gross, detail: null };
    case "loss":
      return {
        name: LOSS_LABEL[step.key] ?? step.key,
        detail: `${MINUS}${fmtPercent(step.fraction ?? 0, 0)}`,
      };
    case "net":
      return { name: de.waterfall.p50, detail: null };
    case "uncertainty":
      return { name: de.waterfall.uncertainty, detail: fmtPercent(y.uncertainty, 0) };
    case "p90":
      return { name: de.waterfall.p90, detail: null };
  }
}

const isLevel = (k: Step["kind"]) => k === "measured" || k === "total" || k === "net" || k === "p90";

function shown(step: Step): string {
  return isLevel(step.kind) ? fmtNumber(step.value) : fmtSigned(step.value);
}

const pct = (v: number, top: number) => `${(v / top) * 100}%`;

/** "8.485 × 0,97 × 0,98 × 0,95 = 7.662" */
export function lossChainText(y: YieldData): string {
  const factors = y.headline.loss_chain.map((l) => fmtNumber(1 - l.fraction, 2));
  return `${fmtNumber(y.headline.gross_mwh)} × ${factors.join(" × ")}`;
}

export function Waterfall({ y }: { y: YieldData }) {
  const steps = buildWaterfall(y);
  const max = Math.max(...steps.map((st) => st.high));
  const top = max * 1.12;

  const desktop = (
    <div className={s.desktop} aria-hidden="true">
      <p className={s.axisUnit}>{de.waterfall.unit}</p>
      <div className={s.plot}>
        {steps.map((st) => (
          <div key={st.key} className={s.col}>
            <span
              className={`${s.bar} ${s[st.kind]}`}
              style={{ bottom: pct(st.low, top), height: `max(2px, ${pct(st.high - st.low, top)})` }}
            />
            <span className={`${s.value} ${isLevel(st.kind) ? s.valueStrong : ""}`} style={{ bottom: pct(st.high, top) }}>
              {shown(st)}
            </span>
          </div>
        ))}
      </div>
      <div className={s.labels}>
        {steps.map((st) => {
          const l = label(st, y);
          return (
            <p key={st.key} className={`${s.label} ${isLevel(st.kind) ? s.labelStrong : ""}`}>
              {l.name}
              {l.detail ? (
                <>
                  <br />
                  {l.detail}
                </>
              ) : null}
            </p>
          );
        })}
      </div>
    </div>
  );

  const mobile = (
    <ul className={s.mobile} aria-hidden="true">
      {steps.map((st) => {
        const l = label(st, y);
        const level = isLevel(st.kind);
        return (
          <li key={st.key} className={s.row}>
            <p className={`${s.rowTop} ${level ? s.labelStrong : ""}`}>
              <span>{l.detail ? `${l.name} ${l.detail}` : l.name}</span>
              <span className={s.rowValue}>{shown(st)}</span>
            </p>
            <span className={s.track}>
              {!level ? <span className={s.offset} style={{ width: pct(st.low, max) }} /> : null}
              <span
                className={`${s.hbar} ${s[`h_${st.kind}`]}`}
                style={{ left: pct(st.low, max), width: `max(2px, ${pct(st.high - st.low, max)})` }}
              />
            </span>
          </li>
        );
      })}
    </ul>
  );

  const note = [
    de.waterfall.noteZero,
    tpl(de.waterfall.noteLosses, { chain: lossChainText(y), p50: fmtNumber(y.headline.p50_mwh) }),
    tpl(de.waterfall.noteP90, { u: fmtPercent(y.uncertainty, 0) }),
  ].join(`${NBSP} `);

  return (
    <Panel as="figure" className={s.panel}>
      <Responsive desktop={desktop} mobile={mobile} />
      <figcaption>
        <span className="visually-hidden">{de.waterfall.caption} </span>
        <span className={`${s.note} ${s.noteDesktop}`}>{note}</span>
        <span className={`${s.note} ${s.noteMobile}`}>{de.waterfall.noteMobile}</span>
      </figcaption>
      <div className="visually-hidden">
      <table>
        <caption>{de.waterfall.caption}</caption>
        <thead>
          <tr>
            <th scope="col">{de.waterfall.colStep}</th>
            <th scope="col">{de.waterfall.colChange}</th>
            <th scope="col">{de.waterfall.colLevel}</th>
          </tr>
        </thead>
        <tbody>
          {steps.map((st) => {
            const l = label(st, y);
            return (
              <tr key={st.key}>
                <th scope="row">{l.detail ? `${l.name} ${l.detail}` : l.name}</th>
                <td>{isLevel(st.kind) ? "" : `${fmtSigned(st.value)} MWh/a`}</td>
                <td>{`${fmtNumber(isLevel(st.kind) ? st.value : st.value < 0 ? st.low : st.high)} MWh/a`}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      </div>
    </Panel>
  );
}
