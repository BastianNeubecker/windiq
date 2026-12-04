"use client";

import { de } from "@/content/de";

/** Last-resort boundary: an unexpected render error still yields a readable page, never a blank one. */
export default function ErrorPage({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <main style={{ maxWidth: 720, margin: "0 auto", padding: "64px 24px" }}>
      <h1 style={{ fontFamily: "var(--font-head-stack)", fontSize: 32, marginBottom: 12 }}>
        {de.state.pageErrorTitle}
      </h1>
      <p style={{ marginBottom: 20 }}>{de.state.pageError}</p>
      <button
        type="button"
        onClick={reset}
        style={{ border: "1.5px solid var(--ink)", background: "var(--sheet)", padding: "8px 14px", cursor: "pointer" }}
      >
        {de.state.retry}
      </button>
    </main>
  );
}
