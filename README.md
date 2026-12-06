# WindIQ Live-Ertragsrechnung

WindIQ holt stündlich die Daten eines Windmessmasts aus der WindIQ-API, rechnet daraus den
Jahresenergieertrag (AEP) einer 3,6-MW-Anlage und zeigt brutto, netto, P50 und P90 mit dem
vollständigen Rechenweg. Die Rechnung läuft rollierend über die letzten 8760 Stunden und wird
neu erstellt, sobald neue oder korrigierte Messwerte ankommen.

- App: <https://windiq.neubecker.dev>
- Statusseite: <https://windiq-status.betteruptime.com>
- API-Dokumentation: <https://windiq.neubecker.dev/docs>

**Stand 06.12.2026, 13:21 UTC (Rechnung 69)**, Fenster 06.12.2025 14:00 bis 06.12.2026 14:00 UTC:

| Kennzahl | Wert |
|---|---:|
| AEP brutto (Lücken gefüllt) | 8503 MWh |
| AEP netto = P50 | 7679 MWh |
| P90 | 6695 MWh |
| Abdeckung | 98,0 % (8587 von 8760 Stunden gültig) |
| Volllaststunden | 2133 h |
| Mittlerer Wind auf Nabenhöhe | 5,92 m/s |

Die Werte ändern sich mit jeder neuen Messstunde. Aktuell: `curl -s https://windiq.neubecker.dev/api/v1/yield`.

## Ergebnis und Methode

Jede Messstunde durchläuft dieselbe Kette. Der Code dazu liegt in
[`backend/src/windiq/core`](backend/src/windiq/core) und ist frei von Datenbank-, Netz- und
Uhrzugriffen, damit er deterministisch testbar bleibt.

1. **Bereinigen** ([`quality.py`](backend/src/windiq/core/quality.py)): Zeitstempel nach UTC,
   doppelte Stunden zusammenführen, km/h in m/s umrechnen, Zahlen in Textform parsen.
   Verworfen werden fehlende Werte, Fehlercodes des Loggers (≤ −900, z. B. −999), negative
   Werte, Werte über 40 m/s und unbekannte Einheiten. Jede Stunde behält ihr Flag.
2. **Höhenumrechnung** von 100 m Messhöhe auf 140 m Nabenhöhe mit dem Potenzgesetz:
   ```
   v_Nabe = v_Mess · (140 / 100)^0,20      Faktor 1,070
   ```
3. **Leistungskennlinie** der Anlage (3,6 MW): Einschalten bei 3 m/s, Nennleistung ab 14 m/s,
   Abschalten über 25 m/s, zwischen den Stützstellen linear interpoliert. Energie je Stunde
   in MWh = Leistung in kW / 1000.
4. **Jahresfenster**: die 8760 Stunden bis zur neuesten vorhandenen Stunde. Fehlende und
   verworfene Stunden werden gefüllt (nächster Abschnitt). Ergebnis: AEP brutto.
5. **Verluste**, nacheinander multipliziert:
   ```
   AEP netto = AEP brutto · (1 − 0,03) · (1 − 0,02) · (1 − 0,05)
               Verfügbarkeit, elektrisch, Abschattung
   ```
6. **Überschreitungswerte** unter Annahme einer Normalverteilung um den Nettoertrag:
   ```
   P50 = AEP netto
   P90 = P50 · (1 − 1,282 · U)      U = 10 %   →  P90 = 0,872 · P50
   ```
   P75 (z = 0,674) und P99 (z = 2,326) werden gleich gerechnet und in der Bankansicht gezeigt.

Höhenexponent, Verluste und Unsicherheit kommen aus den Stammdaten der Quelle, nicht aus
meinem Code. Sie werden mit Version gespeichert. Am 06.12.2026 um 10:00 UTC hat die Quelle
die Abschattung von 6 % auf 5 % gesenkt (Standort v49 → v50); die nächste Rechnung hat das
übernommen, P50 stieg um 80,8 MWh. Die Kennlinie ist ebenfalls Stammdatum.

Annahmen und Vereinfachungen: ein Messjahr ohne Langzeitkorrektur, ein fester Höhenexponent
statt einer Bestimmung aus mehreren Messhöhen, pauschale Unsicherheit ohne Einzelbeiträge,
keine Luftdichtekorrektur. Die App sagt das an den betreffenden Stellen auch selbst.

## Umgang mit Datenlücken

Im aktuellen Fenster fehlen 73 Stunden ganz, davon ein Block von 72 Stunden vom 10. bis
12.04.2026. Weitere 100 Stunden sind geliefert, aber unbrauchbar: 38 Fehlercodes, 29 leere
Werte, 19 negative, 14 unplausibel hohe. Zusammen 173 Stunden oder 2,0 % des Jahres.

### Entscheidung

Ich fülle jede Lückenstunde einzeln (`GAP_POLICY=fill`, Standard seit Rechenversion 2):

- **Kurze Lücken** bis 3 Stunden mit gültigen Nachbarn auf beiden Seiten: die
  Windgeschwindigkeit auf Nabenhöhe wird linear zwischen den Nachbarn interpoliert, die
  Energie kommt dann aus der Kennlinie. Ich interpoliere die Geschwindigkeit und nicht die
  Energie, weil die Kennlinie nichtlinear ist.
- **Alle anderen Lücken** (länger als 3 h oder am Fensterrand): mittlere Energie je gültiger
  Stunde desselben Kalendermonats. Liegen beide Dezember im Fenster, zählen beide in diesen
  Mittelwert.
- **Rückfall**: hat ein Kalendermonat weniger als 168 gültige Stunden (eine Woche), nehme ich
  das Jahresmittel. Das trat bisher nicht auf.

Aktuell: 101 Stunden interpoliert (+93,8 MWh), 72 Stunden mit Monatsmittel gefüllt
(+60,5 MWh), 0 Stunden Rückfall.

### Warum

Herr Herlitz hat geschrieben, dass der Mast realistische Ausfälle hat und der Jahresertrag so
genau wie möglich bestimmt werden soll. Ich habe drei Varianten verglichen:

| Variante | Annahme für Lückenstunden | Problem |
|---|---|---|
| `measured_only` | erzeugen nichts | Ein Mastausfall ist kein windstiller Tag. Liegt systematisch rund 2 % zu tief. |
| `extrapolate` | Jahresmittel (Summe · 8760 / gültige Stunden) | Stimmt nur, wenn Lücken zufällig übers Jahr verteilt sind. |
| `fill` | Nachbarwerte bzw. Mittel des gleichen Monats | siehe Grenzen unten |

Die Lücken sind nicht zufällig verteilt. Der große Block liegt im April, einem schwachen
Monat: 0,84 MWh je Stunde gegenüber 0,97 MWh im Jahresmittel. Die flache Hochrechnung
setzt dort für 72 Stunden rund 9,5 MWh brutto zu viel an. Kurze Ausfälle von ein bis drei
Stunden sind dagegen durch die Messwerte direkt davor und danach gut bestimmt, ein
Monatsmittel würde diese Information verschenken. Die Grenze von 3 Stunden ist eine
Ermessensentscheidung, nicht angepasst an die Daten.

Verworfen habe ich außerdem: Interpolation auch über lange Lücken (über drei Tage eine
Gerade durch den Wind ist ohne Aussage) und eine Korrelation mit Reanalysedaten (MCP, Measure-Correlate-Predict). MCP
wäre in einem Gutachten der richtige Weg für lange Lücken und für die Langzeitkorrektur, setzt
aber eine zweite Datenquelle voraus, die im Case nicht vorgesehen ist.

### Wirkung in Zahlen

Alle drei Varianten werden bei jeder Rechnung berechnet und gespeichert, `GAP_POLICY` wählt
nur die Hauptzahl. Die App zeigt den Vergleich in der Gutachteransicht.

Beim Umstellen am 04.12.2026 (Fenster bis 04.12.2026 15:00 UTC, 8585 gültige Stunden):

| Variante | AEP brutto | P50 | P90 |
|---|---:|---:|---:|
| `measured_only` | 8345,7 MWh | 7457,4 MWh | 6501,4 MWh |
| `extrapolate` (vorher Hauptzahl) | 8515,8 MWh | 7609,4 MWh | 6633,9 MWh |
| `fill` (jetzt Hauptzahl) | 8500,8 MWh | 7596,0 MWh | 6622,2 MWh |

Im Live-Betrieb hat die Umstellung P50 von 7610,9 auf 7597,2 MWh verschoben (−13,7 MWh,
−0,18 %, Rechnungen 27 und 28 im Änderungsprotokoll). Am Stand vom 06.12.: gemessen 8349,
flach hochgerechnet 8517, gefüllt 8503 MWh brutto.

### Grenzen

- Das Monatsmittel ignoriert den Tagesgang. Ein Mittel je Monat und Tageszeit wäre genauer,
  braucht aber mehr Stunden pro Topf.
- Verworfene Stunden werden wie fehlende behandelt. Ein Fehlercode sagt nichts über den Wind.
- Liegt die Abdeckung unter 90 %, rechnet die App weiter, markiert das Ergebnis aber als nicht
  repräsentativ und meldet `degraded`.
- Die Füllung verändert die Unsicherheit nicht. Bei 2 % gefüllten Stunden ist das vertretbar,
  bei größeren Lücken müsste U steigen.

## Architektur

```mermaid
flowchart LR
    src["WindIQ-API<br/>(OAuth, stündliche Messwerte, Stammdaten)"]
    subgraph server["Hetzner-Server, Docker Compose"]
        worker["worker<br/>alle 300 s: Sync + Rechnung"]
        db[("PostgreSQL<br/>Messwerte, Revisionen,<br/>Rechnungen, Läufe")]
        api["api<br/>FastAPI"]
        web["web<br/>Next.js"]
        vector["vector<br/>Logversand"]
    end
    caddy["Caddy<br/>TLS"]
    bs["Better Stack<br/>Monitoring, Logs, Fehler"]
    user["Browser"]

    src --> worker --> db
    db --> api --> web
    user --> caddy
    caddy -->|"/api, /healthz, /readyz"| api
    caddy -->|"alles andere"| web
    worker -. Heartbeat .-> bs
    api -. Fehler .-> bs
    vector -. Logs .-> bs
    bs -. prüft von außen .-> caddy
```

| Komponente | Aufgabe |
|---|---|
| `backend/src/windiq/sources` | Client der WindIQ-API: Token, Seiten, Retries mit exponentiellem Backoff und Jitter, `Retry-After`, Drosselung |
| `backend/src/windiq/ingest` | schreibt Stammdaten und Messwerte in die Datenbank |
| `backend/src/windiq/core` | reine Rechnung (siehe oben) |
| `backend/src/windiq/calc` | lädt das Fenster aus der Datenbank, rechnet, speichert Snapshots |
| `backend/src/windiq/api` | REST-API unter `/api/v1`, `/healthz`, `/readyz` |
| `backend/src/windiq/worker.py` | Schleife: Sync, dann Rechnung, dann Heartbeat |
| `web/` | Oberfläche, liest die API serverseitig, der Browser spricht die API nie direkt an ([web/README.md](web/README.md)) |

**Idempotenter Sync.** Ein Sync ist eine Datenbanktransaktion. Schlägt etwas fehl, wird alles
zurückgerollt und der Lauf als `failed` protokolliert; der Wasserstand bewegt sich nicht.
Folgeläufe fragen ab `Wasserstand − Überlappung` ab, schon bekannte Zeilen erkennt ein
Inhalts-Hash. Korrigiert die Quelle einen Wert nachträglich, entsteht eine neue Revision, die
alte bleibt erhalten (im aktuellen Fenster 1637 korrigierte Stunden). Weil Offset-Paging bei
sich verschiebenden Daten eine Zeile überspringen kann, läuft beim Start und alle 24 h ein
vollständiger Abgleich. Ein Advisory Lock in PostgreSQL verhindert parallele Zyklen.

**Rechnung nur bei Änderung.** Der Eingabe-Hash umfasst jeden Messwert im Fenster, die
Stammdatenversionen, die Lückenregel und `CALC_VERSION`. Nur wenn er sich ändert, entsteht ein
neuer Snapshot mit Ursache und Differenz zum Vorgänger. Die API liefert immer den letzten
gültigen Snapshot, auch wenn die Quelle ausfällt, und markiert ihn nach 30 Minuten ohne
erfolgreichen Sync als veraltet.

**Änderungsprotokoll.** `/api/v1/changelog` und die Betriebsansicht der App zeigen jede
Rechnung mit Ursache. Seit dem Start gab es neben neuen Messwerten drei andere Ursachen:

| Rechnung | Zeit (UTC) | Ursache | Δ P50 |
|---|---|---|---:|
| 1 | 03.12.2026 13:30 | Erstberechnung | |
| 27 | 04.12.2026 15:15 | `method_changed: v1→v2` | 0,0 MWh |
| 28 | 04.12.2026 15:16 | `gap_policy_changed: extrapolate→fill` | −13,7 MWh |
| 66 | 06.12.2026 10:00 | `master_data_changed: site v49→v50` (Abschattung 6 % → 5 %) | +80,8 MWh |

## Qualität und Auslieferung

**Tests.** Backend: rund 200 Testfunktionen mit pytest, dazu Hypothesis-Property-Tests
(P90 ≤ P50, Energie ≥ 0, Kennlinie monoton, gefüllte Stunden = 8760 − gültige) und zwei
Golden-Tests mit von Hand gerechneten Werten, einer davon für die Lückenfüllung über ein
ganzes Kalenderjahr. Datenbanktests laufen gegen
echtes PostgreSQL, die API-Client-Tests gegen gemockte Antworten (503-Serien, 429 mit
`Retry-After`, Token-Ablauf). Frontend: Vitest für Logik und Komponenten, Playwright mit axe
gegen eine Fixture-API, die die Zustände normal, veraltet, ausgefallen und leer simuliert.

**CI** ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) bei jedem Pull Request und
Push auf `main`, nur für geänderte Bereiche: ruff, mypy strict, pytest mit Coverage und
PostgreSQL-Service, Docker-Build mit Smoke-Test; im Frontend ESLint, `tsc`, Vitest, Build,
Playwright, Docker-Build. Der Job bricht ab, wenn Datenbanktests stillschweigend übersprungen
wurden.

**Review.** Jeder Pull Request bekommt ein automatisches Review nach
[REVIEW.md](REVIEW.md) (Einheiten explizit, `core` ohne IO, jede Rechenänderung mit Tests,
UTC, keine Secrets in Logs). Gemergt wird nur bei grüner CI und ohne offene Befunde der Stufen
`blocker` und `important`.

**Deploy** ([`.github/workflows/deploy.yml`](.github/workflows/deploy.yml),
[`deploy/deploy.sh`](deploy/deploy.sh)): nur von `main` und nur nachdem die CI für genau
diesen Commit grün war. Backend- und Web-Image werden mit dem Git-SHA getaggt und nach GHCR
gepusht. Die Pipeline verbindet sich über Tailscale mit dem Server, führt die Migrationen aus,
startet die Container und wartet, bis api, worker und web gesund sind und 20 Sekunden gesund
bleiben. Werden sie das nicht, startet `deploy.sh` den vorherigen Tag für Backend und Web
gemeinsam und der Job schlägt fehl. Danach prüft ein Smoke-Test von außen `/readyz`,
`/api/v1/status` und ob die Startseite die P50-Kennzahl rendert; er setzt den Deploy rot,
rollt aber nicht selbst zurück. Manuell: `./deploy.sh <älterer-sha>`. Migrationen werden nicht
zurückgerollt und müssen deshalb abwärtskompatibel sein.

Container laufen read-only, ohne Root und ohne Capabilities. Die Webseite setzt eine CSP mit
Nonce pro Anfrage. Details: [deploy/README.md](deploy/README.md).

## Betrieb und Monitoring

Überwacht wird von außen mit Better Stack. Die öffentliche
[Statusseite](https://windiq-status.betteruptime.com) zeigt alle vier Prüfungen.

| Prüfung | Frage | Wie |
|---|---|---|
| API | Ist die API erreichbar und erreicht sie die Datenbank? | `/readyz` alle 3 min aus vier Regionen |
| Datenabruf (Worker) | Laufen die Zyklen? | Heartbeat nach jedem Zyklus, `/fail` bei Fehler, Alarm nach etwa 15 min ohne Erfolg |
| Datenaktualität | Sind die angezeigten Zahlen aktuell? | Keyword-Prüfung auf `/api/v1/status`, alarmiert bei `degraded` oder `down` |
| Webseite | Rendert die Seite das Ergebnis? | Keyword-Prüfung auf die Startseite |

`/api/v1/status` meldet `degraded`, wenn die neueste Messung älter als 2 Stunden ist, drei
Läufe in Folge fehlschlagen oder die Abdeckung unter 90 % fällt; `down` nach 6 Stunden ohne
erfolgreichen Sync. Kurze Störungen der Quelle fangen die Retries ab, bevor ein Alarm kommt.

Alarme gehen per E-Mail. Fehler aus api und worker landen über das Sentry-Protokoll in Better
Stack, Logs aller Container über einen eigenen Vector-Container (3 Tage Aufbewahrung). Jede
Logzeile und jeder Fehler trägt den Git-SHA des laufenden Images. Die Betriebsansicht der App
(`?sicht=betrieb`) zeigt die letzten Läufe mit HTTP-Fehlern und Retries.

Schwellwerte, Begründungen und Runbook: [docs/operations.md](docs/operations.md).

## Betriebsbericht der Live-Woche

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

**Stammdatenänderung 06.12.2026, 10:00 UTC**: siehe Änderungsprotokoll oben. Die Quelle hat die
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

## Lokal starten

Voraussetzung: Docker, Zugangsdaten für die WindIQ-API.

```bash
cp backend/.env.example .env      # WINDIQ_CLIENT_ID, WINDIQ_CLIENT_SECRET, POSTGRES_PASSWORD setzen
docker compose up --build
```

App unter <http://localhost:3000>, API unter <http://localhost:8000/docs>. Der Worker lädt beim
ersten Zyklus das ganze Jahr und rechnet danach.

Entwicklung ohne Container (PostgreSQL aus Compose auf Port 5433):

```bash
docker compose up -d postgres
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn windiq.api.app:create_app --factory --reload
uv run python -m windiq.worker                                # zweites Terminal
uv run ruff check . && uv run mypy src tests && uv run pytest  # Checks wie in der CI

cd ../web
pnpm install
pnpm dev                                                      # liest http://localhost:8000
pnpm lint && pnpm typecheck && pnpm test
```

## Grenzen und nächste Schritte

- Langzeitkorrektur mit Reanalysedaten (MCP). Ein einzelnes Messjahr kann vom langjährigen
  Mittel deutlich abweichen; das ist für die Aussagekraft des P50 der größere Hebel als die
  Lückenfüllung.
- Unsicherheit aus Einzelbeiträgen (Messung, Höhenextrapolation, Kennlinie, Jahr-zu-Jahr)
  statt pauschal 10 %, und für ein Einjahres-P90 getrennt vom 10-Jahres-P90.
- Monatsmittel je Tageszeit für längere Lücken.
- Der Server ist ein einzelner VPS, Backups liegen auf demselben Host. Für den Case
  ausreichend, weil sich die Daten aus der Quelle neu laden lassen.
- Alarme nur per E-Mail, keine Rufbereitschaft.

---

Mit KI-Unterstützung durch Claude und Codex entwickelt. Bastian Neubecker hat die Umsetzung geprüft und verantwortet sie.
