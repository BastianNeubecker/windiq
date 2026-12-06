import type { Core } from "@/lib/api/client";
import { deriveState } from "@/lib/domain/state";

/** The values every page derives from the shared core requests. */
export function view(core: Core) {
  const y = core.yieldR.ok ? core.yieldR.data : null;
  const st = core.status.ok ? core.status.data : null;
  return { y, st, now: core.now, state: deriveState(core.yieldR, core.status, core.now) };
}
export type View = ReturnType<typeof view>;
