"""Fahrphysik einer Assetto-Corsa-Strecke als abfragbare Flächen (Issue #12, 23.12.2026).

In Assetto Corsa ist ein Netz Teil der Fahrphysik, wenn sein Name mit einer Zahl beginnt; danach folgt der Schlüssel der
Oberfläche aus ``surfaces.ini`` (``1ROAD_main``, ``12GRASS``, ``1WALL_armco``). Dieses Modul

- ordnet jedes solche Netz einer Klasse zu (``klasse_bestimmen``: Schlüssel, ``surfaces.ini``, Material),
- hält Böden und Mauern in der Nähe der Strecke (``Fahrphysik``) und
- fragt Böden für viele Punkte auf einmal ab (``Fahrphysik.proben``): Freie Strecken haben Millionen Dreiecke.

Liegen mehrere Böden übereinander (Randstein auf Asphalt, Grundplatte unter der Fahrbahn), zählt der oberste, denn darauf
fährt das Auto. Höhen über der Suchhöhe (Brücken) bleiben außer Betracht.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from ego import kn5
from .ac_dateien import AcFehler, Layout, Modellteil, Oberflaeche, oberflaechen

STRASSE, RANDSTEIN, GRAS, KIES, ASPHALT, KUNSTRASEN, BOX = ("strasse", "randstein", "gras", "kies", "asphalt",
                                                            "kunstrasen", "box")
BOEDEN = (STRASSE, RANDSTEIN, GRAS, KIES, ASPHALT, KUNSTRASEN, BOX)
#: Mauerarten wie ``seitenraum.abschnitte[].barriere_art``
MAUERN = ("mauer", "leitplanke", "reifen", "tecpro", "fangzaun")
#: Oberflächencode der Fahrphysik von F1 25 je Klasse (für die Auswertung in ``strecke/spielimport.py``)
CODES = {STRASSE: "SDT+", RANDSTEIN: "RMBL", GRAS: "GRS+", KIES: "HDG+", ASPHALT: "SDT+", KUNSTRASEN: "ASTR",
         BOX: "SDT+", "mauer": "SCON", "leitplanke": "SMET", "reifen": "TYRW", "tecpro": "TYRW", "fangzaun": "DEFA"}

# Wörter in Schlüsseln und Materialnamen (Großschreibung, ohne Trennzeichen geprüft); Reihenfolge = Vorrang
_WORT_MAUER = (("reifen", r"TYRE|TIRE|REIFEN|PNEUS"), ("tecpro", r"TECPRO|TECHPRO"),
               ("fangzaun", r"FENCE|CATCH|NETTING|ZAUN|(?<![A-Z])RETE(?![A-Z])"),
               ("leitplanke", r"ARMCO|GUARD_?RAIL|RAIL|LEITPLANKE|METAL_?BARRIER"),
               ("mauer", r"WALL|BARRIER|MURO|CONCRETE_?BLOCK|JERSEY|COLLID|BLOCKER|BOUND"))
_WORT_BODEN = ((KUNSTRASEN, r"EXTRA_?TURF|ASTRO_?TURF|ARTIFICIAL|SYNTH|FAKE_?GRASS|TURF"),
               (RANDSTEIN, r"KERB|CURB|CORDOL|RUMBLE|BORDURE|RANDSTEIN|SAUSAGE"),
               (KIES, r"SAND|GRAVEL|GHIAIA|KIES|TRAP|DIRT|SOIL|EARTH|TERRA|STONE"),
               (GRAS, r"GRASS|GRS|ERBA|LAWN|VERGE|GREEN|FIELD|MEADOW|TERRAIN|LANDSCAPE|WIESE|HERBE"),
               (BOX, r"PIT_?LANE|PITS?(?![A-Z])|BOXEN|PADDOCK"),
               (ASPHALT, r"RUN_?OFF|ESCAPE|SHOULDER|SUBSTRATE|SERVICE|PARKING|APRON|OUT_?(?:SIDE|FIELD|TRACK)|EXT_?ROAD"),
               (STRASSE, r"ROAD|ASPHALT|TARMAC|TRACK|STRADA|PISTE|CONCRETE|CEMENT"))
_KLANG = (("sand.wav", KIES), ("gravel.wav", KIES), ("grass.wav", GRAS), ("extraturf.wav", KUNSTRASEN), ("kerb.wav", RANDSTEIN))


def _wort(text: str, tabelle) -> Optional[str]:
    t = text.upper()
    return next((k for k, muster in tabelle if re.search(muster, t)), None)


def klasse_bestimmen(rest: str, material: str, tabelle: Sequence[Oberflaeche]) -> Optional[str]:
    """Klasse eines Fahrphysik-Netzes aus dem Namen ohne führende Zahl, dem Material und ``surfaces.ini``.

    Boden- oder Mauerklasse, None = unbekannt (zählt nicht mit). Asphalt außerhalb der Strecke (``IS_VALID_TRACK = 0``
    oder Material „runoff“) ist ``asphalt`` statt ``strasse``."""
    o = next((o for o in tabelle if rest.upper().startswith(o.schluessel)), None)
    schluessel = o.schluessel if o else rest
    mauer = _wort(schluessel, _WORT_MAUER)
    if mauer:                                                 # genauere Art aus Netz- oder Materialname
        return _wort(rest + " " + material, _WORT_MAUER[:-1]) or mauer
    k = _wort(schluessel, _WORT_BODEN)
    if o is not None and o.box and k in (None, STRASSE, ASPHALT):
        return BOX
    if o is not None and k in (None, ASPHALT):
        k = next((kl for w, kl in _KLANG if o.klang.endswith(w)), k)
    if k is None:
        k = _wort(material, _WORT_BODEN) if o is None else (STRASSE if o.reibung >= 0.9 else GRAS)
    if k == STRASSE:
        if o is not None and not o.gueltig:
            return ASPHALT
        m = _wort(material, _WORT_BODEN)                      # Hanoi: alles heißt ROAD, der Auslauf hat das Material runoff
        if m in (KIES, GRAS, ASPHALT, KUNSTRASEN, RANDSTEIN):
            return m
    return k


@dataclass
class Gruppe:
    """Netze mit gleicher Klasse und gleichem Material (Material trennt Fahrbahn und Auslauf derselben Oberfläche)."""

    klasse: str
    schluessel: str
    material: str


#: Sichtbares Gelände (für die Höhenkarte; in der Kulisse ausgelassen) nach Netz-, Material- und Shadernamen
_GELAENDE = re.compile(r"GRASS|TERRAIN|GROUND|LANDSCAPE|LAND(?![A-Z])|HILL|MOUNTAIN|FIELD|SAND|GRAVEL|DIRT|SOIL|MEADOW|ERBA|"
                       r"TERRENO|GELAENDE|WIESE|SUBSTRATE|BACKGROUND")
_KEIN_GELAENDE = re.compile(r"TREE|WALL|ROOF|BUILD|TRIB|STAND|CROWD|SKY|SHADOW|FENCE|HOUSE|BRIDGE|TUNNEL|SIGN|TYRE|TIRE|BUSH|"
                            r"HEDGE|PLANT|FLOWER|3D")


def ist_gelaende(name: str, material: str, shader: str) -> bool:
    """Bodenform der Umgebung nach den Namen (ob die Flächen liegen, prüft der Aufrufer)."""
    t = "%s|%s" % (name.upper(), material.upper())
    if _KEIN_GELAENDE.search(t):
        return False
    return bool(_GELAENDE.search(t)) or shader.lower().startswith(("ksmultilayer", "ksgrass"))


def liegend(P: np.ndarray) -> float:
    """Anteil der waagerechten Fläche an der ganzen Fläche der Dreiecke (n, 3, 3)."""
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    a = np.linalg.norm(n, axis=1)
    return float(np.abs(n[:, 1]).sum() / max(float(a.sum()), 1e-12))


def modell_oeffnen(teil: Modellteil) -> kn5.Kn5:
    try:
        return kn5.Kn5(teil.datei)
    except kn5.Kn5Fehler as e:
        raise AcFehler(str(e))


def geometrie(k: kn5.Kn5, netz: kn5.Netz, teil: Modellteil, groesse: float = 1.0):
    """(Positionen, Normalen, UV, Dreiecke) in Streckenkoordinaten mit der Lage aus ``models.ini`` und der Importgröße."""
    p, n, uv, t = k.geometrie(netz, teil.position)
    return (p if groesse == 1.0 else p * groesse), n, uv, t


def ist_physik(name: str) -> bool:
    return bool(re.match(r"\d", name))


# =============================================================================== Raster nahe der Strecke
class Nahbereich:
    """Zellen (``zelle`` m) höchstens ``weite`` m neben einem Linienzug; prüft Dreiecke über ihr Rechteck."""

    def __init__(self, xz, weite: float, zelle: float = 8.0):
        xz = np.asarray(xz, float)
        self.zelle = float(zelle)
        self.lo = np.floor((xz.min(0) - weite) / zelle) * zelle
        self.form = tuple(int(v) for v in np.ceil((xz.max(0) + weite - self.lo) / zelle).astype(int) + 1)
        self.maske = np.zeros(self.form, bool)
        r = int(math.ceil(weite / zelle)) + 1
        d = np.arange(-r, r + 1)
        kreis = np.array([(a, b) for a in d for b in d if math.hypot(a, b) * zelle <= weite + zelle])
        ij = np.unique(np.floor((_verdichten(xz, zelle * 0.7) - self.lo) / zelle).astype(int), axis=0)
        for a in range(0, len(ij), 256):
            q = (ij[a:a + 256, None, :] + kreis[None]).reshape(-1, 2)
            ok = (q >= 0).all(1) & (q[:, 0] < self.form[0]) & (q[:, 1] < self.form[1])
            self.maske[q[ok, 0], q[ok, 1]] = True
        self._summe = np.zeros((self.form[0] + 1, self.form[1] + 1), np.int64)
        self._summe[1:, 1:] = self.maske.cumsum(0).cumsum(1)

    def dreiecke(self, P: np.ndarray) -> np.ndarray:
        """Welche Dreiecke (n, 3, 3) berühren mit ihrem Rechteck eine Zelle des Bereichs?"""
        if not len(P):
            return np.zeros(0, bool)
        q = (P[:, :, (0, 2)] - self.lo) / self.zelle
        a = np.clip(np.floor(q.min(1)), 0, None).astype(np.int64)
        b = np.floor(q.max(1)).astype(np.int64) + 1
        b = np.minimum(b, self.form)
        ok = (b > a).all(1)
        aus = np.zeros(len(P), bool)
        s = self._summe
        a, b = a[ok], b[ok]
        aus[ok] = (s[b[:, 0], b[:, 1]] - s[a[:, 0], b[:, 1]] - s[b[:, 0], a[:, 1]] + s[a[:, 0], a[:, 1]]) > 0
        return aus


def _verdichten(xz: np.ndarray, abstand: float) -> np.ndarray:
    """Punkte des offenen Linienzugs höchstens ``abstand`` auseinander."""
    d = np.linalg.norm(np.diff(xz, axis=0), axis=1)
    n = np.maximum(1, np.ceil(d / abstand).astype(int))
    teile = [xz[:-1][n == 1]] if (n == 1).any() else []
    for i in np.flatnonzero(n > 1):
        t = np.arange(n[i])[:, None] / n[i]
        teile.append(xz[i] + t * (xz[i + 1] - xz[i]))
    return np.concatenate(teile + [xz[-1:]])


class _Zellen:
    """Rechtecke (n × 2 untere, n × 2 obere Ecke, Draufsicht) je Rasterzelle, zusammenhängend abgelegt (Anfang je Zelle +
    Liste), ohne Python-Schleifen gebaut. ``lo``/``hi``: Bereich des Rasters, was darüber hinausragt, wird abgeschnitten."""

    def __init__(self, unten: np.ndarray, oben: np.ndarray, zelle: float, lo, hi):
        self.zelle = float(zelle)
        self.lo = np.asarray(lo, float)
        self.form = tuple(int(v) for v in np.maximum(1, np.ceil((np.asarray(hi, float) - self.lo) / zelle)).astype(int))
        a = np.clip(np.floor((unten - self.lo) / zelle), 0, None).astype(np.int64)
        b = np.minimum(np.floor((oben - self.lo) / zelle).astype(np.int64), np.array(self.form) - 1)
        b = np.maximum(b, a - 1)                               # außerhalb: keine Zelle
        nx, nz = (b - a + 1)[:, 0], (b - a + 1)[:, 1]
        n = nx * nz
        tri = np.repeat(np.arange(len(n)), n)
        off = np.arange(int(n.sum())) - np.repeat(np.cumsum(n) - n, n)
        zelle_nr = (a[tri, 0] + off // nz[tri]) * self.form[1] + a[tri, 1] + off % nz[tri]
        ordnung = np.argsort(zelle_nr, kind="stable")
        self.liste = tri[ordnung]
        self.anfang = np.r_[0, np.cumsum(np.bincount(zelle_nr, minlength=self.form[0] * self.form[1]))]

    def paare(self, x: np.ndarray, z: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """(Punktnummer, Dreiecksnummer) aller Dreiecke in der Zelle jedes Punkts."""
        i = np.floor((x - self.lo[0]) / self.zelle).astype(np.int64)
        j = np.floor((z - self.lo[1]) / self.zelle).astype(np.int64)
        ok = (i >= 0) & (j >= 0) & (i < self.form[0]) & (j < self.form[1])
        nr = np.flatnonzero(ok)
        key = i[ok] * self.form[1] + j[ok]
        a, n = self.anfang[key], self.anfang[key + 1] - self.anfang[key]
        punkt = np.repeat(nr, n)
        pos = np.repeat(a - (np.cumsum(n) - n), n) + np.arange(int(n.sum()))
        return punkt, self.liste[pos]


#: Kleiner Vorrang bei (fast) gleicher Höhe: Randsteine liegen oft nur Millimeter über dem Asphalt
_VORRANG = {RANDSTEIN: 0.03, KUNSTRASEN: 0.01}


class Fahrphysik:
    """Böden und Mauern einer Strecke. ``gruppen``: Klasse, Schlüssel und Material je Gruppe."""

    #: Rasterweite (m) der Bodenabfrage: so gewählt, dass im Mittel wenige Dreiecke in einer Zelle liegen
    ZELLE_MIN, ZELLE_MAX, JE_ZELLE = 0.75, 8.0, 5.0

    def __init__(self):
        self.gruppen: List[Gruppe] = []
        self._index: Dict[Tuple[str, str, str], int] = {}
        self._boeden, self._boden_gruppe, self._mauern, self._mauer_gruppe = [], [], [], []
        self.P = np.zeros((0, 3, 3))
        self.g = np.zeros(0, np.int64)
        self.M = np.zeros((0, 3, 3))
        self.mg = np.zeros(0, np.int64)
        self._zellen: Optional[_Zellen] = None
        self._mauerzellen: Optional[_Zellen] = None
        self._ebenen: Tuple[np.ndarray, ...] = ()

    # ------------------------------------------------------------------ Aufbau
    def _gruppe(self, klasse, schluessel, material) -> int:
        k = (klasse, schluessel, material)
        if k not in self._index:
            self._index[k] = len(self.gruppen)
            self.gruppen.append(Gruppe(*k))
        return self._index[k]

    def netz(self, klasse, schluessel, material, P, bereich: Optional[Nahbereich] = None) -> None:
        """Dreiecke eines Netzes (n, 3, 3) aufnehmen; ``bereich``: nur die nahe der Strecke."""
        if bereich is not None and len(P):
            P = P[bereich.dreiecke(P)]
        if not len(P):
            return
        nr = self._gruppe(klasse, schluessel, material)
        n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
        steil = np.abs(n[:, 1]) < 0.3 * np.maximum(np.linalg.norm(n, axis=1), 1e-12)
        if klasse in MAUERN:
            self._mauern.append(P[steil].astype(np.float32))
            self._mauer_gruppe.append(np.full(int(steil.sum()), nr))
        else:
            self._boeden.append(P[~steil].astype(np.float32))
            self._boden_gruppe.append(np.full(int((~steil).sum()), nr))

    def fertig(self, bereich: Optional[Nahbereich] = None) -> "Fahrphysik":
        if self._boeden:
            self.P, self.g = np.concatenate(self._boeden), np.concatenate(self._boden_gruppe)
        if self._mauern:
            self.M, self.mg = np.concatenate(self._mauern), np.concatenate(self._mauer_gruppe)
        self._boeden, self._boden_gruppe, self._mauern, self._mauer_gruppe = [], [], [], []
        if len(self.P):
            g = self.P[:, :, (0, 2)]
            unten, oben = g.min(1), g.max(1)
            lo, hi = (bereich.lo, bereich.lo + np.array(bereich.form) * bereich.zelle) if bereich is not None else (
                unten.min(0) - 1.0, oben.max(0) + 1.0)
            # Dichte der Dreiecke dort, wo welche liegen (Schwerpunkte in 8-m-Zellen)
            m = np.unique(np.floor(g.mean(1) / 8.0).astype(np.int64), axis=0)
            weite = math.sqrt(self.JE_ZELLE * 64.0 * len(m) / len(self.P))
            self._zellen = _Zellen(unten, oben, float(np.clip(weite, self.ZELLE_MIN, self.ZELLE_MAX)), lo, hi)
            A, B, C = (self.P[:, i].astype(float) for i in range(3))
            d = (B[:, 2] - C[:, 2]) * (A[:, 0] - C[:, 0]) + (C[:, 0] - B[:, 0]) * (A[:, 2] - C[:, 2])
            with np.errstate(divide="ignore", invalid="ignore"):
                e = np.where(np.abs(d) > 1e-12, 1.0 / d, np.nan)            # NaN: Dreieck ohne Fläche trifft nie
                a1, b1 = (B[:, 2] - C[:, 2]) * e, (C[:, 0] - B[:, 0]) * e
                a2, b2 = (C[:, 2] - A[:, 2]) * e, (A[:, 0] - C[:, 0]) * e
                c1, c2 = -(a1 * C[:, 0] + b1 * C[:, 2]), -(a2 * C[:, 0] + b2 * C[:, 2])
                u, v = A[:, 1] - C[:, 1], B[:, 1] - C[:, 1]
                self._ebenen = (a1, b1, c1, a2, b2, c2, a1 * u + a2 * v, b1 * u + b2 * v, c1 * u + c2 * v + C[:, 1])
        if len(self.M):
            # senkrechte Flächen als Strecken in der Draufsicht: die längste Kante je Dreieck
            m = self.M[:, :, (0, 2)].astype(float)
            kanten = np.array([(0, 1), (1, 2), (2, 0)])
            k = kanten[np.argmax(np.stack([np.linalg.norm(m[:, a] - m[:, b], axis=1) for a, b in kanten], 1), 1)]
            i = np.arange(len(m))
            self.ma, self.mb, self.my = m[i, k[:, 0]], m[i, k[:, 1]], self.M[:, :, 1].mean(1)
            unten, oben = np.minimum(self.ma, self.mb), np.maximum(self.ma, self.mb)
            self._mauerzellen = _Zellen(unten, oben, 8.0, unten.min(0) - 1.0, oben.max(0) + 1.0)
        return self

    # ------------------------------------------------------------------ Abfrage
    @property
    def klassen(self) -> np.ndarray:
        """Klasse je Gruppe; zusätzlicher letzter Eintrag "" für „kein Boden“ (Gruppe −1)."""
        return np.array([g.klasse for g in self.gruppen] + [""])

    def proben(self, x, z, y, hoch: float = 1.5, tief: float = 8.0) -> Tuple[np.ndarray, np.ndarray]:
        """Oberster Boden je Punkt zwischen ``y - tief`` und ``y + hoch``: (Gruppe oder −1, Höhe oder NaN)."""
        x, z, y = (np.asarray(v, float).ravel() for v in np.broadcast_arrays(x, z, y))
        gruppe, hoehe = np.full(len(x), -1, np.int64), np.full(len(x), np.nan)
        if self._zellen is None:
            return gruppe, hoehe
        vorrang = np.array([_VORRANG.get(g.klasse, 0.0) for g in self.gruppen])
        for a in range(0, len(x), 200000):
            s = slice(a, a + 200000)
            q, t = self._zellen.paare(x[s], z[s])
            if not len(q):
                continue
            # baryzentrische Anteile und Höhe als vorberechnete Ebenen; nach jedem Schritt nur die übrigen Paare weiter
            a1, b1, c1, a2, b2, c2, ah, bh, ch = self._ebenen
            xs, zs, ys = x[s], z[s], y[s]
            l1 = a1[t] * xs[q] + b1[t] * zs[q] + c1[t]
            ok = (l1 >= -1e-6) & (l1 <= 1.0 + 1e-6)
            q, t, l1 = q[ok], t[ok], l1[ok]
            l2 = a2[t] * xs[q] + b2[t] * zs[q] + c2[t]
            ok = (l2 >= -1e-6) & (l1 + l2 <= 1.0 + 1e-6)
            q, t = q[ok], t[ok]
            h = ah[t] * xs[q] + bh[t] * zs[q] + ch[t]
            ok = (h <= ys[q] + hoch) & (h >= ys[q] - tief)
            if not ok.any():
                continue
            q, t, h = q[ok], t[ok], h[ok]
            ordnung = np.lexsort((h + vorrang[self.g[t]], q))
            q, t, h = q[ordnung], t[ordnung], h[ordnung]
            letzter = np.r_[q[1:] != q[:-1], True]
            gruppe[a + q[letzter]] = self.g[t[letzter]]
            hoehe[a + q[letzter]] = h[letzter]
        return gruppe, hoehe

    def mauern(self, p0, p1, y, toleranz: float = 8.0) -> Tuple[np.ndarray, np.ndarray]:
        """Erste Mauer auf jeder Strecke ``p0[i]`` → ``p1[i]`` (Draufsicht): (Anteil 0…1 oder NaN, Gruppe oder −1)."""
        p0, p1, y = np.asarray(p0, float).reshape(-1, 2), np.asarray(p1, float).reshape(-1, 2), np.asarray(y, float).ravel()
        anteil, gruppe = np.full(len(p0), np.nan), np.full(len(p0), -1, np.int64)
        if self._mauerzellen is None or not len(p0):
            return anteil, gruppe
        n = int(math.ceil(float(np.linalg.norm(p1 - p0, axis=1).max()) / 4.0)) + 1
        t = np.linspace(0.0, 1.0, n)
        punkte = p0[:, None] + t[None, :, None] * (p1 - p0)[:, None]
        q, w = self._mauerzellen.paare(punkte[..., 0].ravel(), punkte[..., 1].ravel())
        paare = np.unique((q // n) * len(self.ma) + w)
        s, w = paare // len(self.ma), paare % len(self.ma)
        r, k, d = (p1 - p0)[s], (self.mb - self.ma)[w], self.ma[w] - p0[s]
        nenner = r[:, 0] * k[:, 1] - r[:, 1] * k[:, 0]
        with np.errstate(divide="ignore", invalid="ignore"):
            a = (d[:, 0] * k[:, 1] - d[:, 1] * k[:, 0]) / nenner
            b = (d[:, 0] * r[:, 1] - d[:, 1] * r[:, 0]) / nenner
        ok = (np.abs(nenner) > 1e-9) & (a >= 0) & (a <= 1) & (b >= 0) & (b <= 1) & (np.abs(self.my[w] - y[s]) < toleranz)
        s, w, a = s[ok], w[ok], a[ok]
        ordnung = np.lexsort((a, s))
        s, w, a = s[ordnung], w[ordnung], a[ordnung]
        erster = np.r_[True, s[1:] != s[:-1]] if len(s) else np.zeros(0, bool)
        anteil[s[erster]], gruppe[s[erster]] = a[erster], self.mg[w[erster]]
        return anteil, gruppe


def laden(layout: Layout, bereich: Optional[Nahbereich] = None, klassen: Optional[Sequence[str]] = None,
          protokoll: Optional[Callable[[str], None]] = None) -> Tuple[Fahrphysik, Dict[str, np.ndarray]]:
    """Fahrphysik aller Modellteile eines Layouts und die Hilfspunkte ``AC_…`` (Name → 4×4-Lage).

    ``bereich``: nur Dreiecke nahe der Strecke; ``klassen``: nur diese Klassen."""
    tabelle = oberflaechen(layout.oberflaechen)
    ph, hilfen = Fahrphysik(), {}
    for teil in layout.modelle:
        with modell_oeffnen(teil) as k:
            for knoten in k.knoten:
                if knoten.name.upper().startswith("AC_") and not knoten.name.upper().startswith("AC_POBJECT"):
                    m = knoten.matrix.copy()
                    m[3, :3] = (m[3, :3] + teil.position) * layout.groesse
                    hilfen.setdefault(knoten.name.upper(), m)
            for n in k.netze:
                if not ist_physik(n.name) or n.indizes < 3:
                    continue
                rest = re.sub(r"^\d+[_\-\s]*", "", n.name)
                material = k.materialien[n.material].name if 0 <= n.material < len(k.materialien) else ""
                klasse = klasse_bestimmen(rest, material, tabelle)
                if klasse is None or (klassen is not None and klasse not in klassen):
                    continue
                schluessel = next((o.schluessel for o in tabelle if rest.upper().startswith(o.schluessel)),
                                  re.split(r"[_.\-\s\d]", rest)[0].upper())
                p, _n, _uv, t = geometrie(k, n, teil, layout.groesse)
                ph.netz(klasse, schluessel, material, p[t], bereich)
            if protokoll:
                protokoll("%s: %d meshes" % (k.name, len(k.netze)))
    return ph.fertig(bereich), hilfen
