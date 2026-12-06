import Link from "next/link";
import { de } from "@/content/de";
import type { PageState } from "@/lib/domain/state";
import s from "./Header.module.css";
import { MobileMenu, type MenuInfo } from "./MobileMenu";
import { NAV, type NavKey } from "./nav";
import { StatusPill } from "./StatusPill";

export function Header({ active, state, menu }: { active: NavKey; state: PageState; menu: MenuInfo }) {
  return (
    <header className={s.header}>
      <div className={s.brand}>
        <Link href="/" className={s.wordmark}>
          {de.header.brand}
        </Link>
        <span className={s.sep} aria-hidden="true" />
        <span className={s.caseLabel}>{de.header.caseLabel}</span>
      </div>
      <div className={s.right}>
        <nav aria-label={de.header.navLabel} className={s.nav}>
          <ul>
            {NAV.map((n) => (
              <li key={n.key}>
                <Link
                  href={n.href}
                  className={s.navItem}
                  aria-current={n.key === active ? "page" : undefined}
                >
                  {n.label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        <StatusPill tone={state.tone} text={state.pill} />
      </div>
      <MobileMenu active={active} state={state} menu={menu} />
    </header>
  );
}
