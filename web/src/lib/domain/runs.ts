import type { Run } from "@/lib/api/schemas";

export type RunOutcome = "created" | "unchanged" | "retried" | "failed" | "running" | "calcFailed";

/** Classify a worker run for the operations table. Unknown status strings count as failed. */
export function runOutcome(run: Run): RunOutcome {
  const status = run.status.toLowerCase();
  if (status === "running" || status === "started") return "running";
  // "partial" = synced, some rows rejected; the backend counts it as a success.
  if (status !== "ok" && status !== "partial" && status !== "success" && status !== "succeeded") return "failed";
  if (run.calculation_status === "failed" || run.calculation_error) return "calcFailed";
  if (run.calculation_status === "created") return "created";
  if ((run.retries ?? 0) > 0) return "retried";
  return "unchanged";
}

/** Duration in seconds, from the field or from the timestamps; null while running. */
export function runDuration(run: Run): number | null {
  if (typeof run.duration_s === "number") return run.duration_s;
  if (!run.finished_at) return null;
  const d = (Date.parse(run.finished_at) - Date.parse(run.started_at)) / 1000;
  return Number.isFinite(d) && d >= 0 ? d : null;
}
