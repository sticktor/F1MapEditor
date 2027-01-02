"""Zweiter Erstnutzer-Test vom 1./2.1.2027 (docs/mapeditor/erstnutzer_test_2027-01-02.md): die in der Nachprüfung bestätigten Befunde."""
import json
import math

import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QMessageBox, QScrollArea, QSlider

from mapeditor import ansicht, ansicht3d, querschnitt, wiederherstellung
from mapeditor.adapter import calculate_preview
from mapeditor.project import Project
from mapeditor.window import MainWindow

from conftest import EXAMPLES


@pytest.fixture
def fenster(app, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "lokal"))
    monkeypatch.setattr(wiederherstellung, "ordner", lambda: tmp_path / "sicherungen")
    offen = []

    def oeffnen(projekt=None):
        w = MainWindow(projekt or Project.open(EXAMPLES / "teststrecke.json"), auto_preview=False)
        w.resize(1600, 900)
        w.show()
        offen.append(w)
        return w
    yield oeffnen
    for w in offen:
        w.document.undo.setClean()
        w.close()


def _vorschau(w):
    w.install_preview(calculate_preview({"raw": w.document.project.raw, "basis": str(w.document.project.basis), "closed": True}))
    QApplication.processEvents()
    return w


def _viereck(seite=400.0, name="Viereck"):
    punkte = [[0, 0, 0], [seite, 0, 0], [seite, seite, 0], [0, seite, 0]]
    return Project({"name": name, "mittellinie": {"art": "kontrollpunkte", "punkte": punkte}},
                   {"schema": 1, "definition": "definition.json", "runde_geschlossen": True})


# ------------------------------------------------------------------ 1: 3D-Ansicht zieht nie um
def test_3d_ansicht_entsteht_am_neuen_ort_neu_und_behaelt_den_blick(fenster, tmp_path):
    pytest.importorskip("PySide6.QtQuick3D")
    from test_ansicht3d import _oval_szene
    _oval_szene(tmp_path)
    w = fenster()
    w.netz_3d = str(tmp_path / "netz.npz")
    w.set_workspace("3d")
    a = w.ansicht_3d
    fenster_des_widgets = a.view.window()
    a.kamera_setzen("frei")
    a.kam.winkel([100, 60, 200], -20, 35)
    a._kamera_anwenden()
    a.station_setzen(700)
    a.tageszeit.setValue(18)
    a._ebene("drs", False)
    a.tempo_wahl.setCurrentIndex(0)
    weg = []
    a.destroyed.connect(lambda: weg.append(True))

    w.open_3d_view()
    b = w.ansicht_3d
    assert b is not a and b.isWindow() and b.isVisible() and not w.platz_3d.isVisible()
    assert a.view.window() is fenster_des_widgets                      # das alte Widget blieb, wo es war: Umhängen stürzt ab
    assert b.kam.pos == pytest.approx([100, 60, 200]) and b.kamera_art == "frei" and b.s == pytest.approx(700)
    assert b.tageszeit.value() == 18 and b.ebenen["drs"] is False and b.tempo == 0.25 and b.tempo_wahl.currentIndex() == 0
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert weg                                                          # und ist danach wirklich weg

    b.close()                                                           # im Bereich 3D kommt die Ansicht zurück an ihren Platz
    QApplication.processEvents()
    c = w.ansicht_3d
    assert w.arbeitsbereich == "3d" and c is not b and c.parent() is w.platz_3d and w.platz_3d.isVisible()
    assert c.kam.pos == pytest.approx([100, 60, 200]) and c.s == pytest.approx(700)
    w.change_language("en")                                             # Sprachwechsel baut sie ebenfalls neu
    QApplication.processEvents()
    if w.ansicht_3d is None:
        w.set_workspace("3d")
    assert w.ansicht_3d.kam.pos == pytest.approx([100, 60, 200])


def test_hauptfenster_schliesst_das_3d_fenster_mit(fenster, tmp_path):
    pytest.importorskip("PySide6.QtQuick3D")
    w = fenster()
    w.open_3d_view()
    a = w.ansicht_3d
    assert a.isVisible()
    w.document.undo.setClean()
    w.close()
    QApplication.processEvents()
    assert not a.isVisible() and not w.isVisible()


# ------------------------------------------------------------------ 16: ganze Strecke ins Bild
@pytest.mark.parametrize("verhaeltnis", [0.6, 1.0, 16 / 9, 3.0])
@pytest.mark.parametrize("gier", [0.0, 35.0, 200.0])
def test_ganze_strecke_liegt_vollstaendig_im_bild(verhaeltnis, gier):
    w = np.linspace(0, 2 * math.pi, 400)
    punkte = np.column_stack([1400 * np.cos(w) + 300, 20 * np.sin(3 * w), 500 * np.sin(w) - 200])
    k = ansicht3d.Kamerafuehrung()
    k.gier = gier
    k.alles_zeigen(punkte, verhaeltnis)
    r = punkte - k.pos
    tiefe = r @ k.vorn
    b = math.tan(math.radians(k.SICHTFELD) / 2)
    x = (r @ k.rechts) / tiefe / (b * verhaeltnis)
    y = (r @ np.cross(k.rechts, k.vorn)) / tiefe / b
    assert tiefe.min() > 0 and abs(x).max() <= 0.861 and abs(y).max() <= 0.861        # 7 % Rand je Seite
    assert max(abs(x).max(), abs(y).max()) == pytest.approx(0.86, abs=0.002)          # und nicht weiter weg als nötig
    assert abs(x.max() + x.min()) < 0.01 and abs(y.max() + y.min()) < 0.01            # in der Bildmitte
    assert k.drehpunkt[1] == pytest.approx((punkte[:, 1].min() + punkte[:, 1].max()) / 2, abs=1e-6)


# ------------------------------------------------------------------ 2 und 3: ungespeicherte Arbeit
def _absturz(w):
    """Was Windows beim Ende des Prozesses tut: Sperre frei. Das Fenster verschwindet ohne closeEvent."""
    w.sitzung.beenden()
    w.hide()


def test_sicherung_wird_beim_oeffnen_angeboten(fenster, tmp_path, monkeypatch):
    projekt = _viereck()
    projekt.save(tmp_path / "Ring")
    w = fenster(projekt)
    w.document.edit("Name", lambda raw, meta: (raw.update(name="Geändert"), meta.update(runde_geschlossen=False)))
    assert w.autosave()
    _absturz(w)
    neu = fenster(Project())
    neu.interactive = True
    fragen = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: fragen.append(a[2]) or QMessageBox.Yes)
    neu.load_project(tmp_path / "Ring")
    assert len(fragen) == 1 and neu.document.project.raw["name"] == "Geändert"
    assert neu.document.project.closed is False                         # auch das Manifest kommt zurück
    assert neu.recovery_path().exists()                                 # gleich wieder gesichert, diesmal von dieser Sitzung
    neu.document.undo.undo()
    assert neu.document.project.raw["name"] == "Viereck" and neu.document.project.closed


def test_zweiter_editor_laesst_die_sicherung_des_ersten_in_ruhe(fenster, tmp_path):
    _viereck().save(tmp_path / "Ring")
    erster, zweiter = fenster(Project.open(tmp_path / "Ring")), fenster(Project.open(tmp_path / "Ring"))
    erster.document.edit("Name", lambda raw, meta: raw.update(name="Geändert"))
    assert erster.autosave()
    assert zweiter.offer_recovery(ask=lambda t: pytest.fail("gehört dem laufenden Editor")) is False
    zweiter.close()
    assert erster.recovery_path().exists()
    zweiter.sitzung.beenden()
    erster.document.undo.setClean()
    erster.close()
    assert not erster.recovery_path().exists()


def test_verworfenes_wird_nicht_wieder_angeboten(fenster, tmp_path, monkeypatch):
    projekt = _viereck()
    projekt.save(tmp_path / "Ring")
    w = fenster(projekt)
    w.document.edit("Name", lambda raw, meta: raw.update(name="Weg damit"))
    assert w.autosave() and w.recovery_path().exists()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Discard)
    assert w.close() and not (tmp_path / "Ring" / wiederherstellung.NAME).exists()


def test_speichern_unter_nimmt_die_sicherung_im_alten_ordner_mit(fenster, tmp_path, monkeypatch):
    projekt = _viereck()
    projekt.save(tmp_path / "A")
    w = fenster(projekt)
    w.document.edit("Name", lambda raw, meta: raw.update(name="B"))
    assert w.autosave() and (tmp_path / "A" / wiederherstellung.NAME).exists()
    monkeypatch.setattr("mapeditor.window.QFileDialog.getExistingDirectory", lambda *a, **k: str(tmp_path / "B"))
    assert w.save_project(save_as=True)
    assert not (tmp_path / "A" / wiederherstellung.NAME).exists() and not (tmp_path / "B" / wiederherstellung.NAME).exists()


def test_nie_gespeicherte_strecke_ueberlebt_den_absturz(fenster):
    w = fenster(Project())
    w.document.edit("Strecke", lambda raw, meta: (raw["mittellinie"].update(punkte=[[0, 0, 0], [300, 0, 0], [300, 300, 0], [0, 300, 0]]),
                                                  raw.update(name="Ministrecke"), meta.update(runde_geschlossen=True)))
    w.document.project.bildvorlage_daten = b"\x89PNG Attrappe"
    assert w.autosave() and w.recovery_path().parent == wiederherstellung.ordner()
    assert "Sicherungskopie" in w.project_heading.text()                # die Projektzeile sagt es auch ohne Ordner
    laufend = fenster(Project())
    assert laufend.offer_lost_work(ask=lambda f: pytest.fail("gehört dem laufenden Editor")) is False
    _absturz(w)

    gefragt = []
    assert laufend.offer_lost_work(ask=lambda f: gefragt.append((f.name, f.projekt)) or "spaeter") is False
    assert gefragt == [("Ministrecke", None)] and w.recovery_path().exists()
    assert laufend.offer_lost_work(ask=lambda f: "ja") is True
    p = laufend.document.project
    assert p.raw["name"] == "Ministrecke" and len(laufend.document.points) == 4 and p.closed and p.folder is None
    assert p.bildvorlage_daten == b"\x89PNG Attrappe"
    assert not laufend.document.undo.isClean() and laufend.recovery_path().exists() and not w.recovery_path().exists()
    laufend.document.undo.setClean()
    laufend.close()                                                     # normales Ende räumt auf
    assert not list(wiederherstellung.ordner().glob("entwurf_*")) and not list(wiederherstellung.ordner().glob("*.lock"))


def test_start_bietet_das_zuletzt_geoeffnete_projekt_an_und_loescht_auf_wunsch(fenster, tmp_path):
    projekt = _viereck()
    projekt.save(tmp_path / "Ring")
    w = fenster(projekt)
    w.document.edit("Name", lambda raw, meta: raw.update(name="Geändert"))
    w.autosave()
    _absturz(w)
    ansicht.remember_project(tmp_path / "Ring")
    neu = fenster(Project())
    assert neu.offer_lost_work(ask=lambda f: "ja" if f.projekt else "nein") is True
    assert neu.document.project.folder == tmp_path / "Ring" and neu.document.project.raw["name"] == "Geändert"
    _absturz(neu)
    dritter = fenster(Project())
    assert dritter.offer_lost_work(ask=lambda f: "nein") is False
    assert not (tmp_path / "Ring" / wiederherstellung.NAME).exists()


def test_alte_sicherungen_stoeren_den_start_nicht(fenster, tmp_path):
    """Bis 1.4.1 blieb die Datei auch nach „Verwerfen“ liegen: beim Start zählt sie nicht, beim Öffnen fragt der Editor einmal."""
    projekt = _viereck()
    projekt.save(tmp_path / "Ring")
    alt = {"zeit": "2026-12-22T17:47:00", "raw": dict(projekt.raw, name="Alt"), "manifest": projekt.manifest, "umgebung": None}
    (tmp_path / "Ring" / wiederherstellung.NAME).write_text(json.dumps(alt), encoding="utf-8")
    assert wiederherstellung.liegengeblieben([tmp_path / "Ring"]) == []
    w = fenster(Project.open(tmp_path / "Ring"))
    texte = []
    assert w.offer_recovery(ask=lambda t: texte.append(t)) is False
    assert "22.12.2026 17:47" in texte[0] and not (tmp_path / "Ring" / wiederherstellung.NAME).exists()


# ------------------------------------------------------------------ 4: Mausrad
def test_mausrad_verstellt_keine_werte_in_der_rechten_spalte(fenster):
    w = _vorschau(fenster())
    geprueft = 0
    for i in range(w.category.count()):
        kategorie = w.category.itemData(i)
        if not kategorie:
            continue
        w.open_category(kategorie)
        QApplication.processEvents()
        for feld in w.findChildren(QComboBox) + w.findChildren(QAbstractSpinBox) + w.findChildren(QSlider):
            eltern = feld.parent()
            while eltern is not None and not isinstance(eltern, QScrollArea):
                eltern = eltern.parent()
            if eltern is None or not feld.isVisible() or not feld.isEnabled():
                continue
            wert = (lambda f=feld: f.currentIndex() if isinstance(f, QComboBox) else f.value())
            vorher = wert()
            w.objects.setFocus()
            for dreh in (-120, 120):
                QTest.wheelEvent(w.windowHandle(), QPointF(feld.mapTo(w, feld.rect().center())), QPoint(0, dreh))
                assert wert() == vorher, (kategorie, feld)
            geprueft += 1
    assert geprueft >= 8


def test_mausrad_wirkt_im_angeklickten_zahlenfeld_aber_nie_in_listen(fenster):
    from mapeditor.eingaben import QComboBox as Liste, QDoubleSpinBox as Zahl
    w = fenster()
    zahl, liste = Zahl(w), Liste(w)
    liste.addItems(["a", "b"])
    for feld, wert in ((zahl, zahl.value), (liste, liste.currentIndex)):
        feld.resize(120, 30)
        feld.show()
        feld.raise_()
        feld.setFocus()
        QApplication.processEvents()
        vorher = wert()
        QTest.wheelEvent(w.windowHandle(), QPointF(feld.mapTo(w, feld.rect().center())), QPoint(0, 120 if feld is zahl else -120))
        assert (wert() != vorher) == (feld is zahl)


def test_alle_oberflaechen_nehmen_die_felder_aus_eingaben():
    from pathlib import Path
    import re
    import mapeditor
    for datei in Path(mapeditor.__file__).parent.glob("*.py"):
        text = datei.read_text(encoding="utf-8")
        for block in re.findall(r"from PySide6\.QtWidgets import (\([^)]*\)|[^\n]*)", text):
            namen = set(re.findall(r"\w+", block)) & {"QComboBox", "QDoubleSpinBox", "QSpinBox", "QSlider"}
            assert not namen or (datei.name, namen) == ("ansicht3d_ui.py", {"QSlider"}), (datei.name, namen)


# ------------------------------------------------------------------ 6: Abschnitte ab Ziel
def test_abschnitt_umrechnung_hin_und_zurueck():
    L, s0 = 5195.2, 120.3                                              # Ziellinie 120,3 m nach dem ersten Punkt
    ab = {"von_s": 0, "bis_s": 1000, "breite": 15}
    assert querschnitt.section_from_finish(ab, s0, L) == (5074.9, 879.7)
    assert querschnitt.section_to_input(ab, {"bis_s": 300.0}, s0, L) == {"bis_s": 420.3}          # nur das Geänderte
    assert querschnitt.section_to_input(ab, {"von_s": 4900.0, "bis_s": 300.0}, s0, L) == {"von_s": 5020.3, "bis_s": 420.3}
    ganz = querschnitt.section_to_input(ab, {"von_s": 0.0, "bis_s": L}, s0, L)
    assert ganz["von_s"] == 0.0 and ganz["bis_s"] >= L and querschnitt.section_from_finish(ganz, s0, L) == (0.0, 5195.2)
    assert querschnitt.section_to_input(ganz, {"bis_s": 300.0}, s0, L) == {"von_s": 120.3, "bis_s": 420.3}      # ganze Runde gekürzt
    assert querschnitt.section_from_finish({"von_s": 1000, "bis_s": s0}, s0, L)[1] == 5195.2                     # endet am Ziel
    with pytest.raises(ValueError, match="5.195 m"):
        querschnitt.section_to_input(ab, {"bis_s": 6000.0}, s0, L)


def test_abschnitte_zeigen_und_nehmen_meter_ab_ziel(fenster):
    w = fenster()
    w.document.edit("Ziel", lambda raw, meta: (raw.setdefault("start_ziel", {}).update(s=150.0), raw["start_ziel"].pop("punkt", None),
                                              raw.setdefault("fahrbahn", {}).pop("abschnitte", None)))
    _vorschau(w)
    laenge, s0 = w._cross_frame()
    w.open_category("sections")
    w.map.station = 500.0
    w.add_section()
    ab = w.document.project.raw["fahrbahn"]["abschnitte"][0]
    assert ab["von_s"] == pytest.approx((500 + s0) % laenge, abs=0.06) and ab["bis_s"] == pytest.approx((600 + s0) % laenge, abs=0.06)
    zeilen = {key: i for i, (key, *_rest) in enumerate(w.properties.entries)}
    assert w.properties.item(zeilen["von_s"], 0).text() == "Von · m ab Ziel"
    assert float(w.properties.item(zeilen["von_s"], 1).text().replace(",", ".")) == pytest.approx(500, abs=0.11)
    assert w.section_choice.currentText() == "1 · 500–600 m"
    w.properties.item(zeilen["von_s"], 1).setText(str(int(laenge) - 200))          # über die Ziellinie hinweg
    w.properties.item(zeilen["bis_s"], 1).setText("300")
    QApplication.processEvents()
    ab = w.document.project.raw["fahrbahn"]["abschnitte"][0]
    assert ab["von_s"] == pytest.approx((int(laenge) - 200 + s0) % laenge, abs=0.06) and ab["bis_s"] == pytest.approx((300 + s0) % laenge, abs=0.06)
    assert "ab Ziel" in w.scope_hint.text() and "Eingabe" not in w.scope_hint.text()


def test_abschnitte_ohne_runde_zaehlen_ab_dem_ersten_punkt(fenster):
    p = _viereck()
    p.manifest["runde_geschlossen"] = False
    p.raw["fahrbahn"] = {"abschnitte": [{"von_s": 10, "bis_s": 60, "breite": 14}]}
    w = fenster(p)
    w.open_category("sections")
    assert w.properties.item(0, 0).text() == "Von · m nach dem ersten Punkt" and w.properties.item(0, 1).text() == "10"


# ------------------------------------------------------------------ 7: Entf in der Liste
def test_entf_loescht_auch_mit_dem_fokus_in_der_punkteliste(fenster):
    w = fenster(Project(_viereck().raw, {"schema": 1, "definition": "definition.json", "runde_geschlossen": False}))
    w.document.edit("Punkt", lambda raw, meta: raw["mittellinie"]["punkte"].append([-100, 200, 0]))
    w.objects.setFocus()
    w.objects.setCurrentRow(2)
    QTest.keyClick(w.objects, Qt.Key_Delete)
    assert len(w.document.points) == 4
    w.objects.item(0).setSelected(True)
    w.objects.item(1).setSelected(True)
    QApplication.processEvents()
    gewaehlt = len(w.document.selected_indices)
    QTest.keyClick(w.objects, Qt.Key_Delete)
    assert gewaehlt >= 2 and len(w.document.points) == 4 - gewaehlt


# ------------------------------------------------------------------ 9 (Teil): Fehlerzeile
def test_fehlerzeile_schiebt_die_tabelle_nicht_weg(fenster):
    w = _vorschau(fenster())
    w.open_category("fahrbahn")
    QApplication.processEvents()
    vorher = w.properties.mapTo(w, QPoint(0, 0))
    zeile = [key for key, *_ in w.properties.entries].index("breite")
    w.properties.item(zeile, 1).setText("-5")
    QApplication.processEvents()
    assert w.field_error.isVisible() and "-5" in w.field_error.text()
    assert w.properties.mapTo(w, QPoint(0, 0)) == vorher and w.field_error.y() > w.properties.y()


# ------------------------------------------------------------------ 15: Fehlerzähler
@pytest.mark.parametrize("bereich", ["3d", "umgebung"])
def test_fehlerzaehler_zeigt_die_pruefliste_in_jedem_bereich(fenster, bereich):
    if bereich == "3d":
        pytest.importorskip("PySide6.QtQuick3D")
    w = fenster()
    w.set_workspace(bereich)
    assert not w.issues.isVisible()
    QTest.mouseClick(w.issue_badge, Qt.LeftButton)
    QApplication.processEvents()
    assert w.issues.isVisible() and w.arbeitsbereich == ("bauen" if bereich == "3d" else bereich)      # Umgebung hat den Reiter selbst


# ------------------------------------------------------------------ 17: Ende des Baus in der Statuszeile
def test_statuszeile_haelt_mit_dem_bau_schritt(fenster):
    from mapeditor.build import BuildDialog
    w = fenster()
    d = BuildDialog(w)
    d.show()                                                            # offen: bis 1.1.2027 blieb der letzte Stand von vorher stehen
    d.on_event({"typ": "phase", "phase": "licht", "titel": "Licht", "fortschritt": 0.23})
    assert "23 %" in w.status_label.text()
    d.on_event({"typ": "phase", "phase": "paket", "titel": "Paket", "fortschritt": 0.9})
    assert "90 %" in w.status_label.text()
    d.close()


# ------------------------------------------------------------------ 18: Bodenbewuchs
def test_bodenbewuchs_meldet_sich_beim_einschalten(fenster):
    w = fenster()
    assert w.document.project.umgebung is None
    w.document.terrain_place("huegel", 100.0, 100.0)
    assert w.document.project.umgebung["bodenbewuchs"] is True and "Bodenbewuchs" in w.map.notice[0]
    w.map.notice = None
    w.document.terrain_place("huegel", 300.0, 100.0)
    assert w.map.notice is None                                         # nur beim ersten Mal
    w.document.undo.undo()
    w.document.undo.undo()
    w.document.env_set_ground_cover(True)
    assert w.document.project.umgebung["bodenbewuchs"] is True and w.map.notice is None      # selbst angehakt: keine Meldung


# ------------------------------------------------------------------ 10: Original in Farbflächen
def test_3d_sagt_dass_das_original_nur_in_farben_erscheint(fenster):
    pytest.importorskip("PySide6.QtQuick3D")
    w = fenster()
    w.open_3d_view()
    a = w.ansicht_3d
    a._hinweis_text()
    assert "Originalstrecke" not in a.hinweis.text()
    a.original = {"vierecke": [], "hoehe": None, "arten": set()}
    a._hinweis_text()
    assert "Die Originalstrecke erscheint hier in einfachen Farben" in a.hinweis.text()


# ------------------------------------------------------------------ 28: Kästchen und Pfeile
def _hellster(bild, x0, x1, y0, y1):
    return max(bild.pixelColor(x, y).lightness() for x in range(x0, x1) for y in range(y0, y1))


def test_leere_kaestchen_und_pfeile_sind_zu_sehen(fenster):
    w = fenster()
    kasten = QCheckBox("", w)
    kasten.resize(30, 24)
    kasten.show()
    QApplication.processEvents()
    grund = w.palette().window().color().lightness()
    assert _hellster(kasten.grab().toImage(), 0, 18, 0, 24) > grund + 60           # vorher dunkler als der Grund
    w.open_category("assistenten")
    koepfe = [k.text() for k in w.assistant_panel.koepfe.values()]
    assert all(t[0] in "▸▾" for t in koepfe) and any(t.startswith("▾") for t in koepfe)
    assert all(k.icon().isNull() for k in w.assistant_panel.koepfe.values())
