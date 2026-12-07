"""UX-Paket 5 (2.12.2026): Umgebung entzerren – Unterreiter statt vier Spalten (L11), rechte Spalte ohne graue Felder
(L12), eigene Modelle in Nutzersprache (U1), „Katalog neu einlesen“ (U2), Sackgassen mit Weitermachen (M8)."""

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from mapeditor.project import Project
from mapeditor.umgebung_ui import EIGENE, EnvironmentPanel
from mapeditor.window import MainWindow
from conftest import EXAMPLES

EIGEN = "eaid://environment_package/tracks/portimao/objects/idf/usr_ente"
BAUM = "eaid://environment_package/core_assets/vegetation/trees/oak/oak_a"
KATALOG = {"modelle": [
    {"modell": BAUM, "name": "oak_a", "familie": "oak", "kategorie": "baum", "groesse_m": [8, 12, 8], "radius_m": 4,
     "im_traeger": True},
    {"modell": EIGEN, "name": "usr_ente", "familie": "projekt", "kategorie": "sonstiges", "groesse_m": [9, 7, 11],
     "radius_m": 7, "quelle": "projekt", "datei": "modelle/ente.glb"}]}


@pytest.fixture
def panel(app):
    p = EnvironmentPanel()
    p.set_catalog(KATALOG)
    return p


def test_unterreiter_statt_vier_spalten(panel):
    tabs = panel.tool_tabs
    assert [tabs.tabText(i) for i in range(tabs.count())] == ["Modell", "Fläche bepflanzen", "Reihe entlang der Strecke"]
    assert not tabs.isAncestorOf(panel.list)                  # der Katalog bleibt neben den Unterreitern sichtbar
    panel.show_tool_tab("streuen")
    assert tabs.currentIndex() == 1
    panel.show_tool_tab("umgebung")
    assert tabs.currentIndex() == 0
    assert panel.reload_button.text() == "Katalog neu einlesen"


def test_bepflanzen_und_reihe_nennen_die_gewaehlten_modelle(panel):
    assert "Wähle links im Katalog" in panel.plant_models.text() and "Wähle links" in panel.row_model.text()
    panel.select_models([BAUM, EIGEN])
    assert "Oak A" in panel.plant_models.text() and "ente" in panel.plant_models.text()     # UX T12: lesbar
    assert panel.row_model.text().startswith("Setzt:")
    panel.disarm_models()
    assert "Wähle links im Katalog" in panel.plant_models.text()


def test_eigene_modelle_oben_ohne_usr(panel):
    texte = [panel.list.item(i).text() for i in range(panel.list.count())]
    assert texte[0].startswith("ente") and "eigenes Modell" in texte[0] and "usr_" not in texte[0]
    assert "usr_ente" in panel.list.item(0).toolTip()
    panel.category.setCurrentIndex(panel.category.findData(EIGENE))
    panel.select_models([EIGEN])
    assert "<b>ente</b>" in panel.details.text()


def test_auswahl_und_gelaende_ohne_graue_felder(panel):
    panel.show()
    panel.selection_box.show()
    panel.terrain_box.show()
    panel.show_selection([], {})
    assert panel.selection_details.isHidden() and "Platzieren (U)" in panel.selection_text.text()
    panel.show_selection([{"id": "o1", "modell": BAUM, "x": 0, "z": 0}], {})
    assert not panel.selection_details.isHidden()
    assert panel.terrain_fields.isHidden()                    # Höhe/Radius erst mit Form oder bereitem Knopf
    panel.hill_button.setChecked(True)
    assert not panel.terrain_fields.isHidden()
    panel.disarm_terrain()
    assert panel.terrain_fields.isHidden()
    panel.show_terrain("huegel", {"id": "h1", "hoehe_m": 40, "radius_m": 200, "x": 0, "z": 0})
    assert not panel.terrain_fields.isHidden()


@pytest.fixture
def fenster(app):
    w = MainWindow(Project.open(EXAMPLES / "teststrecke.json"), auto_preview=False)
    yield w
    w.document.undo.setClean()
    w.close()


def test_werkzeug_waehlt_den_unterreiter(fenster):
    w = fenster
    w.set_mode("streuen")
    assert w.env_panel.tool_tabs.currentIndex() == 1
    w.set_mode("umgebung")
    assert w.env_panel.tool_tabs.currentIndex() == 0


def test_import_ohne_ordner_speichert_und_macht_weiter(fenster, monkeypatch, tmp_path):
    w = fenster
    w.document.project.folder = None
    gezeigt = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: gezeigt.append(a[2]))
    w.import_own_model("egal.glb")                            # ohne Bedienung: nur die Meldung, kein Warten
    assert gezeigt and "Ordner" in gezeigt[0] and w.model_job is None
    monkeypatch.setattr(w, "ask_action", lambda *a: True)

    def speichern(save_as=False):
        w.document.project.folder = tmp_path
        return True
    monkeypatch.setattr(w, "save_project", speichern)
    from mapeditor import adapter
    gestartet = []
    monkeypatch.setattr(adapter.ProcessJob, "start", lambda self, befehl, auftrag=None: gestartet.append(auftrag))
    w.import_own_model("egal.glb")
    assert gestartet and gestartet[0]["projekt"] == str(tmp_path) and gestartet[0]["datei"] == "egal.glb"


def test_swofty_addons_ohne_launcher_bieten_die_wahl_an(fenster, monkeypatch, tmp_path):
    w = fenster
    from mapeditor import adapter, build
    exe = tmp_path / "swofty.exe"
    exe.write_bytes(b"x")
    monkeypatch.setattr(adapter, "swofty_programm", lambda gewaehlt=None: Path(gewaehlt) if gewaehlt else None)
    monkeypatch.setattr(w, "ask_action", lambda *a: True)
    monkeypatch.setattr("mapeditor.window.QFileDialog.getOpenFileName", lambda *a, **k: (str(exe), ""))
    geoeffnet = []

    class Dialog:
        def __init__(self, programm, eltern):
            geoeffnet.append(programm)

        def exec(self):
            return 0
    monkeypatch.setattr(build, "SwoftyAddonsDialog", Dialog)
    w.open_swofty_addons()
    assert geoeffnet == [exe]
    from mapeditor.ansicht import settings
    assert settings().value("swofty/programm") == str(exe)
