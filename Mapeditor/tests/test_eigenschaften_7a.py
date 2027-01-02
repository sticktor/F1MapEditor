"""UX-Paket 7a (2.12.2026): Übersicht statt leerer Eigenschaftsspalte (A9/P1), eine Feldgröße für Startplätze und Bau
(A11), ein Wort für „auto“ (T9), linke Spalte einzeilig mit zwei Knopfzeilen (L6)."""

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QSizePolicy

from mapeditor import uebersicht_ui
from mapeditor.adapter import build_grid, generator_raw
from mapeditor.build import BuildDialog
from mapeditor.i18n import setze_sprache, tr
from mapeditor.project import Project
from mapeditor.querschnitt import CrossPanel
from mapeditor.ux import choice_text
from mapeditor.window import RIGHT_COLUMN_MIN, MainWindow
from conftest import EXAMPLES


@pytest.fixture
def beispiel(app, tmp_path, example_preview):
    project = Project.open(EXAMPLES / "teststrecke.json")
    project.manifest["versatz"] = [-591, 0, -473]
    project.save(tmp_path / "projekt")
    w = MainWindow(project, auto_preview=False)
    w.install_preview(example_preview)
    w.resize(1366, 728)
    w.show()
    QApplication.processEvents()
    yield w
    w.document.undo.setClean()
    w.close()


def test_uebersicht_statt_leerer_spalte(beispiel):
    w = beispiel
    w.document.select(-1)
    w.category.setCurrentIndex(w.category.findData("object"))
    assert w.overview.isVisible() and not w.properties.isVisible()
    assert w.scope_hint.text().startswith("Nichts ausgewählt")
    text = w.overview.text()
    for titel in ("Aussehen und Name", "Segmentstart", "Boxengasse", "Startaufstellung", "Ideallinie", "SEITENRAUM"):
        assert titel in text, titel
    # ein Klick öffnet die Kategorie, „← Übersicht“ führt zurück
    w.overview.linkActivated.emit("boxengasse")
    assert w.category.currentData() == "boxengasse" and not w.overview.isVisible()
    assert w.overview_back.isVisible() and w.overview_back.text() == "← Übersicht"
    w.overview_back.click()
    assert w.category.currentData() == "object" and w.overview.isVisible()
    # eine Auswahl in der Karte ersetzt die Übersicht wie bisher
    w.document.select(0)
    assert not w.overview.isVisible() and w.properties.isVisible()
    w.category.setCurrentIndex(w.category.findData("drs"))
    assert w.overview_back.text() == "← Ausgewähltes Objekt"


def test_klappliste_in_denselben_gruppen_mit_punkten(beispiel):
    w = beispiel
    schluessel = [w.category.itemData(i) for i in range(w.category.count())]
    erwartet = ["object", "assistenten"] + [k for _u, eintraege in uebersicht_ui.GRUPPEN for k, _t, _s in eintraege]
    assert [k for k in schluessel if k] == erwartet
    assert schluessel.count(None) == len(uebersicht_ui.GRUPPEN)          # ein Trenner vor jeder Gruppe
    eigene = uebersicht_ui.eigene_werte(w.document.project.raw, w.document.project.manifest)
    assert w._markiert == eigene and {"boxengasse", "startaufstellung"} <= eigene
    assert "●" in w.category.toolTip()


def test_eigene_werte_je_kategorie():
    raw = {"boxengasse": {"aktiv": True, "breite": 14}, "drs": {"zonen": [{"erkennung_m": 1}]}, "fahrbahn": {"abschnitte": [{"von_s": 0}]},
           "kurven": {"einzeln": []}, "mittellinie": {"art": "segmente", "glaettung_m": 5}, "x_mode": {"zonen": []},
           "kameras": {"mitfuehren": False}}
    eigene = uebersicht_ui.eigene_werte(raw, {"bauen": {"streckenname": "X"}})
    assert eigene == {"boxengasse", "drs_zonen", "sections", "mittellinie", "kameras", "aussehen"}
    assert uebersicht_ui.eigene_werte({}, {}) == set()
    neu = Project()                                                       # was der Editor jeder Strecke mitgibt, ist kein eigener Wert
    assert uebersicht_ui.eigene_werte(neu.raw, neu.manifest) == set()
    neu.raw["ideallinie"]["randstein_nutzen"] = 0.0
    neu.raw["boxengasse"]["aktiv"] = False
    assert uebersicht_ui.eigene_werte(neu.raw, neu.manifest) == {"ideallinie", "boxengasse"}


def test_uebersicht_ohne_segmentstart_bei_kontrollpunkten(app, point_project):
    w = MainWindow(point_project, auto_preview=False)
    w.show()
    QApplication.processEvents()
    try:
        w.document.select(-1)
        w.category.setCurrentIndex(w.category.findData("object"))
        assert "Segmentstart" not in w.overview.text() and "Startaufstellung" in w.overview.text()
        # Kontrollpunkte: eine Knopfzeile (+ Punkt, Löschen), Segmentknöpfe aus
        lage = {b: w.object_buttons.getItemPosition(w.object_buttons.indexOf(b))[:2] for b in (w.add_button, w.remove_button)}
        assert lage == {w.add_button: (0, 0), w.remove_button: (0, 1)}
        assert not w.arc_button.isVisible() and not w.split_button.isVisible()
        # nach dem Sprachwechsel (Bedienelemente neu aufgebaut) stehen die neuen Knöpfe wieder im Raster
        w.change_language("en")
        QApplication.processEvents()
        assert w.object_buttons.indexOf(w.add_button) >= 0 and w.object_buttons.indexOf(w.remove_button) >= 0
        assert w.add_button.isVisible() and w.add_button.text() == "+ Point"
        assert "Segment start" not in w.overview.text() and "Starting grid" in w.overview.text()
    finally:
        w.document.undo.setClean()
        w.close()


def test_raster_des_baus_ist_die_eine_quelle():
    raw = {"startaufstellung": {"anzahl": 22}, "boxengasse": {"boxen": 11}}
    assert build_grid({}) == 24 and build_grid({"bauen": {"raster": 0}}) == 24 and build_grid({"bauen": {"raster": 26}}) == 26
    gleich = generator_raw(raw, {})
    assert gleich == raw and gleich is not raw
    r26 = generator_raw(raw, {"bauen": {"raster": 26}})
    assert r26["startaufstellung"]["anzahl"] == 26 and r26["boxengasse"]["boxen"] == 13      # wie neue_strecke_tool
    assert raw["startaufstellung"]["anzahl"] == 22                                           # Projekt unverändert


def test_startaufstellung_folgt_dem_raster(beispiel):
    w = beispiel
    assert w.defaults["startaufstellung"]["anzahl"] == 24            # Standard = Autos im Raster (bis 2.12.2026: 22)
    w.category.setCurrentIndex(w.category.findData("startaufstellung"))
    hinweis = w.scope_hint.text()
    assert "Plätze für 24 Autos" in hinweis and "Deine Anzahl 22 ist kleiner als 24 Autos" in hinweis   # Beispiel: 22
    w.document.edit("Raster", lambda raw, meta: meta.setdefault("bauen", {}).__setitem__("raster", 26))
    w.category.setCurrentIndex(w.category.findData("boxengasse"))
    assert "Mit 26 Autos setzt der Bau 13 Boxen." in w.scope_hint.text()
    assert {e[0]: e[2] for e in w.properties.entries}["boxen"] == 13
    w.category.setCurrentIndex(w.category.findData("startaufstellung"))
    assert "Plätze für 26 Autos" in w.scope_hint.text() and "immer 26 Plätze" in w.scope_hint.text()
    assert {e[0]: e[2] for e in w.properties.entries}["anzahl"] == 26
    # Vorschau und Prüfung rechnen wie der Bau, der Prüfschlüssel ändert sich mit dem Raster
    schluessel = w.current_key()
    w.document.undo.undo()
    assert w.current_key() != schluessel


def test_raster_im_baudialog_sofort_im_projekt(beispiel):
    w = beispiel
    d = BuildDialog(w)
    try:
        d.grid_size.setCurrentIndex(d.grid_size.findData(26))
        assert w.document.project.manifest["bauen"]["raster"] == 26
        assert w.document.undo.undoText() == "Starterfeld"                     # ein Schritt, Strg+Z nimmt ihn zurück
        w.document.undo.undo()
        assert not (w.document.project.manifest.get("bauen") or {}).get("raster")
    finally:
        d.close()


def test_ein_wort_fuer_auto(app):
    panel = CrossPanel()
    for feld in (panel.kerb, panel.grass, panel.barrier, panel.kerb_height, panel.sausage_width, panel.negative_width):
        assert feld.specialValueText() == "auto"
    assert panel.road.specialValueText() == "—" and panel.sausage.specialValueText() == "keiner"   # nichts gebaut
    assert panel.runoff.itemText(0) == "auto" and panel.clear_button.text() == "Auf auto zurücksetzen"
    setze_sprache("en")
    assert choice_text("auto") == "auto" and tr("auto") == "auto"              # Kurven einzeln: nicht mehr „automatic“
    setze_sprache("ko")
    assert choice_text("auto") == "자동"


def test_linke_spalte_einzeilig_mit_zwei_knopfzeilen(beispiel):
    w = beispiel
    texte = [w.objects.item(i).text() for i in range(w.objects.count())]
    assert texte and all("\n" not in t for t in texte) and not w.objects.wordWrap()
    assert w.objects.item(0).toolTip() == texte[0]
    lage = {b: w.object_buttons.getItemPosition(w.object_buttons.indexOf(b))[:2]
            for b in (w.add_button, w.arc_button, w.split_button, w.remove_button)}
    assert lage == {w.add_button: (0, 0), w.arc_button: (0, 1), w.split_button: (1, 0), w.remove_button: (1, 1)}
    assert all(b.sizePolicy().horizontalPolicy() == QSizePolicy.Ignored for b in lage)    # passt in schmale Spalten
    # seltene Befehle im Menü Edit und im Kontextmenü eines Segments
    assert w.switch_action.text() == "Gerade ↔ Bogen" and w.convert_action.text() == "In Kontrollpunkte umwandeln"
    menu = w._map_context_menu({"art": "segment", "index": 0}, QPoint(0, 0))
    eintraege = [a.text() for a in menu.actions() if not a.isSeparator()]
    assert {"+ Bogen", "Segment teilen", "Gerade ↔ Bogen", "In Kontrollpunkte umwandeln"} <= set(eintraege)
    menu.deleteLater()


def test_rechte_spalte_bei_1366_breit_genug(beispiel):
    """Bei 1.366 px drückte die Infozeile des Höhenprofils (Mindestbreite 866 px) beide Seitenspalten auf ihr Minimum;
    die rechte Spalte (Inhalt 300 px) lief dann waagerecht über."""
    w = beispiel
    w.set_workspace("strecke")
    QApplication.processEvents()
    assert w.height_page.minimumSizeHint().width() < 600
    assert w.horizontal_split.sizes()[2] >= RIGHT_COLUMN_MIN


def test_bruecken_kategorie(beispiel):
    """Brücken (5.12.2026): Werte des Blocks ``bruecke`` in den Eigenschaften, Änderung landet in der Definition."""
    w = beispiel
    w.category.setCurrentIndex(w.category.findData("bruecke"))
    QApplication.processEvents()
    schluessel = [e[0] for e in w.properties.entries]
    assert schluessel == ["dicke_m", "lichte_hoehe_m", "schulter_m", "verjuengung", "boeschung_grad"]
    namen = [w.properties.item(r, 0).text() for r in range(w.properties.rowCount())]
    assert "Plattendicke · m" in namen and "Lichte Höhe darunter · m" in namen
    zeile = schluessel.index("lichte_hoehe_m")
    w.properties.item(zeile, 1).setText("5")
    w.apply_properties()
    assert w.document.project.raw["bruecke"]["lichte_hoehe_m"] == 5
    assert "bruecke" in uebersicht_ui.eigene_werte(w.document.project.raw)
    assert w.help_anchor() == "bridges"


def test_bruecken_einzeln(app, tmp_path):
    """Werte je Brücke (bruecke.einzeln, 5.12.2026): Liste der Kreuzungen, Eintrag mit x/z, Vorgaben der Kategorie."""
    from mapeditor.adapter import calculate_preview
    from pathlib import Path
    pfad = Path(__file__).resolve().parents[2] / "TEspakete" / "stern" / "projekt"   # nur im Arbeits-Repository
    if not pfad.is_dir():
        pytest.skip("Pentagramm-Projekt fehlt")
    project = Project.open(pfad)
    project.save(tmp_path / "projekt")
    w = MainWindow(project, auto_preview=False)
    try:
        preview = calculate_preview({"raw": generator_raw(project.raw, project.manifest), "basis": str(tmp_path / "projekt"),
                                     "shift": project.manifest.get("versatz") or [0, 0, 0]})
        w.install_preview(preview)
        w.category.setCurrentIndex(w.category.findData("bruecken_einzeln"))
        QApplication.processEvents()
        assert w.section_choice.count() == 5 and w.section_choice.itemText(0).startswith("B1 · ")
        schluessel = [e[0] for e in w.properties.entries]
        assert schluessel == ["name", "dicke_m", "lichte_hoehe_m", "schulter_m", "verjuengung", "boeschung_grad"]
        w.section_choice.setCurrentIndex(2)
        QApplication.processEvents()
        zeile = schluessel.index("schulter_m")
        w.properties.item(zeile, 1).setText("4")
        w.apply_properties()
        e = w.document.project.raw["bruecke"]["einzeln"]
        b3 = sorted(preview["bridges"], key=lambda b: b["s_lower"])[2]
        assert len(e) == 1 and e[0]["schulter_m"] == 4 and abs(e[0]["x"] - b3["position"][0]) < 0.1
        assert "bruecken_einzeln" in uebersicht_ui.eigene_werte(w.document.project.raw)
        assert "bruecke" not in uebersicht_ui.eigene_werte(w.document.project.raw)
        # Wert gleich der Vorgabe entfernt den Eintrag wieder
        w.properties.item(zeile, 1).setText("2")
        w.apply_properties()
        assert "bruecke" not in w.document.project.raw
    finally:
        w.document.undo.setClean()
        w.close()
