"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { API_DOCS_URL, de, REPOSITORY_URL, STATUS_PAGE_URL } from "@/content/de";
import type { PageState } from "@/lib/domain/state";
import { IconArrow, IconCheck, IconClose, IconMenu } from "./icons";
import s from "./MobileMenu.module.css";
import { NAV, type NavKey } from "./nav";
import { StatusPill } from "./StatusPill";

export interface MenuInfo {
  /** One short line per page, e.g. "7.662 MWh/a P50"; null when the figure is not available. */
  hints: Record<NavKey, string | null>;
  meta: string | null;
}

/**
 * Navigation sheet for narrow screens. A native modal <dialog> provides the focus trap, Escape to
 * close and the inert background; focus returns to the menu button when it closes.
 */
export function MobileMenu({ active, state, menu }: { active: NavKey; state: PageState; menu: MenuInfo }) {
  const pathname = usePathname();
  // The menu is open for the page it was opened on, so any navigation closes it.
  const [openOn, setOpenOn] = useState<string | null>(null);
  const open = openOn !== null && openOn === pathname;
  const setOpen = (v: boolean) => setOpenOn(v ? pathname : null);
  const dialog = useRef<HTMLDialogElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);

  return (
    <>
      <button
        ref={button}
        type="button"
        className={s.toggle}
        aria-expanded={open}
        aria-controls="mobile-menu"
        aria-label={de.header.menuOpen}
        onClick={() => setOpen(true)}
      >
        <IconMenu />
      </button>
      <dialog
        ref={dialog}
        id="mobile-menu"
        className={s.dialog}
        aria-label={de.header.menuTitle}
        onClose={() => {
          setOpen(false);
          button.current?.focus();
        }}
      >
        <div className={s.top}>
          <div className={s.brand}>
            <span className={s.wordmark}>{de.header.brand}</span>
            <span className={s.caseLabel}>{de.header.caseLabel}</span>
          </div>
          <button type="button" className={s.close} aria-label={de.header.menuClose} onClick={() => setOpen(false)}>
            <IconClose />
          </button>
        </div>
        <div className={s.sheet}>
          <nav aria-label={de.header.navLabel}>
            <ul className={s.list}>
              {NAV.map((n) => {
                const current = n.key === active;
                return (
                  <li key={n.key}>
                    <Link
                      href={n.href}
                      className={s.item}
                      aria-current={current ? "page" : undefined}
                      onClick={() => setOpen(false)}
                    >
                      <span className={s.itemText}>
                        <span className={s.itemTitle}>{n.label}</span>
                        {menu.hints[n.key] ? <span className={s.itemHint}>{menu.hints[n.key]}</span> : null}
                      </span>
                      {current ? <IconCheck className={s.check} size={24} /> : <IconArrow className={s.arrow} size={24} />}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </nav>
          <div className={s.bottom}>
            <StatusPill tone={state.tone} text={state.pill} />
            {menu.meta ? <p className={s.meta}>{menu.meta}</p> : null}
            <ul className={s.links}>
              <li>
                <a href={STATUS_PAGE_URL} target="_blank" rel="noopener noreferrer">
                  {de.footer.statusLink} <span aria-hidden="true">↗</span>
                  <span className="visually-hidden"> {de.common.externalLink}</span>
                </a>
              </li>
              <li>
                <a href={REPOSITORY_URL} target="_blank" rel="noopener noreferrer">
                  {de.footer.githubLink} <span aria-hidden="true">↗</span>
                  <span className="visually-hidden"> {de.common.externalLink}</span>
                </a>
              </li>
              <li>
                <a href={API_DOCS_URL} target="_blank" rel="noopener noreferrer">
                  {de.footer.apiLinkShort} <span aria-hidden="true">↗</span>
                  <span className="visually-hidden"> {de.common.externalLink}</span>
                </a>
              </li>
            </ul>
          </div>
        </div>
      </dialog>
    </>
  );
}
