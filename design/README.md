# Design

Entwürfe der Oberfläche, erstellt in [Pencil](https://pen.dev) vor der Umsetzung in `web/`.

## v2 (aktuell)

`windiq-v2.pen` ist die Vorlage der heutigen Oberfläche: ruhiger und heller, im WindIQ-Stil, aber
ohne fremde Logos, Bilder oder Texte. Statt einer Seite mit Rollenumschalter gibt es vier
Seiten (Ergebnis, Daten & Lücken, Wind & Methode, Betrieb) mit gemeinsamer Navigation und
Statusanzeige. Exporte: `exports/v2-*.png`, darunter Komponenten und Tokens
(`v2-komponenten-tokens.png`) und die Zustände veraltet, Quelle gestört, Abdeckung unter 90 %
und Laden/leer. Abweichungen der Umsetzung vom Entwurf stehen im Pull Request „Frontend v2“.

## v1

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
