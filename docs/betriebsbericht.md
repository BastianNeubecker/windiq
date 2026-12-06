# Betriebsbericht der Live-Woche

**Stand: 06.12.2026, 13:45 UTC.** Live seit dem ersten Deploy am 03.12.2026; erste Rechnung
um 13:30 UTC. Laufzeit bis zum Stand: 3 Tage.

Quellen: `/api/v1/status` und `/api/v1/runs` (Zähler der letzten 24 h und die letzten
100 Läufe), `/api/v1/changelog`, `/api/v1/quality`, die Statusseite, GitHub Actions. Die API
hält keine Gesamtstatistik über alle Läufe vor; ältere Läufe sind nur über die Logs (3 Tage)
nachvollziehbar.

| Kennzahl | Wert |
|---|---|
| Worker-Zyklen seit Start | etwa 870 (Lauf-ID 872, IDs fortlaufend) |
| Rechnungen seit Start | 69, davon 65 wegen neuer Messwerte |
| Letzte 24 h: Läufe / fehlgeschlagen | 288 / 64 (alle in einem Ausfall der Quelle, siehe unten) |
| Letzte 24 h: HTTP-Anfragen / Fehler / Retries | 1330 / 398 / 334 |
| Retries außerhalb des Ausfalls | 4 in 64 erfolgreichen Läufen (06.12. 08:25 bis 13:41 UTC), alle abgefangen |
| Verfügbarkeit laut Statusseite | API 100 %, Webseite 100 % (überwacht seit 04.12.), Datenabruf 92,6 %, Datenaktualität 91,0 % |
| Datenlücken im Fenster | 73 Stunden fehlen, 100 verworfen, 20 doppelte Zeitstempel, 1637 nachträglich korrigiert |
| Deploys | 10 erfolgreiche Produktions-Deploys, alle am 03. und 04.12.; seit 04.12. 15:13 UTC läuft Release `9f6ddee` |
| Rollbacks | keiner ausgelöst |

**Vorfall 06.12.2026, etwa 02:50 bis 08:20 UTC: Quelle nicht erreichbar.** Der Token-Endpunkt
der WindIQ-API war nicht erreichbar (`ConnectError`, einmal HTTP 503). Jeder Zyklus hat sechs
Versuche mit Backoff gemacht, ist dann als `failed` protokolliert worden und hat den Heartbeat
mit `/fail` gemeldet. Better Stack hat alarmiert, die Statusseite zeigte den Ausfall für
Datenabruf (5 h 16 min) und Datenaktualität (5 h 39 min). API und Webseite liefen durchgehend
weiter und zeigten Rechnung 63 von 02:08 UTC, als veraltet markiert. Der erste Lauf nach der
Rückkehr der Quelle um 08:25 UTC hat die sechs fehlenden Stunden nachgeladen und neu
gerechnet. Ein Eingriff war nicht nötig. Der Beginn ist aus der Zahl der Fehlläufe
zurückgerechnet, weil `/runs` nur die letzten 100 Läufe zeigt.

**Kürzere Ausschläge der Datenaktualität** am 04.12. (39 min) und 05.12. (9 min). Die Ursache
ist aus den API-Daten nicht mehr eindeutig belegbar. Zeitlich passen sie zu Phasen, in denen
die Quelle über zwei Stunden keine neue Messstunde lieferte (Änderungsprotokoll: keine neue
Rechnung am 04.12. von 09:14 bis 11:29 UTC und am 05.12. von 09:04 bis 11:00 UTC).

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
