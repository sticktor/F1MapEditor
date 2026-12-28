"""Original behalten (24.12.2026, docs/original_1zu1.md): Grundpaket und importierte Strecke sind dieselbe Spielstrecke, der Bau
ersetzt nur Änderungen. Importdialog, Vergleich in der Vorschau, Prüfmeldungen und Baudialog; ohne Spiel."""

import copy
import math
import sys

import pytest

from conftest import ROOT
from mapeditor import adapter, traeger
from mapeditor.project import Project
from mapeditor.templates import TemplateDialog

SUZUKA, SILVERSTONE = traeger.game_key("suzuka"), traeger.game_key("silverstone")
EINTRAEGE = [{"name": "Japan – Suzuka", "code": "suzuka", "datei": "s.erp", "bruecke": True},
             {"name": "Österreich – Spielberg", "code": "austria", "datei": "a.erp", "bruecke": False}]


@pytest.fixture
def mit_spiel(monkeypatch):
    monkeypatch.setattr(traeger, "game_carriers_available", lambda toolkit=None: True)


@pytest.fixture(scope="module")
def werkzeug():
    """``strecke.original`` des Werkzeugkastens, ohne ihn dauerhaft in den Suchpfad zu legen."""
    pfad = str(ROOT / "ego-werkzeuge")
    sys.path.insert(0, pfad)
    from strecke import original
    yield original
    sys.path.remove(pfad)


def import_suzuka(original):
    """Gedachter Import: ein Stadion-Kurs von 3,2 km mit Boxengasse und zwei Seitenabschnitten."""
    punkte, r, gerade = [], 120.0, 1200.0
    for k in range(150):                                                     # Gerade nach +x, Kehre, zurück, Kehre
        punkte.append((-600.0 + k * 8.0, -r))
    punkte += [(600.0 + r * math.sin(w), -r * math.cos(w)) for w in (math.pi * k / 48 for k in range(48))]
    punkte += [(600.0 - k * 8.0, r) for k in range(150)]
    punkte += [(-600.0 - r * math.sin(w), r * math.cos(w)) for w in (math.pi * k / 48 for k in range(48))]
    ab = lambda von, bis, seite, **k: dict(von_s=von, bis_s=bis, seite=seite, quelle="import", **k)          # noqa: E731
    d = {"name": "Vorlage suzuka (Spiel)",
         "mittellinie": {"art": "kontrollpunkte", "approximation_m": 0.0, "hoehen_glaettung_m": 0,
                         "punkte": [{"x": round(x, 3), "y": 0.0, "z": round(z, 3), "breite_links": 7.0, "breite_rechts": 7.0} for x, z in punkte]},
         "fahrbahn": {"uebergang_m": 0}, "start_ziel": {"s": 600.0},
         "boxengasse": {"aktiv": True, "seite": "rechts", "einfahrt_vor_start_m": 350.0, "ausfahrt_nach_start_m": 250.0, "abstand_fahrbahn": 8.0,
                        "tempolimit_kmh": 80.0},
         "drs": {"zonen": [{"erkennung_m": 2300.0, "aktivierung_m": 2600.0, "ende_m": 400.0}]},
         "seitenraum": {"abschnitte": [ab(1700.0, 2100.0, "links", auslauf="kies", barriere_abstand=24.0),
                                       ab(2100.0, 2500.0, "beide", auslauf="gras", barriere_abstand=14.0)]},
         "editor_import": {"art": "spielstrecke", "code": "suzuka", "massstab": 1.0, "drehung_grad": 0.0, "verschiebung_m": [80.0, 0.0, 100.0],
                           "versatz_m": [0.0, 0.0, 0.0], "laenge_m": 3150.0, "warnungen": []}}
    return original.merken(d)


def test_import_dialog_behaelt_das_original_auf_dem_eigenen_grundpaket(app, mit_spiel):
    d = TemplateDialog(game_tracks=lambda: EINTRAEGE, base=SILVERSTONE)
    d._load_game_tracks()
    d.kind.setCurrentIndex(d.kind.findData("spiel"))
    d.track.setCurrentIndex(0)
    assert d.base.key() == SUZUKA and d.can_keep() and d.keeps_original()
    felder = (d.take_logic, d.take_sides, d.take_scenery, d.take_terrain, d.fit, d.spacing)
    assert not d.keep.isHidden() and all(w.isHidden() for w in felder)
    assert "bleibt genau wie im Spiel" in d.hint.text() and "Ziellinie" in d.hint.text()
    v = d.values()
    assert v["original"] and v["rennlogik"] and v["seitenraum"] and not v["kulisse"] and not v["gelaende"] and not v["fit"] and v["spacing"] is None
    # abgewählt: Kopie wie bisher, mit Kulisse und Gelände
    d.keep.setChecked(False)
    v = d.values()
    assert not v["original"] and v["kulisse"] and v["gelaende"] and all(not w.isHidden() for w in felder)
    d.keep.setChecked(True)
    # anderes Grundpaket: Frage stellt sich nicht
    d.base.set_key(SILVERSTONE)
    d._base_chosen(SILVERSTONE)
    assert d.keep.isHidden() and not d.values()["original"] and not d.take_scenery.isHidden()
    # andere Quellen kennen die Option nicht
    d.kind.setCurrentIndex(d.kind.findData("gpx"))
    assert d.keep.isHidden() and not d.values()["original"]


def test_entscheidung_und_texte(werkzeug):
    raw = import_suzuka(werkzeug)
    manifest = {"bauen": {"grundpaket": SUZUKA}}
    assert traeger.kept_original(raw, manifest) == "suzuka"
    assert traeger.kept_original(raw, {"bauen": {"grundpaket": SUZUKA, "original": False}}) is None
    assert traeger.kept_original(raw, {"bauen": {"grundpaket": SILVERSTONE}}) is None and traeger.kept_original({}, manifest) is None
    kopie = copy.deepcopy(raw)
    kopie["editor_import"].pop("original")
    track, grund = traeger.original_state(kopie, SUZUKA)
    assert track is None and "noch einmal importieren" in grund
    assert traeger.original_state(kopie, SILVERSTONE) == (None, "")
    assert "bleibt genau wie im Spiel" in traeger.original_summary(None)
    assert "liefert die Originalstrecke" in traeger.original_summary({"behalten": True, "verlauf": [], "links": [], "rechts": [], "angaben": []})
    text = traeger.original_summary({"behalten": True, "verlauf": [{"von": 1340.9, "bis": 1565.9}], "links": [], "rechts": [{"von": 20.0, "bis": 80.0}],
                                     "angaben": ["drs.zonen"]})
    assert "Strecke 1.341–1.566 m" in text and "rechte Seite 20–80 m" in text and "Renneinstellungen" in text
    text = traeger.original_summary({"behalten": True, "gegenrichtung": True, "start_verlegt": True, "box_neu": True, "angaben": ["start_ziel", "boxengasse.seite"]})
    assert all(x in text for x in ("Fahrtrichtung", "Ziellinie", "Boxengasse")) and "Renneinstellungen" not in text
    assert "berührt" in traeger.original_summary({"behalten": False, "grund": "The changed section at 10–90 m touches another part of the track at 700 m."})


def test_vorschau_meldet_nur_geaenderte_abschnitte(werkzeug):
    raw = import_suzuka(werkzeug)
    frage = lambda raw, original="suzuka": adapter.calculate_preview({"raw": raw, "basis": ".", "closed": True, "original": original, "check_only": True})     # noqa: E731
    ohne, mit = frage(raw, None), frage(raw)
    assert ohne["original"] is None and mit["original"]["behalten"] and mit["original"]["unveraendert"]
    assert not mit["issues"] and mit["report"]["zusammenfassung"]["ok"]
    # Kurve 10 m verschoben: gemeldet wird genau dieses Stück
    neu = copy.deepcopy(raw)
    for k in range(230, 246):
        neu["mittellinie"]["punkte"][k]["z"] += 10.0 * math.sin((k - 229) / 17 * math.pi)
    o = frage(neu)["original"]
    assert o["behalten"] and len(o["verlauf"]) == 1 and not o["links"] and not o["rechts"], o
    assert 1200 < o["verlauf"][0]["von"] < 1500 and o["verlauf"][0]["bis"] - o["verlauf"][0]["von"] < 220, o
    # Ziellinie, Fahrtrichtung, Boxengasse: das Original bleibt, umgestellt wird nur, was dazugehört (27.12.2026)
    ziel = copy.deepcopy(raw)
    ziel["start_ziel"]["s"] = 640.0
    o = frage(ziel)["original"]
    assert o["behalten"] and o["start_verlegt"] and not o["box_neu"] and not o["verlauf"] and not o["rechts"], o
    box = copy.deepcopy(raw)
    box["boxengasse"]["ausfahrt_nach_start_m"] = 310.0
    o = frage(box)["original"]
    assert o["behalten"] and o["box_neu"] and not o["start_verlegt"] and o["rechts"], o
    # ein Stück, das die Gegengerade berührt: hier geht es nicht
    quer = copy.deepcopy(raw)
    for k in range(60, 100):
        quer["mittellinie"]["punkte"][k]["z"] += 205.0 * math.sin((k - 59) / 41 * math.pi) ** 2
    antwort = frage(quer)
    assert not antwort["original"]["behalten"] and "touches another part" in antwort["original"]["grund"]


def test_umkehren_wie_der_werkzeugkasten(werkzeug):
    """Editor und Werkzeugkasten kehren einen Import gleich um, sonst gälte die umgekehrte Strecke als geändert."""
    from mapeditor import umkehren
    from strecke import definition, mittellinie
    from strecke.umkehren import definition_umkehren
    raw = import_suzuka(werkzeug)
    raw["sektoren"] = {"grenzen_m": [900.0, 2000.0]}
    raw["x_mode"] = {"zonen": [{"von_m": 1300.0, "bis_m": 1650.0}]}
    raw["boxengasse"]["verlauf"] = [[0.0, 8.0], [200.0, 11.0], [600.0, 8.0]]
    laenge = mittellinie.Mittellinie(definition.aus_dict(raw)).laenge
    neu = copy.deepcopy(raw)
    umkehren.anwenden(neu, {}, laenge)
    assert neu == definition_umkehren(raw, laenge)


def test_ziellinie_laesst_die_boxengasse_des_originals_stehen():
    from mapeditor import assistenten
    raw = {"boxengasse": {"einfahrt_vor_start_m": 350.0, "ausfahrt_nach_start_m": 250.0}, "start_ziel": {"s": 0.0}}
    assistenten.ziel_verlegen(raw, {}, 60.0, 3000.0, True)
    assert raw["boxengasse"] == {"einfahrt_vor_start_m": 410.0, "ausfahrt_nach_start_m": 190.0}
    assistenten.ziel_verlegen(raw, {}, 2940.0, 3000.0, True)                 # 2.940 m vorwärts sind 60 m zurück
    assert raw["boxengasse"] == {"einfahrt_vor_start_m": 350.0, "ausfahrt_nach_start_m": 250.0}
    assistenten.ziel_verlegen(raw, {}, 60.0, 3000.0)                         # eigene Strecke: Die Boxengasse zieht mit um
    assert raw["boxengasse"] == {"einfahrt_vor_start_m": 350.0, "ausfahrt_nach_start_m": 250.0}


def test_bauschalter(tmp_path):
    projekt = tmp_path / "p"
    projekt.mkdir()
    traegerdatei = tmp_path / "t.zip"
    traegerdatei.write_bytes(b"x")
    befehl = lambda opt, **k: adapter.build_command(ROOT / "ego-werkzeuge", projekt, tmp_path / "b", tmp_path / "z", "neu", carrier=traegerdatei,           # noqa: E731
                                                    options={"ziel": "swofty", **opt}, **k)
    an = befehl({"original": True}, swofty=r"C:\S\swofty.exe")
    assert an[an.index("--original") + 1] == "auto" and an[an.index("--swofty") + 1] == r"C:\S\swofty.exe"
    aus = befehl({"original": False}, swofty=r"C:\S\swofty.exe")
    assert aus[aus.index("--original") + 1] == "aus" and "--swofty" not in aus
    assert "--original" not in befehl({"original": None}) and "--original" not in befehl({})


def test_schluessel_haengt_am_original():
    raw = {"name": "x"}
    assert adapter.check_key(raw, ".", [0, 0, 0]) == adapter.check_key(raw, ".", [0, 0, 0], None) != adapter.check_key(raw, ".", [0, 0, 0], "suzuka")


def test_draufsicht_als_kartenebene(app, werkzeug, tmp_path):
    """Die Draufsicht des Originals liegt am richtigen Ort unter der Karte und verschwindet mit dem Haken bzw. dem Grundpaket."""
    import json
    from PySide6.QtGui import QColor, QImage
    from mapeditor.window import MainWindow
    bild = QImage(100, 100, QImage.Format_RGB888)
    bild.fill(QColor(200, 30, 30))
    assert bild.save(str(tmp_path / "s.png"))
    project = Project(import_suzuka(werkzeug), {"schema": 1, "definition": "definition.json", "runde_geschlossen": True, "versatz": [0, 0, 0],
                                                "bauen": {"grundpaket": SUZUKA}})
    w = MainWindow(project, auto_preview=False)
    try:
        w._update_original_view()
        assert w.original_track == "suzuka" and not w.feature_checks["original"].isHidden() and w.map.original_bild is None
        antwort = {"bild": str(tmp_path / "s.png"), "x0": -920.0, "z0": -900.0, "breite_m": 2000.0, "hoehe_m": 2000.0}
        w._original_view_done(0, json.dumps(antwort), "suzuka")
        _pix, flaeche = w.map.original_bild
        assert (flaeche.x(), flaeche.y(), flaeche.width()) == (-1000.0, -1000.0, 2000.0)          # Spielwelt = Projekt + (80, 0, 100)
        w.resize(900, 700)
        w.show()
        w.map.fitInView(flaeche)
        rot = lambda: QColor(w.map.grab().toImage().pixel(w.map.viewport().width() // 2 + 5, w.map.viewport().height() // 2 + 5)).red()      # noqa: E731
        assert rot() > 150
        w.apply_feature("original", False, save=False)
        assert rot() < 80
        w.apply_feature("original", True, save=False)
        # Antwort für eine andere Strecke oder ein Fehler ändern nichts
        w._original_view_done(0, json.dumps(antwort), "austria")
        w._original_view_done(1, json.dumps({"error": "Game track suzuka not found in the game folder"}), "suzuka")
        assert w.map.original_bild is not None and "suzuka" in w.status_label.text()
        w.document.edit("Grundpaket", lambda raw, meta: meta["bauen"].update(grundpaket=SILVERSTONE))
        assert w.original_track is None and w.map.original_bild is None and w.feature_checks["original"].isHidden()
    finally:
        w.document.undo.setClean()
        w.close()


def test_original_in_der_3d_ansicht(app, werkzeug, tmp_path):
    """Die 3D-Ansicht zeigt das Original; die eigene Strecke, Boden, Berge und Barrierenkästen nur, wo etwas geändert ist."""
    import json
    import numpy as np
    pytest.importorskip("PySide6.QtQuick3D")
    from PySide6.QtCore import QObject
    from mapeditor import ansicht3d
    from mapeditor.ansicht3d_ui import Ansicht3D
    from mapeditor.window import MainWindow
    from test_ansicht3d import _oval_szene
    _oval_szene(tmp_path)
    x, z = np.meshgrid(np.arange(-400.0, 401.0, 100.0), np.arange(-400.0, 401.0, 100.0))
    pos = np.column_stack([x.ravel(), np.full(x.size, 5.0), z.ravel()]).astype(np.float32) + (80.0, 0.0, 100.0)            # Spielwelt
    k = np.arange(81).reshape(9, 9)
    tri = np.concatenate([np.c_[k[:-1, :-1].ravel(), k[1:, 1:].ravel(), k[:-1, 1:].ravel()], np.c_[k[:-1, :-1].ravel(), k[1:, :-1].ravel(), k[1:, 1:].ravel()]])
    np.savez(tmp_path / "o.npz", g_pos_gras=pos.astype(np.float32), g_tri_gras=tri.astype(np.uint32),
             o_haus=np.float32([[[80, 5, 100], [90, 5, 100], [80, 15, 100]]]), hoehe=np.full((9, 9), 5.0, np.float32), hoehe_ort=np.array([-320.0, -300.0, 100.0]))
    netze, hoehe = ansicht3d.original_netze(tmp_path / "o.npz", (80.0, 0.0, 100.0))
    assert set(netze) == {"gras", "haus"} and np.allclose(netze["gras"]["nor"], (0, 1, 0)) and float(hoehe(0.0, 0.0)) == 5.0
    assert netze["haus"]["pos"][:, 0].min() == 0.0 and np.allclose(np.abs(netze["haus"]["nor"]), (0, 0, 1))
    strecke = ansicht3d.Szene(tmp_path / "netz.npz").klassen_netze()["asphalt"]
    viereck = [[250.0, -60.0], [350.0, -60.0], [350.0, 60.0], [250.0, 60.0]]
    teil = ansicht3d.im_abschnitt(strecke, [viereck])
    mitten = teil["pos"][teil["idx"].reshape(-1, 3)].mean(1)
    assert 20 < len(mitten) < 60 and mitten[:, 0].min() > 250 and np.abs(mitten[:, 2]).max() < 60
    assert ansicht3d.im_abschnitt(strecke, []) is None and ansicht3d.im_abschnitt(strecke, [np.add(viereck, 5000).tolist()]) is None
    w = MainWindow(Project(import_suzuka(werkzeug), {"schema": 1, "definition": "definition.json", "runde_geschlossen": True, "versatz": [0, 0, 0],
                                                     "bauen": {"grundpaket": SUZUKA}}), auto_preview=False)
    w.netz_3d = str(tmp_path / "netz.npz")
    anfragen = []
    alt, Ansicht3D._original_anfordern = Ansicht3D._original_anfordern, lambda self: anfragen.append(1)
    try:
        a = Ansicht3D(w)
        assert a.fehler == [] and anfragen
        sichtbar = lambda n: a.wurzel.findChild(QObject, n).property("visible")                    # noqa: E731
        zahl = lambda: a.geometrien["k_asphalt"].indexData().size() // 12                           # noqa: E731
        alle = zahl()
        assert sichtbar("boden") and not sichtbar("og_gras") and alle == 720
        a.original_signatur = "x"
        antwort = {"netz": str(tmp_path / "o.npz"), "versatz": [80.0, 0.0, 100.0], "vierecke": [viereck]}
        a._original_fertig("x", 0, json.dumps(antwort))
        assert sichtbar("og_gras") and sichtbar("og_haus") and not sichtbar("og_kies") and not sichtbar("boden") and not sichtbar("berge")
        assert not sichtbar("e_barrieren") and zahl() == len(mitten) and float(a.boden_hoehe(10.0, 10.0)) == 5.0
        a._ebene("barrieren", True)
        assert not sichtbar("e_barrieren")
        a._ebene("original", False)                                                                # ohne Original: die ganze eigene Strecke
        assert not sichtbar("og_gras") and sichtbar("boden") and zahl() == alle and a.boden_hoehe(10.0, 10.0) != 5.0
        a._ebene("original", True)
        a._original_fertig("x", 0, json.dumps(dict(antwort, vierecke=[])))                          # nichts geändert: nur das Original
        assert zahl() == 0 and sichtbar("og_gras")
        a._original_fertig("x", 1, json.dumps({"error": "Game track suzuka not found in the game folder"}))
        assert a.original is None and "suzuka" in a.status.text() and sichtbar("boden") and zahl() == alle
        a.close()
    finally:
        Ansicht3D._original_anfordern = alt
        w.document.undo.setClean()
        w.close()


def test_baudialog(app, werkzeug, mit_spiel, tmp_path):
    from mapeditor.build import BuildDialog
    from mapeditor.window import MainWindow
    raw = import_suzuka(werkzeug)
    project = Project(raw, {"schema": 1, "definition": "definition.json", "runde_geschlossen": True, "versatz": [0, 0, 0], "bauen": {"grundpaket": SUZUKA}})
    w = MainWindow(project, auto_preview=False)
    try:
        assert w.kept_original() == "suzuka"
        w.install_preview(adapter.calculate_preview({"raw": copy.deepcopy(raw), "basis": ".", "closed": True, "original": "suzuka"}))
        assert "liefert die Originalstrecke" in w.issue_summary.text()
        d = BuildDialog(w)
        d.base.set_key(SUZUKA)
        d._update_keep()
        assert not d.keep_box.isHidden() and d.keep_original.isChecked() and d.options()["original"] is True
        assert "liefert die Originalstrecke" in d.keep_info.text()
        assert not d.pvs.isEnabled() and not d.ki_profil.isEnabled() and not d.grid_size.isEnabled()      # wirken nur beim Neubau
        d.keep_original.setChecked(False)
        assert d.options()["original"] is False and d.pvs.isEnabled() and "neu gebaut" in d.keep_info.text()
        d.keep_original.setChecked(True)
        d.base.set_key(SILVERSTONE)
        d._base_changed(SILVERSTONE)
        assert d.keep_box.isHidden() and d.options()["original"] is None and d.pvs.isEnabled()
        d.close()
        d.deleteLater()
    finally:
        w.document.undo.setClean()
        w.close()
