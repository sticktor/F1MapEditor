"""Pit wall at the pit exit (PR #10): the wall end follows the wall, and wall triangles across the pit driving line are
removed even when their midpoint is outside the clearance around the pit-lane centre."""
import json

import numpy as np

from conftest import ROOT


def test_build_removes_wall_crossing_offset_pit_exit(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "ego-werkzeuge"))
    from strecke import pruefregeln, spiel_geometrie

    # Pit lane 4 m wide: centre at z = 5, so the old clearance is 4 / 2 - 0.5 = 1.5 m (z 3.5 … 6.5).
    # The driving line runs offset towards the wall at z = 3.
    centre = [[0, 0, 5], [40, 0, 5]]
    drive = [[0, 0, 3], [40, 0, 3]]
    vertices = np.array([
        [20, 0, 4], [20, 1, 4], [20, 0, -10],     # vertical face across the driving line, midpoint 5.7 m away
        [10, 1, 4], [14, 1, 4], [12, 1, -8],      # top face across the driving line, midpoint 5 m away
        [0, 0, 1], [40, 0, 1], [40, 1, 1],        # regular wall beside the lane: stays
        [0, 0, 4], [40, 0, 4], [40, 0, 6],        # asphalt on the line: not a wall, stays
    ], dtype=float)
    triangles = np.arange(len(vertices)).reshape(-1, 3)
    surfaces = np.array([0, 0, 0, 1])
    names = ["mauer", "asphalt"]
    # The distance check alone keeps all three walls: only the crossing check finds the first two
    assert len(pruefregeln.mauer_auf_boxenlinie(vertices, triangles, surfaces, names,
                                                np.asarray(centre, float)[:, [0, 2]], 4.0)) == 0
    logic = {
        "boxengasse": {"mitte_position": centre, "position": drive},
        "spielformate": {"TrackSpace": {"splines": [{"closed": False, "position": drive}]}},
    }
    (tmp_path / "strecke_logik.json").write_text(json.dumps(logic), encoding="utf-8")
    kept, classes = spiel_geometrie._mauer_auf_boxenlinie_entfernen(
        tmp_path / "strecke.npz", vertices, triangles, surfaces, names, {"boxengasse": {"breite": 4.0}},
    )
    np.testing.assert_array_equal(kept, triangles[2:])
    np.testing.assert_array_equal(classes, surfaces[2:])


def test_pit_wall_end_ignores_offsets_elsewhere(monkeypatch):
    """The last quad of a pit wall used the widest offset of the whole wall run: a bulge in the middle of the wall
    moved its end sideways into the pit exit. Now only the bulge itself may change."""
    monkeypatch.syspath_prepend(str(ROOT / "ego-werkzeuge"))
    from strecke import definition, geometrie, mittellinie, querprofil

    data = json.loads((ROOT / "ego-werkzeuge" / "strecke" / "beispiele" / "teststrecke.json").read_text(encoding="utf-8"))
    defn = definition.aus_dict(data)
    ml = mittellinie.Mittellinie(defn)
    pk = defn.param["kurven"]
    curves = mittellinie.kurven_finden(ml, pk["kruemmung_schwelle"], pk["mindestwinkel_grad"], pk["zusammenfassen_m"])
    qp = querprofil.querprofil_berechnen(ml, defn.param, curves)
    wall = np.isfinite(np.asarray(qp.boxenmauer, float))
    start = int(np.flatnonzero(wall & ~np.roll(wall, 1))[0])
    run = (start + np.arange(int(wall.sum()))) % len(wall)        # wall run in driving direction (may wrap)
    assert wall[run].all() and len(run) > 100
    plain = np.where(wall, 4.0, np.nan)
    bulge = plain.copy()
    bulge[run[len(run) * 2 // 5: len(run) * 3 // 5]] = 24.0
    meshes = []
    for offsets in (plain, bulge):
        qp.boxenmauer = offsets
        meshes.append(geometrie.netz_erzeugen(ml, qp, defn.param))
    a, b = meshes
    assert a["vertices"].shape == b["vertices"].shape
    changed = np.flatnonzero(np.abs(a["vertices"] - b["vertices"]).max(1) > 1e-6)
    assert len(changed)
    ends = ml.stationen(np.array([qp.s[run[-1]], qp.s[run[0]]])).punkt(np.zeros(2))[:, [0, 2]]
    nearest = np.linalg.norm(b["vertices"][changed][:, None, [0, 2]] - ends[None], axis=2).min()
    assert nearest > 100, "wall end moved by a bulge %.0f m away" % nearest
