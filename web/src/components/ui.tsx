import type { ReactNode } from "react";
import { de } from "@/content/de";
import { SECTION_AUDIENCE, type Role, type SectionId } from "@/lib/domain/roles";
import s from "./ui.module.css";

export function SectionHeader({
  id,
  number,
  title,
  titleShort,
  subtitle,
  role,
}: {
  id: SectionId;
  number: string;
  title: string;
  titleShort?: string;
  subtitle?: ReactNode;
  role: Role;
}) {
  const audience = SECTION_AUDIENCE[id];
  const forCurrent = audience.includes(role);
  return (
    <div className={s.head}>
      <span className={s.num} aria-hidden="true">
        {number}
      </span>
      <div className={s.titleCell}>
        <h2 id={`${id}-titel`} className={s.title}>
          <span className="visually-hidden">{number} </span>
          {titleShort ? (
            <>
              <span className={s.titleLong}>{title}</span>
              <span className={s.titleShort} aria-hidden="true">
                {titleShort}
              </span>
            </>
          ) : (
            title
          )}
        </h2>
        {subtitle ? <span className={s.subtitle}>{subtitle}</span> : null}
      </div>
      <div className={s.forCell} data-current={forCurrent || undefined}>
        <span className={s.forLabel}>{de.common.for}</span>{" "}
        <span className={s.forValue}>{audience.map((r) => de.roles[r].label).join(" · ")}</span>
      </div>
    </div>
  );
}

export function Section({
  id,
  className,
  children,
}: {
  id: SectionId;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section id={id} aria-labelledby={`${id}-titel`} className={`${s.section} ${className ?? ""}`}>
      {children}
    </section>
  );
}

export type SwatchKind =
  | "measured"
  | "gap"
  | "loss"
  | "outline"
  | "ink"
  | "amber"
  | "meanLine"
  | "dashed"
  | "valid"
  | "red1"
  | "red2"
  | "red3"
  | "blue1"
  | "blue2"
  | "blue3"
  | "missing"
  | "outlineAmber";

export function Swatch({ kind, square }: { kind: SwatchKind; square?: boolean }) {
  return <span className={`${s.swatch} ${square ? s.square : ""}`} data-kind={kind} aria-hidden="true" />;
}

export function LegendItem({ kind, children, square }: { kind: SwatchKind; children: ReactNode; square?: boolean }) {
  return (
    <span className={s.legendItem}>
      <Swatch kind={kind} square={square} />
      <span>{children}</span>
    </span>
  );
}

export function SectionError({ children }: { children?: ReactNode }) {
  return (
    <div className={s.error} role="status">
      {children ?? de.state.partialError}
    </div>
  );
}

export function Notice({ children }: { children: ReactNode }) {
  return <p className={s.notice}>{children}</p>;
}

/** Collapsible data table: the text equivalent of a chart. */
export function TableDetails({ summary, children }: { summary: string; children: ReactNode }) {
  return (
    <details className={s.details}>
      <summary>{summary}</summary>
      <div className={s.detailsBody}>{children}</div>
    </details>
  );
}

export function Field({
  label,
  value,
  unit,
  sub,
  tone,
  size = "m",
}: {
  label: ReactNode;
  value: ReactNode;
  unit?: ReactNode;
  sub?: ReactNode;
  tone?: "amber" | "rot";
  size?: "s" | "m";
}) {
  return (
    <div className={s.field} data-size={size}>
      <div className={s.fieldLabel}>{label}</div>
      <div className={s.fieldValueRow}>
        <span className={s.fieldValue} data-tone={tone}>
          {value}
        </span>
        {unit ? <span className={s.fieldUnit}>{unit}</span> : null}
      </div>
      {sub ? <div className={s.fieldSub}>{sub}</div> : null}
    </div>
  );
}

export { s as uiStyles };
