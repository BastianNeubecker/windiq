import { afterEach, describe, expect, it, vi } from "vitest";
import { getJson } from "@/lib/api/client";
import { statusSchema, yieldSchema } from "@/lib/api/schemas";
import status from "./fixtures/status.json";

afterEach(() => vi.unstubAllGlobals());

function stubFetch(impl: () => Promise<Response>) {
  vi.stubGlobal("fetch", vi.fn(impl));
  vi.spyOn(console, "error").mockImplementation(() => {});
}

describe("api client", () => {
  it("validates and returns data", async () => {
    stubFetch(async () => Response.json(status));
    const r = await getJson("/api/v1/status", statusSchema);
    expect(r.ok && r.data.status).toBe("ok");
  });

  it("maps 404 to not_found (e.g. /runs on an older backend)", async () => {
    stubFetch(async () => new Response("{}", { status: 404 }));
    expect(await getJson("/api/v1/runs", statusSchema)).toEqual({ ok: false, kind: "not_found", status: 404 });
  });

  it("maps 503 on a result endpoint to no_calculation", async () => {
    stubFetch(async () => new Response("{}", { status: 503 }));
    expect(await getJson("/api/v1/yield", yieldSchema)).toMatchObject({ ok: false, kind: "no_calculation" });
  });

  it("accepts the /status body with 503 (status down is a valid answer)", async () => {
    stubFetch(async () => Response.json({ ...status, status: "down" }, { status: 503 }));
    const r = await getJson("/api/v1/status", statusSchema, { acceptErrorBody: true });
    expect(r.ok && r.data.status).toBe("down");
  });

  it("reports network errors and schema mismatches without throwing", async () => {
    stubFetch(async () => {
      throw new TypeError("fetch failed");
    });
    expect(await getJson("/api/v1/yield", yieldSchema)).toEqual({ ok: false, kind: "unreachable" });
    stubFetch(async () => Response.json({ p50_mwh: "lots" }));
    expect(await getJson("/api/v1/yield", yieldSchema)).toMatchObject({ ok: false, kind: "invalid" });
  });
});
