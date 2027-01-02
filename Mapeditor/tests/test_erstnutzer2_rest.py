"""Zweiter Erstnutzer-Test vom 1./2.1.2027 (docs/mapeditor/erstnutzer_test_2027-01-02.md): die übrigen 25 Befunde, je einer oder zwei Tests."""
import json
import math
import re
import sys

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSettings, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu

from mapeditor import ansicht3d, assistenten, build, meldungen_ui, traeger, umgebung, wartezeit
from mapeditor.adapter import FORTSCHRITT, ProcessJob, calculate_preview
from mapeditor.i18n import TABELLE, lade_tabelle, setze_sprache
from mapeditor.project import Project
from mapeditor.umgebung_ui import EnvironmentPanel, streckenname
from mapeditor.ux import HelpDialog, NextStepsBar
from mapeditor.window import MainWindow

from conftest import EXAMPLES
from test_adapter import wait_until
from test_umgebung import choose_model, click_map, drag_map, pixel

TRIBUENE = "eaid://environment_package/tracks/silverstone/objects/idf/sil_building_grandstand_c"
BAUM = "eaid://environment_package/core_assets/speedtree/idf/st_oak/st_oak_a_05"
BANK = "eaid://environment_package/core_assets/objects/idf/dressing/core_dressing_bench_a"


def _eintrag(modell, kategorie, halb, **mehr):
    x, y, z = halb
    return dict({"modell": modell, "name": modell.rsplit("/", 1)[-1], "familie": "", "kategorie": kategorie, "groesse_m": [2 * x, y, 2 * z],
                 "radius_m": math.hypot(x, z), "aabb_min": [-x, 0.0, -z], "aabb_max": [x, y, z], "quelle": "x"}, **mehr)


KATALOG = {"schema": 2, "modelle": [_eintrag(TRIBUENE, "gebaeude", (40, 12, 15), strecke="silverstone"), _eintrag(BAUM, "baum", (4, 12, 4)),
                                    _eintrag(BANK, "moebel", (1, 1, 0.5)), _eintrag("eaid://x/tracks/singapore/sin_haus", "gebaeude", (8, 9, 8),
                                                                                   strecke="singapore")]}


@pytest.fixture
def fenster(app, point_project):
    w = MainWindow(point_project, auto_preview=False)
    w.resize(1600, 900)
    w.show()
    w.set_env_catalog(KATALOG)
    w.map.fit_track()
    QTest.qWait(20)
    yield w
    w.document.undo.setClean()
    w.close()


def _objekt(kennung, modell, x, z, grad=0.0, **mehr):
    return dict({"id": kennung, "modell": modell, "x": x, "z": z, "hoehe_m": 0.0, "drehung_grad": grad, "skala": 1.0, "gruppe": ""}, **mehr)


def _maus(w, x, z):
    """Maus auf einen Kartenpunkt; erst daneben, sonst schickt QTest nach dem vorigen Test an derselben Stelle nichts."""
    for dx in (9, 0):
        QTest.mouseMove(w.map.viewport(), pixel(w, x + dx, z))
        QApplication.processEvents()


def _wald(w):
    """Bäume alle 12 m um (100, 100), dazu eine Bank mitten darin."""
    baeume = [_objekt(f"b{i}{k}", BAUM, 40.0 + 12 * i, 64.0 + 12 * k) for i in range(11) for k in range(7)]
    w.document.env_add(baeume + [_objekt("bank", BANK, 104.0, 102.0)], select=False)
    return baeume


# ------------------------------------------------------------------ 11: setzen ersetzt, was darunter steht
def test_verdeckt_regeln():
    index = umgebung.katalog_index(KATALOG)
    neu = _objekt("n", TRIBUENE, 0, 0, 90)                       # 30 m breit (x), 80 m tief (z)
    baeume = [_objekt("mitte", BAUM, 0, 0), _objekt("rand", BAUM, 15.8, 0), _objekt("daneben", BAUM, 17, 0), _objekt("ecke", BAUM, 14, 39)]
    assert umgebung.verdeckt([neu], baeume, index) == {"mitte", "rand", "ecke"}
    andere = [_objekt("gleich", TRIBUENE, 0, 0, 90), _objekt("halb", TRIBUENE, 0, 39, 90), _objekt("drittel", TRIBUENE, 0, 55, 90),
              _objekt("bank", BANK, 3, 3), _objekt("tor", TRIBUENE, 0, 0, 90, ueber_fahrbahn=True)]
    assert umgebung.verdeckt([neu], andere, index) == {"gleich", "halb", "bank"}            # ein Tor über der Bahn bleibt immer
    assert umgebung.verdeckt([_objekt("n", BANK, 0, 0)], [neu], index) == set()               # Bank in der Tribüne: beides bleibt
    assert umgebung.verdeckt([_objekt("n", BAUM, 0.5, 0)], baeume + [neu], index) == {"mitte"}    # zweiter Klick auf denselben Baum
    assert umgebung.verdeckt([_objekt("n", "eaid://x/unbekannt", 0, 0)], baeume, index) == set()
    assert umgebung.ueberdeckung([(0, 0), (2, 0), (2, 2), (0, 2)], [(3, 1), (1, 1), (1, 3), (3, 3)]) == pytest.approx(1.0)


def test_klick_im_wald_setzt_die_tribuene_und_nimmt_die_baeume_darunter_weg(fenster):
    w = fenster
    baeume = _wald(w)
    w.set_mode("umgebung")
    choose_model(w, TRIBUENE)
    assert not w.env_panel.overlap_box.isChecked()                                            # Vorgabe: ersetzen
    schritte = w.document.undo.count()
    _maus(w, 100, 100)
    kandidat = w.map.env_candidate()                                                          # Vorschau unter der Maus
    assert len(kandidat["ersetzt"]) > 10 and "bank" in kandidat["ersetzt"]
    assert f"ersetzt {len(kandidat['ersetzt'])} Objekte (rot)" in w.map._env_hint() and "Esc" in w.map._env_hint()
    click_map(w, 100, 100)
    tribuenen = [o for o in w.document.env_objects if o["modell"] == TRIBUENE]
    assert len(tribuenen) == 1 and w.document.env_selected == {tribuenen[0]["id"]}
    ersetzt = len(baeume) + 1 - (len(w.document.env_objects) - 1)
    assert ersetzt == len(kandidat["ersetzt"]) and f"{ersetzt} Objekte darunter ersetzt" in w.status_label.text()
    ecken = umgebung.grundriss(tribuenen[0], w.map.env_index)
    assert not any(umgebung.im_grundriss(ecken, o["x"], o["z"]) for o in w.document.env_objects if o["modell"] == BAUM)
    assert w.document.undo.count() == schritte + 1
    w.document.undo.undo()                                                                    # ein Schritt bringt den Wald zurück
    assert len(w.document.env_objects) == len(baeume) + 1


def test_schalter_ueberlappen_laesst_alles_stehen_und_bleibt_gemerkt(fenster):
    w = fenster
    baeume = _wald(w)
    w.set_mode("umgebung")
    choose_model(w, TRIBUENE)
    w.env_panel.overlap_box.setChecked(True)
    _maus(w, 100, 100)
    assert w.map.env_overlap and w.map.env_candidate()["ersetzt"] == set() and "rot" not in w.map._env_hint()
    click_map(w, 100, 100)
    assert len(w.document.env_objects) == len(baeume) + 2
    neu = MainWindow(Project(), auto_preview=False)
    assert neu.env_panel.overlap_box.isChecked() and neu.map.env_overlap
    neu.close()


def test_mit_modell_setzen_ziehen_doppelklick_und_esc(fenster):
    w = fenster
    w.set_mode("umgebung")
    choose_model(w, BANK)
    click_map(w, 60, 60)
    erste = w.document.env_objects[0]["id"]
    choose_model(w, TRIBUENE)
    click_map(w, 60, 90)                                                 # Bank 30 m daneben bleibt
    tribuene = next(o["id"] for o in w.document.env_objects if o["modell"] == TRIBUENE)
    assert len(w.document.env_objects) == 2 and w.document.env_selected == {tribuene}
    drag_map(w, (70, 92), (120, 102))                                    # das gewählte Objekt lässt sich weiter ziehen
    o = w.document.env_object(tribuene)
    assert len(w.document.env_objects) == 2 and o["x"] == pytest.approx(110, abs=2) and o["z"] == pytest.approx(100, abs=2)
    choose_model(w, BANK)
    click_map(w, 112, 101)                                               # Klick auf die gewählte Tribüne setzt die Bank hinein
    assert len(w.document.env_objects) == 3 and w.document.env_object(tribuene) is not None
    QTest.mouseDClick(w.map.viewport(), Qt.LeftButton, Qt.NoModifier, pixel(w, 20, 20))
    assert len(w.document.env_objects) == 3 + 0                          # nur der Doppelklick selbst setzt nicht
    QTest.keyClick(w.map, Qt.Key_Escape)
    click_map(w, 60, 60)
    assert w.document.env_selected == {erste} and len(w.document.env_objects) == 3


def test_verrutschter_klick_schiebt_nicht_den_gewaehlten_wald(fenster):
    w = fenster
    baeume = _wald(w)
    w.document.env_select({o["id"] for o in baeume})                      # so lässt „Bepflanzen“ den Wald zurück
    w.set_mode("umgebung")
    choose_model(w, TRIBUENE)
    drag_map(w, (100, 100), (112, 104))
    tribuene = [o for o in w.document.env_objects if o["modell"] == TRIBUENE]
    assert len(tribuene) == 1 and tribuene[0]["x"] == pytest.approx(100, abs=2)
    lagen = {o["id"]: (o["x"], o["z"]) for o in baeume}
    assert all(lagen[o["id"]] == (o["x"], o["z"]) for o in w.document.env_objects if o["id"] in lagen)


def test_reihe_ersetzt_ebenso(fenster, example_preview):
    w = fenster
    w.document.project = Project.open(EXAMPLES / "teststrecke.json")
    w.install_preview(calculate_preview({"raw": w.document.project.raw, "basis": str(w.document.project.basis), "closed": True}))
    werte = {"von_s": 0.0, "bis_s": 200.0, "schritt_m": 100.0, "seite": "links", "abstand_m": 20.0, "ausrichtung": "strecke", "gruppe": ""}
    w.env_panel.select_models([TRIBUENE])
    w._env_row(werte)
    plaetze = [(o["x"], o["z"]) for o in w.document.env_objects]
    w.document.undo.undo()
    w.document.env_add([_objekt(f"b{n}", BAUM, x, z) for n, (x, z) in enumerate(plaetze)], select=False)
    w._env_row(werte)
    assert all(o["modell"] == TRIBUENE for o in w.document.env_objects) and len(w.document.env_objects) == len(plaetze) >= 2
    assert f"{len(plaetze)} Objekte darunter wurden ersetzt" in w.status_label.text()


# ------------------------------------------------------------------ 8: Boxengasse und DRS in „Nächste Schritte“
def test_naechste_schritte_fuehren_durch_boxengasse_und_drs(app, monkeypatch):
    assert [k for k, *_ in NextStepsBar.SCHRITTE] == ["auslauf", "box", "kulisse", "3d", "bauen"]
    w = MainWindow(Project(), auto_preview=False)
    geoeffnet = []
    monkeypatch.setattr(w, "open_assistants", geoeffnet.append)
    monkeypatch.setattr(w, "_assistant_preview", lambda aid: None)
    assert w.document.project.raw["boxengasse"] == {"aktiv": True} and w._steps_done()["box"] is False     # steht in jeder neuen Strecke
    w._step_chosen("box")
    w.document.edit("Gasse", lambda raw, _m: raw["boxengasse"].update(seite="links"))
    assert w._steps_done()["box"] == "halb"
    w.next_steps.update_state(5000, w._steps_done())
    assert w.next_steps._texte["box"][0] == "Jetzt die DRS-Zonen"
    w._step_chosen("box")
    w.document.edit("DRS", lambda raw, _m: raw.update(drs={"zonen": [{"erkennung_m": 1, "aktivierung_m": 2, "ende_m": 3}]}))
    assert w._steps_done()["box"] is True and geoeffnet == ["boxengasse", "drs"]
    w.document.undo.setClean()
    w.close()


# ------------------------------------------------------------------ 9: nichts wandert unter der Maus
def test_gelaendeknoepfe_behalten_ihren_platz(fenster):
    w = fenster
    w.set_workspace("umgebung")
    w.set_mode("umgebung")
    w.document.env_add([_objekt("t", TRIBUENE, 50, 50)], select=False)
    QApplication.processEvents()
    lage = lambda: [k.mapTo(w, QPoint(0, 0)) for k in (w.env_panel.hill_button, w.env_panel.brush_button)]
    vorher = lage()
    w.document.env_select({"t"}, "t")                                    # Auswahlfelder klappen auf
    QApplication.processEvents()
    assert lage() == vorher
    w.env_panel.hill_button.click()                                      # Höhe und Radius klappen auf
    QApplication.processEvents()
    assert lage() == vorher and not w.env_panel.terrain_fields.isHidden()


def test_pause_und_abspielen_sind_gleich_breit(app, tmp_path):
    pytest.importorskip("PySide6.QtQuick3D")
    from PySide6.QtWidgets import QToolBar
    w = MainWindow(Project(), auto_preview=False)
    w.show()
    w.set_workspace("3d")
    a = w.ansicht_3d
    knopf = next(leiste.widgetForAction(a.abspielen) for leiste in a.findChildren(QToolBar) if leiste.widgetForAction(a.abspielen))
    breiten = set()
    for text in ("Pause", "Abspielen"):
        a.abspielen.setText(text)
        QApplication.processEvents()
        breiten.add(knopf.width())
        assert knopf.sizeHint().width() <= knopf.width()
    assert len(breiten) == 1
    w.close()


# ------------------------------------------------------------------ 12: Wartezeiten
def test_restzeit_aus_frueheren_laeufen():
    assert wartezeit.schaetzen("fahrlinie", 5.0) is None and wartezeit.zusatz(7, None) == "0:07 (meist 10 bis 50 Sekunden)"
    wartezeit.merken("fahrlinie", 20.0, 5.0)
    assert wartezeit.schaetzen("fahrlinie", 5.0) == pytest.approx(20.0) and wartezeit.schaetzen("fahrlinie", 2.5) == pytest.approx(10.0)
    wartezeit.merken("fahrlinie", 30.0, 5.0)
    assert 25.0 < wartezeit.schaetzen("fahrlinie", 5.0) < 30.0                                # das Neueste zählt mehr
    assert wartezeit.zusatz(0, 42.0) == "noch etwa 0:45" and wartezeit.zusatz(38, 42.0) == "noch etwa 0:04"
    assert wartezeit.zusatz(41, 42.0) == "gleich fertig" and wartezeit.zusatz(90, 42.0) == "1:30, länger als beim letzten Mal"
    werte = [wartezeit.anteil(t, 40.0) for t in range(0, 400, 4)]
    assert werte == sorted(werte) and werte[0] == 0.0 and werte[-1] < 1.0


def test_fahrlinie_zeigt_restzeit_auf_der_karte_und_im_wartenden_assistenten(fenster, monkeypatch):
    w = fenster
    w._analysis_dauer = 30.0
    w._assistant_wartend = "auslauf"
    w._analysis_anzeige(10.0)
    assert "noch etwa 0:20" in w.map.analysis_note and w.map.analysis_share == pytest.approx(1 / 3)
    karte = w.assistant_panel.karte("auslauf")
    assert karte.status.text() == "Warte auf die Ideallinie … noch etwa 0:20" and not karte.wait_bar.isHidden() and karte.wait_bar.value() == 33
    karte.zeige_fehler("x")
    assert karte.wait_bar.isHidden()
    w._assistant_wartend = None
    w._stop_analysis()
    assert w.map.analysis_share is None


def test_arbeiter_meldet_fortschritt_ohne_die_antwort_zu_stoeren(app, tmp_path):
    skript = tmp_path / "arbeiter.py"
    skript.write_text("import sys, time\n"
                      f"for a in (0.1, 0.5, 0.95):\n    print('{FORTSCHRITT}%.2f' % a, file=sys.stderr, flush=True); time.sleep(0.05)\n"
                      "print('Warnung', file=sys.stderr)\nprint('{\"ok\": 1}')\n", encoding="utf-8")
    job, anteile, ausgabe, fertig = ProcessJob(), [], [], []
    job.progress.connect(anteile.append)
    job.output.connect(ausgabe.append)
    job.done.connect(lambda code, text: fertig.append((code, text)))
    from PySide6.QtCore import QProcess
    job.process.setProcessChannelMode(QProcess.SeparateChannels)
    job.start([sys.executable, str(skript)])
    wait_until(lambda: fertig)
    assert anteile == [0.1, 0.5, 0.95] and json.loads(fertig[0][1]) == {"ok": 1}
    assert "fortschritt" not in "".join(ausgabe) and "Warnung" in job.diagnose and "fortschritt" not in job.diagnose


def test_katalog_zeigt_balken_mit_restzeit(app):
    panel = EnvironmentPanel()
    panel.resize(900, 500)
    panel.show()
    panel.show_loading("Katalog wird geladen …")
    assert panel.load_bar.isHidden()
    panel.show_progress(0.42, "noch etwa 0:20")
    assert not panel.load_bar.isHidden() and panel.load_bar.value() == 42 and "noch etwa 0:20" in panel.load_bar.text()
    assert panel.load_bar.geometry().top() > panel.list_note.geometry().top()
    panel.set_catalog(KATALOG)
    assert panel.load_bar.isHidden()


# ------------------------------------------------------------------ 13, 14: Meldungen sagen, was los ist
@pytest.mark.parametrize("text, ist, soll, titel", [
    ("Track width 11.5 m at 300 m (FIA ≥ 12 m)", 11.5, 12.0, "Strecke nur 11,5 m breit (FIA mindestens 12 m)"),
    ("Grid only 12.0 m wide (FIA ≥ 15 m up to the first corner)", 12.0, 15.0, "Startaufstellung nur 12 m breit (FIA mindestens 15 m)"),
    ("Track length 7600 m (FIA 3.5–7 km)", 7600.0, "3500–7000 m", "Rundenlänge 7.600 m (FIA 3.500–7.000 m)"),
    ("Straight of 2400 m from 10 m (FIA ≤ 2000 m)", 2400.0, 2000.0, "Gerade von 2.400 m (FIA höchstens 2.000 m)"),
    ("Banking 15.0° at 900 m (FIA ≤ 5.7°)", 15.0, 5.7, "Querneigung 15° (FIA höchstens 5,7°)"),
    ("Gradient at start/finish 3.4 % (FIA ≤ 2 %)", 3.4, 2.0, "Steigung an Start/Ziel 3,4 % (FIA höchstens 2 %)")])
def test_fia_zeile_nennt_den_wert(text, ist, soll, titel):
    meldung = {"id": "FIA_KENNWERT", "kurz": "FI-01", "level": "Hinweis", "text": text, "ist": ist, "soll": soll}
    assert titel in meldungen_ui.zeile(meldung) and meldungen_ui.was_tun(meldung)
    assert "FIA-Grade-1-Kennwerten" in meldungen_ui.titel(dict(meldung, gruppe=[meldung] * 5))      # Sammelzeile: allgemein


def test_strecke_ausserhalb_sagt_wie_weit_und_auf_welcher_seite():
    from mapeditor.adapter import toolkit_path
    sys.path.insert(0, str(toolkit_path(None)))
    from strecke import pruefregeln
    def pruefen(v, ecken):
        x0, x1, z0, z1 = ecken
        netz, m = {"vertices": np.array([[x0, 0, z0], [x1, 0, z0], [x1, 0, z1], [x0, 0, z1]], float)}, []
        pruefregeln._lage_pruefen(netz, np.asarray(v, float), m)
        return m
    ecken = (-1183.0, 696.0, -1559.0, 300.0)                                                   # 1.879 m breit und tief
    fehler = next(m for m in pruefen([0, 0, 0], ecken) if m["id"] == "LAGE_AUSSERHALB_LOCH")
    setze_sprache("de")
    html = meldungen_ui.detail_html(dict(fehler, level="Fehler"))
    assert "links um 263 m und oben um 551 m" in html and "Ist / Soll" not in html and "versatz" not in html.lower()
    danach = pruefen(fehler["versatz_vorschlag"], ecken)
    assert not [m for m in danach if m["id"] in ("LAGE_AUSSERHALB_LOCH", "LAGE_AUSSERHALB_AO")]   # vorher blieb eine Warnung stehen


# ------------------------------------------------------------------ 19, 20: Rechtsklick
def test_rechtsklick_auf_einen_punkt_meint_den_punkt(fenster):
    w = fenster

    def ziel(auswahl, versatz):
        """Was liegt ``versatz`` Pixel rechts von Punkt 1, wenn darüber das Schild einer Zone liegt?"""
        w.document.select_many(auswahl)
        punkt = w.map.object_positions()[1]
        stelle = QPointF(pixel(w, punkt[0], punkt[2]))
        w.map.zones = [{"art": "xmode", "index": 0, "auto": True, "label": "Straight Mode 1", "_anchor": stelle,
                        "_schild": QRectF(stelle.x() - 30, stelle.y() - 12, 120, 24)}]
        return w.map.target_at(stelle + QPointF(versatz, 0))
    assert ziel(set(), 0)["art"] == "punkt" and ziel(set(), 0)["index"] == 1          # genau getroffen
    assert ziel(set(), 11)["art"] == "zone" and ziel({1}, 11)["art"] == "punkt"       # knapp daneben: nur ein gewählter Punkt geht vor
    assert ziel({1}, 60)["zone"] == ("xmode", 0)


def test_liste_hat_dasselbe_kontextmenue_wie_die_karte(fenster):
    w = fenster
    w.set_workspace("strecke")
    w.document.select_many({0, 1, 2}, 0)
    liste = w.objects
    QApplication.processEvents()
    mitte = liste.visualItemRect(liste.item(1)).center()
    QTest.mousePress(liste.viewport(), Qt.RightButton, Qt.NoModifier, mitte)
    assert w.document.selected_indices == {0, 1, 2}                        # Rechtsklick in die Auswahl lässt sie stehen
    liste.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Mouse, mitte, liste.viewport().mapToGlobal(mitte)))
    texte = [a.text().partition("\t")[0] for a in w.object_menu.actions()]
    karte = w._map_context_menu({"art": "punkt", "index": 1, "punkt_szene": None}, None)
    assert texte == [a.text().partition("\t")[0] for a in karte.actions()] and "Auf Linie ausrichten" in texte
    w.object_menu.close()
    unten = liste.visualItemRect(liste.item(3)).center()
    QTest.mousePress(liste.viewport(), Qt.RightButton, Qt.NoModifier, unten)
    assert w.document.selected_indices == {3}


# ------------------------------------------------------------------ 21, 22, 23, 25, 26, 27: Schreibweisen
def test_dezimalkomma_in_hoehenlegende_und_3d(app):
    from mapeditor import hoehenfarbe
    assert hoehenfarbe.beschriftung("hoehe", 0.0, 14.04) == ("+14,0 m", "+0,0 m")
    setze_sprache("en")
    assert hoehenfarbe.beschriftung("hoehe", 0.0, 14.04) == ("+14.0 m", "+0.0 m")


def test_pruefen_heisst_ueberall_strg_enter(fenster):
    from mapeditor.ux import menu_shortcuts, shortcuts_html
    eintraege = dict((pfad, taste) for taste, pfad in menu_shortcuts(fenster))
    pfad = next(p for p in eintraege if p.endswith("Aktuellen Entwurf prüfen"))
    html = shortcuts_html([(eintraege[pfad], pfad)])
    assert "Strg+Enter" in html and "Return" not in html and "Eingabe" not in html
    aktion = next(a for m in fenster.menuBar().actions() for a in m.menu().actions() if a.text().startswith("Aktuellen Entwurf prüfen"))
    assert aktion.text().endswith("\tStrg+Enter") and aktion.shortcut().toString() == "Ctrl+Return"


def test_streckennamen_sind_ueberall_dieselben(app):
    from mapeditor.aussehen_ui import LookPanel
    assert [traeger.track_name(s) for s in ("singapore", "losail", "jeddah", "mexico")] == ["Singapur", "Lusail", "Dschidda", "Mexiko-Stadt"]
    assert traeger.base_label("spiel:singapore") == "Singapur" == streckenname("singapore")
    assert LookPanel._strecken_name("losail", {"aliase": ["losail", "type4"], "name": "Losail"}) == "Lusail"
    assert LookPanel._strecken_name("baku", {"aliase": ["baku", "brazil", "jeddah", "texas"]}) == "Baku / Interlagos (+2)"
    panel = EnvironmentPanel()
    panel.set_catalog(KATALOG)
    assert "Strecke: Singapur" in [panel.source.itemText(i) for i in range(panel.source.count())]
    for suche in ("Singapur", "singapore"):                               # die Suche findet beide Schreibweisen
        panel.search.setText(suche)
        assert panel.list.count() == 1
    # gleiche Namen in der Vorlagenliste (Land – Strecke), die aus dem Werkzeugkasten kommt
    from mapeditor.adapter import toolkit_path
    sys.path.insert(0, str(toolkit_path(None)))
    from strecke.spielimport import NAMEN
    for code, vorlage in NAMEN.items():
        land, _, ort = vorlage[0].partition(" – ")
        assert traeger.track_name(code) in (ort or land, land), (code, vorlage[0])


def test_ein_wort_fuer_die_zufallszahl():
    for zeile in lade_tabelle(TABELLE):
        if re.search(r"\bseed\b", zeile["en"], re.I):
            assert not re.search(r"\bSaat|\bSeed\b", zeile["de"]), zeile["en"]
    from mapeditor.ux import help_html
    setze_sprache("de")
    assert "Saat" not in help_html() and "Zufallszahl" in help_html()


def test_gruppennamen_der_assistenten_sind_uebersetzt(fenster):
    w = fenster
    w.document.env_add([_objekt("a", BAUM, 10, 10, gruppe="Assistant: Parkland"), _objekt("b", BAUM, 30, 10, gruppe="Assistant: Parkland")],
                       select=False)
    w.document.env_select({"a"}, "a")
    w._env_selection_changed()
    feld = w.env_panel.group
    assert feld.text() == "Assistent: Parklandschaft"
    feld.editingFinished.emit()                                            # Verlassen des Felds darf den gespeicherten Namen nicht ändern
    assert w.document.env_object("a")["gruppe"] == "Assistant: Parkland"
    feld.setText("Mein Wald")
    feld.editingFinished.emit()
    assert w.document.env_object("a")["gruppe"] == "Mein Wald"
    # jede Gruppe, die der Werkzeugkasten vergibt, steht in der Tabelle
    from mapeditor.adapter import toolkit_path
    quelle = "".join((toolkit_path(None) / "strecke" / n).read_text(encoding="utf-8") for n in ("assistent_kulisse.py", "assistenten.py"))
    assert set(re.findall(r'"(Assistant: [^"]+)"', quelle)) == set(umgebung.GRUPPEN_NAMEN)


def test_mehr_hat_nur_einen_pfeil(fenster):
    d = build.BuildDialog(fenster)
    assert d.more_button.text() == "Mehr" and d.more_button.menu() is not None
    d.close()


# ------------------------------------------------------------------ 24, 32, 34, 36: Grundpaket
def test_hinweis_wenn_die_landschaft_nicht_zum_umland_passt(app):
    wueste = traeger.landscape_note("spiel:silverstone", "wueste")
    assert "wird zur Wüste" in wueste and "wie in Silverstone" in wueste and "wähle Bahrain" in wueste
    gras = traeger.landscape_note("spiel:losail", "standard")
    assert "bleibt Wüste wie in Lusail" in gras and "wähle Silverstone" in gras
    assert "Portimão" in traeger.landscape_note("portimao", "wueste")
    for key, biom in (("spiel:bahrain", "wueste"), ("spiel:silverstone", "standard"), (None, "wueste"), ("datei", "wueste")):
        assert traeger.landscape_note(key, biom) == ""
    from mapeditor.aussehen_ui import LookPanel
    from mapeditor.document import Document
    projekt = Project()
    projekt.manifest["bauen"] = {"grundpaket": "spiel:silverstone"}
    look = LookPanel(Document(projekt))
    look.load()
    assert look.biome_note.isHidden()
    look.biome.setCurrentIndex(look.biome.findData("wueste"))
    assert not look.biome_note.isHidden() and "Bahrain" in look.biome_note.text()
    look.world_maps.setChecked(False)                                      # dann bleibt ohnehin der Boden des Grundpakets
    assert look.biome_note.isHidden()
    ergebnis = {"eintraege": [{"key": "look", "werte": {"biom": "wueste"}}]}
    assert assistenten.hinweise("kulisse", ergebnis, "spiel:silverstone") == [wueste] and assistenten.hinweise("kulisse", ergebnis, None) == []


def test_paketgroesse_waechst_mit_den_modellen():
    projekt = Project()
    assert build.package_estimate(projekt, True, False) == pytest.approx(0.55) and build.package_estimate(projekt, False, True) == pytest.approx(0.45)
    # Eifelring der Testperson: zehn Modelle aus Spielstrecken, sieben gemeinsame, heraus kamen 0,75 GB
    objekte = [_objekt(f"s{n}", f"eaid://environment_package/tracks/zandvoort/objects/idf/zan_{n}", n, 0) for n in range(10)]
    objekte += [_objekt(f"c{n}{k}", f"eaid://environment_package/core_assets/idf/baum_{n}", n, k) for n in range(7) for k in range(50)]
    projekt.umgebung = dict(umgebung.neu(), objekte=objekte)
    assert build.package_estimate(projekt, True, False) == pytest.approx(0.75, abs=0.05)


# ------------------------------------------------------------------ 29, 30: Schilder auf der Karte, umbrochene Texte
def test_schilder_weichen_griffen_aus_und_bleiben_im_bild(fenster):
    w = fenster
    w.set_workspace("strecke")
    w.install_preview(calculate_preview({"raw": w.document.project.raw, "basis": str(w.document.project.basis), "closed": True}))
    w.map.fit_track()
    gezeichnet = {}
    from mapeditor import mapview
    original = mapview.MapView._draw_finish_label
    def merken(karte, painter):
        gezeichnet["ziel"] = QRectF(karte._ziel_schild)
        gezeichnet["griffe"] = karte._grip_boxes(painter.fontMetrics())
        return original(karte, painter)
    mapview.MapView._draw_finish_label = merken
    try:
        for auswahl in ({0, 1}, {0, 3}, {0, 1, 2, 3}):
            w.document.select_many(auswahl, 0)
            w.map.viewport().repaint()
            assert len(gezeichnet["griffe"]) == 2
            assert not any(gezeichnet["ziel"].intersects(g) for g in gezeichnet["griffe"])
    finally:
        mapview.MapView._draw_finish_label = original
    breite = w.map.viewport().width()
    schild = w.map._im_bild(QRectF(breite - 40, 100, 160, 18))             # „Straight Mode 2 (Automa“
    assert schild.right() <= breite and schild.width() == 160 and w.map._im_bild(QRectF(breite + 50, 100, 160, 18)).left() > breite


def test_pruefmarken_lassen_die_kartenschrift_in_ruhe(app):
    """Bei der Sichtprüfung gefunden: Mit einer Prüfmarke auf der Karte blieben alle Schilder danach fett und größer (seit 3.12.2026)."""
    from PySide6.QtGui import QPainter, QPixmap
    w = MainWindow(Project(), auto_preview=False)
    w.map.set_issue_marks([{"x": 50.0, "z": 50.0, "level": "Hinweis", "issue": {}, "anzahl": 2}])
    bild = QPixmap(200, 200)
    painter = QPainter(bild)
    vorher = painter.font()
    w.map._draw_issue_marks(painter, lambda x, z: (x, z), 200, 200)
    assert painter.font() == vorher and len(w.map._issue_hits) == 1
    painter.end()
    w.close()


def test_lange_meldungen_brechen_um(fenster):
    w = fenster
    w.set_issues([{"id": "XMODE_IN_KURVE", "kurz": "X-01", "level": "Warnung", "schwere": "warnung", "text": "x " * 150}], {"stufen": ["eingabe"]})
    assert w.issues.wordWrap() and w.issues.textElideMode() == Qt.ElideNone
    d = build.BuildDialog(w)
    assert d.issue_list.wordWrap() and d.issue_list.textElideMode() == Qt.ElideNone
    d.close()


# ------------------------------------------------------------------ 31: DRS aus dem Auto
def test_drs_aus_dem_auto_nur_an_den_raendern(app, tmp_path):
    from test_ansicht3d import _oval_szene
    sz = _oval_szene(tmp_path)
    links, rechts = sz.raender(np.arange(0, 1800, 50.0))
    radien = sorted((np.hypot(links[:, 0], links[:, 2]).mean(), np.hypot(rechts[:, 0], rechts[:, 2]).mean()))
    assert radien == pytest.approx([294, 306], abs=0.2)
    netze = ansicht3d.einblendungen(sz)
    abstand = lambda n: np.abs(np.hypot(netze[n]["pos"][:, 0], netze[n]["pos"][:, 2]) - 300.0)
    assert abstand("drs").max() == pytest.approx(5.5, abs=0.2)             # von oben: die Fläche wie bisher
    assert abstand("drs_rand").min() > 5.3 and abstand("drs_rand").max() < 6.1        # aus dem Auto: Linien 0,3 m breit am Rand
    pytest.importorskip("PySide6.QtQuick3D")
    w = MainWindow(Project(), auto_preview=False)
    w.show()
    w.netz_3d = str(tmp_path / "netz.npz")
    w.set_workspace("3d")
    a = w.ansicht_3d
    sichtbar = lambda: (a._obj("e_drs").property("visible"), a._obj("e_drs_rand").property("visible"))
    a.kamera_setzen("frei")
    assert sichtbar() == (True, False)
    a.kamera_setzen("onboard")
    assert sichtbar() == (False, True)
    a._ebene("drs", False)
    assert sichtbar() == (False, False)
    w.close()


# ------------------------------------------------------------------ 37, 38, 39
def test_uhrzeit_der_pruefung_zieht_bei_teilpruefungen_mit(fenster):
    w = fenster
    w.check_time = "23:26:24"
    w._env_check_done(0, json.dumps({"issues": []}), (w.document.env_revision, w.document.revision))
    assert w.check_time != "23:26:24"
    w.check_time = ""
    w._env_check_done(0, json.dumps({"issues": []}), (w.document.env_revision, w.document.revision))
    assert w.check_time == ""                                              # noch keine volle Prüfung: keine Uhrzeit


def test_leere_karte_zeigt_die_ganze_spielflaeche(app):
    w = MainWindow(Project(), auto_preview=False)
    w.resize(1600, 900)
    w.show()
    QTest.qWait(30)
    a, b = w.map.mapToScene(0, 0), w.map.mapToScene(w.map.viewport().width(), w.map.viewport().height())
    assert a.x() <= -1024 and a.y() <= -1024 and b.x() >= 1024 and b.y() >= 1024
    w.close()


def test_hilfesuche_ohne_treffer_sagt_es(app):
    d = HelpDialog()
    anfang = d.browser.toPlainText()
    d.search.setText("Klabautermann")
    assert d.hits.text() == "nichts gefunden" and "Nichts gefunden für „Klabautermann“" in d.browser.toPlainText()
    from PySide6.QtCore import QUrl
    d._link(QUrl("#alles"))
    assert d.search.text() == "" and d.browser.toPlainText() == anfang and d.hits.text() == ""
    d.search.setText("Boxengasse")
    assert "Abschnitte" in d.hits.text() and d.browser.toPlainText() == anfang
    d.close()
