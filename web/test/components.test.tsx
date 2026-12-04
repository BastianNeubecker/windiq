import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Changelog } from "@/components/Changelog";
import { Derivation } from "@/components/Derivation";
import { Header } from "@/components/Header";
import { KeyFigures } from "@/components/KeyFigures";
import { Monthly } from "@/components/Monthly";
import { Operations } from "@/components/Operations";
import { Quality } from "@/components/Quality";
import { WindSection } from "@/components/WindSection";
import { fx } from "./fixtures";

describe("key figures", () => {
  it("shows P50 as hero in the overview", () => {
    render(<KeyFigures role="uebersicht" y={fx.yield} status={fx.status} />);
    expect(screen.getByTestId("p50-value")).toHaveTextContent("7.607");
    expect(screen.getByText("6.632")).toBeInTheDocument();
    expect(screen.getByText("+2,28")).toBeInTheDocument();
    expect(screen.getByText("98,0")).toBeInTheDocument();
  });

  it("shows P90 as hero and the exceedance range in the bank view, without hiding P50", () => {
    render(<KeyFigures role="bank" y={fx.yield} status={fx.status} />);
    expect(screen.getByTestId("p90-hero")).toHaveTextContent("6.632");
    expect(screen.getByRole("img", { name: /P99 5.838, P90 6.632, P75 7.095, P50 7.607/ })).toBeInTheDocument();
    expect(screen.getByText("7.607")).toBeInTheDocument();
  });
});

describe("header", () => {
  it("marks the active role and links roles without JavaScript", () => {
    render(<Header role="bank" y={fx.yield} status={fx.status} />);
    const nav = screen.getByRole("navigation", { name: "Ansicht wählen" });
    const bank = within(nav).getByRole("link", { name: "Bank" });
    expect(bank).toHaveAttribute("aria-current", "page");
    expect(bank).toHaveAttribute("href", "/?sicht=bank");
    expect(within(nav).getByRole("link", { name: "Übersicht" })).toHaveAttribute("href", "/");
  });

  it("switches the status pill to stale", () => {
    const st = { ...fx.status, stale: true, stale_since: "2026-12-04T12:40:00Z" };
    render(<Header role="uebersicht" y={fx.yield} status={st} />);
    expect(screen.getAllByText("veraltet seit 12:40 UTC").length).toBeGreaterThan(0);
  });

  it("shows an unknown status when /status failed", () => {
    render(<Header role="uebersicht" y={fx.yield} status={null} />);
    expect(screen.getAllByText("Status unbekannt").length).toBeGreaterThan(0);
  });
});

describe("sections", () => {
  it("renders the waterfall with a table equivalent", () => {
    render(<Derivation y={fx.yield} />);
    expect(screen.getByRole("img", { name: /8.344 MWh.*8.513 MWh.*7.607 MWh P50.*6.632 MWh P90/ })).toBeInTheDocument();
    expect(screen.getByText("Rechenschritte als Tabelle")).toBeInTheDocument();
    expect(screen.getByText("AEP netto = AEP brutto · 0,97 · 0,98 · 0,94")).toBeInTheDocument();
  });

  it("excludes partial months from the monthly mean and names the April gap", () => {
    render(<Monthly data={fx.monthly} quality={fx.quality} />);
    expect(screen.getByText("Ø 675 MWh, Mittel Januar bis November")).toBeInTheDocument();
    expect(screen.getByText(/Dezember 2025 und Dezember 2026 sind nur teilweise/)).toBeInTheDocument();
    expect(screen.getByText(/Im April fehlen die Messstunden vom 10.04. bis 12.04.2026/)).toBeInTheDocument();
  });

  it("toggles the wind rose between frequency and energy", () => {
    render(<WindSection data={fx.windRose} pc={fx.powerCurve} />);
    const freq = screen.getByRole("button", { name: "Häufigkeit" });
    const energy = screen.getByRole("button", { name: "Energieanteil" });
    expect(freq).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(energy);
    expect(energy).toHaveAttribute("aria-pressed", "true");
    expect(freq).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByText(/Unterhalb der Nennleistung/)).toHaveTextContent("Ab 14 m/s");
  });

  it("lists data quality findings from the funnel and flags", () => {
    render(<Quality q={fx.quality} />);
    expect(screen.getAllByText("8.760 − 73 − 101 = 8.586 h").length).toBeGreaterThan(0);
    const table = screen.getByRole("table", { name: "Welche Messstunden eingehen" });
    expect(within(table).getByText("Lücke im April")).toBeInTheDocument();
    expect(within(table).getByText("Platzhalter −999")).toBeInTheDocument();
    expect(within(table).getByText("421")).toBeInTheDocument();
    expect(within(table).getByText("1.637 h")).toBeInTheDocument();
  });

  it("selects a calendar day and shows its counts", () => {
    render(<Quality q={fx.quality} />);
    const day = screen.getAllByRole("button", { name: /^11.04.2026: 0 von 24 Stunden gültig/ })[0]!;
    fireEvent.click(day);
    expect(screen.getByText("11.04.2026: 0 von 24 Stunden gültig; 0 verworfen; 24 fehlen")).toBeInTheDocument();
  });

  it("shows the change log from real entries only", () => {
    render(<Changelog history={fx.history} changelog={fx.changelog} />);
    expect(screen.getByText("#24")).toBeInTheDocument();
    expect(screen.getByText("#1")).toBeInTheDocument();
    expect(screen.getByText(/Rechnungen 2 bis 18/)).toBeInTheDocument();
  });

  it("renders operations with and without the runs endpoint", () => {
    const { rerender } = render(<Operations status={fx.status} runs={fx.runs} y={fx.yield} />);
    expect(screen.getByRole("table", { name: /Abrufläufe/ })).toBeInTheDocument();
    rerender(<Operations status={fx.status} runs={null} y={fx.yield} />);
    expect(screen.queryByRole("table", { name: /Abrufläufe/ })).not.toBeInTheDocument();
    expect(screen.getByText("Betriebsstatus ok")).toBeInTheDocument();
    rerender(<Operations status={null} runs={null} y={fx.yield} />);
    expect(screen.getByText(/Der Betriebsstatus konnte nicht geladen werden/)).toBeInTheDocument();
  });
});
