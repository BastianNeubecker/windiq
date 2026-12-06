import type { Tone } from "@/lib/domain/state";
import s from "./StatusPill.module.css";

export function StatusPill({ tone, text, className }: { tone: Tone; text: string; className?: string }) {
  return (
    <p className={`${s.pill} ${s[tone]} ${className ?? ""}`} data-testid="status-pill" data-tone={tone}>
      <span className={s.dot} aria-hidden="true" />
      <span>{text}</span>
    </p>
  );
}
