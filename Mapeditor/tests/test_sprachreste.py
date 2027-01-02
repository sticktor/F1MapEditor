"""Sprachreste (Erstnutzer-Test, Befunde 16, 17 und 20, 29.12.2026): keine fremden Wörter in Fenstern, Dialogen, Prüfliste
und Bauprotokoll, Qts eigene Knöpfe und Kürzel in der Sprache der Oberfläche, Sprache von Windows beim allerersten Start."""

import csv
import re

import pytest
from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QAbstractItemView, QComboBox, QMessageBox, QTabWidget, QWidget

from mapeditor import ansicht, build, einstellungen_ui, i18n, meldungen_ui, templates, ux
from mapeditor.i18n import lade_regeln, lade_tabelle, protokoll, setze_sprache, sprache
from mapeditor.project import Project
from mapeditor.window import MainWindow, parse_value

from conftest import EXAMPLES

WORT = re.compile(r"[A-Za-zÄÖÜäöüß]{3,}")
#: gleich in beiden Sprachen oder Eigennamen (Strecken, Codes, Pfade, Sprachauswahl)
ERLAUBT = {"deutsch", "english", "singapore", "austria", "east", "teststrecke", "return",
           "schikane", "schnelle"}                          # Segmentnamen der Beispielstrecke (Projektdaten)


def woerter(spalte):
    """Alle Wörter einer Sprache aus den Übersetzungstabellen und der Hilfe."""
    aus = set()
    for name in ("texte.csv", "meldungen.csv", "regeln.csv", "regel_hilfe.csv"):
        for zeile in lade_tabelle(i18n.HIER / name):
            if zeile.get("ort") != "wort":                  # deutsche Datenwörter in englischen Meldungen
                aus |= {w.lower() for w in WORT.findall(zeile[spalte] or "")}
    hilfe = re.sub("<[^>]+>", " ", (i18n.HIER / f"hilfe_{spalte}.html").read_text(encoding="utf-8"))
    return aus | {w.lower() for w in WORT.findall(hilfe)}


def texte(fenster):
    """Alle sichtbaren Texte eines Fensters: Beschriftungen, Tooltips, Listen, Tabellen, Menüs."""
    aus = set()
    for x in [fenster] + fenster.findChildren(QWidget):
        for name in ("windowTitle", "toolTip", "text", "title", "placeholderText", "toPlainText", "suffix", "specialValueText"):
            holen = getattr(x, name, None)
            if callable(holen):
                aus.add(holen())
        if isinstance(x, QTabWidget):
            aus |= {x.tabText(i) for i in range(x.count())}
        if isinstance(x, QComboBox):
            aus |= {x.itemText(i) for i in range(x.count())}
        elif isinstance(x, QAbstractItemView) and x.model() is not None and x.metaObject().className() != "QListView":
            modell = x.model()
            for r in range(min(modell.rowCount(), 300)):
                for c in range(modell.columnCount(QModelIndex()) if hasattr(x, "columnCount") else 1):
                    i = modell.index(r, c)
                    aus |= {str(modell.data(i, rolle) or "") for rolle in (Qt.DisplayRole, Qt.ToolTipRole)}
    for a in fenster.findChildren(QAction):
        aus |= {a.text(), a.toolTip(), a.shortcut().toString(QKeySequence.NativeText)}
    return {t for t in aus if isinstance(t, str) and t.strip()}


def fremde(gefunden, eigene, andere):
    """{Text: Wörter}, die nur die andere Sprache kennt; ohne Feldnamen der Definition (Tooltip) und Pfade."""
    aus = {}
    for text in gefunden:
        rein = re.sub(r"\n(Field in the definition|Feld in der Definition)[^\n]*", "", re.sub("<[^>]+>", " ", text))
        rein = re.sub(r"[A-Za-z]:[\\/][^\n·]*|\S*_\S*", " ", rein)      # Pfade und Dateinamen
        fremd = {w for w in WORT.findall(rein) if w.lower() in andere - eigene - ERLAUBT}
        if fremd:
            aus[text[:120]] = fremd
    return aus


@pytest.mark.parametrize("code, andere", [("en", "de"), ("de", "en")])
def test_keine_woerter_der_anderen_sprache(app, example_preview, code, andere):
    setze_sprache(code)
    eigene, fremd = woerter(code), woerter(andere)
    w = MainWindow(Project.open(EXAMPLES / "teststrecke.json"), auto_preview=False)
    try:
        w.install_preview(example_preview)                  # Vorgabewerte stehen erst mit Vorschau in den Eigenschaften
        gefunden = texte(w)
        for i in range(w.category.count()):
            w.category.setCurrentIndex(i)
            gefunden |= texte(w.properties)
        for dialog in (build.BuildDialog(w), einstellungen_ui.SettingsDialog(w), templates.TemplateDialog(),
                       build.PlaytestDialog(w.document.project, w), ansicht.ViewDialog(w.view_state, w)):
            gefunden |= texte(dialog)
            dialog.close()
        gefunden |= {meldungen_ui.zeile({"id": z["id"], "level": "Nicht geprüft", "text": ""}) for z in lade_regeln()}
        assert len(gefunden) > 900
        assert fremde(gefunden, eigene, fremd) == {}
    finally:
        w.document.undo.setClean()
        w.close()


@pytest.mark.parametrize("name", ["texte.csv", "meldungen.csv", "regeln.csv", "regel_hilfe.csv", "suchwoerter.csv"])
def test_tabellen_ohne_zerteilte_zeilen(name):
    """Ein Semikolon ohne Anführungszeichen verschob den Hilfetext zu BR-05 in allen Sprachen um eine Spalte."""
    with open(i18n.HIER / name, encoding="utf-8-sig", newline="") as datei:
        kopf, *zeilen = csv.reader(datei, delimiter=";")
    assert [z for z in zeilen if len(z) != len(kopf)] == []


# ------------------------------------------------------------------ Qts eigene Texte
@pytest.mark.parametrize("code, speichern, neu", [("de", "Speichern", "Strg+N"), ("en", "Save", "Ctrl+N"), ("ko", "저장", "Ctrl+N")])
def test_qt_knoepfe_und_kuerzel(app, code, speichern, neu):
    setze_sprache(code)
    frage = QMessageBox(QMessageBox.Question, "", "", QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
    assert frage.button(QMessageBox.Save).text().replace("&", "") == speichern
    assert QKeySequence("Ctrl+N").toString(QKeySequence.NativeText) == neu
    assert QKeySequence("Ctrl+Shift+G") == QKeySequence(Qt.CTRL | Qt.SHIFT | Qt.Key_G)      # Kürzel im Code bleiben gültig


# ------------------------------------------------------------------ Datenwerte
def test_auswahlwerte_lesbar():
    setze_sprache("en")
    assert [ux.choice_text(v) for v in ux.CHOICES["farbe"]] == ["red", "blue", "green", "yellow", "orange", "black"]
    assert ux.choice_text("traeger") == "from the base package" and ux.choice_value("gebaeude_modell", "plain concrete") == "generiert"
    assert parse_value("green", "rot", "farbe") == "gruen" and parse_value("rot", "rot", "farbe") == "rot"
    setze_sprache("de")
    assert ux.choice_text("gruen") == "grün" and parse_value("grün", "rot", "farbe") == "gruen"
    with pytest.raises(ValueError, match="„abc“ ist keine Zahl"):
        parse_value("abc", 0.0, "breite")


def test_ort_und_nummer_ohne_interne_namen():
    setze_sprache("de")
    assert meldungen_ui.ort({"id": "BOX_MAUER_AUF_BOXENLINIE", "ort": {"objekt": "pit wall"}}) == "Boxenmauer"
    assert meldungen_ui.ort({"id": "KI_BREMSVORGANG_OHNE_LINIE", "ort": {"objekt": "braking zone"}}) == "Bremszone"
    assert meldungen_ui.ort({"id": "KI_BREMSLINIEN_ABSTAND", "ort": {"objekt": "AI braking line 7"}}) == "KI-Bremslinie 7"
    assert meldungen_ui.ort({"id": "UMG_SCHIEF", "ort": {"objekt": "o12"}}) == "Objekt o12"
    assert meldungen_ui.regelnummer({"id": "BOX_SPLINE_NICHT_VERLAENGERT"}) == "BO-01"


# ------------------------------------------------------------------ Bauprotokoll
PROTOKOLL = ("[17:03:21] Cleaning up the world …\n  OK     Required manifest fields                 complete\n"
             "  ERROR  mipmaps present                          0 files, 0.0 MB\nSomething new 12\n")


def test_protokoll_je_sprache():
    setze_sprache("de")
    zeilen = protokoll(PROTOKOLL).split("\n")
    assert zeilen[0] == "[17:03:21] Welt aufräumen …"
    assert zeilen[1].split() == ["OK", "Manifest-Pflichtfelder", "vollständig"]
    assert zeilen[2].split("  ")[1].strip() == "FEHLER mipmaps vorhanden" and zeilen[2].endswith("0 Dateien, 0.0 MB")
    assert zeilen[3:] == ["Something new 12", ""]
    setze_sprache("en")
    assert protokoll(PROTOKOLL).split() == PROTOKOLL.split()


def test_protokollfeld_setzt_stuecke_zusammen(app):
    feld = build.LogView()
    for stueck in ("[17:03:21] Cleaning up", " the world …\n[17:03:22] Track lo", "gic …\nwithout end"):
        feld.output(stueck)
    assert feld.toPlainText() == "[17:03:21] Welt aufräumen …\n[17:03:22] Streckenlogik …\n"
    feld.appendPlainText("Schluss")
    assert feld.toPlainText().split("\n")[-2:] == ["without end", "Schluss"]


# ------------------------------------------------------------------ Sprache beim ersten Start, Wechsel in den Einstellungen
@pytest.mark.parametrize("windows, erwartet", [(["de-DE", "de"], "de"), (["ko-KR"], "ko"), (["en-GB", "de-DE"], "en"),
                                               (["fr-FR", "de_AT"], "de"), (["fr-FR"], "en"), ([], "en")])
def test_sprache_von_windows(windows, erwartet):
    assert ansicht.windows_language(windows) == erwartet


def test_nur_der_allererste_start_nimmt_die_sprache_von_windows(monkeypatch):
    monkeypatch.setattr(ansicht, "windows_language", lambda bevorzugt=None: "de")
    assert ansicht.first_language() == "de" and ansicht.load_language() == "de"
    ansicht.save_language("en")
    assert ansicht.first_language() is None and ansicht.load_language() == "en"
    ansicht.settings().clear()                              # Editor schon benutzt, aber nie eine Sprache gewählt: bleibt englisch
    ansicht.save_state("raster", True)
    assert ansicht.first_language() is None and ansicht.load_language() == "en"


def test_sprachwahl_in_den_einstellungen_wirkt_sofort(app, point_project, monkeypatch):
    w = MainWindow(point_project, auto_preview=False)
    offen = []

    def ausfuehren(dialog):
        """Erster Dialog: Nutzer wählt Englisch; der zweite öffnet sich von selbst und wird geschlossen."""
        offen.append((sprache(), dialog.windowTitle()))
        if len(offen) == 1:
            dialog.language.setCurrentIndex(dialog.language.findData("en"))
            dialog.language.activated.emit(dialog.language.currentIndex())
    monkeypatch.setattr(einstellungen_ui.SettingsDialog, "exec", ausfuehren)
    try:
        einstellungen_ui.SettingsDialog.zeigen(w)
        assert offen == [("de", "Einstellungen"), ("en", "Settings")] and ansicht.load_language() == "en"
    finally:
        w.document.undo.setClean()
        w.close()


# ------------------------------------------------------------------ Reihenfolge der Werte
@pytest.mark.parametrize("code, meldung, erwartet", [
    ("de", "The outer edge of the pit lane lies 29 m from the centre line at 410 m, the corner radius on the pit side is only 12 m: "
           "the pit lane folds. Reduce \"Distance to track\" or its profile there, or move the pit lane",
     "liegt bei 410 m 29 m von der Mittellinie entfernt"),
    ("ko", "Track width 11.0 m at 350 m (FIA ≥ 12 m)", "350 m 지점의 트랙 너비 11.0 m"),
    ("ko", "Banking 15.0° at 3616 m (FIA ≤ 5.7°)", "3616 m에서 뱅킹 15.0°"),
    ("ko", "Only 2 of 3 DRS zones created: no further suitable straight", "DRS 존 3개 중 2개만")])
def test_werte_nicht_vertauscht(code, meldung, erwartet):
    """Andere Satzstellung braucht nummerierte Platzhalter („{2}“): „11.0 m“ und „350 m“ waren auf Koreanisch vertauscht."""
    setze_sprache(code)
    assert erwartet in i18n.meldung(meldung)
