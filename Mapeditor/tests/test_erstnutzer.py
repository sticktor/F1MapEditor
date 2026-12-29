"""Befunde des Erstnutzer-Tests (28.12.2026, docs/mapeditor/erstnutzer_test_2026-12-28.md): Punkte an der richtigen Stelle einfügen,
Breite eines Punkts bleibt örtlich, ein Klick auf die Fahrbahn setzt den Stationszeiger."""

import math

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from mapeditor import punktbreite
from mapeditor.adapter import calculate_preview
from mapeditor.project import Project, point_xyz
from mapeditor.window import MainWindow

N = 20


def runde():
    """Geschlossene Runde aus 20 Kontrollpunkten ohne eigene Breite, wie nach dem ersten Zeichnen."""
    punkte = [[round(500 * math.cos(2 * math.pi * i / N), 1), round(320 * math.sin(2 * math.pi * i / N), 1), 0.0] for i in range(N)]
    return Project({"name": "Erste Runde", "mittellinie": {"art": "kontrollpunkte", "punkte": punkte}},
                   {"schema": 1, "definition": "definition.json", "runde_geschlossen": True})


def vorschau(raw):
    return calculate_preview({"raw": raw, "basis": ".", "shift": [0, 0, 0]})


@pytest.fixture
def fenster(app):
    w = MainWindow(runde(), auto_preview=False)
    w.resize(1300, 850)
    w.show()
    QApplication.processEvents()
    w.map.fit_track()
    QApplication.processEvents()
    yield w
    w.document.undo.setClean()
    w.close()


def maus(w, typ, pos, button=Qt.LeftButton, buttons=Qt.LeftButton):
    vp = w.map.viewport()
    QApplication.sendEvent(vp, QMouseEvent(typ, QPointF(pos), QPointF(vp.mapToGlobal(QPointF(pos).toPoint())), button, buttons,
                                           Qt.NoModifier))


def klick(w, pos):
    maus(w, QEvent.MouseButtonPress, pos)
    maus(w, QEvent.MouseButtonRelease, pos, buttons=Qt.NoButton)


def ziehen(w, von, nach):
    maus(w, QEvent.MouseButtonPress, von)
    for t in (0.3, 0.6, 1.0):
        maus(w, QEvent.MouseMove, QPointF(von) + (QPointF(nach) - QPointF(von)) * t, Qt.NoButton)
    maus(w, QEvent.MouseButtonRelease, nach, buttons=Qt.NoButton)


def ansicht(w, x, z):
    return QPointF(*w.map._to_view()(x, z))


def zwischen(w, i):
    """Ansichtspunkt in der Mitte zwischen den Punkten i und i + 1."""
    a, b = (point_xyz(w.document.points[k % len(w.document.points)]) for k in (i, i + 1))
    return ansicht(w, (a[0] + b[0]) / 2, (a[2] + b[2]) / 2)


# ------------------------------------------------------------------------------------------- Werkzeug „Punkte“
@pytest.mark.parametrize("gewaehlt", [-1, 3, 12])
def test_punkte_fuegt_an_der_naechsten_stelle_ein(fenster, gewaehlt):
    w = fenster
    w.set_mode("punkte")
    w.document.select(gewaehlt)
    vorher = [point_xyz(p) for p in w.document.points]
    klick(w, zwischen(w, 7))
    nachher = [point_xyz(p) for p in w.document.points]
    assert len(nachher) == N + 1 and nachher[:8] == vorher[:8] and nachher[9:] == vorher[8:]      # neu ist Nr. 8, egal was gewählt war
    assert w.document.selected == 8


def test_punkte_auf_einem_punkt_zieht_ihn(fenster):
    w = fenster
    w.set_mode("punkte")
    x, _y, z = point_xyz(w.document.points[5])
    von = ansicht(w, x, z)
    ziehen(w, von, von + QPointF(40, 0))
    assert len(w.document.points) == N                                   # kein neuer Punkt
    assert point_xyz(w.document.points[5])[0] > x + 5


def test_offene_runde_zeichnet_weiter_ans_ende(fenster):
    w = fenster
    w.document.close_round()
    assert not w.document.project.closed
    w.set_mode("punkte")
    w.document.select(N - 1)
    klick(w, zwischen(w, 7))
    assert len(w.document.points) == N + 1 and w.document.selected == N   # Zeichnen: immer hinter den letzten Punkt


def test_doppelklick_mit_punkte_setzt_nur_einen(fenster):
    w = fenster
    w.set_mode("punkte")
    pos = zwischen(w, 7)
    klick(w, pos)
    maus(w, QEvent.MouseButtonDblClick, pos)
    assert len(w.document.points) == N + 1


def test_runde_schliessen_wechselt_zur_auswahl(fenster):
    w = fenster
    w.toggle_closed()
    w.set_mode("punkte")
    w.toggle_closed()
    assert w.document.project.closed and w.map.mode == "auswahl"


# ------------------------------------------------------------------------------------------- Breite an einem Punkt
def breiten_setzen(raw, index, breite, closed=True):
    vorher = punktbreite.wirksam(raw, closed)
    p = raw["mittellinie"]["punkte"][index]
    if not isinstance(p, dict):
        x, y, z = point_xyz(p)
        p = raw["mittellinie"]["punkte"][index] = {"x": x, "y": y, "z": z}
    if breite is None:
        p.pop("breite", None)
    else:
        p["breite"] = breite
    punktbreite.nachbarn_halten(raw, index, vorher, closed)


def generatorbreiten(projekt):
    v = vorschau(projekt.raw)
    return [a + b for a, b in zip(v["wl"], v["wr"])], v


def test_breite_an_einem_punkt_bleibt_oertlich(fenster):
    """Weg des Erstnutzers: Punkt wählen, „Gesamtbreite“ auf 18 stellen."""
    w = fenster
    w.document.select(3)
    w.category.setCurrentIndex(w.category.findData("object"))
    zeile = next(i for i, e in enumerate(w.properties.entries) if e[0] == "breite")
    w.properties.item(zeile, 1).setText("18")
    QApplication.processEvents()
    assert w.document.points[3]["breite"] == 18
    breite, v = generatorbreiten(w.document.project)
    assert max(breite) == pytest.approx(18, abs=1.0) and min(breite) == pytest.approx(12, abs=1e-6)
    stationen = v["object_s"]
    weit = [b for b, s in zip(breite, v["s"]) if stationen[6] < s < stationen[18]]
    assert weit and max(weit) == pytest.approx(12, abs=1e-6)            # ab dem übernächsten Punkt unverändert
    w.document.undo.undo()
    assert not any(isinstance(p, dict) and "breite" in p for p in w.document.points)       # ein Rückgängig-Schritt


def test_nachbarn_halten_ihre_bisherige_breite():
    raw = runde().raw
    raw["fahrbahn"] = {"breite": 14.0}
    breiten_setzen(raw, 0, 18.0)                                        # auch über den Rundenschluss
    punkte = raw["mittellinie"]["punkte"]
    assert (punkte[1]["breite"], punkte[N - 1]["breite"], punkte[0]["breite"]) == (14.0, 14.0, 18.0)
    assert not isinstance(punkte[2], dict)
    breiten_setzen(raw, 1, 16.0)                                        # Nachbar mit eigenem Wert bleibt
    assert (punkte[0]["breite"], punkte[1]["breite"], punkte[2]["breite"]) == (18.0, 16.0, 14.0)
    assert punktbreite.wirksam(raw, True)[10] == (7.0, 7.0)


def test_leeren_stellt_den_standard_wieder_her():
    raw = runde().raw
    breiten_setzen(raw, 4, 18.0)
    breiten_setzen(raw, 4, None)
    assert not any(isinstance(p, dict) and "breite" in p for p in raw["mittellinie"]["punkte"])
    alt = runde().raw                                                    # Projekt von früher: ein Punkt macht alles 18 m breit
    alt["mittellinie"]["punkte"][4] = dict(zip("xyz", point_xyz(alt["mittellinie"]["punkte"][4])), breite=18.0)
    breiten_setzen(alt, 4, None)
    assert punktbreite.wirksam(alt, True) == [(6.0, 6.0)] * N


def test_breite_der_ganzen_strecke_wirkt_weiter():
    raw = runde().raw
    breiten_setzen(raw, 4, 18.0)
    vorher = punktbreite.standard(raw)
    raw["fahrbahn"] = {"breite": 15.0}
    punktbreite.standard_geaendert(raw, vorher)
    w = punktbreite.wirksam(raw, True)
    assert w[4] == (9.0, 9.0) and w[3] == w[5] == w[15] == (7.5, 7.5)


def test_asymmetrisch_mit_standardbreite_bleibt_stehen():
    """Einschalten mit gleichen Halbbreiten: Die Werte müssen zum Bearbeiten stehen bleiben."""
    raw = runde().raw
    vorher = punktbreite.wirksam(raw, True)
    p = raw["mittellinie"]["punkte"]
    p[6] = dict(zip("xyz", point_xyz(p[6])), breite_links=6.0, breite_rechts=6.0)
    punktbreite.nachbarn_halten(raw, 6, vorher, True)
    assert (p[6]["breite_links"], p[6]["breite_rechts"]) == (6.0, 6.0)


def test_asymmetrischer_punkt_haelt_nachbarn():
    raw = runde().raw
    vorher = punktbreite.wirksam(raw, True)
    p = raw["mittellinie"]["punkte"]
    p[6] = dict(zip("xyz", point_xyz(p[6])), breite_links=9.0, breite_rechts=5.0)
    punktbreite.nachbarn_halten(raw, 6, vorher, True)
    assert p[5]["breite"] == p[7]["breite"] == 12.0 and punktbreite.wirksam(raw, True)[6] == (9.0, 5.0)


# ------------------------------------------------------------------------------------------- Stationszeiger
def test_klick_auf_die_fahrbahn_setzt_den_zeiger(fenster):
    w = fenster
    v = vorschau(w.document.project.raw)
    w.preview, w.preview_revision = v, w.document.revision
    w.map.rebuild(v)
    w.category.setCurrentIndex(w.category.findData("start_ziel"))
    i = len(v["s"]) * 2 // 5
    p = v["pos"][i]
    klick(w, ansicht(w, p[0], p[2]))
    assert w.map.station == pytest.approx(v["s"][i], abs=8.0) and w.height.station == w.map.station
    assert w.category.currentData() == "start_ziel"                      # die Seite mit dem Knopf bleibt offen
    w.finish_at_cursor()
    punkt = w.document.project.raw["start_ziel"]["punkt"]
    assert math.dist(punkt, (p[0], p[2])) < 10
    station = w.map.station
    klick(w, ansicht(w, 0, 0))                                           # weit neben der Strecke: nichts
    assert w.map.station == station
    ziehen(w, zwischen(w, 12), zwischen(w, 12) + QPointF(25, 10))        # Rahmen ziehen ist kein Klick
    assert w.map.station == station
