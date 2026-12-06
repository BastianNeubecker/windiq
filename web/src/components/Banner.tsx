import Link from "next/link";
import { de, STATUS_PAGE_URL } from "@/content/de";
import type { Banner as BannerData } from "@/lib/domain/state";
import { IconAlert, IconClock, IconInfo } from "./icons";
import s from "./Banner.module.css";

export function Banner({ banner }: { banner: BannerData }) {
  const Icon = banner.icon === "clock" ? IconClock : banner.icon === "alert" ? IconAlert : IconInfo;
  return (
    <div className={`${s.banner} ${s[banner.tone]}`} role="status" data-testid="state-banner" data-tone={banner.tone}>
      <div className={s.inner}>
        <Icon className={s.icon} />
        <div className={s.text}>
          <p className={s.title}>{banner.title}</p>
          <p className={s.body}>{banner.body}</p>
        </div>
        {banner.link === "status" ? (
          <a className={s.link} href={STATUS_PAGE_URL} target="_blank" rel="noopener noreferrer">
            {de.banner.statusLink} <span aria-hidden="true">↗</span>
            <span className="visually-hidden"> {de.common.externalLink}</span>
          </a>
        ) : (
          <Link className={s.link} href={banner.link === "daten" ? "/daten" : "/betrieb"}>
            {banner.link === "daten" ? de.banner.datenLink : de.banner.betriebLink} <span aria-hidden="true">→</span>
          </Link>
        )}
      </div>
    </div>
  );
}
