"use client";

import { useId, useState } from "react";
import { de } from "@/content/de";
import type { SectorShare } from "@/lib/domain/wind";
import { directionShort } from "@/lib/domain/wind";
import { fmtNumber, fmtPercent, NBSP, tpl } from "@/lib/format";
import s from "./WindRose.module.css";

type Mode = "frequency" | "energy";

const SIZE = 380;
const C = SIZE / 2;
const R = 165;

function wedge(centerDeg: number, widthDeg: number, r: number): string {
  if (r <= 0.5) return "";
  const half = (widthDeg / 2 - 1) * (Math.PI / 180);
  const c = (centerDeg * Math.PI) / 180;
  const p = (a: number) => [C + r * Math.sin(a), C - r * Math.cos(a)] as const;
  const [x1, y1] = p(c - half);
  const [x2, y2] = p(c + half);
  return `M ${C} ${C} L ${x1.toFixed(2)} ${y1.toFixed(2)} A ${r.toFixed(2)} ${r.toFixed(2)} 0 0 1 ${x2.toFixed(2)} ${y2.toFixed(2)} Z`;
}

export function WindRoseChart({
  shares,
  description,
}: {
  shares: SectorShare[];
  description: string;
}) {
  const [mode, setMode] = useState<Mode>("frequency");
  const id = useId();
  const hasEnergy = shares.some((x) => x.energyShare !== null);
  const value = (x: SectorShare, m: Mode) => (m === "frequency" ? x.frequency : (x.energyShare ?? 0));
  const maxShare = Math.max(...shares.map((x) => Math.max(x.frequency, x.energyShare ?? 0)), 0.05);
  const ringStep = 0.05;
  const rings = Math.ceil(maxShare / ringStep);
  const scale = R / (rings * ringStep);
  const other: Mode = mode === "frequency" ? "energy" : "frequency";

  return (
    <div className={s.rose}>
      <div className={s.toggle} role="group" aria-label={de.windRose.modeLabel}>
        {(["frequency", "energy"] as const).map((m) => (
          <button
            key={m}
            type="button"
            aria-pressed={mode === m}
            disabled={m === "energy" && !hasEnergy}
            onClick={() => setMode(m)}
            aria-controls={id}
          >
            {m === "frequency" ? de.windRose.frequency : de.windRose.energy}
          </button>
        ))}
      </div>
      <figure className={s.figure} id={id}>
        <svg viewBox={`0 0 ${SIZE} ${SIZE}`} className={s.svg} role="img" aria-label={`${description} ${de.windRose[mode === "frequency" ? "legendFrequency" : "legendEnergy"]}.`}>
          {Array.from({ length: rings }, (_, i) => (i + 1) * ringStep).map((v, i) => (
            <g key={v}>
              <circle cx={C} cy={C} r={v * scale} className={s.ring} />
              {i % 2 === 1 ? (
                <text x={C + 4} y={C - v * scale - 3} className={s.ringLabel}>
                  {fmtNumber(v * 100)}
                  {NBSP}%
                </text>
              ) : null}
            </g>
          ))}
          <line x1={C} x2={C} y1={C - R - 6} y2={C + R + 6} className={s.axis} />
          <line x1={C - R - 6} x2={C + R + 6} y1={C} y2={C} className={s.axis} />
          {shares.map((x) => (
            <path key={`f${x.index}`} d={wedge(x.centerDeg, x.widthDeg, value(x, mode) * scale)} className={s.petal} />
          ))}
          {hasEnergy
            ? shares.map((x) => (
                <path key={`o${x.index}`} d={wedge(x.centerDeg, x.widthDeg, value(x, other) * scale)} className={s.outline} />
              ))
            : null}
          <text x={C} y={12} className={s.dir} textAnchor="middle">
            N
          </text>
          <text x={SIZE - 4} y={C + 5} className={s.dir} textAnchor="end">
            O
          </text>
          <text x={C} y={SIZE - 2} className={s.dir} textAnchor="middle">
            S
          </text>
          <text x={4} y={C + 5} className={s.dir}>
            W
          </text>
          <title>
            {shares
              .map((x) =>
                `${directionShort(x.centerDeg)} ${fmtNumber(x.centerDeg)}°: ${fmtPercent(x.frequency)} Stunden, ${
                  x.energyShare === null ? "–" : fmtPercent(x.energyShare)
                } Energie`,
              )
              .join("; ")}
          </title>
        </svg>
        <figcaption className={s.legend}>
          <span className={s.legendItem}>
            <span className={s.swFill} aria-hidden="true" />
            {mode === "frequency" ? de.windRose.legendFrequency : de.windRose.legendEnergy}
          </span>
          {hasEnergy ? (
            <span className={s.legendItem}>
              <span className={s.swOutline} aria-hidden="true" />
              {tpl(de.windRose.legendCompare, {
                other: other === "frequency" ? de.windRose.frequency : de.windRose.energy,
              })}
            </span>
          ) : null}
        </figcaption>
      </figure>
    </div>
  );
}
