"""Höhenkarte und Geländepinsel im Editor (G1/G3, 8.12.2026).

- gleiches Format wie der Werkzeugkasten (``ego-werkzeuge/strecke/hoehenkarte.py``) in beiden Richtungen;
- Pinsel: Heben, Senken, Glätten, Ebnen, Löschen;
- Malen auf der Karte (Werkzeug Umgebung): ein Strich = ein Undo-Schritt, Strg+Z stellt wieder her;
- 3D-Boden folgt der Karte fern der Strecke, an der Strecke nicht.
"""
import sys

import numpy as np
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from mapeditor import ansicht3d, hoehenkarte as hk
from mapeditor.window import MainWindow
from conftest import ROOT

sys.path.insert(0, str(ROOT / "ego-werkzeuge"))
from strecke import hoehenkarte as werkzeug_hk  # noqa: E402


def test_format_wie_werkzeugkasten():
    k = hk.feld_karte((104.0, 0.0, -397.0))
    X, Z = k.gitter()
    k.H = 12.0 * np.exp(-((X - 100) ** 2 + (Z - 300) ** 2) / 20000.0)
    k.H[:5, :5] = np.nan
    w = werkzeug_hk.dekodieren(hk.kodieren(k))
    assert np.nanmax(np.abs(w.H - k.H)) <= 0.025 and np.isnan(w.H[0, 0]) and (w.x0, w.z0) == (round(k.x0, 3), round(k.z0, 3))
    zurueck = hk.dekodieren(werkzeug_hk.kodieren(w))
    assert np.array_equal(np.isnan(zurueck.H), np.isnan(w.H))
    wf = werkzeug_hk.feld_karte((104.0, 0.0, -397.0))
    assert (wf.x0, wf.z0, wf.nx, wf.nz) == (k.x0, k.z0, k.nx, k.nz)       # gleiches Raster wie der Bau


def test_pinselarten():
    k = hk.feld_karte((0.0, 0.0, 0.0))
    assert hk.pinsel(k, "heben", 0, 0, 40, 5, basis=2.0)
    mitte = float(k.abtasten(np.array([0.0]), np.array([0.0]))[0])
    assert 6.5 < mitte <= 7.0 and np.isfinite(k.H).sum() < 120          # nur im Pinselkreis gesetzt
    hk.pinsel(k, "senken", 0, 0, 40, 2, basis=2.0)
    assert float(k.abtasten(np.array([0.0]), np.array([0.0]))[0]) < mitte
    spitze = np.nanmax(k.H)
    hk.pinsel(k, "glaetten", 0, 0, 40, 1)
    assert np.nanmax(k.H) < spitze
    hk.pinsel(k, "ebnen", 0, 0, 40, 1, ziel=2.0)
    hk.pinsel(k, "ebnen", 0, 0, 40, 1, ziel=2.0)
    assert abs(float(k.abtasten(np.array([0.0]), np.array([0.0]))[0]) - 2.0) < 1.0
    hk.pinsel(k, "loeschen", 0, 0, 40, 1)
    assert np.isnan(k.abtasten(np.array([0.0]), np.array([0.0]))[0])


def test_malen_auf_der_karte_undo_und_3d(app, point_project):
    w = MainWindow(point_project, auto_preview=False)
    w.show()
    w.map.fit_track()
    QTest.qWait(30)
    try:
        w.env_panel.brush_radius.setValue(80)
        w.env_panel.brush_strength.setValue(6)
        w.env_panel.brush_button.setChecked(True)
        assert w.map.terrain_brush == {"art": "heben", "radius_m": 80.0, "staerke_m": 6.0} and w.map.mode == "umgebung"
        vp = w.map.viewport()
        a = vp.rect().center() + QPoint(-40, 0)
        b = vp.rect().center() + QPoint(40, 0)
        QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, a)
        for k in range(1, 9):
            QTest.mouseMove(vp, a + (b - a) * (k / 8))
        QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, b)
        eintrag = (w.document.env.get("gelaende") or {}).get("hoehenkarte")
        assert eintrag is not None and w.document.undo.count() == 1
        karte = hk.dekodieren(eintrag)
        s = w.map.mapToScene(vp.rect().center())
        assert float(karte.abtasten(np.array([s.x()]), np.array([s.y()]))[0]) > 5.0
        _k, bild = w.map._hoehenbild()
        assert bild is not None and bild.width() == karte.nx
        # 3D-Boden: fern der Strecke die Sollhöhe, ohne Karte nicht
        from types import SimpleNamespace
        from mapeditor.project import point_xyz
        punkte = [point_xyz(p) for p in w.document.project.raw["mittellinie"]["punkte"]]
        v = np.array(punkte, np.float32)
        n = len(v)
        szene = SimpleNamespace(vertices=v, dreiecke=np.array([[i, (i + 1) % n, (i + 2) % n] for i in range(n)], np.uint32),
                                oberflaeche=np.zeros(n, np.int32), namen=["asphalt"])
        voll = hk.feld_karte(w.document.project.manifest.get("versatz", [0, 0, 0]))
        voll.H[:] = 20.0
        mit = ansicht3d.boden(szene, {"hoehenkarte": hk.kodieren(voll)})
        ohne = ansicht3d.boden(szene, {})
        hub = mit["pos"][:, 1] - ohne["pos"][:, 1]
        nah = np.min(np.hypot(mit["pos"][:, None, 0] - v[None, :, 0], mit["pos"][:, None, 2] - v[None, :, 2]), axis=1)
        assert float(np.max(hub)) > 10.0 and float(np.max(np.abs(hub[nah < 4.0]))) < 0.5   # an der Strecke unverändert
        w.document.undo.undo()
        assert "hoehenkarte" not in (w.document.env.get("gelaende") or {})
        w.document.undo.redo()
        w.env_panel.map_remove_button.click()
        assert "hoehenkarte" not in (w.document.env.get("gelaende") or {})
    finally:
        w.document.undo.setClean()
        w.close()
