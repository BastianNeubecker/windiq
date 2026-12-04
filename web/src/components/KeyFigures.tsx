import { de } from "@/content/de";
import { SITE } from "@/content/site";
import type { StatusData, YieldData } from "@/lib/api/schemas";
import { p90Discount } from "@/lib/domain/derivation";
import type { Role } from "@/lib/domain/roles";
import { fmtDate, fmtDateTime, fmtNumber, fmtPercent, fmtSigned, fmtTime, NBSP, tpl } from "@/lib/format";
import { Field } from "./ui";
import s from "./KeyFigures.module.css";

export function Intro({ role, y }: { role: Role; y: YieldData | null }) {
  const siteId = y?.master_versions.site?.external_id;
  return (
    <div className={s.intro}>
      <p className={s.place}>
        {siteId ? `${siteId} · ` : ""}
        {SITE.siteName}
      </p>
      <h1 className={s.h1}>{de.page.heading}</h1>
      <p className={s.subtitle}>{de.page.subtitle}</p>
      <div className={s.question}>
        <span className={s.questionRole}>{de.roles[role].label}</span>
        <span className={s.questionText}>{de.roles[role].question}</span>
      </div>
      {y ? (
        <p className={s.meta}>
          {tpl(de.header.calculationFull, {
            "calculation-id": y.calculation_id,
            "computed-date": fmtDate(y.computed_at),
            "computed-time": fmtTime(y.computed_at),
          })}
          <br />
          {role === "bank"
            ? de.kpi.bankWindow
            : tpl(de.header.window, {
                start: fmtDateTime(y.window_start).replace(`${NBSP}UTC`, ""),
                end: fmtDateTime(y.window_end),
              })}
        </p>
      ) : null}
    </div>
  );
}

function Stamp({ tone, children }: { tone: "amber" | "rot"; children: string }) {
  return (
    <span className={s.stamp} data-tone={tone} aria-hidden="true">
      {children}
    </span>
  );
}

function hoursLabel(y: YieldData) {
  return fmtNumber(y.hours_in_window);
}

export function KeyFigures({ role, y }: { role: Role; y: YieldData; status: StatusData | null }) {
  return role === "bank" ? <BankFigures y={y} /> : <DefaultFigures y={y} />;
}

function Coverage({ y }: { y: YieldData }) {
  return (
    <div className={s.cell}>
      <Field
        label={de.kpi.coverageLabel}
        value={fmtNumber(y.coverage * 100, 1)}
        unit="%"
        sub={
          <>
            <span className={s.coverageBar} aria-hidden="true">
              <span style={{ width: `${Math.min(100, Math.max(0, y.coverage * 100))}%` }} />
            </span>
            {tpl(de.kpi.coverageSub, { valid: fmtNumber(y.valid_hours), expected: hoursLabel(y) })}
          </>
        }
      />
    </div>
  );
}

function ChangeField({ y, p90 }: { y: YieldData; p90?: boolean }) {
  const delta = p90 ? y.delta_p90_mwh : y.delta_p50_mwh;
  if (delta === null || y.previous_calculation_id === null) {
    return <Field label={de.kpi.changeLabel} value="–" sub={de.kpi.changeInitial} />;
  }
  return (
    <Field
      label={de.kpi.changeLabel}
      value={fmtSigned(delta, 2)}
      unit="MWh"
      sub={
        p90
          ? tpl(de.kpi.changeSubP90, { previous: y.previous_calculation_id })
          : tpl(de.kpi.changeSub, {
              previous: y.previous_calculation_id,
              "delta-p90": y.delta_p90_mwh === null ? "–" : fmtSigned(y.delta_p90_mwh, 2),
            })
      }
    />
  );
}

function LowCoverage({ y, min }: { y: YieldData; min?: number }) {
  if (y.coverage_sufficient) return null;
  return (
    <div className={s.warning} role="status">
      <strong>{tpl(de.kpi.lowCoverageTitle, { min: fmtPercent(min ?? 0.9) })}</strong>{" "}
      {tpl(de.kpi.lowCoverage, { gross: fmtNumber(y.gross_measured_mwh) })}
    </div>
  );
}

function DefaultFigures({ y }: { y: YieldData }) {
  const rated = `${fmtNumber(y.rated_power_kw / 1000, 1)}${NBSP}MW`;
  return (
    <div className={s.sheetWrap}>
      <div className={s.sheet}>
        <div className={s.row1}>
          <div className={`${s.cell} ${s.hero}`}>
            <div className={s.heroHead}>
              <span className={s.label}>
                <span className={s.labelLong}>{de.kpi.p50Label}</span>
                <span className={s.labelShort}>{de.kpi.p50Short}</span>
              </span>
              <Stamp tone="amber">P50</Stamp>
            </div>
            <p className={s.heroValueRow}>
              <span className={s.heroValue} data-testid="p50-value">
                {fmtNumber(y.p50_mwh)}
              </span>
              <span className={s.heroUnit}>MWh/a</span>
            </p>
            <span className={s.heroRule} data-tone="amber" aria-hidden="true" />
            <p className={s.heroSub}>
              <span className={s.labelLong}>{de.kpi.p50Sub}</span>
              <span className={s.labelShort}>{tpl(de.kpi.p50SubMobile, { hours: hoursLabel(y) })}</span>
            </p>
          </div>
          <div className={`${s.cell} ${s.second}`}>
            <div className={s.heroHead}>
              <span className={s.label}>{de.kpi.p90Label}</span>
              <Stamp tone="rot">P90</Stamp>
            </div>
            <p className={s.secondValueRow}>
              <span className={s.secondValue} data-tone-mobile="rot">
                {fmtNumber(y.p90_mwh)}
              </span>
              <span className={s.secondUnit}>MWh/a</span>
            </p>
            <p className={s.secondSub}>{tpl(de.kpi.p90Sub, { u: fmtPercent(y.uncertainty) })}</p>
          </div>
          <div className={`${s.cell} ${s.second}`}>
            <span className={s.label}>{de.kpi.grossLabel}</span>
            <p className={s.secondValueRow}>
              <span className={s.secondValue}>{fmtNumber(y.headline.gross_mwh)}</span>
              <span className={s.secondUnit}>MWh/a</span>
            </p>
            <p className={s.secondSub}>
              {y.gap_policy === "fill"
                ? tpl(de.kpi.grossSubFill, { hours: hoursLabel(y) })
                : y.gap_policy === "extrapolate"
                  ? tpl(de.kpi.grossSub, { hours: hoursLabel(y) })
                  : de.kpi.grossSubMeasured}
            </p>
          </div>
        </div>
        <div className={s.row2}>
          <Coverage y={y} />
          <div className={s.cell}>
            <Field
              label={de.kpi.fullLoadLabel}
              value={fmtNumber(y.headline.full_load_hours)}
              unit="h"
              sub={tpl(de.kpi.fullLoadSub, { rated })}
            />
          </div>
          <div className={`${s.cell} ${s.changeCell}`}>
            <ChangeField y={y} />
          </div>
          <div className={s.cell}>
            <Field
              label={de.kpi.hubWindLabel}
              value={y.mean_wind_speed_hub_ms === null ? "–" : fmtNumber(y.mean_wind_speed_hub_ms, 2)}
              unit="m/s"
              sub={
                y.mean_wind_speed_measured_ms === null
                  ? de.state.missingValue
                  : tpl(de.kpi.hubWindSub, {
                      hub: `${fmtNumber(y.hub_height_m)}${NBSP}m`,
                      measured: `${fmtNumber(y.mean_wind_speed_measured_ms, 2)}${NBSP}m/s`,
                      mast: `${fmtNumber(y.measurement_height_m)}${NBSP}m`,
                    })
              }
            />
          </div>
        </div>
      </div>
      <LowCoverage y={y} />
    </div>
  );
}

function BankFigures({ y }: { y: YieldData }) {
  const h = y.headline;
  const deduction = h.p50_mwh - h.p90_mwh;
  return (
    <div className={s.sheetWrap}>
      <div className={s.sheet}>
        <div className={s.row1Bank}>
          <div className={`${s.cell} ${s.hero}`}>
            <div className={s.heroHead}>
              <span className={s.label}>{de.kpi.p90BankLabel}</span>
              <Stamp tone="rot">P90</Stamp>
            </div>
            <p className={s.heroValueRow}>
              <span className={s.heroValue} data-testid="p90-hero">
                {fmtNumber(y.p90_mwh)}
              </span>
              <span className={s.heroUnit}>MWh/a</span>
            </p>
            <span className={s.heroRule} data-tone="rot" aria-hidden="true" />
            <p className={s.heroSub}>{de.kpi.p90BankSub}</p>
          </div>
          <div className={`${s.cell} ${s.rangeCell}`}>
            <span className={s.label}>{tpl(de.kpi.rangeLabel, { u: fmtPercent(y.uncertainty) })}</span>
            <ExceedanceScale y={y} />
            <p className={s.secondSub}>
              {tpl(de.kpi.rangeNote, {
                delta: fmtNumber(deduction),
                pct: fmtPercent(p90Discount(y), 2),
              })}
            </p>
          </div>
        </div>
        <div className={s.row2}>
          <div className={s.cell}>
            <Field
              label={de.kpi.uncertaintyLabel}
              value={fmtNumber(y.uncertainty * 100, 1)}
              unit="%"
              sub={de.kpi.uncertaintySub}
            />
          </div>
          <Coverage y={y} />
          <div className={s.cell}>
            <Field
              label="P50"
              value={fmtNumber(y.p50_mwh)}
              unit="MWh/a"
              tone="amber"
              sub={de.kpi.p50BankSub}
            />
          </div>
          <div className={`${s.cell} ${s.changeCell}`}>
            <ChangeField y={y} p90 />
          </div>
        </div>
      </div>
      <LowCoverage y={y} />
    </div>
  );
}

/** Horizontal scale P99 … P50 with markers (Bank view). */
export function ExceedanceScale({ y }: { y: YieldData }) {
  const h = y.headline;
  const step = 500;
  const lo = Math.floor((h.p99_mwh - 100) / step) * step;
  const hi = Math.ceil((h.p50_mwh + 100) / step) * step;
  const pos = (v: number) => `${((v - lo) / (hi - lo)) * 100}%`;
  const ticks: number[] = [];
  for (let v = lo; v <= hi; v += step) ticks.push(v);
  const markers = [
    { key: "p99", label: "P99", v: h.p99_mwh, tone: "ink", level: 1 },
    { key: "p90", label: "P90", v: h.p90_mwh, tone: "rot", level: 2 },
    { key: "p75", label: "P75", v: h.p75_mwh, tone: "ink", level: 1 },
    { key: "p50", label: "P50", v: h.p50_mwh, tone: "amber", level: 2 },
  ];
  return (
    <figure
      className={s.scale}
      role="img"
      aria-label={tpl(de.kpi.rangeAria, {
        p99: fmtNumber(h.p99_mwh),
        p90: fmtNumber(h.p90_mwh),
        p75: fmtNumber(h.p75_mwh),
        p50: fmtNumber(h.p50_mwh),
      })}
    >
      <div className={s.scaleTrack}>
        <span className={s.scaleBand} style={{ left: pos(h.p99_mwh), width: `calc(${pos(h.p50_mwh)} - ${pos(h.p99_mwh)})` }} />
        {markers.map((m) => (
          <span key={m.key} className={s.marker} data-tone={m.tone} data-level={m.level} style={{ left: pos(m.v) }}>
            <span className={s.markerLabel}>
              {m.label} {fmtNumber(m.v)}
            </span>
          </span>
        ))}
        <span className={s.scaleAxis} />
        {ticks.map((t) => (
          <span key={t} className={s.tick} style={{ left: pos(t) }}>
            <span>{fmtNumber(t)}</span>
          </span>
        ))}
      </div>
      <span className={s.scaleUnit}>MWh/a</span>
    </figure>
  );
}
