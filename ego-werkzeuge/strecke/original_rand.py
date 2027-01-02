"""Wie weit neben einer geänderten Strecke neu gebaut wird (24.12.2026, docs/original_1zu1.md).

**Offener Rand:** Hat eine verschobene Stelle laut Definition einen breiten Auslauf und steht die Barriere des Originals weit genug
von der neuen Fahrbahn weg, endet das neue Band kurz hinter dem Randstein. Kiesbett, Barrieren und Werbung des Originals bleiben
dort stehen. Sonst wird bis zur Barriere der Definition gebaut, mit neuer Barriere.

**Stöße:** Wo eine neue Barriere beginnt oder endet, trifft sie genau auf die des Originals. Dafür bekommt die Definition für den
Generator dort zusätzliche Abschnitte mit dem gemessenen Abstand.
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np

#: Ab diesem Barrierenabstand (Definition, ab Fahrbahnrand) kann der Auslauf des Originals bleiben
OFFEN_AB_M = 12.0
#: So weit muss die Barriere des Originals von der neuen Fahrbahn weg sein
PLATZ_M = 9.0
#: Neues Band am offenen Rand: so weit hinter den Randstein, mindestens so breit
BAND_HINTER_M, BAND_M = 3.0, 5.0
#: Kürzere offene (oder geschlossene) Stücke gehen im Nachbarn auf
KURZ_M = 24.0
#: Stoß neuer Barrieren an die des Originals: so weit davor und danach gilt der gemessene Abstand (die Glättung des Generators
#: reicht 30 m weit)
STOSS_AUSSEN_M, STOSS_INNEN_M, STOSS_SEITE_M = 40.0, 30.0, 10.0
STOSS_GRENZEN_M = (0.6, 60.0)
#: Suchweite nach der Barriere des Originals; Kürzeres als dieses Fenster (Pfosten, Tafel, Betonklotz) ist keine Barriere
SUCHE_M, EINZELN_M = 90.0, 16.0


class Waende:
    """Mauern der Fahrphysik als Strecken in der Draufsicht mit ihrer Höhe."""

    def __init__(self, P, tri):
        T = np.asarray(P, float)[np.asarray(tri, np.int64)]
        q = T[:, :, (0, 2)]
        k = np.stack([q[:, (i + 1) % 3] - q[:, i] for i in range(3)], axis=1)
        j = np.argmax(np.linalg.norm(k, axis=2), axis=1) if len(q) else np.zeros(0, int)
        i = np.arange(len(q))
        self.a, self.r = q[i, j], k[i, j]
        self.unten, self.oben = T[:, :, 1].min(1, initial=np.inf), T[:, :, 1].max(1, initial=-np.inf)
        gut = np.linalg.norm(self.r, axis=1) > 0.02
        self.a, self.r, self.unten, self.oben = self.a[gut], self.r[gut], self.unten[gut], self.oben[gut]

    def abstand(self, ort, richtung, y, weite: float = SUCHE_M) -> np.ndarray:
        """Entfernung der ersten Mauer von ``ort`` (n, 2) in ``richtung`` (n, 2, Länge 1); unendlich ohne Treffer. ``y``: Höhe der
        Fahrbahn; am Hang darf die Mauer mit der Entfernung höher oder tiefer stehen."""
        ort, richtung = np.asarray(ort, float).reshape(-1, 2), np.asarray(richtung, float).reshape(-1, 2)
        y = np.broadcast_to(np.asarray(y, float), (len(ort),))
        aus = np.full(len(ort), np.inf)
        for i in range(len(ort)):
            d, r, k = self.a - ort[i], richtung[i], self.r
            nenner = r[0] * k[:, 1] - r[1] * k[:, 0]
            with np.errstate(divide="ignore", invalid="ignore"):
                t = (d[:, 0] * k[:, 1] - d[:, 1] * k[:, 0]) / nenner
                u = (d[:, 0] * r[1] - d[:, 1] * r[0]) / nenner
            spiel = 1.5 + 0.15 * np.abs(t)
            ok = (np.abs(nenner) > 1e-9) & (t >= 0.0) & (t <= weite) & (u >= -1e-6) & (u <= 1.0 + 1e-6)
            ok &= (self.oben > y[i] - spiel) & (self.unten < y[i] + spiel + 1.0)
            if ok.any():
                aus[i] = float(t[ok].min())
        return aus


#: So weit bleibt die neu gerechnete Fahrlinie von jeder Mauer des Originals weg (m, Fahrzeugmitte; die Linie des Spiels in Monaco hat
#: mindestens 1,23 m, Autos sind 2 m breit). Geprüft wird in diesem Abstand längs und quer
WAND_FREI_M, WAND_SCHRITT_M, WAND_QUER_M = 1.45, 2.0, 0.1


def wandgrenzen(vergleich, pv, pt, pc, versatz) -> List[list]:
    """Wo Mauern des Originals in den Raum der Fahrlinie ragen: [Station (m ab der Ziellinie), links, rechts] mit dem größten erlaubten
    Querabstand der Linie zur Mittellinie (``None`` = keine Grenze). Monaco umgekehrt, 27.12.2026: Die Linie lief in der Hafenschikane
    0,66 m an der Barriere vorbei, die KI fuhr jede Runde dagegen. In ganz neu gebauten Stücken gelten die neuen Barrieren."""
    from . import original
    from .original_gelaende import BAUTEIL_CODES, Linie, bereiche, rel
    _d, ml, qp = original._querschnitte(vergleich.definition)
    linie = Linie(ml, qp, versatz)
    P, tri = np.asarray(pv, float), np.asarray(pt, np.int64)[np.isin(pc, BAUTEIL_CODES)]
    n = max(16, int(round(linie.L / WAND_SCHRITT_M)))
    s = np.arange(n) * (linie.L / n)
    c, nl, wl, wr, _bl, _br, _st = linie.an(s)
    rand = np.maximum(wl, -wr) + 1.0
    neigung = (linie.punkt(s, wl)[:, 1] - linie.punkt(s, wr)[:, 1]) / np.maximum(wl - wr, 1.0)
    T, zelle, zellen = P[tri], 20.0, {}
    mitte = T.mean(1)
    for i, k in enumerate(zip(*(np.floor(mitte[:, x] / zelle).astype(int) for x in (0, 2)))):
        zellen.setdefault(k, []).append(i)
    neu = np.zeros(n, bool)
    for b in bereiche(vergleich, linie.L, float(ml.defn.param["geometrie"]["schritt_m"])):
        if b.seite is None:
            neu |= rel(s, b.von, linie.L) <= b.laenge
    punkte, aus = {}, []

    def proben(k):                                           # Mauern einer Zelle als Punkte in höchstens 0,3 m Abstand
        if k not in punkte:
            teile = [np.zeros((0, 3))]
            for d in T[zellen.get(k, [])]:
                for a, e in ((d[0], d[1]), (d[1], d[2]), (d[2], d[0])):
                    m = int(min(80, math.ceil(np.linalg.norm(e - a) / 0.3))) + 1
                    teile.append(a + np.linspace(0.0, 1.0, m)[:, None] * (e - a))
            punkte[k] = np.concatenate(teile)
        return punkte[k]
    for i in np.flatnonzero(~neu):
        z = np.floor(c[i, (0, 2)] / zelle).astype(int)
        q = np.concatenate([proben((int(z[0]) + a, int(z[1]) + b)) for a in (-1, 0, 1) for b in (-1, 0, 1)])
        # nur was über die Fahrbahn ragt (samt Querneigung), nicht der Brückenkörper darunter (Suzuka)
        hoch = q[:, 1] - c[i, 1] - neigung[i] * np.clip((q[:, 0] - c[i, 0]) * nl[i, 0] + (q[:, 2] - c[i, 2]) * nl[i, 1], wr[i], wl[i])
        q = q[(hoch > 0.2) & (hoch < 2.5)]
        q = q[:, (0, 2)] - c[i, (0, 2)]
        q = q[np.abs(q).max(1) < rand[i] + WAND_FREI_M] if len(q) else q
        if not len(q):
            continue
        # freier Bereich, der der Mittellinie am nächsten liegt
        a = np.arange(int(math.floor((wr[i] - 1.0) / WAND_QUER_M)), int(math.ceil((wl[i] + 1.0) / WAND_QUER_M)) + 1) * WAND_QUER_M
        frei = np.min((q[None, :, 0] - a[:, None] * nl[i, 0]) ** 2 + (q[None, :, 1] - a[:, None] * nl[i, 1]) ** 2, axis=1) >= WAND_FREI_M ** 2
        if frei.all() or not frei.any():
            continue
        j = np.flatnonzero(frei)
        o = u = int(j[np.argmin(np.abs(a[j]))])
        while o + 1 < len(a) and frei[o + 1]:
            o += 1
        while u > 0 and frei[u - 1]:
            u -= 1
        grenze = [None if o == len(a) - 1 else round(float(a[o]), 2), None if u == 0 else round(float(-a[u]), 2)]
        if any(x is not None for x in grenze):
            aus.append([round(float(s[i]), 2)] + grenze)
    return aus


def linienvorlage(vergleich, haupttore, versatz) -> List[list]:
    """Fahrlinie des Spiels als [Station (m ab der Ziellinie), Querabstand (links positiv)] zur Mittellinie des Projekts, für das Umkehren
    (``rennlinie.vorlage_uebernehmen``). ``haupttore``: Orte der KI-Tore der Strecke. Ohne Stücke, deren Verlauf der Nutzer geändert hat."""
    from . import original
    from .mittellinie import PeriodischerSpline
    from .original_gelaende import Linie, _querlage, bereiche, rel
    _d, ml, qp = original._querschnitte(vergleich.definition)
    linie, spl = Linie(ml, qp, versatz), PeriodischerSpline(np.asarray(haupttore, float))
    P = spl.auswerten(spl.param_aus_s(np.arange(0.0, spl.laenge, 1.5)))       # glatt: zwischen den Toren sonst Knicke
    grob = np.arange(0.0, linie.L, 4.0)
    c = linie.an(grob)[0]
    # an einer Brücke liegen zwei Streckenteile übereinander: Höhe zählt mit
    s0 = grob[np.argmin(((P[:, None, (0, 2)] - c[None, :, (0, 2)]) ** 2).sum(2) + 9.0 * (P[:, None, 1] - c[None, :, 1]) ** 2, axis=1)]
    s, d = _querlage(linie, P, s0)
    gut = np.abs(d) < 20.0
    for b in bereiche(vergleich, linie.L, float(ml.defn.param["geometrie"]["schritt_m"])):
        if b.seite is None:
            gut &= rel(s, b.von - 40.0, linie.L) > b.laenge + 80.0
    return [[round(float(a) % linie.L, 2), round(float(b), 3)] for a, b in zip(s[gut], d[gut])]


@dataclass
class Rand:
    """Eine Seite eines Bereichs, je Station: ``offen`` (Original bleibt außerhalb des Bands stehen), ``band`` (Breite des Bands ab
    Fahrbahnrand, nur offen) und ``wand`` (Barriere des Originals ab Fahrbahnrand, unendlich ohne)."""
    offen: np.ndarray
    band: np.ndarray
    wand: np.ndarray


def _laeufe(maske) -> List[Tuple[int, int, bool]]:
    """Läufe gleicher Werte als (erster, letzter Index, Wert)."""
    m = np.asarray(maske, bool)
    g = np.r_[0, np.flatnonzero(np.diff(m.astype(int))) + 1, len(m)]
    return [(int(a), int(e) - 1, bool(m[a])) for a, e in zip(g[:-1], g[1:])]


def ohne_einzelne(wand, ds: float) -> np.ndarray:
    """Gleitender Median der Abstände: Ein einzelner Pfosten oder eine kurze Lücke zählt nicht."""
    k, n = max(1, int(round(EINZELN_M / 2.0 / ds))), len(wand)
    return np.array([np.sort(wand[max(0, i - k):i + k + 1])[(min(n, i + k + 1) - max(0, i - k)) // 2] for i in range(n)])


def bereinigen(offen, moeglich, ds: float) -> np.ndarray:
    """Kurze Stücke im Nachbarn aufgehen lassen: geschlossene nur, wo offen möglich ist; am Ende des Bereichs geht das Original
    weiter, dort zählt auch ein kurzes offenes Stück."""
    m, n = np.asarray(offen, bool).copy(), len(offen)
    for a, e, wert in _laeufe(m):
        if not wert and (e - a + 1) * ds < KURZ_M and a > 0 and e < n - 1 and np.all(moeglich[a:e + 1]):
            m[a:e + 1] = True
    for a, e, wert in _laeufe(m):
        am_ende = a == 0 or e == n - 1
        if wert and (e - a + 1) * ds < (KURZ_M / 3.0 if am_ende else KURZ_M):
            m[a:e + 1] = False
    return m


def bandbreite(e: np.ndarray) -> np.ndarray:
    """Breite des neuen Bands am offenen Rand aus den Querschnittsabständen (Station × 6)."""
    return np.minimum(e[:, 5], np.maximum(e[:, 3] + BAND_HINTER_M, BAND_M))


def bestimmen(vergleich, pv, pt, pc, versatz, log=print) -> Tuple[dict, Dict[Tuple[int, str], Rand]]:
    """(Definition für den Generator mit Stößen, Ränder je Bereich und Seite). ``pv``/``pt``/``pc``: Fahrphysik des Originals."""
    from . import original
    from .original_gelaende import BAUTEIL_CODES, Boden, Linie, bereiche
    d = copy.deepcopy(vergleich.definition)
    _dn, ml, qp = original._querschnitte(d)
    linie = Linie(ml, qp, versatz)
    L, start = linie.L, float(getattr(ml, "s_start", 0.0))
    liste = bereiche(vergleich, L, float(ml.defn.param["geometrie"]["schritt_m"]))
    pv, pt = np.asarray(pv, float), np.asarray(pt, np.int64)
    mauer = np.isin(pc, BAUTEIL_CODES)
    mitten = pv[pt].mean(1)[:, (0, 2)]
    _dalt, ml0, qp0 = original._querschnitte({**vergleich.stand, "name": "x"})
    alt = Linie(ml0, qp0, versatz)
    raender, stoesse, offen_m = {}, [], 0.0

    def stoss(von, bis, seite, abstand):
        a, b = (von + start) % L, (bis + start) % L
        for x, y in ([(a, b)] if a < b else [(a, L), (0.0, b)]):
            if y - x > 0.05:
                stoesse.append({"von_s": round(x, 2), "bis_s": round(y, 2), "seite": seite, "barriere_abstand": round(float(abstand), 2),
                                "quelle": "original"})
    for i, b in enumerate(liste):
        s, ds = b.stationen, b.laenge / (len(b.stationen) - 1)
        r = np.arange(len(s)) * ds
        c, nl, wl, wr, _bl, _br, st = linie.an(s)
        prof, _m = qp.an(s, L)
        lo, hi = c[:, (0, 2)].min(0) - SUCHE_M - 20.0, c[:, (0, 2)].max(0) + SUCHE_M + 20.0
        nah = np.all((mitten >= lo) & (mitten <= hi), axis=1)
        waende, boden = Waende(pv, pt[nah & mauer]), Boden(pv, pt[nah & ~mauer])
        im_korridor = np.ones(len(s), bool)
        if b.seite is None:                                  # liegt eine Barriere zwischen alter und neuer Strecke?
            q = np.arange(int(alt.L // 2)) * (alt.L / int(alt.L // 2))
            o = alt.an(q)[0]
            d2 = (o[None, :, 0] - c[:, None, 0]) ** 2 + (o[None, :, 2] - c[:, None, 2]) ** 2 + 9.0 * (o[None, :, 1] - c[:, None, 1]) ** 2
            o = o[np.argmin(d2, axis=1)]
            v = c[:, (0, 2)] - o[:, (0, 2)]
            weg = np.linalg.norm(v, axis=1)
            im_korridor = waende.abstand(o[:, (0, 2)], v / np.maximum(weg, 1e-6)[:, None], o[:, 1]) >= weg
        for seite, vz, halb in (("links", 1.0, wl), ("rechts", -1.0, -wr)):
            if b.seite not in (None, seite):
                continue
            e = prof[seite]["e"]
            rand = linie.punkt(s, vz * halb, st)
            wand = ohne_einzelne(waende.abstand(rand[:, (0, 2)], vz * nl, rand[:, 1]), ds)
            band = bandbreite(e)
            offen = np.zeros(len(s), bool)
            if b.seite is None:
                p = linie.punkt(s, vz * (halb + band + 1.0), st)
                grund = np.isfinite(boden.hoehe(p[:, (0, 2)], p[:, 1], 6.0))
                frei = im_korridor & ~vergleich.rand_geaendert(seite, s) & grund
                offen = bereinigen(frei & (e[:, 5] >= OFFEN_AB_M) & (wand >= PLATZ_M), frei & (wand >= PLATZ_M), ds)
            raender[(i, seite)] = Rand(offen, band, wand)
            offen_m += float(offen.sum()) * ds
            innen = STOSS_INNEN_M if b.seite is None else STOSS_SEITE_M
            for a, z, wert in _laeufe(offen):
                if wert:
                    continue
                weit = min(innen, (r[z] - r[a]) / 2.0)
                if STOSS_GRENZEN_M[0] <= wand[a] <= STOSS_GRENZEN_M[1]:
                    stoss(b.von + r[a] - STOSS_AUSSEN_M, b.von + r[a] + weit, seite, wand[a])
                if STOSS_GRENZEN_M[0] <= wand[z] <= STOSS_GRENZEN_M[1]:
                    stoss(b.von + r[z] - weit, b.von + r[z] + STOSS_AUSSEN_M, seite, wand[z])
    if stoesse:
        d.setdefault("seitenraum", {})
        d["seitenraum"] = dict(d["seitenraum"], abschnitte=list(d["seitenraum"].get("abschnitte") or []) + stoesse)
    if raender:
        log("Edge of the changed sections: run-off and barriers of the original stay over %.0f m, %d joints with its "
            "barriers" % (
            offen_m, len(stoesse)))
    return d, raender
