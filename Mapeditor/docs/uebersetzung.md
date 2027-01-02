# Übersetzung des Mapeditors (Englisch / Deutsch)

Stand 4.11.2026: **English First.** Englisch ist Quellsprache und Standard, Deutsch ist eine Übersetzung. Ohne
gespeicherte Wahl startet der Editor englisch; fehlt eine deutsche Übersetzung, erscheint der englische Text. Auch die
Meldungen und Prüfregeltitel des Werkzeugkastens (`ego-werkzeuge/strecke`) sind englisch zuerst. Doku, Commits und
Arbeitssprache bleiben deutsch (Entscheidung des Nutzers, 4.11.2026). Vorher (26.10.2026) war Deutsch Quelle und Standard. Bild der englischen Oberfläche (26.10.2026, nach dem Wechsel im laufenden Fenster aufgenommen, mit
Vorschau und Fahrlinie): `docs/screenshots/englisch.png`.

## Sprache wählen
- Beim Start: `--sprache en|de|ko` (nur dieser Start), sonst die gespeicherte Wahl, sonst **Englisch**
  (`__main__.py`, `ansicht.load_language`).
- **Beim allerersten Start** (noch keine einzige Einstellung gespeichert) nimmt der Editor die Anzeigesprache von Windows,
  sofern er sie kann, und merkt sie sich (`ansicht.first_language`, seit 29.12.2026, Erstnutzer-Test Befund 16). Ein Hinweis
  über der Karte nennt den Weg zum Umstellen. Wer den Editor schon benutzt hat, ohne eine Sprache zu wählen, bleibt bei
  Englisch.
- Menü **View → Sprache / Language** oder *Tools → Settings* (wirkt dort seit 29.12.2026 sofort, der Dialog öffnet sich in der
  neuen Sprache wieder). Die Wahl wird in den Benutzereinstellungen gespeichert
  (`QSettings`, Schlüssel `sprache`) und **wirkt sofort, ohne Neustart und ohne Rückfrage** (seit 26.10.2026).
- So funktioniert es (`MainWindow.retranslate`): Dasselbe Fenster baut Menüs, Werkzeugleiste, Seitenleisten, Karte,
  Reiter und Statuszeile in der neuen Sprache neu auf (`_rebuild_ui`); alte Menüs, Aktionen und Zeitgeber werden
  entsorgt. Daten und Abläufe bleiben unberührt: Dokument samt **Rückgängig-Verlauf**, ungespeicherte Änderungen,
  Vorschau, Fahrlinie (auch eine laufende Berechnung), Prüfergebnis, Kartenausschnitt (Zoom und Mitte), Station,
  gewählter Reiter, Eigenschaften-Bereich, Suchfelder, Ansichtsschalter, Teiler. Offene Fenster „Ansicht anpassen“
  und „Bedienung“ öffnen sich in der neuen Sprache neu; ein offener Baudialog ebenfalls, mit Bauname, „Was ist
  neu?“, Streckencode und Bauoptionen. Ein **laufender Bau oder eine laufende Übertragung läuft weiter** (der
  Baudialog behält dann bis zum Schließen die alte Sprache).
- Verzögerte Aufrufe auf Bedienelemente sind an ihr Zielobjekt gebunden (`QTimer.singleShot(0, self.map, …)`), damit
  sie nach einem Neuaufbau nicht die gelöschte alte Karte treffen.
- Startoption für einen Start: `python -m mapeditor --sprache en` bzw. `Mapeditor.exe --sprache en`.

## Aufbau
| Datei | Inhalt |
|---|---|
| `src/mapeditor/i18n/__init__.py` | `tr()`, `trn()`, `N_()`, `setze_sprache()`, `qlocale()`, `dezimal()`, `datum()`, `html()`, `rule_title()` |
| `src/mapeditor/i18n/texte.csv` | **Übersetzungstabelle** aller Oberflächentexte: Spalten `en;de;ko;ort` (2.496 Einträge, Stand 29.12.2026) |
| `src/mapeditor/i18n/regeln.csv` | Titel der 102 Prüfregeln des Werkzeugkastens: `id;kurz;en;de;ko` |
| `src/mapeditor/i18n/regel_hilfe.csv` | „Was tun“ je Regel: `id;kurz;en;de;ko` |
| `src/mapeditor/i18n/suchwoerter.csv` | Suchwörter des Umgebungskatalogs: `modell;woerter` (Namensteile der Modelle bzw. `kategorie:baum`; Wörter aller Sprachen mit Komma), gelesen von `suchwoerter.py` |
| `src/mapeditor/i18n/meldungen.csv` | Meldungsvorlagen des Werkzeugkastens: `en;de;ort` (Zeilen `wort`: deutsche Datenwörter) |
| `src/mapeditor/i18n/hilfe_en.html`, `hilfe_de.html` | Bedienungshilfe (F1) je Sprache, Rückfall Englisch |
| `src/mapeditor/i18n/pflege.py` | Schlüssel im Quelltext finden, Tabelle prüfen und abgleichen |

**Warum eine gemeinsame CSV mit dem englischen Text als Schlüssel?**
- Im Code steht der englische Text lesbar und auffindbar (`tr("Save")`), wie bei Qt-`tr()`/gettext; kein künstlicher
  Schlüssel muss gepflegt werden, und Englisch bleibt automatisch wortgleich.
- Fehlt eine Übersetzung, erscheint der englische Text – die Oberfläche bricht nie.
- Eine Tabelle mit beiden Sprachen nebeneinander ist leicht zu prüfen und zu übersetzen; Semikolon und UTF-8 mit BOM,
  damit ein deutsches Excel/LibreOffice sie direkt öffnet. Mehrzeilige Texte stehen in Anführungszeichen.
- Lange Texte (Hilfe) sind eigene HTML-Dateien je Sprache statt riesiger Tabellenzellen.

### Regeln im Code
- `tr("Text")` für jeden sichtbaren Text, **englisch**; Werte über **benannte Platzhalter**:
  `tr("Project saved: {folder}", folder=pfad)` – nie Sätze aus Teilstücken zusammensetzen.
- **Mehrzahl**: `trn(n, "{n} warning", "{n} warnings")`; in der Tabelle eine Zeile `Einzahl|Mehrzahl` in beiden
  Spalten (`{n} Warnung|{n} Warnungen`).
- **Konstanten auf Modulebene** (z. B. `LABELS`, `ansicht.FEATURES`, `neigung.SIDES`) mit `N_("…")` markieren und
  erst bei der Anzeige `tr(konstante)` aufrufen; so wirkt ein Sprachwechsel ohne Neuimport.
- **Gespeicherte Werte bleiben deutsch** (Definition, Projekt, Spieltest-Protokoll): Auswahlwerte (`links`, `bogen`
  …) werden nur angezeigt übersetzt (`ux.choice_text`) und beim Eintippen zurückübersetzt (`ux.choice_value`),
  Spieltest-Status (`offen/ok/Absturz/Problem`) und Meldungsstufen (`Fehler/Warnung/Hinweis`) über `itemData`.
  Solche Listen (`ux.CHOICE_WORDS`, `build.PLAYTEST_STATES`/`BUILD_STATES`, `window.ISSUE_LEVELS`/`CHECK_STAGES`) tragen
  die **deutschen Datenwerte**; `tr()` findet sie in der Spalte `de` und zeigt auf Englisch den Schlüssel der Zeile.
  `pflege` meldet solche Werte nicht als fehlend.
- **Meldungen des Werkzeugkastens** sind englisch (`ego-werkzeuge/strecke`, auch `raise …Fehler("…")`); `meldung()`
  übersetzt sie auf Deutsch über `meldungen.csv` und auf Englisch die eingesetzten deutschen Datenwörter
  (`rechts` → `right`, `randstein` → `kerb`). Arbeiterprozesse bekommen die Sprache über `MAPEDITOR_SPRACHE`.
- **Auswahlwerte, die kein lesbares Wort sind** (`traeger`, `gruen`, `f1_25_ki_portimao`), bekommen einen Anzeigetext in
  `ux.CHOICE_LABELS`; der gespeicherte Wert bleibt.
- **Qts eigene Texte** (Speichern/Verwerfen/Abbrechen, „Strg+N“ in Menüs, Kontextmenüs) kommen aus `qtbase_<sprache>.qm`:
  `setze_sprache` lädt den Übersetzer (`_qt_texte`), `packaging/bauen.py` nimmt die Dateien für de, en und ko mit. Kürzel in
  selbst gebauten Texten mit `QKeySequence(…).toString(QKeySequence.NativeText)` einsetzen.
- **Bauprotokoll**: Die Zeilen des Werkzeugkastens (`_log`, `log`, `protokoll`, `melde`) sind englisch, `i18n.protokoll()`
  übersetzt sie zeilenweise über `meldungen.csv` (mit Uhrzeit davor, Zeilen der Paketprüfung spaltenweise). `build.LogView`
  setzt Ausgaben zusammen, die in Stücken ankommen.
- **Andere Satzstellung** in einer Übersetzung braucht nummerierte Platzhalter (`{2}`), sonst tauschen Werte ihren Platz
  (im Koreanischen stand „Breite 0 m bei 11 m“).
- **Zahlen in Platzhaltern** (seit 30.12.2026): `tr` und `trn` setzen Kommazahlen selbst in die Schreibweise der Sprache (`tr("{km:.2f} km", km=5.0)` →
  „5,00 km“); Datum und Uhrzeit über `i18n.datum()`.
- **Zahlen**: `ux.zahl()` formatiert nach Sprache (deutsch `4.903,1 m`, englisch `4,903.1 m`); `i18n.dezimal()` für
  mit `f"{x:.1f}"` erzeugte Texte. Eingabefelder akzeptieren weiter Punkt **und** Komma (auch `yes/no`, `left/right`).

## Texte ergänzen oder ändern
1. Text im Code mit `tr(...)`/`trn(...)`/`N_(...)` schreiben.
2. Im Ordner `Mapeditor/src`: `..\.venv\Scripts\python -m mapeditor.i18n.pflege --schreiben` – neue Schlüssel
   kommen mit leerer Spalte `de` in `texte.csv`, `ort` wird erneuert. Unbenutzte Zeilen bleiben stehen (Bericht).
3. Deutsch eintragen (Excel/Editor), dann `python -m mapeditor.i18n.pflege` → „OK“.
4. Test `tests/test_sprache.py` prüft: jeder Schlüssel in beiden Sprachen vorhanden, keine leeren Einträge, gleiche
   Platzhalter, Mehrzahl mit zwei Formen, Regelkatalog vollständig; außerdem den Wechsel ohne Neustart (dasselbe
   Fenster, Ausschnitt/Reiter/Verlauf erhalten, keine übrig gebliebenen Menüs/Aktionen).
   `tests/test_streckencodes.py` prüft den Wechsel mit offenem Baudialog.
5. `tests/test_sprachreste.py` (29.12.2026) sammelt alle Texte von Hauptfenster und Dialogen und meldet Wörter, die nur in der
   anderen Sprache vorkommen, dazu zerteilte Tabellenzeilen (Semikolon ohne Anführungszeichen).

Weitere Sprache: Spalte (z. B. `fr`) in `texte.csv` und `regeln.csv`, Eintrag in `i18n.SPRACHEN`,
`hilfe_fr.html`, Gebietsschema in `i18n.qlocale()`.

## Glossar (Fachbegriffe)
| Deutsch | Englisch |
|---|---|
| Ideallinie / Fahrlinie | racing line |
| Fahrlinienlauf | racing-line run |
| Bremspunkt / Bremsbeginn | braking point |
| Bremszone, Bremsweg | braking zone, braking distance |
| Entfernungstafel | distance board |
| Querneigung | banking |
| Kurveninnenseite / -außenseite tiefer | corner inside / outside lower |
| Höhenprofil, Steigung | height profile, gradient |
| Querschnitt | cross-section |
| Mittellinie | centreline |
| Kontrollpunkt, Segment, Gerade, Bogen, Klothoide | control point, segment, straight, arc, clothoid |
| Runde schließen | close lap |
| Scheitel | apex |
| Boxengasse, Boxen, Boxenmauer | pit lane, pit boxes, pit wall |
| Startaufstellung, Startplätze | starting grid, grid slots |
| Sektor | sector |
| Spielbereich | play area |
| Prüfen / Prüfung / Vorabprüfung | check / pre-check |
| Bauen, Bau, Bauname | build, build name |
| Grundpaket (früher Träger) | base package |
| freies Feld des Grundpakets (früher „Loch“) | free area of the base package |
| Starterfeld (Zahl der Autos; nicht „Raster“, das ist das Kartengitter) | field size |
| KI-Wegpunkt (intern: Gate, Tor) | AI waypoint |
| Streckencode | track code |
| Schnellaustausch | quick swap |
| Ins Spiel übertragen | transfer to game |
| Spieltest · Testnotizen (Dialog und Knopf, seit 30.12.2026) | playtest · test notes |
| Arbeitsbereich Kontrolle (Reiter darin: Auswertung) | workspace Review (tab: Analysis) |
| Werkzeugkasten | toolkit |
| Vorlage, Vorschlag | template, suggestion |
| Spielweltversatz | game world offset |
| Autosicherung, Wiederherstellung | autosave, recovery |

## Grenzen / offene Punkte
- **Meldungen des Werkzeugkastens** (`ego-werkzeuge/strecke`) sind englisch und werden fertig formatiert geliefert. `i18n.meldung(text)`
  bildet sie über `meldungen.csv` ab: Spalte `en` ist die Vorlage mit `{}`, die übrigen Spalten sind Übersetzungen (`{2}`, wenn die
  Reihenfolge abweicht; ein angehängter Zusatz `…{}` darf fehlen). Werte werden erneut übersetzt, so greifen auch verschachtelte Meldungen. Unbekannte Texte bleiben
  stehen. Der Editor stellt den übersetzten **Regeltitel** aus `regeln.csv` davor. `tr(…, error=…)` übersetzt `error` automatisch.
  `python -m mapeditor.i18n.pflege --schreiben` nimmt neue Vorlagen auf (aus `meldung(…)`, Fehlern, `warnungen.append(…)` und den
  Variablen `text`, `grund`, dazu die Bauphasen), der Test meldet fehlende Übersetzungen. Neue Regeln im Werkzeugkasten → Zeile in `regeln.csv` ergänzen.
  Nicht übersetzt sind technische Fehlermeldungen aus den Formatlesern in `ego/` (rund 260, deutsch); Ausnahmen in
  `pflege.ZUSATZ_EGO` (eigene Modelle, Paketprüfung, Schnellaustausch).
- Modellnamen im Katalog sind die Namen aus den Spieldateien und bleiben englisch.
- Koreanisch fehlen rund 120 ältere Zeilen (vor allem eigene 3D-Modelle); dort erscheint der englische Text.
- Gespeicherte Daten (Projektname „Neue Strecke“ bei neuen Projekten, Segmentnamen, Protokolltexte) bleiben in
  der Sprache, in der sie entstanden.
- Befehlszeilenhilfe (`--help`) und technische Protokollzeilen (Prozessgruppe, Abbruchdatei) bleiben deutsch.
- Die deutsche Prüfzusammenfassung „1 Warnungen“ blieb absichtlich wortgleich; die englische Fassung nutzt
  „Errors: … · warnings: …“ ohne Mehrzahlproblem.

## Umstellung auf English First (4.11.2026)

Werkzeug (einmalig, nicht im Repository): Alle Literale in `tr`/`N_`/`trn` (1.375 im Editor) und alle Meldungen des
Werkzeugkastens (490 in `strecke/*.py` samt Prüfregeltiteln und Bauphasen) wurden per AST durch die englischen Werte der
Tabellen ersetzt, die Tabellen umgedreht (`en` als Schlüssel). Sonderfälle von Hand: drei Meldungen mit anderer
Satzstellung (Formatargumente umgestellt, deutsche Vorlage mit `{2}`), vier Meldungen mit wörtlichem `{…}`, zwei
zusammengesetzte KI-Meldungen. Sieben englische Werte fielen zusammen und wurden getrennt (z. B. „Prüfung“ → „Checks“,
„Bau“ → „Build run“, „Saat“ → „Random seed“, „Skala“ → „Object scale“). Die Tests des Editors laufen weiter auf Deutsch
(`conftest.TESTSPRACHE`) und prüfen so auch den Übersetzungsweg; `test_sprache.py` prüft Englisch als Standard und Rückfall.
