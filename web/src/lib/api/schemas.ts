/**
 * Runtime schemas for the public WindIQ API (backend/src/windiq/api/schemas.py).
 * Energies in MWh, speeds in m/s, fractions 0..1, timestamps ISO 8601 in UTC.
 *
 * Unknown fields are stripped. Fields the frontend can live without are optional or nullable,
 * so an additive backend change never breaks a section.
 */
import { z } from "zod";

const isoDateTime = z.string().refine((s) => !Number.isNaN(Date.parse(s)), "invalid datetime");
const isoDate = z.string().regex(/^\d{4}-\d{2}-\d{2}$/);

const masterVersion = z.object({ external_id: z.string(), version: z.number().int() });

export const calculationMeta = z.object({
  calculation_id: z.number().int(),
  computed_at: isoDateTime,
  cause: z.string(),
  window_start: isoDateTime,
  window_end: isoDateTime,
  gap_policy: z.enum(["fill", "extrapolate", "measured_only"]),
  master_versions: z.record(z.string(), masterVersion),
  stale: z.boolean(),
  stale_since: isoDateTime.nullable(),
});

const lossStep = z.object({
  name: z.string(),
  fraction: z.number(),
  energy_after_mwh: z.number(),
});

const energyFigures = z.object({
  gross_mwh: z.number(),
  loss_chain: z.array(lossStep),
  net_mwh: z.number(),
  p50_mwh: z.number(),
  p75_mwh: z.number(),
  p90_mwh: z.number(),
  p99_mwh: z.number(),
  full_load_hours: z.number(),
  capacity_factor: z.number(),
});

/** Breakdown of the gap policy "fill" (calculation method v2 and later). */
const gapFill = z.object({
  interpolated_hours: z.number().int(),
  interpolated_mwh: z.number(),
  month_filled_hours: z.number().int(),
  month_filled_mwh: z.number(),
  fallback_hours: z.number().int(),
  fallback_mwh: z.number(),
  annual_mean_energy_mwh: z.number().nullable().optional(),
});

export const yieldSchema = calculationMeta.extend({
  p50_mwh: z.number(),
  p90_mwh: z.number(),
  headline: energyFigures,
  measured_only: energyFigures,
  extrapolated: energyFigures,
  /** Absent in snapshots computed before method v2. */
  filled: energyFigures.nullable().optional(),
  gross_measured_mwh: z.number(),
  gross_extrapolated_mwh: z.number(),
  gross_filled_mwh: z.number().nullable().optional(),
  gap_fill: gapFill.nullable().optional(),
  hours_in_window: z.number().int(),
  hours_present: z.number().int(),
  valid_hours: z.number().int(),
  coverage: z.number(),
  coverage_sufficient: z.boolean().default(true),
  warnings: z.array(z.string()).default([]),
  future_rows: z.number().int().default(0),
  mean_wind_speed_measured_ms: z.number().nullable(),
  mean_wind_speed_hub_ms: z.number().nullable(),
  shear_exponent: z.number(),
  measurement_height_m: z.number(),
  hub_height_m: z.number(),
  rated_power_kw: z.number(),
  losses: z.object({ availability: z.number(), electrical: z.number(), wake: z.number() }),
  uncertainty: z.number(),
  delta_p50_mwh: z.number().nullable(),
  delta_p90_mwh: z.number().nullable(),
  previous_calculation_id: z.number().int().nullable(),
});

export const monthlySchema = calculationMeta.extend({
  months: z.array(
    z.object({
      month: z.string().regex(/^\d{4}-\d{2}$/),
      valid_hours: z.number().int(),
      gross_measured_mwh: z.number(),
      filled_hours: z.number().int().nullable().optional(),
      filled_mwh: z.number().nullable().optional(),
    }),
  ),
});

export const windRoseSchema = calculationMeta.extend({
  sectors: z.array(
    z.object({
      index: z.number().int(),
      center_deg: z.number(),
      start_deg: z.number(),
      end_deg: z.number(),
      hours: z.number().int(),
      frequency: z.number(),
      energy_mwh: z.number(),
      mean_wind_speed_hub_ms: z.number().nullable(),
    }),
  ),
});

export const powerCurveSchema = calculationMeta.extend({
  rated_power_kw: z.number(),
  hub_height_m: z.number(),
  cut_in_ms: z.number(),
  cut_out_ms: z.number(),
  curve: z.array(z.object({ wind_speed_ms: z.number(), power_kw: z.number() })),
});

export const qualitySchema = calculationMeta.extend({
  flag_counts: z.record(z.string(), z.number().int()),
  valid_flags: z.array(z.string()),
  funnel: z.object({
    hours_in_window: z.number().int(),
    hours_present: z.number().int(),
    hours_missing: z.number().int(),
    duplicates_resolved: z.number().int(),
    invalid_hours: z.number().int(),
    valid_hours: z.number().int(),
  }),
  days: z.array(
    z.object({
      date: isoDate,
      expected_hours: z.number().int(),
      valid: z.number().int(),
      invalid: z.number().int(),
      missing: z.number().int(),
      corrected: z.number().int(),
    }),
  ),
});

export const historySchema = z.object({
  points: z.array(
    z.object({
      calculation_id: z.number().int(),
      computed_at: isoDateTime,
      p50_mwh: z.number(),
      p90_mwh: z.number(),
      gross_mwh: z.number(),
      net_mwh: z.number(),
      coverage: z.number(),
    }),
  ),
});

export const changelogSchema = z.object({
  entries: z.array(
    z.object({
      calculation_id: z.number().int(),
      computed_at: isoDateTime,
      cause: z.string(),
      causes: z.array(z.string()).default([]),
      details: z.record(z.string(), z.unknown()).default({}),
      p50_mwh: z.number(),
      p90_mwh: z.number(),
      delta_p50_mwh: z.number().nullable(),
      delta_p90_mwh: z.number().nullable(),
      previous_calculation_id: z.number().int().nullable(),
      master_versions: z.record(z.string(), masterVersion).default({}),
    }),
  ),
});

/** One worker run. Shared by /status.last_run and /runs; everything beyond id/start/status is optional. */
export const runSchema = z.object({
  id: z.number().int(),
  started_at: isoDateTime,
  finished_at: isoDateTime.nullable().optional(),
  duration_s: z.number().nullable().optional(),
  status: z.string(),
  trigger: z.string().nullable().optional(),
  sync_mode: z.string().nullable().optional(),
  rows_seen: z.number().int().nullable().optional(),
  rows_new: z.number().int().nullable().optional(),
  rows_revised: z.number().int().nullable().optional(),
  rows_rejected: z.number().int().nullable().optional(),
  http_requests: z.number().int().nullable().optional(),
  http_errors: z.number().int().nullable().optional(),
  retries: z.number().int().nullable().optional(),
  calculation_status: z.string().nullable().optional(),
  error_message: z.string().nullable().optional(),
  calculation_error: z.string().nullable().optional(),
});

export const runsSchema = z.object({
  items: z.array(runSchema),
  summary_24h: z
    .object({
      runs: z.number().int().optional(),
      failed: z.number().int().optional(),
      http_requests: z.number().int().optional(),
      http_errors: z.number().int().optional(),
      retries: z.number().int().optional(),
      new_calculations: z.number().int().optional(),
    })
    .partial()
    .nullable()
    .optional(),
});

export const statusSchema = z.object({
  status: z.enum(["ok", "degraded", "down"]),
  reasons: z.array(z.string()).default([]),
  checked_at: isoDateTime,
  database: z.enum(["ok", "unavailable"]),
  last_run: runSchema.nullable().optional(),
  last_successful_run_at: isoDateTime.nullable().optional(),
  consecutive_failures: z.number().int().default(0),
  newest_measurement_at: isoDateTime.nullable().optional(),
  newest_measurement_age_s: z.number().nullable().optional(),
  runs_24h: z.number().int().default(0),
  failed_runs_24h: z.number().int().default(0),
  http_requests_24h: z.number().int().default(0),
  error_rate_24h: z.number().nullable().optional(),
  retries_24h: z.number().int().default(0),
  calculation_id: z.number().int().nullable().optional(),
  calculation_computed_at: isoDateTime.nullable().optional(),
  calculation_age_s: z.number().nullable().optional(),
  stale: z.boolean().default(false),
  stale_since: isoDateTime.nullable().optional(),
  thresholds: z
    .object({
      measurement_age_degraded_s: z.number(),
      consecutive_failures_degraded: z.number().int(),
      no_success_down_s: z.number(),
      stale_after_s: z.number(),
      min_coverage_for_extrapolation: z.number(),
    })
    .partial()
    .optional(),
  version: z.string().optional(),
});

export type YieldData = z.infer<typeof yieldSchema>;
export type GapFillData = z.infer<typeof gapFill>;
export type MonthlyData = z.infer<typeof monthlySchema>;
export type WindRoseData = z.infer<typeof windRoseSchema>;
export type PowerCurveData = z.infer<typeof powerCurveSchema>;
export type QualityData = z.infer<typeof qualitySchema>;
export type QualityDay = QualityData["days"][number];
export type HistoryData = z.infer<typeof historySchema>;
export type ChangelogData = z.infer<typeof changelogSchema>;
export type ChangelogEntry = ChangelogData["entries"][number];
export type Run = z.infer<typeof runSchema>;
export type RunsData = z.infer<typeof runsSchema>;
export type StatusData = z.infer<typeof statusSchema>;
