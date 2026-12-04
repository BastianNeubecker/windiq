import { de, REPOSITORY_URL, STATUS_PAGE_URL } from "@/content/de";
import type { PowerCurveData, StatusData, YieldData } from "@/lib/api/schemas";
import { ratedSpeed } from "@/lib/domain/wind";
import { fmtNumber, fmtPercent, NBSP, tpl } from "@/lib/format";
import s from "./Method.module.css";

export function Method({
  number,
  y,
  pc,
  status,
}: {
  number: string;
  y: YieldData | null;
  pc: PowerCurveData | null;
  status: StatusData | null;
}) {
  const m = (v: number) => `${fmtNumber(v)}${NBSP}m`;
  const minCov = status?.thresholds?.min_coverage_for_extrapolation ?? 0.9;
  const vr = pc ? ratedSpeed(pc) : null;
  return (
    <footer className={s.footer} id="methodik" aria-labelledby="methodik-titel">
      <div className={s.inner}>
        <h2 id="methodik-titel" className={s.head}>
          <span className={s.num}>{number}</span>
          {de.method.heading}
        </h2>
        <div className={s.cols}>
          <div>
            <h3>{de.method.gapsLabel}</h3>
            {y?.gap_policy === "measured_only" ? (
              <p>{de.method.gapsMeasured}</p>
            ) : y?.gap_policy === "extrapolate" ? (
              <>
                <p>{de.method.gaps}</p>
                <p>{de.method.gapsAssumption}</p>
              </>
            ) : (
              <>
                <p>{de.method.gapsFill}</p>
                <p>{de.method.gapsFillFallback}</p>
                <p>{de.method.gapsFillReason}</p>
              </>
            )}
            <p>{tpl(de.method.gapsMinimum, { min: fmtPercent(minCov) })}</p>
          </div>
          <div>
            <h3>{de.method.limitsLabel}</h3>
            <p>{de.method.limits}</p>
            <p>{de.method.normalization}</p>
          </div>
          <div>
            <h3>{de.method.assumptionsLabel}</h3>
            {y ? (
              <>
                <p>
                  {tpl(de.method.heights, {
                    mast: m(y.measurement_height_m),
                    hub: m(y.hub_height_m),
                    alpha: fmtNumber(y.shear_exponent, 2),
                  })}
                </p>
                {pc ? (
                  <p>
                    {tpl(de.method.curve, {
                      rated: `${fmtNumber(pc.rated_power_kw / 1000, 1)}${NBSP}MW`,
                      in: fmtNumber(pc.cut_in_ms),
                      ratedSpeed: vr === null ? "–" : fmtNumber(vr),
                      out: fmtNumber(pc.cut_out_ms),
                    })}
                  </p>
                ) : null}
                <p>
                  {tpl(de.method.losses, {
                    a: fmtPercent(y.losses.availability, 0),
                    e: fmtPercent(y.losses.electrical, 0),
                    w: fmtPercent(y.losses.wake, 0),
                  })}
                </p>
              </>
            ) : (
              <p>{de.state.missingValue}</p>
            )}
          </div>
          <div>
            <h3>{de.method.uncertaintyLabel}</h3>
            <p>{tpl(de.method.uncertainty, { u: y ? fmtPercent(y.uncertainty) : "–" })}</p>
            <p>{de.method.uncertaintyLimit}</p>
          </div>
        </div>
        <div className={s.scope}>
          <p>{de.method.scope}</p>
          <p>{de.method.ai}</p>
        </div>
        <div className={s.bottom}>
          <p className={s.meta}>
            {de.footer.author} · {de.footer.context} · {de.common.timezone}
          </p>
          <nav aria-label="Fußzeile" className={s.links}>
            <a href="#methodik">{de.footer.methodLink}</a>
            <a href={STATUS_PAGE_URL} rel="noopener noreferrer" target="_blank">
              {de.footer.statusLink}
              <span className="visually-hidden"> {de.common.externalLink}</span>
            </a>
            <a href={REPOSITORY_URL} rel="noopener noreferrer" target="_blank">
              {de.footer.repositoryLink}
              <span className="visually-hidden"> {de.common.externalLink}</span>
            </a>
          </nav>
        </div>
      </div>
    </footer>
  );
}
