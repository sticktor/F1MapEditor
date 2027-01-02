"""UX-Paket 8 (3.12.2026): Hilfe mit Inhaltsverzeichnis, Suche und F1 je Kontext (H1/H2/H4/H5), Menüs und Dialog
Settings (A2/A8), Aufräumen und Spieltest-Protokoll (B10/B5), Prüfmeldungen als Marker auf der Karte (M4),
keine Entwicklernotizen in der Oberfläche (T3)."""

import os
import re
import time

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFormLayout, QLabel

from conftest import EXAMPLES
from mapeditor import ansicht
from mapeditor.build import CleanupDialog, PlaytestDialog
from mapeditor.i18n import lade_regeln, lade_tabelle, setze_sprache
from mapeditor.project import Project
from mapeditor.ux import HelpDialog, help_sections, menu_shortcuts
from mapeditor.window import MainWindow


@pytest.fixture
def fenster(app, point_project):
    w = MainWindow(point_project, auto_preview=False)
    w.resize(1200, 800)
    w.show()
    QApplication.processEvents()
    yield w
    w.document.undo.setClean()
    w.close()


@pytest.fixture
def strecke(app, example_preview):
    w = MainWindow(Project.open(EXAMPLES / "teststrecke.json"), auto_preview=False)
    w.resize(1200, 800)
    w.show()
    w.install_preview(example_preview)
    QApplication.processEvents()
    yield w
    w.document.undo.setClean()
    w.close()


def menue(w, titel):
    for a in w.menuBar().actions():
        if a.text().replace("&", "") == titel:
            return a.menu()
    raise AssertionError(titel)


def eintraege(menu):
    return [a.text() for a in menu.actions() if not a.isSeparator()]


# ------------------------------------------------------------------ T3
def test_keine_entwicklernotizen_in_texten():
    muster = re.compile(r"since \d{1,2}\.\d{1,2}\.20\d\d|as before \d|test track so far|not yet confirmed|"
                        r"so far \(carrier")
    texte = [z["en"] for z in lade_tabelle()] + [z["en"] for z in lade_regeln()]
    assert [t for t in texte if muster.search(t)] == []


# ------------------------------------------------------------------ B10
def test_aufraeumen_waehlt_nur_alte_eigene_bauten(app, tmp_path):
    output, packages = tmp_path / "bauten", tmp_path / "pakete"
    output.mkdir()
    packages.mkdir()
    namen = ["fremd1", "testedit1", "testedit2_gut", "testedit3", "mapeditor_traeger_3cd240fb", "testedit4"]
    for i, name in enumerate(namen):
        (packages / (name + ".zip")).write_bytes(b"z" * 100)
        stempel = time.time() - 1000 + i * 10
        os.utime(packages / (name + ".zip"), (stempel, stempel))
    project = Project.open(EXAMPLES / "teststrecke.json")
    project.save(tmp_path / "Eigen")
    project.playtests = [{"id": str(i), "name": n, "status": s, "bau_status": "ok", "datum": "x"}
                         for i, (n, s) in enumerate((("testedit1", "offen"), ("testedit2_gut", "ok"),
                                                     ("testedit3", "Problem"), ("testedit4", "offen")))]
    project.save_playtests()
    c = CleanupDialog(project, output, packages)
    assert {e["name"] for e in c.selected()} == {"testedit1", "testedit3"}
    spalte = {c.table.item(r, 1).text(): c.table.item(r, 2).text() for r in range(c.table.rowCount())}
    assert spalte["fremd1"] == "anderes Projekt"
    assert spalte["mapeditor_traeger_3cd240fb"] == "Grundpaket (geteilt)"
    assert spalte["testedit1"] == project.raw["name"]
    assert c.table.horizontalHeaderItem(2).text() == "Projekt"
    c.close()


# ------------------------------------------------------------------ B5
def test_spieltest_dialog_erklaert_sich_und_schliesst(fenster):
    fenster.document.project.playtests = [{"id": "a", "name": "bau1", "status": "offen", "bau_status": "ok",
                                           "datum": "d"}]
    p = PlaytestDialog(fenster.document.project, fenster)
    p.show()
    texte = [l.text() for l in p.findChildren(QLabel)]
    assert any("Protokoll" in t and "Spiel" in t for t in texte)
    assert "Ergebnis im Spiel:" in texte and "Notizen:" in texte
    assert p.status.currentText() == "offen" and "Absturz =" in p.status.toolTip()
    assert p.close_button.text() == "Schließen"
    QTest.mouseClick(p.close_button, Qt.LeftButton)
    assert not p.isVisible()


# ------------------------------------------------------------------ A2 / A8
def test_menues_nach_aufgaben(fenster):
    projekt = eintraege(menue(fenster, "Projekt"))
    assert projekt == ["Neu", "Neu aus Vorlage …", "Vorschlag erzeugen …", "Projekt öffnen …", "Zuletzt geöffnet",
                       "Speichern", "Speichern unter …", "Beenden"]
    werkzeuge = menue(fenster, "Werkzeuge")
    texte = eintraege(werkzeuge)
    assert "Einstellungen …" in texte and "Erweitert" in texte
    assert not any(t in texte for t in ("Grundpaket einrichten …", "Werkzeugkasten wählen …",
                                         "Spielweltversatz einstellen …"))
    erweitert = next(a.menu() for a in werkzeuge.actions() if a.text() == "Erweitert")
    assert eintraege(erweitert) == ["Projektordner öffnen …", "Spielweltversatz einstellen …",
                                    "Werkzeugkasten wählen …", "Generatorausgabe lesend öffnen …"]
    assert "Bildvorlage laden …" in eintraege(menue(fenster, "Karte"))
    assert "Live-Karte …" in eintraege(menue(fenster, "Ansicht")) or any(
        "Live" in t for t in eintraege(menue(fenster, "Ansicht")))


def test_einstellungen_zeigen_stand_und_wechseln_sprache(fenster, monkeypatch):
    from mapeditor.einstellungen_ui import SettingsDialog
    d = SettingsDialog(fenster)
    assert d.windowTitle() == "Einstellungen"
    assert d.base.text() and d.game_folder.text() and d.swofty.text()
    d.updates.setChecked(False)
    assert fenster.view_state["update_pruefen"] is False
    assert fenster.feature_actions["update_pruefen"].isChecked() is False
    d.close()
    gewechselt = []
    monkeypatch.setattr(SettingsDialog, "exec", lambda self: self.language.setCurrentIndex(
        self.language.findData("en")))
    monkeypatch.setattr(fenster, "change_language", lambda code, ask=True: gewechselt.append(code))
    fenster.open_settings()
    assert gewechselt == ["en"]


# ------------------------------------------------------------------ H1 / H4 / H5 / H2
def test_hilfe_gleich_gegliedert_in_allen_sprachen():
    ids = {}
    for s in ("en", "de", "ko"):
        setze_sprache(s)
        abschnitte = help_sections()
        ids[s] = [a["id"] for a in abschnitte]
        assert all(a["titel"] and a["text"].strip() for a in abschnitte if a["kapitel"] is not None), s
    setze_sprache("de")
    assert ids["en"] == ids["de"] == ids["ko"]
    assert ids["en"][:2] == ["kap_start", "quick"]
    kapitel = [i for i in ids["en"] if i.startswith("kap_")]
    assert kapitel == ["kap_start", "kap_form", "kap_race", "kap_scenery", "kap_view3d", "kap_check",
                       "kap_buildchap", "kap_care"]
    assert len(ids["en"]) == len(set(ids["en"]))


def test_alle_f1_ziele_haben_einen_abschnitt():
    ziele = set(MainWindow.HELP_CATEGORIES.values()) | {"trace", "cameras", "env", "3d", "checklist", "height",
                                                         "banking", "cross", "quick", "build", "care", "show"}
    quellen = ""
    from pathlib import Path
    src = Path(__file__).resolve().parents[1] / "src" / "mapeditor"
    for datei in src.glob("*.py"):
        quellen += datei.read_text(encoding="utf-8")
    ziele |= set(re.findall(r'help_key\(self, "([a-z0-9_]+)"\)', quellen))
    vorhanden = {a["id"] for a in help_sections()}
    assert ziele <= vorhanden, ziele - vorhanden


def test_hilfe_inhaltsverzeichnis_suche_und_sprung(app):
    d = HelpDialog(None, "pit")
    assert d.current == "pit" and d.toc.currentItem().text(0) == "Boxengasse"
    assert d.toc.topLevelItemCount() == 8
    d.search.setText("Swofty")
    sichtbar = [s["id"] for s in d.sections if s["kapitel"] and not d.toc_items[s["id"]].isHidden()]
    assert "build" in sichtbar and "pit" not in sichtbar
    assert "Abschnitt" in d.hits.text()
    assert d.browser.textCursor().selectedText().lower() == "swofty"
    d.search.clear()
    assert not d.toc_items["pit"].isHidden() and d.hits.text() == ""
    d.close()


def test_f1_springt_zum_kontext(fenster):
    assert fenster.help_anchor() == "quick"
    fenster.category.setCurrentIndex(fenster.category.findData("boxengasse"))
    assert fenster.help_anchor() == "pit"
    fenster.set_workspace("umgebung")
    assert fenster.help_anchor() == "env"
    fenster.set_workspace("bauen")
    hilfe = fenster.show_help()
    assert hilfe.current == "checklist"
    fenster.set_workspace("strecke")
    fenster.category.setCurrentIndex(fenster.category.findData("ideallinie"))
    assert fenster.show_help() is hilfe and hilfe.current == "racing"   # offenes Fenster springt nur
    hilfe.close()


def test_tastentabelle_aus_den_echten_kuerzeln(fenster):
    tasten = dict(menu_shortcuts(fenster))
    for taste in ("U", "B", "K", "Strg+1", "Strg+5", "Strg+M", "Strg+Umschalt+A", "Strg+,", "F1"):
        assert taste in tasten, taste
    hilfe = fenster.show_help(anchor="keys")
    text = hilfe.browser.toPlainText()
    assert "Strg+M" in text and "Strg+Umschalt+A" in text and "Werkzeuge → Einstellungen …" in text
    hilfe.close()


def test_f1_in_dialogen(fenster):
    p = PlaytestDialog(fenster.document.project, fenster)
    p.show()
    from PySide6.QtGui import QKeySequence, QShortcut
    kuerzel = [k for k in p.findChildren(QShortcut) if k.key() == QKeySequence(QKeySequence.HelpContents)]
    assert len(kuerzel) == 1
    kuerzel[0].activated.emit()
    assert p._help_dialog.current == "care"
    p._help_dialog.close()
    p.close()


# ------------------------------------------------------------------ M4
def test_meldungen_als_marker_auf_der_karte(strecke):
    w = strecke
    meldungen = [{"id": "A", "kurz": "XX-01", "level": "Fehler", "text": "a", "s": 300.0},
                 {"id": "B", "kurz": "XX-02", "level": "Hinweis", "text": "b", "s": 300.5},
                 {"id": "C", "kurz": "XX-03", "level": "Warnung", "text": "c", "s": 1200.0},
                 {"id": "D", "level": "Hinweis", "text": "ohne Ort"}]
    w.set_issues(meldungen, {"stufen": ["eingabe"]})
    marken = w.map.issue_marks
    assert len(marken) == 2
    erste = next(m for m in marken if m["issue"]["id"] == "A")
    assert erste["anzahl"] == 2 and erste["level"] == "Fehler"
    w.map.centerOn(erste["x"], erste["z"])
    w.map.viewport().repaint()
    QApplication.processEvents()
    assert len(w.map._issue_hits) >= 1
    mitte, issue, _radius = next(h for h in w.map._issue_hits if h[1]["id"] == "A")
    w.results.setCurrentIndex(0)
    assert w.help_anchor() == "quick"
    w.issues.setFocus()
    w.results.setCurrentWidget(w.issue_panel)
    assert w.help_anchor() == "checklist"                # unterer Reiter zählt, wenn er den Fokus hat
    w.results.setCurrentIndex(0)
    QTest.mouseClick(w.map.viewport(), Qt.LeftButton, pos=mitte.toPoint())
    assert w.issues.currentItem().data(Qt.UserRole)["id"] == "A"
    assert w.results.currentWidget() is w.issue_panel
    w.apply_feature("pruefmarken", False)
    w.map.viewport().repaint()
    QApplication.processEvents()
    assert w.map._issue_hits == [] and w.map.issue_hit(mitte) is None
    assert "pruefmarken" in ansicht.DEFAULTS and ansicht.DEFAULTS["pruefmarken"] is True


# ------------------------------------------------------------------ Nachtrag Nutzer 3.12.2026
def test_hilfe_ohne_weitergabe_hinweis():
    from mapeditor.ux import help_html
    for s, worte in (("en", ("never share", "do not share")), ("de", ("weitergeben",)), ("ko", ("공유하지 마",))):
        setze_sprache(s)
        assert not any(w in help_html() for w in worte), s
    setze_sprache("de")


def test_alte_22_startplaetze_folgen_dem_raster(app, tmp_path):
    from mapeditor.project import GRID_MARK
    alt = Project.open(EXAMPLES / "teststrecke.json")
    assert alt.raw["startaufstellung"]["anzahl"] == 22 and not alt.grid_migrated   # Beispiel bleibt
    alt.manifest.pop(GRID_MARK)
    alt.save(tmp_path / "Alt")                    # wie ein Projekt von vor dem 3.12.2026
    projekt = Project.open(tmp_path / "Alt")
    assert projekt.grid_migrated and "anzahl" not in projekt.raw["startaufstellung"]
    assert projekt.manifest[GRID_MARK] is True
    w = MainWindow(projekt, auto_preview=False)
    assert not w.document.undo.isClean() and "statt der alten festen 22" in w.status_label.text()
    assert "24 Autos" in w.status_label.text()
    w.save_project()
    w.document.undo.setClean()
    w.close()
    wieder = Project.open(tmp_path / "Alt")
    assert not wieder.grid_migrated and "anzahl" not in wieder.raw["startaufstellung"]
    wieder.raw["startaufstellung"]["anzahl"] = 22      # danach bewusst gesetzt: bleibt
    wieder.save()
    assert Project.open(tmp_path / "Alt").raw["startaufstellung"]["anzahl"] == 22
