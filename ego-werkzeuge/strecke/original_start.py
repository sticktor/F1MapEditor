"""Startplätze, Startampel, Bemalung, Schilder und Boxenplätze des Originals an eine umgestellte Rennlogik anpassen (27.12.2026,
docs/original_1zu1.md, ``original_umbau``). Alles andere an der Strecke bleibt stehen.

* **Startaufstellung:** Jeder Platz behält seinen Abstand zur Startlinie und seinen Querversatz und steht auf dem Boden des Originals.
  Die aufgemalten Startfelder (eigene Dreiecksinseln in den Aufklebern des Geländes) gehen mit ihrem Platz, die Startlinie mit der Pole.
* **Startampel und Startbrücke** wandern mit der Startlinie. Andersherum befahren bleibt die Brücke stehen, die Ampel dreht sich um, und
  die Aufstellung rückt so weit zurück, dass die Brücke vor der Pole steht (Zandvoort im Spiel: 13 m).
* **Boxen andersherum:** Box n steht, wo Box 13 − n stand. Garagen und Wände bleiben, die Teams tauschen die Plätze (wie im Spiel).
* **Schilder** (DRS, Straight Mode, Tempolimit der Box) stehen wieder am Anfang ihrer Zone, Postenlichter bekommen die gespiegelte
  Ausführung, Entfernungstafeln kommen aus dem Generator.
"""
from __future__ import annotations

import re
import uuid
from collections import Counter
from typing import Dict, List, Optional, Tuple

import numpy as np

from ego import grafik_terrain, pkg

from . import spiel_welt
from .original_logik import Ring

#: So weit (m) steht die Startampel mindestens vor der Pole
AMPEL_VOR_POLE_M = 13.3
#: Schilder im Umkreis (m) um den Beginn ihrer Zone gehören zu ihr
SCHILD_UMKREIS_M = 60.0
SCHILD_EBENEN = re.compile(r"(^|_)(drs|xmode|x_mode)$|^zone_signs_")
SCHILD_ZONEN = ("drs_det", "drs_act", "x_mode", "ers_over_det", "ers_over_act")
#: Losails ``lights_start_main_…`` stehen woanders und gehören nicht dazu
AMPEL = re.compile(r"^core_lights_(start|repeater)_", re.IGNORECASE)
#: Was die Startampel trägt, heißt überall anders; es steht höchstens so weit (m) längs neben ihr
TRAEGER_NAMEN, TRAEGER_LAENGS_M = re.compile(r"start_?lights?|start_?finish|gantry", re.IGNORECASE), 5.0
#: Startfelder als Gegenstände (Monza, Austin), sonst sind sie aufgemalt
FELD = re.compile(r"^core_grid_box", re.IGNORECASE)
#: Aufkleber, die nie zur Startaufstellung gehören: Spuren, Schmutz, Fugen, Übergänge
KEINE_FARBE = re.compile(r"skid|detritus|debris|pour|bridge|crack|drain|manhole|rumble|kerb|dirt|blend|groov|tar|patch|water|leaf|astro|grass|reflector|r(?:oa|ao)d_?mark", re.I)
#: Teil einer Feldmarkierung: größte Ausdehnung, Abstand seiner Mitte vom Platz quer und längs (m)
FELD_GROESSE_M, FELD_QUER_M, FELD_LAENGS_M = 8.0, 3.7, 5.0
#: Feldstriche laufen längs oder quer zum Platz (Grad); Schraffuren am Fahrbahnrand laufen schräg
FELD_SCHRAEG_GRAD = 10.0
Y180 = np.diag([-1.0, 1.0, -1.0])


class Bahn:
    """Hauptlinie einer Rennlogik in Fahrtrichtung: Ort ↔ Meter, weich zwischen den Knoten."""

    def __init__(self, knoten, geschlossen: bool = True):
        self.p = np.asarray(knoten, float)
        self.zu = geschlossen
        self.ring = Ring(self.p) if geschlossen else None
        self.cum = self.ring.cum if geschlossen else np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(self.p, axis=0), axis=1))]
        self.L = float(self.cum[-1])

    def punkt(self, s) -> np.ndarray:
        """Catmull-Rom durch die Knoten."""
        s = np.atleast_1d(np.asarray(s, float))
        n = len(self.p)
        s = np.mod(s, self.L) if self.zu else np.clip(s, 0.0, self.L)
        j = np.clip(np.searchsorted(self.cum, s, "right") - 1, 0, len(self.cum) - 2)
        t = ((s - self.cum[j]) / np.maximum(self.cum[j + 1] - self.cum[j], 1e-9))[:, None]
        nr = (lambda i: i % n) if self.zu else (lambda i: np.clip(i, 0, n - 1))
        a, b, c, d = (self.p[nr(j + k)] for k in (-1, 0, 1, 2))
        return 0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3)

    def meter(self, x) -> float:
        """Meter der nächsten Stelle (Höhe zählt mit)."""
        x = np.asarray(x, float)
        if self.zu:
            s = float(self.ring.fortschritt([x])[0][0]) * self.L
        else:
            s = float(self.cum[int(np.argmin(np.linalg.norm(self.p - x, axis=1)))])
        for weite in (4.0, 1.0, 0.25):
            q = s + np.linspace(-weite, weite, 17)
            s = float(q[np.argmin(np.linalg.norm(self.punkt(q) - x, axis=1))])
        return s % self.L if self.zu else min(max(s, 0.0), self.L)

    def rahmen(self, s: float) -> Tuple[np.ndarray, np.ndarray]:
        """(Ort, Achsen als Zeilen: links, oben, vorwärts), waagerecht."""
        a, b = self.punkt([s - 1.5, s + 1.5])
        v = b - a
        v[1] = 0.0
        v /= max(float(np.linalg.norm(v)), 1e-9)
        return self.punkt([s])[0], np.array([[v[2], 0.0, -v[0]], [0.0, 1.0, 0.0], v])

    def weg(self, von: float, bis: float) -> float:
        """Meter von einer Stelle zur anderen, höchstens eine halbe Runde, mit Vorzeichen."""
        return (bis - von + self.L / 2) % self.L - self.L / 2 if self.zu else bis - von


def _m4(R, p) -> np.ndarray:
    m = np.eye(4)
    m[:3, :3], m[3, :3] = R, p
    return m


#: Tafeln und Ampeln neben der Strecke stehen mindestens so weit (m) außerhalb der Track Limits
NEBEN_DER_STRECKE_M = 1.2


def raender(n: dict, bahn: Bahn):
    """Funktion Station → (rechts, links) der Track Limits als Querlage im Rahmen von ``bahn``, aus den KI-Toren der Strecke."""
    from .original_umbau import _ist_box
    tore = [g for g in n["AISplineData"]["gates"] if not _ist_box(g)]
    P = np.array([g["position"] for g in tore], float)
    t = (np.roll(P, -1, axis=0) - np.roll(P, 1, axis=0))[:, (0, 2)]
    t /= np.maximum(np.linalg.norm(t, axis=1), 1e-9)[:, None]
    weite = {k: np.array([next(float(w["length"]) for w in g["waypoints"] if w["type"] == k) for g in tore]) for k in ("left_track_limit", "right_track_limit")}
    s, lage = np.array([bahn.meter(p) for p in P]), []
    for k in weite:                                          # Längen zählen nach rechts, links ist negativ
        q = P.copy()
        q[:, 0] -= weite[k] * t[:, 1]
        q[:, 2] += weite[k] * t[:, 0]
        lage.append([float((x - bahn.rahmen(a)[0]) @ bahn.rahmen(a)[1][0]) for x, a in zip(q, s)])
    lage, o = np.sort(np.array(lage), axis=0), np.argsort(s)
    return lambda x: tuple(float(np.interp(x % bahn.L, s[o], z[o], period=bahn.L)) for z in lage)


class Versetzer:
    """Dinge von einer Stelle der alten Strecke an eine der neuen bringen, gesehen aus Fahrtrichtung unverändert."""

    def __init__(self, alt: Bahn, neu: Bahn, boden, waende=None):
        """``waende``: ``original_rand.Waende`` für Dinge an der Barriere (Abstand zur Wand statt zur Mitte)."""
        self.alt, self.neu, self.boden, self.waende = alt, neu, boden, waende
        self.raender = None                                  # ``raender`` der neuen Strecke: Dinge mit ``an_wand`` nie auf der Fahrbahn
        self.meiden = None                                   # Fahrspur (n, 3), der sie fernbleiben (Boxengasse); sonst wechseln sie die Straßenseite

    def _hoehe(self, p) -> float:
        h = float(self.boden.hoehe(np.array([[p[0], p[2]]]), np.array([p[1]]), 6.0)[0])
        return h if np.isfinite(h) else np.nan

    def _auf_spur(self, p) -> bool:
        if self.meiden is None:
            return False
        a, d = self.meiden[:-1][:, (0, 2)], np.diff(self.meiden[:, (0, 2)], axis=0)
        t = np.clip(np.einsum("ij,ij->i", p[[0, 2]] - a, d) / np.maximum((d ** 2).sum(1), 1e-9), 0.0, 1.0)
        return float(np.linalg.norm(a + t[:, None] * d - p[[0, 2]], axis=1).min()) < STAND_NEBEN_SPUR_M

    def _wand(self, p, richtung) -> float:
        if self.waende is None:
            return np.inf
        return float(self.waende.abstand(np.array([[p[0], p[2]]]), np.array([[richtung[0], richtung[2]]]), np.array([p[1]]))[0])

    def versetzen(self, M, s_alt: float, s_neu: float, spiegeln: bool = False, an_wand: bool = False) -> np.ndarray:
        """``M`` (4 × 4, Zeilen) mit seinem Weg zu ``s_alt`` an ``s_neu``; ``spiegeln``: Querversatz auf die andere Seite, Blick bleibt."""
        M = np.asarray(M, float).reshape(4, 4)
        s = self.alt.meter(M[3, :3])
        p0, R0 = self.alt.rahmen(s)
        p1, R1 = self.neu.rahmen(s_neu + self.alt.weg(s_alt, s))
        lokal = (M[3, :3] - p0) @ R0.T
        quer = -lokal[0] if spiegeln else lokal[0]
        if an_wand and abs(quer) > 4.0:
            seite = np.sign(quer)
            w0 = self._wand(p0 + [0, 0.6, 0], np.sign(lokal[0]) * R0[0])
            w1 = self._wand(p1 + [0, 0.6, 0], seite * R1[0])
            if np.isfinite(w0) and np.isfinite(w1) and abs(w0 - abs(lokal[0])) < 6.0:
                quer = seite * max(w1 + abs(lokal[0]) - w0, 4.0)
            if self.raender is not None:
                lo, hi = self.raender(s_neu + self.alt.weg(s_alt, s))
                quer = max(quer, hi + NEBEN_DER_STRECKE_M) if seite > 0 else min(quer, lo - NEBEN_DER_STRECKE_M)
                drueben = lo - NEBEN_DER_STRECKE_M if seite > 0 else hi + NEBEN_DER_STRECKE_M
                if self._auf_spur(p1 + quer * R1[0]) and not self._auf_spur(p1 + drueben * R1[0]):
                    quer = drueben
        q = p1 + quer * R1[0] + lokal[2] * R1[2]
        h0, h1 = self._hoehe(M[3, :3]), self._hoehe([q[0], p1[1] + lokal[1], q[2]])
        q[1] = h1 + M[3, 1] - h0 if np.isfinite(h0) and np.isfinite(h1) else p1[1] + lokal[1]
        aus = _m4(M[:3, :3] @ R0.T @ R1, q)
        aus[:, 3] = M[:, 3]
        return aus

    def platz(self, M, s_alt: float, s_neu: float, spiegeln: bool = False, halb: Optional[float] = None) -> np.ndarray:
        """Fahrzeugplatz: wie ``versetzen``, in Fahrtrichtung ausgerichtet und an die Fahrbahn gelegt; ``halb``: halbe Fahrbahnbreite."""
        M = np.asarray(M, float).reshape(4, 4)
        s = self.alt.meter(M[3, :3])
        p0, R0 = self.alt.rahmen(s)
        s1 = s_neu + self.alt.weg(s_alt, s)
        p1, R1 = self.neu.rahmen(s1)
        quer = float((M[3, :3] - p0) @ R0[0]) * (-1.0 if spiegeln else 1.0)
        if halb is not None:
            quer = float(np.clip(quer, -max(halb - 1.3, 1.0), max(halb - 1.3, 1.0)))
        winkel = np.arctan2(float(M[2, :3] @ R0[0]), float(M[2, :3] @ R0[2])) * (-1.0 if spiegeln else 1.0)
        vor = np.cos(winkel) * R1[2] + np.sin(winkel) * R1[0]
        links = np.array([vor[2], 0.0, -vor[0]])
        q = p1 + quer * R1[0]
        ecken = np.array([q + 1.5 * vor, q - 1.5 * vor, q + 0.8 * links, q - 0.8 * links, q])
        h = self.boden.hoehe(ecken[:, (0, 2)], ecken[:, 1], 6.0)
        h0 = self._hoehe(M[3, :3])
        if np.isfinite(h).all():
            z = 3.0 * vor + [0.0, h[0] - h[1], 0.0]
            x = 1.6 * links + [0.0, h[2] - h[3], 0.0]
            z, x = z / np.linalg.norm(z), x / np.linalg.norm(x)
            y = np.cross(z, x)
            y /= np.linalg.norm(y)
            x = np.cross(y, z)
            q[1] = h[4] + (M[3, 1] - h0 if np.isfinite(h0) else 0.0)
        else:
            x, y, z = links, np.array([0.0, 1.0, 0.0]), vor
            q[1] = p1[1] + float((M[3, :3] - p0)[1])
        return _m4(np.array([x, y, z]), q)


# ---------------------------------------------------------------------------------------------- Plätze
def plaetze_lesen(zustand) -> Dict[Tuple[str, int], Tuple[str, str, np.ndarray]]:
    """(Art, Nummer) → (Ebene, Name, Matrix) aller Fahrzeugplätze des Originals."""
    aus = {}
    for kurz, d in zustand.plaetze.items():
        for name, (m, _uid, _tpl) in d.items():
            art, nr = spiel_welt._nummer(name)
            if m is not None:
                aus[(art or "safety_car", nr if art else 0)] = (kurz, name, np.asarray(m, float).reshape(4, 4))
    return aus


def boxen_umkehren(plaetze) -> Dict[Tuple[str, int], np.ndarray]:
    """Boxen-, Garagen- und Safety-Car-Plätze für die andere Fahrtrichtung: Nummern gespiegelt, Autos um 180° gedreht."""
    boxen = sorted(n for a, n in plaetze if a == "pitbox")
    n = boxen[-1] if boxen else 0
    if boxen != list(range(1, n + 1)):
        raise ValueError("pit boxes are not numbered 1 to %d" % n)
    M = {k: v[2] for k, v in plaetze.items()}
    aus = {}
    for (art, i), m in M.items():
        if art == "pitbox":
            q = M[("pitbox", n + 1 - i)]
            aus[(art, i)] = _m4(Y180 @ q[:3, :3], q[3, :3])
        elif art == "f1garage" and (art, n + 1 - i) in M:
            aus[(art, i)] = M[(art, n + 1 - i)].copy()
        elif art == "pitgarage" and (art, 2 * n + 1 - i) in M:
            aus[(art, i)] = M[(art, 2 * n + 1 - i)].copy()
        elif art == "safety_car":                            # wie bisher hinter der letzten Box, auf derselben Seite der Gasse
            a, b = M[("pitbox", n)], M[("pitbox", 1)]
            lokal = (m[3, :3] - a[3, :3]) @ a[:3, :3].T
            R = Y180 @ b[:3, :3]
            S = np.diag([-1.0, 1.0, 1.0])
            aus[(art, i)] = _m4(S @ (m[:3, :3] @ a[:3, :3].T) @ S @ R, b[3, :3] + (lokal * [-1.0, 1.0, 1.0]) @ R)
    return aus


def garagen_tauschen(archiv, zustand, plaetze) -> Dict[str, int]:
    """Garagenebenen: Was zu Box k gehört, kommt ohne Drehung an Box n + 1 − k (Teamfarben, Tafeln, Kommandostände)."""
    boxen = {i: v[2] for (a, i), v in plaetze.items() if a == "pitbox"}
    n = max(boxen)
    nr = sorted(boxen)
    orte = np.array([boxen[k][3, :3] for k in nr])
    res, aus = spiel_welt.layer_ressourcen(archiv, zustand.code), {}
    for kurz in spiel_welt.garagen_ebenen(archiv, zustand.code):
        p = pkg.lesen(res[kurz].fragments[0].read())
        zahl = 0
        for i in p.instanzen():
            if i.matrix is None:
                continue
            M = np.asarray(i.matrix, float).reshape(4, 4)
            d = np.linalg.norm(orte[:, (0, 2)] - M[3, (0, 2)], axis=1)
            k = nr[int(np.argmin(d))]
            if d.min() > 40.0 or n + 1 - k == k:
                continue
            a, b = boxen[k], boxen[n + 1 - k]
            neu = M.copy()
            neu[:3, :3] = M[:3, :3] @ a[:3, :3].T @ b[:3, :3]
            neu[3, :3] = b[3, :3] + (M[3, :3] - a[3, :3]) @ a[:3, :3].T @ b[:3, :3]
            pkg.instanz_matrix_setzen(p, i, [float(v) for v in neu.ravel()])
            zahl += 1
        if zahl:
            p.pruefen()
            res[kurz].set_fragment_data(0, pkg.schreiben(p))
            aus[kurz] = zahl
    return aus


# ---------------------------------------------------------------------------------------------- Gegenstände am Start
def _kurz(inst) -> str:
    return str(inst.name).split("$")[-1]


def startteile(archiv, zustand, pole, umkreis: float = 160.0) -> List[tuple]:
    """(Ebene, Kennung, Name, Matrix, Art) von Startampel, Wiederholern, Startbrücke und Startfeldern am Start des Originals. ``pole``: ihre
    Lagematrix."""
    pole = np.asarray(pole, float).reshape(4, 4)
    laengs = lambda M: float((M[3, :3] - pole[3, :3]) @ pole[2, :3])                                # noqa: E731
    profil = getattr(zustand, "profil", None)
    bruecke = re.compile(getattr(profil, "startbruecke", "") or r"$^", re.IGNORECASE)
    aus, vielleicht = [], []
    for kurz, r in spiel_welt.layer_ressourcen(archiv, zustand.code).items():
        if not (kurz.startswith("objects_sponsors") or kurz == "dressing"):
            continue
        for i in pkg.lesen(r.fragments[0].read()).instanzen():
            name = _kurz(i)
            if i.matrix is None:
                continue
            art = AMPEL.match(name)
            art = art.group(1).lower() if art else "bruecke" if bruecke.match(name) else "feld" if FELD.match(name) else None
            M = np.asarray(i.matrix, float).reshape(4, 4)
            if np.linalg.norm(M[3, (0, 2)] - pole[3, (0, 2)]) > max(umkreis, 260.0 if art == "feld" else 0.0):
                continue
            if art:
                aus.append((kurz, i.uniqueid, name, M, art))
            elif TRAEGER_NAMEN.search(name):
                vielleicht.append((kurz, i.uniqueid, name, M, "bruecke"))
    ampeln = [laengs(x[3]) for x in aus if x[4] == "start"]
    return aus + [x for x in vielleicht if any(abs(laengs(x[3]) - a) <= TRAEGER_LAENGS_M for a in ampeln)]


def mit_platz(M, felder) -> np.ndarray:
    """Gegenstand mit dem nächsten Startplatz versetzen; ``felder``: (alte, neue) Matrix je Platz."""
    M = np.asarray(M, float).reshape(4, 4)
    alt, neu = min(felder, key=lambda x: np.linalg.norm(x[0][3, (0, 2)] - M[3, (0, 2)]))
    D = alt[:3, :3].T @ neu[:3, :3]
    aus = _m4(M[:3, :3] @ D, neu[3, :3] + (M[3, :3] - alt[3, :3]) @ D)
    aus[:, 3] = M[:, 3]
    return aus


def matrizen_setzen(archiv, zustand, neu: Dict[str, Dict[str, np.ndarray]]) -> int:
    """Lagematrizen je Ebene und Kennung setzen."""
    res, zahl = spiel_welt.layer_ressourcen(archiv, zustand.code), 0
    for kurz, je_uid in neu.items():
        p = pkg.lesen(res[kurz].fragments[0].read())
        for i in p.instanzen():
            if i.uniqueid in je_uid:
                pkg.instanz_matrix_setzen(p, i, [float(v) for v in np.asarray(je_uid[i.uniqueid]).ravel()])
                zahl += 1
        p.pruefen()
        res[kurz].set_fragment_data(0, pkg.schreiben(p))
    return zahl


def entfernen(archiv, zustand, je_ebene: Dict[str, set]) -> int:
    """Instanzen entfernen, außer der Ereignisgraph verweist auf sie."""
    res, zahl = spiel_welt.layer_ressourcen(archiv, zustand.code), 0
    for kurz, uids in je_ebene.items():
        uids = uids - zustand.evgt_uids
        if not uids or kurz not in res:
            continue
        p = pkg.lesen(res[kurz].fragments[0].read())
        zahl += spiel_welt.instanzen_filtern(p, lambda i: i.uniqueid not in uids) or 0
        p.pruefen()
        res[kurz].set_fragment_data(0, pkg.schreiben(p))
    return zahl


# ---------------------------------------------------------------------------------------------- Schilder an Zonen
def _zonen(n: dict) -> Dict[Tuple[str, str], Tuple[float, float]]:
    h = next(s for s in n["TrackSpace"]["splines"] if s["closed"])
    return {(z["Type"], z["Name"]): (float(z["Start"]) * h["laenge_m"], float(z["End"]) * h["laenge_m"])
            for z in n["TM"]["markup"] if z["SplineName"] == h["name"] and z["Type"] in SCHILD_ZONEN}


def zonenschilder(archiv, zustand, n0: dict, n1: dict, ver: Versetzer, umgekehrt: bool) -> Dict[str, int]:
    """Tafeln und Schriftzüge am Beginn von DRS-, Straight-Mode- und ERS-Zonen: mit ihrer Zone an deren neuen Beginn. Zonen werden je Art in
    der Reihenfolge zugeordnet, in der man sie im Original durchfährt; ohne Gegenstück entfallen ihre Schilder."""
    z0, z1 = _zonen(n0), _zonen(n1)
    paare = []
    for typ in SCHILD_ZONEN:
        a = sorted((v[0], v[1], k[1]) for k, v in z0.items() if k[0] == typ)
        b = {k[1]: v for k, v in z1.items() if k[0] == typ}
        for s, e, name in a:
            if umgekehrt:                                    # die Zone derselben Geraden: gleiche Mitte
                mitte = ver.alt.punkt([s + ((e - s) % ver.alt.L) / 2])[0]
                m = ver.neu.meter(mitte)
                passt = [v for v in b.values() if (m - v[0]) % ver.neu.L <= (v[1] - v[0]) % ver.neu.L + 150.0] if typ != "drs_det" else [
                    v for v in b.values() if abs(ver.neu.weg(m, v[0])) < 500.0]
                paare.append((s, min(passt, key=lambda v: abs(ver.neu.weg(m, v[0])))[0] if passt else None))
            else:
                paare.append((s, b[name][0] if name in b else None))
    zahl = Counter()
    res = spiel_welt.layer_ressourcen(archiv, zustand.code)
    setzen, weg = {}, {}
    for kurz, r in res.items():
        if not SCHILD_EBENEN.search(kurz):
            continue
        for i in pkg.lesen(r.fragments[0].read()).instanzen():
            if i.matrix is None:
                continue                                     # Streifen quer über die Bahn in Weltlage: im Spiel unsichtbar geschaltet
            M = np.asarray(i.matrix, float).reshape(4, 4)
            s = ver.alt.meter(M[3, :3])
            nah = [(abs(ver.alt.weg(a, s)), a, b) for a, b in paare if abs(ver.alt.weg(a, s)) <= SCHILD_UMKREIS_M]
            a, b = min(nah, key=lambda x: (x[0], x[2] is None))[1:] if nah else (None, None)
            if b is None:
                if nah or umgekehrt:
                    weg.setdefault(kurz, set()).add(i.uniqueid)
                    zahl["entfernt"] += 1
                continue
            if not umgekehrt and abs(ver.neu.weg(ver.neu.meter(ver.alt.punkt([a])[0]), b)) < 1.0:
                continue                                     # Zone unverändert
            setzen.setdefault(kurz, {})[i.uniqueid] = ver.versetzen(M, a, b, an_wand=i._wert("template") != "Decal")
            zahl["versetzt"] += 1
    matrizen_setzen(archiv, zustand, setzen)
    entfernen(archiv, zustand, weg)
    return dict(zahl)


#: Kommandostände stehen mindestens so weit (m) neben der Fahrspur der Boxengasse (Spielstrecken: 2,7 bis 2,9)
STAND_NEBEN_SPUR_M = 2.5


def stand_neben_spur(M, weg, boxen, abstand: float = STAND_NEBEN_SPUR_M) -> Optional[np.ndarray]:
    """Lagematrix eines Kommandostands, der auf oder zu dicht an der Fahrspur ``weg`` (n, 3) steht, auf die den ``boxen`` abgewandte Seite
    gerückt; ``None``, wenn er schon richtig steht."""
    M, weg, boxen = np.asarray(M, float).reshape(4, 4), np.asarray(weg, float), np.asarray(boxen, float)
    p, xz = M[3, :3], [0, 2]
    a, d = weg[:-1][:, xz], np.diff(weg[:, xz], axis=0)
    t = np.clip(np.einsum("ij,ij->i", p[xz] - a, d) / np.maximum((d ** 2).sum(1), 1e-9), 0.0, 1.0)
    q = a + t[:, None] * d
    i = int(np.argmin(np.linalg.norm(q - p[xz], axis=1)))
    n = np.array([-d[i][1], d[i][0]]) / max(float(np.linalg.norm(d[i])), 1e-9)
    box = boxen[int(np.argmin(np.linalg.norm(boxen[:, xz] - p[xz], axis=1)))]
    if (box[xz] - q[i]) @ n > 0:
        n = -n
    fehlt = abstand - float((p[xz] - q[i]) @ n)
    if fehlt <= 0.0 or fehlt > 15.0:
        return None
    aus = M.copy()
    aus[3, xz] += fehlt * n
    return aus


def staende_freihalten(archiv, zustand, weg, boxen) -> int:
    """Kommandostände neben die Fahrspur rücken, wo die neue Gasse an den letzten Boxen schon in eine Kurve biegt (Silverstone, 28.12.2026)."""
    setzen, res = {}, spiel_welt.layer_ressourcen(archiv, zustand.code)
    for kurz in spiel_welt.garagen_ebenen(archiv, zustand.code):
        for i in pkg.lesen(res[kurz].fragments[0].read()).instanzen():
            if i.matrix is not None and spiel_welt.KOMMANDOSTAND in (i.modell or ""):
                M = stand_neben_spur(i.matrix, weg, boxen)
                if M is not None:
                    setzen.setdefault(kurz, {})[i.uniqueid] = M
    return matrizen_setzen(archiv, zustand, setzen)


def boxenlimit_tafeln(archiv, zustand, teil_alt: dict, teil_neu: dict, boden, umgekehrt: bool) -> int:
    """Tafel am Beginn des Tempolimits der Boxengasse an den neuen Beginn."""
    from .original_umbau import _anker
    alt, neu = Bahn(teil_alt["linie"], False), Bahn(teil_neu["linie"], False)
    a, b = _anker(teil_alt["zonen"])[2] * alt.L, _anker(teil_neu["zonen"])[2] * neu.L
    ver, setzen = Versetzer(alt, neu, boden), {}
    for kurz, r in spiel_welt.layer_ressourcen(archiv, zustand.code).items():
        if "pit_limits" not in kurz:
            continue
        for i in pkg.lesen(r.fragments[0].read()).instanzen():
            if i.matrix is not None:
                setzen.setdefault(kurz, {})[i.uniqueid] = ver.versetzen(i.matrix, a, b, spiegeln=umgekehrt)
    return matrizen_setzen(archiv, zustand, setzen)


def postenlichter_umdrehen(archiv, zustand) -> int:
    """Lichter der Streckenposten zeigen zur neuen Fahrtrichtung: am selben Ort die gespiegelte Ausführung (…_a ↔ …_b), um 180° gedreht."""
    zahl = 0
    for kurz, r in spiel_welt.layer_ressourcen(archiv, zustand.code).items():
        if not kurz.startswith("objects_sponsors"):
            continue
        p = pkg.lesen(r.fragments[0].read())
        lichter = [(i, m.group(1)) for i in p.instanzen() for m in [re.search(r"lights_marshal_([ab])\.idf", i.modell or "")] if m and i.matrix is not None]
        vorlage = {art: i.index for i, art in reversed(lichter)}
        weg = set()
        for i, art in lichter:
            M = np.asarray(i.matrix, float).reshape(4, 4)
            neu = M.copy()
            neu[:3, :3] = Y180 @ M[:3, :3]
            andere = {"a": "b", "b": "a"}[art]
            if andere not in vorlage or i.uniqueid in zustand.evgt_uids:
                pkg.instanz_matrix_setzen(p, i, [float(v) for v in neu.ravel()])
                continue
            name = "%s$mapeditor_marshal_%s_%03d" % (kurz, andere, zahl)
            x = pkg.instanz_hinzufuegen(p, vorlage[andere], neu[3, :3].tolist(), name, uuid.uuid5(uuid.NAMESPACE_URL, "ego-strecke:marshal:" + name).bytes)
            pkg.instanz_matrix_setzen(p, x, [float(v) for v in neu.ravel()])
            weg.add(i.uniqueid)
            zahl += 1
        if lichter:
            spiel_welt.instanzen_filtern(p, lambda i, weg=weg: i.uniqueid not in weg)
            p.pruefen()
            r.set_fragment_data(0, pkg.schreiben(p))
    return zahl


# ---------------------------------------------------------------------------------------------- Bemalung
def _inseln(P, T) -> np.ndarray:
    """Nummer der zusammenhängenden Insel je Dreieck; Ecken am selben Ort (1 mm) zählen als verbunden."""
    _u, ecke = np.unique(np.round(np.asarray(P, float) * 1000.0).astype(np.int64), axis=0, return_inverse=True)
    t = ecke.ravel()[np.asarray(T, np.int64)]
    marke = np.arange(int(t.max()) + 1 if len(t) else 0)
    while len(t):
        klein = marke[t].min(axis=1)
        neu = marke.copy()
        np.minimum.at(neu, t.ravel(), np.repeat(klein, 3))
        neu = neu[neu]
        if np.array_equal(neu, marke):
            break
        marke = neu
    return marke[t[:, 0]] if len(t) else np.zeros(0, int)


def _schraeg(L, T) -> float:
    """Winkel (Grad) der längsten Dreiecksseiten zur nächsten Achse des Platzes, nach Länge gewichtet."""
    k = np.concatenate([L[T[:, (i + 1) % 3]] - L[T[:, i]] for i in range(3)])[:, (0, 2)]
    w = np.linalg.norm(k, axis=1)
    lang = w >= 0.6 * w.max()
    a = np.degrees(np.arctan2(np.abs(k[lang, 0]), np.abs(k[lang, 1])))
    return float(np.average(np.minimum(a, 90.0 - a), weights=w[lang]))


def startfelder_versetzen(archiv, kennungen, felder: List[Tuple[np.ndarray, np.ndarray]],
                          linien: List[Tuple[np.ndarray, np.ndarray, float, float]], boden, halb: float,
                          spiegeln: bool = False) -> dict:
    """Aufgemalte Startfelder und Querlinien mit ihren Plätzen versetzen. ``felder``: (alte, neue) Matrix je Startplatz, ``linien``: (alte, neue
    Matrix der Fahrbahnmitte, von, bis) für Striche quer über die Bahn, deren Mitte so viele Meter davor liegt (Startlinie vor der Pole,
    Ziellinie), ``halb``: halbe Fahrbahnbreite. ``spiegeln``: andere Fahrtrichtung; was am Feld zur Fahrbahnmitte zeigte, zeigt weiter dorthin
    (sonst ragten Suzukas gelbe Striche über den Rand)."""
    S = np.diag([-1.0 if spiegeln else 1.0, 1.0, 1.0])
    from . import original_gelaende as og
    from ego import grafik
    alt = np.array([a for a, _n in felder])
    orte = np.array([a[3, :3] for a, _n in felder] + [x[0][3, :3] for x in linien])
    bericht = {"inseln": 0, "dreiecke": 0, "linien": 0, "materialien": {}}
    for kennung in kennungen:
        r = archiv.find(kennung)
        if r is None:
            continue
        t = grafik.Terrain.aus_bytes(r.data())
        arten = og.material_arten(archiv, t)
        netze, neu_netze, geaendert = grafik_terrain.terrain_lesen(archiv, kennung), [], False
        karte = None
        for n in netze:
            name = t.materialien[n.material].rsplit("/", 1)[-1].lower()
            if arten[n.material] != "aufkleber" or KEINE_FARBE.search(name) or not len(n.dreiecke):
                neu_netze.append(n)
                continue
            P, T = np.asarray(n.positionen, float), np.asarray(n.dreiecke, np.int64)
            c = P[T].mean(axis=1)
            nah = np.zeros(len(T), bool)
            for a in orte:
                nah |= np.hypot(c[:, 0] - a[0], c[:, 2] - a[2]) < 60.0
            if not nah.any():
                neu_netze.append(n)
                continue
            kand = np.flatnonzero(nah)
            insel = _inseln(P, T[kand])
            ziel = {}                                        # Insel → (alt, neu)
            for k in np.unique(insel):
                q = P[np.unique(T[kand[insel == k]])]
                m = (q.min(0) + q.max(0)) / 2
                lokal = np.einsum("nij,nj->ni", alt[:, :3, :3], m[None] - alt[:, 3, :3])
                passt = (np.abs(lokal[:, 0]) <= FELD_QUER_M) & (np.abs(lokal[:, 2]) <= FELD_LAENGS_M) & (np.abs(lokal[:, 1]) <= 1.5)
                if passt.any():
                    j = int(np.argmin(np.where(passt, np.hypot(lokal[:, 0], lokal[:, 2]), np.inf)))
                    ids, tri = np.unique(T[kand[insel == k]], return_inverse=True)
                    L = (P[ids] - alt[j][3, :3]) @ alt[j][:3, :3].T
                    gross = np.ptp(L, axis=0)[[0, 2]].max()
                    if gross <= FELD_GROESSE_M and ("grid" in name or gross < 0.9 or _schraeg(L, tri.reshape(-1, 3)) <= FELD_SCHRAEG_GRAD):
                        ziel[k] = felder[j]
                        continue
                for von, nach, vor, bis in linien:
                    L = (q - von[3, :3]) @ von[:3, :3].T
                    lo, hi = L.min(0), L.max(0)
                    if hi[0] - lo[0] >= halb and hi[2] - lo[2] <= 3.0 and vor <= (lo[2] + hi[2]) / 2 <= bis and abs(lo[0] + hi[0]) <= halb:
                        ziel[k] = (von, nach)
                        bericht["linien"] += 1
                        break
            if not ziel:
                neu_netze.append(n)
                continue
            if karte is None:
                karte = og.weltbild(netze)
            A, plan = og._attribute(n)
            versetzt = np.zeros(len(T), bool)
            versetzt[kand[np.isin(insel, list(ziel))]] = True
            if (~versetzt).any():
                neu_netze.append(og._netz_bauen(n.material, P, T[~versetzt], A, plan))
            stuecke_p, stuecke_t, stuecke_a, basis = [], [], [], 0
            for k, (von, nach) in ziel.items():
                tri = T[kand[insel == k]]
                ids, lokal = np.unique(tri, return_inverse=True)
                p, a = P[ids], A[ids].copy()
                q = nach[3, :3] + (p - von[3, :3]) @ von[:3, :3].T @ S @ nach[:3, :3]
                h0, h1 = (boden.hoehe(x[:, (0, 2)], x[:, 1], 1.5) for x in (p, q))
                hoch = np.clip(np.where(np.isfinite(h0), p[:, 1] - h0, 0.01), 0.004, 0.06)
                q[:, 1] = np.where(np.isfinite(h1), h1 + hoch, q[:, 1])
                D = von[:3, :3].T @ S @ nach[:3, :3]
                spalte = 0
                for feld, b in plan:
                    if feld in ("normalen", "tangenten"):
                        a[:, spalte:spalte + 3] = a[:, spalte:spalte + 3] @ D
                        if feld == "tangenten" and spiegeln:
                            a[:, spalte + 3] *= -1.0
                    elif feld == "uv_welt" and np.median(np.abs(a[:, spalte:spalte + 2] - karte.uv(p[:, (0, 2)]))) < 1e-3:
                        a[:, spalte:spalte + 2] = karte.uv(q[:, (0, 2)])
                    spalte += b
                stuecke_p.append(q)
                stuecke_t.append(lokal.reshape(-1, 3)[:, ::-1 if spiegeln else 1] + basis)
                stuecke_a.append(a)
                basis += len(q)
                bericht["inseln"] += 1
                bericht["dreiecke"] += len(tri)
            neu_netze.append(og._netz_bauen(n.material, np.concatenate(stuecke_p), np.concatenate(stuecke_t), np.concatenate(stuecke_a), plan))
            bericht["materialien"][name.replace(".material", "")] = len(ziel)
            geaendert = True
        if geaendert:
            _gelaende_schreiben(archiv, kennung, neu_netze)
    return bericht


def _gelaende_schreiben(archiv, kennung: str, netze) -> None:
    """Geländenetze zurückschreiben; das Raster bleibt, nach ihm benennt die Sichtbarkeitsliste die Stücke."""
    raster = grafik_terrain.TerrainRaster.aus_terrain(archiv, kennung, offen=True)
    grafik_terrain.terrain_erzeugen(archiv, kennung, netze, raster=raster)


def bremstafeln_alt(archiv, zustand) -> Dict[str, set]:
    """Entfernungstafeln des Originals (auch als Vorlage gebraucht: erst die neuen setzen, dann diese entfernen)."""
    aus = {}
    muster = re.compile(r"context=(sp_\d+_|\d+$)|brake_marker", re.IGNORECASE)
    for kurz, r in spiel_welt.layer_ressourcen(archiv, zustand.code).items():
        if not (kurz.startswith("objects_sponsors") or kurz in ("dressing", "braking_boards")) or SCHILD_EBENEN.search(kurz) or "pit_limits" in kurz:
            continue
        for i in pkg.lesen(r.fragments[0].read()).instanzen():
            modell = str(i.modell or "")
            if i.uniqueid not in zustand.layer_uids.get(kurz, set()) or not ("brake_a" in modell or "brake_marker" in modell):
                continue
            if muster.search(str(i._wert("overrides", "Model", "mat binding") or "")):
                aus.setdefault(kurz, set()).add(i.uniqueid)
    return aus

