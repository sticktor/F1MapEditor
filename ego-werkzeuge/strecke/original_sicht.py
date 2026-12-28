"""Sichtbarkeit (PVS) nach einem Umbau des Originalgeländes (25.12.2026, ``docs/original_1zu1.md``).

Das Spiel führt für jede Stelle der Strecke eine Liste der sichtbaren Objekte. Ein Geländestück heißt darin nach Ebene, Instanz und
Rasterfeld (``Terrain$PhysicsTerrain_x19_y0``). Daraus folgt zweierlei: Der Umbau muss das Raster des Originals behalten
(``grafik_terrain.TerrainRaster.aus_terrain``), sonst gelten die Sichtbarkeiten fremder Felder und das Gelände verschwindet. Und ein
Feld, in das neue Geometrie kommt, war vielleicht von mancher Stelle nicht zu sehen (hinter einem Hügel): Es wird überall sichtbar.
"""
from typing import Dict, Iterable, Optional, Set, Tuple

import numpy as np

from ego import pvs

Feld = Tuple[int, int]


def felder(codes: Iterable[int]) -> Set[Feld]:
    """Rasterfelder (x, z) aus den Adressen der Geländeknoten."""
    return {(int(c) & 65535, int(c) >> 16) for c in codes}


def felder_der_netze(raster, netze) -> Set[Feld]:
    """Rasterfelder, in denen Dreiecke der Netze liegen."""
    aus = set()
    for n in netze:
        if len(n.dreiecke):
            aus |= felder(np.unique(raster.zellen(np.asarray(n.positionen, "<f4"), np.asarray(n.dreiecke))))
    return aus


def nummern_im_pvs(eintraege, alle: Set[Feld]) -> Optional[Dict[Feld, int]]:
    """Objektnummern eines Geländes in der Sichtbarkeitsliste: die Namensgruppe, die am besten zu seinen Feldern passt."""
    beste = max(pvs.gelaendefelder(eintraege).values(), key=lambda g: len(alle & set(g)) / max(1, len(alle | set(g))), default=None)
    if beste is None or len(alle & set(beste)) < 0.9 * len(alle) or len(beste) > 1.1 * len(alle):
        return None
    return beste


def gelaende_zeigen(archiv, alle: Set[Feld], neu: Set[Feld], log=print) -> dict:
    """Felder ``neu`` des Geländes mit den Feldern ``alle`` (Original) von überall sichtbar machen."""
    kopf = [r for r in archiv.resources if r.resource_type == "PVSObjIDRes"]
    daten = [r for r in archiv.resources if r.resource_type == "PVSVisRes"]
    if len(kopf) != 1 or len(daten) != 1:                       # Madrid, Silverstone rückwärts: alles ist immer sichtbar
        return {"felder": 0, "zellen": 0, "hinweis": "keine Sichtbarkeitsdaten"}
    nummern = nummern_im_pvs(pvs.obj_lesen(kopf[0].data()), alle)
    if nummern is None:
        log("Sichtbarkeit: Gelände steht nicht in der Liste, es bleibt überall sichtbar")
        return {"felder": 0, "zellen": 0, "hinweis": "Gelände nicht in der Liste"}
    ids = [nummern[f] for f in neu if f in nummern]
    if not ids:
        return {"felder": 0, "zellen": 0}
    vis = pvs.vis_lesen(daten[0].data())
    zellen = pvs.objekte_zeigen(vis, ids)
    if zellen:
        daten[0].set_fragment_data(0, pvs.vis_schreiben(vis))
    log("Sichtbarkeit: %d Geländefelder mit neuer Strecke von überall sichtbar (%d von %d Zellen geändert)" % (
        len(ids), zellen, len(vis.zellen)))
    return {"felder": len(ids), "zellen": zellen}
