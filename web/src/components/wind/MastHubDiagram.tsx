import { de } from "@/content/de";
import { SITE } from "@/content/site";
import type { YieldData } from "@/lib/api/schemas";
import { profileSpeed } from "@/lib/domain/wind";
import { fmtNumber, fmtSpeed, NBSP, tpl } from "@/lib/format";
import { Panel } from "../ui";
import s from "./MastHubDiagram.module.css";

const m = (h: number) => `${fmtNumber(h)}${NBSP}m`;

interface Layout {
  w: number;
  h: number;
  /** Plot area: x of v = 0, width for the speed axis, y of h = 0, height for the height axis. */
  x0: number;
  vw: number;
  y0: number;
  hh: number;
  left: number; // grid start
  right: number; // grid end
  mastX: number;
  hubX: number;
  full: boolean;
}

const DESKTOP: Layout = { w: 1120, h: 560, x0: 280, vw: 400, y0: 480, hh: 400, left: 72, right: 1088, mastX: 178, hubX: 930, full: true };
const COMPACT: Layout = { w: 318, h: 196, x0: 92, vw: 120, y0: 160, hh: 128, left: 28, right: 318, mastX: 44, hubX: 252, full: false };

/** Geometry of the mast-to-hub drawing; heights to scale, horizontal distance schematic. */
export function profileGeometry(y: YieldData, L: Layout) {
  const vm = y.mean_wind_speed_measured_ms ?? 0;
  const alpha = y.shear_exponent;
  const hm = y.measurement_height_m;
  const hub = y.hub_height_m;
  const r = SITE.rotorDiameterM / 2;
  const tipLow = Math.max(1, hub - r);
  const tipHigh = hub + r;
  const axisTop = Math.max(50, Math.floor(tipHigh / 50) * 50);
  const vAt = (h: number) => profileSpeed(vm, hm, h, alpha);
  const vAxis = Math.max(8, Math.ceil(vAt(tipHigh) / 2) * 2);
  const X = (v: number) => L.x0 + (v / vAxis) * L.vw;
  const Y = (h: number) => L.y0 - (h / axisTop) * L.hh;
  const path = (from: number, to: number) => {
    const pts: string[] = [];
    const n = 40;
    for (let i = 0; i <= n; i++) {
      const hgt = from + ((to - from) * i) / n;
      pts.push(`${i === 0 ? "M" : "L"}${X(vAt(hgt)).toFixed(1)} ${Y(hgt).toFixed(1)}`);
    }
    return pts.join(" ");
  };
  return { vm, alpha, hm, hub, r, tipLow, tipHigh, axisTop, vAxis, X, Y, vAt, path, pxPerM: L.hh / axisTop };
}

function Drawing({ y, L }: { y: YieldData; L: Layout }) {
  const g = profileGeometry(y, L);
  const { X, Y } = g;
  const vh = y.mean_wind_speed_hub_ms ?? g.vAt(g.hub);
  const hTicks = Array.from({ length: g.axisTop / 50 + 1 }, (_, i) => i * 50).filter((h) => L.full || h % 100 === 0);
  const vTicks = Array.from({ length: g.vAxis / 2 + 1 }, (_, i) => i * 2);
  const mastTop = Y(g.hm);
  const mastW = L.full ? 12 : 8;
  const hubY = Y(g.hub);
  const rotorR = g.r * g.pxPerM;
  const blade = rotorR - 4;
  const towerBase = L.y0;

  // Lattice mast: two legs and cross bracing.
  const ml = L.mastX - mastW / 2;
  const mr = L.mastX + mastW / 2;
  const step = L.full ? 20 : 12;
  const lattice: string[] = [`M${ml} ${towerBase}V${mastTop}`, `M${mr} ${towerBase}V${mastTop}`];
  for (let yy = towerBase; yy > mastTop + 1; yy -= step) {
    const ny = Math.max(mastTop, yy - step);
    lattice.push(`M${ml} ${yy}L${mr} ${ny}`, `M${mr} ${yy}L${ml} ${ny}`);
  }
  const guyOut = L.full ? 68 : 26;

  const bladeAt = (deg: number) => {
    const a = (deg * Math.PI) / 180;
    const tx = L.hubX + Math.cos(a) * blade;
    const ty = hubY - Math.sin(a) * blade;
    const px = Math.cos(a + Math.PI / 2) * 2.2;
    const py = -Math.sin(a + Math.PI / 2) * 2.2;
    return `M${L.hubX + px} ${hubY + py}L${tx} ${ty}L${L.hubX - px} ${hubY - py}Z`;
  };

  return (
    <svg viewBox={`0 0 ${L.w} ${L.h}`} className={s.svg} aria-hidden="true" focusable="false">
      {/* grid and axes */}
      {hTicks.map((h) => (
        <g key={h}>
          <line x1={L.left} x2={L.right} y1={Y(h)} y2={Y(h)} className={s.grid} />
          <text x={L.full ? 32 : 0} y={Y(h) + 4} className={s.tick}>
            {h}
          </text>
        </g>
      ))}
      {L.full ? (
        <>
          <text x={32} y={39} className={s.tick}>
            {de.wind.axisH}
          </text>
          <line x1={X(0)} x2={X(0)} y1={Y(g.axisTop)} y2={L.y0} className={s.axis} />
          {vTicks.map((v) => (
            <g key={v}>
              <line x1={X(v)} x2={X(v)} y1={L.y0} y2={L.y0 + 5} className={s.ground} />
              <text x={X(v)} y={L.y0 + 22} className={`${s.tick} ${s.mid}`}>
                {v}
              </text>
            </g>
          ))}
          <text x={X(0)} y={L.y0 + 42} className={s.tick}>
            {de.wind.axisV}
          </text>
        </>
      ) : null}

      {/* mast */}
      <path d={`M${L.mastX} ${mastTop}L${L.mastX - guyOut} ${towerBase}M${L.mastX} ${mastTop}L${L.mastX + guyOut} ${towerBase}M${L.mastX} ${(mastTop + towerBase) / 2}L${L.mastX - guyOut * 0.6} ${towerBase}M${L.mastX} ${(mastTop + towerBase) / 2}L${L.mastX + guyOut * 0.6} ${towerBase}`} className={s.guys} />
      <path d={lattice.join("")} className={s.mast} />
      <path d={`M${mr} ${mastTop}H${mr + (L.full ? 10 : 6)}`} className={s.mast} />
      <circle cx={mr + (L.full ? 14 : 9)} cy={mastTop} r={L.full ? 4 : 3} className={s.sensor} />

      {/* wind profile */}
      <path d={g.path(Math.min(5, g.hm), g.hm)} className={s.profile} />
      <path d={g.path(g.hm, g.tipHigh)} className={`${s.profile} ${s.dashed}`} />
      <line x1={X(vh)} x2={L.hubX} y1={hubY} y2={hubY} className={s.hubRef} />

      {/* turbine */}
      <circle cx={L.hubX} cy={hubY} r={rotorR} className={s.rotor} />
      <path d={`M${L.hubX - 4} ${towerBase}L${L.hubX - 2} ${hubY + 6}H${L.hubX + 2}L${L.hubX + 4} ${towerBase}`} className={s.tower} />
      <path d={`${bladeAt(90)}${bladeAt(210)}${bladeAt(330)}`} className={s.blade} />
      <rect x={L.hubX - (L.full ? 2 : 1)} y={hubY - 5} width={L.full ? 24 : 14} height={L.full ? 10 : 7} rx={2} className={s.nacelle} />
      <circle cx={L.hubX} cy={hubY} r={L.full ? 5 : 3.5} className={s.hub} />

      <line x1={L.left} x2={L.right} y1={L.y0} y2={L.y0} className={s.ground} />

      {/* points */}
      <circle cx={X(g.vm)} cy={mastTop} r={4} className={s.pointMeasured} />
      <circle cx={X(vh)} cy={hubY} r={L.full ? 6 : 4.5} className={s.pointHub} />

      {L.full ? (
        <>
          <text x={X(g.vAt(g.tipHigh)) + 10} y={Y(g.tipHigh) + 4} className={s.tick}>
            {`${m(g.tipHigh)} · ${fmtSpeed(g.vAt(g.tipHigh))}`}
          </text>
          <text x={X(g.vAt(g.tipLow)) - 12} y={Y(g.tipLow) + 4} className={`${s.tick} ${s.end}`}>
            {`${m(g.tipLow)} · ${fmtSpeed(g.vAt(g.tipLow))}`}
          </text>
          <text x={X(g.vm) + 20} y={mastTop + 24} className={s.eyebrow}>
            {tpl(de.wind.measurementLabel, { h: m(g.hm) }).toUpperCase()}
          </text>
          <text x={X(g.vm) + 20} y={mastTop + 50} className={s.value}>
            {fmtSpeed(g.vm)}
          </text>
          <text x={X(g.vm) + 20} y={mastTop + 70} className={s.small}>
            {tpl(de.wind.measurementNote, { n: fmtNumber(y.valid_hours) })}
          </text>
          <text x={X(vh) + 28} y={hubY - 74} className={`${s.eyebrow} ${s.strong}`}>
            {tpl(de.wind.hubLabel, { h: m(g.hub) }).toUpperCase()}
          </text>
          <text x={X(vh) + 28} y={hubY - 48} className={s.value}>
            {fmtSpeed(vh)}
          </text>
          <text x={X(vh) + 28} y={hubY - 28} className={s.small}>
            {tpl(de.wind.hubNote, {
              vm: fmtNumber(g.vm, 2),
              hh: fmtNumber(g.hub),
              mh: fmtNumber(g.hm),
              alpha: fmtNumber(g.alpha, 1),
            })}
          </text>
          <text x={96} y={521} className={s.name}>
            {tpl(de.wind.mastName, { id: y.master_versions.mast?.external_id ?? "" })}
          </text>
          <text x={96} y={538} className={s.tick}>
            {tpl(de.wind.mastSub2, { h: m(g.hm) })}
          </text>
          <text x={L.hubX - 136} y={521} className={s.name}>
            {tpl(de.wind.turbineName, {
              id: y.master_versions.turbine?.external_id ?? "",
              rated: `${fmtNumber(y.rated_power_kw / 1000, 1)}${NBSP}MW`,
            })}
          </text>
          <text x={L.hubX - 136} y={538} className={s.tick}>
            {tpl(de.wind.turbineSub, { d: m(SITE.rotorDiameterM), low: fmtNumber(g.tipLow), high: m(g.tipHigh) })}
          </text>
        </>
      ) : (
        <>
          <text x={X(vh) - 10} y={hubY + 4} className={`${s.cvalue} ${s.end}`}>
            {fmtSpeed(vh)}
          </text>
          <text x={X(g.vm) - 10} y={mastTop + 4} className={`${s.cvalue} ${s.end}`}>
            {fmtSpeed(g.vm)}
          </text>
          <text x={L.mastX - 8} y={L.y0 + 18} className={s.ctick}>
            {`Mast · ${m(g.hm)}`}
          </text>
          <text x={L.right} y={L.y0 + 18} className={`${s.ctick} ${s.end}`}>
            {`Anlage · Nabe ${m(g.hub)}`}
          </text>
        </>
      )}
    </svg>
  );
}

export function diagramCaption(y: YieldData): string {
  const g = profileGeometry(y, DESKTOP);
  return tpl(de.wind.diagramCaption, {
    vm: fmtSpeed(g.vm),
    mh: m(g.hm),
    alpha: fmtNumber(g.alpha, 2),
    vh: fmtSpeed(y.mean_wind_speed_hub_ms ?? g.vAt(g.hub)),
    hh: m(g.hub),
    low: m(g.tipLow),
    high: m(g.tipHigh),
    vlow: fmtSpeed(g.vAt(g.tipLow)),
    vhigh: fmtSpeed(g.vAt(g.tipHigh)),
  });
}

export function MastHubDiagram({ y }: { y: YieldData }) {
  return (
    <Panel as="figure" className={s.panel}>
      <figcaption className="visually-hidden">{diagramCaption(y)}</figcaption>
      <Drawing y={y} L={DESKTOP} />
    </Panel>
  );
}

export function MastHubDiagramCompact({ y }: { y: YieldData }) {
  const g = profileGeometry(y, COMPACT);
  const vh = y.mean_wind_speed_hub_ms ?? g.vAt(g.hub);
  return (
    <>
      <Panel as="figure" className={s.compactPanel}>
        <figcaption className="visually-hidden">{diagramCaption(y)}</figcaption>
        <Drawing y={y} L={COMPACT} />
        <div className={s.formula}>
          <p>{de.wind.mobileFormula}</p>
          <p className={s.formulaValue}>
            {tpl(de.wind.mobileFormulaValue, {
              vm: fmtNumber(g.vm, 2),
              hh: fmtNumber(g.hub),
              mh: fmtNumber(g.hm),
              alpha: fmtNumber(g.alpha, 1),
              vh: fmtSpeed(vh),
            })}
          </p>
        </div>
      </Panel>
    </>
  );
}
