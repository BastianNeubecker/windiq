/**
 * The last documented incident, from docs/betriebsbericht.md (Stand 06.12.2026, 13:45 UTC).
 *
 * The API keeps no incident history: /api/v1/runs returns at most the last 100 runs (about
 * eight hours). The operations page derives the latest failure streak from those runs when there
 * is one and falls back to this dated entry otherwise. Update it together with the report.
 */
export const DOCUMENTED_INCIDENT = {
  reportDate: "06.12.2026",
  date: "06.12.2026",
  shortDate: "06.12.",
  duration: "5 h 30 min",
  title: "Quelle nicht erreichbar, selbst behoben.",
  events: [
    {
      time: "02:50",
      head: "Ausfall beginnt",
      body: "Der Token-Endpunkt der Quelle antwortet nicht. Jeder Lauf versucht es sechsmal mit Pause und meldet dann einen Fehler.",
    },
    {
      time: "02:50–08:20",
      head: "Alarm, Seite bleibt erreichbar",
      body: "Better Stack alarmiert per E-Mail. Die App zeigt weiter Rechnung 63, deutlich als veraltet markiert.",
    },
    {
      time: "08:25",
      head: "Quelle wieder da",
      body: "Der erste Lauf lädt die sechs fehlenden Stunden nach und rechnet neu (Rechnung 64).",
    },
  ],
} as const;
