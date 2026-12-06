import { PageShell } from "@/components/PageShell";
import { Hero } from "@/components/start/Hero";
import { LinkCards } from "@/components/start/LinkCards";
import { Waterfall } from "@/components/start/Waterfall";
import { Band, SectionHeading } from "@/components/ui";
import { de } from "@/content/de";
import { loadCore } from "@/lib/api/client";
import { view } from "@/lib/view";
import s from "./start.module.css";

export default async function StartPage() {
  const v = view(await loadCore());
  return (
    <PageShell active="ergebnis" v={v}>
      <Hero v={v} />
      {v.y ? (
        <>
          <Band labelledBy="wasserfall" pad="lead">
            <SectionHeading id="wasserfall" title={de.waterfall.heading} sub={de.waterfall.sub} subShort={de.waterfall.subShort} />
            <Waterfall y={v.y} />
          </Band>
          <Band labelledBy="im-detail" pad="tight">
            <h2 id="im-detail" className={s.eyebrow}>
              {de.details.eyebrow}
            </h2>
            <LinkCards v={v} />
          </Band>
        </>
      ) : (
        <div className={s.empty} />
      )}
    </PageShell>
  );
}
