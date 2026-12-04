# Design

Entwurf der Oberfläche, erstellt in [Pencil](https://pen.dev) vor der Umsetzung in `web/`.

- `windiq.pen`: Designdatei mit Bausteinen (Kennzahl-Feld, Abschnittskopf, Rollenumschalter, Statusanzeige, Tabellenzeile) und vier Ansichten.
- `exports/`: Bildexporte der Ansichten und HTML-Exporte als Übergabe an das Frontend.

| Export | Inhalt |
|---|---|
| `desktop-uebersicht.png` | Desktop 1440 px, Ansicht Übersicht |
| `desktop-bank.png` | Desktop, Ansicht Bank: P90 vorn, Spanne P99 bis P50 |
| `mobil-uebersicht.png` | Mobil 390 px |
| `desktop-veraltet.png` | Kopf und Kennzahlen, wenn der Ergebnisstand veraltet ist |

Vorgehen: vier Stilrichtungen skizziert, daraus eine gewählt (technische Zeichnung, Navy und Amber) und um Rollenumschalter, Tageskalender der Datenqualität und Windrose aus den anderen Entwürfen ergänzt. Die Zahlen im Entwurf stammen aus der laufenden API vom 04.12.2026.

Bewusste Abweichungen der Umsetzung vom Entwurf stehen im Pull Request #11.
