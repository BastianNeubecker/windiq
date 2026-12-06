import type { Metadata } from "next";
import { CoverageBar } from "@/components/daten/CoverageBar";
import { DayCalendar, MonthGaps } from "@/components/daten/DayCalendar";
import { Rule, ruleSteps, Variants } from "@/components/daten/RuleAndVariants";
import { PageShell } from "@/components/PageShell";
import { Band, Note, PageIntro, Responsive, SectionError, SectionHeading } from "@/components/ui";
import { Unavailable } from "@/components/Unavailable";
import { de } from "@/content/de";
import { loadCore, loadQuality } from "@/lib/api/client";
import { longestOutage } from "@/lib/domain/calendar";
import { thresholds } from "@/lib/domain/state";
import { fmtNumber, fmtPercent, fmtDayRange, monthLabel, tpl } from "@/lib/format";
import { view } from "@/lib/view";
import s from "./daten.module.css";

export const metadata: Metadata = { title: de.daten.title };

export default async function DatenPage() {
  const [core, qR] = await Promise.all([loadCore(), loadQuality()]);
  const v = view(core);
  const { y } = v;
  if (!y) {
    return (
      <PageShell active="daten" v={v}>
        <Unavailable v={v} crumb={de.daten.title} />
      </PageShell>
    );
  }
  const q = qR.ok ? qR.data : null;
  const rest = y.hours_in_window - y.valid_hours;
  const outage = q ? longestOutage(q.days) : null;
  const outageMonth = outage ? monthLabel(outage.from.slice(0, 7)).longName : null;
  const minCoverage = thresholds(v.st).minCoverage;

  return (
    <PageShell active="daten" v={v}>
      <PageIntro
        crumb={de.daten.title}
        h1={tpl(de.daten.h1, { coverage: fmtPercent(y.coverage) })}
        sub={tpl(y.gap_policy === "measured_only" ? de.daten.subMeasured : de.daten.sub, {
          valid: fmtNumber(y.valid_hours),
          hours: fmtNumber(y.hours_in_window),
          rest: fmtNumber(rest),
        })}
        muted={v.state.muted}
      >
        <CoverageBar y={y} />
      </PageIntro>

      <Band labelledBy="luecken">
        <SectionHeading
          id="luecken"
          title={de.daten.gapsHeading}
          sub={
            outage
              ? tpl(de.daten.gapsSubLongest, { range: fmtDayRange(outage.from, outage.to) })
              : de.daten.gapsSub
          }
          subShort={outage ? tpl(de.daten.gapsSubMobileLongest, { month: outageMonth! }) : de.daten.gapsSubMobile}
        />
        {q ? (
          <Responsive
            desktop={<DayCalendar q={q} />}
            mobile={
              <>
                <MonthGaps q={q} />
                <Note>{de.daten.mobileNote}</Note>
              </>
            }
          />
        ) : (
          <SectionError />
        )}
      </Band>

      <Band pad="follow">
        <div className={s.split}>
          <section aria-labelledby="regel" className={s.rule}>
            <h2 id="regel" className={s.h2}>
              {de.daten.ruleHeading}
            </h2>
            <Rule steps={ruleSteps(y, q, minCoverage)} />
          </section>
          <section aria-labelledby="varianten" className={s.variants}>
            <h2 id="varianten" className={s.h2}>
              {de.daten.variantsHeading}
            </h2>
            <Variants y={y} />
          </section>
        </div>
      </Band>
    </PageShell>
  );
}
