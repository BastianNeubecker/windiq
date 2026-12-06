import { de } from "@/content/de";
import type { YieldData } from "@/lib/api/schemas";
import { fmtHours, fmtNumber, tpl } from "@/lib/format";
import s from "./CoverageBar.module.css";

export function coverageParts(y: YieldData) {
  return {
    valid: y.valid_hours,
    invalid: Math.max(0, y.hours_present - y.valid_hours),
    missing: Math.max(0, y.hours_in_window - y.hours_present),
  };
}

export function CoverageBar({ y }: { y: YieldData }) {
  const p = coverageParts(y);
  const total = Math.max(1, p.valid + p.invalid + p.missing);
  const items = [
    { key: "valid", hours: p.valid, label: de.daten.legValid, short: de.daten.legValid },
    { key: "invalid", hours: p.invalid, label: de.daten.legInvalid, short: de.daten.legInvalidShort },
    { key: "missing", hours: p.missing, label: de.daten.legMissing, short: de.daten.legMissing },
  ] as const;
  return (
    <figure className={s.coverage}>
      <figcaption className="visually-hidden">
        {tpl(de.daten.coverageCaption, { hours: fmtNumber(y.hours_in_window) })}
      </figcaption>
      <div className={s.bar} aria-hidden="true">
        {items.map((i) =>
          i.hours > 0 ? (
            <span key={i.key} className={s[i.key]} style={{ flexGrow: i.hours / total, minWidth: 4 }} />
          ) : null,
        )}
      </div>
      <ul className={s.legend}>
        {items.map((i) => (
          <li key={i.key}>
            <span className={`${s.swatch} ${s[i.key]}`} aria-hidden="true" />
            <span className={s.num}>{fmtHours(i.hours)}</span>
            <span className={s.long}>{i.label}</span>
            <span className={s.short}>{i.short}</span>
          </li>
        ))}
      </ul>
    </figure>
  );
}
