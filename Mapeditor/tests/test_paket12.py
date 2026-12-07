"""UX-Paket 12 „Feinschliff“ (3.12.2026, Bewertung am echten Bildschirm): Spielstrecke als Vorgabe (E10), neues
Projekt auf der Spielfläche ohne Reste (E12/E13), Karte bleibt eingepasst (K13), Umgebungsobjekte im Kontextmenü auch
in Track und Bereichswechsel ohne Ausschnittverlust (K14), Ja/Nein als Häkchen (P7), F1 nach dem Fokus (H6),
Boxengasse in der Hilfe (H7), lesbare Namen und Größen (T12/T13), „*“ nur bei Änderungen (V8), Fokusrahmen (V9),
keine kurzzeitigen Meldungen über der Statuszeile (L20), Liste springt nicht (M13)."""

import pytest
from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtWidgets import QApplication

from conftest import EXAMPLES
from mapeditor.build import PlaytestDialog, groesse_text
from mapeditor.project import Project
from mapeditor.ux import help_sections
from mapeditor.window import MainWindow


def pumpen(n=5):
    for _ in range(n):
        QApplication.processEvents()


@pytest.fixture
def strecke(app, example_preview):
    w = MainWindow(Project.open(EXAMPLES / "teststrecke.json"), auto_preview=False)
    w.install_preview(example_preview)
    w.resize(1300, 850)
    w.show()
    pumpen()
    yield w
    w.document.undo.setClean()
    w.close()


def test_vorlage_waehlt_spielstrecke_wenn_das_spiel_da_ist(app):
    from mapeditor.templates import TemplateDialog
    eintrag = {"name": "Austria – Spielberg", "code": "austria", "pfad": "x.erp", "bruecke": False}
    mit = TemplateDialog(game_tracks=lambda: [eintrag], bevorzugt_spiel=True)
    assert mit.kind.currentData() == "spiel"
    ohne = TemplateDialog(game_tracks=lambda: [], bevorzugt_spiel=True)
    assert ohne.kind.currentData() == "tum"
    assert "w_tr_right_m" not in ohne.kind.itemText(ohne.kind.findData("tum"))
    assert "w_tr_right_m" in ohne.kind.itemData(ohne.kind.findData("tum"), Qt.ToolTipRole)
    mit.close()
    ohne.close()


def test_neues_projekt_ohne_reste_und_auf_der_spielflaeche(strecke):
    w = strecke
    w.set_workspace("umgebung")
    w.map.env_model = "eaid://environment_package/core_assets/buildings/tribune_a"
    w.map.centerOn(-1800, 0)                                        # Ausschnitt weit links (wie nach Spielberg)
    w.replace_project(Project())
    w._frischer_start()
    pumpen()
    assert w.arbeitsbereich == "strecke" and w.map.mode == "auswahl" and w.map.env_model is None
    assert w.category.currentData() == "object"
    mitte = w.map.mapToScene(w.map.viewport().rect().center())
    assert abs(mitte.x()) < 50 and abs(mitte.y()) < 50                # Spielfläche ±1.024 m in der Mitte
    assert w.map.ausserhalb_spielflaeche(-1500, 0) and not w.map.ausserhalb_spielflaeche(500, 0)


def test_statuszeile_der_offenen_runde_nach_zustand(app):
    w = MainWindow(Project(), auto_preview=False)
    try:
        assert w._entwurf_text() == "Neue Strecke · oben wählen, wie es losgeht"          # Startbildschirm sichtbar
        w.set_mode("punkte")
        assert w._entwurf_text() == "Neue Strecke · in die Karte klicken, um den ersten Punkt zu setzen"
        w.document.edit("Punkte", lambda raw, meta: raw["mittellinie"].update(punkte=[[0, 0], [200, 0]]))
        assert w._entwurf_text().startswith("Runde noch offen")
    finally:
        w.document.undo.setClean()
        w.close()


def test_eingepasste_karte_bleibt_eingepasst_und_bereichswechsel_haelt_den_ausschnitt(strecke):
    w = strecke
    w.map.fit_track()
    assert w.map._eingepasst
    w.map.zoom_step(2)
    assert not w.map._eingepasst
    w.set_workspace("strecke")
    w.map.centerOn(100, 50)
    massstab = w.map.transform().m11()
    w._karte_nach_bereich(w.map.viewport().width() * 2, QPointF(100, 50))    # Bereich mit anderer Kartenbreite
    pumpen()
    assert w.map.transform().m11() == pytest.approx(massstab)          # kein neues Einpassen nach dem Zoomen
    mitte = w.map.mapToScene(w.map.viewport().rect().center())
    assert abs(mitte.x() - 100) < 5 and abs(mitte.y() - 50) < 5


def test_umgebungsobjekt_im_kontextmenue_auch_in_track(strecke):
    w = strecke
    w.document.project.umgebung = {"schema": 1, "objekte": [
        {"id": "b1", "modell": "eaid://environment_package/core_assets/buildings/tribune_a", "x": 300.0, "z": 300.0}]}
    w.set_workspace("strecke")
    w.set_mode("auswahl")
    w.map.centerOn(300, 300)
    pumpen()
    ziel = w.map.target_at(w.map.mapFromScene(300, 300))
    assert ziel["art"] == "umgebung" and ziel["kennung"] == "b1"


def test_ja_nein_als_haekchen(strecke):
    w = strecke
    w.category.setCurrentIndex(w.category.findData("boxengasse"))
    pumpen()
    zeile = next(r for r, e in enumerate(w.properties.entries) if e[0] == "aktiv")
    item = w.properties.item(zeile, 1)
    assert item.flags() & Qt.ItemIsUserCheckable
    vorher = bool(w.document.project.raw.get("boxengasse", {}).get("aktiv", False))
    item.setCheckState(Qt.Unchecked if vorher else Qt.Checked)        # ein Klick
    pumpen()
    assert bool(w.document.project.raw["boxengasse"]["aktiv"]) is (not vorher)
    w.document.undo.undo()
    assert bool(w.document.project.raw.get("boxengasse", {}).get("aktiv", False)) is vorher


def test_f1_folgt_dem_fokus_vor_der_kategorie(strecke):
    w = strecke
    w.set_workspace("strecke")
    w.category.setCurrentIndex(w.category.findData("boxengasse"))
    assert w.help_anchor() == "pit"
    w.results.setCurrentWidget(w.height_page)
    w.height.setFocus()
    pumpen()
    assert w.help_anchor() == "height"                                # vorher „pit“


def test_hilfe_zur_boxengasse_nennt_diagramm_und_feinabstimmung():
    text = next(s["text"] for s in help_sections() if s["id"] == "pit")
    assert "Feinabstimmung" in text and "Diagramm" in text and "Boxengasse einschalten" in text


def test_lesbare_namen_datum_und_groessen():
    from mapeditor.umgebung_ui import anzeigename
    assert anzeigename({"name": "core_building_commercial_a"}) == "Building commercial A"
    assert anzeigename({"name": "st_spruce_a_01"}) == "Spruce A 01"
    assert anzeigename({"name": "usr_ente", "quelle": "projekt"}) == "ente"
    titel = PlaytestDialog._title({"datum": "2026-12-03T11:57:21+01:00", "name": "b1", "bau_status": "fehlgeschlagen",
                                   "status": "offen"})
    assert titel.startswith("03.12.2026 11:57") and "Spieltest: —" in titel
    assert groesse_text(20_000_000) == "20 MB" and groesse_text(1_500_000_000).startswith("1,5")


def test_masken_schwelle_der_blaetter_nie_ueber_dem_material():
    from mapeditor.ansicht3d import masken_schwelle                   # UX K12: Laub aus der Ferne
    assert masken_schwelle(0.25) == pytest.approx(0.15) and masken_schwelle(0.4) == pytest.approx(0.24)
    assert masken_schwelle(0.1) == pytest.approx(0.1) and masken_schwelle(0.175) == pytest.approx(0.15)
    assert masken_schwelle(None) == pytest.approx(0.3)


def test_masken_stufen_halten_die_laubflaeche_je_mipmap_stufe(tmp_path):
    import numpy as np
    from PIL import Image
    from mapeditor.ansicht3d import MASKEN_STUFEN, masken_schwelle, masken_stufen
    alpha = np.zeros((64, 64), np.uint8)
    alpha[::4, ::4] = 255                                              # einzelne Blätter, 1/16 der Fläche
    bild = Image.new("RGBA", (64, 64), (40, 90, 30, 0))
    bild.putalpha(Image.fromarray(alpha))
    bild.save(tmp_path / "blatt.png")
    stufen = masken_stufen(tmp_path / "blatt.png", 0.25)
    assert len(stufen) == MASKEN_STUFEN and stufen[0] == pytest.approx(0.25)          # nah: wie im Spiel
    assert all(0.02 <= s <= 0.25 for s in stufen) and stufen == sorted(stufen, reverse=True)
    # Stufe 2 (16×16) mittelt 4×4 Texel: jedes hat Alpha 1/16 – mit 0,25 wäre alles Laub weg
    assert stufen[2] <= 0.8 / 16 + 1e-6
    voll = Image.new("RGBA", (32, 32), (40, 90, 30, 255))
    voll.save(tmp_path / "voll.png")
    assert masken_stufen(tmp_path / "voll.png", 0.4) == [0.4] * MASKEN_STUFEN        # deckend: nichts zu tun
    assert masken_stufen(tmp_path / "fehlt.png", 0.3) == [0.3] + [masken_schwelle(0.3)] * (MASKEN_STUFEN - 1)


def test_mipmap_stufe_und_fernschwelle():
    import numpy as np
    from mapeditor.ansicht3d import fern_schwelle, mipmap_stufe, texel_dichte
    quadrat = {"pos": np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], np.float32),
               "uv": np.array([[0, 0], [1, 0], [1, 1], [0, 1]], np.float32), "idx": np.array([0, 1, 2, 0, 2, 3], np.uint32)}
    assert texel_dichte(quadrat, 512, 512) == pytest.approx(512.0)          # 1 m² trägt die ganze Textur
    assert texel_dichte(dict(quadrat, uv=None), 512, 512) is None
    # 512 Texel/m, 1000 px hoch, 62°: in 104 m deckt ein Bildpunkt 64 Texel = Stufe 6; halbe Bildhöhe: Stufe 7
    assert mipmap_stufe(512.0, 104.0, 1000) == pytest.approx(6.0, abs=0.01)
    assert mipmap_stufe(512.0, 104.0, 500) == pytest.approx(7.0, abs=0.01)
    assert mipmap_stufe(None, 104.0, 1000) == 0.0 and mipmap_stufe(512.0, 0.5, 1000) == 0.0
    stufen = [0.25, 0.25, 0.05] + [0.05] * 9
    assert fern_schwelle(stufen, 0.0, 0.25) == pytest.approx(0.15)          # nie über 0,6 × Material
    assert fern_schwelle(stufen, 1.5, 0.25) == pytest.approx(0.15)
    assert fern_schwelle(stufen, 1.8, 0.25) == pytest.approx(0.09)          # linear zwischen den Stufen
    assert fern_schwelle(stufen, 2.0, 0.25) == pytest.approx(0.05) and fern_schwelle(stufen, 99, 0.25) == pytest.approx(0.05)


def test_neue_projekte_lassen_die_ki_auf_den_randstein():
    from mapeditor.project import KI_RANDSTEIN_NEU
    assert Project().raw["ideallinie"]["randstein_nutzen"] == KI_RANDSTEIN_NEU == 0.5     # Issue #8, I8-6
    alt = Project.open(EXAMPLES / "teststrecke.json")
    assert "randstein_nutzen" not in (alt.raw.get("ideallinie") or {})              # bestehende bleiben


def test_stern_nur_bei_aenderungen_und_fokusrahmen(app):
    w = MainWindow(Project(), auto_preview=False)
    try:
        assert "*" not in w.windowTitle()
        w.document.edit("Änderung", lambda raw, meta: raw.update(name="X"))
        assert "*" in w.windowTitle()
        assert "QAbstractItemView:focus" in QApplication.instance().styleSheet()
    finally:
        w.document.undo.setClean()
        w.close()


def test_keine_kurzmeldungen_ueber_der_statuszeile(strecke):
    from pathlib import Path
    quelle = (Path(__file__).resolve().parents[1] / "src" / "mapeditor" / "window.py").read_text(encoding="utf-8")
    assert "statusBar().showMessage(" not in quelle
    strecke.change_language("en")
    try:
        assert strecke.map.notice[0] == "Language: English" and strecke.statusBar().currentMessage() == ""
        assert "Language" not in strecke.status_label.text()              # Stand der Vorschau bleibt lesbar
    finally:
        strecke.change_language("de")


def test_sicherung_steht_in_der_projektzeile_nicht_in_der_statuszeile(app, tmp_path):
    project = Project.open(EXAMPLES / "teststrecke.json")
    project.save(tmp_path / "Projekt")
    w = MainWindow(project, auto_preview=False)
    try:
        w.document.edit("Name", lambda raw, meta: raw.update(name="Geändert"))
        w.status_label.setText("Vorschau aktuell · Länge 4.903 m")           # wie nach der neuen Vorschau
        assert w.autosave()
        assert w.status_label.text() == "Vorschau aktuell · Länge 4.903 m"     # bleibt stehen (vorher überschrieben)
        assert "Sicherungskopie" in w.project_heading.text()
        assert w.save_project()
        assert "Sicherungskopie" not in w.project_heading.text()
    finally:
        w.document.undo.setClean()
        w.close()


def test_speichern_fragt_name_und_ort_und_legt_den_ordner_an(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog, QLineEdit
    from mapeditor.ansicht import settings as app_settings
    app_settings().setValue("speichern/ort", str(tmp_path / "Projekte"))
    gesehen = {}

    def bestaetigen(dialog, neuer_name):
        felder = {f.text(): f for f in dialog.findChildren(QLineEdit)}
        gesehen["felder"] = sorted(felder)
        felder[gesehen["name"]].setText(neuer_name)
        return QDialog.Accepted

    w = MainWindow(Project(), auto_preview=False)
    w.interactive = True
    try:
        w.document.edit("Name", lambda raw, meta: raw.update(name="Monza (Vorlage)"))
        gesehen["name"] = "Monza (Vorlage)"
        monkeypatch.setattr(QDialog, "exec", lambda self: bestaetigen(self, "Mein Monza"))
        assert w.save_project()
        assert gesehen["felder"] == sorted(["Monza (Vorlage)", str(tmp_path / "Projekte")])   # Name und Ort vorbelegt
        assert (tmp_path / "Projekte" / "Mein Monza" / "projekt.json").exists()            # Ordner entsteht selbst
        assert w.document.project.raw["name"] == "Mein Monza"                              # automatischer Name ersetzt
        # ein selbst gewählter Streckenname bleibt, auch wenn der Ordner anders heißt
        w.document.edit("Name", lambda raw, meta: raw.update(name="Meine Strecke"))
        gesehen["name"] = "Meine Strecke"
        monkeypatch.setattr(QDialog, "exec", lambda self: bestaetigen(self, "Ordner B"))
        assert w.save_project(save_as=True)
        assert w.document.project.raw["name"] == "Meine Strecke" and w.document.project.folder.name == "Ordner B"
    finally:
        w.document.undo.setClean()
        w.close()


def test_liste_behaelt_den_rollstand(strecke):
    w = strecke
    w.set_issues([{"id": f"R{i}", "kurz": f"XX-{i:02d}", "level": "Hinweis", "text": f"Hinweis {i}"} for i in range(4)]
                 + [{"id": "GRID_IN_KURVE", "kurz": "SA-01", "level": "Warnung", "text": f"Slot {i}", "s": 10.0 * i}
                    for i in range(1, 4)], {"stufen": ["eingabe"]})
    w.issues.setFixedHeight(60)
    pumpen()
    w.issues.verticalScrollBar().setValue(w.issues.verticalScrollBar().maximum())
    stand = w.issues.verticalScrollBar().value()
    w.render_issues()
    assert w.issues.verticalScrollBar().value() == stand
