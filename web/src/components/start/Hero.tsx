import { de } from "@/content/de";
import type { YieldData } from "@/lib/api/schemas";
import { thresholds } from "@/lib/domain/state";
import { fmtAgo, fmtNumber, fmtPercent, fmtWhen, tpl } from "@/lib/format";
import type { View } from "@/lib/view";
import { StatusPill } from "../StatusPill";
import s from "./Hero.module.css";

function metaParts(v: View, y: YieldData): string[] {
  const { st, now, state } = v;
  const calc = tpl(de.hero.metaCalc, { id: y.calculation_id });
  const age = st?.calculation_age_s ?? (now - Date.parse(y.computed_at)) / 1000;
  const updated = tpl(de.hero.metaUpdated, { ago: fmtAgo(age) });
  const stand = tpl(de.hero.metaStand, { time: fmtWhen(y.computed_at, now) });
  switch (state.kind) {
    case "lowCoverage":
      return [
        tpl(de.hero.metaCoverage, {
          coverage: fmtPercent(y.coverage),
          valid: fmtNumber(y.valid_hours),
          hours: fmtNumber(y.hours_in_window),
        }),
        calc,
        updated,
      ];
    case "measurementOld":
      return [
        calc,
        stand,
        st?.newest_measurement_at && st.newest_measurement_age_s != null
          ? tpl(de.hero.metaMeasurement, {
              time: fmtWhen(st.newest_measurement_at, now),
              ago: fmtAgo(st.newest_measurement_age_s),
            })
          : de.hero.metaStale,
      ];
    case "stale":
    case "failing":
      return [calc, stand, de.hero.metaStale];
    default:
      return [tpl(de.hero.metaRolling, { hours: fmtNumber(y.hours_in_window) }), calc, updated];
  }
}

function Figure({ label, value, note, noteShort }: { label: string; value: number; note: string; noteShort: string }) {
  return (
    <div className={s.figure}>
      <p className={s.figLabel}>{label}</p>
      <p className={s.figValueRow}>
        <span className={s.figValue}>{fmtNumber(value)}</span>
        <span className={s.figUnit}>{de.hero.unit}</span>
      </p>
      <p className={`${s.figNote} ${s.long}`}>{note}</p>
      <p className={`${s.figNote} ${s.short}`}>{noteShort}</p>
    </div>
  );
}

export function Hero({ v }: { v: View }) {
  const { y, state } = v;
  const toneClass = s[`tone_${state.tone}`];

  if (!y) {
    const error = state.kind === "error";
    return (
      <section className={s.hero} aria-labelledby="hero-title" data-testid={error ? "page-error" : "page-empty"}>
        <div className={s.inner}>
          <StatusPill tone={state.tone} text={state.pill} className={s.mobilePill} />
          <div className={s.row}>
            <div className={s.p50}>
              <p className={s.eyebrow}>P50</p>
              <div className={s.valueRow} aria-hidden="true">
                <span className={s.skelValue} />
                <span className={`${s.unit} ${s.unitGhost}`} data-unit={de.hero.unit} />
              </div>
              <h1 id="hero-title" className={s.stateTitle}>
                {error ? de.hero.errorTitle : de.hero.emptyTitle}
              </h1>
              <p className={s.sentence}>{error ? de.hero.errorBody : de.hero.emptyBody}</p>
            </div>
            <div className={s.secondary} aria-hidden="true">
              <div className={s.figure}>
                <p className={s.figLabel}>{de.hero.p90}</p>
                <span className={s.skelSmall} />
                <span className={s.skelLine} />
              </div>
              <div className={s.figure}>
                <p className={s.figLabel}>{de.hero.gross}</p>
                <span className={s.skelSmall} />
                <span className={s.skelLine} />
              </div>
            </div>
          </div>
          <p className={`${s.meta} ${s.tone_neutral}`}>
            <span className={s.metaDot} aria-hidden="true" />
            <span>{error ? de.hero.errorMeta : de.hero.emptyMeta}</span>
          </p>
        </div>
      </section>
    );
  }

  const h = y.headline;
  const suffix = state.muted
    ? tpl(de.hero.labelStand, { time: fmtWhen(y.computed_at, v.now) })
    : state.uncertain
      ? de.hero.labelUncertain
      : null;
  const minCov = thresholds(v.st).minCoverage;

  return (
    <section
      className={`${s.hero} ${state.muted ? s.muted : ""}`}
      aria-labelledby="hero-title"
      data-testid="hero"
      data-state={state.kind}
    >
      <div className={s.inner}>
        <StatusPill tone={state.tone} text={state.pill} className={s.mobilePill} />
        <div className={s.row}>
          <div className={s.p50}>
            <h1 id="hero-title" className={`${s.eyebrow} ${state.uncertain ? s.eyebrowAmber : ""}`}>
              <span>P50 · Jahresertrag nach Verlusten</span>
              {suffix ? <span>{` · ${suffix}`}</span> : null}
            </h1>
            <p className={s.valueRow}>
              <span className={s.value} data-testid="p50-value">
                {fmtNumber(h.p50_mwh)}
              </span>
              <span className={s.unit}>{de.hero.unit}</span>
            </p>
            <p className={s.sentence}>{de.hero.p50Sentence}</p>
            {state.uncertain ? (
              <p className="visually-hidden">
                {`Abdeckung ${fmtPercent(y.coverage)} unter ${fmtPercent(minCov, 0)}: Ergebnis unsicher.`}
              </p>
            ) : null}
          </div>
          <div className={s.secondary}>
            <Figure label={de.hero.p90} value={h.p90_mwh} note={de.hero.p90Note} noteShort={de.hero.p90NoteShort} />
            <Figure
              label={de.hero.gross}
              value={h.gross_mwh}
              note={y.gap_policy === "measured_only" ? de.hero.grossNoteMeasured : de.hero.grossNote}
              noteShort={de.hero.grossNoteShort}
            />
          </div>
        </div>
        <p className={`${s.meta} ${toneClass}`} data-testid="hero-meta">
          <span className={s.metaDot} aria-hidden="true" />
          <span>
            {metaParts(v, y).map((p, i) => (
              <span key={p}>
                {i > 0 ? <span className={s.metaSep}> · </span> : null}
                {p}
              </span>
            ))}
          </span>
        </p>
      </div>
    </section>
  );
}
