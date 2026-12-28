"""Schilder, Leuchtflächen und Kleinteile entfernen, deren Gebäude mit dem Baufeld geräumt wurde (27.12.2026, docs/traeger_andere.md).

``spiel_welt.welt_aufraeumen`` entscheidet je Instanz nach ihrem Ursprung. Bei zusammengesetzten Gebäuden liegt der irgendwo: Auf Las Vegas
hatte das Hotel seinen Ursprung noch im Baufeld und verschwand, die Schriftzüge „Wynn“ und „Encore“ an seinen Fassaden lagen außerhalb und
schwebten 170 m über dem Boden. In Montreal hingen Flaggen einer entfernten Tribüne in der Luft.

Ein verbliebenes Objekt des Trägers entfällt, wenn alles zutrifft:

1. Seine Mitte liegt im Hüllkasten eines entfernten Gebäudes (``RAND_M`` Zugabe), gemessen in dessen eigener, gedrehter Lage.
2. Sie liegt in keinem Hüllkasten eines stehen gebliebenen Gebäudes. Horizontkulissen zählen nicht, ihr Kasten umfasst die ganze Strecke.
   Liegt sie in beiden (Kästen großer Häuser enthalten viel Luft), gehört das Objekt zu dem Gebäude, dessen Flächen näher sind.
3. Sein Fuß hängt mehr als ``SCHWEBT_M`` über dem Gelände. Was auf eigenem Boden steht (Laternen, Zäune, Tafeln), bleibt.

Bäume, Fahrzeuge, Barrieren, Gebäude und Gelände (``EIGENSTAENDIG``) bleiben immer, ebenso alles, was der EventGraph anspricht.
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Set, Tuple

import numpy as np

from ego import grafik, grafik_terrain

#: Zugabe um den Hüllkasten eines Gebäudes: Schilder stehen etwas vor der Fassade
RAND_M = 3.0
#: Fuß so hoch über dem Gelände = hängt in der Luft (gemessen: Stehendes bis 1,1 m, Hängendes ab 1,7 m)
SCHWEBT_M = 1.5
#: dieselbe Grenze ohne Gelände darunter, gemessen ab dem Fuß des Gebäudes (der liegt an Hängen bis 4 m unter dem Boden daneben)
SCHWEBT_OHNE_GELAENDE_M = 5.0
#: Mindestmaße eines Gebäudes, das etwas tragen kann (kürzere waagerechte Kante, Höhe); schließt Tafeln, Masten und Zäune aus
TRAEGT_BREITE_M, TRAEGT_HOEHE_M = 4.0, 5.0
#: Ab dieser Ausdehnung ist ein Modell Horizontkulisse, kein Gebäude
KULISSE_M = 1500.0
#: Ebenen, deren Modelle nichts tragen: Anbauteile, Pflanzen, Fahrzeuge, Kulisse, Unsichtbares
TRAEGT_NICHT = re.compile(r"sky|vfx|emissive|window|sign|light|decal|tree|foliage|vehicle|terrain|sponsor|scenery|landscape|barriers|crowd", re.I)
#: Ebenen, deren Modelle auf eigenem Boden stehen oder selbst Gebäude sind
EIGENSTAENDIG = re.compile(r"sky|vfx|decal|tree|foliage|groundcover|vehicle|barriers|terrain|scenery|landscape|building|garages|crowd", re.I)


class Kasten:
    """Hüllkasten eines Modells an seinem Platz (Zeilenvektoren: Welt = Modell · Matrix)."""

    def __init__(self, unten, oben, matrix):
        m = np.asarray(matrix, float).reshape(4, 4)
        self.unten, self.oben = np.asarray(unten, float), np.asarray(oben, float)
        self.ort, self.achsen = m[3, :3], m[:3, :3]
        self.massstab = np.linalg.norm(self.achsen, axis=1)
        e = np.array([[x, y, z] for x in (self.unten[0], self.oben[0]) for y in (self.unten[1], self.oben[1])
                      for z in (self.unten[2], self.oben[2])]) @ self.achsen + self.ort
        self.lo, self.hi = e.min(0), e.max(0)
        self.mitte = (self.lo + self.hi) / 2
        self._inv = np.linalg.inv(self.achsen) if abs(np.linalg.det(self.achsen)) > 1e-9 else None

    def traegt(self) -> bool:
        b, h, t = self.hi - self.lo
        return self._inv is not None and min(b, t) >= TRAEGT_BREITE_M and h >= TRAEGT_HOEHE_M and max(b, t) <= KULISSE_M

    def enthaelt(self, punkt, rand: float = RAND_M) -> bool:
        if ((punkt < self.lo - rand) | (punkt > self.hi + rand)).any():
            return False
        q, r = (punkt - self.ort) @ self._inv, rand / self.massstab
        return bool(((q >= self.unten - r) & (q <= self.oben + r)).all())


def gelaende_hoehen(archiv, punkte) -> np.ndarray:
    """Höchstes gerendertes Gelände (alle TerrainRes) je Punkt (x, z); NaN ohne Gelände."""
    punkte = np.asarray(punkte, float).reshape(-1, 2)
    aus = np.full(len(punkte), np.nan)
    for r in list(archiv):
        if r.resource_type != "TerrainRes":
            continue
        for netz in grafik_terrain.terrain_lesen(archiv, r.identifier):
            p, dreiecke = np.asarray(netz.positionen, float)[:, :3], np.asarray(netz.dreiecke, np.int64)
            x, z = p[:, 0][dreiecke], p[:, 2][dreiecke]
            x0, x1, z0, z1 = x.min(1), x.max(1), z.min(1), z.max(1)
            for n, (px, pz) in enumerate(punkte):
                k = np.flatnonzero((x0 <= px) & (x1 >= px) & (z0 <= pz) & (z1 >= pz))
                a, b, c = (p[dreiecke[k, j]] for j in range(3))
                d = (b[:, 2] - c[:, 2]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 2] - c[:, 2])
                ok = np.abs(d) > 1e-9
                a, b, c, d = a[ok], b[ok], c[ok], d[ok]
                u = ((b[:, 2] - c[:, 2]) * (px - c[:, 0]) + (c[:, 0] - b[:, 0]) * (pz - c[:, 2])) / d
                v = ((c[:, 2] - a[:, 2]) * (px - c[:, 0]) + (a[:, 0] - c[:, 0]) * (pz - c[:, 2])) / d
                innen = (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6)
                if innen.any():
                    aus[n] = np.fmax(aus[n], (u * a[:, 1] + v * b[:, 1] + (1 - u - v) * c[:, 1])[innen].max())
    return aus


def _flaechen(idx, kennung: str, matrix) -> np.ndarray:
    """Dreiecke (n, 3, 3) des feinsten Detailgrads eines Modells in Weltlage."""
    from . import original_welt
    modell = grafik.GfxModell.aus_bytes(idx[grafik.modell_kennung(grafik.basis_kennung(kennung))].data())
    return np.concatenate([original_welt._in_welt(P, matrix) for _ib, _start, _ind, P, _oft in original_welt._zeichnungen(idx, modell, {0})])


def abstand(punkte, dreiecke) -> float:
    """Kleinster Abstand der Punkte (n, 3) zu den Dreiecken (m, 3, 3)."""
    a, b, c = (dreiecke[:, j] for j in range(3))
    n = np.cross(b - a, c - a)
    nn = (n * n).sum(1)
    flach, nenner = nn < 1e-12, np.maximum(nn, 1e-12)
    klein = np.inf
    for p in np.asarray(punkte, float):
        for u, v in ((a, b), (b, c), (c, a)):                # Kanten
            k = v - u
            t = np.clip(((p - u) * k).sum(1) / np.maximum((k * k).sum(1), 1e-12), 0, 1)
            klein = min(klein, float(np.linalg.norm(u + t[:, None] * k - p, axis=1).min()))
        g = (np.cross(b - a, p - a) * n).sum(1) / nenner     # Lot trifft das Innere
        f = (np.cross(p - a, c - a) * n).sum(1) / nenner
        innen = ~flach & (g >= 0) & (f >= 0) & (g + f <= 1)
        if innen.any():
            klein = min(klein, float((np.abs(((p - a) * n).sum(1)) / np.sqrt(nenner))[innen].min()))
    return klein


def finden(archiv, entfernt: Iterable[Tuple[str, object]], geblieben: Iterable[Tuple[str, object]], pruefbar) -> Dict[str, Set[object]]:
    """``entfernt``/``geblieben``: Paare (Ebene, Instanz) nach dem Räumen; ``pruefbar(ebene, instanz)``: Darf dieses verbliebene Objekt
    überhaupt entfallen? Rückgabe: Ebene → IDs der verwaisten Instanzen."""
    idx = grafik._als_index(archiv)
    masse: Dict[str, Optional[tuple]] = {}

    def kasten(i) -> Optional[Kasten]:
        if not i.modell or i.matrix is None:
            return None
        k = grafik.modell_kennung(grafik.basis_kennung(i.modell))
        if k not in masse:
            try:
                m = grafik.GfxModell.aus_bytes(idx[k].data())
                masse[k] = (m.aabb_min, m.aabb_max)
            except (KeyError, ValueError):
                masse[k] = None
        return Kasten(*masse[k], i.matrix) if masse[k] else None

    def gebaeude(paare) -> List[Kasten]:
        aus = []
        for ebene, i in paare:
            k = None if TRAEGT_NICHT.search(ebene) else kasten(i)
            if k is not None and k.traegt():
                k.instanz = i
                aus.append(k)
        return aus

    def gehoert_stehendem(i, halter, stehend) -> bool:
        if not stehend:
            return False
        try:
            ecken = np.unique(_flaechen(idx, i.modell, i.matrix).reshape(-1, 3).round(2), axis=0)
            ecken = ecken[::max(1, len(ecken) // 40)]
            nah = [min(abstand(ecken, _flaechen(idx, k.instanz.modell, k.instanz.matrix)) for k in ks) for ks in (halter, stehend)]
        except (KeyError, ValueError, IndexError):           # Geometrie nicht lesbar: im Zweifel stehen lassen
            return True
        return nah[1] <= nah[0]

    weg = gebaeude(entfernt)
    if not weg:
        return {}
    geblieben = list(geblieben)
    kandidaten = []
    for ebene, i in geblieben:
        if EIGENSTAENDIG.search(ebene) or not pruefbar(ebene, i):
            continue
        k = kasten(i)
        halter = [w for w in weg if w.enthaelt(k.mitte)] if k is not None else []
        if halter:
            kandidaten.append((ebene, i, k, halter))
    if not kandidaten:
        return {}
    steht = gebaeude((e, i) for e, i in geblieben if all(i is not c[1] for c in kandidaten))
    kandidaten = [c for c in kandidaten if not gehoert_stehendem(c[1], c[3], [s for s in steht if s.enthaelt(c[2].mitte)])]
    if not kandidaten:
        return {}
    boden = gelaende_hoehen(archiv, [c[2].mitte[[0, 2]] for c in kandidaten])
    aus: Dict[str, Set[object]] = {}
    for (ebene, i, k, halter), h in zip(kandidaten, boden):
        if k.lo[1] - (h if np.isfinite(h) else min(w.lo[1] for w in halter)) > (SCHWEBT_M if np.isfinite(h) else SCHWEBT_OHNE_GELAENDE_M):
            aus.setdefault(ebene, set()).add(i.uniqueid)
    return aus
