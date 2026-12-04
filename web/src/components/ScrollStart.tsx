"use client";

import { useEffect, useRef, type ReactNode } from "react";

/**
 * Horizontally scrollable region that starts at a given fraction of its content width when the
 * content overflows (on phones the elevation drawing opens at the wind profile, not the mast).
 */
export function ScrollStart({
  start,
  className,
  label,
  children,
}: {
  start: number;
  className?: string;
  label: string;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (el && el.scrollWidth > el.clientWidth) el.scrollLeft = el.scrollWidth * start;
  }, [start]);
  return (
    // A focusable region so keyboard users can scroll it.
    <div ref={ref} className={className} tabIndex={0} role="region" aria-label={label}>
      {children}
    </div>
  );
}
