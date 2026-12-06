import { de, STATUS_PAGE_URL } from "@/content/de";
import type { StatusPageData } from "@/lib/api/schemas";
import { fmtNumber, fmtShortDate, NBSP, tpl } from "@/lib/format";
import { Panel } from "../ui";
import s from "./Betrieb.module.css";

const ORDER = ["API", "Webseite", "Datenabruf", "Datenaktualität"];

export interface Monitor {
  name: string;
  availability: number;
}

/** Monitors of the status page (names without the parenthesised suffix), in a fixed order. */
export function monitors(data: StatusPageData): { items: Monitor[]; since: string | null } {
  const res = data.included.filter((i) => i.type === "status_page_resource");
  const items: Monitor[] = [];
  let since: string | null = null;
  for (const r of res) {
    const a = r.attributes;
    if (!a.public_name || a.availability === undefined) continue;
    items.push({ name: a.public_name.replace(/\s*\(.*\)\s*$/, ""), availability: a.availability });
    const first = a.status_history?.find((h) => h.status !== "not_monitored")?.day ?? null;
    if (first && (!since || first < since)) since = first;
  }
  const rank = (n: string) => (ORDER.indexOf(n) === -1 ? ORDER.length : ORDER.indexOf(n));
  items.sort((x, y) => rank(x.name) - rank(y.name));
  return { items, since };
}

/** "100 %" for full availability, else one decimal: "93,3 %". */
export function fmtAvailability(a: number): string {
  return a >= 0.9995 ? `100${NBSP}%` : `${fmtNumber(a * 100, 1)}${NBSP}%`;
}

export function Availability({ data }: { data: StatusPageData | null }) {
  const m = data ? monitors(data) : null;
  return (
    <Panel className={s.avail}>
      {m && m.items.length > 0 ? (
        <>
          <ul className={s.availList}>
            {m.items.map((i) => (
              <li key={i.name}>
                <p className={s.availTop}>
                  <span>{i.name}</span>
                  <span className={s.mono}>{fmtAvailability(i.availability)}</span>
                </p>
                <span className={s.availTrack} aria-hidden="true">
                  <span
                    className={`${s.availFill} ${i.availability < 0.9995 ? s.availPartial : ""}`}
                    style={{ width: `${i.availability * 100}%` }}
                  />
                </span>
              </li>
            ))}
          </ul>
          {m.since ? (
            <p className={s.availNote}>
              {tpl(de.betrieb.availabilityNote, { since: fmtShortDate(`${m.since}T00:00:00Z`) })}
            </p>
          ) : null}
        </>
      ) : (
        <p className={s.availNote}>{de.betrieb.availabilityUnavailable}</p>
      )}
      <a className={s.button} href={STATUS_PAGE_URL} target="_blank" rel="noopener noreferrer">
        {de.betrieb.statusButton} <span aria-hidden="true">↗</span>
        <span className="visually-hidden"> {de.common.externalLink}</span>
      </a>
    </Panel>
  );
}
