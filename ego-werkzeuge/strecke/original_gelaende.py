"""Gelände und Fahrphysik des Originals nur im geänderten Bereich ersetzen (24.12.2026, docs/original_1zu1.md).

Ablauf für jeden Bereich aus ``original.vergleichen``:

1. **Ausschnitt** (``Gebiet``): Vierecke quer zur neuen Strecke, von Barriere zu Barriere plus Anschluss; am offenen Rand
   (``original_rand``) nur bis kurz hinter den Randstein. Dreiecke des Originals werden genau an seinem Rand geschnitten (alle
   Vertexattribute linear), der Teil im Ausschnitt entfällt.
2. **Neue Strecke** aus dem Generatornetz (nur Stationen des Bereichs). Am Anfang und Ende läuft ihre Höhe auf
   ``UEBERGANG_M`` in die Höhe des Originals.
3. **Anschluss**: Streifen vom neuen Rand bis zum Rand des Ausschnitts. Er folgt dem Originalgelände, der Höhenunterschied am
   neuen Rand klingt nach außen ab; am Rand des Ausschnitts liegt er genau auf dem Original.
4. **Alte Strecke** im geänderten Bereich, soweit sie der Ausschnitt nicht schon ersetzt: Asphalt, Linien und Randsteine werden
   zu dem Boden daneben (Gras, Kies, Asphalt; dasselbe Netz, anderes Material), ihre Mauern entfallen.

Nur Seitenraum geändert: Der Ausschnitt reicht vom Fahrbahnrand nach außen, die Fahrbahn selbst bleibt.
Koordinaten: Spielwelt (x, y, z), y oben; Querabstand ``d`` positiv = links.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

#: Länge, auf der die neue Fahrbahn an Anfang und Ende in die Höhe des Originals läuft
UEBERGANG_M = 25.0
#: Anschlussstreifen: mindestens so breit, je Meter Höhenunterschied breiter (Böschung), höchstens
ANSCHLUSS_MIN_M, ANSCHLUSS_JE_M, ANSCHLUSS_MAX_M = 6.0, 2.5, 60.0
#: Saum unter der Nahtstelle: so weit reicht das Neue unter das Original und so tief liegt sein Rand (keine Haarrisse)
SAUM_M, SAUM_TIEFE_M = 0.6, 0.04
#: Klassen des Generatornetzes, die an der Naht einen Saum bekommen (ebene Flächen)
SAUM_KLASSEN = ("asphalt", "gras", "kies", "auslauf", "kunstrasen", "randstein", "randstein_tief")
#: Shader überblendeter Aufkleber (Linien, Reifenspuren, Schmutz, weiche Übergänge); ihr Boden liegt in einem anderen Netz
AUFKLEBER_SHADER = ("terrain_4way_blend_bridge_alpha", "track_blend", "terrain_detritus_4x", "ts_painted_line", "lt_decal",
                    "terrain_full_alpha", "terrain_alpha", "terrain_blended_alpha", "object_alpha")
GRAS_SHADER = ("terrain_4way_blend_grass", "terrain_grass", "water")
#: Aufkleber der Fahrbahn, die auf die neue Strecke mitkommen: Reifenspuren, Schmutz, Fugen, Risse, Schächte. Linien und Randsteine
#: zeichnet der Generator, Übergänge zu Gras und Kies entstehen dort nicht
MITNEHMEN = re.compile(r"skid|detritus|debris|dirt|tar_|tarline|pour|crack|mesh_macro|manhole|terrain_decals?_")
NICHT_MITNEHMEN = re.compile(r"bridge(?!_crack)|grass|gravel|sand|white|yellow|red|blue|green|orange|paint|grid|kerb|rumble")
#: So weit bleibt der Anschluss von anderen Streckenteilen weg
ANSCHLUSS_ABSTAND_M = 1.0
#: Klasse des Generators für den Boden des Originals (Anschluss, alte Strecke); alles andere wird Gras
KLASSE_JE_CODE = {"HDG+": "kies", "DDT+": "auslauf", "SDT+": "auslauf", "MKNG": "auslauf", "METL": "auslauf"}
#: Steht die alte Barriere weiter weg, gehört nur die Fahrbahn mit Randstein zur alten Strecke, nicht der ganze Auslauf
ALT_WEIT_M = 15.0
#: Auf dieser Länge gehen umgelegte Reifenspuren an beiden Enden in die des Originals über
SPUREN_UEBERGANG_M = 10.0
#: Breitester Randstreifen, der mit der alten Strecke verschwindet
STREIFEN_MAX_M = 8
#: So weit neben der alten Strecke entfallen auch ihre Aufkleber (Bremsspuren, Schmutz)
AUFKLEBER_M = 8.0
#: Übernommene Aufkleber liegen mindestens und höchstens so hoch über der Fahrbahn (Originale: 0–10 mm, Jeddah 40, Shanghai 66 mm)
AUFKLEBER_HOCH_M = (0.001, 0.10)


# ---------------------------------------------------------------------------------------------- Höhen
def _paare(lo: np.ndarray, hi: np.ndarray):
    """(Zellschlüssel, Dreieck) aller überdeckten Rasterzellen, nach Schlüssel sortiert."""
    span = hi - lo + 1
    c, t = [], []
    for di in range(int(span[:, 0].max(initial=0))):
        for dj in range(int(span[:, 1].max(initial=0))):
            m = np.flatnonzero((di < span[:, 0]) & (dj < span[:, 1]))
            c.append((lo[m, 0] + di) * 1000003 + (lo[m, 1] + dj))
            t.append(m)
    if not c:
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    c, t = np.concatenate(c), np.concatenate(t)
    o = np.argsort(c, kind="stable")
    return c[o], t[o]


class Boden:
    """Höhenabfrage in der Draufsicht für viele Punkte auf einmal (Dreiecke mit Neigung unter 80°)."""

    def __init__(self, P, tri, zelle: float = 6.0):
        P, tri = np.asarray(P, float), np.asarray(tri, np.int64)
        n = np.cross(P[tri[:, 1]] - P[tri[:, 0]], P[tri[:, 2]] - P[tri[:, 0]])
        flach = np.abs(n[:, 1]) > 0.17 * np.linalg.norm(n, axis=1)
        self.nr = np.flatnonzero(flach)
        self.T = P[tri[flach]]
        self.zelle = zelle
        q = self.T[:, :, (0, 2)]
        self.c, self.t = _paare(np.floor(q.min(1) / zelle).astype(np.int64), np.floor(q.max(1) / zelle).astype(np.int64))

    def treffer(self, xz):
        """(Punkt, Dreieck, Höhe) aller Dreiecke unter den Punkten."""
        xz = np.asarray(xz, float)
        z = np.floor(xz / self.zelle).astype(np.int64)
        k = z[:, 0] * 1000003 + z[:, 1]
        a, b = np.searchsorted(self.c, k, "left"), np.searchsorted(self.c, k, "right")
        n = b - a
        pid = np.repeat(np.arange(len(xz)), n)
        if not len(pid):
            return pid, pid, np.zeros(0)
        tid = self.t[np.repeat(a, n) + np.arange(len(pid)) - np.repeat(np.cumsum(n) - n, n)]
        A, B, C, P = self.T[tid, 0], self.T[tid, 1], self.T[tid, 2], xz[pid]
        det = (B[:, 0] - A[:, 0]) * (C[:, 2] - A[:, 2]) - (C[:, 0] - A[:, 0]) * (B[:, 2] - A[:, 2])
        det = np.where(np.abs(det) < 1e-9, np.nan, det)
        l1 = ((P[:, 0] - A[:, 0]) * (C[:, 2] - A[:, 2]) - (C[:, 0] - A[:, 0]) * (P[:, 1] - A[:, 2])) / det
        l2 = ((B[:, 0] - A[:, 0]) * (P[:, 1] - A[:, 2]) - (P[:, 0] - A[:, 0]) * (B[:, 2] - A[:, 2])) / det
        l0 = 1.0 - l1 - l2
        ok = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
        h = l0 * A[:, 1] + l1 * B[:, 1] + l2 * C[:, 1]
        return pid[ok], self.nr[tid[ok]], h[ok]

    def naechstes(self, P, toleranz: float) -> tuple:
        """(Punktnummern, Dreiecke) der Fläche, die jedem Punkt (n, 3) in der Höhe am nächsten liegt; ohne Fläche fehlt der Punkt."""
        pid, tid, h = self.treffer(P[:, (0, 2)])
        d = np.abs(h - P[pid, 1])
        o = np.lexsort((d, pid))
        pid, tid, d = pid[o], tid[o], d[o]
        erst = np.r_[True, pid[1:] != pid[:-1]] if len(pid) else np.zeros(0, bool)
        gut = erst & (d < toleranz)
        return pid[gut], tid[gut]

    def hoehe(self, xz, y, toleranz: float = 8.0) -> np.ndarray:
        """Höhe der Fläche, die ``y`` am nächsten liegt; NaN ohne Fläche in ``toleranz`` m."""
        xz, y = np.asarray(xz, float), np.broadcast_to(np.asarray(y, float), (len(xz),))
        pid, _t, h = self.treffer(xz)
        d = np.abs(h - y[pid])
        o = np.lexsort((d, pid))
        pid, h, d = pid[o], h[o], d[o]
        erst = np.r_[True, pid[1:] != pid[:-1]] if len(pid) else np.zeros(0, bool)
        aus = np.full(len(xz), np.nan)
        gut = erst & (d <= toleranz)
        aus[pid[gut]] = h[gut]
        return aus


# ---------------------------------------------------------------------------------------------- Ausschnitt
class Gebiet:
    """Vereinigung konvexer Vierecke in der Draufsicht (n, 4, 2)."""

    def __init__(self, vierecke):
        q = np.asarray(vierecke, float).reshape(-1, 4, 2)
        e = np.roll(q, -1, axis=1) - q
        flaeche = 0.5 * np.sum(q[:, :, 0] * np.roll(q, -1, 1)[:, :, 1] - np.roll(q, -1, 1)[:, :, 0] * q[:, :, 1], axis=1)
        kreuz = e[:, :, 0] * np.roll(e, -1, 1)[:, :, 1] - e[:, :, 1] * np.roll(e, -1, 1)[:, :, 0]
        gut = np.abs(flaeche) > 1e-4
        q, kreuz, flaeche = q[gut], kreuz[gut], flaeche[gut]
        q = np.where((flaeche < 0)[:, None, None], q[:, ::-1], q)
        konvex = np.all(kreuz * np.sign(flaeche)[:, None] > -1e-9, axis=1)
        teile = [q[konvex]]
        for v in q[~konvex]:                                 # gefaltet oder konkav: zwei Dreiecke (als Vierecke mit Doppelpunkt)
            for t in (v[[0, 1, 2, 2]], v[[0, 2, 3, 3]]):
                f = (t[1, 0] - t[0, 0]) * (t[2, 1] - t[0, 1]) - (t[1, 1] - t[0, 1]) * (t[2, 0] - t[0, 0])
                if abs(f) > 1e-4:
                    teile.append((t if f > 0 else t[[0, 2, 1, 1]])[None])
        self.q = np.concatenate(teile) if len(q) else np.zeros((0, 4, 2))
        self.zelle = 8.0
        if len(self.q):
            self.c, self.t = _paare(np.floor(self.q.min(1) / self.zelle).astype(np.int64),
                                    np.floor(self.q.max(1) / self.zelle).astype(np.int64))

    def __bool__(self):
        return len(self.q) > 0

    def _innen(self, xz, q) -> np.ndarray:
        innen = np.ones(len(xz), bool)
        for k in range(4):
            a, b = q[:, k], q[:, (k + 1) % 4]
            innen &= (b[:, 0] - a[:, 0]) * (xz[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (xz[:, 0] - a[:, 0]) >= -1e-9
        return innen

    def enthaelt(self, xz) -> np.ndarray:
        xz = np.asarray(xz, float)
        aus = np.zeros(len(xz), bool)
        if not self:
            return aus
        z = np.floor(xz / self.zelle).astype(np.int64)
        k = z[:, 0] * 1000003 + z[:, 1]
        a, b = np.searchsorted(self.c, k, "left"), np.searchsorted(self.c, k, "right")
        n = b - a
        pid = np.repeat(np.arange(len(xz)), n)
        if len(pid):
            tid = self.t[np.repeat(a, n) + np.arange(len(pid)) - np.repeat(np.cumsum(n) - n, n)]
            aus[pid[self._innen(xz[pid], self.q[tid])]] = True
        return aus

    def zerlegen(self, P, tri, A=None, innen: bool = True):
        """Dreiecke am Rand des Gebiets teilen: ``(draussen, drinnen)``, je (Positionen, Dreiecke, Attribute, Herkunft je
        Dreieck). Unberührte Dreiecke behalten ihre Vertices, geschnittene bekommen neue (Attribute linear); ``innen=False``
        lässt den inneren Teil weg (``drinnen`` None)."""
        P, tri = np.asarray(P, float), np.asarray(tri, np.int64)
        alle = np.arange(len(tri))
        A = None if A is None else np.asarray(A, float).reshape(len(P), -1)
        leer = (P, tri[:0], A, alle[:0])
        if not self or not len(tri):
            return (P, tri, A, alle), leer
        T = P[tri][:, :, (0, 2)]
        lo, hi = T.min(1), T.max(1)
        glo, ghi = self.q.min((0, 1)), self.q.max((0, 1))
        kand = np.flatnonzero(np.all((hi >= glo) & (lo <= ghi), axis=1))
        c, t = _paare(np.floor(lo[kand] / self.zelle).astype(np.int64), np.floor(hi[kand] / self.zelle).astype(np.int64))
        a, b = np.searchsorted(self.c, c, "left"), np.searchsorted(self.c, c, "right")
        n = b - a
        if not n.sum():
            return (P, tri, A, alle), leer
        pt = np.repeat(kand[t], n)
        pq = self.t[np.repeat(a, n) + np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)]
        paar = np.unique(pt * len(self.q) + pq)
        pt, pq = paar // len(self.q), paar % len(self.q)
        # genauer: Hüllrechteck und Trennachsen des Vierecks
        nah = np.all((hi[pt] >= self.q[pq].min(1)) & (lo[pt] <= self.q[pq].max(1)), axis=1)
        for k in range(4):
            e0, e1 = self.q[pq, k], self.q[pq, (k + 1) % 4]
            lage = ((e1[:, 0] - e0[:, 0])[:, None] * (T[pt][:, :, 1] - e0[:, 1][:, None])
                    - (e1[:, 1] - e0[:, 1])[:, None] * (T[pt][:, :, 0] - e0[:, 0][:, None]))
            nah &= ~(np.all(lage <= 1e-9, axis=1) & (np.linalg.norm(e1 - e0, axis=1) > 1e-6))
        pt, pq = pt[nah], pq[nah]
        werte = P if A is None else np.c_[P, A]
        ganz = np.ones(len(pt), bool)                        # ganz in einem Viereck: nicht schneiden
        for k in range(3):
            ganz &= self._innen(P[tri[pt, k]][:, (0, 2)], self.q[pq])
        voll = np.unique(pt[ganz])
        rest = ~np.isin(pt, voll)
        pt, pq = pt[rest], pq[rest]
        o = np.argsort(pt, kind="stable")
        pt, pq = pt[o], pq[o]
        grenzen = np.r_[0, np.flatnonzero(np.diff(pt)) + 1, len(pt)] if len(pt) else np.zeros(1, int)
        neu_v, basis = [], len(P)
        teile = {True: ([], []), False: ([], [])}            # drinnen / draussen: Dreiecke, Herkunft
        unberuehrt = np.ones(len(tri), bool)
        unberuehrt[voll] = False

        def ablegen(polys, i, drin):
            nonlocal basis
            for p in polys:
                m = len(p)
                fl = 0.5 * np.linalg.norm(np.cross(p[1:-1, :3] - p[0, :3], p[2:, :3] - p[0, :3]), axis=1)
                fan = [(basis, basis + k, basis + k + 1) for k in range(1, m - 1) if fl[k - 1] > 1e-5]
                if fan:
                    neu_v.append(p)
                    teile[drin][0].extend(fan)
                    teile[drin][1].extend([i] * len(fan))
                    basis += m
        for x, y in zip(grenzen[:-1], grenzen[1:]):
            i = int(pt[x])
            polys, stuecke = [werte[tri[i]]], []
            for j in pq[x:y]:
                weiter = []
                for p in polys:
                    aussen, mitte = _abziehen(p, self.q[j])
                    weiter += aussen
                    if mitte is not None:
                        stuecke.append(mitte)
                polys = weiter
                if not polys:
                    break
            if not stuecke:
                continue                                     # nur berührt
            unberuehrt[i] = False
            ablegen(polys, i, False)
            if innen:
                ablegen(stuecke, i, True)
        if neu_v:
            werte = np.concatenate([werte] + neu_v)

        def fertig(maske, drin):
            t2, h2 = teile[drin]
            tt = np.concatenate([tri[maske], np.asarray(t2, np.int64).reshape(-1, 3)])
            return (werte[:, :3], tt, (werte[:, 3:] if A is not None else None), np.r_[alle[maske], np.asarray(h2, np.int64)])
        ganz_drin = np.zeros(len(tri), bool)
        ganz_drin[voll] = True
        return fertig(unberuehrt, False), (fertig(ganz_drin, True) if innen else None)

    def abziehen(self, P, tri, A=None):
        """Nur der Teil außerhalb des Gebiets (``zerlegen``)."""
        return self.zerlegen(P, tri, A, innen=False)[0]


def _teilen(p, a, b):
    """Konvexes Polygon (Spalten x, y, z, …) an der Geraden a→b (Draufsicht) teilen: (links, rechts)."""
    d = (b[0] - a[0]) * (p[:, 2] - a[1]) - (b[1] - a[1]) * (p[:, 0] - a[0])
    l = math.hypot(b[0] - a[0], b[1] - a[1])
    d = np.where(np.abs(d) < 1e-7 * max(l, 1.0), 0.0, d)
    if np.all(d >= 0):
        return p, None
    if np.all(d <= 0):
        return None, p
    links, rechts = [], []
    n = len(p)
    for i in range(n):
        j = (i + 1) % n
        if d[i] >= 0:
            links.append(p[i])
        if d[i] <= 0:
            rechts.append(p[i])
        if d[i] * d[j] < 0:
            # Endpunkte in fester Reihenfolge, damit beide Nachbardreiecke denselben Schnittpunkt bekommen
            u, v, du, dv = (p[i], p[j], d[i], d[j]) if tuple(p[i][:3]) < tuple(p[j][:3]) else (p[j], p[i], d[j], d[i])
            s = u + (v - u) * (du / (du - dv))
            links.append(s)
            rechts.append(s)
    return (np.array(links) if len(links) > 2 else None), (np.array(rechts) if len(rechts) > 2 else None)


def _abziehen(p, q):
    """Konvexes Polygon am konvexen Viereck ``q`` (gegen den Uhrzeigersinn) teilen: (Teile außerhalb, Teil im Viereck)."""
    aus, innen = [], p
    for k in range(4):
        a, b = q[k], q[(k + 1) % 4]
        if abs(a[0] - b[0]) + abs(a[1] - b[1]) < 1e-9:
            continue
        innen, draussen = _teilen(innen, a, b)
        if draussen is not None:
            aus.append(draussen)
        if innen is None:
            return [p], None                                 # trifft das Viereck nicht: ungeteilt lassen
    return aus, innen


# ---------------------------------------------------------------------------------------------- Bereiche der Strecke
class Linie:
    """Mittellinie und Seitenbreiten in Spielkoordinaten, abfragbar an beliebigen Stationen."""

    def __init__(self, ml, qp, versatz):
        self.ml, self.qp, self.L = ml, qp, float(ml.laenge)
        self.v = np.asarray(versatz, float)

    def an(self, s):
        """(Mitte (n, 3), Normale nach links (n, 2), Rand links, Rand rechts, Barriere links, Barriere rechts); Ränder als
        Querabstand (links positiv, rechts negativ)."""
        st = self.ml.stationen(np.asarray(s, float))
        prof, _m = self.qp.an(np.asarray(s, float), self.L)
        return (st.pos + self.v, st.nl, st.wl, -st.wr, st.wl + prof["links"]["e"][:, 5], -(st.wr + prof["rechts"]["e"][:, 5]), st)

    def punkt(self, s, d, st=None):
        st = self.ml.stationen(np.asarray(s, float)) if st is None else st
        d = np.asarray(d, float)
        p = st.pos + self.v
        p[:, 0] += d * st.nl[:, 0]
        p[:, 2] += d * st.nl[:, 1]
        p[:, 1] = self.ml.hoehe_quer(st, d) + self.v[1]
        return p


def rel(s, von, L, vor: float = 5.0):
    """Station relativ zum Bereichsanfang, auch über die Ziellinie (Werte ab −vor)."""
    return np.mod(np.asarray(s, float) - von + vor, L) - vor


@dataclass
class Bereich:
    """Ein Stück der neuen Strecke: Stationen des Generatornetzes von ``von`` bis ``bis`` (Meter), ``seite`` None = ganzer
    Querschnitt, sonst nur diese Seite ab dem Fahrbahnrand."""
    von: float
    laenge: float
    stationen: np.ndarray
    seite: Optional[str] = None


def bereiche(vergleich, L: float, schritt: float) -> List[Bereich]:
    """Geänderte Stücke auf das Stationsraster des Generatornetzes erweitert."""
    m = max(16, int(round(L / schritt)))
    ds = L / m
    aus = []
    for liste, seite in ((vergleich.verlauf, None), (vergleich.links, "links"), (vergleich.rechts, "rechts")):
        for b in liste:
            i0 = int(math.floor(b["von"] / ds + 1e-6))
            n = min(m, int(math.ceil(np.mod(b["bis"] - i0 * ds, L) / ds - 1e-6)) or 1)
            aus.append(Bereich(von=i0 * ds, laenge=n * ds, stationen=np.mod((i0 + np.arange(n + 1)) * ds, L), seite=seite))
    return aus


def _sanft(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def _gleitendes_maximum(w, k: int):
    """Maximum im Fenster ±k, danach gemittelt (Böschungsbreite ohne Sprünge)."""
    n = len(w)
    gross = np.array([w[max(0, i - k):i + k + 1].max() for i in range(n)])
    return np.array([gross[max(0, i - k):i + k + 1].mean() for i in range(n)])


def _haeufigste(k, weit: int) -> np.ndarray:
    """Häufigster nicht leerer Wert im Fenster ± ``weit`` (Bodenarten ohne Flickenteppich); ohne Wert ``gras``. ``k``: ein Wert
    oder mehrere je Station."""
    from collections import Counter
    k = np.asarray(k, dtype=object)
    k = k.reshape(len(k), -1)
    aus = np.full(len(k), "gras", dtype=object)
    for i in range(len(k)):
        z = Counter(x for x in k[max(0, i - weit):i + weit + 1].ravel() if x)
        if z:
            aus[i] = z.most_common(1)[0][0]
    return aus


#: So weit (m) dürfen Gebäude des Originals vor die neue Barriere reichen: Fassaden stehen dort auch im Original
FASSADE_M = 1.5
#: Neue Boxengasse neben der bestehenden Strecke: So weit (m) vor ihrer Mauer und vor der ersten Barriere des Originals endet der Streifen,
#: der dort bleibt (Randstein, Farbflächen, Gras); schmalere Streifen lohnen nicht. Über so viele Meter wird die Höhe der Gasse längs geglättet
STREIFEN_VOR_MAUER_M, STREIFEN_VOR_WAND_M, STREIFEN_AB_M, GASSE_GLATT_M = 0.5, 0.6, 1.0, 10.0
#: Höhe eines Hangs hinter der neuen Gasse, an den die Böschung noch anschließt (m)
HANG_M = 25.0
#: So weit hinter der neuen Gasse wird nach dem nächsten Boden des Originals gesucht, wenn dort keiner ist (m)
LUECKE_M = 50.0


class Ersetzer:
    """Rechnet Ausschnitt, neue Höhen und Anschluss für alle geänderten Bereiche; schreiben in ``einsetzen``."""
    #: Bodenklasse, wo das Original keine nennt; auf Stadtkursen ohne Wiesen (Las Vegas, Monaco) Asphalt
    ohne_angabe = "gras"

    def __init__(self, *, linie: Linie, linie_alt: Linie, vergleich, boden: Boden, schritt: float, codes=None, raender=None, sicht=None,
                 sicht_klassen=None, log=print):
        """``codes``: Oberflächencode je Dreieck von ``boden``; ``raender``: ``original_rand.bestimmen``; ``sicht``: sichtbares Gelände
        mit seiner Bodenart je Dreieck (``sicht_klassen``). Die Fahrphysik endet meist an der Barriere, dahinter gilt das sichtbare."""
        self.l, self.l0, self.v, self.b, self.sicht, self.log = linie, linie_alt, vergleich, boden, sicht, log
        self.sicht_klassen = sicht_klassen
        self.codes, self.raender = codes, raender or {}
        self.liste = bereiche(vergleich, linie.L, schritt)
        self.vierecke, self.streifen = [], []
        self._gassen = {}

    # -------------------------------------------------------------------------- Offener Rand
    def aussen(self, i: int, b: Bereich, seite: str) -> Tuple[np.ndarray, np.ndarray]:
        """(Querabstand des Bandrands je Station, offen je Station) einer Seite; geschlossen endet das Band an der Barriere."""
        _c, _n, wl, wr, bl, br, _st = self.l.an(b.stationen)
        d0, halb, vz = (bl, wl, 1.0) if seite == "links" else (br, -wr, -1.0)
        rand = self.raender.get((i, seite))
        if rand is None:
            return d0, np.zeros(len(d0), bool)
        return np.where(rand.offen, vz * (halb + rand.band), d0), rand.offen

    def offen_m(self) -> float:
        """Länge aller offenen Ränder (m)."""
        return round(sum(float(self.raender[(i, x)].offen.sum()) * b.laenge / (len(b.stationen) - 1)
                         for i, b in enumerate(self.liste) for x in ("links", "rechts") if (i, x) in self.raender), 1)

    def offen_an(self, s, d) -> np.ndarray:
        """Liegen Punkte mit Station ``s`` und Querabstand ``d`` an einem offenen Rand (dort stehen keine neuen Barrieren)?"""
        s, d = np.asarray(s, float), np.asarray(d, float)
        aus = np.zeros(len(s), bool)
        for i, b in enumerate(self.liste):
            n = len(b.stationen)
            r = rel(s, b.von, self.l.L) / (b.laenge / (n - 1))
            im = (r > -0.5) & (r < n - 0.5)
            for seite, vz in (("links", 1.0), ("rechts", -1.0)):
                rand = self.raender.get((i, seite))
                if rand is not None:
                    aus |= im & (vz * d > 0) & rand.offen[np.clip(np.round(r).astype(int), 0, n - 1)]
        return aus

    def band_begrenzen(self, netz: dict, P, s, d):
        """Offener Rand: Vertices außerhalb des Bands rücken auf seinen Rand, Mauern dort entfallen. Rückgabe (netz, P, s, d);
        ohne offenen Rand unverändert."""
        if not any(r.offen.any() for r in self.raender.values()):
            return netz, P, s, d
        s, d, ziel = np.asarray(s, float), np.asarray(d, float), np.array(d, float)
        offen = np.zeros(len(s), bool)
        for i, b in enumerate(self.liste):
            n = len(b.stationen)
            r = rel(s, b.von, self.l.L) / (b.laenge / (n - 1))
            im = (r > -1.01) & (r < n + 0.01)
            for seite, vz in (("links", 1.0), ("rechts", -1.0)):
                d0, zu = self.aussen(i, b, seite)
                if not zu.any():
                    continue
                k = np.clip(np.round(r).astype(int), 0, n - 1)
                m = im & (vz * d > 0) & zu[k]
                grenze = np.interp(np.clip(r, 0, n - 1), np.arange(n), np.abs(d0))
                weit = m & (np.abs(d) > grenze - 0.01)
                offen |= weit
                ziel[weit] = vz * np.minimum(np.abs(d[weit]), grenze[weit])
        return self._ruecken(netz, P, s, d, ziel, offen)

    # -------------------------------------------------------------------------- Boxengasse neben der bestehenden Strecke
    def gasse(self, i: int, b: Bereich, seite: str):
        """Neue Boxengasse auf dieser Seite eines Bereichs, der nur den Seitenraum ersetzt; ``None`` ohne. Je Station: ``streifen`` (so weit ab
        dem Fahrbahnrand bleibt das Original), ``innen`` (Beginn der Gasse), ``da`` (0…1: wie weit die Gasse gilt; an den Enden des Bereichs
        0) und ``grund`` (Höhe des Originals über der Fläche des Generators am Rand des Streifens, längs geglättet)."""
        box = self.l.ml.defn.param.get("boxengasse") or {} if getattr(self.v, "box_neu", False) else {}
        if b.seite != seite or not box.get("aktiv") or box.get("seite") != seite:
            return None
        if (i, seite) not in self._gassen:
            from .definition import OBERFLAECHE
            s, n, ds = b.stationen, len(b.stationen), b.laenge / (len(b.stationen) - 1)
            prof, mauer = self.l.qp.an(s, self.l.L)
            _c, _n, wl, wr, _bl, _br, st = self.l.an(s)
            e, band = prof[seite]["e"], prof[seite]["band"]
            vz, halb = (1.0, wl) if seite == "links" else (-1.0, -wr)
            gasse = (band[:, 1] == OBERFLAECHE["boxengasse"]) & (e[:, 2] - e[:, 1] > 0.5)
            frei = np.where(np.isfinite(mauer), mauer, 0.0) - STREIFEN_VOR_MAUER_M
            rand = self.raender.get((i, seite))
            if rand is not None:
                frei = np.minimum(frei, rand.wand - STREIFEN_VOR_WAND_M)
            ab = gasse & (band[:, 0] != OBERFLAECHE["boxengasse"]) & (frei >= STREIFEN_AB_M)
            for x in self.liste:                             # nicht neben einem Stück, das ganz neu gebaut wird
                if x.seite is None:
                    ab &= rel(s, x.von - 2 * ds, self.l.L) > x.laenge + 4 * ds
            streifen = np.where(ab, frei, 0.0)
            r = np.arange(n) * ds
            w = self.abweichung(s, vz * (halb + streifen))
            k = max(1, int(round(GASSE_GLATT_M / ds)))
            w = np.array([np.median(w[max(0, j - k):j + k + 1]) for j in range(n)])
            w = np.array([w[max(0, j - k):j + k + 1].mean() for j in range(n)])
            da = np.array([gasse[max(0, j - k):j + k + 1].mean() for j in range(n)]) * _sanft(np.minimum(r, b.laenge - r) / UEBERGANG_M)
            self._gassen[(i, seite)] = {"streifen": streifen, "innen": np.maximum(e[:, 1], streifen + 0.1), "da": da, "grund": w,
                                        "halb": halb, "vz": vz}
        return self._gassen[(i, seite)]

    def streifen_m(self) -> float:
        """Länge des Streifens zwischen Strecke und neuer Boxengasse, der Original bleibt (m)."""
        return round(sum(float((g["streifen"] > 0).sum()) * b.laenge / (len(b.stationen) - 1) for i, b in enumerate(self.liste)
                         for g in [self.gasse(i, b, b.seite or "")] if g), 1)

    def innen_begrenzen(self, netz: dict, P, s, d):
        """Streifen zwischen Fahrbahn und neuer Boxengasse, der Original bleibt: Vertices darin rücken an seinen äußeren Rand."""
        gassen = [(b, g) for i, b in enumerate(self.liste) for g in [self.gasse(i, b, b.seite or "")] if g and g["streifen"].any()]
        if not gassen:
            return netz, P, s, d
        s, d, ziel = np.asarray(s, float), np.asarray(d, float), np.array(d, float)
        for b, g in gassen:
            n = len(b.stationen)
            r = rel(s, b.von, self.l.L) / (b.laenge / (n - 1))
            im = (r > -0.01) & (r < n - 0.99)
            q = np.clip(r, 0, n - 1)
            halb, grenze = np.interp(q, np.arange(n), g["halb"]), np.interp(q, np.arange(n), g["streifen"])
            m = im & (grenze > 0) & (g["vz"] * d > halb - 0.02) & (g["vz"] * d < halb + grenze - 1e-6)
            ziel[m] = g["vz"] * (halb + grenze)[m]
        return self._ruecken(netz, P, s, d, ziel, np.zeros(len(s), bool))

    def _ruecken(self, netz: dict, P, s, d, ziel, offen):
        """Vertices auf den Querabstand ``ziel`` rücken; Bauteile ganz in ``offen`` entfallen."""
        from . import spiel_geometrie as sg
        tri, o = netz["dreiecke"], netz["oberflaeche"]
        k = {x: i for i, x in enumerate(netz["namen"])}
        bauteil = np.isin(o, [k[x] for x in sg.BAUTEILE if x in k])
        behalten = ~(bauteil & offen[tri].all(axis=1))
        tri = tri.copy()
        rueckt = np.abs(ziel - d) > 1e-9
        # Mauern im Übergang zur nächsten geschlossenen Station behalten ihren Ort: eigene Kopien ihrer Vertices
        steht = np.flatnonzero(bauteil & behalten & rueckt[tri].any(axis=1))
        ids, lokal = np.unique(tri[steht], return_inverse=True)
        je_vertex = lambda w: np.concatenate([w, w[ids]]) if len(ids) else np.array(w)            # noqa: E731
        su = {x: (je_vertex(w) if isinstance(w, np.ndarray) and len(w) == len(s) else w) for x, w in netz["strecken_uv"].items()}
        netz = dict(netz, strecken_uv=su, **{x: je_vertex(netz[x]) for x in ("vertices", "normalen", "uv", "uv32")})
        tri[steht] = lokal.reshape(-1, 3) + len(s)
        kuerzer = np.where(rueckt, np.abs(d) - np.abs(ziel), 0.0)
        n = len(s)
        P, s, d = je_vertex(np.asarray(P, float)), je_vertex(s), je_vertex(d)
        m = np.flatnonzero(rueckt)
        d[m] = ziel[m]
        P[m] = self.l.punkt(s[m], d[m])
        su["quer"][:n] -= kuerzer
        netz["uv"][:n, 0] -= kuerzer / netz["tl"]
        netz["uv32"] = netz["uv"].astype(np.float32)
        flaeche = np.linalg.norm(np.cross(P[tri[:, 1]] - P[tri[:, 0]], P[tri[:, 2]] - P[tri[:, 0]]), axis=1)
        behalten &= bauteil | (flaeche > 1e-4)
        netz["dreiecke"] = tri[behalten]
        for x in ("oberflaeche", "unsichtbar", "ohne_grund"):
            netz[x] = np.asarray(netz[x])[behalten]
        return netz, P, s, d

    def band_boden(self, netz: dict, P, s, d, nimm) -> np.ndarray:
        """Oberfläche je Dreieck; der Auslauf des neuen Bands hat den Boden, der dort im Original liegt, außer der Nutzer hat ihn an
        dieser Stelle selbst gewählt."""
        tri, o = netz["dreiecke"], np.array(netz["oberflaeche"])
        k = {x: i for i, x in enumerate(netz["namen"])}
        for i, b in enumerate(self.liste):
            n = len(b.stationen)
            prof, _m = self.l.qp.an(b.stationen, self.l.L)
            _c, _n, wl, wr, _bl, _br, _st = self.l.an(b.stationen)
            j = np.flatnonzero(nimm & np.isin(o, [k[x] for x in ("gras", "kies", "auslauf", "kunstrasen") if x in k]))
            r = rel(s[tri[j]], b.von, self.l.L).mean(1) / (b.laenge / (n - 1))
            quer = d[tri[j]].mean(1)
            for seite, vz, halb in (("links", 1.0, wl), ("rechts", -1.0, -wr)):
                klasse = self.klasse_band.get((i, seite))
                if klasse is None:
                    continue
                z = np.clip(np.floor(r).astype(int), 0, n - 2)
                e4 = halb + prof[seite]["e"][:, 4]
                m = (r > 0) & (r < n - 1) & (vz * quer > np.interp(r, np.arange(n), e4)) & (klasse[z] != "")
                o[j[m]] = [k.get(x, k["gras"]) for x in klasse[z[m]]]
        return o

    # -------------------------------------------------------------------------- Bodenart des Originals
    def _klasse_an(self, P) -> np.ndarray:
        """Klasse des Generators für den Boden des Originals an Punkten (n, 3): nach dem Oberflächencode der Fahrphysik, hinter der
        Barriere nach dem Material des sichtbaren Geländes; leer ohne Boden."""
        P = np.asarray(P, float)
        aus = np.full(len(P), "", dtype=object)
        if self.codes is None or not len(P):
            return aus
        i, t = self.b.naechstes(P, 6.0)
        aus[i] = [KLASSE_JE_CODE.get(str(c), "gras") for c in np.asarray(self.codes)[t]]
        leer = np.flatnonzero(aus == "")
        if self.sicht is not None and self.sicht_klassen is not None and len(leer):
            i, t = self.sicht.naechstes(P[leer], 6.0)
            aus[leer[i]] = np.asarray(self.sicht_klassen, dtype=object)[t]
        return aus

    def _rand_klasse(self, s, st, d0, vz) -> np.ndarray:
        """Boden außen am neuen Band je Station: der häufigste des Originals auf den nächsten 12 m, längs geglättet. Schmale
        Streifen (Gras am Rand der alten Fahrbahn) zählen dadurch nicht."""
        proben = []
        for x in (1.0, 3.0, 5.0, 7.0, 9.0, 12.0):
            P = self.l.punkt(s, d0 + vz * x, st)
            k = self._klasse_an(P)
            alt = self.alt.enthaelt(P[:, (0, 2)]) if self.alt else np.zeros(len(P), bool)
            k[alt] = self.bodenklassen(P[alt])
            proben.append(k)
        return _haeufigste(np.stack(proben, axis=1), 5)

    def _band_klasse(self, s, st, halb, e, vz) -> np.ndarray:
        """Boden zwischen Grünstreifen und neuer Barriere je Station: der häufigste des Originals dort; leer, wo es schmal ist."""
        breite = e[:, 5] - e[:, 4]
        proben = []
        for x in (0.15, 0.35, 0.55, 0.75, 0.95):
            P = self.l.punkt(s, vz * (halb + e[:, 4] + x * breite), st)
            k = self._klasse_an(P)
            alt = self.alt.enthaelt(P[:, (0, 2)]) if self.alt else np.zeros(len(P), bool)
            k[alt] = self.bodenklassen(P[alt])
            proben.append(k)
        return np.where(breite < 1.0, "", _haeufigste(np.stack(proben, axis=1), 3))

    def bodenklassen(self, P) -> np.ndarray:
        """Klasse des Bodens an Punkten der Spielwelt: die des Originals, auf der alten Strecke die des Bodens daneben."""
        P = np.asarray(P, float).reshape(-1, 3)
        aus = self._klasse_an(P)
        auf_alt = self.alt.enthaelt(P[:, (0, 2)]) if self.alt else np.zeros(len(P), bool)
        if auf_alt.any() and self._neben:
            C, N, K = (np.concatenate([x[i] for x in self._neben]) for i in range(3))
            idx = np.flatnonzero(auf_alt)
            for a in range(0, len(idx), 2048):
                i = idx[a:a + 2048]
                j = np.argmin((P[i, None, 0] - C[None, :, 0]) ** 2 + (P[i, None, 2] - C[None, :, 1]) ** 2, axis=1)
                links = (P[i, 0] - C[j, 0]) * N[j, 0] + (P[i, 2] - C[j, 1]) * N[j, 1] > 0
                aus[i] = K[j, np.where(links, 0, 1)]
        aus[aus == ""] = self.ohne_angabe
        return aus

    # -------------------------------------------------------------------------- Höhen des Originals an der neuen Strecke
    def hoehe(self, xz, y, toleranz: float) -> np.ndarray:
        """Höhe des Originals nahe ``y``: Fahrphysik, wo sie fehlt das sichtbare Gelände; NaN ohne beides."""
        h = self.b.hoehe(xz, y, toleranz)
        leer = ~np.isfinite(h)
        if self.sicht is not None and leer.any():
            h[leer] = self.sicht.hoehe(np.asarray(xz, float)[leer], np.broadcast_to(np.asarray(y, float), (len(h),))[leer], toleranz)
        return h

    def gewicht(self, b: Bereich, r):
        """Wie stark die Höhe dem Original folgt: 1 an Anfang und Ende, 0 in der Mitte; nur Seitenraum immer 1."""
        if b.seite is not None:
            return np.ones(len(r))
        u = min(UEBERGANG_M, b.laenge / 3.0)
        return 1.0 - _sanft(np.minimum(r, b.laenge - r) / u)

    def grundversatz(self, b: Bereich, r) -> np.ndarray:
        """Die Mittellinie des Spiels liegt über der Fahrbahn (0,10 m, dazu Rundung der Höhen): dieser Abstand an Anfang und Ende
        des Bereichs, dazwischen linear. Ohne ihn stünde die neue Fahrbahn ein Stück zu hoch."""
        if getattr(b, "_grund", None) is None:
            w = []
            for s in (b.stationen[0], b.stationen[-1]):
                _c, _n, wl, wr, *_ = self.l.an([s])
                d = np.linspace(wr[0] * 0.8, wl[0] * 0.8, 9)
                p = self.l.punkt(np.full(9, s), d)
                h = self.hoehe(p[:, (0, 2)], p[:, 1], 2.0) - p[:, 1]
                w.append(float(np.nanmedian(h)) if np.isfinite(h).any() else 0.0)
            b._grund = tuple(w)
        a, e = b._grund
        return a + (e - a) * np.clip(np.asarray(r, float) / b.laenge, 0.0, 1.0)

    def zuschlag(self, b: Bereich, s, d, r) -> np.ndarray:
        """Höhenzuschlag der Generatorfläche: an den Enden genau das Original, dazwischen nur der Grundversatz. Eine neue Boxengasse neben
        der bestehenden Strecke liegt eben neben ihr und folgt nicht dem Hang oder Tribünensockel, der dort war."""
        g = self.gasse(next((i for i, x in enumerate(self.liste) if x is b), -1), b, b.seite or "")
        if g is not None:
            x = np.asarray(r, float) / (b.laenge / (len(b.stationen) - 1))
            je = lambda k: np.interp(x, np.arange(len(b.stationen)), g[k])                                    # noqa: E731
            u = np.abs(np.asarray(d, float)) - je("halb")
            p = je("da") * _sanft((u - je("streifen")) / np.maximum(je("innen") - je("streifen"), 0.1))
            return self.abweichung(s, d) * (1.0 - p) + je("grund") * p
        w = self.gewicht(b, r)
        return self.abweichung(s, d) * w + self.grundversatz(b, r) * (1.0 - w)

    def abweichung(self, s, d) -> np.ndarray:
        """Original minus Generatorfläche an (s, d); Lücken aus der Fahrbahnmitte."""
        p = self.l.punkt(s, d)
        h = self.hoehe(p[:, (0, 2)], p[:, 1], 4.0) - p[:, 1]
        leer = ~np.isfinite(h)
        if leer.any():
            q = self.l.punkt(np.asarray(s, float)[leer], np.zeros(int(leer.sum())))
            h0 = self.hoehe(q[:, (0, 2)], q[:, 1], 4.0) - q[:, 1]
            h[leer] = np.where(np.isfinite(h0), h0, 0.0)
        return h

    # -------------------------------------------------------------------------- Netz der neuen Strecke
    def auswaehlen(self, s, d, tri) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(Dreieck gehört zu einem Bereich, Dreieck ist Saum, Höhenzuschlag je Vertex) für Vertices mit Station ``s`` und
        Querabstand ``d``. Der Saum ist die nächste Reihe vor und nach dem Bereich, am fernen Ende unter das Original gesenkt."""
        nimm, saum, dy = np.zeros(len(tri), bool), np.zeros(len(tri), bool), np.zeros(len(s))
        for b in self.liste:
            r = rel(s, b.von, self.l.L)
            ds = b.laenge / (len(b.stationen) - 1)
            nah = (r >= -ds - 1e-3) & (r <= b.laenge + ds + 1e-3)
            if b.seite is not None:
                _c, _n, wl, wr, _bl, _br, _st = self.l.an(s[nah])
                aussen = d[nah] >= wl - 0.02 if b.seite == "links" else d[nah] <= wr + 0.02
                nah[np.flatnonzero(nah)[~aussen]] = False
            quer = nah[tri].all(axis=1) & ((r[tri].max(1) - r[tri].min(1)) < self.l.L / 2)
            vor, nach = r[tri].max(1) <= 1e-3, r[tri].min(1) >= b.laenge - 1e-3
            rand = quer & (vor | nach) & ((r[tri].max(1) - r[tri].min(1)) > 1e-3)
            ids = np.unique(tri[rand])
            fern = (r[ids] < -1e-3) | (r[ids] > b.laenge + 1e-3)
            dy[ids[fern]] = self.abweichung(s[ids[fern]], d[ids[fern]]) - SAUM_TIEFE_M
            saum |= rand
            drin = (r >= -1e-3) & (r <= b.laenge + 1e-3) & nah
            if b.seite is not None:
                _c, _n, wl, wr, _bl, _br, _st = self.l.an(s[drin])
                aussen = d[drin] >= wl - 0.02 if b.seite == "links" else d[drin] <= wr + 0.02
                drin[np.flatnonzero(drin)[~aussen]] = False
            sel = drin[tri].all(axis=1)
            sel &= (r[tri].max(1) - r[tri].min(1)) < self.l.L / 2
            nimm |= sel
            ids = np.unique(tri[sel])
            dy[ids] = self.zuschlag(b, s[ids], d[ids], np.clip(r[ids], 0.0, b.laenge))
        return nimm, saum & ~nimm, dy

    # -------------------------------------------------------------------------- Ausschnitt und Anschluss
    def _alte_strecke(self):
        """Gebiet der alten Strecke in den geänderten Bereichen (``alt``), mit Rand für ihre Aufkleber (``spuren``), und der Boden
        links und rechts daneben (``_neben``)."""
        alt, spuren, fremd, self._neben = [], [], [], []
        for i_b, x in enumerate(self.v.verlauf):                         # alte Strecke des geänderten Stücks
            n = max(2, int(math.ceil(np.mod(x["alt_bis"] - x["alt_von"], self.l0.L) / 2.0)) + 1)
            s = np.mod(x["alt_von"] + np.linspace(0.0, np.mod(x["alt_bis"] - x["alt_von"], self.l0.L), n), self.l0.L)
            c, nl, wl, wr, _bl, _br, st = self.l0.an(s)
            prof, _m = self.l0.qp.an(s, self.l0.L)
            rand, klassen = {}, []
            for name, halb, vz in (("links", wl, 1.0), ("rechts", -wr, -1.0)):
                e = prof[name]["e"]
                r = self.raender.get((i_b, name))
                nah = e[:, 5] <= ALT_WEIT_M
                if r is not None:
                    nah &= ~r.offen[np.round(np.linspace(0, len(r.offen) - 1, n)).astype(int)]
                weit = np.where(nah, e[:, 5] + 2.0, e[:, 4] + 1.0)
                rand[name] = vz * (halb + weit)
                # Boden daneben (über einen schmalen Grasstreifen hinweg), sonst zwischen Randstein und Barriere
                k = np.stack([self._klasse_an(self.l0.punkt(s, rand[name] + vz * x, st)) for x in (2.0, 4.0, 6.0, 8.0, 11.0)], axis=1)
                leer = np.all(k == "", axis=1)
                k[leer, 0] = self._klasse_an(self.l0.punkt(s, vz * (halb + 0.5 * (e[:, 3] + e[:, 5])), st))[leer]
                klassen.append(_haeufigste(k, 5))
                rand[name] = rand[name] + vz * np.where(nah, 0.0, self._randstreifen(s, rand[name], vz, st, klassen[-1]))
            for liste, x in ((alt, 0.0), (spuren, AUFKLEBER_M)):
                pa = np.c_[c[:, 0] + (rand["rechts"] - x) * nl[:, 0], c[:, 2] + (rand["rechts"] - x) * nl[:, 1]]
                pe = np.c_[c[:, 0] + (rand["links"] + x) * nl[:, 0], c[:, 2] + (rand["links"] + x) * nl[:, 1]]
                liste.append(np.stack([pa[:-1], pa[1:], pe[1:], pe[:-1]], axis=1))
            self._neben.append((c[:, (0, 2)], nl, np.stack(klassen, axis=1)))
            for name, k in zip(("links", "rechts"), klassen):            # Grasstreifen der alten Strecke in Kies oder Asphalt
                pe = np.c_[c[:, 0] + rand[name] * nl[:, 0], c[:, 2] + rand[name] * nl[:, 1]]
                q = np.stack([c[:-1][:, (0, 2)], c[1:][:, (0, 2)], pe[1:], pe[:-1]], axis=1)
                fremd.append(q[(k[:-1] != "gras") & (k[1:] != "gras")])
        self.alt = Gebiet(np.concatenate(alt)) if alt else Gebiet(np.zeros((0, 4, 2)))
        #: Teil davon, der nicht zu Gras wird: Dort muss auch das Gras des Originals weichen
        self.alt_fremd = Gebiet(np.concatenate(fremd)) if fremd else Gebiet(np.zeros((0, 4, 2)))
        #: Bremsspuren und Schmutz der alten Strecke reichen über ihren Rand hinaus
        self.spuren = Gebiet(np.concatenate(spuren)) if spuren else Gebiet(np.zeros((0, 4, 2)))

    def _paar(self, b: Bereich, x: dict) -> tuple:
        """Zugehörige Strecken eines Stücks: (Anfang alt, Stützstellen alt, Stützstellen neu) in Metern ab Anfang. Die Reste bis zum
        Stationsraster an beiden Enden bilden sich 1:1 ab."""
        vorn = float(rel(x["von"], b.von, self.l.L))
        weg1, weg0 = float(np.mod(x["bis"] - x["von"], self.l.L)), float(np.mod(x["alt_bis"] - x["alt_von"], self.l0.L))
        hinten = max(0.0, b.laenge - vorn - weg1)
        return (float(np.mod(x["alt_von"] - vorn, self.l0.L)), np.cumsum([0.0, vorn, weg0, hinten]), np.cumsum([0.0, vorn, weg1, hinten]))

    def umlegen(self, b: Bereich, x: dict, P) -> Tuple[np.ndarray, np.ndarray]:
        """Punkte der alten Fahrbahn auf die neue legen, mit gleichem Anteil an Länge und Breite: (Ort in der Draufsicht, Drehung um die
        Hochachse als Cosinus und Sinus)."""
        P = np.asarray(P, float)
        a0, alt, neu = self._paar(b, x)
        n = max(2, int(math.ceil(alt[-1] / 0.5)) + 1)
        r = np.linspace(0.0, alt[-1], n)
        c, _nl, _wl, _wr, _bl, _br, st = self.l0.an(np.mod(a0 + r, self.l0.L))
        j = np.concatenate([np.argmin((P[i:i + 2048, None, 0] - c[None, :, 0]) ** 2 + (P[i:i + 2048, None, 2] - c[None, :, 2]) ** 2, axis=1)
                            for i in range(0, len(P), 2048)]) if len(P) else np.zeros(0, int)
        r0 = np.clip(r[j] + (P[:, 0] - c[j, 0]) * st.t[j, 0] + (P[:, 2] - c[j, 2]) * st.t[j, 1], 0.0, alt[-1])
        c, nl, wl, wr, _bl, _br, st0 = self.l0.an(np.mod(a0 + r0, self.l0.L))
        d = (P[:, 0] - c[:, 0]) * nl[:, 0] + (P[:, 2] - c[:, 2]) * nl[:, 1]
        s1 = np.mod(b.von + np.interp(r0, alt, neu), self.l.L)
        _c, _n, wl1, wr1, _bl, _br, st1 = self.l.an(s1)
        d = np.where(d > 0, d * wl1 / np.maximum(wl, 0.1), d * wr1 / np.minimum(wr, -0.1))
        q = self.l.punkt(s1, d, st1)
        # an beiden Enden genau am alten Ort: die Linien liegen dort bis zu 0,1 m auseinander, das gäbe einen Versatz in den Spuren
        am_ende = 1.0 - _sanft(np.minimum(np.interp(r0, alt, neu), neu[-1] - np.interp(r0, alt, neu)) / SPUREN_UEBERGANG_M)
        am_ende *= np.hypot(q[:, 0] - P[:, 0], q[:, 2] - P[:, 2]) < 0.6
        q[:, (0, 2)] += (P[:, (0, 2)] - q[:, (0, 2)]) * am_ende[:, None]
        cos = st0.t[:, 0] * st1.t[:, 0] + st0.t[:, 1] * st1.t[:, 1]
        sin = st0.t[:, 0] * st1.t[:, 1] - st0.t[:, 1] * st1.t[:, 0]
        return q, np.c_[cos, sin]

    def fahrbahn_alt(self, b: Bereich, x: dict) -> Gebiet:
        """Alte Fahrbahn des Stücks (von Rand zu Rand) in der Draufsicht."""
        a0, alt, _neu = self._paar(b, x)
        s = np.mod(a0 + np.linspace(0.0, alt[-1], max(2, int(math.ceil(alt[-1])) + 1)), self.l0.L)
        c, nl, wl, wr, _bl, _br, _st = self.l0.an(s)
        pa, pe = (np.c_[c[:, 0] + d * nl[:, 0], c[:, 2] + d * nl[:, 1]] for d in (wr, wl))
        return Gebiet(np.stack([pa[:-1], pa[1:], pe[1:], pe[:-1]], axis=1))

    def _randstreifen(self, s, d0, vz, st, umgebung) -> np.ndarray:
        """Breite schmaler Streifen am Rand der alten Fahrbahn (Gras vor dem Kies, Asphalt vor dem Gras), bis der Boden der
        ``umgebung`` beginnt; 0, wenn er auf 8 m nicht kommt."""
        breite, offen = np.zeros(len(s)), np.ones(len(s), bool)
        for x in range(1, STREIFEN_MAX_M + 1):
            k = self._klasse_an(self.l0.punkt(s, d0 + vz * float(x), st))
            offen &= (k != umgebung) & (k != "")
            breite[offen] = x
        breite[offen] = 0.0                                              # kein Streifen, sondern eine breite Fläche
        k = 2                                                            # einzelne Ausreißer weg
        return np.array([np.median(breite[max(0, i - k):i + k + 1]) for i in range(len(breite))])

    def ausschneiden(self):
        """Vierecke des Ausschnitts und Anschlussstreifen aller Bereiche; ``fahrraum`` = nur zwischen den Barrieren,
        ``fahrraum_eng`` = ``FASSADE_M`` schmaler, ``fahrbahn`` = Punkte der Oberfläche (n, 3)."""
        self._alte_strecke()
        self.klasse_rand = {}                                # (Bereich, Seite) → Boden außen am Band je Station
        self.klasse_band = {}                                # ebenso der Boden des Bands hinter dem Grünstreifen, leer = Definition
        fahrraum, eng, bahn = [], [], []
        for i_b, b in enumerate(self.liste):
            s = b.stationen
            c, nl, wl, wr, bl, br, st = self.l.an(s)
            (bl, offen_l), (br, offen_r) = self.aussen(i_b, b, "links"), self.aussen(i_b, b, "rechts")
            r = np.arange(len(s)) * (b.laenge / (len(s) - 1))
            w = self.gewicht(b, r)
            rand = {}
            for name, d0, vz, radius, offen in (("links", bl, 1.0, st.kappa, offen_l), ("rechts", br, -1.0, -st.kappa, offen_r)):
                if b.seite not in (None, name):
                    continue
                ab = self.abweichung(s, d0)
                h_rand = self.l.punkt(s, d0, st)[:, 1] + ab * w + self.grundversatz(b, r) * (1.0 - w)   # Höhe des neuen Rands
                h_org = self.l.punkt(s, d0, st)[:, 1] + ab
                g = self.gasse(i_b, b, name)
                if g is not None:
                    p = self.l.punkt(s, d0, st)
                    h_rand = p[:, 1] + self.zuschlag(b, s, d0, r)
                    # hinter der Gasse kann ein ganzer Tribünenhang stehen (Spielberg: 8,6 m); ohne ihn endete er offen in der Luft
                    # unter Tribünen fehlt der Boden oft ganz: dann gilt der erste weiter außen, und die Böschung reicht bis dorthin
                    luecke, h = np.zeros(len(s)), self.hoehe(p[:, (0, 2)], h_rand, HANG_M)
                    for x in np.arange(2.0, LUECKE_M + 0.1, 2.0):
                        leer = np.flatnonzero(~np.isfinite(h))
                        if not len(leer):
                            break
                        q = self.l.punkt(s, d0 + vz * x, st)[leer]
                        h[leer] = self.hoehe(q[:, (0, 2)], h_rand[leer], HANG_M)
                        luecke[leer] = np.where(np.isfinite(h[leer]), x, 0.0)
                    h_org = np.where(np.isfinite(h), h, h_org)
                    self._saum_innen(s, st, g)
                    wl, wr = (wl + g["streifen"], wr) if vz > 0 else (wl, wr - g["streifen"])               # ab hier entfällt das Original
                breite = _gleitendes_maximum(np.clip(ANSCHLUSS_MIN_M + ANSCHLUSS_JE_M * np.abs(h_rand - h_org), ANSCHLUSS_MIN_M,
                                                     ANSCHLUSS_MAX_M), 4)
                if g is not None:
                    breite = np.maximum(breite, _gleitendes_maximum(np.where(luecke > 0, luecke + ANSCHLUSS_MIN_M, 0.0), 2))
                # nicht in andere Streckenteile und nicht über den Krümmungsmittelpunkt hinaus (Innenseite)
                frei = self.nachbar(s, d0, vz, nl, c)
                breite = np.minimum(breite, np.maximum(frei - ANSCHLUSS_ABSTAND_M, 0.5))
                if offen.any():                                           # vor der Barriere des Originals enden
                    x = self.raender[(i_b, name)]
                    breite = np.where(offen, np.minimum(breite, np.maximum(x.wand - x.band - ANSCHLUSS_ABSTAND_M, 1.0)), breite)
                innen = radius > 1e-6                                     # Kurve biegt zu dieser Seite
                grenze = np.where(innen, 0.95 / np.maximum(radius, 1e-6) - np.abs(d0), np.inf)
                breite = np.maximum(np.minimum(breite, grenze), 0.3)
                rand[name] = d0 + vz * breite
                self.klasse_rand[(i_b, name)] = self._rand_klasse(s, st, d0, vz)
                if b.seite is None and (i_b, name) in self.raender:
                    prof, _m = self.l.qp.an(s, self.l.L)
                    k = np.where(offen, self.klasse_rand[(i_b, name)], self._band_klasse(s, st, wl if vz > 0 else -wr, prof[name]["e"], vz))
                    self.klasse_band[(i_b, name)] = np.where(self.v.rand_geaendert(name, s), "", k)
                self._streifen(s, st, d0, vz, breite, h_rand, h_org, self.klasse_rand[(i_b, name)], bool(offen.any()))
            a = rand.get("rechts", wl if b.seite == "links" else None)
            e = rand.get("links", wr if b.seite == "rechts" else None)
            pa = np.c_[c[:, 0] + a * nl[:, 0], c[:, 2] + a * nl[:, 1]]
            pe = np.c_[c[:, 0] + e * nl[:, 0], c[:, 2] + e * nl[:, 1]]
            self.vierecke.append(np.stack([pa[:-1], pa[1:], pe[1:], pe[:-1]], axis=1))
            i0, i1 = (wl if b.seite == "links" else br), (wr if b.seite == "rechts" else bl)
            fa = np.c_[c[:, 0] + i0 * nl[:, 0], c[:, 2] + i0 * nl[:, 1]]
            fe = np.c_[c[:, 0] + i1 * nl[:, 0], c[:, 2] + i1 * nl[:, 1]]
            fahrraum.append(np.stack([fa[:-1], fa[1:], fe[1:], fe[:-1]], axis=1))
            # für Gebäude des Originals etwas schmaler: Fassaden stehen bis 1,5 m vor der eingelesenen Barriere (Monaco)
            e0 = i0 if b.seite == "links" else np.minimum(br + FASSADE_M, wr - 0.5)
            e1 = i1 if b.seite == "rechts" else np.maximum(bl - FASSADE_M, wl + 0.5)
            ga, ge = (np.c_[c[:, 0] + e * nl[:, 0], c[:, 2] + e * nl[:, 1]] for e in (e0, e1))
            eng.append(np.stack([ga[:-1], ga[1:], ge[1:], ge[:-1]], axis=1))
            quer = max(2, int(np.ceil(float(np.max(np.abs(i1 - i0))))) + 1)                   # Punkte alle 1 m quer, längs je Station
            bahn += [self.l.punkt(s, i0 + (i1 - i0) * u, st) for u in np.linspace(0.0, 1.0, quer)]
        self.fahrbahn = np.concatenate(bahn) if bahn else np.zeros((0, 3))
        self.fahrraum_eng = Gebiet(np.concatenate(eng)) if eng else Gebiet(np.zeros((0, 4, 2)))
        self.gebiet = Gebiet(np.concatenate(self.vierecke)) if self.vierecke else Gebiet(np.zeros((0, 4, 2)))
        self.fahrraum = Gebiet(np.concatenate(fahrraum)) if fahrraum else Gebiet(np.zeros((0, 4, 2)))

    def nachbar(self, s, d0, vz, nl, c) -> np.ndarray:
        """Freier Platz vom Rand ``d0`` nach außen bis zur Barriere eines anderen Streckenteils (neue Strecke)."""
        L, n = self.l.L, int(self.l.L // 4)
        q = np.arange(n) * (L / n)
        cq, nq, _wl, _wr, bl, br, _st = self.l.an(q)
        halb = np.maximum(bl, -br)
        aus = np.full(len(s), 1e3)
        for i in range(len(s)):
            weit = np.abs(np.mod(q - s[i] + L / 2, L) - L / 2) > np.maximum(60.0, 3.0 * abs(d0[i]))
            o = np.array([c[i, 0] + d0[i] * nl[i, 0], c[i, 2] + d0[i] * nl[i, 1]])
            v = np.c_[cq[:, 0], cq[:, 2]] - o
            laengs = (v[:, 0] * nl[i, 0] + v[:, 1] * nl[i, 1]) * vz
            quer = np.abs(v[:, 0] * nl[i, 1] - v[:, 1] * nl[i, 0])
            nah = weit & (laengs > 0) & (quer < 6.0) & (np.abs(cq[:, 1] - c[i, 1]) < 4.5)
            if nah.any():
                aus[i] = max(0.0, float(np.min(laengs[nah] - halb[nah])))
        return aus

    def naht_pruefen(self) -> dict:
        """Höhenunterschied der neuen Fahrbahn zum Original an Anfang und Ende der Bereiche (m, größter Wert)."""
        aus = {}
        for b in self.liste:
            if b.seite is not None:
                continue
            for name, s in (("anfang", b.stationen[0]), ("ende", b.stationen[-1])):
                _c, _n, wl, wr, *_ = self.l.an([s])
                d = np.linspace(wr[0], wl[0], 9)
                ab = self.abweichung(np.full(9, s), d)
                aus["%s %.0f m" % (name, s)] = round(float(np.abs(ab).max()), 3)
        return aus

    def _saum_innen(self, s, st, g):
        """Schmale Fläche unter der Naht zwischen dem Streifen des Originals und der neuen Boxengasse; dazwischen sähe man sonst jeden Riss."""
        zeilen = []
        for x in (-SAUM_M, 0.0, SAUM_M):
            p = self.l.punkt(s, g["vz"] * (g["halb"] + g["streifen"] + x), st)
            h = self.hoehe(p[:, (0, 2)], p[:, 1] + g["grund"], 4.0)
            p[:, 1] = np.where(np.isfinite(h), h, p[:, 1] + g["grund"]) - (SAUM_TIEFE_M if x else SAUM_TIEFE_M / 2.0)
            zeilen.append(p)
        n, da = len(s), g["streifen"] > 0
        P, i = np.concatenate(zeilen), np.flatnonzero(da[:-1] & da[1:])
        if not len(i):
            return
        tri = np.concatenate([np.r_[np.c_[z * n + i, z * n + i + 1, (z + 1) * n + i + 1], np.c_[z * n + i, (z + 1) * n + i + 1, (z + 1) * n + i]]
                              for z in range(2)])
        N = np.cross(P[tri[:, 1]] - P[tri[:, 0]], P[tri[:, 2]] - P[tri[:, 0]])
        tri = np.where((N[:, 1] < 0)[:, None], tri[:, ::-1], tri)
        self.streifen.append((P, tri, np.full(len(tri), "gras", dtype=object)))

    def _streifen(self, s, st, d0, vz, breite, h_rand, h_org, klasse, saum_innen: bool = False):
        """Netz vom neuen Rand bis zum Rand des Ausschnitts, nach außen Zeile für Zeile auf dem Originalgelände; dazu ein Saum
        rundum, der unter das Original taucht (``saum_innen``: auch unter das neue Band, ohne Barriere sieht man dort jeden Riss).
        ``klasse``: Boden je Station."""
        k = max(2, int(math.ceil(float(breite.max()) / 3.0)) + 1)
        u = np.linspace(0.0, 1.0, k)
        unten = np.array(h_org, float)
        zeilen = []
        for i, a in enumerate(u):
            d = d0 + vz * breite * a
            p = self.l.punkt(s, d, st)
            h = self.hoehe(p[:, (0, 2)], unten, 6.0)                      # nächste Fläche zur vorigen Zeile (Hänge, Ebenen)
            h = np.where(np.isfinite(h), h, unten)
            unten = h
            p[:, 1] = h + (h_rand - h_org) * (1.0 - _sanft(a))
            zeilen.append(p)
        # Saum: außen eine Zeile weiter, an Anfang und Ende eine Station weiter, jeweils etwas tiefer
        p = self.l.punkt(s, d0 + vz * (breite + SAUM_M), st)
        h = self.hoehe(p[:, (0, 2)], unten, 6.0)
        p[:, 1] = np.where(np.isfinite(h), h, unten) - SAUM_TIEFE_M
        zeilen.append(p)
        if saum_innen:
            p = self.l.punkt(s, d0 - vz * 0.5 * SAUM_M, st)
            p[:, 1] = h_rand - SAUM_TIEFE_M
            zeilen.insert(0, p)
        k = len(zeilen)
        G = np.stack(zeilen)                                             # (Zeile, Station, 3)
        ende = []
        for i, j in ((0, 1), (-1, -2)):
            richtung = G[:, i] - G[:, j]
            q = G[:, i] + richtung / np.maximum(np.linalg.norm(richtung, axis=1, keepdims=True), 1e-6) * SAUM_M
            h = self.hoehe(q[:, (0, 2)], G[:, i, 1], 6.0)
            q[:, 1] = np.where(np.isfinite(h), h, G[:, i, 1]) - SAUM_TIEFE_M
            ende.append(q)
        G = np.concatenate([ende[0][:, None], G, ende[1][:, None]], axis=1)
        P = G.reshape(-1, 3)
        n = G.shape[1]
        i = np.arange(n - 1)
        zelle = np.asarray(klasse, dtype=object)[np.clip(i - 1, 0, len(klasse) - 1)]
        tri, klassen = [], []
        for z in range(k - 1):
            a, b, c, d = z * n + i, z * n + i + 1, (z + 1) * n + i + 1, (z + 1) * n + i
            tri += [np.c_[a, b, c], np.c_[a, c, d]]
            klassen += [zelle, zelle]
        tri, klassen = np.concatenate(tri), np.concatenate(klassen)
        N = np.cross(P[tri[:, 1]] - P[tri[:, 0]], P[tri[:, 2]] - P[tri[:, 0]])
        tri = np.where((N[:, 1] < 0)[:, None], tri[:, ::-1], tri)
        fl = np.linalg.norm(N, axis=1)
        self.streifen.append((P, tri[fl > 1e-4], klassen[fl > 1e-4]))


# ---------------------------------------------------------------------------------------------- Einsetzen
#: Oberflächencodes senkrechter oder harter Bauteile in der Fahrphysik (kein Boden)
BAUTEIL_CODES = ("SCON", "SMET", "TYRW", "DEFA", "SPLA", "SIGN")


def _physik_lesen(archiv):
    """(Ressource, Vertices, Dreiecke, Codes, Attribute, Flags) der Fahrphysik."""
    from ego import trn
    from . import spiel_geometrie as sg
    r = archiv.find(sg.physik_kennung(archiv))
    pv, pt, pc, pa, pf, _g = trn.mesh_mit_attributen(trn.open_trn(r.data()).geometry())
    pc = np.array([c if isinstance(c, str) else c.decode("latin1") for c in pc])
    return r, np.asarray(pv, float), np.asarray(pt, np.int64), pc, pa, pf


def physik_boden(archiv) -> Boden:
    """Höhenabfrage der Fahrphysik im Archiv (ohne Mauern)."""
    _r, pv, pt, pc, _a, _f = _physik_lesen(archiv)
    return Boden(pv, pt[~np.isin(pc, BAUTEIL_CODES)])


def kollision_einsetzen(archiv, kollision, hinweise, versatz) -> dict:
    """Kollisionsquader eigener Modelle an die sonst unveränderte Fahrphysik anhängen."""
    from ego.trn_erzeugen import kantenflags, trn_erzeugen
    r, pv, pt, pc, pa, pf = _physik_lesen(archiv)
    neu = []
    b = _kollision(archiv, kollision, hinweise, versatz, lambda Q, T, code: neu.append((Q, T, code)))
    if neu:
        Q, T, code = neu[0]
        v, t = np.concatenate([pv, Q]), np.concatenate([pt, T + len(pv)])
        f = np.concatenate([np.asarray(pf, np.uint8), kantenflags(v, t)[len(pt):]]).astype(np.uint8)
        a = np.concatenate([np.asarray(pa, np.uint32), np.full(len(Q), 0xffffffff, np.uint32)])
        r.set_fragment_data(0, trn_erzeugen(v, t, list(pc) + [code] * len(T), vertex_attribute=a, flags=f, max_dreiecke=512))
    return b


def _sichtboden(netze, arten, kies, linie: Linie, linie_alt: Linie, vergleich, umkreis: float = 160.0) -> tuple:
    """(Höhenabfrage des sichtbaren Geländes ohne Aufkleber rund um die geänderten Bereiche, Bodenart je Dreieck). ``arten``
    (``material_arten``) und ``kies`` je Material."""
    kaesten = []
    for x in vergleich.verlauf + vergleich.links + vergleich.rechts:
        for l, von, bis in ((linie, x["von"], x["bis"]), (linie_alt, x["alt_von"], x["alt_bis"])):
            weite = np.mod(bis - von, l.L)
            c = l.an(np.mod(von + np.linspace(0.0, weite, max(2, int(weite // 20) + 2)), l.L))[0][:, (0, 2)]
            kaesten.append((c.min(0) - umkreis, c.max(0) + umkreis))
    P, T, K, basis = [], [], [], 0
    for n in netze:
        if arten[n.material] == "aufkleber":
            continue
        q = np.asarray(n.positionen, float)
        m = q[n.dreiecke].mean(1)[:, (0, 2)]
        nah = np.zeros(len(m), bool)
        for lo, hi in kaesten:
            nah |= np.all((m >= lo) & (m <= hi), axis=1)
        if nah.any():
            ids, lokal = np.unique(n.dreiecke[nah], return_inverse=True)
            P.append(q[ids])
            T.append(lokal.reshape(-1, 3) + basis)
            K += ["kies" if kies[n.material] else "gras" if arten[n.material] == "gras" else "auslauf"] * int(nah.sum())
            basis += len(ids)
    return (Boden(np.concatenate(P), np.concatenate(T)), np.array(K, dtype=object)) if P else (None, None)


def aufkleber_umlegen(netze, namen, er: Ersetzer, karte: "Weltbild", P, dreiecke, arten=None) -> list:
    """Reifenspuren, Schmutz und Fugen der alten Fahrbahn auf der neuen: neue ``TerrainNetz``. ``namen`` und ``arten``
    (``material_arten``) je Material; ``P``/``dreiecke``: gebaute Fahrbahn. Jedes Stück wird an ihren Dreiecken geteilt und liegt danach
    genau so hoch darüber wie im Original (meist 1–10 mm, in Shanghai schweben die Spuren 5 cm darüber); ohne Teilen verschwände es
    an Knicken unter ihr. Gemessen wird gegen die sichtbare Fahrbahn, wo es sie nicht gibt gegen die Fahrphysik."""
    aus = []
    dreiecke = np.asarray(dreiecke, np.int64)
    if not len(dreiecke):
        return aus
    strasse, flaechen = Boden(P, dreiecke), np.asarray(P, float)[dreiecke][:, :, (0, 2)]
    for b, x in zip([b for b in er.liste if b.seite is None], er.v.verlauf):
        alt = er.fahrbahn_alt(b, x)
        c = er.l.an(b.stationen)[0][:, (0, 2)]
        nah = np.all((flaechen.max(1) >= c.min(0) - 20.0) & (flaechen.min(1) <= c.max(0) + 20.0), axis=1)
        neu = Gebiet(flaechen[nah][:, (0, 1, 2, 2)])
        for n in netze:
            name = namen[n.material]
            if not MITNEHMEN.search(name) or NICHT_MITNEHMEN.search(name) or (arten is not None and arten[n.material] != "aufkleber"):
                continue
            A, plan = _attribute(n)
            _rest, (p, t, A, _h) = alt.zerlegen(n.positionen, n.dreiecke, A)
            if not len(t):
                continue
            ids, lokal = np.unique(t, return_inverse=True)
            p, t, A = p[ids], lokal.reshape(-1, 3), A[ids]
            grund = er.b.hoehe(p[:, (0, 2)], p[:, 1], 0.5)
            if er.sicht is not None:
                oben = er.sicht.hoehe(p[:, (0, 2)], p[:, 1], 0.5)
                grund = np.where(np.isfinite(oben), oben, grund)
            hoch = np.clip(np.where(np.isfinite(grund), p[:, 1] - grund, 0.003), *AUFKLEBER_HOCH_M)
            q, drehung = er.umlegen(b, x, p)
            spalte = 0
            welt = None
            for feld, k in plan:
                if feld in ("normalen", "tangenten"):
                    a = A[:, spalte:spalte + 3].copy()
                    A[:, spalte] = a[:, 0] * drehung[:, 0] - a[:, 2] * drehung[:, 1]
                    A[:, spalte + 2] = a[:, 0] * drehung[:, 1] + a[:, 2] * drehung[:, 0]
                elif feld == "uv_welt" and np.median(np.abs(A[:, spalte:spalte + 2] - karte.uv(p[:, (0, 2)]))) < 1e-3:
                    welt = spalte
                spalte += k
            _rest, (q, t, A, _h) = neu.zerlegen(q, t, np.c_[A, hoch])
            if not len(t):
                continue
            ids, lokal = np.unique(t, return_inverse=True)
            q, t, A = q[ids], lokal.reshape(-1, 3), A[ids]
            h = strasse.hoehe(q[:, (0, 2)], q[:, 1], 6.0)
            q[:, 1] = np.where(np.isfinite(h), h, q[:, 1]) + A[:, -1]
            if welt is not None:
                A[:, welt:welt + 2] = karte.uv(q[:, (0, 2)])
            spalte = 0
            for feld, k in plan:                             # beim Teilen linear gemischt: wieder Länge 1
                if feld == "tangenten":
                    A[:, spalte:spalte + 3] /= np.maximum(np.linalg.norm(A[:, spalte:spalte + 3], axis=1, keepdims=True), 1e-9)
                spalte += k
            N = np.cross(q[t[:, 1]] - q[t[:, 0]], q[t[:, 2]] - q[t[:, 0]])
            t = np.where((N[:, 1] < 0)[:, None], t[:, ::-1], t)[np.linalg.norm(N, axis=1) > 1e-6]
            if len(t):
                aus.append(_netz_bauen(n.material, q, t, A[:, :-1], plan))
    return aus


def _attribute(n) -> Tuple[np.ndarray, list]:
    """Alle Vertexattribute eines TerrainNetz als eine Matrix und ihr Aufbau (Name, Spalten)."""
    teile, plan = [], []
    for name in ("uvs", "normalen", "tangenten", "farben", "uv_welt", "uv_zusatz", "normale_w"):
        w = getattr(n, name)
        if w is None:
            continue
        w = np.asarray(w, float).reshape(len(n.positionen), -1)
        plan.append((name, w.shape[1]))
        teile.append(w)
    return np.concatenate(teile, axis=1), plan


def material_arten(archiv, t) -> List[str]:
    """Je Material des Geländes: ``gras`` (bleibt), ``aufkleber`` (liegt über anderem Boden) oder ``fest`` (Boden)."""
    from ego import grafik as g
    aus = []
    for kennung in t.materialien:
        name = kennung.rsplit("/", 1)[-1].lower()
        r = archiv.find(kennung)
        try:
            shader = g.Material.aus_bytes(r.fragments[0].read()).shader.rsplit("/", 1)[-1].split(".")[0] if r is not None else ""
        except Exception:  # noqa: BLE001  unbekanntes Material: wie fester Boden behandeln
            shader = ""
        if shader in AUFKLEBER_SHADER or name.startswith("decal_"):
            aus.append("aufkleber")
        elif shader in GRAS_SHADER and "gravel" not in name:
            aus.append("gras")
        else:
            aus.append("fest")
    return aus


def _netz_bauen(material, P, tri, A, plan):
    from ego import grafik_terrain as gt
    ids, lokal = np.unique(tri, return_inverse=True)
    werte, i = {}, 0
    for name, k in plan:
        w = np.nan_to_num(A[ids, i:i + k], nan=0.0, posinf=0.0, neginf=0.0)      # Hungaroring: ungültige Werte schon im Original
        i += k
        if name == "normalen":
            w = w / np.maximum(np.linalg.norm(w, axis=1, keepdims=True), 1e-9)
            w[np.linalg.norm(w, axis=1) < 0.5] = (0.0, 1.0, 0.0)
        elif name == "tangenten":
            w = np.c_[w[:, :3], np.where(w[:, 3] < 0, -1.0, 1.0)]
        elif name == "farben":
            w = np.clip(np.round(w), 0, 255)
        elif name == "normale_w":
            w = w[:, 0]
        werte[name] = w
    return gt.TerrainNetz(material, P[ids], lokal.reshape(-1, 3), **werte)


@dataclass
class Weltbild:
    """Abbildung der Draufsicht (x, z) auf die Bodenkarten: ``uv = xz · A + b``. Meist achsparallel, in Mexiko gedreht."""
    A: np.ndarray
    b: np.ndarray

    def uv(self, xz) -> np.ndarray:
        return np.asarray(xz, float) @ self.A + self.b

    def welt(self, uv) -> np.ndarray:
        return (np.asarray(uv, float) - self.b) @ np.linalg.inv(self.A)

    @property
    def meter(self) -> float:
        """Kantenlänge der Karte in Metern."""
        return float(1.0 / np.sqrt(abs(np.linalg.det(self.A))))

    @classmethod
    def aus_quadrat(cls, x0: float, z0: float, kante: float) -> "Weltbild":
        return cls(np.eye(2) / kante, np.array([-x0 / kante, -z0 / kante]))


def weltbild(netze) -> Weltbild:
    """Weltprojektion des Originals aus dem zweiten UV-Paar seiner Netze: die Abbildung, in der die meisten Dreiecke
    übereinstimmen (Aufkleber und Bremsspuren tragen dort teils andere Werte)."""
    kand = []
    for n in netze:
        if n.uv_welt is None or len(n.positionen) < 50:
            continue
        P, w = np.asarray(n.positionen, float)[:, (0, 2)], np.asarray(n.uv_welt, float)
        if min(np.ptp(P[:, 0]), np.ptp(P[:, 1])) < 50 or not np.isfinite(w).all():
            continue
        M, *_ = np.linalg.lstsq(np.c_[P, np.ones(len(P))], w, rcond=None)
        A, b = M[:2], M[2]
        rest = np.percentile(np.abs(P @ A + b - w), 95)
        # rechtwinklig, gleicher Maßstab in beiden Richtungen, 500 m bis 12 km Kante
        laenge = np.linalg.norm(A, axis=0)
        if rest < 3e-3 and laenge.min() > 8e-5 and laenge.max() < 2e-3 and abs(laenge[0] / laenge[1] - 1) < 0.02 and abs(A[:, 0] @ A[:, 1]) < 0.02 * laenge[0] ** 2:
            kand.append((len(n.dreiecke), float(rest), A, b))
    if not kand:
        raise ValueError("World projection of the original terrain not recognised")
    alle = np.concatenate([np.asarray(n.positionen, float)[:, (0, 2)] for n in netze])
    ecken = np.array([[x, z] for x in np.percentile(alle[:, 0], (5, 95)) for z in np.percentile(alle[:, 1], (5, 95))])
    bild = [ecken @ A + b for _n, _r, A, b in kand]
    gruppe = max(([k for k in range(len(kand)) if np.abs(bild[i] - bild[k]).max() < 0.01] for i in range(len(kand))),
                 key=lambda g: sum(kand[k][0] for k in g))
    _n, _r, A, b = min((kand[k] for k in gruppe), key=lambda k: (k[1] > 3e-4, -k[0]))
    return Weltbild(A, b)


def fortschritt_original(netze, punkt, richtung, laenge: float, umkreis: float = 25.0) -> Optional[float]:
    """Rundenfortschritt, den die Fahrbahn des Originals an ``punkt`` auf ihre TrackInfo-Karte legt (Zusatz-UV z); daran schließt
    neue Fahrbahn an. Er zählt ab der Zeitnahmelinie des Spiels, nicht ab der Ziellinie des Imports (Suzuka 304 m auseinander).
    Erkannt an seiner Steigung: eine Runde auf ``laenge`` Meter (andere Netze tragen dort Weltkoordinaten mit zufälliger Steigung).
    None, wenn keine Fahrbahn dort diese Werte trägt."""
    bestes = None
    for n in netze:
        if n.uv_zusatz is None:
            continue
        P, u = np.asarray(n.positionen, float), np.asarray(n.uv_zusatz, float)
        d = P - punkt
        laengs = d[:, 0] * richtung[0] + d[:, 2] * richtung[1]
        quer = np.abs(d[:, 0] * richtung[1] - d[:, 2] * richtung[0])
        m = (np.abs(laengs) < umkreis) & (quer < 8.0) & (np.abs(d[:, 1]) < 3.0) & (np.abs(u[:, 3] - 0.5) < 0.6)
        if m.sum() < 6 or np.ptp(laengs[m]) < 5.0:
            continue
        l, z = laengs[m], u[m, 2]
        z = z[0] + np.mod(z - z[0] + 0.5, 1.0) - 0.5                     # über den Rundenanfang hinweg
        a, b = np.polyfit(l, z, 1)
        gut = np.abs(z - (a * l + b)) < 2e-3
        if gut.sum() >= 6 and np.ptp(l[gut]) > 5.0:
            a, b = np.polyfit(l[gut], z[gut], 1)
        ab = abs(a * laenge - 1.0)
        if gut.mean() > 0.6 and ab < 0.3 and (bestes is None or ab < bestes[0]):
            bestes = (ab, float(b % 1.0))
    return None if bestes is None else bestes[1]


def _querlage(linie: Linie, P, s):
    """(Station, Querabstand) je Vertex; wo die mitgelieferte Station nicht passt (Startboxen, Garagen), die nächste."""
    c, nl, _wl, _wr, _bl, _br, st = linie.an(s)
    dx, dz = P[:, 0] - c[:, 0], P[:, 2] - c[:, 2]
    laengs = np.abs(dx * st.t[:, 0] + dz * st.t[:, 1])
    s = np.mod(np.asarray(s, float), linie.L)
    falsch = np.flatnonzero(laengs > 0.6)
    if len(falsch):
        q = np.arange(int(linie.L)) * (linie.L / int(linie.L))
        cq = linie.an(q)[0]
        for a in range(0, len(falsch), 1024):
            i = falsch[a:a + 1024]
            d2 = ((P[i, None, 0] - cq[None, :, 0]) ** 2 + (P[i, None, 2] - cq[None, :, 2]) ** 2
                  + 4.0 * (P[i, None, 1] - cq[None, :, 1]) ** 2)
            s[i] = q[np.argmin(d2, axis=1)]
        c, nl, *_ = linie.an(s)
        dx, dz = P[:, 0] - c[:, 0], P[:, 2] - c[:, 2]
    return s, dx * nl[:, 0] + dz * nl[:, 1]


def einsetzen(archiv, *, netz_npz: str, definition: dict, stand: dict, vergleich, kollision=None, kollision_hinweise=None,
              raender=None, log=print) -> dict:
    """Ersetzt Gelände und Fahrphysik der geänderten Bereiche im Archiv. ``definition``: neue Strecke
    (``Vergleich.definition``, aus ihr stammt ``netz_npz``), ``stand``: importierte Strecke, ``raender``: ``original_rand.bestimmen``
    (sonst reicht das Neue überall bis zur Barriere). Rückgabe: Bericht mit ``gebiet``
    (Ausschnitt), ``alt`` (alte Strecke) und ``linie`` für die übrigen Schritte, ``boden`` (gebaute Fahrphysik)."""
    from ego import grafik as g, grafik_terrain as gt
    from ego.trn_erzeugen import kantenflags, trn_erzeugen
    from . import original, original_sicht, platzierung, spiel_geometrie as sg
    v = np.asarray(platzierung.VERSATZ, float)
    _dn, ml, qp = original._querschnitte(definition)
    _da, ml0, qp0 = original._querschnitte({**stand, "name": "x"})
    linie, linie_alt = Linie(ml, qp, v), Linie(ml0, qp0, v)
    netz = sg.netz_laden(netz_npz)
    P = platzierung.punkte(netz["vertices"])
    t = g.Terrain.aus_bytes(archiv.find(sg.TERRAIN).data())
    netze0 = gt.terrain_lesen(archiv, sg.TERRAIN)
    raster = gt.TerrainRaster.aus_terrain(archiv, sg.TERRAIN, offen=True)      # Zellen wie im Original: nach ihnen benennt das PVS
    physik, pv, pt, pc, pa, pf = _physik_lesen(archiv)
    ist_boden = ~np.isin(pc, BAUTEIL_CODES)
    boden = Boden(pv, pt[ist_boden])
    arten = material_arten(archiv, t)
    # --- neue Strecke
    netz["strecken_uv"] = sg._strecken_uv(netz, P)
    s, d = _querlage(linie, P, netz["strecken_uv"]["s"])
    kies = ["gravel" in m.lower() for m in t.materialien]
    sicht, sicht_klassen = _sichtboden(netze0, arten, kies, linie, linie_alt, vergleich)
    er = Ersetzer(linie=linie, linie_alt=linie_alt, vergleich=vergleich, boden=boden, schritt=float(ml.defn.param["geometrie"]["schritt_m"]),
                  codes=pc[ist_boden], raender=raender, sicht=sicht, sicht_klassen=sicht_klassen, log=log)
    er.ohne_angabe = "gras" if "gras" in arten else "auslauf"
    netz, P, s, d = er.band_begrenzen(netz, P, s, d)
    netz, P, s, d = er.innen_begrenzen(netz, P, s, d)
    if er.streifen_m():
        log("Neue Boxengasse: auf %.0f m bleibt der Rand der Strecke davor stehen (Randstein, Farbflächen)" % er.streifen_m())
    nimm, saum, dy = er.auswaehlen(s, d, netz["dreiecke"])
    k = {n: i for i, n in enumerate(netz["namen"])}
    saum &= np.isin(netz["oberflaeche"], [k[n] for n in SAUM_KLASSEN if n in k])
    nimm_alle = nimm
    nimm = nimm | saum
    P[:, 1] += dy
    er.ausschneiden()
    netz["oberflaeche"] = er.band_boden(netz, P, s, d, nimm)
    teil = dict(netz, dreiecke=netz["dreiecke"][nimm], oberflaeche=netz["oberflaeche"][nimm],
                unsichtbar=netz["unsichtbar"][nimm], ohne_grund=netz["ohne_grund"][nimm], asphalt_rot=None)
    materialien = sorted({m for m, _c in sg.KLASSEN.values()} | {sg.GRUND[0]})
    codes = sorted({c for _m, c in sg.KLASSEN.values()} | {sg.GRUND[1]})
    vorlagen = sg.vorlagen_lesen(archiv, materialien, codes)
    if sg.KUNSTRASEN_MATERIAL in vorlagen["farben"] and any(sg.KUNSTRASEN_MATERIAL in e for e in vorlagen["ersatz"]):
        vorlagen["farben"][sg.KUNSTRASEN_MATERIAL] = vorlagen["farben"][sg.KLASSEN["asphalt"][0]]
    vorlagen["_weltbild"] = karte = weltbild(netze0)
    # Gummispur: neue Fahrbahn bekommt den Rundenfortschritt des Stücks, das sie ersetzt (TrackInfo-Karte bleibt sonst gültig)
    # Andersherum befahren zählt die Karte weiter in der Richtung des Originals: Fortschritt rückwärts, links und rechts getauscht
    stuecke, anteil = [], np.mod(s, linie.L) / linie.L
    vz, gespiegelt = -1.0 if vergleich.gegenrichtung else 1.0, np.zeros(len(P), bool)
    for b, x in zip([b for b in er.liste if b.seite is None], vergleich.verlauf):
        c, _n, _wl, _wr, _bl, _br, st = linie.an([b.stationen[0], b.stationen[-1]])
        z0, z1 = (fortschritt_original(netze0, c[i], vz * np.asarray(st.t[i], float), linie_alt.L) for i in (0, 1))
        weg = np.mod(x["alt_bis"] - x["alt_von"], linie_alt.L) / linie_alt.L
        if z0 is None or z1 is None or abs(np.mod(vz * (z1 - z0) - weg + 0.5, 1.0) - 0.5) * linie_alt.L > 60.0:
            log("Gummispur: Rundenfortschritt der Originalfahrbahn bei %.0f m nicht erkannt, die Karte bleibt" % b.von)
            continue
        r = rel(s, b.von, linie.L)
        m = (r > -4.9) & (r < b.laenge + 4.9)
        anteil[m] = z0 + vz * r[m] / b.laenge * np.mod(vz * (z1 - z0), 1.0)
        gespiegelt[m] = vz < 0
        stuecke.append({"z0": z0, "z1": z1, "laenge": b.laenge, "bereich": b})
    netz["strecken_uv"]["fortschritt"] = anteil
    if gespiegelt.any():
        netz["strecken_uv"]["gespiegelt"] = gespiegelt
    netze, info = sg.render_netze(teil, P, t, vorlagen)
    fahrbahn = np.isin(teil["oberflaeche"], [k[x] for x in ("asphalt", "linie") if x in k])
    spuren = aufkleber_umlegen(netze0, [m.rsplit("/", 1)[-1].lower() for m in t.materialien], er, karte, P, teil["dreiecke"][fahrbahn], arten)
    # --- Original: Ausschnitt weg, alte Strecke zu Gras
    aus, weg_dreiecke, zu_gras = [], 0, []
    for n in netze0:
        A, plan = _attribute(n)
        q, tri, A, _h = er.gebiet.abziehen(n.positionen, n.dreiecke, A)
        art = arten[n.material]
        if er.alt:                                                       # alte Strecke: Festes wird Boden, Aufkleber entfallen
            gebiet = {"fest": er.alt, "aufkleber": er.spuren, "gras": er.alt_fremd}[art]
            (q, tri, A, _h), innen = gebiet.zerlegen(q, tri, A, innen=art != "aufkleber")
            if innen is not None and len(innen[1]):
                zu_gras.append((innen[0], innen[1]))
        weg_dreiecke += len(n.dreiecke) - len(tri)
        if len(tri) == len(n.dreiecke) and np.array_equal(tri, n.dreiecke):
            aus.append(n)
        elif len(tri):
            aus.append(_netz_bauen(n.material, q, tri, A, plan))
    # Fahrphysik: gleiche Schnitte; Bauteile (Mauern) der alten Strecke entfallen, ihr Boden wird Gras
    (q1, t1, _a, h1) = er.gebiet.abziehen(pv, pt)
    if er.alt:
        (q2, t2, _a2, h2), (q3, t3, _a3, h3) = er.alt.zerlegen(q1, t1)
        h2, h3 = h1[h2], h1[h3]
        grund_alt = ~np.isin(pc[h3], BAUTEIL_CODES)
        t3, h3 = t3[grund_alt], h3[grund_alt]
    else:
        q2, t2, h2, q3, t3, h3 = q1, t1, h1, q1, t1[:0], h1[:0]
    klasse_mat = {k: sg.KLASSEN[k][0] for k in ("kies", "auslauf")}
    klasse_mat["gras"], gras_code = sg.GRUND
    klasse_code = {"gras": gras_code, **{k: sg.KLASSEN[k][1] for k in ("kies", "auslauf")}}

    perioden = {"kies": sg.PERIODE_KIES, "gras": sg.PERIODE_GRAS}

    def flaechennetz(Q, T, klasse):
        mat = klasse_mat[klasse]
        ids, lokal = np.unique(T, return_inverse=True)
        welt, uv0 = sg._welt_uv(vorlagen, mat, Q[ids]), Q[ids][:, (0, 2)] / perioden.get(klasse, sg.PERIODE_FLAECHE)
        return gt.TerrainNetz(sg._mat_index(t, mat), Q[ids], lokal.reshape(-1, 3), uv0,
                              farben=np.tile(vorlagen["farben"][mat], (len(ids), 1)).astype(float), uv_welt=welt,
                              uv_zusatz=np.c_[uv0, welt], normale_w=np.zeros(len(ids)))
    klassen_neu, eigene = {}, []
    for Q, T, art in [(Q, T, er.bodenklassen(Q[T].mean(1))) for Q, T in zu_gras] + [x for x in er.streifen if len(x[1])]:
        for x in sorted(set(art)):
            eigene.append(flaechennetz(Q, T[art == x], x))
            klassen_neu[x] = klassen_neu.get(x, 0) + int((art == x).sum())
    aus += eigene
    eigene += spuren
    aus += spuren
    kontrolle = gt.terrain_erzeugen(archiv, sg.TERRAIN, aus + netze, raster=raster)
    sichtbar = original_sicht.gelaende_zeigen(archiv, original_sicht.felder(z[3] for z in t.knoten_zuordnung),
                                              original_sicht.felder_der_netze(raster, netze + eigene), log)
    weitere = _weitere_gelaende(archiv, er, sg.TERRAIN)
    # --- Fahrphysik schreiben
    teile_v, teile_t, teile_c, teile_a, teile_f, basis = [], [], [], [], [], 0

    def dazu(Q, T, code, attr=None, flags=None):
        nonlocal basis
        if not len(T):
            return
        ids, lokal = np.unique(T, return_inverse=True)
        teile_v.append(Q[ids])
        teile_t.append(lokal.reshape(-1, 3) + basis)
        teile_c.append(np.full(len(T), code, dtype=object) if isinstance(code, str) else np.asarray(code, dtype=object))
        teile_a.append(np.full(len(ids), vorlagen["trn_attribut"].get(code, 0xffffffff) if isinstance(code, str) else 0,
                               np.uint32) if attr is None else attr[ids])
        teile_f.append(np.full(len(T), 255, np.uint8) if flags is None else flags)
        basis += len(ids)

    # Rohattribut je Vertex; Schnittpunkte übernehmen den Wert der ersten Ecke ihres alten Dreiecks
    a2 = np.zeros(len(q2), np.uint32)
    a2[:len(pv)] = pa
    neu = t2 >= len(pv)
    a2[t2[neu]] = np.repeat(pa[pt[h2][:, 0]][:, None], 3, axis=1)[neu]
    ganz = np.all(t2 < len(pv), axis=1) & (h2 < len(pf))
    dazu(q2, t2, pc[h2], a2, np.where(ganz, np.asarray(pf, np.uint8)[h2], 255))
    art = er.bodenklassen(q3[t3].mean(1)) if len(t3) else np.zeros(0, object)
    for x in sorted(set(art)):
        dazu(q3, t3[art == x], klasse_code[x])
    tri, o = teil["dreiecke"], teil["oberflaeche"]
    N = np.cross(P[tri[:, 1]] - P[tri[:, 0]], P[tri[:, 2]] - P[tri[:, 0]])
    ny = N[:, 1] / np.maximum(np.linalg.norm(N, axis=1), 1e-12)
    zahlen = {}
    for klasse, (_m, code) in sg.KLASSEN.items():
        if klasse not in k or klasse in sg.NUR_SICHTBAR:
            continue
        sel = (o == k[klasse]) & ((np.abs(ny) <= 0.5) if klasse == "mauer" else True)
        dazu(P, tri[sel], code)
        zahlen[klasse] = int(sel.sum())
    for Q, T, art in er.streifen:
        for x in sorted(set(art)):
            dazu(Q, T[art == x], klasse_code[x])
    kb = None
    if kollision:
        kb = _kollision(archiv, kollision, kollision_hinweise, v, dazu)
    zv, zt = np.concatenate(teile_v), np.concatenate(teile_t)
    zc, za, zf = np.concatenate(teile_c), np.concatenate(teile_a), np.concatenate(teile_f)
    if np.any(zf == 255):
        zf = np.where(zf == 255, kantenflags(zv, zt), zf).astype(np.uint8)
    roh = trn_erzeugen(zv, zt, list(zc), vertex_attribute=za, flags=zf, max_dreiecke=512)
    physik.set_fragment_data(0, roh)
    bericht = {"bereiche": [{"von_m": round(b.von, 1), "laenge_m": round(b.laenge, 1), "seite": b.seite} for b in er.liste],
               "gelaende": {"netze_original": len(netze0), "netze": len(aus) + len(netze), "dreiecke": kontrolle["dreiecke"],
                            "original_entfallen": int(weg_dreiecke), "neu": int(nimm_alle.sum()), "saum": int(saum.sum()),
                            "anschluss": int(sum(len(x[1]) for x in er.streifen)), "alte_strecke": int(sum(len(T) for _q, T in zu_gras)),
                            "boden": klassen_neu, "offener_rand_m": er.offen_m(), "streifen_m": er.streifen_m(),
                            "aufkleber": {"netze": len(spuren), "dreiecke": int(sum(len(n.dreiecke) for n in spuren))},
                            "knoten": kontrolle["knoten"], "raster": list(raster.anzahl)},
               "physik": {"dreiecke_original": int(len(pt)), "dreiecke": int(len(zt)), "bytes": len(roh), "neu_je_klasse": zahlen},
               "sichtbarkeit": sichtbar, "weitere_gelaende": weitere, "klassen": sorted({x for x in info.get("_klassen", [])}),
               "hoehe_nahtstelle_m": er.naht_pruefen()}
    if kb is not None:
        bericht["physik"]["kollision"] = kb
    log("Gelände: %d Bereiche ersetzt, %d von %d Dreiecken des Originals entfallen, %d neue; Fahrphysik %d → %d Dreiecke" % (
        len(er.liste), weg_dreiecke, sum(len(n.dreiecke) for n in netze0), int(nimm_alle.sum()), len(pt), len(zt)))
    from .original_karten import bodenart
    return {"bericht": bericht, "ersetzer": er, "linie": linie, "linie_alt": linie_alt, "netz": teil, "positionen": P,
            "netze_alt": netze0, "netze_neu": aus + netze, "bodenart": bodenart(archiv, t), "weltbild": karte, "stuecke": stuecke,
            "boden": Boden(zv, zt[~np.isin(zc, BAUTEIL_CODES)])}


def _kollision(archiv, kollision, hinweise, versatz, dazu):
    """Kollisionsquader eigener Modelle (M5b) wie in ``spiel_geometrie.geometrie_einsetzen``."""
    from . import kollision as kol, umgebung as umg
    quader, ohne = kol.quader_berechnen(kollision, umg.sichtflaechen(archiv), tuple(versatz))
    kp, kt = kol.netz(quader)
    if len(kt):
        dazu(np.asarray(kp, float), np.asarray(kt, np.int64), kol.CODE)
    return kol.bericht(quader, ohne, hinweise or [])


def _weitere_gelaende(archiv, er: Ersetzer, haupt: str) -> list:
    """Aufkleber- und Umlandgelände des Originals ebenfalls ausschneiden (nur, was die Bereiche berührt)."""
    from ego import grafik_terrain as gt
    aus = []
    for kennung in [r.identifier for r in archiv.resources if r.resource_type == "TerrainRes" and "context=render" in r.identifier
                    and r.identifier != haupt]:
        netze, neu, weg = gt.terrain_lesen(archiv, kennung), [], 0
        for n in netze:
            A, plan = _attribute(n)
            q, tri, A, _h = er.gebiet.abziehen(n.positionen, n.dreiecke, A)
            if er.alt and "outer" not in kennung and "mid" not in kennung:
                q, tri, A, _h = er.alt.abziehen(q, tri, A)
            if len(tri) == len(n.dreiecke) and np.array_equal(tri, n.dreiecke):
                neu.append(n)
                continue
            weg += 1
            if len(tri):
                neu.append(_netz_bauen(n.material, q, tri, A, plan))
        if not weg:
            continue
        if neu:
            gt.terrain_erzeugen(archiv, kennung, neu, raster=gt.TerrainRaster.aus_terrain(archiv, kennung))
        aus.append({"gelaende": kennung.rsplit("/", 1)[-1], "netze_geschnitten": weg})
    return aus
