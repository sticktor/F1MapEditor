"""Auswahl per Ziehen verschieben: Verschiebegriff neben dem Drehgriff und die markierte Linie – mit echten Mausereignissen."""

import copy

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from mapeditor.project import Project, point_xyz
from mapeditor.window import MainWindow
from conftest import EXAMPLES
from test_journeys import undo
from test_rotation import select_all, square, view_point  # noqa: F401  (square: Fixture)


def ziehen(w, start, ziel, loslassen=True):
    QTest.mousePress(w.map.viewport(), Qt.LeftButton, pos=start)
    QTest.mouseMove(w.map.viewport(), ziel, delay=15)
    if loslassen:
        QTest.mouseRelease(w.map.viewport(), Qt.LeftButton, pos=ziel)
        QTest.qWait(10)


def ueberfahren(w, pos):
    """Mausbewegung ohne Taste (``QTest.mouseMove`` meldet die Taste eines früheren Tests mit)."""
    event = QMouseEvent(QEvent.MouseMove, QPointF(pos), w.map.viewport().mapToGlobal(QPointF(pos)),
                        Qt.NoButton, Qt.NoButton, Qt.NoModifier)
    QApplication.sendEvent(w.map.viewport(), event)


def orte(w):
    return [(point_xyz(p)[0], point_xyz(p)[2]) for p in w.document.points]


def test_griff_nur_bei_mehreren_punkten(square):
    w = square
    assert w.map.move_handle() is None
    w.document.select(0)
    assert w.map.move_handle() is None
    w.document.select_many({0, 1}, 0)
    assert w.map.move_handle() is not None
    # Griffe überdecken sich nicht, jeder wird für sich getroffen
    assert w.map.grip_at(w.map.move_handle()) == "schieben"
    assert w.map.grip_at(w.map.rotation_handle()[0]) == "drehen"


def test_griff_verschiebt_nur_die_auswahl_in_einem_schritt(square):
    w = square
    w.document.select_many({1, 2}, 1)
    before = copy.deepcopy(w.document.project.raw)
    start = w.map.move_handle().toPoint()
    a, b = view_point(w, 0, 0), view_point(w, 40, 20)
    ziehen(w, start, start + (b - a), loslassen=False)
    assert w.document.project.raw == before                      # Entwurf erst beim Loslassen übernommen
    assert w.map.input["pos"][1][0] == pytest.approx(240, abs=2)
    QTest.mouseRelease(w.map.viewport(), Qt.LeftButton, pos=start + (b - a))
    assert w.document.undo.count() == 1
    neu = orte(w)
    assert neu[0] == (0, 0) and neu[3] == (0, 200)               # nicht gewählt: bleibt
    assert neu[1] == pytest.approx((240, 20), abs=2) and neu[2] == pytest.approx((240, 220), abs=2)
    assert neu[2][0] - neu[1][0] == pytest.approx(0, abs=1e-6)   # starr verschoben
    assert [point_xyz(p)[1] for p in w.document.points] == [2, 4, 0, 8]
    assert w.document.selected_indices == {1, 2}
    undo(w)
    assert w.document.project.raw == before


def test_markierte_linie_ziehen(square):
    w = square
    w.document.select_many({1, 2}, 1)
    assert w.map.marked_runs() == [[1, 2]]
    mitte = view_point(w, 200, 100)                              # zwischen den Punkten, weit weg von beiden
    assert w.map.nearest_object(QPointF(mitte))[1] > 30
    ziehen(w, mitte, view_point(w, 230, 100))
    assert w.document.undo.count() == 1
    neu = orte(w)
    assert neu[1] == pytest.approx((230, 0), abs=2) and neu[2] == pytest.approx((230, 200), abs=2)
    assert neu[0] == (0, 0) and neu[3] == (0, 200)


def test_nicht_markierte_linie_zieht_weiter_einen_rahmen(square):
    w = square
    w.document.select_many({1, 2}, 1)
    before = copy.deepcopy(w.document.project.raw)
    ziehen(w, view_point(w, 100, 0), view_point(w, 130, 30))     # Linie 0–1: nur ein Ende gewählt
    assert w.document.project.raw == before and w.document.undo.count() == 0
    assert w.document.selected_indices == set()


def test_klick_ohne_zug(square):
    w = square
    w.document.select_many({1, 2}, 1)
    QTest.mouseClick(w.map.viewport(), Qt.LeftButton, pos=w.map.move_handle().toPoint())
    assert w.document.selected_indices == {1, 2} and w.document.undo.count() == 0
    QTest.mouseClick(w.map.viewport(), Qt.LeftButton, pos=view_point(w, 200, 100))
    assert w.document.selected_indices == set() and w.document.undo.count() == 0       # wie auf leerer Karte


def test_escape_bricht_ab(square):
    w = square
    w.document.select_many({1, 2}, 1)
    before = copy.deepcopy(w.document.project.raw)
    start = w.map.move_handle().toPoint()
    ziehen(w, start, start + QPoint(60, 20), loslassen=False)
    QTest.keyClick(w.map, Qt.Key_Escape)
    QTest.mouseRelease(w.map.viewport(), Qt.LeftButton, pos=start + QPoint(60, 20))
    assert w.document.project.raw == before and w.document.undo.count() == 0
    assert w.map.input["pos"] == [point_xyz(p) for p in w.document.points]


def test_doppelklick_auf_griff_setzt_keinen_punkt(square):
    w = square
    w.document.select_many({1, 2}, 1)
    QTest.mouseDClick(w.map.viewport(), Qt.LeftButton, pos=w.map.move_handle().toPoint())
    assert len(w.document.points) == 4


def test_markierung_ueber_den_rundenschluss(square):
    w = square
    w.document.select_many({3, 0}, 0)
    assert w.map.marked_runs() == [[3, 0]]
    w.document.select_many({0, 2}, 0)
    assert w.map.marked_runs() == []                             # nicht zusammenhängend: keine Linie, Griff bleibt
    assert w.map.move_handle() is not None
    select_all(w)
    assert w.map.marked_runs() == [[0, 1, 2, 3, 0]]


def test_mauszeiger_zeigt_was_greift(square):
    w = square
    w.document.select_many({1, 2}, 1)
    QTest.qWait(50)                                              # Fenster ordnet sich nach der Auswahl neu an
    for ort, form in ((lambda: w.map.move_handle().toPoint(), Qt.SizeAllCursor),
                      (lambda: w.map.rotation_handle()[0].toPoint(), Qt.CrossCursor),
                      (lambda: view_point(w, 200, 100), Qt.SizeAllCursor)):
        ueberfahren(w, ort())
        assert w.map.cursor().shape() == form
    ueberfahren(w, view_point(w, 100, 100))
    assert w.map.hover_grip is None and w.map.cursor().shape() == Qt.ArrowCursor


def test_ganze_segmentstrecke_verschieben(app):
    w = MainWindow(Project.open(EXAMPLES / "teststrecke.json"), auto_preview=False)
    w.show()
    QTest.qWait(25)
    w.map.fit_track()
    try:
        w.document.select(0)
        assert w.map.move_handle() is None                       # einzelnes Segment: Strecke nicht verschiebbar
        select_all(w)
        before = copy.deepcopy(w.document.project.raw)
        start = w.map.move_handle().toPoint()
        a, b = view_point(w, 0, 0), view_point(w, 120, 60)
        ziehen(w, start, start + (b - a))
        after = w.document.project.raw["mittellinie"]
        assert after["segmente"] == before["mittellinie"]["segmente"]
        alt = before["mittellinie"].get("start", {})
        assert after["start"]["x"] - float(alt.get("x", 0)) == pytest.approx(120, abs=6)
        assert after["start"]["z"] - float(alt.get("z", 0)) == pytest.approx(60, abs=6)
        assert w.document.undo.count() == 1
        undo(w)
        assert w.document.project.raw == before
    finally:
        w.document.undo.setClean()
        w.close()
