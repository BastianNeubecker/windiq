# Betriebsbericht der Live-Woche

**Stand: 07.12.2026, 12:20 UTC.** Live seit dem ersten Deploy am 03.12.2026; erste Rechnung
um 13:30 UTC. Laufzeit bis zum Stand: 4 Tage.

Quellen: `/api/v1/status` und `/api/v1/runs` (Zähler der letzten 24 h und die letzten
100 Läufe), `/api/v1/changelog`, `/api/v1/quality`, die Statusseite, GitHub Actions. Die API
hält keine Gesamtstatistik über alle Läufe vor; ältere Läufe sind nur über die Logs (3 Tage)
nachvollziehbar.

| Kennzahl | Wert |
|---|---|
| Worker-Zyklen seit Start | etwa 1140 (Lauf-ID 1140, IDs fortlaufend) |
| Rechnungen seit Start | 92, davon 88 wegen neuer Messwerte |
| Letzte 24 h: Läufe / fehlgeschlagen | 288 / 0 |
| Letzte 24 h: HTTP-Anfragen / Fehler / Retries | 1269 / 23 / 23, alle Fehler per Retry abgefangen |
| Fehlgeschlagene Läufe seit dem Ausfall am 06.12. | keine |
| Verfügbarkeit laut Statusseite | API 100 %, Webseite 100 % (überwacht seit 04.12.), Datenabruf 94,4 %, Datenaktualität 92,0 % |
| Datenlücken im Fenster | 72 Stunden fehlen, 100 verworfen, 20 doppelte Zeitstempel, 1637 nachträglich korrigiert |
| Deploys | 16 erfolgreiche Produktions-Deploys über die Pipeline; das letzte vor der Rollback-Probe am 07.12. mit Release `0b24f91` |
| Rollbacks | im Betrieb keiner ausgelöst; am 07.12. einmal gezielt getestet (siehe unten) |

**Vorfall 06.12.2026, etwa 02:50 bis 08:20 UTC: Quelle nicht erreichbar.** Der Token-Endpunkt
der WindIQ-API war nicht erreichbar (`ConnectError`, einmal HTTP 503). Jeder Zyklus hat sechs
Versuche mit Backoff gemacht, ist dann als `failed` protokolliert worden und hat den Heartbeat
mit `/fail` gemeldet. Better Stack hat alarmiert, die Statusseite zeigte den Ausfall für
Datenabruf (03:08 bis 08:25 UTC, 5 h 16 min) und Datenaktualität (03:15 bis 08:31 UTC,
5 h 15 min). Die Datenaktualität schlägt erst an, wenn die neueste Messstunde älter als zwei
Stunden ist, deshalb beginnt dieser Alarm etwas später. Eine frühere Fassung dieses Berichts
nannte 5 h 39 min; das war die Tagessumme der Statusseite, in der auch der kurze Alarm um 13:06
UTC steckt. API und Webseite liefen durchgehend
weiter und zeigten Rechnung 63 von 02:08 UTC, als veraltet markiert. Der erste Lauf nach der
Rückkehr der Quelle um 08:25 UTC hat die sechs fehlenden Stunden nachgeladen und neu
gerechnet. Ein Eingriff war nicht nötig. Der Beginn ist aus der Zahl der Fehlläufe
zurückgerechnet, weil `/runs` nur die letzten 100 Läufe zeigt.

**Kurze Alarme der Datenaktualität.** Die Statusprüfung meldet `degraded`, sobald die neueste
Messstunde älter als zwei Stunden ist. Die Quelle liefert ihre Stunden nicht immer pünktlich.
Fünfmal wurde die neueste Messstunde dadurch älter als zwei Stunden, und Better Stack hat
jeweils kurz alarmiert:

| Alarm (UTC) | Rechnung vor und nach der Lücke laut Änderungsprotokoll |
|---|---|
| 04.12. 05:05 bis 05:12 (7 min) | 03:08 → 05:08 |
| 04.12. 11:05 bis 11:33 (28 min) | 09:14 → 11:29 |
| 05.12. 21:06 bis 21:13 (7 min) | 19:12 → 21:07 |
| 06.12. 13:06 bis 13:25 (19 min) | 11:10 → 13:20 |
| 06.12. 15:06 bis 16:10 (64 min) | 14:00 → 16:06 |

Der Datenabruf lief in allen fünf Fällen ohne Fehler, und jeder Alarm endete ohne Eingriff mit
der nächsten gelieferten Stunde. Die Prüfung macht also, was sie soll: Sie zeigt, wenn die
Zahlen nicht mehr frisch sind, egal ob die Ursache bei uns oder bei der Quelle liegt.

**Rollback-Probe 07.12.2026, 12:20 bis 12:23 UTC.** Ich habe ein absichtlich defektes
Release (`rollback-drill`, gleicher Stand wie `0b24f91`, aber der Worker startet seine Schleife
nicht) mit demselben `deploy.sh` ausgeliefert, das auch die Pipeline aufruft. Der Worker wurde
nicht gesund, das Skript hat nach 90 s abgebrochen, das vorherige Release `0b24f91` neu
gestartet, dieselben Prüfungen durchlaufen und mit Fehlercode beendet. Danach liefen API,
Worker und Webseite wieder gesund auf `0b24f91`. Dauer insgesamt gut drei Minuten; die
Statusseite hat dabei keine Ausfallzeit registriert.

**Stammdatenänderung 06.12.2026, 10:00 UTC**: siehe [README, Ergebnis und Methode](../README.md#ergebnis-und-methode). Die Quelle hat die
Abschattung geändert, die Rechnung hat das ohne Eingriff übernommen.

Aktualisieren:

```bash
B=https://windiq.neubecker.dev
curl -s $B/api/v1/status | jq '{status, runs_24h, failed_runs_24h, http_requests_24h, retries_24h, last_run: .last_run.id}'
curl -s "$B/api/v1/runs?limit=100" | jq '.summary_24h'
curl -s "$B/api/v1/changelog?limit=200" | jq '[.entries[] | select(.cause != "new_measurements") | {calculation_id, computed_at, cause, delta_p50_mwh}]'
curl -s $B/api/v1/quality | jq '.funnel'
curl -s https://windiq-status.betteruptime.com/index.json | jq '.included[] | select(.type == "status_page_resource") | {name: .attributes.public_name, availability: .attributes.availability}'
gh run list --workflow deploy.yml --limit 50
```
