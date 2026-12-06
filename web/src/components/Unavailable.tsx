import { de } from "@/content/de";
import type { View } from "@/lib/view";
import { PageIntro } from "./ui";

/** Intro of a sub page when there is no result to show (API unreachable or nothing computed yet). */
export function Unavailable({ v, crumb }: { v: View; crumb: string }) {
  const error = v.state.kind === "error";
  return (
    <div data-testid={error ? "page-error" : "page-empty"}>
      <PageIntro
        crumb={crumb}
        h1={error ? de.hero.errorTitle : de.hero.emptyTitle}
        sub={error ? de.hero.errorBody : de.hero.emptyBody}
      />
    </div>
  );
}
