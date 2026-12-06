import quality from "./fixtures/quality.json";
import runs from "./fixtures/runs.json";
import status from "./fixtures/status.json";
import monthly from "./fixtures/yield_monthly.json";
import powerCurve from "./fixtures/yield_power-curve.json";
import windRose from "./fixtures/yield_wind-rose.json";
import statusPage from "./fixtures/statuspage.json";
import yieldJson from "./fixtures/yield.json";
import {
  monthlySchema,
  powerCurveSchema,
  qualitySchema,
  runsSchema,
  statusPageSchema,
  statusSchema,
  windRoseSchema,
  yieldSchema,
} from "@/lib/api/schemas";

/**
 * Live API responses (calculation 24, 04.12.2026), parsed with the same schemas as the app.
 * yield/monthly carry the method v2 fields (policy fill) from a local recomputation of the same
 * window against the live source;
 */
export const fx = {
  yield: yieldSchema.parse(yieldJson),
  monthly: monthlySchema.parse(monthly),
  windRose: windRoseSchema.parse(windRose),
  powerCurve: powerCurveSchema.parse(powerCurve),
  quality: qualitySchema.parse(quality),
  status: statusSchema.parse(status),
  runs: runsSchema.parse(runs),
  statusPage: statusPageSchema.parse(statusPage),
};
