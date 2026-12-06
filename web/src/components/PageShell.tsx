import type { ReactNode } from "react";
import { de } from "@/content/de";
import { fmtAgo, fmtNumber, fmtPercent, fmtSpeed, tpl } from "@/lib/format";
import type { View } from "@/lib/view";
import { AutoRefresh } from "./AutoRefresh";
import { Banner } from "./Banner";
import { Footer } from "./Footer";
import { Header } from "./Header";
import type { MenuInfo } from "./MobileMenu";
import type { NavKey } from "./nav";
import s from "./PageShell.module.css";

function menuInfo({ y, st, now }: View): MenuInfo {
  const statusWord = st ? { ok: "OK", degraded: "eingeschränkt", down: "ausgefallen" }[st.status] : null;
  const age = y ? (st?.calculation_age_s ?? (now - Date.parse(y.computed_at)) / 1000) : null;
  return {
    hints: {
      ergebnis: y ? tpl(de.menu.ergebnis, { p50: fmtNumber(y.headline.p50_mwh) }) : null,
      daten: y ? tpl(de.menu.daten, { coverage: fmtPercent(y.coverage) }) : null,
      wind: y?.mean_wind_speed_hub_ms != null ? tpl(de.menu.wind, { speed: fmtSpeed(y.mean_wind_speed_hub_ms) }) : null,
      betrieb: statusWord ? tpl(de.menu.betrieb, { status: statusWord }) : null,
    },
    meta:
      y && age !== null
        ? `${tpl(de.hero.metaCalc, { id: y.calculation_id })} · ${tpl(de.hero.metaUpdated, { ago: fmtAgo(age) })}`
        : null,
  };
}

/** Header, state banner, footer and the minute refresh around every page. */
export function PageShell({ active, v, children }: { active: NavKey; v: View; children: ReactNode }) {
  return (
    <>
      <a className={s.skip} href="#inhalt">
        {de.page.skipLink}
      </a>
      <Header active={active} state={v.state} menu={menuInfo(v)} />
      {v.state.banner ? <Banner banner={v.state.banner} /> : null}
      <main id="inhalt" tabIndex={-1} className={s.main}>
        {children}
      </main>
      <Footer y={v.y} />
      <AutoRefresh />
    </>
  );
}
