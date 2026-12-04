import { de } from "@/content/de";
import { SITE } from "@/content/site";
import type { PowerCurveData, YieldData } from "@/lib/api/schemas";
import { profileSpeed, ratedSpeed } from "@/lib/domain/wind";
import { fmtNumber, NBSP, tpl } from "@/lib/format";
import { ScrollStart } from "./ScrollStart";
import { Field } from "./ui";
import s from "./Setup.module.css";

const W = 1392;
const H = 600;
const GROUND = 548; // y of h = 0
const PX_PER_M = 2.2; // 1 grid line = 10 m = 22 px
const V0_X = 360; // x of v = 0 m/s
const PX_PER_MS = 70;
const V_MAX = 8;
const TURBINE_X = 1110;

const yOf = (h: number) => GROUND - h * PX_PER_M;
const xOf = (v: number) => V0_X + v * PX_PER_MS;
const m = (v: number) => `${fmtNumber(v)}${NBSP}m`;

export function Setup({ y, pc }: { y: YieldData; pc: PowerCurveData | null }) {
  const alpha = y.shear_exponent;
  const hMast = y.measurement_height_m;
  const hHub = y.hub_height_m;
  const rotor = SITE.rotorDiameterM;
  const hBottom = hHub - rotor / 2;
  const hTop = hHub + rotor / 2;
  const vm = y.mean_wind_speed_measured_ms;
  const vh = y.mean_wind_speed_hub_ms;
  const factor = (hHub / hMast) ** alpha;
  const alphaS = fmtNumber(alpha, 2);
  const vRated = pc ? ratedSpeed(pc) : null;

  const description = tpl(de.setup.chartDescription, {
    mast: m(hMast),
    hub: m(hHub),
    alpha: alphaS,
    vm: vm === null ? "–" : fmtNumber(vm, 2),
    vh: vh === null ? "–" : fmtNumber(vh, 2),
  });

  return (
    <div className={s.wrap}>
      <p className={s.intro}>{tpl(de.setup.intro, { mast: m(hMast), hub: m(hHub) })}</p>
      <ScrollStart className={s.scroller} label={de.setup.scrollLabel} start={(V0_X + 3 * PX_PER_MS) / W}>
        <svg className={s.svg} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={description}>
          <title>{description}</title>
          <rect x="0" y="0" width={W} height={H} className={s.paper} />
          {/* height grid every 10 m */}
          {Array.from({ length: Math.floor(220 / 10) + 1 }, (_, i) => i * 10).map((h) => (
            <line key={h} x1={44} x2={W - 16} y1={yOf(h)} y2={yOf(h)} className={h % 50 === 0 ? s.grid50 : s.grid} />
          ))}
          {[0, 50, 100, 150, 200].map((h) => (
            <text key={h} x={36} y={yOf(h) + 4} className={s.tick} textAnchor="end">
              {h}
            </text>
          ))}
          <text x={12} y={yOf(214)} className={s.tick}>
            {de.setup.hAxis}
          </text>

          {/* extrapolation band mast height → blade tip */}
          <rect
            x={V0_X}
            y={yOf(hTop)}
            width={xOf(V_MAX) - V0_X}
            height={(hTop - hMast) * PX_PER_M}
            className={s.band}
          />
          <text x={V0_X + 10} y={yOf(hTop) + 18} className={s.bandLabel}>
            {tpl(de.setup.extrapolation, { from: fmtNumber(hMast), to: fmtNumber(hTop), alpha: alphaS })}
          </text>

          {/* rotor band lines */}
          <line x1={V0_X} x2={TURBINE_X + 150} y1={yOf(hBottom)} y2={yOf(hBottom)} className={s.rotorLine} />
          <line x1={V0_X} x2={TURBINE_X + 150} y1={yOf(hTop)} y2={yOf(hTop)} className={s.rotorLine} />

          <Mast hMast={hMast} />

          {/* v axis */}
          <line x1={V0_X} x2={xOf(V_MAX)} y1={GROUND} y2={GROUND} className={s.axis} />
          {Array.from({ length: V_MAX + 1 }, (_, v) => (
            <g key={v}>
              <line x1={xOf(v)} x2={xOf(v)} y1={GROUND} y2={GROUND + 5} className={s.axis} />
              <text x={xOf(v)} y={GROUND + 20} className={s.tick} textAnchor="middle">
                {v}
              </text>
            </g>
          ))}
          <text x={xOf(V_MAX / 2)} y={GROUND + 38} className={s.tick} textAnchor="middle">
            {de.setup.vAxis}
          </text>

          {vm !== null ? <Profile vm={vm} hMast={hMast} hHub={hHub} hBottom={hBottom} hTop={hTop} alpha={alpha} validHours={y.valid_hours} /> : null}

          {/* schematic break between profile and turbine */}
          <path
            d={`M ${xOf(V_MAX) + 20} ${GROUND} l 8 -8 l 8 16 l 8 -8`}
            className={s.axis}
            fill="none"
          />
          <text x={TURBINE_X - 24} y={GROUND + 20} className={s.note} textAnchor="end">
            {de.setup.drawingNote}
          </text>

          <Turbine hHub={hHub} rotor={rotor} />

          {/* dimension lines */}
          <Dim x={TURBINE_X + 180} h1={hBottom} h2={hTop} label={tpl(de.setup.rotor, { d: m(rotor) })} />
          <Dim x={TURBINE_X + 222} h1={0} h2={hHub} label={tpl(de.setup.hubHeight, { h: m(hHub) })} />
          <Dim x={TURBINE_X + 264} h1={0} h2={hTop} label={tpl(de.setup.totalHeight, { h: m(hTop) })} />

          <text x={TURBINE_X + 270} y={GROUND + 22} className={s.name} textAnchor="end">
            {y.master_versions.turbine?.external_id
              ? `Referenzanlage ${y.master_versions.turbine.external_id} · ${fmtNumber(y.rated_power_kw / 1000, 1)}${NBSP}MW`
              : `Referenzanlage ${fmtNumber(y.rated_power_kw / 1000, 1)}${NBSP}MW`}
          </text>
          {pc ? (
            <text x={TURBINE_X + 270} y={GROUND + 38} className={s.tick} textAnchor="end">
              {tpl(de.setup.turbineCurve, {
                in: fmtNumber(pc.cut_in_ms),
                rated: vRated === null ? "–" : fmtNumber(vRated),
                out: fmtNumber(pc.cut_out_ms),
              })}
            </text>
          ) : null}
          <text x={40} y={GROUND + 22} className={s.name}>
            {y.master_versions.mast?.external_id ? `Messmast ${y.master_versions.mast.external_id}` : SITE.mastName}
          </text>
          <text x={40} y={GROUND + 38} className={s.tick}>
            {SITE.mastCoordinates}
          </text>
        </svg>
      </ScrollStart>
      <p className={s.scrollHint} aria-hidden="true">
        {de.setup.scrollHint}
      </p>

      <div className={s.formulaRow}>
        <div className={s.cell}>
          <Field
            size="s"
            label={de.setup.meanMeasuredLabel}
            value={vm === null ? "–" : fmtNumber(vm, 2)}
            unit="m/s"
            sub={tpl(de.setup.meanMeasuredSub, { h: m(hMast) })}
          />
        </div>
        <div className={s.cell}>
          <Field size="s" label={de.setup.exponentLabel} value={alphaS} sub={de.setup.exponentSub} />
        </div>
        <div className={`${s.cell} ${s.wide}`}>
          <Field
            size="s"
            label={de.setup.conversionLabel}
            value={<span className={s.formula}>{tpl(de.setup.conversionFormula, { hub: fmtNumber(hHub), mast: fmtNumber(hMast) })}</span>}
            sub={tpl(de.setup.conversionSub, { factor: fmtNumber(factor, 3) })}
          />
        </div>
        <div className={s.cell}>
          <Field
            size="s"
            label={de.setup.meanHubLabel}
            value={vh === null ? "–" : fmtNumber(vh, 2)}
            unit="m/s"
            tone="amber"
            sub={m(hHub)}
          />
        </div>
        <p className={s.help}>{de.setup.meanHelp}</p>
      </div>
    </div>
  );
}

function Profile({
  vm,
  hMast,
  hHub,
  hBottom,
  hTop,
  alpha,
  validHours,
}: {
  validHours: number;
  vm: number;
  hMast: number;
  hHub: number;
  hBottom: number;
  hTop: number;
  alpha: number;
}) {
  const pts = (from: number, to: number) => {
    const out: string[] = [];
    for (let h = from; h <= to + 0.01; h += 2) out.push(`${xOf(profileSpeed(vm, hMast, Math.max(h, 0.5), alpha)).toFixed(1)},${yOf(h).toFixed(1)}`);
    return out.join(" ");
  };
  const vHub = profileSpeed(vm, hMast, hHub, alpha);
  const vBottom = profileSpeed(vm, hMast, hBottom, alpha);
  const vTop = profileSpeed(vm, hMast, hTop, alpha);
  return (
    <g>
      <polyline points={pts(1, hMast)} className={s.profile} />
      <polyline points={pts(hMast, hTop)} className={s.profileExtra} />
      {/* measurement */}
      <line x1={44} x2={xOf(vm)} y1={yOf(hMast)} y2={yOf(hMast)} className={s.leader} />
      <circle cx={xOf(vm)} cy={yOf(hMast)} r={5} className={s.dotInk} />
      <g transform={`translate(${xOf(vm) + 18}, ${yOf(hMast) - 4})`}>
        <line x1={0} x2={0} y1={0} y2={72} className={s.calloutInk} />
        <text x={10} y={16} className={s.calloutLabel}>
          {tpl(de.setup.measuredLabel, { h: m(hMast) }).toUpperCase()}
        </text>
        <text x={10} y={44} className={s.calloutValue}>
          {fmtNumber(vm, 2)} m/s
        </text>
        <text x={10} y={64} className={s.calloutSub}>
          {tpl(de.setup.measuredSub, { valid: fmtNumber(validHours) })}
        </text>
      </g>
      {/* hub */}
      <line x1={xOf(vHub)} x2={TURBINE_X} y1={yOf(hHub)} y2={yOf(hHub)} className={s.leaderAmber} />
      <circle cx={xOf(vHub)} cy={yOf(hHub)} r={7} className={s.dotAmber} />
      <g transform={`translate(${xOf(vHub) + 26}, ${yOf(hHub) - 40})`}>
        <rect x={0} y={0} width={240} height={74} className={s.calloutBg} />
        <line x1={0} x2={0} y1={0} y2={74} className={s.calloutAmber} />
        <text x={10} y={16} className={s.calloutLabelAmber}>
          {tpl(de.setup.hubLabel, { h: m(hHub) }).toUpperCase()}
        </text>
        <text x={10} y={44} className={s.calloutValue}>
          {fmtNumber(vHub, 2)} m/s
        </text>
        <text x={10} y={64} className={s.calloutSub}>
          = {fmtNumber(vm, 2)} · ({fmtNumber(hHub)} / {fmtNumber(hMast)})^{fmtNumber(alpha, 2)}
        </text>
      </g>
      <text x={xOf(vBottom) - 10} y={yOf(hBottom) - 6} className={s.tick} textAnchor="end">
        {fmtNumber(hBottom)} m · {fmtNumber(vBottom, 2)} m/s
      </text>
      <text x={xOf(vTop) + 10} y={yOf(hTop) - 6} className={s.tickAmber}>
        {fmtNumber(hTop)} m · {fmtNumber(vTop, 2)} m/s
      </text>
    </g>
  );
}

function Mast({ hMast }: { hMast: number }) {
  const x = 120;
  const top = yOf(hMast);
  const halfBase = 16;
  const halfTop = 3;
  const left = (h: number) => x - halfBase + ((halfBase - halfTop) * h) / hMast;
  const right = (h: number) => x + halfBase - ((halfBase - halfTop) * h) / hMast;
  const lattice: string[] = [];
  for (let h = 0; h < hMast; h += 10) {
    lattice.push(`M ${left(h)} ${yOf(h)} L ${right(h + 10)} ${yOf(h + 10)} M ${right(h)} ${yOf(h)} L ${left(h + 10)} ${yOf(h + 10)}`);
  }
  return (
    <g>
      <path d={`M ${left(0)} ${GROUND} L ${left(hMast)} ${top} M ${right(0)} ${GROUND} L ${right(hMast)} ${top}`} className={s.mast} />
      <path d={lattice.join(" ")} className={s.lattice} />
      <line x1={x} x2={x + 26} y1={top} y2={top} className={s.mast} />
      <line x1={x + 26} x2={x + 26} y1={top} y2={top - 12} className={s.mast} />
      <circle cx={x + 26} cy={top - 16} r={4} className={s.anemometer} />
      <line x1={x - 36} x2={x - 36} y1={GROUND} y2={top} className={s.dim} />
      <text x={x - 42} y={(GROUND + top) / 2} className={s.dimText} transform={`rotate(-90 ${x - 42} ${(GROUND + top) / 2})`} textAnchor="middle">
        {tpl(de.setup.mastHeight, { h: m(hMast) })}
      </text>
    </g>
  );
}

function Turbine({ hHub, rotor }: { hHub: number; rotor: number }) {
  const cy = yOf(hHub);
  const r = (rotor / 2) * PX_PER_M;
  const blade = (angle: number) => {
    const a = (angle * Math.PI) / 180;
    const tipX = TURBINE_X + r * Math.cos(a);
    const tipY = cy - r * Math.sin(a);
    const nx = -Math.sin(a) * 5;
    const ny = -Math.cos(a) * 5;
    return `M ${TURBINE_X + nx} ${cy + ny} L ${tipX} ${tipY} L ${TURBINE_X - nx} ${cy - ny} Z`;
  };
  return (
    <g>
      <circle cx={TURBINE_X} cy={cy} r={r} className={s.rotorCircle} />
      <path d={`M ${TURBINE_X - 7} ${GROUND} L ${TURBINE_X - 3} ${cy} L ${TURBINE_X + 3} ${cy} L ${TURBINE_X + 7} ${GROUND} Z`} className={s.tower} />
      <path d={`${blade(90)} ${blade(210)} ${blade(330)}`} className={s.blade} />
      <rect x={TURBINE_X - 4} y={cy - 7} width={30} height={14} className={s.nacelle} />
      <circle cx={TURBINE_X} cy={cy} r={6} className={s.dotAmber} />
    </g>
  );
}

function Dim({ x, h1, h2, label }: { x: number; h1: number; h2: number; label: string }) {
  const y1 = yOf(h1);
  const y2 = yOf(h2);
  const mid = (y1 + y2) / 2;
  return (
    <g>
      <line x1={x} x2={x} y1={y1} y2={y2} className={s.dim} />
      <line x1={x - 5} x2={x + 5} y1={y1} y2={y1} className={s.dim} />
      <line x1={x - 5} x2={x + 5} y1={y2} y2={y2} className={s.dim} />
      <text x={x + 14} y={mid} className={s.dimText} transform={`rotate(-90 ${x + 14} ${mid})`} textAnchor="middle">
        {label}
      </text>
    </g>
  );
}
