"use client";

import { de } from "@/content/de";
import s from "./error.module.css";

/** Last-resort boundary: an unexpected render error still yields a readable page, never a blank one. */
export default function ErrorPage({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <main className={s.main} data-testid="page-error">
      <p className={s.brand}>{de.header.brand}</p>
      <h1 className={s.title}>{de.hero.errorTitle}</h1>
      <p className={s.body}>{de.hero.errorBody}</p>
      <button type="button" onClick={reset} className={s.button}>
        {de.error.retry}
      </button>
    </main>
  );
}
