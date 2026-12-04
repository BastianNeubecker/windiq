"use client";

import { useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { de } from "@/content/de";
import type { QualityDay } from "@/lib/api/schemas";
import { gradeDay, monthRows, weekColumns } from "@/lib/domain/calendar";
import { fmtNumber, monthLabel, tpl, weekdayShort } from "@/lib/format";
import s from "./QualityCalendar.module.css";

function deDate(iso: string) {
  return `${iso.slice(8, 10)}.${iso.slice(5, 7)}.${iso.slice(0, 4)}`;
}

function dayText(d: QualityDay): string {
  const base = tpl(de.quality.dayLine, {
    date: deDate(d.date),
    valid: fmtNumber(d.valid),
    expected: fmtNumber(d.expected_hours),
    invalid: fmtNumber(d.invalid),
    missing: fmtNumber(d.missing),
  });
  return d.corrected > 0 ? `${base}. ${tpl(de.quality.dayCorrected, { corrected: fmtNumber(d.corrected) })}` : base;
}

const WEEKDAY_LABELS = ["Mo", "", "Mi", "", "Fr", "", "So"];

export function QualityCalendar({
  days,
  initial,
  legend,
}: {
  days: QualityDay[];
  initial: string | null;
  legend?: ReactNode;
}) {
  const [selected, setSelected] = useState<string | null>(initial);
  const [focusDate, setFocusDate] = useState<string>(initial ?? days[days.length - 1]?.date ?? "");
  const root = useRef<HTMLDivElement>(null);
  const index = useMemo(() => new Map(days.map((d, i) => [d.date, i])), [days]);
  const weeks = useMemo(() => weekColumns(days), [days]);
  const months = useMemo(() => monthRows(days), [days]);
  const sel = selected ? days[index.get(selected) ?? -1] : undefined;

  function move(e: KeyboardEvent, from: string) {
    const i = index.get(from);
    if (i === undefined) return;
    const step: Record<string, number> = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: 7, ArrowUp: -7 };
    let next: number | null = null;
    if (e.key in step) next = i + step[e.key]!;
    if (e.key === "Home") next = 0;
    if (e.key === "End") next = days.length - 1;
    if (next === null) return;
    e.preventDefault();
    next = Math.max(0, Math.min(days.length - 1, next));
    const date = days[next]!.date;
    setFocusDate(date);
    setSelected(date);
    // Focus the visible button for that date (only one of the two layouts is displayed).
    requestAnimationFrame(() => {
      const btns = root.current?.querySelectorAll<HTMLButtonElement>(`button[data-date="${date}"]`);
      btns?.forEach((b) => {
        if (b.offsetParent !== null) b.focus();
      });
    });
  }

  const cell = (d: QualityDay) => {
    const g = gradeDay(d);
    return (
      <button
        type="button"
        key={d.date}
        data-date={d.date}
        className={s.cell}
        data-tone={g.tone}
        data-level={g.level}
        data-partial={d.expected_hours < 24 || undefined}
        aria-pressed={selected === d.date}
        aria-label={dayText(d)}
        title={dayText(d)}
        tabIndex={focusDate === d.date ? 0 : -1}
        onClick={() => {
          setSelected(d.date);
          setFocusDate(d.date);
        }}
        onKeyDown={(e) => move(e, d.date)}
      />
    );
  };

  // Month label above the first week that contains the 1st of a month (or the first week).
  const monthHeads = weeks.map((col, i) => {
    const first = col.find((c) => c.day && (c.date.endsWith("-01") || i === 0));
    if (!first) return null;
    const l = monthLabel(first.date.slice(0, 7));
    return i === 0 || l.index === 0 || i === weeks.length - 1 ? `${l.short} ${l.year2}` : l.short;
  });

  return (
    <div ref={root} className={s.wrap}>
      <div className={s.weeks} role="group" aria-label={de.quality.calendarTitle.split("·")[0]!.trim()}>
        <div className={s.monthRow} aria-hidden="true">
          {monthHeads.map((m, i) => (
            <span key={i} className={s.monthHead}>
              {m ?? ""}
            </span>
          ))}
        </div>
        <div className={s.grid}>
          <div className={s.weekdays} aria-hidden="true">
            {WEEKDAY_LABELS.map((w, i) => (
              <span key={i}>{w}</span>
            ))}
          </div>
          {weeks.map((col, i) => (
            <div key={i} className={s.week}>
              {col.map((c) => (c.day ? cell(c.day) : <span key={c.date} className={s.empty} />))}
            </div>
          ))}
        </div>
      </div>

      <div className={s.months} role="group" aria-label={de.quality.calendarTitle.split("·")[0]!.trim()}>
        <div className={s.dayNums} aria-hidden="true">
          {Array.from({ length: 31 }, (_, i) => (
            <span key={i}>{[1, 5, 10, 15, 20, 25, 30].includes(i + 1) ? i + 1 : ""}</span>
          ))}
        </div>
        {months.map((row) => {
          const l = monthLabel(row.month);
          return (
            <div key={row.month} className={s.monthLine}>
              <span className={s.monthName} aria-hidden="true">
                {l.short} {l.year2}
              </span>
              {row.cells.map((d, i) => (d ? cell(d) : <span key={i} className={s.empty} />))}
            </div>
          );
        })}
      </div>

      {legend}

      <div className={s.detail} aria-live="polite">
        {sel ? (
          <>
            <p className={s.detailHead}>
              {tpl(de.quality.dayDetailsTitle, { weekday: weekdayShort(sel.date), date: deDate(sel.date) })}
            </p>
            <p className={s.detailLine}>
              {tpl(de.quality.dayLine, {
                date: deDate(sel.date),
                valid: fmtNumber(sel.valid),
                expected: fmtNumber(sel.expected_hours),
                invalid: fmtNumber(sel.invalid),
                missing: fmtNumber(sel.missing),
              })}
            </p>
            <p className={s.detailSub}>
              {tpl(de.quality.dayCorrected, { corrected: fmtNumber(sel.corrected) })}
              {sel.expected_hours < 24 ? ` · ${de.quality.dayPartial}` : ""}
            </p>
          </>
        ) : (
          <p className={s.detailSub}>{de.quality.dayHint}</p>
        )}
      </div>
    </div>
  );
}
