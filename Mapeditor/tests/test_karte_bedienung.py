"""UX-Paket 4 (2.12.2026): Karte und 3D wie ein Editor – Kontextmenü (K1), rechts ziehen verschiebt (K3/K7),
Zoomleiste (K5), Menü „Karte“ und fensterweite Werkzeugtasten (A4), Hinweiszeile der 3D-Ansicht (K8)."""

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QContextMenuEvent, QKeyEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from mapeditor.window import MainWindow


def maus(w, typ, pos, button, buttons):
    vp = w.map.viewport()
    pos = QPointF(pos)
    ereignis = QMouseEvent(typ, pos, QPointF(vp.mapToGlobal(pos.toPoint())), button, buttons, Qt.NoModifier)
    QApplication.sendEvent(vp, ereignis)


def rechts(w, start, ende=None):
    """Rechte Taste: drücken, optional ziehen, loslassen."""
    maus(w, QEvent.MouseButtonPress, start, Qt.RightButton, Qt.RightButton)
    if ende is not None:
        for t in (0.25, 0.5, 1.0):
            p = QPointF(start) + (QPointF(ende) - QPointF(start)) * t
            maus(w, QEvent.MouseMove, p, Qt.NoButton, Qt.RightButton)
    maus(w, QEvent.MouseButtonRelease, ende if ende is not None else start, Qt.RightButton, Qt.NoButton)


def texte(menu):
    return [a.text() for a in menu.actions() if not a.isSeparator()]


@pytest.fixture
def fenster(app, point_project):
    w = MainWindow(point_project, auto_preview=False)
    w.resize(1200, 800)
    w.show()
    QApplication.processEvents()
    w.map.fit_track()
    QApplication.processEvents()
    yield w
    if w.map.context_menu is not None:
        try:
            w.map.context_menu.close()
        except RuntimeError:
            pass
    w.document.undo.setClean()
    w.close()


def punkt_ansicht(w, i):
    p = w.map.object_positions()[i]
    return QPointF(*w.map._to_view()(p[0], p[2]))


def test_rechts_ziehen_verschiebt_ohne_menue(fenster):
    w = fenster
    mitte_vorher = w.map.mapToScene(w.map.viewport().rect().center())
    rechts(w, QPointF(400, 300), QPointF(520, 360))
    mitte_nachher = w.map.mapToScene(w.map.viewport().rect().center())
    assert (mitte_vorher - mitte_nachher).manhattanLength() > 20            # Karte ist mitgegangen
    assert w.map.context_menu is None and w.map.pan_origin is None and w.map.right_press is None


def test_rechtsklick_auf_punkt_waehlt_und_bietet_befehle(fenster):
    w = fenster
    w.document.select(0)
    rechts(w, punkt_ansicht(w, 2))
    menu = w.map.context_menu
    assert menu is not None and menu.isVisible()
    assert w.document.selected == 2                                         # Auswahl folgt dem Rechtsklick
    t = texte(menu)
    assert "Eigenschaften" in t and "Löschen\tEntf" in t and "Runde hier öffnen" in t
    assert any(x.startswith("Zur Ecke machen") for x in t) and any(x.startswith("Rund machen") for x in t)
    assert "Ganze Strecke zeigen\tPos1" in t and "Werkzeug" in t           # Untermenü mit den Werkzeugen
    w.category.setCurrentIndex(w.category.findData("fahrbahn"))
    next(a for a in menu.actions() if a.text() == "Eigenschaften").trigger()
    assert w.category.currentData() == "object"
    menu.close()


def test_rechtsklick_auf_linie_und_leere_flaeche(fenster):
    w = fenster
    a, b = punkt_ansicht(w, 0), punkt_ansicht(w, 1)
    menu = w.map.open_context_menu((a + b) / 2)
    t = texte(menu)
    assert "Punkt hier einfügen" in t
    vorher = len(w.document.points)
    next(x for x in menu.actions() if x.text() == "Punkt hier einfügen").trigger()
    assert len(w.document.points) == vorher + 1
    menu.close()
    leer = w.map.open_context_menu(QPointF(8, w.map.viewport().height() - 60))
    assert w.map.target_at(QPointF(8, w.map.viewport().height() - 60))["art"] == "leer"
    assert "Ganze Strecke zeigen\tPos1" in texte(leer) and "Eigenschaften" not in texte(leer)
    leer.close()


def test_menuetaste_oeffnet_das_kontextmenue(fenster):
    w = fenster
    vp = w.map.viewport()
    QApplication.sendEvent(vp, QContextMenuEvent(QContextMenuEvent.Keyboard, QPoint(30, 30), vp.mapToGlobal(QPoint(30, 30))))
    assert w.map.context_menu is not None
    w.map.context_menu.close()


def test_zoomleiste_und_massstab(fenster):
    w = fenster
    bar = w.map.zoom_bar
    assert bar.isVisible() and bar.geometry().left() < 40
    assert bar.geometry().bottom() > w.map.viewport().height() - 60          # unten links
    vorher = w.map.transform().m11()
    w.map.zoom_buttons["in"].click()
    assert w.map.transform().m11() == pytest.approx(vorher * 1.2, rel=1e-3)
    w.map.zoom_buttons["out"].click()
    assert w.map.transform().m11() == pytest.approx(vorher, rel=1e-3)
    w.apply_feature("massstab", False)
    assert not bar.isVisible()
    w.apply_feature("massstab", True)
    assert bar.isVisible()


def test_menue_karte_und_fensterweite_werkzeugtasten(fenster):
    w = fenster
    titel = [a.text() for a in w.menuBar().actions()]
    assert "&Karte" in titel and titel.index("&Karte") < titel.index("&Werkzeuge")
    assert set(w.tool_menu_actions) == {"auswahl", "punkte", "umgebung", "streuen", "nachzeichnen", "kameras"}
    assert w.tool_menu_actions["punkte"].text().endswith("\tP")
    w.tool_menu_actions["punkte"].trigger()
    assert w.map.mode == "punkte" and w.tool_menu_actions["punkte"].isChecked()
    w.set_mode("auswahl")
    # Taste im Fenster (kein Feld verbraucht sie) wechselt das Werkzeug …
    QApplication.sendEvent(w, QKeyEvent(QEvent.KeyPress, Qt.Key_P, Qt.NoModifier, "p"))
    assert w.map.mode == "punkte"
    w.set_mode("auswahl")
    # … ein Textfeld oder die Eigenschaftentabelle behält ihre Buchstaben
    w.results.setCurrentWidget(w.issue_panel)
    w.issue_search.setFocus()
    QTest.keyClick(w.issue_search, Qt.Key_P)
    assert w.map.mode == "auswahl" and w.issue_search.text() == "p"
    w.issue_search.clear()
    QTest.keyClick(w.properties, Qt.Key_P)
    assert w.map.mode == "auswahl"


def test_hinweiszeile_der_3d_ansicht(fenster):
    pytest.importorskip("PySide6.QtQuick3D")
    from mapeditor.ansicht3d_ui import Ansicht3D
    w = fenster
    a = Ansicht3D(w)
    w.ansicht_3d = a
    try:
        a.show()
        QApplication.processEvents()
        assert a.hinweis.isVisible() and "W A S D" in a.hinweis.text() and "Tab" in a.hinweis.text()
        a.bearbeiten.setChecked(True)
        assert a.hinweis.text().startswith("Bearbeiten")
        a.bearbeiten.setChecked(False)
        a.kamera_setzen("onboard")
        assert "Leertaste" in a.hinweis.text()
        w.apply_feature("kartenhinweise", False)                 # „Hinweisschilder“ aus: auch in 3D
        assert not a.hinweis.isVisible()
        w.apply_feature("kartenhinweise", True)
        assert a.hinweis.isVisible()
        assert a.hinweis.geometry().bottom() >= a.view.height() - 20     # unten
    finally:
        w.ansicht_3d = None
        a.close()
