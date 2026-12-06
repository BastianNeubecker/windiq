import Link from "next/link";
import type { ReactNode } from "react";
import { de } from "@/content/de";
import s from "./ui.module.css";

const PAD = { default: "", lead: s.padLead, tight: s.padTight, follow: s.padFollow };

/** Full-width band with the centred content column. `tone="bg"` is the grey page background. */
export function Band({
  tone = "bg",
  children,
  className,
  labelledBy,
  id,
  pad = "default",
}: {
  pad?: "default" | "lead" | "tight" | "follow";
  tone?: "bg" | "white";
  children: ReactNode;
  className?: string;
  labelledBy?: string;
  id?: string;
}) {
  return (
    <section
      id={id}
      aria-labelledby={labelledBy}
      className={`${s.band} ${PAD[pad]} ${tone === "white" ? s.white : s.grey} ${className ?? ""}`}
    >
      <div className={s.inner}>{children}</div>
    </section>
  );
}

export function SectionHeading({ id, title, sub, subShort }: { id: string; title: string; sub?: ReactNode; subShort?: ReactNode }) {
  return (
    <div className={s.heading}>
      <h2 id={id} className={s.h2}>
        {title}
      </h2>
      {sub ? (
        subShort ? (
          <>
            <p className={`${s.sub} ${s.desktopOnly}`}>{sub}</p>
            <p className={`${s.sub} ${s.mobileOnly}`}>{subShort}</p>
          </>
        ) : (
          <p className={s.sub}>{sub}</p>
        )
      ) : null}
    </div>
  );
}

/** Intro of a sub page: breadcrumb, H1 statement, lead, and optional content below. */
export function PageIntro({
  crumb,
  h1,
  sub,
  subShort,
  children,
  muted,
}: {
  crumb: string;
  h1: ReactNode;
  sub?: ReactNode;
  subShort?: ReactNode;
  children?: ReactNode;
  muted?: boolean;
}) {
  return (
    <div className={`${s.intro} ${muted ? s.muted : ""}`}>
      <div className={s.introInner}>
      <div className={s.introHead}>
        <nav aria-label="Brotkrumen" className={s.crumb}>
          <Link href="/">← {de.crumb.back}</Link>
          <span aria-hidden="true" className={s.crumbSep}>
            /
          </span>
          <span aria-current="page">{crumb}</span>
        </nav>
        <h1 className={s.h1}>{h1}</h1>
        {sub ? (
          subShort ? (
            <>
              <p className={`${s.lead} ${s.desktopOnly}`}>{sub}</p>
              <p className={`${s.lead} ${s.mobileOnly}`}>{subShort}</p>
            </>
          ) : (
            <p className={s.lead}>{sub}</p>
          )
        ) : null}
      </div>
      {children}
      </div>
    </div>
  );
}

export function Panel({ children, className, as = "div" }: { children: ReactNode; className?: string; as?: "div" | "figure" }) {
  const Tag = as;
  return <Tag className={`${s.panel} ${className ?? ""}`}>{children}</Tag>;
}

export function Note({ children, className }: { children: ReactNode; className?: string }) {
  return <p className={`${s.note} ${className ?? ""}`}>{children}</p>;
}

export function SectionError() {
  return (
    <p className={s.error} role="status">
      {de.common.sectionError}
    </p>
  );
}

export function ExternalLink({ href, children, className }: { href: string; children: ReactNode; className?: string }) {
  return (
    <a href={href} className={className} target="_blank" rel="noopener noreferrer">
      {children}
      <span aria-hidden="true"> ↗</span>
      <span className="visually-hidden"> {de.common.externalLink}</span>
    </a>
  );
}

/** Two renderings of the same content, switched by viewport width in CSS. */
export function Responsive({ desktop, mobile }: { desktop: ReactNode; mobile: ReactNode }) {
  return (
    <>
      <div className={s.desktopOnly}>{desktop}</div>
      <div className={s.mobileOnly}>{mobile}</div>
    </>
  );
}

export const ui = s;
