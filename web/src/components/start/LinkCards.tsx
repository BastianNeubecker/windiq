import Link from "next/link";
import { de } from "@/content/de";
import { fmtAgo, fmtHours, fmtNumber, fmtPercent, fmtSpeed, fmtWhen, NBSP, tpl } from "@/lib/format";
import type { View } from "@/lib/view";
import { IconArrow } from "../icons";
import s from "./LinkCards.module.css";

function Card({ href, eyebrow, statement, foot }: { href: string; eyebrow: string; statement: string; foot: string }) {
  return (
    <li className={s.card}>
      <Link href={href} className={s.link}>
        <span className={s.top}>
          <span className={s.eyebrow}>{eyebrow}</span>
          <span className={s.statement}>{statement}</span>
        </span>
        <span className={s.foot}>
          <span className={s.number}>{foot}</span>
          <IconArrow className={s.arrow} />
        </span>
      </Link>
    </li>
  );
}

export function LinkCards({ v }: { v: View }) {
  const { y, st, state, now } = v;
  if (!y) return null;
  const filled = y.hours_in_window - y.valid_hours;
  const missing = y.hours_in_window - y.hours_present;

  let betrieb: string;
  if (state.kind === "failing" && st?.stale_since) betrieb = tpl(de.details.betriebFailing, { since: fmtWhen(st.stale_since, now) });
  else if (st?.last_run && st.status === "ok")
    betrieb = tpl(de.details.betriebOk, { ago: fmtAgo((now - Date.parse(st.last_run.started_at)) / 1000) });
  else betrieb = state.pill;
  const betriebFoot = st?.last_run
    ? tpl(de.details.betriebFoot, { id: st.last_run.id, runs: fmtNumber(st.runs_24h) })
    : tpl(de.details.betriebFootNoRun, { runs: st ? fmtNumber(st.runs_24h) : "–" });

  return (
    <ul className={s.cards}>
      <Card
        href="/daten"
        eyebrow={de.details.daten}
        statement={tpl(de.details.datenStatement, { coverage: fmtPercent(y.coverage) })}
        foot={tpl(de.details.datenFoot, { filled: fmtHours(filled), missing: fmtHours(missing) })}
      />
      <Card
        href="/wind"
        eyebrow={de.details.wind}
        statement={
          y.mean_wind_speed_hub_ms != null
            ? tpl(de.details.windStatement, { speed: fmtSpeed(y.mean_wind_speed_hub_ms) })
            : de.wind.mastHeading
        }
        foot={tpl(de.details.windFoot, {
          hub: `${fmtNumber(y.hub_height_m)}${NBSP}m`,
          alpha: fmtNumber(y.shear_exponent, 1),
        })}
      />
      <Card href="/betrieb" eyebrow={de.details.betrieb} statement={betrieb} foot={betriebFoot} />
    </ul>
  );
}
