import { describe, expect, it } from "vitest";
import {
  fmtAge,
  fmtDateTime,
  fmtMwh,
  fmtNumber,
  fmtPercent,
  fmtShortDateTime,
  fmtSigned,
  MINUS,
  NBSP,
  tpl,
} from "@/lib/format";

describe("German number formats", () => {
  it("groups thousands with a dot and rounds energies to whole MWh", () => {
    expect(fmtNumber(7605.228975647455)).toBe("7.605");
    expect(fmtNumber(8760)).toBe("8.760");
    expect(fmtNumber(126.44)).toBe("126");
    expect(fmtMwh(7605.4)).toBe(`7.605${NBSP}MWh`);
  });

  it("uses a decimal comma", () => {
    expect(fmtNumber(5.921326719160577, 2)).toBe("5,92");
    expect(fmtPercent(0.9801369863013699)).toBe(`98,0${NBSP}%`);
    expect(fmtPercent(0.1282, 2)).toBe(`12,82${NBSP}%`);
  });

  it("signs changes with + and a typographic minus", () => {
    expect(fmtSigned(1.98, 2)).toBe("+1,98");
    expect(fmtSigned(-0.29, 2)).toBe(`${MINUS}0,29`);
    expect(fmtSigned(-254.6)).toBe(`${MINUS}255`);
    expect(fmtSigned(0.001, 2)).toBe("0,00");
    expect(fmtNumber(-0.001, 2)).toBe("0,00");
  });

  it("formats UTC timestamps", () => {
    expect(fmtDateTime("2026-12-04T12:10:16.73Z")).toBe(`04.12.2026, 12:10${NBSP}UTC`);
    expect(fmtShortDateTime("2026-12-03T13:30:04Z")).toBe("03.12. 13:30");
    // A +02:00 offset is converted to UTC, never shown in local time.
    expect(fmtDateTime("2026-07-19T02:00:00+02:00")).toBe(`19.07.2026, 00:00${NBSP}UTC`);
  });

  it("formats ages", () => {
    expect(fmtAge(635)).toBe(`11${NBSP}min`);
    expect(fmtAge(7200)).toBe(`2${NBSP}h`);
    expect(fmtAge(1800)).toBe(`30${NBSP}min`);
    expect(fmtAge(21600)).toBe(`6${NBSP}h`);
    expect(fmtAge(3 * 86400 + 3600)).toBe(`3${NBSP}d 1${NBSP}h`);
  });

  it("fills templates and keeps unknown placeholders visible", () => {
    expect(tpl("Rechnung {id} von {x}", { id: 23 })).toBe("Rechnung 23 von {x}");
  });
});
