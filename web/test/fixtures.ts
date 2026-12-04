import changelog from "./fixtures/changelog.json";
import history from "./fixtures/history.json";
import quality from "./fixtures/quality.json";
import runs from "./fixtures/runs.json";
import status from "./fixtures/status.json";
import monthly from "./fixtures/yield_monthly.json";
import powerCurve from "./fixtures/yield_power-curve.json";
import windRose from "./fixtures/yield_wind-rose.json";
import yieldJson from "./fixtures/yield.json";
import {
  changelogSchema,
  historySchema,
  monthlySchema,
  powerCurveSchema,
  qualitySchema,
  runsSchema,
  statusSchema,
  windRoseSchema,
  yieldSchema,
} from "@/lib/api/schemas";

/**
 * Live API responses (calculation 24, 04.12.2026), parsed with the same schemas as the app.
 * yield/monthly carry the method v2 fields (policy fill) from a local recomputation of the same
 * window against the live source; calculation 24 is shown as the method change in the changelog.
 */
export const fx = {
  yield: yieldSchema.parse(yieldJson),
  monthly: monthlySchema.parse(monthly),
  windRose: windRoseSchema.parse(windRose),
  powerCurve: powerCurveSchema.parse(powerCurve),
  quality: qualitySchema.parse(quality),
  history: historySchema.parse(history),
  changelog: changelogSchema.parse(changelog),
  status: statusSchema.parse(status),
  runs: runsSchema.parse(runs),
};
