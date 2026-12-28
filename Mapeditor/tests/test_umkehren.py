"""Fahrtrichtung umkehren: gleiche Strecke, andersherum befahren (``mapeditor.umkehren``)."""

import copy
import sys

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from mapeditor import assistenten, umkehren
from mapeditor.adapter import calculate_preview, toolkit_path
from mapeditor.document import Document
from mapeditor.i18n import setze_sprache, sprache
from mapeditor.project import Project, point_xyz
from mapeditor.window import MainWindow
from conftest import EXAMPLES


def oval(**dazu):
    """Runde aus zwei Geraden und zwei Bögen, 100 Punkte, links breiter, eine überhöhte Kurve."""
    punkte = []
    for i in range(100):
        if i < 25:
            x, z = -300 + 24 * i, 0
        elif i < 50:
            w = np.pi * (i - 25) / 25
            x, z = 300 + 150 * np.sin(w), 150 - 150 * np.cos(w)
        elif i < 75:
            x, z = 300 - 24 * (i - 50), 300
        else:
            w = np.pi * (i - 75) / 25
            x, z = -300 - 150 * np.sin(w), 150 + 150 * np.cos(w)
        punkte.append({"x": round(float(x), 2), "y": round(3 * np.sin(i / 100 * 2 * np.pi), 2), "z": round(float(z), 2),
                       "breite_links": 7.0, "breite_rechts": 5.5, "querneigung_grad": 4.0 if 30 <= i < 45 else 0.0})
    return {"name": "Oval", "mittellinie": {"art": "kontrollpunkte", "punkte": punkte},
            "fahrbahn": {"breite": 12.5, "breite_links": 7.0, "breite_rechts": 5.5}, **dazu}


def rechne(raw):
    sys.path.insert(0, str(toolkit_path()))
    from strecke import definition, mittellinie, querprofil
    d = definition.aus_dict(copy.deepcopy(raw))
    ml = mittellinie.Mittellinie(d)
    k = d.param["kurven"]
    kurven = mittellinie.kurven_finden(ml, k["kruemmung_schwelle"], k["mindestwinkel_grad"], k["zusammenfassen_m"])
    return ml, querprofil.querprofil_berechnen(ml, d.param, kurven)


def deckungsgleich(alt, neu, toleranz=0.05):
    """Beide Mittellinien liegen aufeinander, links ist rechts und umgekehrt."""
    s = np.arange(0.0, alt.laenge, 2.0)
    a, b = alt.stationen(s), neu.stationen(np.mod(alt.laenge - s, alt.laenge))
    assert neu.laenge == pytest.approx(alt.laenge, abs=0.05)
    assert np.hypot(a.pos[:, 0] - b.pos[:, 0], a.pos[:, 2] - b.pos[:, 2]).max() < toleranz
    assert np.abs(a.pos[:, 1] - b.pos[:, 1]).max() < 0.1
    assert max(np.abs(a.wl - b.wr).max(), np.abs(a.wr - b.wl).max()) < 0.15
    assert np.degrees(np.abs(a.bank + b.bank)).max() < 0.6
    assert (a.t3[:, [0, 2]] * b.t3[:, [0, 2]]).sum(axis=1).max() < -0.99          # überall Gegenrichtung


def test_punkte_runde_liegt_gleich_und_seiten_sind_getauscht():
    raw = oval()
    alt, _ = rechne(raw)
    neu_raw = copy.deepcopy(raw)
    umkehren.anwenden(neu_raw, {}, alt.laenge)
    neu, _ = rechne(neu_raw)
    deckungsgleich(alt, neu)
    assert alt.laufrichtung() != neu.laufrichtung()
    p, q = raw["mittellinie"]["punkte"], neu_raw["mittellinie"]["punkte"]
    assert (q[0]["x"], q[1]["x"], q[-1]["x"]) == (p[0]["x"], p[-1]["x"], p[1]["x"])    # erster Punkt bleibt Nullpunkt
    assert (q[1]["breite_links"], q[1]["breite_rechts"]) == (5.5, 7.0) and q[60]["querneigung_grad"] == -4.0
    assert (neu_raw["fahrbahn"]["breite_links"], neu_raw["fahrbahn"]["breite_rechts"]) == (5.5, 7.0)


def test_segmente_runde_liegt_gleich_auch_mit_uebergaengen_und_schliessfehler():
    raw = Project.open(EXAMPLES / "teststrecke.json").raw
    for regeln in (None, {"aktiv": True}):
        d = copy.deepcopy(raw)
        d["mittellinie"].pop("uebergaenge", None)
        if regeln:
            d["mittellinie"]["uebergaenge"] = regeln
        alt, _ = rechne(d)
        n = copy.deepcopy(d)
        umkehren.anwenden(n, {}, alt.laenge)
        neu, _ = rechne(n)
        deckungsgleich(alt, neu, 0.15)
        zurueck = copy.deepcopy(n)
        umkehren.anwenden(zurueck, {}, neu.laenge)
        dritte, _ = rechne(zurueck)
        s = np.arange(0.0, alt.laenge, 5.0)
        assert np.abs(alt.stationen(s).pos - dritte.stationen(s).pos).max() < 0.02


def test_segmente_felder():
    raw = {"mittellinie": {"art": "segmente", "start": {"x": 10, "z": 5, "richtung_grad": 0, "hoehe": 5}, "segmente": [
        {"typ": "gerade", "laenge": 200, "steigung_prozent": 2, "uebergang": {"ende": 30}, "name": "Start"},
        {"typ": "bogen", "radius": 50, "winkel": 90, "richtung": "links", "hoehe_ende": 7, "breite_links": 8},
        {"typ": "klothoide", "laenge": 40, "radius_anfang": 80, "radius_ende": None, "richtung": "rechts",
         "querneigung_grad": 3}]}}
    umkehren.anwenden(raw, {})                                                      # offene Kette: beginnt am alten Ende
    k, b, g = raw["mittellinie"]["segmente"]
    assert (k["radius_anfang"], k["radius_ende"], k["richtung"], k["querneigung_grad"]) == (None, 80, "links", -3)
    assert (b["richtung"], b["hoehe_ende"], b["breite_rechts"]) == ("rechts", 9.0, 8) and "breite_links" not in b
    assert (g["steigung_prozent"], g["uebergang"], g["name"]) == (-2, {"anfang": 30}, "Start")
    start = raw["mittellinie"]["start"]
    assert start["hoehe"] == 7 and start["x"] > 200 and start["z"] < -40
    richtung = 90 - np.degrees(40 / 80 / 2) + 180                                   # 90° links, dann etwas nach rechts
    assert start["richtung_grad"] == pytest.approx((richtung + 180) % 360 - 180, abs=0.01)


def test_boxengasse_und_startaufstellung():
    raw = oval(boxengasse={"aktiv": True, "seite": "rechts", "einfahrt_vor_start_m": 300.0, "ausfahrt_nach_start_m": 180.0,
                           "verlauf": [[0, 0], [60, 6], [400, 20], [480, 0]], "limiter_start_m": 80.0})
    assert umkehren.anwenden(raw, {}, 2000.0)["boxen"] == "links"
    box = raw["boxengasse"]
    assert (box["seite"], box["einfahrt_vor_start_m"], box["ausfahrt_nach_start_m"]) == ("links", 180.0, 300.0)
    assert box["verlauf"] == [[0, 0], [80, 20], [420, 6], [480, 0]]
    assert (box["limiter_start_m"], box["limiter_release_m"]) == (50.0, 80.0)
    assert raw["startaufstellung"]["pole_seite"] == "rechts"                        # dieselbe Seite des Asphalts
    nur_ein = oval(boxengasse={"aktiv": True, "seite": "links"})
    umkehren.anwenden(nur_ein, {}, 2000.0)
    assert nur_ein["boxengasse"] == {"aktiv": True, "seite": "rechts"}              # gleiche Längen bleiben Vorgabe
    ohne = oval()
    assert umkehren.anwenden(ohne, {}, 2000.0)["boxen"] is None and "boxengasse" not in ohne


def test_boxengasse_bleibt_am_ort():
    raw = oval(boxengasse={"aktiv": True, "seite": "rechts", "einfahrt_vor_start_m": 260.0, "ausfahrt_nach_start_m": 200.0,
                           "abstand_fahrbahn": 12.0}, start_ziel={"s": 290.0})
    alt, qa = rechne(raw)
    neu_raw = copy.deepcopy(raw)
    umkehren.anwenden(neu_raw, {}, alt.laenge)
    neu, qn = rechne(neu_raw)
    assert (qa.box["seite"], qn.box["seite"]) == ("rechts", "links")
    a, n = qa.box["garagen_u"], qn.box["garagen_u"]
    def ort(ml, qp, u):
        return ml.stationen(np.array([(qp.box["s_einfahrt"] + u) % ml.laenge])).pos[0]
    # Mitte der elf Boxen (die Garage für Box 12 hängt immer hinten, in Fahrtrichtung also am anderen Ende)
    boxen = lambda g: (g[0] + g[1] - 13.2) / 2                                      # noqa: E731
    assert np.linalg.norm(ort(alt, qa, boxen(a)) - ort(neu, qn, boxen(n))) < 1.0


def test_streckenmeter_bleiben_am_ort():
    L = 2000.04
    raw = oval(start_ziel={"s": 300.0},
               seitenraum={"abschnitte": [{"von_s": 100.0, "bis_s": 250.0, "seite": "links", "auslauf": "kies"},
                                          {"von_s": 0.0, "bis_s": 2000.0, "seite": "beide", "barriere_abstand": 9.0},
                                          {"von_s": 1900.0, "bis_s": 50.0, "seite": "rechts", "randstein_breite": 2.0}]},
               drs={"zonen": [{"erkennung_m": 1700.0, "aktivierung_m": 1900.0, "ende_m": 250.0}]},
               x_mode={"zonen": [{"von_m": 1890.0, "bis_m": 240.0, "partial_versatz_m": 60.0}]},
               kurven={"einzeln": [{"von_m": 400.0, "bis_m": 500.0, "name": "Nordkurve"}]},
               sektoren={"anzahl": 3, "grenzen_m": [600.0, 1300.0]})
    raw["fahrbahn"].update(abschnitte=[{"von_s": 200.0, "bis_s": 400.0, "breite_links": 9.0, "querneigung_grad": 2.0}],
                           asphalt_rot=[1500.0, 0])
    bericht = umkehren.anwenden(raw, {}, L)
    assert bericht == {"boxen": None, "abschnitte": 5, "zonen": 2, "kameras": None}
    assert raw["start_ziel"]["s"] == 1700.0
    kies, ganz, rand = raw["seitenraum"]["abschnitte"]                              # Überlappung: Reihenfolge entscheidet, bleibt
    assert kies == {"von_s": 1750.0, "bis_s": 1900.0, "seite": "rechts", "auslauf": "kies"}
    assert (ganz["von_s"], ganz["bis_s"]) == (0.0, 2000.0)                          # ganze Runde bleibt ganze Runde
    assert (rand["von_s"], rand["bis_s"], rand["seite"]) == (1950.0, 100.0, "links")
    assert raw["fahrbahn"]["abschnitte"] == [{"von_s": 1600.0, "bis_s": 1800.0, "breite_rechts": 9.0, "querneigung_grad": -2.0}]
    assert raw["fahrbahn"]["asphalt_rot"] == [0.0, 500.0]
    zone = raw["drs"]["zonen"][0]
    assert (zone["aktivierung_m"], zone["ende_m"]) == (1750.0, 100.0)
    assert zone["erkennung_m"] == 1550.0                                            # wie vorher 200 m vor der Aktivierung
    assert (raw["x_mode"]["zonen"][0]["von_m"], raw["x_mode"]["zonen"][0]["bis_m"]) == (1760.0, 110.0)
    assert raw["kurven"]["einzeln"] == [{"von_m": 1500.0, "bis_m": 1600.0, "name": "Nordkurve"}]
    assert raw["sektoren"]["grenzen_m"] == [700.0, 1400.0]


def test_zweimal_umkehren_ergibt_die_ausgangsstrecke():
    raw = oval(start_ziel={"s": 312.4}, startaufstellung={"pole_seite": "links"},
               boxengasse={"aktiv": True, "seite": "rechts", "einfahrt_vor_start_m": 300.0, "ausfahrt_nach_start_m": 180.0},
               seitenraum={"abschnitte": [{"von_s": 100.3, "bis_s": 250.7, "seite": "links", "auslauf": "kies"},
                                          {"von_s": 400.0, "bis_s": 480.5, "seite": "rechts", "auslauf": "asphalt"}]},
               drs={"zonen": [{"erkennung_m": 1700.2, "aktivierung_m": 1900.9, "ende_m": 250.1}]})
    neu = copy.deepcopy(raw)
    umkehren.anwenden(neu, {}, 1987.654)
    assert neu != raw
    umkehren.anwenden(neu, {}, 1987.654)
    assert neu == raw


def test_ohne_genaue_laenge_nur_ohne_streckenmeter():
    assert not umkehren.braucht_laenge(oval())
    for dazu in ({"start_ziel": {"s": 5.0}}, {"seitenraum": {"abschnitte": [{"von_s": 1, "bis_s": 2}]}},
                 {"drs": {"zonen": [{}]}}, {"sektoren": {"grenzen_m": [1, 2]}}, {"kurven": {"einzeln": [{}]}}):
        assert umkehren.braucht_laenge(oval(**dazu))
        with pytest.raises(ValueError):
            umkehren.anwenden(oval(**dazu), {})


def test_punkte_aus_datei_und_schon_umgekehrte_definition(tmp_path):
    raw = oval(start_ziel={"s": 300.0})
    zeilen = ["x,y,z,breite_links,breite_rechts"] + ["%s,%s,%s,7.0,5.5" % (p["x"], p["y"], p["z"])
                                                     for p in raw["mittellinie"]["punkte"]]
    (tmp_path / "linie.csv").write_text("\n".join(zeilen), encoding="utf-8")
    for ml in ({"art": "csv", "datei": "linie.csv"}, dict(raw["mittellinie"], umkehren=True)):
        d = dict(raw, mittellinie=ml)
        alt = calculate_preview({"raw": d, "basis": str(tmp_path)})
        umkehren.anwenden(d, {}, **umkehren.aus_vorschau(d, alt))
        assert bool(d["mittellinie"].get("umkehren")) == (ml["art"] == "csv")
        neu = calculate_preview({"raw": d, "basis": str(tmp_path)})
        assert neu["direction"] != alt["direction"] and neu["length"] == pytest.approx(alt["length"], abs=0.05)
        assert np.hypot(neu["pos"][0][0] - alt["pos"][0][0], neu["pos"][0][2] - alt["pos"][0][2]) < 1.0    # Ziellinie bleibt


def test_eintraege_der_assistenten_behalten_ihre_herkunft():
    eintrag = {"von_s": 100.0, "bis_s": 200.0, "seite": "links", "auslauf": "kies", "quelle": "assistent:auslauf"}
    zone = {"erkennung_m": 10.0, "aktivierung_m": 60.0, "ende_m": 400.0, "quelle": "assistent:drs"}
    raw = oval(seitenraum={"abschnitte": [eintrag]}, drs={"zonen": [zone]})
    manifest = {"assistenten": {"auslauf": {"abdruecke": [assistenten.fingerabdruck(eintrag)], "stand": "x"},
                                "drs": {"abdruecke": [assistenten.fingerabdruck(zone)], "stand": "x"}}}
    umkehren.anwenden(raw, manifest, 2000.0)
    for aid in ("auslauf", "drs"):
        assert assistenten.eigene(raw, manifest, None, aid) == {"unveraendert": 1, "geaendert": 0}


def test_kameras_neu_berechnet_oder_verworfen():
    raw = oval(kameras={"mitfuehren": True, "objekte": {"a_cam": {"s": 10.0, "quer": 5.0}}, "gruppen": {"a": {"aus": True}}})
    neu = copy.deepcopy(raw)
    assert umkehren.anwenden(neu, {}, 2000.0, kameras={"a_cam": {"s": 90.0, "quer": -5.0}})["kameras"] == "neu"
    assert neu["kameras"] == {"mitfuehren": True, "objekte": {"a_cam": {"s": 90.0, "quer": -5.0}}}
    assert umkehren.anwenden(raw, {}, 2000.0)["kameras"] == "verworfen" and raw["kameras"] == {"mitfuehren": True}


def test_offene_strecke_und_auswahl(app):
    d = Document(Project(oval(), {"schema": 1, "definition": "definition.json", "runde_geschlossen": False}))
    alt = [point_xyz(p) for p in d.points]
    d.select_many({0, 3}, 3)
    d.reverse_track()
    assert [point_xyz(p) for p in d.points] == alt[::-1] and d.selected_indices == {99, 96} and d.selected == 96
    d.undo.undo()
    assert [point_xyz(p) for p in d.points] == alt and d.undo.count() == 1


@pytest.fixture
def fenster(app):
    alt = sprache()
    setze_sprache("en")
    raw = oval(start_ziel={"s": 290.0}, seitenraum={"abschnitte": [{"von_s": 700.0, "bis_s": 900.0, "seite": "links",
                                                                    "auslauf": "kies"}]},
               boxengasse={"aktiv": True, "seite": "rechts", "einfahrt_vor_start_m": 260.0, "ausfahrt_nach_start_m": 200.0})
    w = MainWindow(Project(raw, {"schema": 1, "definition": "definition.json", "runde_geschlossen": True}), auto_preview=False)
    w.show()
    yield w
    w.document.undo.setClean()
    w.close()
    setze_sprache(alt)


def vorschau(w):
    w.install_preview(calculate_preview({"raw": w.document.project.raw, "basis": str(w.document.project.basis)}))


def test_menue_und_knopf(fenster):
    w = fenster
    vorschau(w)
    alt = copy.deepcopy(w.document.project.raw)
    richtung, laenge = w.preview["direction"], w.preview["length"]
    aktion = next(a for a in w.menuBar().actions()[1].menu().actions() if a.text() == "Reverse driving direction")
    aktion.trigger()
    text = w.status_label.text()
    assert "Driving direction reversed" in text and "pit lane now on the left" in text and "1 section turned" in text
    assert w.document.undo.count() == 1 and w.document.project.raw["start_ziel"]["s"] == pytest.approx(laenge - 290, abs=0.06)
    vorschau(w)
    assert w.preview["direction"] != richtung and w.preview["length"] == pytest.approx(laenge, abs=0.05)
    w.category.setCurrentIndex(w.category.findData("start_ziel"))
    assert w.reverse_button.isVisible()
    QTest.mouseClick(w.reverse_button, Qt.LeftButton)
    raw = w.document.project.raw
    assert raw["mittellinie"] == alt["mittellinie"] and raw["seitenraum"] == alt["seitenraum"]
    assert raw["boxengasse"] == alt["boxengasse"]
    w.document.undo.undo()
    w.document.undo.undo()
    assert w.document.project.raw == alt
    w.category.setCurrentIndex(w.category.findData("randstein"))
    assert not w.reverse_button.isVisible()


def test_gegenrichtung_des_spiels_wird_vorgeschlagen(fenster, monkeypatch):
    from mapeditor import traeger
    w = fenster
    assert traeger.other_direction("zandvoort") == "zandvoort_reverse" and traeger.other_direction("zandvoort_reverse") == "zandvoort"
    assert traeger.other_direction("monza") is None and traeger.other_direction(None) is None
    vorschau(w)
    monkeypatch.setattr(w, "kept_original", lambda: "zandvoort")
    w.reverse_track()
    assert "F1 25 also has Zandvoort (reverse)" in w.status_label.text()
    vorschau(w)
    monkeypatch.setattr(w, "kept_original", lambda: "monza")
    w.reverse_track()
    assert "F1 25 also has" not in w.status_label.text()


def test_veraltete_vorschau_rechnet_erst_und_kehrt_dann_um(fenster, monkeypatch):
    import json
    w = fenster
    angefragt = []
    monkeypatch.setattr(w, "request_preview", lambda: angefragt.append(w.document.revision))
    alt = copy.deepcopy(w.document.project.raw)
    w.reverse_track()                                                               # noch keine Vorschau
    assert angefragt and w.document.project.raw == alt and "Calculating the preview" in w.status_label.text()
    antwort = calculate_preview({"raw": alt, "basis": str(w.document.project.basis)})
    w._preview_done(0, json.dumps(antwort), w.document.revision)
    assert w.document.project.raw["boxengasse"]["seite"] == "links" and "reversed" in w.status_label.text()
    w._preview_done(0, json.dumps(antwort), w.document.revision)                    # danach nicht noch einmal
    assert w.document.project.raw["boxengasse"]["seite"] == "links"


def test_offene_runde_mit_abschnitten_meldet_sich(fenster):
    w = fenster
    w.document.close_round()
    alt = copy.deepcopy(w.document.project.raw)
    w.reverse_track()
    assert "Close the lap first" in w.status_label.text() and w.document.project.raw == alt


def test_automatische_kameras_werden_neu_berechnet(fenster):
    w = fenster
    raw = w.document.project.raw
    raw["kameras"] = {"objekte": {"t$s01_trigger": {"s": 1.0}, "t$s01_cam": {"s": 2.0, "quer": 3.0}}}
    vorschau(w)
    lage = {"instanzen": [
        {"name": "t$s01_trigger", "gruppe": "s01", "layer": "cameras_replay_main", "bezug": "haupt", "f": 0.1,
         "template": "TriggerZoneBox", "lokal": [0, 0, 0]},
        {"name": "t$s01_cam", "gruppe": "s01", "layer": "cameras_replay_main", "bezug": "haupt", "f": 0.15,
         "template": "ReplayCam", "lokal": [20, 5, 0]}], "verknuepfung": {"t$s01_trigger": ["t$s01_cam"]}}
    w.camera_lage = lage
    w.reverse_track()
    objekte = w.document.project.raw["kameras"]["objekte"]
    assert "cameras calculated again" in w.status_label.text() and set(objekte) == {"t$s01_trigger", "t$s01_cam"}
    abstand = (objekte["t$s01_cam"]["s"] - objekte["t$s01_trigger"]["s"]) % w.preview["length"]
    assert abstand == pytest.approx(110, abs=0.2)                                   # Kamera hinter der Zone, neue Richtung
