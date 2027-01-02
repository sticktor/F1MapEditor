"""Kleinigkeiten aus dem Erstnutzer-Test vom 28.12.2026 (Befunde 10, 11, 19, 21, 23 bis 45; 30.12.2026)."""
import datetime
import math

import numpy as np
import pytest
from PySide6.QtCore import QPoint, QPointF, QRectF, QSettings, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox

from mapeditor import grenzen, i18n, meldungen_ui, schraegbild, umgebung
from mapeditor.adapter import calculate_preview, kleinster_radius
from mapeditor.i18n import setze_sprache, tr, trn
from mapeditor.project import Project, point_xyz
from mapeditor.umgebung_ui import EnvironmentPanel
from mapeditor.window import MainWindow, smooth_range

from conftest import EXAMPLES


def _oval(schritt=8.0, laenge=1600.0):
    """Geschlossene, dicht abgetastete Runde wie bei einer Spielstrecke."""
    r = laenge / (2 * math.pi)
    n = int(laenge / schritt)
    return [[round(r * math.cos(2 * math.pi * i / n), 3), round(0.6 * r * math.sin(2 * math.pi * i / n), 3), 0.0] for i in range(n)]


def _projekt(punkte=None):
    projekt = Project()
    if punkte is not None:
        projekt.raw["mittellinie"] = {"art": "kontrollpunkte", "punkte": punkte}
        projekt.manifest["runde_geschlossen"] = True
    return projekt


@pytest.fixture
def fenster(app):
    offen = []

    def oeffnen(projekt=None, breite=1600, hoehe=900):
        w = MainWindow(projekt or Project.open(EXAMPLES / "teststrecke.json"), auto_preview=False)
        w.resize(breite, hoehe)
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


# ------------------------------------------------------------------ 25: Zahlen und Datum in der Sprache der Oberfläche
def test_zahlen_und_datum_folgen_der_sprache():
    setze_sprache("de")
    assert tr("rotated by {grad:.1f}°", grad=12.5) == "um 12,5° gedreht"
    assert "+3,5 m" in trn(2, "{dy:+.1f} m · {n} point", "{dy:+.1f} m · {n} points", dy=3.5)
    tag = datetime.datetime(2026, 12, 30, 9, 5)
    assert i18n.datum(tag) == "30.12.2026 09:05" and i18n.datum(tag.date(), zeit=False) == "30.12.2026"
    setze_sprache("en")
    assert tr("rotated by {grad:.1f}°", grad=12.5) == "rotated by 12.5°" and i18n.datum(tag) == "2026-12-30 09:05"


def test_dialog_skalieren_zeigt_zahlen_der_sprache(app):
    from mapeditor.skalieren import SkalierenDialog
    for sprache, laenge, faktor in (("en", "5,230 m", "1.100"), ("de", "5.230 m", "1,100")):
        setze_sprache(sprache)
        d = SkalierenDialog(5230.0)
        d.faktor.setValue(1.1)
        assert laenge in [l.text() for l in d.findChildren(QLabel)] and faktor in d.ergebnis.text()
        d.deleteLater()


# ------------------------------------------------------------------ 21: Höhenprofil
def test_flaches_profil_sieht_flach_aus(fenster):
    w = _vorschau(fenster())
    p = w.height
    data = dict(p.preview)
    n = len(data["s"])
    flach = [0.5 * math.sin(i / 9.0) for i in range(n)]
    lo, hi = p._frame_for(data, flach, flach, [])[1:3]
    assert hi - lo == pytest.approx(12.0, abs=1.0)                  # eine Welle von ± 0,5 m füllt nicht mehr das Bild
    p.view = (0.0, data["length"] / 25)                             # hineingezoomt feiner
    lo, hi = p._frame_for(data, flach, flach, [])[1:3]
    assert 1.0 <= hi - lo < 4.0


def test_glaetten_ebnet_eine_kuppe_nicht_gleich_ein():
    weit = [{"index": i, "s": 200.0 * i, "y": 14.0 if i == 5 else 0.0} for i in range(11)]
    assert smooth_range(weit, 0, 10)[5] == pytest.approx(7.0)        # vorher 2,5 m nach einem Klick
    dicht = [{"index": i, "s": 5.0 * i, "y": 1.0 if i % 2 else 0.0} for i in range(101)]
    neu = smooth_range(dicht, 0, 100)
    assert max(abs(neu[i] - 0.5) for i in range(20, 80)) < 0.01      # dichte Punkte: Zittern verschwindet wie bisher


def test_profilwerkzeuge_ueber_die_ziellinie_aendern_nur_die_auswahl(fenster):
    """Auswahl über die Ziellinie: „A→B“ lief über den ganzen Rest der Runde, „Smooth“ änderte nicht gewählte Punkte."""
    w = _vorschau(fenster(_projekt([[p[0], p[1], 5.0 if i % 2 else 0.0] for i, p in enumerate(_oval(80.0))])))
    ordered = sorted(w.height.nodes(), key=lambda n: n["s"])
    gewaehlt = [n["index"] for n in ordered[-2:] + ordered[:3]]
    w.document.select_many(set(gewaehlt), gewaehlt[0])
    reihe, chosen = w._profile_range(w.height)
    assert chosen == gewaehlt and [n["s"] for n in reihe] == sorted(n["s"] for n in reihe)
    vorher = [point_xyz(p)[1] for p in w.document.points]
    w.height_tool("glaetten")
    geaendert = {i for i, p in enumerate(w.document.points) if point_xyz(p)[1] != vorher[i]}
    assert geaendert and geaendert <= set(gewaehlt[1:-1])
    assert "geglättet" in w.height_info.text()                       # sagt, was der Klick bewirkt hat


# ------------------------------------------------------------------ 23, 34: Prüfen
def test_pruefen_meldet_sich_und_gruen_erst_nach_der_vollen_pruefung(fenster):
    w = _vorschau(fenster())
    w.set_issues([], {"stufen": ["eingabe"]}, partial=True)
    assert w.issue_badge.text() == "Noch nicht ganz geprüft" and "#5BD08A" not in w.issue_badge.styleSheet()
    w.analysis_timer.start()                                          # die volle Prüfung kommt noch
    w.render_issues()
    assert w.issue_badge.text() == "Prüfung läuft …" and "läuft noch" in w.issue_summary.text()
    w.analysis_timer.stop()
    ergebnis = {"issues": [], "report": {"stufen": ["eingabe", "generator"]}, "analysis": None}
    w.check_cache[w.current_key()] = ergebnis
    w.request_check()                                                 # gleicher Stand: Ergebnis sofort aus dem Zwischenspeicher
    assert w.issue_badge.text() == "Keine Probleme gefunden" and "#5BD08A" in w.issue_badge.styleSheet()
    assert w.status_label.text().startswith("Prüfung fertig um ") and "geprüft um" in w.issue_summary.text()
    assert "background" in w.issue_summary.styleSheet()                # leuchtet kurz auf
    w.document.edit("x", lambda raw, _m: raw.__setitem__("name", "Neu"))
    assert w.check_time == "" and "geprüft um" not in w.issue_summary.text()


# ------------------------------------------------------------------ 40, 41: Rückfrage, Fenstergröße
def test_rueckfrage_nennt_das_projekt(fenster, monkeypatch):
    w = fenster()
    w.document.edit("x", lambda raw, _m: raw.__setitem__("name", "Mein Ring"))
    gefragt = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: gefragt.append(a[2]) or QMessageBox.Cancel)
    assert not w.confirm_discard()
    assert "„Mein Ring“" in gefragt[0] and "Verlassen" not in gefragt[0]


def test_fenster_merkt_sich_groesse_und_vollbild(fenster):
    """Beim Schließen gemerkt, beim nächsten Start wieder da. (Die genaue Größe passt Qt dem Bildschirm an, der ist im Test nur
    800 × 800 groß; geprüft wird deshalb das Vollbild.)"""
    w = fenster()
    assert not w.restore_window()                                         # erster Start: nichts gemerkt
    w.interactive = True
    w.showMaximized()
    QApplication.processEvents()
    w.document.undo.setClean()
    w.close()
    neu = fenster()
    assert not neu.isMaximized() and neu.restore_window() and neu.isMaximized()
    QSettings().remove("fenster/geometrie")


# ------------------------------------------------------------------ 11: erlaubte Bereiche
def test_unsinnswerte_werden_am_feld_erklaert(fenster):
    w = _vorschau(fenster())
    w.category.setCurrentIndex(w.category.findData("boxengasse"))
    zeile = next(i for i, e in enumerate(w.properties.entries) if e[0] == "breite")
    vorher = w.document.project.raw["boxengasse"].get("breite")
    assert "Erlaubt: 6 bis 40 m" in w.properties.item(zeile, 0).toolTip()
    w.properties.item(zeile, 1).setText("200")
    assert w.document.project.raw["boxengasse"].get("breite") == vorher
    assert not w.field_error.isHidden() and "6 bis 40 m" in w.field_error.text()
    assert w.properties.item(zeile, 1).background().color().red() > 90 and w.properties.item(zeile, 1).text() == "200"
    w.properties.item(zeile, 1).setText("15")
    assert w.document.project.raw["boxengasse"]["breite"] == 15 and w.field_error.isHidden()


def test_bereiche_lassen_die_vorgaben_des_werkzeugkastens_zu(fenster):
    w = _vorschau(fenster())
    for kategorie, werte in w.defaults.items():
        for key, wert in (werte.items() if isinstance(werte, dict) else ()):
            if wert is not None and not isinstance(wert, (dict, list, str)):
                grenzen.pruefen(key, kategorie, wert)
    with pytest.raises(ValueError):
        grenzen.pruefen("breite", "fahrbahn", 1000.0)


def test_vorschlag_nennt_seine_grenzen(app):
    from mapeditor.templates import SuggestionDialog
    d = SuggestionDialog()
    texte = [l.text() for l in d.findChildren(QLabel, "bereich")]
    assert texte == ["4.000 bis 6.000 m", "6 bis 30", "10 bis 100 m"]


# ------------------------------------------------------------------ 19: weiches Ziehen
def test_dichter_punkt_nimmt_die_linie_mit(fenster):
    w = fenster(_projekt(_oval()))
    m, d = w.map, w.document
    assert d.dicht(50) and not fenster(_projekt(_oval(120.0))).document.dicht(3)
    m.zug_radius = 60
    m.scale(4, 4)
    x, _y, z = point_xyz(d.points[50])
    m.centerOn(x, z)
    QApplication.processEvents()
    q = QPointF(*m._to_view()(x, z)).toPoint()
    weg = QPoint(0, int(6 * m.transform().m11()))
    vorher = [point_xyz(p) for p in d.points]
    d.select(50)
    QTest.mousePress(m.viewport(), Qt.LeftButton, Qt.NoModifier, q)
    QTest.mouseMove(m.viewport(), q + weg / 2)
    QTest.mouseMove(m.viewport(), q + weg)
    assert m.weiches_ziehen() and len(m._zug_anteile()) == 15
    rad = QWheelEvent(QPointF(q), QPointF(m.viewport().mapToGlobal(q)), QPoint(0, 0), QPoint(0, 120), Qt.LeftButton, Qt.NoModifier,
                      Qt.ScrollUpdate, False)
    massstab = m.transform().m11()
    QApplication.sendEvent(m.viewport(), rad)                          # Mausrad ändert die Reichweite, nicht den Maßstab
    assert m.zug_radius == 100 and m.transform().m11() == massstab
    QTest.mouseRelease(m.viewport(), Qt.LeftButton, Qt.NoModifier, q + weg)
    wege = [math.dist(a, point_xyz(b)) for a, b in zip(vorher, d.points)]
    assert max(wege) == wege[50] > 4 and wege[49] > 0.9 * wege[50] and wege[56] > 0.3 * wege[50] and wege[70] == 0
    assert all(abs(a - b) < 0.2 * wege[50] for a, b in zip(wege, wege[1:]))      # keine Stufe, also keine Zacke
    d.undo.undo()
    assert [point_xyz(p) for p in d.points] == vorher                 # ein Rückgängig-Schritt
    m.zug_radius = 0                                                  # abgeschaltet: nur der Punkt
    m.drag_index = 50
    assert m._zug_anteile() == {50: 1.0}
    m.drag_index = -1
    QSettings().remove("karte/zugradius")


# ------------------------------------------------------------------ 24, 42: Namen
def test_namen_sind_eindeutig(fenster):
    w = fenster()
    bereiche = [w.bereich_leiste.tabText(i) for i in range(w.bereich_leiste.count())]
    reiter = [w.results.tabText(i).split(" · ")[0] for i in range(w.results.count())]
    assert "Kontrolle" in bereiche and "Auswertung" in reiter and "Auswertung" not in bereiche
    assert w.playtest_action.text() == "Testnotizen" and "startet das Spiel nicht" in w.playtest_action.toolTip()


# ------------------------------------------------------------------ 27, 28: Karte
def test_hinweise_brechen_um_statt_abgeschnitten_zu_werden(fenster):
    w = fenster()
    bild = QPixmap(900, 300)
    maler = QPainter(bild)
    lang = "Klick wählt · " * 20
    r = w.map._chip(maler, 12, 12, lang)
    kurz = w.map._chip(maler, 12, 12, "Auswahl")
    maler.end()
    assert r.right() <= w.map.viewport().width() and r.height() > 1.5 * kurz.height()


def test_rahmenschild_weicht_den_hinweisen_aus(fenster):
    w = fenster()
    m = w.map
    m.fit_play_area()
    QApplication.processEvents()
    bild = QPixmap(m.viewport().size())
    maler = QPainter(bild)
    maler.setFont(m.font())
    ort = lambda schilder: m._rahmenschild(maler, m._to_view(), [0, 0, 0], m.viewport().width(), m.viewport().height(), schilder)
    frei, belegt = ort([]), QRectF(0, 0, m.viewport().width(), 90)
    unten = ort([belegt])
    assert unten is None or unten.y() > 90 and unten != frei
    maler.end()


def test_zielschild_liegt_neben_den_griffen(fenster):
    w = _vorschau(fenster())
    w.category.setCurrentIndex(w.category.findData("boxengasse"))
    m = w.map
    m.fit_track()
    QApplication.processEvents()
    a, b = (QPointF(m.mapFromScene(QPointF(*w.preview[s][0]))) for s in ("left", "right"))
    box = m._finish_box(m.fontMetrics(), a, b)
    assert m.zone_handles() and not any(box.contains(p) for _f, p in m.zone_handles())


def test_zaehler_wird_beim_anklicken_nicht_abgeschnitten(fenster):
    w = fenster()
    w.issue_badge.setText("0 Fehler · 12 Warnungen · 3 Hinweise")
    QApplication.processEvents()
    ruhe = w.issue_badge.sizeHint().width()
    w.issue_badge.setFocus()
    QApplication.processEvents()
    assert w.issue_badge.objectName() == "zaehler" and w.issue_badge.sizeHint().width() == ruhe <= w.issue_badge.width()


# ------------------------------------------------------------------ 29: Eigenschaften folgen
def test_eigenschaften_folgen_dem_klick_auf_einen_punkt(fenster):
    w = fenster(_projekt(_oval(120.0)))
    w.map.fit_track()
    QApplication.processEvents()

    def klick(i):
        p = point_xyz(w.document.points[i])
        QTest.mouseClick(w.map.viewport(), Qt.LeftButton, Qt.NoModifier, QPointF(*w.map._to_view()(p[0], p[2])).toPoint())
    w.category.setCurrentIndex(w.category.findData("fahrbahn"))
    klick(3)
    assert w.document.selected == 3 and w.category.currentData() == "object"
    w.category.setCurrentIndex(w.category.findData("start_ziel"))       # dort setzt der Klick den Stationszeiger
    klick(5)
    assert w.document.selected == 5 and w.category.currentData() == "start_ziel"
    w.category.setCurrentIndex(w.category.findData("randstein"))
    w.document.select(2)                                                # Auswahl aus dem Programm ändert nichts
    assert w.category.currentData() == "randstein"


# ------------------------------------------------------------------ 30, 10, 37: Umgebung
STAND = {"modell": "eaid://x/stand", "name": "main_grandstand", "familie": "", "kategorie": "gebaeude", "groesse_m": [76, 20, 20],
         "aabb_min": [-38.0, 0.0, -10.0], "aabb_max": [38.0, 20.0, 10.0], "vorne_grad": 270.0}
EICHE = {"modell": "eaid://x/oak", "name": "st_oak_a_01", "familie": "", "kategorie": "baum", "groesse_m": [8, 12, 8]}
FAHNE = {"modell": "eaid://x/flag", "name": "flag_a", "familie": "", "kategorie": "flagge", "groesse_m": [1, 6, 1],
         "aabb_min": [-0.5, 0.0, -0.5], "aabb_max": [0.5, 6.0, 0.5]}


def test_bepflanzen_nimmt_keine_tribuene(fenster):
    w = fenster(_projekt(_oval(120.0)))
    w.env_panel.set_catalog({"modelle": [STAND, EICHE]})
    w.set_mode("umgebung")
    w.env_panel.select_models([STAND["modell"]])
    w.set_mode("streuen")
    assert w.env_panel.chosen_models() == [] and "Bäume oder Büsche" in w.map.notice[0]
    w.set_mode("umgebung")
    w.env_panel.select_models([STAND["modell"], EICHE["modell"]])
    w.set_mode("streuen")
    assert w.env_panel.chosen_models() == [EICHE["modell"]]
    w.env_panel.select_models([STAND["modell"]])                          # im Werkzeug bewusst gewählt: bleibt
    w.set_mode("streuen")
    assert w.env_panel.chosen_models() == [STAND["modell"]]


def test_reihe_nimmt_die_breite_des_modells(app):
    panel = EnvironmentPanel()
    panel.set_catalog({"modelle": [STAND, EICHE, FAHNE]})
    assert umgebung.reihen_breite(STAND) == pytest.approx(76) and umgebung.reihen_breite(STAND, 270.0, "laengs") == pytest.approx(20)
    panel.select_models([STAND["modell"]])
    assert panel.row_step.value() == 77
    panel.select_models([FAHNE["modell"]])
    assert panel.row_step.value() == 50                                 # schmale Modelle: Vorgabe wie bisher
    panel.row_step.setValue(12)
    panel.select_models([STAND["modell"]])
    assert panel.row_step.value() == 12                                 # von Hand gesetzt: bleibt
    farbig = [panel.category.itemText(i) for i in range(panel.category.count()) if not panel.category.itemIcon(i).isNull()]
    assert len(farbig) == len(umgebung.KATEGORIEN)                       # Farbpunkte der Liste sind im Filter erklärt


# ------------------------------------------------------------------ 31, 32: Werkzeuge
def test_nachzeichnen_ohne_bild_sagt_warum(fenster):
    w = fenster(_projekt(_oval(120.0)))
    w.set_mode("nachzeichnen")
    assert w.map.mode == "auswahl" and "Bildvorlage" in w.map.notice[0]


def test_ebene_kameras_geht_nach_dem_werkzeug_wieder_aus(fenster):
    w = _vorschau(fenster())

    def wechsel(modus):
        w.set_mode(modus)
        w.category.setCurrentIndex(w.category.findData("kameras" if modus == "kameras" else "object"))
        QApplication.processEvents()
        return w.map.show_cameras
    w.feature_checks["kameras"].setChecked(False)
    assert wechsel("kameras") and not wechsel("auswahl")
    w.feature_checks["kameras"].setChecked(True)                          # selbst eingeschaltet: bleibt an
    assert wechsel("kameras") and wechsel("auswahl")
    w.feature_checks["kameras"].setChecked(False)
    assert wechsel("kameras")
    w.feature_checks["kameras"].setChecked(False)                         # im Werkzeug aus- und wieder eingeschaltet: eigene Wahl
    w.feature_checks["kameras"].setChecked(True)
    assert wechsel("auswahl")
    w.feature_checks["kameras"].setChecked(False)


# ------------------------------------------------------------------ 33: Farben des Assistenten
def test_hohe_energie_ist_nicht_rot(app):
    from strecke import assistent_auslauf
    from mapeditor.assistenten_ui import AssistantCard
    assert not {f.upper() for f in assistent_auslauf.FARBEN.values()} & {"#E5484D", "#F07878"}
    vorschau = {"baender": [{"key": "T1", "farbe": "#FF9F43"}, {"key": "T2", "farbe": "#4CAF50"}]}
    assert AssistantCard._farben({"vorschau": vorschau}) == {"T1": "#FF9F43", "T2": "#4CAF50"}
    assert AssistantCard._farben({"vorschau": {"baender": vorschau["baender"][:1]}}) == {}      # eine Farbe erklärt nichts


# ------------------------------------------------------------------ 35, 39: Bau
def test_baubalken_zeigt_den_ganzen_bau(fenster):
    from mapeditor.build import BuildDialog
    w = _vorschau(fenster())
    d = BuildDialog(w)
    try:
        assert "des Baus" in d.progress.format() and "vorher gespeichert" in tr("Press “Check and build” to start. The project is saved first.")
        d.clock.start()
        d.tick.start()
        d.set_state("building")
        d.on_event({"typ": "phase", "phase": "paket", "titel": "Writing the package", "fortschritt": 0.6, "fortschritt_ende": 0.96})
        assert d.progress.value() == 600
        d._phase_spanne = (600, 960, d.clock.elapsed() - 20_000)            # 20 s später
        d._phase_weiter()
        assert 650 < d.progress.value() < 960
        d._phase_spanne = (600, 960, d.clock.elapsed() - 3_600_000)
        d._phase_weiter()
        assert d.progress.value() < 960                                      # nie über das Ende der Phase hinaus
        d.tick.stop()
    finally:
        d.close()


# ------------------------------------------------------------------ 36: Rat zu jeder Meldung, an der sich etwas ändern lässt
def test_rat_zu_vielen_objekten_und_neuen_regeln():
    for sprache in ("en", "de", "ko"):
        setze_sprache(sprache)
        for regel in ("UMG_VIELE", "UMG_RAGT_IN_STRECKE", "UMG_INEINANDER", "DEF_UNGUELTIG", "GEO_KRUEMMUNG_SPRUNG", "KI_OHNE_BREMSZONE"):
            assert meldungen_ui.was_tun({"id": regel}), (sprache, regel)
    setze_sprache("de")
    assert meldungen_ui.ort({"id": "UMG_INEINANDER", "ort": {"objekt": "o3"}}) == "Objekt o3"


# ------------------------------------------------------------------ 38: Vorschaubilder
def test_dunkle_modelle_werden_in_der_vorschau_aufgehellt():
    dunkel = np.zeros((20, 20, 4), np.uint8)
    dunkel[5:15, 5:15] = (20, 40, 12, 255)
    hell = dunkel.copy()
    hell[5:15, 5:15] = (150, 160, 140, 255)
    neu = schraegbild._aufhellen(dunkel)
    assert neu[10, 10, 1] >= 90 and neu[10, 10, 1] > neu[10, 10, 0] and not neu[0, 0].any()
    assert (schraegbild._aufhellen(hell) == hell).all()


def test_reifenspuren_sind_dunkel_auf_grau(app, tmp_path):
    from mapeditor.aussehen_ui import spuren_auf_asphalt
    bild = QImage(8, 8, QImage.Format_RGBA8888)
    bild.fill(Qt.black)
    bild.setPixelColor(3, 3, Qt.magenta)
    bild.save(str(tmp_path / "spur.png"))
    neu = spuren_auf_asphalt(tmp_path / "spur.png").toImage()
    asphalt, spur = neu.pixelColor(0, 0), neu.pixelColor(3, 3)
    assert asphalt.saturation() < 20 and spur.saturation() < 20 and spur.lightness() < asphalt.lightness() - 40


# ------------------------------------------------------------------ 45: kleinster Radius
def test_kleinster_radius_ohne_ueberschwinger():
    k = np.zeros(400)
    k[100:130] = 1 / 20.0
    k[99], k[100], k[129], k[130] = 1 / 38.0, 1 / 16.0, 1 / 16.8, 1 / 60.0
    assert kleinster_radius(k, 1.0) == pytest.approx(20.0, abs=0.01)
    k[200:223] = 1 / 7.5                                                  # echte enge Haarnadel bleibt
    assert kleinster_radius(k, 1.0) == pytest.approx(7.5, abs=0.01)
