import { de } from "@/content/de";
import type { QualityData, YieldData } from "@/lib/api/schemas";
import { longestOutage } from "@/lib/domain/calendar";
import { gapRuleComparison, type GapRuleRow } from "@/lib/domain/derivation";
import { fmtDayRange, fmtNumber, fmtPercent, tpl } from "@/lib/format";
import { Note, Responsive } from "../ui";
import s from "./RuleAndVariants.module.css";

export function ruleSteps(y: YieldData, q: QualityData | null, minCoverage: number): string[] {
  const g = y.gap_fill;
  const outage = q ? longestOutage(q.days) : null;
  const rule2 =
    g && outage
      ? tpl(de.daten.rule2Longest, {
          n: fmtNumber(g.month_filled_hours + g.fallback_hours),
          range: fmtDayRange(outage.from, outage.to),
        })
      : tpl(de.daten.rule2, { n: g ? fmtNumber(g.month_filled_hours + g.fallback_hours) : "–" });
  return [
    tpl(de.daten.rule1, { n: g ? fmtNumber(g.interpolated_hours) : "–" }),
    rule2,
    tpl(de.daten.rule3, { threshold: fmtPercent(minCoverage, 0) }),
  ];
}

export function Rule({ steps }: { steps: string[] }) {
  return (
    <ol className={s.rule}>
      {steps.map((t, i) => (
        <li key={i} className={s.step}>
          <span className={s.num} aria-hidden="true">
            {String(i + 1).padStart(2, "0")}
          </span>
          <span className={s.stepText}>{t}</span>
        </li>
      ))}
    </ol>
  );
}

function describe(row: GapRuleRow, rows: GapRuleRow[]): { name: string; desc: string } {
  const used = rows.find((r) => r.used);
  switch (row.key) {
    case "measured_only": {
      const ref = used && used.key !== "measured_only" ? used.grossMwh : null;
      return {
        name: de.daten.measuredName,
        desc: ref ? tpl(de.daten.measuredDesc, { pct: fmtPercent(1 - row.grossMwh / ref, 0) }) : de.daten.measuredName,
      };
    }
    case "extrapolated":
      return { name: de.daten.extrapolatedName, desc: de.daten.extrapolatedDesc };
    case "filled":
      return { name: de.daten.filledName, desc: de.daten.filledDesc };
  }
}

export function Variants({ y }: { y: YieldData }) {
  const rows = gapRuleComparison(y);
  if (rows.length === 0) return <p className={s.missing}>{de.daten.variantsMissing}</p>;
  const named = rows.map((r) => {
    const d = describe(r, rows);
    return { ...r, ...d, label: r.used ? `${d.name} · ${de.daten.used}` : d.name };
  });

  const desktop = (
    <table className={s.table} aria-labelledby="varianten">
      <thead>
        <tr>
          <th scope="col">{de.daten.colVariant}</th>
          <th scope="col" className={s.numCol}>
            {de.daten.colGross}
          </th>
          <th scope="col" className={s.numCol}>
            {de.daten.colP50}
          </th>
        </tr>
      </thead>
      <tbody>
        {named.map((r) => (
          <tr key={r.key} className={r.used ? s.used : undefined}>
            <th scope="row">
              <span className={s.name}>{r.label}</span>
              <span className={s.desc}>{r.desc}</span>
            </th>
            <td className={s.numCol}>{fmtNumber(r.grossMwh)}</td>
            <td className={s.numCol}>{fmtNumber(r.p50Mwh)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );

  const mobile = (
    <ul className={s.cards}>
      {named.map((r) => (
        <li key={r.key} className={r.used ? s.used : undefined}>
          <p className={s.name}>{r.label}</p>
          <p className={s.desc}>{r.desc}</p>
          <p className={s.pair}>
            <span className={s.k}>{de.daten.colGross}</span> <span className={s.v}>{fmtNumber(r.grossMwh)}</span>
            <span className={s.k}>{de.daten.colP50}</span> <span className={s.v}>{fmtNumber(r.p50Mwh)}</span>
          </p>
        </li>
      ))}
    </ul>
  );

  return (
    <>
      <Responsive desktop={desktop} mobile={mobile} />
      <Note>{de.daten.variantsNote}</Note>
    </>
  );
}
