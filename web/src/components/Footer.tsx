import { API_DOCS_URL, de, REPOSITORY_URL, STATUS_PAGE_URL } from "@/content/de";
import type { YieldData } from "@/lib/api/schemas";
import { fmtNumber, fmtPercent, NBSP, tpl } from "@/lib/format";
import s from "./Footer.module.css";

function ext(href: string, label: string) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {label}
      <span aria-hidden="true"> ↗</span>
      <span className="visually-hidden"> {de.common.externalLink}</span>
    </a>
  );
}

export function Footer({ y }: { y: YieldData | null }) {
  const method = y
    ? tpl(de.footer.method, {
        hours: fmtNumber(y.hours_in_window),
        alpha: fmtNumber(y.shear_exponent, 1),
        mh: `${fmtNumber(y.measurement_height_m)}${NBSP}m`,
        hh: `${fmtNumber(y.hub_height_m)}${NBSP}m`,
        u: fmtPercent(y.uncertainty, 0),
      })
    : de.footer.methodFallback;
  const methodShort = y ? tpl(de.footer.methodShort, { u: fmtPercent(y.uncertainty, 0) }) : de.footer.methodFallback;
  return (
    <footer className={s.footer}>
      <div className={s.inner}>
        <div className={s.top}>
          <div className={s.method}>
            <p className={s.wordmark}>{de.footer.brand}</p>
            <p className={`${s.methodNote} ${s.long}`}>{method}</p>
            <p className={`${s.methodNote} ${s.short}`}>{methodShort}</p>
          </div>
          <nav aria-label={de.footer.links} className={s.links}>
            <p className={s.linksLabel} aria-hidden="true">
              {de.footer.links}
            </p>
            <ul>
              <li>{ext(STATUS_PAGE_URL, de.footer.statusLink)}</li>
              <li>{ext(REPOSITORY_URL, de.footer.githubLink)}</li>
              <li className={s.long}>{ext(API_DOCS_URL, de.footer.apiLink)}</li>
              <li className={s.short}>{ext(API_DOCS_URL, de.footer.apiLinkShort)}</li>
            </ul>
          </nav>
        </div>
        <div className={s.bottom}>
          <p className={s.aiNote}>{de.footer.aiNote}</p>
          <p className={s.caseNote}>{de.footer.caseNote}</p>
        </div>
      </div>
    </footer>
  );
}
