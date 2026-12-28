"""Objekte des Originals nur dort entfernen, wo die geänderte Strecke liegt (24.12.2026, docs/original_1zu1.md).

``ausschneiden`` arbeitet mit den Gebieten aus ``original_gelaende.Ersetzer``:

* **Ausschnitt** (neue Strecke samt Anschluss): Kleine Gegenstände, die dort stehen, entfallen.
* **Fahrraum** (zwischen den neuen Barrieren, bis 3 m über der Fahrbahn): Von großen Modellen zählt ihre Geometrie, nicht ihr
  Hüllkasten. Bis 25.12.2026 reichte der Kasten; in Monaco verschwanden bei einer verschobenen Kurve der Tunnelbau (202 m) und eine
  Häuserzeile (330 m), obwohl nichts davon im Weg stand, und die Zuschauer auf den Balkonen schwebten in der Luft. Von einmaligen großen
  Modellen entfallen nur die Dreiecke im Fahrraum, solange das höchstens ``AUSSCHNITT_MAX`` ihrer Fläche ist.
* **Zuschauer** gehen mit dem Gebäude, auf dem sie stehen: bleibt es, bleiben sie, entfällt es, entfallen sie.
* **Alte Strecke** des geänderten Stücks: Barrieren, Aufkleber, Tafeln und Lichter der Strecke entfallen, Bäume und Gebäude bleiben. Am
  offenen Rand (``original_rand``) endet sie hinter dem Randstein, die Barrieren des Originals bleiben.
* **Modelle in Weltlage** (Werbebanden, Baumgruppen, Tunnel: ein Netz für viele Orte): nur die Dreiecke im Gebiet werden im
  Indexpuffer entartet, das Modell bleibt.

Ebenen der Logik, Fahrzeuge, Kameras, Klang und Licht bleiben immer; Instanzen, auf die der EventGraph verweist, auch.
"""
from __future__ import annotations

import collections
import re
from typing import Dict, List, Optional

import numpy as np

from ego import grafik, pkg

#: Ebenen mit Gegenständen, die im Ausschnitt entfallen (Kurzname ohne Streckencode)
GEGENSTAENDE = re.compile(r"^(barriers|dressing|decal|floodlights|objects_|offtrack_vehicles|buildings|speedtrees|trees|foliage|landscape|"
                          r"scenery|drs$|zone_signs|terrain_sponsors|braking_boards|animatedcharacters|.*crowd$|sponsor)")
#: davon Teile der Strecke selbst: entfallen auch an der alten Strecke
STRECKENTEILE = re.compile(r"^(barriers|decal|objects_sponsors|objects_decals|drs$|zone_signs|terrain_sponsors|braking_boards|marshal-crowd)")
#: Aufkleber (Bremsspuren, Schmutz) reichen über den Rand der alten Strecke hinaus: ``Ersetzer.spuren`` statt ``alt``
AUFKLEBER = re.compile(r"^(decal|objects_decals)")
#: Vorlagen in diesen Ebenen, die keine Gegenstände sind (Platzierung der Zuschauer, Lichtsteuerung)
BLEIBT = ("CrowdPlacement",)
#: Ab dieser Ausdehnung zählt der Grundriss eines Modells statt nur seines Ursprungs
GROSS_M = 4.0
#: Ab dieser Ausdehnung zählt der Ursprung nicht mehr (bei Gebäuden liegt er irgendwo), nur noch die Geometrie im Fahrraum
GEBAEUDE_M = 12.0
#: Höhe über der neuen Fahrbahn (m), in der kein Bauteil des Originals stehen darf; Brücken, Tunneldecken und Lampen liegen darüber
FREI_HOEHE_M = (-0.1, 3.0)
#: dieselbe Obergrenze für Bäume und Büsche: Äste hängen auch im Original über der Fahrbahn
FREI_PFLANZEN_M = 2.0
#: Bauteile bis zu dieser Fläche (m²) im Fahrraum stören nicht: Rundung am Rand der Barriere
UNERHEBLICH_M2 = 0.3
#: Größter Anteil der Oberfläche eines einmaligen Modells, den der Ausschnitt wegnimmt; darüber entfällt das Modell ganz
AUSSCHNITT_MAX = 0.3
PFLANZEN = re.compile(r"^(speedtrees|trees|foliage)")


def _grundriss(modell, matrix) -> np.ndarray:
    """Ecken des Hüllquaders in der Draufsicht (4, 2), Spielwelt."""
    a, b = np.asarray(modell.aabb_min, float), np.asarray(modell.aabb_max, float)
    e = np.array([[x, (a[1] + b[1]) / 2, z, 1.0] for x, z in ((a[0], a[2]), (b[0], a[2]), (b[0], b[2]), (a[0], b[2]))])
    return (e @ np.asarray(matrix, float).reshape(4, 4))[:, (0, 2)]


def _ragt_hinein(ecken: np.ndarray, gebiet) -> bool:
    """Liegt ein Punkt des Grundrisses (Raster 2 m) im Gebiet?"""
    n = max(2, int(np.ceil(np.linalg.norm(ecken[1] - ecken[0]) / 2.0)) + 1)
    m = max(2, int(np.ceil(np.linalg.norm(ecken[3] - ecken[0]) / 2.0)) + 1)
    u, v = np.meshgrid(np.linspace(0, 1, min(n, 60)), np.linspace(0, 1, min(m, 60)))
    p = ecken[0] + u.ravel()[:, None] * (ecken[1] - ecken[0]) + v.ravel()[:, None] * (ecken[3] - ecken[0])
    return bool(gebiet.enthaelt(p).any())


#: Aus einer Tribüne wird der Streifen über der neuen Fahrbahn in ganzer Höhe geschnitten; nur bis ``FREI_HOEHE_M`` hinge der obere Teil mit
#: seinen Zuschauern in der Luft (Spielberg, neue Boxenausfahrt, 28.12.2026). Häuser behalten ihre oberen Stockwerke (Monaco)
TRIBUENE, TRIBUENE_HOCH_M = re.compile(r"grand_?stand|tribune|bleacher", re.IGNORECASE), 60.0


class Fahrraum:
    """Raum zwischen den neuen Barrieren über der neuen Fahrbahn. ``gebiet``: Draufsicht (``enthaelt``), ``bahn``: Punkte der Fahrbahn
    (n, 3) in höchstens etwa 2 m Abstand. Sie geben die Höhe: tiefster und höchster Punkt je Rasterzelle (1 m; an einer Brücke liegen
    zwei Fahrbahnen übereinander)."""
    ZELLE = 1.0

    def __init__(self, gebiet, bahn, hoch: float = FREI_HOEHE_M[1]):
        self.gebiet, self.hoch, bahn = gebiet, hoch, np.asarray(bahn, float).reshape(-1, 3)
        self.da = bool(gebiet) and len(bahn) > 0
        if not self.da:
            return
        self.lo, self.hi = gebiet.q.min((0, 1)), gebiet.q.max((0, 1))
        self.y = bahn[:, 1].min() + FREI_HOEHE_M[0], bahn[:, 1].max() + hoch
        n = np.ceil((self.hi - self.lo) / self.ZELLE).astype(int) + 3
        self.unten, self.oben = np.full(n, np.inf), np.full(n, -np.inf)
        z = self._zelle(bahn[:, (0, 2)])
        np.minimum.at(self.unten, (z[:, 0], z[:, 1]), bahn[:, 1])
        np.maximum.at(self.oben, (z[:, 0], z[:, 1]), bahn[:, 1])
        for _ in range(4):                                   # Zellen zwischen den Punkten und am Rand: Höhe der Nachbarn
            leer = ~np.isfinite(self.unten)
            for feld, f in ((self.unten, np.minimum), (self.oben, np.maximum)):
                q = np.pad(feld, 1, constant_values=np.inf if f is np.minimum else -np.inf)
                nachbarn = f(f(q[:-2, 1:-1], q[2:, 1:-1]), f(q[1:-1, :-2], q[1:-1, 2:]))
                feld[leer] = nachbarn[leer]

    def _zelle(self, xz) -> np.ndarray:
        return np.clip(np.floor((xz - self.lo) / self.ZELLE).astype(int) + 1, 0, np.array(self.unten.shape) - 1)

    def punkte(self, xyz) -> np.ndarray:
        """Welche Punkte (n, 3) liegen im Raum?"""
        xyz = np.asarray(xyz, float)
        aus = np.zeros(len(xyz), bool)
        if not self.da:
            return aus
        k = np.flatnonzero((xyz[:, 1] > self.y[0]) & (xyz[:, 1] < self.y[1]) & (xyz[:, (0, 2)] >= self.lo).all(1) & (xyz[:, (0, 2)] <= self.hi).all(1))
        z = self._zelle(xyz[k][:, (0, 2)])
        for feld in (self.unten, self.oben):
            h = xyz[k, 1] - feld[z[:, 0], z[:, 1]]
            aus[k] |= (h > FREI_HOEHE_M[0]) & (h < self.hoch)
        k = np.flatnonzero(aus)
        aus[k] = self.gebiet.enthaelt(xyz[k][:, (0, 2)])
        return aus

    def dreiecke(self, P, abstand: float = 0.75) -> np.ndarray:
        """Welche Dreiecke (n, 3, 3) ragen in den Raum? Geprüft an Punkten im ``abstand`` über die ganze Fläche."""
        P = np.asarray(P, float).reshape(-1, 3, 3)
        aus = np.zeros(len(P), bool)
        if not self.da or not len(P):
            return aus
        a, b = P.min(1), P.max(1)
        nah = np.flatnonzero((b[:, 0] >= self.lo[0]) & (a[:, 0] <= self.hi[0]) & (b[:, 2] >= self.lo[1]) & (a[:, 2] <= self.hi[1])
                             & (b[:, 1] >= self.y[0]) & (a[:, 1] <= self.y[1]))
        kante = np.linalg.norm(np.roll(P[nah], -1, 1) - P[nah], axis=2).max(1)
        teile = 2 ** np.clip(np.ceil(np.log2(np.maximum(kante / abstand, 1.0))), 0, 7).astype(int)
        for n in np.unique(teile):
            i, j = np.nonzero(np.add.outer(np.arange(n + 1), np.arange(n + 1)) <= n)
            g = np.c_[i, j, n - i - j] / float(n)
            m = nah[teile == n]
            stapel = max(1, 200000 // len(g))
            for x in range(0, len(m), stapel):
                q = np.einsum("pk,mkc->mpc", g, P[m[x:x + stapel]])
                aus[m[x:x + stapel]] = self.punkte(q.reshape(-1, 3)).reshape(len(q), -1).any(1)
        return aus


def _flaechen(P) -> np.ndarray:
    return 0.5 * np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)


def _zeichnungen(idx, modell, lods=None):
    """Je Zeichnung ``(Indexpuffer, erster Index, Indizes (n, 3) ohne Basis, Ecken (n, 3, 3) im Modellraum, mehrfach)``. ``mehrfach``: das
    Teilnetz hängt an mehreren Knoten des Modells, ein Ausschnitt träfe alle."""
    welt = modell.weltmatrizen() if modell.rest is None else []
    for lod, mesh_k in enumerate(modell.mesh_kennungen):
        if lods is not None and lod not in lods:
            continue
        mesh = grafik.GfxMesh.aus_bytes(idx[mesh_k].data())
        ib_k = mesh.ib_kennungen[0]
        alle = grafik.GfxPuffer.aus_ressource(idx[ib_k]).indizes()
        paare = [(mesh.zeichnungen[z].teilnetz, k.modell_knoten) for k in mesh.knoten
                 for z in range(k.erste_zeichnung, k.erste_zeichnung + k.zeichnung_anzahl)] or [(t, None) for t in range(len(mesh.teilnetze))]
        oft = [t for t, _k in paare]
        for nr, knoten in paare:
            tn = mesh.teilnetze[nr]
            lage = [(vb, el) for vb, el in mesh.layout(nr) if el.name == "POSITION0"]
            n = tn.index_anzahl - tn.index_anzahl % 3
            if not lage or n < 3:
                continue
            ind = alle[tn.start_index:tn.start_index + n].astype(np.int64).reshape(-1, 3)
            benutzt, lokal = np.unique(ind + tn.basis_vertex, return_inverse=True)
            p = np.asarray(grafik.element_lesen(grafik.GfxPuffer.aus_ressource(idx[mesh.vb_kennungen[lage[0][0]]]), lage[0][1], benutzt), float)[:, :3]
            if knoten is not None and knoten < len(welt):
                p = p @ welt[knoten][:3, :3].T + welt[knoten][:3, 3]
            yield ib_k, tn.start_index, ind, p[lokal.reshape(-1, 3)], oft.count(nr) > 1


def _in_welt(P, matrix) -> np.ndarray:
    M = np.asarray(matrix, float).reshape(4, 4)
    return (P.reshape(-1, 3) @ M[:3, :3] + M[3, :3]).reshape(-1, 3, 3)


def im_weg(idx, modell, matrix, raum: Fahrraum, merken: Optional[list] = None) -> tuple:
    """(Fläche im Fahrraum in m², Anteil an der Oberfläche, ausschneidbar) des feinsten Detailgrads eines Modells an seinem Platz.
    ``merken``: Liste, in der die Dreiecke eines mehrfach gesetzten Modells für seine nächste Instanz bleiben."""
    weg = ganz = 0.0
    schneidbar = True
    teile = _zeichnungen(idx, modell, {0})
    if merken is not None:
        if not merken:
            merken.extend((None, 0, None, P, mehrfach) for _ib, _start, _ind, P, mehrfach in teile)
        teile = merken
    for _ib, _start, _ind, P, mehrfach in teile:
        Q = _in_welt(P, matrix)
        m, f = raum.dreiecke(Q), _flaechen(Q)
        ganz += float(f.sum())
        if m.any():
            weg += float(f[m].sum())
            schneidbar &= not mehrfach
    return weg, weg / max(ganz, 1e-9), schneidbar


def _modell_ausschneiden(archiv, idx, modell, matrix, raum: Fahrraum) -> int:
    """Dreiecke eines einmaligen Modells im Fahrraum entarten, in allen Detailgraden; Rückgabe Anzahl."""
    puffer, n = {}, 0
    for ib_k, start, ind, P, _mehrfach in _zeichnungen(idx, modell):
        m = raum.dreiecke(_in_welt(P, matrix)) & ((ind[:, 0] != ind[:, 1]) | (ind[:, 1] != ind[:, 2]))
        if not m.any():
            continue
        if ib_k not in puffer:
            puffer[ib_k] = grafik.GfxPuffer.aus_ressource(idx[ib_k]).indizes().copy()
        ind = ind.copy()
        ind[m] = ind[m][:, :1]
        puffer[ib_k][start:start + ind.size] = ind.ravel().astype(puffer[ib_k].dtype)
        n += int(m.sum())
    for ib_k, werte in puffer.items():
        archiv.find(ib_k).set_fragment_data(1, werte.astype(werte.dtype.newbyteorder("<")).tobytes())
    return n


class _Kasten:
    """Hüllkasten eines großen Modells an seinem Platz: Steht ein Punkt auf oder in ihm?"""

    def __init__(self, modell, matrix):
        e = _grundriss(modell, matrix)
        self.o, self.u, self.v = e[0], e[1] - e[0], e[3] - e[0]
        self.y = float(matrix[13]) + float(modell.aabb_min[1]), float(matrix[13]) + float(modell.aabb_max[1])

    def traegt(self, p, rand: float = 1.0) -> bool:
        """Liegt der Punkt über dem Grundriss und mindestens 1,5 m über dem Fuß des Modells (Balkon, Tribüne)?"""
        q = np.array([p[0], p[2]]) - self.o
        for a in (self.u, self.v):
            n = float(np.linalg.norm(a))
            if n < 0.5 or not -rand <= float(q @ a) / n <= n + rand:
                return False
        return self.y[0] + 1.5 <= p[1] <= self.y[1] + 3.0


def _in_weltlage(i) -> bool:
    if i.matrix is None:
        return True
    return bool(np.allclose(np.asarray(i.matrix, float).reshape(4, 4), np.eye(4), atol=1e-5))


def ausschneiden(archiv, zustand, er, fahrraum, log=print, auslassen=(), bleibt=()) -> Dict[str, object]:
    """Instanzen und Dreiecke in den Gebieten entfernen. ``er``: ``original_gelaende.Ersetzer`` (``gebiet``, ``alt``, ``spuren``,
    ``fahrraum_eng``, ``fahrbahn``), ``fahrraum``: Gebiet zwischen den neuen Barrieren (für Teile der Strecke). ``auslassen``: Ebenen, die danach
    an ihren neuen Ort versetzt werden (Garagen und Boxencrew bei neuer Boxengasse). ``bleibt``: Kennungen, die nie entfallen. Rückgabe: Bericht."""
    from . import spiel_welt
    idx = grafik._als_index(archiv)
    modelle: Dict[str, object] = {}

    def modell(kennung):
        k = grafik.modell_kennung(grafik.basis_kennung(kennung))
        if k not in modelle:
            try:
                modelle[k] = grafik.GfxModell.aus_bytes(idx[k].data())
            except (KeyError, ValueError):
                modelle[k] = None
        return k, modelle[k]
    bericht = {"ebenen": {}, "verwiesen_behalten": 0, "weltmodelle": 0, "dreiecke": 0, "zonen": [], "ausgeschnitten": {}, "behalten": 0}
    welt: Dict[str, object] = {}                             # Modell in Weltlage → Gebiet der alten Strecke, das mit entfällt
    raum, raum_pflanzen, raum_hoch = (Fahrraum(er.fahrraum_eng, er.fahrbahn, h) for h in (FREI_HOEHE_M[1], FREI_PFLANZEN_M, TRIBUENE_HOCH_M))
    saeulen = []                                             # Tribünen, aus denen ein ganzer Streifen fehlt: auch die Zuschauer darüber
    ebenen = [(kurz, r, pkg.lesen(r.fragments[0].read())) for kurz, r in sorted(spiel_welt.layer_ressourcen(archiv, zustand.code).items())]
    oft = collections.Counter(grafik.modell_kennung(grafik.basis_kennung(i.modell)) for _k, _r, p in ebenen for i in p.instanzen() if i.modell)
    dreiecke: Dict[str, list] = {}                           # Modelle, die oft vorkommen, nur einmal lesen
    entfallen, stehen = [], []                               # große Modelle im Bereich: Kästen für die Zuschauer darauf
    entfernt: Dict[str, tuple] = {}
    lagen = set()                                            # Lagen entfallener großer Modelle: Fenster und Schilder mit derselben Lage gehen mit
    lage = lambda i: tuple(np.round(np.asarray(i.matrix, float), 3))                                       # noqa: E731

    def gegenstand(i, kurz, m, k) -> bool:
        """Entfällt ein Modell, das nicht zur Strecke selbst gehört? Schneidet einmalige große Modelle aus."""
        am_platz = bool(er.gebiet.enthaelt(np.array([[i.position[0], i.position[2]]], float))[0])
        if m is None or i.matrix is None:
            return am_platz
        ecken = _grundriss(m, i.matrix)
        gross = float(np.ptp(ecken, axis=0).max())
        if am_platz and gross <= GEBAEUDE_M:
            return True
        if gross <= GROSS_M or not _ragt_hinein(ecken, raum.gebiet):
            return False
        pflanze = bool(PFLANZEN.match(kurz))
        try:
            weg, anteil, schneidbar = im_weg(idx, m, i.matrix, raum_pflanzen if pflanze else raum,
                                             dreiecke.setdefault(k, []) if oft[k] > 3 else None)
        except (KeyError, ValueError, IndexError):
            return True
        if weg <= UNERHEBLICH_M2:
            return False
        if gross <= GEBAEUDE_M or anteil > AUSSCHNITT_MAX or oft[k] > 1 or not schneidbar or pflanze:
            return True
        saeule = bool(TRIBUENE.search(k) or TRIBUENE.search(str(i.name)))
        if saeule:
            saeulen.append(_Kasten(m, i.matrix))
        bericht["ausgeschnitten"][str(i.name).split("$")[-1]] = {"dreiecke": _modell_ausschneiden(archiv, idx, m, i.matrix, raum_hoch if saeule else raum),
                                                                 "m2": round(weg, 1), "anteil": round(anteil, 4)}
        return False

    def zuschauer(i) -> bool:
        p = np.asarray(i.position, float)
        if raum.punkte(p[None])[0] or any(k.traegt(p) for k in entfallen):
            return True
        if saeulen and raum_hoch.punkte(p[None])[0] and any(k.traegt(p) for k in saeulen):
            return True
        return bool(er.gebiet.enthaelt(p[None][:, (0, 2)])[0]) and not any(k.traegt(p) for k in stehen)

    menge = lambda kurz: kurz.endswith("crowd") and not STRECKENTEILE.match(kurz)                          # noqa: E731
    for kurz, r, p in sorted(ebenen, key=lambda x: menge(x[0])):   # Zuschauer zuletzt: Sie richten sich nach den Gebäuden
        if not GEGENSTAENDE.match(kurz) or kurz in auslassen:
            continue
        original = zustand.layer_uids.get(kurz, set())
        teil = bool(STRECKENTEILE.match(kurz))
        alt = (er.spuren if AUFKLEBER.match(kurz) else er.alt) if teil else None
        weg = set()
        for i in p.instanzen():
            if i.uniqueid not in original or i.uniqueid in bleibt or i._wert("template") in BLEIBT:
                continue
            if i.modell and _in_weltlage(i):
                k, _m = modell(i.modell)
                welt[k] = welt.get(k) or alt
                continue
            if i.position is None:
                continue
            k, m = modell(i.modell) if i.modell else ("", None)
            if teil:
                q = np.array([[i.position[0], i.position[2]]], float)
                treffer = bool(er.gebiet.enthaelt(q)[0]) or (bool(alt) and bool(alt.enthaelt(q)[0]))
                if not treffer and m is not None and i.matrix is not None:
                    ecken = _grundriss(m, i.matrix)
                    treffer = np.ptp(ecken, axis=0).max() > GROSS_M and _ragt_hinein(ecken, fahrraum)
            elif menge(kurz):
                treffer = zuschauer(i)
            else:
                treffer = gegenstand(i, kurz, m, k)
                if m is not None and i.matrix is not None and i.uniqueid not in zustand.evgt_uids:
                    ecken = _grundriss(m, i.matrix)
                    if np.ptp(ecken, axis=0).max() > GEBAEUDE_M and _ragt_hinein(ecken, er.gebiet):
                        (entfallen if treffer else stehen).append(_Kasten(m, i.matrix))
                        bericht["behalten"] += not treffer
                        if treffer:
                            lagen.add(lage(i))
            if treffer:
                if i.uniqueid in zustand.evgt_uids:
                    bericht["verwiesen_behalten"] += 1
                    continue
                weg.add(i.uniqueid)
                if i._wert("template") == "CrowdZone":
                    bericht["zonen"].append(i._wert("overrides", "CrowdZone", "id"))
        entfernt[kurz] = (r, p, weg)
    for kurz, (r, p, weg) in entfernt.items():
        if lagen and not STRECKENTEILE.match(kurz) and not menge(kurz):
            original = zustand.layer_uids.get(kurz, set())
            weg |= {i.uniqueid for i in p.instanzen() if i.uniqueid in original and i.uniqueid not in zustand.evgt_uids and i.modell
                    and i.matrix is not None and not _in_weltlage(i) and lage(i) in lagen}
        if weg:
            spiel_welt.instanzen_filtern(p, lambda i, weg=weg: i.uniqueid not in weg)
            p.pruefen()
            r.set_fragment_data(0, pkg.schreiben(p))
            bericht["ebenen"][kurz] = len(weg)
    bericht["ebenen"] = dict(sorted(bericht["ebenen"].items()))
    for k, alt in sorted(welt.items(), key=lambda x: x[0]):
        n = _dreiecke_ausschneiden(archiv, idx, k, modelle.get(k), [er.gebiet] + ([alt] if alt else []))
        if n:
            bericht["weltmodelle"] += 1
            bericht["dreiecke"] += n
    bericht["zuschauerzonen"] = _zonen_entfernen(archiv, zustand.code, bericht.pop("zonen"))
    log("Objekte des Originals im geänderten Bereich entfernt: %s; %d Dreiecke aus %d zusammengefassten Modellen%s%s" % (
        ", ".join("%s %d" % kv for kv in bericht["ebenen"].items()) or "keine", bericht["dreiecke"], bericht["weltmodelle"],
        "; %d große Modelle daneben bleiben" % bericht["behalten"] if bericht["behalten"] else "",
        "; ausgeschnitten: " + ", ".join("%s (%.1f m²)" % (k, v["m2"]) for k, v in bericht["ausgeschnitten"].items()) if bericht["ausgeschnitten"] else ""))
    return bericht


def _dreiecke_ausschneiden(archiv, idx, kennung: str, modell, gebiete) -> int:
    """Dreiecke eines Modells in Weltlage entarten, deren Schwerpunkt in einem der Gebiete liegt; Rückgabe Anzahl."""
    if modell is None:
        return 0
    a, b = np.asarray(modell.aabb_min, float)[[0, 2]], np.asarray(modell.aabb_max, float)[[0, 2]]
    if not any(np.all(b >= g.q.min((0, 1))) and np.all(a <= g.q.max((0, 1))) for g in gebiete if g):
        return 0
    # Lage samt Knoten des Modells: In Zandvoort und Imola hängen Werbeflächen an verschobenen Knoten, ohne sie blieben Tafeln in der neuen Boxengasse
    # stehen. Hängt ein Teil an mehreren Knoten, entfällt nur, was an allen im Gebiet liegt.
    teile: Dict[tuple, list] = {}
    for ib_k, start, ind, P, _mehrfach in _zeichnungen(idx, modell):
        c = P.mean(axis=1)[:, (0, 2)]
        weg = np.zeros(len(c), bool)
        for g in gebiete:
            weg |= g.enthaelt(c)
        teile[(ib_k, start)] = [ind, teile[(ib_k, start)][1] & weg] if (ib_k, start) in teile else [ind, weg]
    entfernt, puffer = 0, {}
    for (ib_k, start), (ind, weg) in teile.items():
        weg = weg & ((ind[:, 0] != ind[:, 1]) | (ind[:, 1] != ind[:, 2]))
        if not weg.any():
            continue
        if ib_k not in puffer:
            puffer[ib_k] = grafik.GfxPuffer.aus_ressource(idx[ib_k]).indizes().copy()
        ind = ind.copy()
        ind[weg] = ind[weg][:, :1]
        puffer[ib_k][start:start + ind.size] = ind.ravel().astype(puffer[ib_k].dtype)
        entfernt += int(weg.sum())
    for ib_k, werte in puffer.items():
        archiv.find(ib_k).set_fragment_data(1, werte.astype(werte.dtype.newbyteorder("<")).tobytes())
    return entfernt


def _zonen_entfernen(archiv, code: str, ids: List[object]) -> int:
    """Zuschauerzonen ohne Instanz auch aus der ``CrowdPlacement``-Liste nehmen."""
    ids = {int(x) for x in ids if x is not None}
    r = archiv.find("eaid://environment_package/tracks/%s/crowd/%s.crowdplacement" % (code, code))
    if not ids or r is None:
        return 0
    p = pkg.lesen(r.fragments[0].read())
    liste = p.feld(p.wurzel.ziel, "zones").wert.ziel
    vorher = len(liste.werte)
    liste.werte = [v for v in liste.werte if p.wert(p.feld(v.ziel, "id").wert) not in ids]
    if len(liste.werte) == vorher:
        return 0
    from . import spiel_welt
    erreichbar = spiel_welt._erreichbare_bloecke(p)
    p.bloecke = [b for b in p.bloecke if id(b) in erreichbar]
    p.pruefen()
    r.set_fragment_data(0, pkg.schreiben(p))
    return vorher - len(liste.werte)
