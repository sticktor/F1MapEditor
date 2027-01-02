"""Lokalisierung (English First seit 4.11.2026): Übersetzungstabellen vollständig, englische Standardoberfläche,
deutsche Übersetzung, Sprachwahl, Zahlenformat. Die übrigen Tests laufen auf Deutsch (conftest.TESTSPRACHE)."""

import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QLocale, QSettings, QTimer
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QMenuBar, QStatusBar, QToolBar

from mapeditor import ansicht, i18n
from mapeditor.i18n import lade_regeln, lade_tabelle, meldung, platzhalter, pflege, setze_sprache, sprache, tr, trn
from mapeditor.project import Project
from mapeditor.ux import choice_value, edit_text, help_html, zahl
from mapeditor.window import MainWindow, parse_value


@pytest.fixture
def englisch():
    setze_sprache("en")
    yield
    setze_sprache("de")


def test_tabelle_vollstaendig_und_ohne_luecken():
    befund = pflege.pruefen()
    assert befund["fehlend"] == [], "Schlüssel im Code ohne Tabellenzeile (pflege --schreiben)"
    assert befund["leer"] == [], "Zeilen ohne Deutsch"
    assert befund["platzhalter"] == [] and befund["mehrzahl"] == [] and befund["doppelt"] == []
    zeilen = lade_tabelle()
    assert len(zeilen) > 700
    assert all(z["de"].strip() and z["en"].strip() for z in zeilen)
    # Mehrzahl in beiden Sprachen mit zwei Formen
    assert any(i18n.MEHRZAHL_TRENNER in z["de"] for z in zeilen)


def test_tabelle_mit_crlf_gleiche_schluessel(tmp_path):
    """Windows-Klon mit core.autocrlf: mehrzeilige Felder kommen als CRLF und müssen trotzdem zu den Schlüsseln passen."""
    lf, cr = "\n".encode(), "\r\n".encode()
    roh = i18n.TABELLE.read_bytes().replace(cr, lf)
    crlf = tmp_path / "texte.csv"
    crlf.write_bytes(roh.replace(lf, cr))
    lf_zeilen, crlf_zeilen = lade_tabelle(), lade_tabelle(crlf)
    assert any("\n" in z["en"] for z in lf_zeilen)
    assert [(z["en"], z["de"]) for z in crlf_zeilen] == [(z["en"], z["de"]) for z in lf_zeilen]


def test_platzhalter_gleich():
    for zeile in lade_tabelle():
        for de, en in zip(zeile["de"].split("|"), zeile["en"].split("|")):
            assert platzhalter(de) == platzhalter(en), zeile["de"]
            # Leerzeichen am Rand gehören zum Satzbau (Text wird angehängt): in beiden Sprachen gleich
            assert de.startswith(" ") == en.startswith(" ") and de.endswith(" ") == en.endswith(" "), zeile["de"]


def test_regelkatalog_uebersetzt():
    root = Path(__file__).resolve().parents[2] / "ego-werkzeuge"
    sys.path.insert(0, str(root))
    try:
        from strecke import pruefregeln
    finally:
        sys.path.remove(str(root))
    regeln = {z["id"]: z for z in lade_regeln()}
    for regel in pruefregeln.katalog():
        assert regel["id"] in regeln and regeln[regel["id"]]["en"].strip(), regel["id"]


def test_meldungen_des_werkzeugkastens_vollstaendig():
    befund = pflege.meldungen_pruefen()
    assert not any(befund.values()), befund


#: Meldungen des Werkzeugkastens sind englisch (English First); die deutsche Oberfläche übersetzt sie über meldungen.csv
MELDUNGEN = [
    ("no corner lines for braking lines (Portimão base package: 15 main braking lines)",
     "keine Kurvenlinien für Bremslinien (Grundpaket Portimão: 15 Haupt-Bremslinien)"),
    ("Racing line does not converge: KKT residual 0.0012", "Ideallinie konvergiert nicht: KKT-Rest 0.0012"),
    ("Geometry and driving physics", "Geometrie und Fahrphysik"),
    ("Track edge outside the play area (±1024 m) at 12 places (including the game world offset (0, 0, 0))",
     "Fahrbahnrand an 12 Stellen außerhalb des Spielbereichs (±1024 m, samt Spielweltversatz (0, 0, 0))"),
    ("rechts: less than 2.5 m of space to the next part of the track at 3 stations (barrier set to minimum distance)",
     "rechts: an 3 Stationen weniger als 2.5 m Platz bis zum nächsten Streckenteil (Barriere auf Mindestabstand gesetzt)"),
    ("Object b1 stands on asphalt/randstein", "Objekt b1 steht auf asphalt/randstein"),
    ("On the map the track sticks out of the free area of the base package by 263 m on the left and by 551 m at the top: "
     "the build will stop until it is moved",
     "Die Strecke ragt auf der Karte links um 263 m und oben um 551 m über das freie Feld des Grundpakets hinaus: Der Bau "
     "bricht ab, bis sie verschoben ist"),
    ("On the map the track sticks out of the free area of the base package by 12 m at the bottom: the build will stop until it is moved",
     "Die Strecke ragt auf der Karte unten um 12 m über das freie Feld des Grundpakets hinaus: Der Bau bricht ab, bis sie verschoben ist"),
    # angehängter Zusatz: vorhanden, leer
    ("Collision: 2 boxes (24 triangles) for own models in the driving physics, without ground: haus",
     "Kollision: 2 Quader (24 Dreiecke) für eigene Modelle in der Fahrphysik, ohne Boden: haus"),
    ("Objects of the original removed in the changed area: none; 0 triangles from 0 combined models",
     "Objekte des Originals im geänderten Bereich entfernt: keine; 0 Dreiecke aus 0 zusammengefassten Modellen"),
    ("bahn.rar cannot be unpacked on this computer. Unpack it yourself and choose the track folder.",
     "bahn.rar lässt sich auf diesem Rechner nicht entpacken. Bitte selbst entpacken und den Streckenordner wählen."),
    ("Collision: 2 boxes (24 triangles) for own models in the driving physics",
     "Kollision: 2 Quader (24 Dreiecke) für eigene Modelle in der Fahrphysik"),
]


@pytest.mark.parametrize("englisch_meldung, deutsch_erwartet", MELDUNGEN)
def test_meldung_deutsch(englisch_meldung, deutsch_erwartet):
    assert meldung(englisch_meldung) == deutsch_erwartet


@pytest.mark.parametrize("roh, erwartet", [
    ("rechts: less than 2.5 m of space to the next part of the track at 3 stations (barrier set to minimum distance)",
     "right: less than 2.5 m of space to the next part of the track at 3 stations (barrier set to minimum distance)"),
    ("Object b1 stands on asphalt/randstein", "Object b1 stands on asphalt/kerb"),
    ("Geometry and driving physics", "Geometry and driving physics"),
])
def test_meldung_englisch_uebersetzt_datenwoerter(englisch, roh, erwartet):
    """Deutsche Datenwörter des Werkzeugkastens (Seiten, Oberflächen) in englischen Meldungen werden übersetzt."""
    assert meldung(roh) == erwartet


def test_unbekannte_meldung_bleibt(englisch):
    assert meldung("Something entirely new 12") == "Something entirely new 12"
    setze_sprache("de")
    assert meldung("Etwas ganz Neues 12") == "Etwas ganz Neues 12"


def test_fehlerwert_in_tr_wird_uebersetzt():
    assert "Ideallinie konvergiert nicht" in tr("Error · preview: {error}",
                                                 error="Racing line does not converge: KKT residual 1")
    assert tr("Error · preview: {error}", error="x").startswith("Fehler · Vorschau")


def test_englisch_ist_standard():
    """English First: Standard- und Rückfallsprache ist Englisch, ohne gespeicherte Wahl startet der Editor englisch."""
    assert i18n.STANDARD == "en" and ansicht.load_language() == "en"
    setze_sprache("en")
    assert tr("Save") == "Save" and "How to use" in help_html()
    assert tr("Ein Text ohne Tabellenzeile") == "Ein Text ohne Tabellenzeile"
    setze_sprache("de")
    assert tr("A text without a table row") == "A text without a table row"      # fehlt Deutsch → Englisch


def test_deutsche_datenwerte_auf_englisch():
    """Stufen und Status kommen deutsch aus dem Werkzeugkasten oder aus Projektdateien und erscheinen übersetzt."""
    setze_sprache("en")
    assert tr("Fehler") == "Error" and tr("Warnung") == "Warning"
    setze_sprache("de")
    assert tr("Fehler") == "Fehler"


def test_deutsch_text_mehrzahl_zahlen():
    assert sprache() == "de"
    assert tr("Save") == "Speichern"
    assert trn(1, "{n} warning", "{n} warnings") == "1 Warnung"
    assert trn(2, "{n} warning", "{n} warnings") == "2 Warnungen"
    assert zahl(4903.14, 1, "m") == "4.903,1 m"
    assert edit_text(1.5) == "1,5" and edit_text(True) == "ja"
    assert "Bedienung" in help_html()


def test_englisch_text_mehrzahl_zahlen(englisch):
    assert tr("Save") == "Save"
    assert tr("Project saved: {folder}", folder="X") == "Project saved: X"
    assert trn(1, "{n} warning", "{n} warnings") == "1 warning"
    assert trn(3, "{n} warning", "{n} warnings") == "3 warnings"
    assert zahl(4903.14, 1, "m") == "4,903.1 m"
    assert QLocale().decimalPoint() == "."
    assert edit_text(1.5) == "1.5" and edit_text(False) == "no"
    # Eingaben: Punkt und Komma, yes/no, übersetzte Auswahlwerte zurück in Definitionswerte
    assert parse_value("1,5", 0.0, "breite") == 1.5 and parse_value("1.5", 0.0, "breite") == 1.5
    assert parse_value("yes", True, "aktiv") is True
    assert choice_value("richtung", "left") == "links"
    assert parse_value("right", "links", "richtung") == "rechts"
    # Tempolimit der Boxengasse: nur 60 oder 80 km/h (Werte der Spielstrecken)
    assert parse_value("60", 80.0, "tempolimit_kmh") == 60.0 and parse_value("80", 80.0, "tempolimit_kmh") == 80.0
    with pytest.raises(ValueError, match="60, 80"):
        parse_value("70", 80.0, "tempolimit_kmh")
    assert "How to use" in help_html() and "Bedienung" not in help_html()


def test_englisches_fenster(app, point_project, englisch):
    w = MainWindow(point_project, auto_preview=False)
    try:
        menus = [a.text() for a in w.menuBar().actions()]
        assert menus == ["&Project", "&Edit", "&View", "&Map", "&Tools", "&Help"]
        tools = {a.text() for a in w.toolbar.actions()}
        assert {"Select", "Points", "Check", "Build", "Test notes"} <= tools
        tabs = [w.results.tabText(i) for i in range(w.results.count())]
        assert tabs[:4] == ["Height profile", "Banking", "Cross-section", "Speed"]
        assert "Analysis" in tabs
        assert w.category.itemText(0) == "Selected object"
        assert w.properties.horizontalHeaderItem(0).text() == "Property"
        labels = {w.properties.item(r, 0).text() for r in range(w.properties.rowCount())}
        w.category.setCurrentIndex(w.category.findData("fahrbahn"))
        w.document.select(0)
        w.category.setCurrentIndex(w.category.findData("object"))
        labels = {w.properties.item(r, 0).text() for r in range(w.properties.rowCount())}
        assert "Height Y · m" in labels and "Höhe Y · m" not in labels
        assert w.issue_filter.itemText(1) == "Error" and w.issue_filter.itemData(1) == "Fehler"
        assert w.issue_filter.itemText(0) == "All" and w.issue_filter.itemData(0) == "Alle"      # nicht „Every“ (T8)
        w.set_issues([{"id": "XMODE_IN_KURVE", "kurz": "XM-03", "level": "Warnung", "text": "reicht bei 989.0 m"}])
        text = w.issues.item(0).text()                  # UX M3: Symbol, Regeltitel, Regelnummer am Ende
        assert text.startswith("▲  Straight Mode zone reaches into a tight corner") and text.endswith("XM-03")
        w.issues.setCurrentRow(0)
        details = w.issue_details.text.text()
        assert "989.0 m" in details and "Warning" in details and "What to do:" in details
        assert w.issue_badge.text() == "0 errors · 1 warning · 0 hints"
        assert w.language_actions["en"].isChecked()
    finally:
        w.document.undo.setClean()
        w.close()


def _anzahl_eigene_objekte(w):
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    return sum(isinstance(c, (QAction, QActionGroup, QTimer, QToolBar, QMenuBar, QStatusBar)) for c in w.children())


def test_sprachwechsel_sofort_ohne_neustart(app, point_project, example_preview):
    assert ansicht.load_language() == "en"                              # nichts gespeichert: Standard Englisch
    w = MainWindow(point_project, auto_preview=False)
    w.resize(1400, 900)
    w.show()
    w.install_preview(example_preview)
    try:
        w.document.edit("Test", lambda raw, meta: raw.update(name="Umbenannt"))
        schritte = w.document.undo.count()
        w.map.scale(2.0, 2.0)
        zoom = w.map.transform().m11()
        w.results.setCurrentIndex(w.results.indexOf(w.speed))
        w.category.setCurrentIndex(w.category.findData("boxengasse"))
        w.find_field.setText("T3")
        karte, objekte = w.map, _anzahl_eigene_objekte(w)
        assert w.change_language("en", ask=False) is w                  # dasselbe Fenster, keine Rückfrage
        assert QSettings().value("sprache") == "en" and ansicht.load_language() == "en"
        assert [a.text() for a in w.menuBar().actions()] == ["&Project", "&Edit", "&View", "&Map", "&Tools", "&Help"]
        assert w.category.itemText(0) == "Selected object" and w.results.tabText(0) == "Height profile"
        assert w.undo_action.text().startswith("Undo") and w.language_actions["en"].isChecked()
        assert w.map is not karte and w.map.transform().m11() == pytest.approx(zoom)    # Ausschnitt bleibt
        assert w.results.currentWidget() is w.speed and w.category.currentData() == "boxengasse"
        assert w.find_field.text() == "T3" and w.preview is example_preview
        assert "Preview up to date" in w.status_label.text()
        assert w.document.undo.count() == schritte and not w.document.undo.isClean()   # Verlauf bleibt
        assert _anzahl_eigene_objekte(w) == objekte                    # alte Menüs/Aktionen/Zeitgeber entsorgt
        w.document.undo.undo()
        assert w.document.project.raw["name"] != "Umbenannt"
        w.document.undo.redo()
        assert w.change_language("de") is w
        assert [a.text() for a in w.menuBar().actions()][0] == "&Projekt" and ansicht.load_language() == "de"
        assert w.document.project.raw["name"] == "Umbenannt" and w.category.itemText(0) == "Ausgewähltes Objekt"
    finally:
        w.document.undo.setClean()
        w.close()
        setze_sprache("de")


def test_startoption_sprache():
    import mapeditor.__main__ as start
    import inspect
    assert "--sprache" in inspect.getsource(start.main)


def test_meldungsstufen_ohne_mehrdeutige_rueckuebersetzung():
    """UX T8 (2.12.2026): Stufen der Prüfliste werden über englische Schlüssel angezeigt. Über die Rückübersetzung traf
    „Alle“ die Zeile „Every;Alle;간격“ der Umgebungsreihen. Wer deutsche Datenwerte durch ``tr`` schickt, darf nur
    eindeutige verwenden: Dieser Test nennt die mehrdeutigen unter den Stufen und Prüfstufen."""
    from mapeditor.ux import LEVEL_NAMES, level_text
    from mapeditor.window import CHECK_STAGES
    englisch_zu = {}
    for zeile in lade_tabelle():
        englisch_zu.setdefault(zeile["de"], set()).add(zeile["en"])
    mehrdeutig = {de for de, en in englisch_zu.items() if len(en) > 1}
    assert "Alle" in mehrdeutig                                    # der Fall von T8 besteht in der Tabelle weiter
    assert not (set(CHECK_STAGES) - {"Eingabe"}) & mehrdeutig
    for sprache_, erwartet in (("en", "All"), ("de", "Alle"), ("ko", "모두")):
        setze_sprache(sprache_)
        assert level_text("Alle") == erwartet
    setze_sprache("en")
    assert [level_text(s) for s in LEVEL_NAMES] == ["All", "Error", "Warning", "Hint", "Not checked"]
    setze_sprache("de")


def test_oberflaeche_sagt_grundpaket_statt_traeger():
    """UX T10 (2.12.2026): Für Nutzer heißt es überall „base package“/„Grundpaket“/„기본 패키지“; „carrier“ bleibt im
    Code (Platzhalter ``{carrier}``) und im Protokoll."""
    import re
    verwendet = pflege.verwendete_schluessel()
    rest = [z["en"] for z in lade_tabelle() if z["en"] in verwendet and (
        re.search(r"carrier", z["en"].replace("{carrier}", ""), re.I) or "Träger" in z["de"] or "캐리어" in z["ko"])]
    assert rest == []
    for sprache_, wort in (("en", "carrier"), ("de", "Träger"), ("ko", "캐리어")):
        setze_sprache(sprache_)
        assert wort not in help_html().replace("barrier", "")
    setze_sprache("de")
