import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Core } from "@/lib/api/client";
import { Banner } from "@/components/Banner";
import { Hero } from "@/components/start/Hero";
import { Waterfall } from "@/components/start/Waterfall";
import { view } from "@/lib/view";
import { fx } from "./fixtures";

const NOW = Date.parse("2026-12-04T13:12:00Z");
const core = (p: Partial<Core> = {}): Core => ({
  yieldR: { ok: true, data: fx.yield },
  status: { ok: true, data: fx.status },
  now: NOW,
  ...p,
});

describe("Hero", () => {
  it("shows the monitored P50 label with the value from the API", () => {
    render(<Hero v={view(core())} />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("P50 · Jahresertrag nach Verlusten");
    expect(screen.getByTestId("p50-value")).toHaveTextContent("7.596");
    expect(screen.queryByTestId("page-error")).toBeNull();
  });

  it("renders an error state without numbers when the API is unreachable", () => {
    render(<Hero v={view(core({ yieldR: { ok: false, kind: "unreachable" }, status: { ok: false, kind: "unreachable" } }))} />);
    expect(screen.getByTestId("page-error")).toHaveTextContent("Rechenstand nicht erreichbar");
    expect(screen.queryByTestId("p50-value")).toBeNull();
    expect(document.body.textContent).not.toContain("P50 · Jahresertrag nach Verlusten");
  });
});

describe("Waterfall", () => {
  it("offers the steps as a data table", () => {
    render(<Waterfall y={fx.yield} />);
    const table = screen.getByRole("table");
    expect(within(table).getAllByRole("row").length).toBeGreaterThan(5);
    expect(table).toHaveTextContent("7.596");
  });
});

describe("Banner", () => {
  it("links failing and stale states to the status page as an external link", () => {
    const v = view(core({ status: { ok: true, data: { ...fx.status, stale: true, stale_since: "2026-12-04T10:05:00Z" } } }));
    render(<Banner banner={v.state.banner!} />);
    const link = screen.getByRole("link");
    expect(link).toHaveAttribute("href", expect.stringMatching(/^https:\/\//));
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
  });
});
