"""Falsche oder irreführende Anzeigen (Erstnutzer-Test 28.12.2026, Befunde 5, 6, 7, 9, 12 und 18; behoben 29.12.2026)."""
import json
import os
import re
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication

from mapeditor import traeger, ux
from mapeditor.build import BuildDialog
from mapeditor.i18n import setze_sprache
from mapeditor.project import Project
from mapeditor.window import MainWindow

from conftest import EXAMPLES

OFFEN = {"name": "Offen", "mittellinie": {"art": "kontrollpunkte", "punkte": [[0, 0], [200, 0], [200, 200], [0, 200]]}}


@pytest.fixture
def fenster(app):
    w = MainWindow(Project.open(EXAMPLES / "teststrecke.json"), auto_preview=False)
    yield w
    w.document.undo.setClean()
    w.close()


# ------------------------------------------------------------------ 5: Baudialog
def test_baudialog_ist_nicht_bereit_solange_etwas_fehlt(fenster, tmp_path):
    d = BuildDialog(fenster)
    da = tmp_path / "traeger.zip"
    da.write_bytes(b"x")
    d.carrier.setText(str(da))
    assert d.state == "ready" and "Bereit" in d.state_badge.text() and d.phase.text() == "„Prüfen und bauen“ startet den Bau. Das Projekt wird vorher gespeichert."
    d.carrier.setText(str(tmp_path / "fehlt.zip"))
    assert d.state == "blocked" and "Nicht bereit" in d.state_badge.text() and "Grundpaket einrichten" in d.phase.text()
    assert not d.carrier_banner.isHidden() and "fehlt.zip" in d.carrier_banner_text.text()
    assert d.field_error.isHidden()                                  # der Hinweis oben sagt es schon, nicht zweimal
    d.carrier.setText(str(traeger.carrier_target()))                 # nie eingerichtet: Pfad der Ablage sagt Neulingen nichts
    if not traeger.carrier_target().is_file():
        assert "Nicht gefunden" not in d.carrier_banner_text.text()
    d.carrier.setText(str(da))
    assert d.state == "ready" and d.carrier_banner.isHidden()
    d.name.setText("mit leerzeichen drin")
    assert d.state == "blocked" and "markierten Angaben" in d.phase.text() and "Bauname" in d.field_error.text()
    d.set_state("error")                                             # Ergebnis eines Baus bleibt stehen
    d.phase.setText("Fehler im Bau")
    d.name.setText("gut1")
    assert d.state == "error" and d.phase.text() == "Fehler im Bau"
    d.close()


# ------------------------------------------------------------------ 6 und 7: 3D-Ansicht
@pytest.fixture
def ansicht_3d(fenster, tmp_path):
    pytest.importorskip("PySide6.QtQuick3D")
    from mapeditor.ansicht3d_ui import Ansicht3D
    from test_ansicht3d import _oval_szene
    _oval_szene(tmp_path)
    fenster.netz_3d, fenster.netz_3d_key = str(tmp_path / "netz.npz"), fenster.current_key()
    a = Ansicht3D(fenster)
    a.show()
    yield a
    a.close()


def sichtbar(a, name):
    return a.wurzel.findChild(QObject, name).property("visible")


def test_projektwechsel_leert_die_3d_ansicht(fenster, ansicht_3d):
    w, a = fenster, ansicht_3d
    assert a.fehler == [] and a.szene is not None and sichtbar(a, "inhalt") and fenster.lage_3d() == "aktuell"
    a.station_setzen(500.0)
    w.replace_project(Project(OFFEN, {"schema": 1, "definition": "definition.json", "runde_geschlossen": False}))
    assert w.netz_3d is None and w.lage_3d() == "offen"
    a.aktualisieren()
    assert a.szene is None and not sichtbar(a, "inhalt") and a.s == 0.0
    assert a.ladeanzeige.isVisible() and a.ladeanzeige.mitte and "noch offen" in a.ladeanzeige.text.text()
    assert not a.ladeanzeige.balken.isVisible() and not a.ladeanzeige.knopf.isVisible()
    assert "noch offen" in a.status.text() and a.hinweis.height() < 90        # Bedienhilfe: zwei Zeilen, kein Kasten



def test_alter_stand_ist_gekennzeichnet(fenster, ansicht_3d, monkeypatch):
    """Lässt sich der Entwurf nicht berechnen, bleibt der letzte Stand stehen, aber mit Hinweis und Weg zur Prüfliste."""
    w, a = fenster, ansicht_3d
    a.aktualisieren()
    assert not a.ladeanzeige.isVisible()
    w.interactive, w.auto_analysis = True, True
    w.document.edit("Name", lambda raw, meta: raw.update(name="Anders"))
    assert w.preview_timer.isActive() and w.lage_3d() == "rechnet"    # kommt gleich: kein Hinweis
    a.aktualisieren()
    assert not a.ladeanzeige.isVisible() and a.szene is not None
    w.preview_timer.stop()                                            # Vorschau mit Fehlern: kein neues Netz
    w.preview = None
    assert w.lage_3d() == "fehler"
    a.aktualisieren()
    assert a.szene is not None and a.ladeanzeige.isVisible() and not a.ladeanzeige.mitte
    assert "älteren Stand" in a.ladeanzeige.titel.text() and a.ladeanzeige.knopf.text() == "Prüfliste zeigen"
    w.issue_filter.setCurrentIndex(w.issue_filter.findData("Nicht geprüft"))
    a.ladeanzeige.knopf.click()
    assert w.results.currentWidget() is w.issue_panel and w.issue_filter.currentData() == "Alle"
    w.auto_analysis, w.preview_revision = False, w.document.revision
    gerufen = []
    monkeypatch.setattr(w, "request_analysis", lambda force=False: gerufen.append(force))
    a.aktualisieren()
    assert a.ladeanzeige.knopf.text() == "Jetzt berechnen"
    a.ladeanzeige.knopf.click()
    assert gerufen == [True]


def test_spielgrafik_ohne_grundpaket_sagt_es_und_hilft(fenster, ansicht_3d, tmp_path, monkeypatch):
    from mapeditor import adapter
    w, a = fenster, ansicht_3d
    paket = tmp_path / "paket.zip"
    monkeypatch.setattr(adapter, "carrier_path", lambda man, toolkit=None: paket)
    a.spielgrafik_setzen(True)
    assert a.ohne_grundpaket and a.assets_job is None
    assert a.ladeanzeige.isVisible() and "braucht ein Grundpaket" in a.ladeanzeige.titel.text()
    assert a.ladeanzeige.knopf.text() == "Grundpaket einrichten …" and not a.ladeanzeige.balken.isVisible()
    a.aktualisieren()
    assert a.ladeanzeige.isVisible()                                  # bleibt, solange der Knopf an ist
    gestartet = []

    class Lauf(QObject):
        def __init__(self, parent=None):
            super().__init__(parent)
            self.done = type("S", (), {"connect": lambda self, f: None})()

        def start(self, befehl, anfrage=None):
            gestartet.append(anfrage["task"])
    monkeypatch.setattr(adapter, "ProcessJob", Lauf)
    monkeypatch.setattr("mapeditor.ansicht3d.assets_index_lesen", lambda anfrage: None)
    monkeypatch.setattr(w, "setup_carrier", lambda: paket.write_bytes(b"x"))
    a.ladeanzeige.knopf.click()                                       # Dialog, danach lädt die Spielgrafik von selbst
    assert gestartet == ["spielassets_3d"] and not a.ohne_grundpaket
    a._ladeanzeige_aktualisieren()
    assert a.ladeanzeige.balken.isVisible() and not a.ladeanzeige.knopf.isVisible()
    a._assets_fertig("x", 1, json.dumps({"error": "kaputt"}))         # anderer Fehler: Grund bleibt lesbar stehen
    a.assets_job, a._assets_neu = None, False
    a._ladeanzeige_aktualisieren()
    a.spielgrafik_setzen(False)
    assert not a.ladeanzeige.isVisible()                              # ausgeschaltet: kein Hinweis


# ------------------------------------------------------------------ 9: Filter der Prüfliste
MELDUNGEN = [{"id": "A", "level": "Fehler", "text": "a"}, {"id": "B", "level": "Hinweis", "text": "b"}]
BERICHT = {"stufen": ["eingabe"], "nicht_geprueft": ["BOX_FEHLT", "BOX_IN_HAUPT_TS"]}


def zusammenfassung(w):
    return re.sub(r"<[^>]+>", "", w.issue_summary.text())


def test_filter_verdeckt_nichts_unbemerkt(fenster):
    w = fenster
    w.set_issues(MELDUNGEN, BERICHT)
    assert w.issues.count() == 2 and zusammenfassung(w) == "1 Fehler · 0 Warnungen · 1 Hinweis · 2 Regeln prüft erst der Bau"
    w.issue_summary.linkActivated.emit("#nicht_geprueft")
    assert w.issues.count() == 2 and w.issue_filter.currentData() == "Nicht geprüft"
    assert "2 Meldungen vom Filter verdeckt: alle zeigen" in zusammenfassung(w) and "prüft erst der Bau" not in zusammenfassung(w)
    w.issue_summary.linkActivated.emit("#alle")
    assert w.issue_filter.currentData() == "Alle" and "verdeckt" not in zusammenfassung(w)
    w.issue_search.setText("gibt es nicht")
    assert w.issues.count() == 0 and "2 Meldungen vom Filter verdeckt" in zusammenfassung(w)
    w.issue_filter.setCurrentIndex(w.issue_filter.findData("Fehler"))
    w.issue_badge.click()                                             # Zähler angeklickt: alles, was er zählt
    assert w.issues.count() == 2 and not w.issue_search.text() and w.results.currentWidget() is w.issue_panel


def test_filter_bleibt_nicht_im_naechsten_projekt(fenster):
    w = fenster
    w.set_issues(MELDUNGEN, BERICHT)
    w.issue_summary.linkActivated.emit("#nicht_geprueft")
    w.issue_search.setText("BO")
    w.replace_project(Project.open(EXAMPLES / "teststrecke.json"))
    assert w.issue_filter.currentData() == "Alle" and not w.issue_search.text()


# ------------------------------------------------------------------ 12: Werkzeugleiste
@pytest.mark.parametrize("code", ["de", "en", "ko"])
def test_pruefen_und_bauen_immer_in_der_leiste(app, code, monkeypatch):
    schrift = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "segmdl2.ttf"        # Symbole der Leiste
    if not schrift.is_file():
        pytest.skip("Symbolschrift von Windows fehlt")
    familie = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(str(schrift)))[0]   # ohne Bildschirm nicht da
    monkeypatch.setattr(ux, "_icon_font", lambda: familie)
    setze_sprache(code)
    w = MainWindow(Project(OFFEN, {"schema": 1, "definition": "definition.json", "runde_geschlossen": False}), auto_preview=False)
    try:
        w.show()
        schmal = {}
        for breite in (1100, 1280, 1440, 1920, 1100):
            w.resize(breite, 800)
            for bereich in ("strecke", "umgebung", "bauen", "alles"):
                w.set_workspace(bereich, merken=False)
                app.processEvents()
                leiste = w.toolbar
                for aktion in leiste.actions():
                    if aktion.isVisible() and aktion.text():
                        knopf = leiste.widgetForAction(aktion)
                        assert knopf.isVisible() and knopf.geometry().right() < leiste.width(), (code, breite, bereich, aktion.text())
                        assert aktion.toolTip()
                nur_symbol = lambda a: leiste.widgetForAction(a).toolButtonStyle() == Qt.ToolButtonIconOnly       # noqa: E731
                schmal[breite, bereich] = [nur_symbol(a) for a in (w.mode_actions["auswahl"], w.check_action, w.build_action)]
        assert not any(schmal[1920, "alles"]) and not any(schmal[1440, "alles"][1:])       # breit genug: mit Text
        assert schmal[1100, "alles"][0]
    finally:
        w.document.undo.setClean()
        w.close()


# ------------------------------------------------------------------ 18: Original unter der Karte
def test_originalkarte_nach_start_und_sprachwechsel(app, tmp_path, monkeypatch):
    from PySide6.QtGui import QColor, QImage
    from mapeditor import window
    bild = QImage(20, 20, QImage.Format_RGB888)
    bild.fill(QColor(200, 30, 30))
    assert bild.save(str(tmp_path / "s.png"))
    monkeypatch.setattr(MainWindow, "kept_original", lambda self: "silverstone")
    antwort = json.dumps({"bild": str(tmp_path / "s.png"), "x0": -900.0, "z0": -900.0, "breite_m": 2000.0, "hoehe_m": 2000.0})
    laeufe = []

    class Lauf(window.ProcessJob):
        def start(self, befehl, anfrage=None):
            laeufe.append((anfrage or {}).get("task"))
            if laeufe[-1] == "original_ansicht":
                self.done.emit(0, antwort)
    monkeypatch.setattr(window, "ProcessJob", Lauf)
    raw = dict(json.loads((EXAMPLES / "teststrecke.json").read_text(encoding="utf-8")),
               editor_import={"code": "silverstone", "verschiebung_m": [0.0, 0.0, 0.0]})
    w = MainWindow(Project(raw, {"schema": 1, "definition": "definition.json", "runde_geschlossen": True}), auto_preview=False)
    try:
        w.interactive = True
        w.original_view = None                                        # wie beim Start mit Projekt: noch nie geladen
        w._after_build()
        assert w.map.original_bild is not None and not w.feature_checks["original"].isHidden()
        w.retranslate("en")
        assert w.map.original_bild is not None and w.feature_checks["original"].isChecked()
        assert laeufe.count("original_ansicht") == 2
    finally:
        w.interactive = False
        w.document.undo.setClean()
        w.close()
        QApplication.processEvents()
