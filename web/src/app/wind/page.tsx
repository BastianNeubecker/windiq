import type { Metadata } from "next";
import { PageShell } from "@/components/PageShell";
import { Band, Note, PageIntro, Responsive, SectionError, SectionHeading } from "@/components/ui";
import { Unavailable } from "@/components/Unavailable";
import { FormulaRow } from "@/components/wind/FormulaRow";
import { MastHubDiagram, MastHubDiagramCompact } from "@/components/wind/MastHubDiagram";
import { Assumptions, Limits, PowerCurve } from "@/components/wind/Method";
import { MonthBars, monthlySubtitle } from "@/components/wind/MonthBars";
import { directionText, Sectors } from "@/components/wind/Sectors";
import { de } from "@/content/de";
import { loadCore, loadWind } from "@/lib/api/client";
import { classifyMonths } from "@/lib/domain/monthly";
import { fmtNumber, fmtSpeed, NBSP, tpl } from "@/lib/format";
import { view } from "@/lib/view";
import s from "./wind.module.css";

export const metadata: Metadata = { title: de.wind.title };

export default async function WindPage() {
  const [core, w] = await Promise.all([loadCore(), loadWind()]);
  const v = view(core);
  const { y } = v;
  if (!y) {
    return (
      <PageShell active="wind" v={v}>
        <Unavailable v={v} crumb={de.wind.title} />
      </PageShell>
    );
  }
  const monthly = w.monthly.ok ? w.monthly.data : null;
  const rose = w.windRose.ok ? w.windRose.data : null;
  const pc = w.powerCurve.ok ? w.powerCurve.data : null;
  const dir = rose ? directionText(rose) : null;
  const m = (h: number) => `${fmtNumber(h)}${NBSP}m`;

  return (
    <PageShell active="wind" v={v}>
      <PageIntro
        crumb={de.wind.title}
        h1={
          y.mean_wind_speed_hub_ms != null
            ? tpl(de.wind.h1, { speed: fmtSpeed(y.mean_wind_speed_hub_ms) })
            : de.wind.title
        }
        sub={de.wind.sub}
        muted={v.state.muted}
      />

      <Band labelledBy="mast">
        <SectionHeading
          id="mast"
          title={de.wind.mastHeading}
          sub={tpl(de.wind.mastSub, { mh: m(y.measurement_height_m), hh: m(y.hub_height_m) })}
        />
        {y.mean_wind_speed_measured_ms != null ? (
          <Responsive
            desktop={
              <>
                <MastHubDiagram y={y} />
                <FormulaRow y={y} />
              </>
            }
            mobile={
              <>
                <MastHubDiagramCompact y={y} />
                <Note>{tpl(de.wind.mobileAlphaNote, { alpha: fmtNumber(y.shear_exponent, 1) })}</Note>
              </>
            }
          />
        ) : (
          <SectionError />
        )}
      </Band>

      <Band labelledBy="monatsertrag">
        <SectionHeading
          id="monatsertrag"
          title={de.wind.monthlyHeading}
          sub={monthly ? monthlySubtitle(classifyMonths(monthly.months, monthly.window_start, monthly.window_end)) : undefined}
          subShort={de.wind.monthlySubShort}
        />
        {monthly ? <MonthBars data={monthly} /> : <SectionError />}
      </Band>

      <Band labelledBy="windrichtung">
        <div className={s.direction}>
          <div className={s.dirText}>
            <h2 id="windrichtung" className={s.h2}>
              {de.wind.directionHeading}
            </h2>
            {dir ? (
              <>
                <p className={`${s.lead} ${s.long}`}>{dir.lead}</p>
                <p className={`${s.lead} ${s.short}`}>{dir.leadMobile}</p>
                {dir.body ? <p className={`${s.body} ${s.long}`}>{dir.body}</p> : null}
              </>
            ) : null}
          </div>
          <div className={s.dirTable}>{rose ? <Sectors data={rose} /> : <SectionError />}</div>
        </div>
      </Band>

      <Band labelledBy="methode">
        <SectionHeading id="methode" title={de.wind.methodHeading} sub={de.wind.methodSub} />
        <div className={s.method}>
          {pc ? (
            <div className={s.pc}>
              <PowerCurve pc={pc} />
            </div>
          ) : null}
          <Assumptions y={y} pc={pc} />
        </div>
        <Limits />
      </Band>
    </PageShell>
  );
}
