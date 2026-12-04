import { de } from "@/content/de";
import type { YieldData } from "@/lib/api/schemas";
import type { FailureKind } from "@/lib/api/client";
import { fmtDate, fmtTime, tpl } from "@/lib/format";
import s from "./Banners.module.css";

export function StaleBanner({ y, staleSince }: { y: YieldData; staleSince: string | null }) {
  const values = {
    "calculation-id": y.calculation_id,
    "computed-date": fmtDate(y.computed_at),
    "computed-time": fmtTime(y.computed_at),
  };
  return (
    <div className={s.banner} data-tone="amber" role="status" data-testid="stale-banner">
      <ClockIcon />
      <div className={s.text}>
        <p className={s.title}>{de.state.staleTitle}</p>
        <p>
          {staleSince
            ? tpl(de.state.stale, {
                ...values,
                "stale-date": fmtDate(staleSince),
                "stale-time": fmtTime(staleSince),
              })
            : tpl(de.state.staleNoSince, values)}
        </p>
      </div>
      <a className={s.link} href="#betrieb">
        {de.state.statusLink}
      </a>
    </div>
  );
}

export function PageError({ kind }: { kind: FailureKind }) {
  const noCalc = kind === "no_calculation";
  return (
    <div className={s.banner} data-tone="rot" role="alert" data-testid="page-error">
      <div className={s.text}>
        <p className={s.title}>{noCalc ? de.state.noCalculationTitle : de.state.pageErrorTitle}</p>
        <p>{noCalc ? de.state.noCalculation : de.state.pageError}</p>
      </div>
      <a className={s.link} href="">
        {de.state.retry}
      </a>
    </div>
  );
}

function ClockIcon() {
  return (
    <svg className={s.icon} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeWidth="1.8" />
      <path d="M12 7v5l3 2" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}
