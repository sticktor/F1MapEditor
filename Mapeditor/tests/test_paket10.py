"""UX-Paket 10 „Layout robust“ (3.12.2026, Bewertung am echten Bildschirm): Werte der Eigenschaften lesbar (L15),
Spalten behalten ihre Anteile beim Maximieren und Wiederherstellen (L15/L16), der untere Bereich klappt nie weg (L17),
Profilhinweis bricht um (L18), Vorlagen-Dialog zeigt alle Texte (L19), Marker und Einpassen (K10), 3D-Hinweis (K11),
gesperrter Build-Knopf grau (V7), Sprachwechsel behält Bereich und Werkzeug (X1)."""

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QLabel

from conftest import EXAMPLES
from mapeditor import arbeitsbereiche
from mapeditor.adapter import calculate_preview
from mapeditor.project import Project
from mapeditor.window import MainWindow, PropertyTable, RIGHT_COLUMN_MIN


def pumpen(n=5):
    for _ in range(n):
        QApplication.processEvents()


@pytest.fixture
def strecke(app, example_preview):
    w = MainWindow(Project.open(EXAMPLES / "teststrecke.json"), auto_preview=False)
    w.install_preview(example_preview)
    w.resize(1440, 900)
    w.show()
    w.set_workspace("strecke")
    pumpen()
    yield w
    w.document.undo.setClean()
    w.close()


def test_wertspalte_behaelt_ihre_breite(app):
    tabelle = PropertyTable()
    tabelle.resize(320, 400)
    tabelle.show()
    lang = "Pit entry boundary length · m (very long label for the test)"
    tabelle.populate([("a", None, 553.2, lang), ("b", "rechts", "rechts", "Side in driving direction")])
    pumpen()
    assert tabelle.columnWidth(1) >= PropertyTable.MIN_WERT - 2
    assert tabelle.columnWidth(0) < tabelle.sizeHintForColumn(0)      # lange Bezeichnung wird gekürzt, nicht der Wert
    tabelle.close()


def test_spalten_behalten_ihre_anteile(strecke):
    w = strecke
    vorher = w.horizontal_split.sizes()
    rechts_anteil = vorher[2] / sum(vorher)
    w.resize(1900, 1100)                                      # „maximieren“
    pumpen(10)
    gross = w.horizontal_split.sizes()
    assert gross[2] / sum(gross) == pytest.approx(rechts_anteil, abs=0.03)
    assert gross[2] > vorher[2]                                # die Spalte wächst mit (vorher blieb sie bei 320 px)
    w.resize(1440, 900)                                       # „wiederherstellen“
    pumpen(10)
    klein = w.horizontal_split.sizes()
    assert klein[1] >= 0.4 * sum(klein) and klein[2] >= RIGHT_COLUMN_MIN   # die Karte wird kein schmales Band


def test_maximiert_gestartet_bleibt_die_karte_breit(app):
    """Forum 11.12.2026 („banking, height … sections open, I can't place points“): Startet das Fenster maximiert,
    rechnete ``_bereich_groessen`` die Anteile vor dem ersten Anzeigen auf einen 630 px breiten Teiler um. Die
    Mindestbreite der Eigenschaften (320 px) wurde dabei als Anteil gemerkt (51 %), beim Maximieren bekam die rechte
    Spalte 970 von 1920 px und die Karte nur ein Drittel."""
    w = MainWindow(Project())                                  # interaktiv: Bereich wird im Konstruktor gesetzt, vor show()
    try:
        w.resize(1000, 700)
        w.show()
        pumpen(5)
        w.resize(1920, 1080)                                   # wie showMaximized: erst klein, dann groß
        pumpen(10)
        sizes = w.horizontal_split.sizes()
        assert sizes[2] / sum(sizes) <= 0.30, sizes
        assert sizes[1] / sum(sizes) >= 0.5, sizes
    finally:
        w.document.undo.setClean()
        w.close()


def test_gespeicherte_breite_eigenschaften_werden_verworfen(strecke):
    """So gespeicherte Größen (rechts > 45 %) aus 1.0/1.1 bringen die Vorgabe zurück; eine bewusst etwas breitere
    Spalte bleibt."""
    w = strecke
    gesamt = sum(w.horizontal_split.sizes())
    stand = dict(arbeitsbereiche.vorgabe("strecke"), groessen={"horizontal": [324, 616, 970]})
    w._bereich_groessen(stand)
    pumpen()
    sizes = w.horizontal_split.sizes()
    assert sizes[2] / sum(sizes) <= 0.30 and sizes[1] / sum(sizes) >= 0.5, sizes
    breiter = [int(gesamt * 0.17), int(gesamt * 0.48), gesamt - int(gesamt * 0.17) - int(gesamt * 0.48)]
    w._bereich_groessen(dict(arbeitsbereiche.vorgabe("strecke"), groessen={"horizontal": breiter}))
    pumpen()
    assert abs(w.horizontal_split.sizes()[2] - breiter[2]) <= 12


def test_unterer_bereich_klappt_nicht_weg(strecke):
    w = strecke
    assert not w.vertical_split.isCollapsible(1)
    stand = dict(arbeitsbereiche.vorgabe("strecke"), groessen={"vertikal": [635, 0]})
    w._bereich_groessen(stand)
    pumpen()
    assert w.vertical_split.sizes()[1] >= 80
    w.toggle_results_maximized()
    pumpen()
    assert w.vertical_split.sizes()[0] == 0
    w._sizes_before_max = [700, 0]                             # alter, zugeklappter Stand
    w.toggle_results_maximized()
    pumpen()
    assert w.vertical_split.sizes()[1] >= 80 and w.vertical_split.sizes()[0] >= 80


def test_profilhinweis_bricht_um(strecke):
    assert strecke.height_info.wordWrap() and strecke.bank_info.wordWrap()


def test_vorlagen_dialog_zeigt_alle_texte(app):
    from mapeditor.templates import TemplateDialog
    eintrag = {"name": "Austria – Spielberg", "code": "austria", "pfad": "x.erp", "bruecke": False}
    d = TemplateDialog(game_tracks=lambda: [eintrag])
    d.show()
    pumpen(10)
    d.kind.setCurrentIndex(d.kind.findData("spiel"))
    for _ in range(20):
        pumpen(3)
    for label in d.findChildren(QLabel):
        if label.wordWrap() and label.isVisible() and label.width() > 0:
            assert label.height() >= label.heightForWidth(label.width()) - 1, label.text()[:60]
    d.close()


def test_marker_unter_beschriftungen_und_platz_fuer_hinweise(strecke):
    import inspect
    from mapeditor.mapview import MapView
    quelle = inspect.getsource(MapView.drawForeground)
    assert quelle.index("_draw_issue_marks") < quelle.index("_draw_preview_marks")
    assert quelle.index("_draw_issue_marks") < quelle.index("self._chip(painter, 12, top")
    karte = strecke.map
    karte.show_hints = True
    karte.fit_track()
    pumpen()
    punkte = karte.input["pos"] or karte.object_positions()
    oben = min(karte.mapFromScene(p[0], p[2]).y() for p in punkte)
    assert oben >= 60                                          # die zwei Kopfzeilen liegen nicht über der Strecke


def test_3d_hinweis_so_breit_wie_sein_text(app):
    """Gleiche Rechnung wie ``Ansicht3D._hinweis_lage``: zwei Zeilen statt einer Säule aus sieben."""
    label = QLabel("Left drag: orbit · right drag + W A S D: fly · middle drag: pan · wheel: zoom · double-click: "
                   "fly there · Home: whole track · F: focus · Tab: edit")
    label.setWordWrap(True)
    label.setStyleSheet("padding: 4px 10px; border: 1px solid gray;")
    breite = 900
    label.setFixedWidth(min(label.fontMetrics().horizontalAdvance(label.text()) + 22, breite))
    zeilen = label.heightForWidth(label.width()) // label.fontMetrics().lineSpacing()
    assert zeilen <= 2
    from pathlib import Path
    quelle = (Path(__file__).resolve().parents[1] / "src" / "mapeditor" / "ansicht3d_ui.py").read_text(encoding="utf-8")
    assert 'horizontalAdvance(z) for z in self.hinweis.text().split("\\n"))' in quelle       # breiteste Zeile


def test_gesperrter_build_knopf_ist_grau(strecke):
    assert "QToolButton#primary:disabled" in QApplication.instance().styleSheet()


def test_sprachwechsel_behaelt_bereich_und_werkzeug(strecke):
    w = strecke
    haus = "eaid://environment_package/core_assets/buildings/tribune_a"
    w.set_env_catalog({"schema": 1, "spielordner": "G:/Spiel", "erzeugt": "2026-12-03T10:00:00", "modelle": [
        {"modell": haus, "name": "tribune_a", "familie": "tribune", "kategorie": "gebaeude", "groesse_m": [40, 12, 14],
         "radius_m": 20, "quelle": "tracks/spa/wep/spa_common.erp", "im_traeger": False}]})
    w.set_mode("kameras")
    assert w.map.mode == "kameras"
    w.map.env_model = haus                    # Modell im Katalog gewählt, Werkzeug danach gewechselt
    w.change_language("en")
    try:
        assert w.env_panel.armed_model() == haus      # die Liste zeigt die Wahl wieder (sonst prüft der Test nichts)
        assert w.arbeitsbereich == "strecke" and w.map.mode == "kameras"
        assert w.map.env_model == haus
    finally:
        w.change_language("de")
