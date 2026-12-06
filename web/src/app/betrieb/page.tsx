import type { Metadata } from "next";
import { Availability } from "@/components/betrieb/Availability";
import { Incident } from "@/components/betrieb/Incident";
import { RunsTable } from "@/components/betrieb/RunsTable";
import { StatusStrip } from "@/components/betrieb/StatusStrip";
import s from "@/components/betrieb/Betrieb.module.css";
import { PageShell } from "@/components/PageShell";
import { Band, PageIntro, SectionError } from "@/components/ui";
import { de } from "@/content/de";
import { loadCore, loadRuns, loadStatusPage, RUNS_LIMIT } from "@/lib/api/client";
import { incidentView } from "@/lib/domain/incident";
import { thresholds } from "@/lib/domain/state";
import { view } from "@/lib/view";

export const metadata: Metadata = { title: de.betrieb.title };

export default async function BetriebPage() {
  const [core, runsR, pageR] = await Promise.all([loadCore(), loadRuns(), loadStatusPage()]);
  const v = view(core);
  const runs = runsR.ok ? runsR.data.items : null;
  return (
    <PageShell active="betrieb" v={v}>
      <PageIntro crumb={de.betrieb.title} h1={de.betrieb.h1} sub={de.betrieb.sub} subShort={de.betrieb.subShort}>
        <StatusStrip st={v.st} now={v.now} />
      </PageIntro>

      <Band>
        <div className={s.split}>
          <section aria-labelledby="laeufe" className={s.runsCol}>
            <h2 id="laeufe" className={s.h2}>
              {de.betrieb.runsHeading}
            </h2>
            {runs && runs.length > 0 ? (
              <RunsTable runs={runs} calcId={v.st?.calculation_id ?? v.y?.calculation_id ?? null} />
            ) : (
              <SectionError />
            )}
          </section>
          <section aria-labelledby="verfuegbarkeit" className={s.availCol}>
            <h2 id="verfuegbarkeit" className={s.h2}>
              {de.betrieb.availabilityHeading}
            </h2>
            <Availability data={pageR.ok ? pageR.data : null} />
          </section>
        </div>
      </Band>

      <Band pad="follow" labelledBy="stoerung">
        <h2 id="stoerung" className={s.h2}>
          {de.betrieb.incidentHeading}
        </h2>
        <Incident inc={incidentView(runs, RUNS_LIMIT, v.now, thresholds(v.st).consecutiveFailures)} />
      </Band>
    </PageShell>
  );
}
