import type { ReactNode } from "react";
import { PageError, StaleBanner } from "@/components/Banners";
import { Changelog, changelogSubtitle } from "@/components/Changelog";
import { Derivation } from "@/components/Derivation";
import { Header } from "@/components/Header";
import { Intro, KeyFigures } from "@/components/KeyFigures";
import { Method } from "@/components/Method";
import { Monthly } from "@/components/Monthly";
import { Operations } from "@/components/Operations";
import { Quality } from "@/components/Quality";
import { Setup } from "@/components/Setup";
import { Section, SectionError, SectionHeader } from "@/components/ui";
import { WindSection } from "@/components/WindSection";
import { de } from "@/content/de";
import { loadDashboard, type Dashboard } from "@/lib/api/client";
import { layoutFor, parseRole, type Role, type SectionId } from "@/lib/domain/roles";
import { fmtNumber, tpl } from "@/lib/format";
import s from "./page.module.css";

type Props = { searchParams: Promise<Record<string, string | string[] | undefined>> };

const data = <T,>(r: { ok: true; data: T } | { ok: false }): T | null => (r.ok ? r.data : null);

export default async function Page({ searchParams }: Props) {
  const role = parseRole((await searchParams).sicht);
  const d = await loadDashboard();
  const y = data(d.yieldR);
  const status = data(d.status);
  const { blocks, methodNumber } = layoutFor(role);
  const stale = Boolean(y?.stale || status?.stale);
  const staleSince = y?.stale_since ?? status?.stale_since ?? null;

  return (
    <>
      <a className={s.skip} href="#ergebnis">
        {de.page.skipLink}
      </a>
      <Header role={role} y={y} status={status} />
      <main className={s.main}>
        {y && stale ? <StaleBanner y={y} staleSince={staleSince} /> : null}
        {!d.yieldR.ok ? <PageError kind={d.yieldR.kind} /> : null}

        <section id="ergebnis" className={s.lead} aria-label={de.kpi.heading} tabIndex={-1}>
          <Intro role={role} y={y} />
          {y ? <KeyFigures role={role} y={y} status={status} /> : null}
        </section>

        {blocks.map((b) =>
          b.kind === "single" ? (
            <SectionBlock key={b.id} id={b.id} number={b.number} role={role} d={d} />
          ) : (
            <div key={b.ids.join()} className={s.pair}>
              <SectionBlock id={b.ids[0]} number={b.numbers[0]} role={role} d={d} />
              <SectionBlock id={b.ids[1]} number={b.numbers[1]} role={role} d={d} />
            </div>
          ),
        )}
      </main>
      <Method number={methodNumber} y={y} pc={data(d.powerCurve)} status={status} />
    </>
  );
}

function Mismatch({ id, main }: { id: number; main: number | undefined }) {
  if (main === undefined || id === main) return null;
  return <p className={s.mismatch}>{tpl(de.state.inconsistent, { other: id, main })}</p>;
}

function SectionBlock({ id, number, role, d }: { id: SectionId; number: string; role: Role; d: Dashboard }) {
  const y = data(d.yieldR);
  const mainId = y?.calculation_id;
  let title: string;
  let titleShort: string | undefined;
  let subtitle: ReactNode = undefined;
  let body: ReactNode;

  switch (id) {
    case "herleitung":
      title = de.derivation.heading;
      subtitle = de.derivation.subtitle;
      body = y ? <Derivation y={y} /> : <SectionError />;
      break;
    case "messaufbau":
      title = de.setup.heading;
      subtitle = de.setup.subtitle;
      body = y ? <Setup y={y} pc={data(d.powerCurve)} /> : <SectionError />;
      break;
    case "monatsertrag": {
      title = de.monthly.heading;
      subtitle = de.monthly.subtitle;
      const m = data(d.monthly);
      body = m ? (
        <>
          <Mismatch id={m.calculation_id} main={mainId} />
          <Monthly data={m} quality={data(d.quality)} />
        </>
      ) : (
        <SectionError />
      );
      break;
    }
    case "windrose": {
      title = de.windRose.heading;
      const w = data(d.windRose);
      body = w ? (
        <>
          <Mismatch id={w.calculation_id} main={mainId} />
          <WindSection data={w} pc={data(d.powerCurve)} />
        </>
      ) : (
        <SectionError />
      );
      break;
    }
    case "datenqualitaet": {
      title = de.quality.heading;
      titleShort = de.quality.headingShort;
      const q = data(d.quality);
      subtitle = q
        ? tpl(de.quality.subtitle, {
            valid: fmtNumber(q.funnel.valid_hours),
            expected: fmtNumber(q.funnel.hours_in_window),
          })
        : undefined;
      body = q ? (
        <>
          <Mismatch id={q.calculation_id} main={mainId} />
          <Quality q={q} />
        </>
      ) : (
        <SectionError />
      );
      break;
    }
    case "aenderungen": {
      title = de.changelog.heading;
      titleShort = de.changelog.headingShort;
      const h = data(d.history);
      const c = data(d.changelog);
      subtitle = changelogSubtitle(h, c) ?? undefined;
      body = h || c ? <Changelog history={h} changelog={c} /> : <SectionError />;
      break;
    }
    case "betrieb":
      title = de.operations.heading;
      titleShort = "Betrieb";
      subtitle = de.operations.subtitle;
      body = <Operations status={data(d.status)} runs={data(d.runs)} y={y} />;
      break;
  }

  return (
    <Section id={id}>
      <SectionHeader id={id} number={number} title={title} titleShort={titleShort} subtitle={subtitle} role={role} />
      {body}
    </Section>
  );
}
