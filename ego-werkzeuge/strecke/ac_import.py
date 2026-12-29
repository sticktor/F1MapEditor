"""Strecken aus Assetto Corsa importieren (Issue #12, 23.12.2026, ``docs/issue12_ac_import.md``): Verlauf, Fahrbahnränder,
Höhen, Querneigung, Rennlogik, Seitenbereiche und Gelände als Rohdefinition für Generator und Mapeditor.

Dateien liest ``strecke/ac_dateien.py``, die Fahrphysik ``strecke/ac_flaechen.py``, die Kulisse ``strecke/ac_kulisse.py``.
Alles nur lesend. Achsen: x Ost, y oben, z Süd wie im Editor; nichts wird gespiegelt.

Ablauf (``AcStrecke.definition``):

1. **Leitlinie** = KI-Linie. Ohne sie: billigster Weg über die Fahrbahnnetze vom Startpunkt einmal herum
   (``leitlinie_aus_fahrbahn``), Zeitlinien (``AC_TIME_n``) sind Zwischenpunkte.
2. **Ränder** quer zur Leitlinie auf der Fahrphysik messen: vom Auto nach außen, bis die Fahrbahn endet. Die Randabstände der
   KI-Linie begrenzen das (Einmündungen, Auslauf aus demselben Asphalt); ohne Fahrphysik gelten sie allein.
3. **Mitte** zwischen den Rändern, Höhe und Querneigung aus der Fahrphysik, Anfang der Runde auf die Ziellinie legen.
4. Boxengasse, DRS, Startaufstellung, Sektoren und Seitenbereiche in der Form des Spielstrecken-Imports.
"""

from __future__ import annotations

import dataclasses
import heapq
import math
import os
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np

from . import ac_dateien as D, ac_flaechen as F, spielimport
from .importe import ImportFehler, _ausduennen, _definition, _mit_netzrand, import_transform
from .mittellinie import periodisch_gauss, periodisch_interp

#: Glättende Approximation im Generator: die gemessene Mitte ist schon glatt, 6 m wie bei den anderen Importen zögen enge
#: Kehren noch einmal nach innen (σ²/2R: Velopark 2.486 → 2.446 m)
APPROXIMATION_AC_M = 3.0
#: Abstand der Stationen, an denen gemessen wird (m); Kontrollpunkte der Definition
DS_M, PUNKTABSTAND_M = 2.0, 5.0
#: Fahrphysik so weit neben der Leitlinie laden (m): Seitenbereiche reichen 70 m ab dem Fahrbahnrand
BEREICH_M = 95.0
#: Ränder suchen: Weite und Schritt quer (m), kleinste und größte Halbbreite ohne Angabe der KI-Linie
RAND_WEITE_M, RAND_SCHRITT_M, RAND_MAX_M = 24.0, 0.25, 15.0
#: Um so viel darf der gemessene Rand über den der KI-Linie hinausgehen (m)
RAND_UEBER_KI_M = 1.0
#: Fahrbahn breiter/schmaler als dieser Anteil des Üblichen in der Umgebung = Einmündung bzw. Lücke
BREITE_VON, BREITE_BIS, BREITE_FENSTER_M = 0.62, 1.32, 240.0
#: Eine Runde ist geschlossen, wenn Anfang und Ende der KI-Linie höchstens so weit auseinander liegen
LUECKE_MAX_M, LUECKE_MAX_ANTEIL = 60.0, 0.03
MIN_LAENGE_M = 600.0
#: Höhenkarte: bis zu diesem Abstand zur Strecke die erzeugte Höhe, dann Übergang (m). Klein, weil Strecke und Gelände
#: aus derselben Quelle kommen; 3 m deckt die Messgenauigkeit des Baus ab (Streckenpunkte im 4-m-Raster)
GELAENDE_NAEHE_M = (3.0, 15.0)
#: Größe beim Import (Anteil des Originals)
GROESSE_GRENZEN = (0.5, 3.0)
#: Gefälle neben der Fahrbahn: gemessen über diese Breite (m, wie ``seitenraum.rand_breite_m``), übernommen ab diesem
#: Winkel (Grad), höchstens so steil, Abschnitte mindestens so lang (m)
RAND_NEIGUNG_BREITE_M, RAND_NEIGUNG_AB_GRAD, RAND_NEIGUNG_MAX_GRAD, RAND_NEIGUNG_ABSCHNITT_M = 12.0, 1.5, 20.0, 40.0
#: Schmaler als das ist eng für Formel-1-Autos (Hinweis)
SCHMAL_M = 9.0
#: Ohne Mauer im Original: Seitenstreifen so breit (m), dahinter das Gelände; Kies und Asphalt höchstens bis zur Weite
OFFEN_STREIFEN_M, OFFEN_WEITE_M = 15.0, 40.0
#: Kürzester Barrierenabschnitt in Stationen (je 5 m)
BARRIERE_STATIONEN = 3
#: Startplätze: übernommene Abstände nur in diesem Bereich (m), sonst Standard 8 m
STARTPLATZ_ABSTAND_M = (6.0, 16.0)
#: Startreihe weiter als das hinter der Zeitlinie: Start und Ziel liegen getrennt, unsere Linie liegt dann vor der Pole
START_ZIEL_GETRENNT_M = 40.0


# =============================================================================== Linienhilfen
def _laengen(xz: np.ndarray) -> np.ndarray:
    return np.linalg.norm(np.roll(xz, -1, axis=0) - xz, axis=1)


def _gleichmaessig(xz, ds: float, *spalten):
    """Geschlossenen Linienzug auf gleichmäßigen Abstand (≈ ``ds``) neu abtasten; Rückgabe (xz, *spalten)."""
    xz = np.asarray(xz, float)
    lang = _laengen(xz)
    gut = lang > 1e-6
    xz, lang = xz[gut], lang[gut]
    spalten = [np.asarray(c, float)[gut] for c in spalten]
    L = float(lang.sum())
    s = np.r_[0.0, np.cumsum(lang)[:-1]]
    sq = np.arange(max(16, int(round(L / ds)))) * L / max(16, int(round(L / ds)))
    aus = [np.column_stack([periodisch_interp(sq, s, xz[:, 0], L), periodisch_interp(sq, s, xz[:, 1], L)])]
    return tuple(aus + [periodisch_interp(sq, s, c, L) for c in spalten])


def _tangenten(xz: np.ndarray, weite: int = 2) -> np.ndarray:
    t = np.roll(xz, -weite, axis=0) - np.roll(xz, weite, axis=0)
    return t / np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-12)


def _links(t: np.ndarray) -> np.ndarray:
    """Normale nach links (x, z) wie ``Mittellinie.nl``."""
    return np.column_stack([t[:, 1], -t[:, 0]])


def _glatt(w: np.ndarray, sigma_m: float, ds: float) -> np.ndarray:
    return periodisch_gauss(np.asarray(w, float), sigma_m / ds)


def _glatt_treu(w: np.ndarray, sigma_m: float, ds: float) -> np.ndarray:
    """Glätten ohne den Zug nach innen: Eine einfache Gauß-Glättung verschiebt einen Bogen um σ²/2R (bei σ 5 m und R 10 m
    schon 1,3 m), 2·G − G² hebt das in erster Ordnung auf."""
    g = _glatt(w, sigma_m, ds)
    return 2.0 * g - _glatt(g, sigma_m, ds)


def _median(w: np.ndarray, halb: int) -> np.ndarray:
    """Gleitender Median über ±``halb`` Stationen (periodisch), NaN zählen nicht."""
    w = np.asarray(w, float)
    idx = (np.arange(len(w))[:, None] + np.arange(-halb, halb + 1)[None]) % len(w)
    aus = np.full(len(w), np.nan)
    for a in range(0, len(w), 4096):
        f = w[idx[a:a + 4096]]
        ok = np.isfinite(f).any(axis=1)
        aus[a:a + 4096][ok] = np.nanmedian(f[ok], axis=1)
    return aus


def _fuellen(w: np.ndarray) -> np.ndarray:
    """NaN periodisch linear ergänzen (ohne einen gültigen Wert unverändert)."""
    ok = np.isfinite(w)
    if ok.all() or not ok.any():
        return w
    i = np.arange(len(w), dtype=float)
    return np.where(ok, w, np.interp(i, i[ok], w[ok], period=len(w)))


class Linie:
    """Geschlossener oder offener Linienzug mit Fortschritt 0 … 1; die Teile von ``ego.streckenlogik``, die der
    Spielstrecken-Import (``spielimport._boxengasse``) braucht."""

    def __init__(self, punkte, geschlossen: bool, name: str = "main"):
        self.p = np.asarray(punkte, float)
        self.geschlossen, self.name = geschlossen, name
        q = np.vstack([self.p, self.p[:1]]) if geschlossen else self.p
        self._q = q
        self._s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(q[:, (0, 2)], axis=0), axis=1))]
        self.laenge = float(self._s[-1])

    def punkt(self, f: float):
        s = (float(f) % 1.0 if self.geschlossen else min(max(float(f), 0.0), 1.0)) * self.laenge
        i = int(min(max(np.searchsorted(self._s, s, side="right") - 1, 0), len(self._q) - 2))
        d = self._q[i + 1] - self._q[i]
        return self._q[i] + d * (s - self._s[i]) / max(self._s[i + 1] - self._s[i], 1e-12), d / max(np.linalg.norm(d), 1e-12)

    def abschnitt(self, f0: float, f1: float, schritt_m: float) -> List[np.ndarray]:
        n = max(2, int(math.ceil(abs(f1 - f0) * self.laenge / schritt_m)) + 1)
        return [self.punkt(f)[0] for f in np.linspace(f0, f1, n)]

    def fortschritt_von(self, punkt) -> Tuple[float, float]:
        """(Fortschritt, Abstand in der Draufsicht) des nächsten Punkts der Linie."""
        a, b = self._q[:-1][:, (0, 2)], self._q[1:][:, (0, 2)]
        p = np.array([float(punkt[0]), float(punkt[2])])
        ab = b - a
        t = np.clip(((p - a) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-12), 0.0, 1.0)
        d = np.linalg.norm(a + t[:, None] * ab - p, axis=1)
        i = int(np.argmin(d))
        return float((self._s[i] + t[i] * (self._s[i + 1] - self._s[i])) / self.laenge), float(d[i])


def _abstand_linienzug(p: np.ndarray, linie: np.ndarray, halb: int = 40) -> np.ndarray:
    """Abstand jedes Punkts ``p[i]`` zum geschlossenen Linienzug ``linie`` in der Nähe derselben Nummer ``i``
    (gleiche Punktzahl): Teile der Strecke, die nebenan liegen, zählen nicht."""
    n = len(linie)
    idx = (np.arange(n)[:, None] + np.arange(-halb, halb)[None]) % n
    a, b = linie[idx], linie[(idx + 1) % n]
    ab = b - a
    t = np.clip(((p[:, None] - a) * ab).sum(2) / np.maximum((ab * ab).sum(2), 1e-12), 0.0, 1.0)
    return np.linalg.norm(a + t[..., None] * ab - p[:, None], axis=2).min(1)


# =============================================================================== Ränder
def _rand_index(S: np.ndarray, luecke: int = 2) -> np.ndarray:
    """Erste Stelle je Zeile, an der die Fahrbahn endet (Lücken bis ``luecke`` Proben zählen nicht); −1 = beginnt nicht."""
    zu = S.copy()
    for k in range(1, luecke + 1):                             # kleine Lücken schließen
        for j in range(1, k + 1):
            v = np.zeros_like(S)
            v[:, j:-(k + 1 - j)] = S[:, :-(k + 1)] & S[:, k + 1:]
            zu |= v
    beginn = np.where(zu.any(1), zu.argmax(1), -1)
    ende = np.full(len(S), S.shape[1])
    i = np.arange(S.shape[1])[None]
    danach = ~zu & (i > beginn[:, None])
    hat = danach.any(1)
    ende[hat] = danach.argmax(1)[hat]
    return np.where((beginn < 0) | (beginn > 4.0 / RAND_SCHRITT_M), -1, ende)


def raender_saeubern(l: np.ndarray, r: np.ndarray, ki_l, ki_r, ds: float) -> Tuple[np.ndarray, np.ndarray, dict]:
    """Gemessene Abstände zum linken/rechten Rand (NaN = nicht gemessen) robust machen.

    Einmündungen, Boxenein- und -ausfahrten und Auslauf aus demselben Asphalt öffnen den Rand; dort hilft zuerst die Angabe
    der KI-Linie, sonst gilt die Breite der Umgebung und der Rand, der sich weniger ändert."""
    l, r = l.copy(), r.copy()
    n, info = len(l), {}
    if ki_l is not None:
        b = ki_l + ki_r
        m = float(np.median(b))
        brauchbar = (b > 0.6 * m) & (b < 1.5 * m)
        for w, k in ((l, ki_l), (r, ki_r)):
            weit = brauchbar & (np.nan_to_num(w, nan=1e9) > k + RAND_UEBER_KI_M)
            w[weit] = k[weit]
        fehlt = brauchbar & (l + r < 0.6 * m)                  # Flicken, Linien: Fahrbahn zu früh zu Ende
        l[fehlt], r[fehlt] = ki_l[fehlt], ki_r[fehlt]
        info["ki_ausreisser"] = int((~brauchbar).sum())
    b = l + r
    if not np.isfinite(b).any():
        return l, r, info
    ueblich = _fuellen(_median(b, max(2, int(BREITE_FENSTER_M / 2 / ds))))
    ueblich = np.minimum(ueblich, 1.6 * float(np.nanmedian(b)))
    schlecht = ~np.isfinite(b) | (b > BREITE_BIS * ueblich) | (b < BREITE_VON * ueblich)
    # Übergänge zur Öffnung gehören dazu (der Rand läuft schräg weg)
    saum = max(1, int(round(4.0 / ds)))
    schlecht = np.any([np.roll(schlecht, k) for k in range(-saum, saum + 1)], axis=0)
    if schlecht.all():
        schlecht = ~np.isfinite(b)
    li, ri = _fuellen(np.where(schlecht, np.nan, l)), _fuellen(np.where(schlecht, np.nan, r))
    dl, dr = np.abs(np.nan_to_num(l, nan=1e9) - li), np.abs(np.nan_to_num(r, nan=1e9) - ri)
    halb = 0.25 * ueblich
    links_gut = schlecht & (dl <= dr) & (dl < halb)
    rechts_gut = schlecht & (dr < dl) & (dr < halb)
    neu_l = np.where(schlecht, li, l)
    neu_r = np.where(schlecht, ri, r)
    neu_l = np.where(links_gut, l, np.where(rechts_gut, np.maximum(ueblich - r, 0.2 * ueblich), neu_l))
    neu_r = np.where(rechts_gut, r, np.where(links_gut, np.maximum(ueblich - l, 0.2 * ueblich), neu_r))
    info["ergaenzt_anteil"] = round(float(schlecht.mean()), 3)
    k = max(1, int(round(3.0 / ds)))
    return (_glatt(_median(neu_l, k), 3.0, ds), _glatt(_median(neu_r, k), 3.0, ds), info)


# =============================================================================== Leitlinie ohne KI-Linie
def _rastern(P: np.ndarray, lo, form, zelle: float) -> np.ndarray:
    """Zellen (Mittelpunkte), die von Dreiecken (n, 3, 3) bedeckt sind."""
    maske = np.zeros(form, bool)
    for a in range(0, len(P), 200000):
        q = (P[a:a + 200000][:, :, (0, 2)].astype(float) - lo) / zelle - 0.5
        i0 = np.clip(np.ceil(q.min(1) - 1e-9), 0, None).astype(np.int64)
        i1 = np.minimum(np.floor(q.max(1) + 1e-9).astype(np.int64), np.array(form) - 1)
        n = np.maximum(i1 - i0 + 1, 0)
        zahl = n[:, 0] * n[:, 1]
        tri = np.repeat(np.arange(len(q)), zahl)
        off = np.arange(int(zahl.sum())) - np.repeat(np.cumsum(zahl) - zahl, zahl)
        x, z = i0[tri, 0] + off // np.maximum(n[tri, 1], 1), i0[tri, 1] + off % np.maximum(n[tri, 1], 1)
        A, B, C = q[tri, 0], q[tri, 1], q[tri, 2]
        d = (B[:, 1] - C[:, 1]) * (A[:, 0] - C[:, 0]) + (C[:, 0] - B[:, 0]) * (A[:, 1] - C[:, 1])
        with np.errstate(divide="ignore", invalid="ignore"):
            l1 = ((B[:, 1] - C[:, 1]) * (x - C[:, 0]) + (C[:, 0] - B[:, 0]) * (z - C[:, 1])) / d
            l2 = ((C[:, 1] - A[:, 1]) * (x - C[:, 0]) + (A[:, 0] - C[:, 0]) * (z - C[:, 1])) / d
        ok = (np.abs(d) > 1e-12) & (l1 >= -1e-9) & (l2 >= -1e-9) & (l1 + l2 <= 1 + 1e-9)
        maske[x[ok], z[ok]] = True
    return maske


def _randabstand(maske: np.ndarray, grenze: int) -> np.ndarray:
    """Abstand (Zellen) jeder Fahrbahnzelle zum Rand, durch wiederholtes Abtragen."""
    d, m = np.zeros(maske.shape, np.float32), np.pad(maske, 1)
    for _ in range(grenze):
        if not m.any():
            break
        d += m[1:-1, 1:-1]
        innen = m[1:-1, 1:-1] & m[2:, 1:-1] & m[:-2, 1:-1] & m[1:-1, 2:] & m[1:-1, :-2]
        m = np.pad(innen, 1)
    return d


def _weg(kosten: np.ndarray, start, ziel) -> Optional[List[Tuple[int, int]]]:
    """Billigster Weg über die 8 Nachbarn (A*, Luftlinie als Schätzung); ``inf`` = gesperrt; None = kein Weg."""
    form = kosten.shape
    breite = form[1]
    k = kosten.ravel()
    s, z = start[0] * breite + start[1], ziel[0] * breite + ziel[1]
    dist, vor = {s: 0.0}, {}
    fertig = set()
    heap = [(math.hypot(start[0] - ziel[0], start[1] - ziel[1]), s)]
    nachbarn = [(di * breite + dj, di, dj, math.hypot(di, dj)) for di in (-1, 0, 1) for dj in (-1, 0, 1) if di or dj]
    while heap:
        _f, v = heapq.heappop(heap)
        if v == z:
            weg = [v]
            while v in vor:
                v = vor[v]
                weg.append(v)
            return [divmod(w, breite) for w in reversed(weg)]
        if v in fertig:
            continue
        fertig.add(v)
        i, j = divmod(v, breite)
        dv, kv = dist[v], k[v]
        for d, di, dj, laenge in nachbarn:
            if not (0 <= i + di < form[0] and 0 <= j + dj < breite):
                continue
            w = v + d
            kw = k[w]
            if kw == math.inf or w in fertig:
                continue
            neu = dv + 0.5 * (kv + kw) * laenge
            if neu < dist.get(w, math.inf):
                dist[w], vor[w] = neu, v
                heapq.heappush(heap, (neu + math.hypot(i + di - ziel[0], j + dj - ziel[1]), w))
    return None


def leitlinie_aus_fahrbahn(ph: F.Fahrphysik, hilfen: Dict[str, np.ndarray], ziel: float = 1.0) -> Tuple[np.ndarray, dict]:
    """Eine Runde über die Fahrbahnnetze, wenn die KI-Linie fehlt: (Punkte N×3, Info).

    Start und Richtung kommen aus den Hilfspunkten des Streckenmodells (``AC_TIME_0_L/R``, ``AC_START_0``). Die Fahrbahn ist
    das Material unter der Startlinie; quer über die Startlinie ist gesperrt, also führt der billigste Weg einmal herum.
    ``ziel``: Größe, in der die Strecke übernommen wird (nur für die Mindestlänge)."""
    def lage(name):
        return hilfen.get(name)
    a, b = lage("AC_TIME_0_L"), lage("AC_TIME_0_R")
    start = lage("AC_START_0") if lage("AC_START_0") is not None else lage("AC_HOTLAP_START_0")
    if start is None and (a is None or b is None):
        raise ImportFehler("This track has no AI line (ai/fast_lane.ai) and no start markers, so its route cannot be found. "
                           "Tracks need an AI line for this import.")
    mitte = (a[3, :3] + b[3, :3]) / 2.0 if a is not None and b is not None else start[3, :3]
    if start is not None:
        vor = start[2, (0, 2)]                                 # Startplätze blicken mit +z in Fahrtrichtung
    else:                                                      # Zeitlinie: links nach rechts, um 90° gedreht
        lr = b[3, (0, 2)] - a[3, (0, 2)]
        vor = np.array([lr[1], -lr[0]])
    vor = vor / max(np.linalg.norm(vor), 1e-9)
    quer = np.array([-vor[1], vor[0]])
    # Fahrbahn = Material unter der Startlinie (Proben ±4 m quer, 2 … 10 m davor)
    pr = np.array([mitte[[0, 2]] + quer * q + vor * w for q in np.arange(-4.0, 4.1, 1.0) for w in (2.0, 6.0, 10.0)])
    g, h = ph.proben(pr[:, 0], pr[:, 1], np.full(len(pr), float(mitte[1])), hoch=3.0, tief=10.0)
    klassen = ph.klassen
    kandidaten = [i for i in g if klassen[i] in (F.STRASSE, F.ASPHALT, F.BOX)]
    if not kandidaten:
        raise ImportFehler("This track has no AI line (ai/fast_lane.ai) and there is no road at the start line, so its route "
                           "cannot be found. Tracks need an AI line for this import.")
    haupt = max(set(kandidaten), key=kandidaten.count)
    material = ph.gruppen[haupt].material
    gruppen = [i for i, gr in enumerate(ph.gruppen) if gr.material == material and gr.klasse == ph.gruppen[haupt].klasse]
    breite_start = 2.0
    qs = np.arange(0.0, 20.0, 0.5)
    for vorz in (1, -1):
        p = mitte[[0, 2]] + vor * 4.0 + vorz * quer * qs[:, None]
        gg, _h = ph.proben(p[:, 0], p[:, 1], np.full(len(p), float(mitte[1])), hoch=3.0, tief=10.0)
        nein = ~np.isin(gg, gruppen)
        breite_start = max(breite_start, qs[int(nein.argmax())] if nein.any() else 20.0)
    P = ph.P[np.isin(ph.g, gruppen)]
    kerbs = ph.P[klassen[ph.g] == F.RANDSTEIN]                 # Randsteine liegen oft in der Fahrbahn
    lo = P[:, :, (0, 2)].min((0, 1)).astype(float) - 6.0
    hi = P[:, :, (0, 2)].max((0, 1)).astype(float) + 6.0
    zelle = max(1.0, math.sqrt(float(np.prod(hi - lo)) / 9e6))
    form = tuple(int(v) for v in np.ceil((hi - lo) / zelle).astype(int))
    maske = _rastern(P, lo, form, zelle)
    nah = _randabstand(~maske, int(math.ceil(3.0 / zelle))) if len(kerbs) else None
    if nah is not None:
        maske |= _rastern(kerbs, lo, form, zelle) & (nah > 0) & (nah < 3.0 / zelle)
    abstand = _randabstand(maske, int(math.ceil(20.0 / zelle)))
    halb = max(1.5, min(breite_start, float(np.median(abstand[maske])) * 2.0 * zelle) / zelle)
    kosten = np.where(maske, 1.0 + 3.0 * (1.0 - np.minimum(abstand / halb, 1.0)), np.inf)
    X = lo[0] + (np.arange(form[0]) + 0.5) * zelle
    Z = lo[1] + (np.arange(form[1]) + 0.5) * zelle
    dx, dz = X[:, None] - mitte[0], Z[None, :] - mitte[2]
    laengs, seitlich = dx * vor[0] + dz * vor[1], dx * quer[0] + dz * quer[1]
    kosten[(np.abs(laengs) < 1.5 * zelle) & (np.abs(seitlich) < breite_start + 8.0)] = np.inf      # Sperre: Startlinie

    def zelle_bei(punkt, radius_m=6.0):
        """Fahrbahnzelle nahe am Punkt mit dem größten Randabstand."""
        i, j = (int(v) for v in np.floor((np.asarray(punkt, float) - lo) / zelle))
        r = int(math.ceil(radius_m / zelle))
        i0, j0 = max(0, i - r), max(0, j - r)
        f = np.where(np.isfinite(kosten[i0:i + r + 1, j0:j + r + 1]), abstand[i0:i + r + 1, j0:j + r + 1], 0.0)
        if not f.size or f.max() <= 0:
            return None
        a_, b_ = np.unravel_index(int(np.argmax(f)), f.shape)
        return i0 + int(a_), j0 + int(b_)
    versatz = 1.5 * zelle + 4.0
    ziele = [zelle_bei(mitte[[0, 2]] + vor * versatz, 3.0)]
    for i in range(1, 10):
        l_, r_ = lage("AC_TIME_%d_L" % i), lage("AC_TIME_%d_R" % i)
        if l_ is None or r_ is None:
            break
        z = zelle_bei((l_[3, [0, 2]] + r_[3, [0, 2]]) / 2.0)
        if z is not None:
            ziele.append(z)
    ziele.append(zelle_bei(mitte[[0, 2]] - vor * versatz, 3.0))
    if ziele[0] is None or ziele[-1] is None:
        ziele = []
    weg: List[Tuple[int, int]] = []
    for von, nach in zip(ziele[:-1], ziele[1:]):
        teil = _weg(kosten, von, nach)
        if teil is None:
            weg = []
            break
        weg += teil[1 if weg else 0:]
    if not weg:
        raise ImportFehler("This track has no AI line (ai/fast_lane.ai) and its road does not form a closed circuit from the "
                           "start line. Tracks need an AI line for this import.")
    w = np.array(weg)
    doppelt = 1.0 - len(np.unique(w[:, 0] * form[1] + w[:, 1])) / len(w)
    xz = np.column_stack([X[w[:, 0]], Z[w[:, 1]]])
    xz, = _gleichmaessig(xz, 1.0)
    xz = np.column_stack([_glatt_treu(xz[:, 0], 6.0, 1.0), _glatt_treu(xz[:, 1], 6.0, 1.0)])      # Treppen des Rasters
    # Höhe entlang des Wegs mitnehmen (Berg- und Talbahnen: immer nahe der letzten Höhe suchen)
    y, hoehe = np.empty(len(xz)), float(mitte[1])
    for i in range(0, len(xz), 50):
        s = slice(i, min(i + 50, len(xz)))
        _g, h = ph.proben(xz[s, 0], xz[s, 1], np.full(len(xz[s]), hoehe), hoch=8.0, tief=15.0)
        ok = np.isfinite(h)
        y[s] = h
        hoehe = float(h[ok][-1]) if ok.any() else hoehe
    y = _fuellen(y)
    L = float(_laengen(xz).sum())
    info = {"material": material, "zelle_m": round(zelle, 2), "laenge_m": round(L, 1), "doppelt_anteil": round(doppelt, 3)}
    if L * ziel < MIN_LAENGE_M or doppelt > 0.05:
        raise ImportFehler("This track has no AI line (ai/fast_lane.ai) and its road does not form a closed circuit from the "
                           "start line. Tracks need an AI line for this import.")
    return np.column_stack([xz[:, 0], y, xz[:, 1]]), info


# =============================================================================== Strecke
def _zusammenhaengend(wand: np.ndarray, gruppe: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Abstand und Gruppe der ersten Mauer je Station (NaN = keine) ohne vereinzelte Treffer: Von den vier Nachbarstationen
    müssen drei dieselbe Mauer treffen (sie darf bis 35° zur Strecke laufen). Einzelne Lücken in einer Mauer werden
    geschlossen, mit der Gruppe der Nachbarstation."""
    n = len(wand)
    nachbar = np.zeros(n, int)
    for k in (-2, -1, 1, 2):
        with np.errstate(invalid="ignore"):
            nachbar += np.abs(np.roll(wand, k) - wand) <= 3.5 * abs(k)
    aus = np.where(np.isfinite(wand) & (nachbar >= 3), wand, np.nan)
    vor, nach = np.roll(aus, 1), np.roll(aus, -1)
    with np.errstate(invalid="ignore"):
        luecke = ~np.isfinite(aus) & (np.abs(vor - nach) <= 3.5)
    return np.where(luecke, (vor + nach) / 2.0, aus), np.where(luecke, np.roll(gruppe, 1), gruppe)


def _barriere_abschnitte(abstand: np.ndarray, art: List[str], seite: str, L: float) -> List[dict]:
    """Abschnitte mit ``barriere_abstand`` und ``barriere_art`` bzw. ``barriere: false``: neuer Abschnitt, sobald der Abstand
    vom bisherigen Median abweicht (nah genau, fern gröber) oder die Art wechselt; mindestens ``BARRIERE_STATIONEN`` lang."""
    n, schritt = len(abstand), L / len(abstand)
    laeufe: List[list] = []                                         # [Beginn, Ende, Art]
    for i in range(n):
        if laeufe and art[i] == laeufe[-1][2]:
            m = float(np.median(abstand[laeufe[-1][0]:laeufe[-1][1]]))
            if abs(abstand[i] - m) <= 0.35 + 0.08 * m:
                laeufe[-1][1] = i + 1
                continue
        laeufe.append([i, i + 1, art[i]])
    wert = lambda q: float(np.median(abstand[q[0]:q[1]]))           # noqa: E731
    while len(laeufe) > 1:                                          # zu kurze gehen im ähnlicheren Nachbarn auf
        k = min(range(len(laeufe)), key=lambda j: laeufe[j][1] - laeufe[j][0])
        if laeufe[k][1] - laeufe[k][0] >= BARRIERE_STATIONEN:
            break
        nb = [j for j in (k - 1, k + 1) if 0 <= j < len(laeufe)]
        z = min(nb, key=lambda j: (laeufe[j][2] != laeufe[k][2], abs(wert(laeufe[j]) - wert(laeufe[k]))))
        laeufe[z][0], laeufe[z][1] = min(laeufe[z][0], laeufe[k][0]), max(laeufe[z][1], laeufe[k][1])
        del laeufe[k]
    aus: List[dict] = []
    for q in laeufe:
        m = wert(q)
        stufe = 0.5 if m < 8.0 else 1.0 if m < 20.0 else 2.0
        m = max(0.5, round(round(m / stufe) * stufe, 1))
        if aus and aus[-1]["_a"] == (m, q[2]):
            aus[-1]["bis_s"] = round(min(q[1] * schritt, L), 1)
            continue
        ab = {"von_s": round(q[0] * schritt, 1), "bis_s": round(min(q[1] * schritt, L), 1), "seite": seite, "barriere_abstand": m,
              "_a": (m, q[2])}
        if q[2] == "keine":
            ab["barriere"] = False
        elif q[2] != "mauer":
            ab["barriere_art"] = q[2]
        aus.append(ab)
    for ab in aus:
        del ab["_a"]
    return aus


def _rand_neigungen(h: np.ndarray, weg: np.ndarray, barriere: np.ndarray, seite: str, L: float) -> List[dict]:
    """Abschnitte mit ``rand_neigung`` (Grad, positiv = steigt nach außen) aus den Höhen quer neben der Fahrbahn.

    Ausgleichsgerade über die ersten ``RAND_NEIGUNG_BREITE_M`` bzw. bis zur Barriere; ohne sie wäre der Streifen neben der
    Fahrbahn überall waagerecht, am Hang entstünde dahinter eine Stufe zum Gelände."""
    n = len(h)
    m = (weg <= RAND_NEIGUNG_BREITE_M) & (weg[None] < np.maximum(barriere - 0.5, 0.0)[:, None]) & np.isfinite(h)
    zahl = m.sum(1)
    with np.errstate(divide="ignore", invalid="ignore"):
        mx, mh = np.where(m, weg, 0.0).sum(1) / zahl, np.where(m, h, 0.0).sum(1) / zahl
        dx, dh = np.where(m, weg[None] - mx[:, None], 0.0), np.where(m, h - mh[:, None], 0.0)
        grad = np.degrees(np.arctan((dx * dh).sum(1) / (dx * dx).sum(1)))
    grad = np.nan_to_num(_median(np.where(zahl >= 6, grad, np.nan), 4))
    grad = np.clip(np.round(grad), -RAND_NEIGUNG_MAX_GRAD, RAND_NEIGUNG_MAX_GRAD)
    grad = np.where(np.abs(grad) < RAND_NEIGUNG_AB_GRAD, 0.0, grad)
    schritt, kurz = L / n, max(1, int(round(RAND_NEIGUNG_ABSCHNITT_M / (L / n))))
    laeufe: List[list] = []                                        # [Beginn, Winkel, Ende]; zu kurze gehen im Vorgänger auf
    for i, w in enumerate(grad):
        if laeufe and laeufe[-1][1] == w:
            laeufe[-1][2] = i + 1
        else:
            laeufe.append([i, float(w), i + 1])
    fertig: List[list] = []
    for lauf in laeufe:
        if fertig and (lauf[2] - lauf[0] < kurz or fertig[-1][1] == lauf[1]):
            fertig[-1][2] = lauf[2]
        else:
            fertig.append(lauf)
    return [{"von_s": round(a * schritt, 1), "bis_s": round(min(b * schritt, L), 1), "seite": seite, "rand_neigung": w}
            for a, w, b in fertig if w]


class AcStrecke:
    """Ein Layout einer Assetto-Corsa-Strecke; hält Fahrphysik und Mittellinie für Definition, Gelände und Kulisse."""

    def __init__(self, layout: D.Layout, protokoll: Optional[Callable[[str], None]] = None, ziel: float = 1.0):
        self.layout = layout
        self.ziel = ziel                     # Größe, in der die am Original gemessene Strecke gebraucht wird (Mindestlänge)
        self.log = protokoll or (lambda *_: None)
        self.hinweise: List[str] = []
        self.info: dict = {"name": layout.name, "autor": layout.autor, "layout": layout.kennung}
        self.physik: Optional[F.Fahrphysik] = None
        self.hilfen: Dict[str, np.ndarray] = {}
        self.xz = self.y = self.links = self.rechts = self.quer = None      # Mittellinie, Abstand ds
        self.ds = DS_M
        self.ki_anfang = 0.0                 # Fortschritt der Mittellinie am ersten Punkt der KI-Linie (für DRS)
        try:
            if layout.groesse != 1.0:
                self._linie_vom_original()
            else:
                self._linie_bestimmen()
        except (D.AcFehler, F.AcFehler) as e:
            raise ImportFehler(str(e))

    # ------------------------------------------------------------------ Leitlinie und Fahrphysik
    def _linie_vom_original(self) -> None:
        """Andere Größe: Mitte, Ränder, Höhen und Querneigung am Original messen und danach vergrößern (28.12.2026). Fenster und
        Glättung der Messung sind Meter und passen nur zur echten Größe: Auf der vergrößerten Fahrphysik gemessen lag die Mitte
        bei 200 % bis zu 9 m daneben, und der kleinste Radius halbierte sich (Honjo, Velopark)."""
        g = self.layout.groesse
        vorbild = AcStrecke(dataclasses.replace(self.layout, groesse=1.0), self.log, g)
        self.info, self.hinweise = dict(vorbild.info, groesse=g), vorbild.hinweise
        self.xz, self.y, self.links, self.rechts, self.quer = _gleichmaessig(
            vorbild.xz * g, DS_M, vorbild.y * g, vorbild.links * g, vorbild.rechts * g, vorbild.quer)
        self.ds, self.ki_anfang = float(_laengen(self.xz).mean()), vorbild.ki_anfang
        self.physik, self.hilfen = F.laden(self.layout, F.Nahbereich(np.vstack([self.xz, self.xz[:1]]), BEREICH_M), protokoll=self.log)
        self._runde_festlegen()                                    # beginnt schon an der Ziellinie

    def _linie_bestimmen(self) -> None:
        lay = self.layout
        ki = D.ki_linie(lay.ki_linie) if lay.ki_linie else None
        if any(abs(w) > 1e-3 for m in lay.modelle for w in m.drehung):
            self.hinweise.append("Some model parts of this track are rotated in models.ini; the import ignores the rotation.")
        if ki is not None:
            p, ki_l, ki_r = self._ki_schliessen(ki)
            xz, y, *seiten = _gleichmaessig(p[:, (0, 2)], DS_M, p[:, 1], *([ki_l, ki_r] if ki_l is not None else []))
            ki_l, ki_r = seiten if seiten else (None, None)
            self.physik, self.hilfen = F.laden(lay, F.Nahbereich(np.vstack([xz, xz[:1]]), BEREICH_M), protokoll=self.log)
            self.info["leitlinie"] = "ki"
        else:
            if not lay.modelle:
                raise ImportFehler("This track has neither an AI line (ai/fast_lane.ai) nor a model.")
            ganz, self.hilfen = F.laden(lay, klassen=(F.STRASSE, F.ASPHALT, F.BOX, F.RANDSTEIN), protokoll=self.log)
            p, info = leitlinie_aus_fahrbahn(ganz, self.hilfen, self.ziel)
            self.info["leitlinie"], self.info["fahrbahn"] = "fahrbahn", info
            self.hinweise.append("The track has no AI line (ai/fast_lane.ai): the route was read from the road surface, "
                                 "starting at the start line. Please check that it takes the right roads.")
            xz, y = _gleichmaessig(p[:, (0, 2)], DS_M, p[:, 1])
            ki_l = ki_r = None
            self.physik, self.hilfen = F.laden(lay, F.Nahbereich(np.vstack([xz, xz[:1]]), BEREICH_M), protokoll=self.log)
        hat_strasse = any(g.klasse in (F.STRASSE, F.ASPHALT) for g in self.physik.gruppen)
        self.info["fahrphysik"] = bool(hat_strasse)
        if hat_strasse:
            self._mitte_messen(xz, y, ki_l, ki_r)
        elif ki_l is not None:
            self._mitte_aus_seiten(xz, y, ki_l, ki_r)
        else:
            self.hinweise.append("Neither the AI line nor the model tells the track width: 12 m assumed.")
            self._mitte_aus_seiten(xz, y, np.full(len(xz), 6.0), np.full(len(xz), 6.0))
        self._anfang_auf_ziel(xz[0])

    def _ki_schliessen(self, ki: D.KiLinie):
        """Runde schließen: Überlappung am Ende abschneiden, Punkt-zu-Punkt-Strecken ablehnen."""
        p, l, r = ki.punkte, ki.links, ki.rechts
        n = len(p)
        ab = int(0.9 * n)
        ende = ab + int(np.argmin(np.linalg.norm(p[ab:, (0, 2)] - p[0, (0, 2)], axis=1)))
        p = p[:ende + 1]
        l, r = (l[:ende + 1], r[:ende + 1]) if l is not None else (None, None)
        L = float(np.linalg.norm(np.diff(p[:, (0, 2)], axis=0), axis=1).sum())
        luecke = float(np.linalg.norm(p[-1, (0, 2)] - p[0, (0, 2)]))
        if luecke > max(LUECKE_MAX_M, LUECKE_MAX_ANTEIL * L):
            raise ImportFehler("%s is not a circuit: start and end of the AI line are %.0f m apart. Only closed circuits can "
                               "be imported." % (self.layout.name, luecke))
        if (L + luecke) * self.ziel < MIN_LAENGE_M:
            raise ImportFehler("%s is only %.0f m long, that is too short for a Formula 1 track (at least %.0f m)."
                               % (self.layout.name, (L + luecke) * self.ziel, MIN_LAENGE_M))
        if len(p) > 1 and luecke < 1e-3:
            p = p[:-1]
            l, r = (l[:-1], r[:-1]) if l is not None else (None, None)
        return p, l, r

    # ------------------------------------------------------------------ Ränder und Mitte
    def _querschnitte(self, xz, y, nl, q) -> Tuple[np.ndarray, np.ndarray]:
        """(Gruppe, Höhe) an ``q`` m links (positiv) jeder Station, N × len(q)."""
        X = xz[:, None, 0] + q[None] * nl[:, None, 0]
        Z = xz[:, None, 1] + q[None] * nl[:, None, 1]
        g, h = self.physik.proben(X.ravel(), Z.ravel(), np.repeat(y, len(q)), hoch=2.0, tief=6.0)
        return g.reshape(X.shape), h.reshape(X.shape)

    def _fahrbahngruppen(self, g_mitte: np.ndarray) -> np.ndarray:
        """Wahr je Gruppe (letzter Eintrag: kein Boden), wenn sie Fahrbahn ist: Klasse ``strasse`` oder Asphalt, der oft unter
        der Leitlinie liegt (eigene Materialien, Zuordnung über Namen irrt sich)."""
        klassen = self.physik.klassen
        ja = klassen == F.STRASSE
        zahl = np.bincount(np.where(g_mitte < 0, len(klassen) - 1, g_mitte), minlength=len(klassen))
        for i, k in enumerate(klassen[:-1]):
            if k in (F.ASPHALT, F.BOX) and zahl[i] >= 0.03 * len(g_mitte):
                ja[i] = True
        if self.info.get("leitlinie") == "fahrbahn":           # ohne KI-Linie trennt nur das Material Fahrbahn und Auslauf
            material = self.info["fahrbahn"]["material"]
            ja = np.array([k and self.physik.gruppen[i].material == material for i, k in enumerate(ja[:-1])] + [False])
        return ja

    def _mitte_messen(self, xz, y, ki_l, ki_r) -> None:
        q = np.arange(0.0, RAND_WEITE_M + 1e-6, RAND_SCHRITT_M)
        for runde in range(2):
            ds = float(_laengen(xz).mean())
            nl = _links(_tangenten(xz))
            gl, hl = self._querschnitte(xz, y, nl, q)
            gr, _hr = self._querschnitte(xz, y, -nl, q)
            ja = self._fahrbahngruppen(gl[:, 0])
            il, ir = _rand_index(ja[gl]), _rand_index(ja[gr])
            ok = (il >= 0) & (ir >= 0)
            l = np.where(ok, (il - 0.5) * RAND_SCHRITT_M, np.nan)
            r = np.where(ok, (ir - 0.5) * RAND_SCHRITT_M, np.nan)
            if ki_l is None:                                   # keine Angabe: sehr breite Flächen sind nicht die Fahrbahn
                l, r = np.where(l > RAND_MAX_M, np.nan, l), np.where(r > RAND_MAX_M, np.nan, r)
            if not np.isfinite(l).any() and ki_l is None:
                raise ImportFehler("The width of the road cannot be read from the model.")
            if runde == 0:
                self.info["rand_gemessen_anteil"] = round(float(ok.mean()), 3)
            l, r, info = raender_saeubern(l, r, ki_l, ki_r, ds)
            self.info["raender"] = info
            h = _fuellen(hl[:, 0])
            y = np.where(np.isfinite(h), h, y)
            xz, y, ki_l, ki_r = self._mitte_setzen(xz, y, nl, l, r, ki_l, ki_r)
        self._querneigung_messen()

    def _mitte_aus_seiten(self, xz, y, l, r) -> None:
        nl = _links(_tangenten(xz))
        l, r, info = raender_saeubern(np.minimum(l, RAND_MAX_M), np.minimum(r, RAND_MAX_M), None, None, DS_M)
        self.info["raender"] = info
        self._mitte_setzen(xz, y, nl, l, r, None, None)
        self.quer = np.zeros(len(self.xz))

    def _mitte_setzen(self, xz, y, nl, l, r, ki_l, ki_r):
        """Neue Mittellinie zwischen den Rändern; ``self.xz/y/links/rechts`` und die Werte für eine weitere Messung."""
        links, rechts = xz + nl * l[:, None], xz - nl * r[:, None]
        mitte = (links + rechts) / 2.0
        ds = float(_laengen(xz).mean())
        mitte = np.column_stack([_glatt_treu(mitte[:, 0], 6.0, ds), _glatt_treu(mitte[:, 1], 6.0, ds)])
        wl, wr = _abstand_linienzug(mitte, links), _abstand_linienzug(mitte, rechts)
        # Randangaben der KI-Linie auf die neue Mitte umrechnen (für die nächste Messung)
        spalten = [y, wl, wr]
        if ki_l is not None:
            shift = ((mitte - xz) * nl).sum(1)
            spalten += [np.maximum(ki_l - shift, 0.5), np.maximum(ki_r + shift, 0.5)]
        mitte, y, wl, wr, *ki = _gleichmaessig(mitte, DS_M, *spalten)
        self.ds = float(_laengen(mitte).mean())
        self.xz, self.y = mitte, _glatt(y, 5.0, self.ds)
        self.links, self.rechts = _glatt(wl, 3.0, self.ds), _glatt(wr, 3.0, self.ds)
        return (self.xz, self.y) + (tuple(ki) if ki else (None, None))

    def _querneigung_messen(self) -> None:
        """Querneigung (Grad, positiv = links höher) aus den Höhen quer zur Fahrbahn; dazu die Höhe der Mitte."""
        nl = _links(_tangenten(self.xz))
        teil = np.linspace(-0.85, 0.85, 9)
        b = np.where(teil[None] > 0, self.links[:, None], self.rechts[:, None])
        d = teil[None] * b
        X = self.xz[:, None, 0] + d * nl[:, None, 0]
        Z = self.xz[:, None, 1] + d * nl[:, None, 1]
        _g, h = self.physik.proben(X.ravel(), Z.ravel(), np.repeat(self.y, len(teil)), hoch=2.5, tief=2.5)
        h = h.reshape(d.shape)
        ok = np.isfinite(h)
        n = ok.sum(1)
        with np.errstate(divide="ignore", invalid="ignore"):
            md, mh = np.where(ok, d, 0).sum(1) / n, np.where(ok, h, 0).sum(1) / n
            dd, dh = np.where(ok, d - md[:, None], 0), np.where(ok, h - mh[:, None], 0)
            m = (dd * dh).sum(1) / (dd * dd).sum(1)
        m = _fuellen(np.where(n >= 5, m, np.nan))
        self.quer = np.degrees(np.arctan(_glatt(np.nan_to_num(m), 6.0, self.ds)))
        mitte = _fuellen(np.where(n >= 5, mh - m * md, np.nan))
        if np.isfinite(mitte).all():
            self.y = _glatt(mitte, 5.0, self.ds)

    def _anfang_auf_ziel(self, ki_start) -> None:
        """Stationen so drehen, dass die Runde an der Ziellinie beginnt."""
        linie = Linie(np.column_stack([self.xz[:, 0], self.y, self.xz[:, 1]]), True)
        f_ki = linie.fortschritt_von((ki_start[0], 0.0, ki_start[1]))[0]
        f = f_ki
        a, b = self.hilfen.get("AC_TIME_0_L"), self.hilfen.get("AC_TIME_0_R")
        halb = float(np.max(self.links + self.rechts))
        if a is not None and b is not None:
            m = (a[3, :3] + b[3, :3]) / 2.0
            f0, d0 = linie.fortschritt_von(m)
            if d0 < halb + 10.0:
                f = f0
        k = int(round(f * len(self.xz))) % len(self.xz)
        self.xz, self.y, self.links, self.rechts, self.quer = (np.roll(w, -k, axis=0) for w in (
            self.xz, self.y, self.links, self.rechts, self.quer))
        self.ki_anfang = (f_ki - k / len(self.xz)) % 1.0
        self._runde_festlegen()

    def _runde_festlegen(self) -> None:
        self.haupt = Linie(np.column_stack([self.xz[:, 0], self.y, self.xz[:, 1]]), True)
        # Höhenbezug: Ziellinie auf 0 (Modelle liegen beliebig hoch, z. B. 300 m über dem Meer)
        self.hoehe_0 = float(self.y[0])

    # ------------------------------------------------------------------ Definition
    def definition(self, einpassen: bool = False, punktabstand_m: Optional[float] = None, rennlogik: bool = True,
                   seitenraum: bool = True) -> dict:
        """Rohdefinition im Format des Spielstrecken-Imports (``importe.spielstrecke``)."""
        lay = self.layout
        xz, y = self.xz, self.y - self.hoehe_0
        links, rechts, eng = spielimport.breiten_begrenzen(xz, self.links, self.rechts)
        grad = np.clip(self.quer, -spielimport.QUERNEIGUNG_MAX_GRAD, spielimport.QUERNEIGUNG_MAX_GRAD)
        grad = np.where(np.abs(grad) < spielimport.QUERNEIGUNG_AB_GRAD, 0.0, np.round(grad, 2))
        abstand = punktabstand_m or PUNKTABSTAND_M
        xzp, yp, lp, rp, gp = _ausduennen(xz, abstand, y, links, rechts, grad)
        hinweise = list(self.hinweise)
        if eng:
            hinweise.append("Track width limited at %d points in tight corners to %.0f %% of the radius (otherwise the edge "
                            "folds)." % (eng, 100 * spielimport.RADIUS_ANTEIL))
        breite = float(np.median(self.links + self.rechts))
        self.info["breite_m"] = round(breite, 1)
        if breite < SCHMAL_M:
            hinweise.append("The track is only %.1f m wide (Formula 1 tracks: at least 12 m). Racing side by side will be tight; "
                            "import it again with size %.0f %% to widen it to about 12 m." % (
                                breite, math.ceil(12.0 / breite * lay.groesse * 20.0) * 5.0))
        laenge = self.haupt.laenge / lay.groesse
        if lay.laenge_m and abs(laenge / lay.laenge_m - 1.0) > 0.12:
            hinweise.append("The imported lap is %.0f m long, the author states %.0f m. Please check the route."
                            % (laenge, lay.laenge_m))

        def bauen(rand_m):
            d = _definition(lay.name, "Imported from Assetto Corsa: %s%s." % (
                lay.name, ", track by %s" % lay.autor if lay.autor else ""), xzp, yp, lp, rp,
                {"art": "ac", "datei": os.path.basename(lay.ordner), "code": lay.kennung, "autor": lay.autor,
                 "titel": lay.name}, hoehen_glaettung_m=0, fahrbahn={"uebergang_m": 0}, einpassen=einpassen, rand_m=rand_m,
                querneigung=gp, approximation_m=APPROXIMATION_AC_M)
            meta = d["editor_import"]
            meta["warnungen"].extend(hinweise)
            meta["hoehe_0_m"] = round(self.hoehe_0, 3)
            L = float(meta["laenge_m"])
            if rennlogik:
                teile = self.rennlogik(L)
                meta["warnungen"].extend(teile.pop("hinweise", []))
                for gruppe, werte in teile.items():
                    d.setdefault(gruppe, {}).update(werte)
                meta["rennlogik"] = sorted(teile)
                self._querneigung_an_box(d, teile.get("boxengasse"), L)
            if seitenraum and self.info["fahrphysik"]:
                abschnitte, info = self.seitenraum(L, links, rechts)
                if abschnitte:
                    d["seitenraum"] = {"abschnitte": abschnitte}
                meta["seitenraum"] = info
            meta["ac"] = dict(self.info)
            return d
        return _mit_netzrand(bauen)

    def _querneigung_an_box(self, d, box, L) -> None:
        if not box or "einfahrt_vor_start_m" not in box:
            return
        punkte = d["mittellinie"]["punkte"]
        q = np.array([[p["x"], p["z"]] for p in punkte], float)
        s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
        grad = np.array([p.get("querneigung_grad", 0.0) for p in punkte], float)
        for p, w in zip(punkte, spielimport.querneigung_an_box(grad, s, L, float((d.get("start_ziel") or {}).get("s", 0.0)),
                                                               float(box["einfahrt_vor_start_m"]),
                                                               float(box["ausfahrt_nach_start_m"]))):
            p["querneigung_grad"] = float(w)

    # ------------------------------------------------------------------ Rennlogik
    def _halbbreite(self, f: float) -> Tuple[float, float]:
        n = len(self.xz)
        i = np.arange(n) / n
        return (float(np.interp(f % 1.0, i, self.links, period=1.0)), float(np.interp(f % 1.0, i, self.rechts, period=1.0)))

    def _hilfspunkte(self, name: str) -> List[Tuple[int, float, float]]:
        """(Nummer, Fortschritt, Querabstand; rechts positiv) der Hilfspunkte ``AC_<name>_<n>``."""
        aus = []
        for k, m in self.hilfen.items():
            t = k.split("_")
            if k.startswith("AC_%s_" % name) and t[-1].isdigit():
                f, quer = spielimport._seite(self.haupt, m[3, :3])
                aus.append((int(t[-1]), f, quer))
        return sorted(aus)

    def rennlogik(self, L: float) -> dict:
        """Ziellinie, Startaufstellung, Sektoren, DRS-Zonen und Boxengasse; Meter ab der Ziellinie wie im Editor."""
        out: dict = {}
        hinweise: List[str] = []
        ziel_f = 0.0
        box = self._boxengasse(L, 0.0)
        plaetze = [p for p in self._hilfspunkte("START") if abs(p[2]) < 30.0]
        if plaetze and plaetze[0][0] == 0:
            hinter = ((-plaetze[0][1]) % 1.0) * L                  # Pole hinter der Zeitlinie
            if START_ZIEL_GETRENNT_M < hinter < L - 25.0:
                reihe_f = (plaetze[0][1] + spielimport.ABSTAND_POLE_M / L) % 1.0
                an_reihe = self._boxengasse(L, reihe_f)
                if "einfahrt_vor_start_m" in box and "einfahrt_vor_start_m" not in an_reihe:
                    # Die Boxengasse führt an der Zeitlinie vorbei, endet aber vor der Startreihe (Honjo, 28.12.2026): Die Linie
                    # bleibt, sonst ginge die echte Boxengasse verloren; der Generator stellt die Startplätze dahinter auf
                    hinweise.append("The pit lane of the original only runs past its timing line, so start and finish stay there and "
                                    "the starting grid moves behind it (%.0f m)." % min(hinter, L - hinter))
                else:
                    if "einfahrt_vor_start_m" in an_reihe:
                        box = an_reihe                             # sonst nennt der Hinweis die Lage im Original
                    ziel_f = reihe_f
                    out["start_ziel"] = {"s": round(ziel_f * L, 1)}
                    hinweise.append("Start/finish line placed at the starting grid (the timing line of the original is %.0f m "
                                    "away)." % min(hinter, L - hinter))
                    hinter = spielimport.ABSTAND_POLE_M
            aufstellung = {"pole_seite": "rechts" if plaetze[0][2] > 0 else "links"}
            if 2.0 <= hinter <= 30.0:
                aufstellung["abstand_pole_m"] = round(hinter, 1)
            if len(plaetze) >= 6:
                d = np.diff([((ziel_f - f) % 1.0) * L for _n, f, _q in plaetze[:24]])
                # Autos wachsen nicht mit der Strecke („Size“): Abstand der Plätze in der Größe des Originals
                m = float(np.median(d[d > 0])) / self.layout.groesse if (d > 0).any() else 0.0
                if STARTPLATZ_ABSTAND_M[0] <= m <= STARTPLATZ_ABSTAND_M[1]:
                    aufstellung["abstand_m"] = round(m, 1)
            out["startaufstellung"] = aufstellung
        def meter(f):
            return round(((float(f) - ziel_f) % 1.0) * L, 1)
        # ---- Sektoren aus den Zeitlinien 1 und 2
        grenzen = []
        for i in (1, 2):
            a, b = self.hilfen.get("AC_TIME_%d_L" % i), self.hilfen.get("AC_TIME_%d_R" % i)
            if a is not None and b is not None:
                f, abst = self.haupt.fortschritt_von((a[3, :3] + b[3, :3]) / 2.0)
                if abst < 30.0:
                    grenzen.append(meter(f))
        if len(grenzen) == 2 and 0.15 * L < grenzen[0] < grenzen[1] - 0.15 * L < 0.7 * L:
            out["sektoren"] = {"grenzen_m": grenzen}
        # ---- DRS: Anteile der KI-Linie
        if self.layout.drs and self.info.get("leitlinie") == "ki":
            zonen = [{"erkennung_m": meter(self.ki_anfang + a), "aktivierung_m": meter(self.ki_anfang + b),
                      "ende_m": meter(self.ki_anfang + c)} for a, b, c in D.drs_zonen(self.layout.drs)]
            if zonen:
                out["drs"] = {"zonen": zonen}
        # ---- Boxengasse
        if box.get("hinweis"):
            hinweise.append(box.pop("hinweis"))
        if box:
            out["boxengasse"] = box
        out["hinweise"] = hinweise
        return out

    def _boxengasse(self, L: float, ziel_f: float) -> dict:
        boxen = [p for p in self._hilfspunkte("PIT") if 4.0 < abs(p[2]) < 120.0]
        seite = ("rechts" if np.median([q for _n, _f, q in boxen]) > 0 else "links") if boxen else None
        if self.layout.boxenlinie:
            try:
                p = D.ki_linie(self.layout.boxenlinie).punkte * self.layout.groesse
            except D.AcFehler:
                p = np.zeros((0, 3))
            if len(p) >= 4:
                class Teile:                                       # nur das, was ``spielimport._boxengasse`` liest
                    hauptlinie = self.haupt
                    splines = {"main": self.haupt, "pit": Linie(p, False, "pit")}
                box = spielimport._boxengasse(Teile, L, self._halbbreite, "", ziel_f)
                if seite and not box.get("aktiv"):
                    box.update(aktiv=True, seite=seite)
                return box
        if seite:
            return {"aktiv": True, "seite": seite,
                    "hinweis": "The track has no pit lane line (ai/pit_lane.ai): only the side of the pits was imported."}
        return {}

    # ------------------------------------------------------------------ Seitenbereiche
    def seitenraum(self, L: float, links, rechts) -> Tuple[List[dict], dict]:
        """Randsteine, Grünstreifen, Auslauf und Barrieren aus der Fahrphysik (``seitenraum.abschnitte``)."""
        ph = self.physik
        n = max(16, int(self.haupt.laenge / spielimport.SEITE_SCHRITT_M))
        i = np.arange(n) * len(self.xz) / n
        def an(w):
            return np.interp(i, np.arange(len(w)), w, period=len(w))
        t = _tangenten(self.xz)
        nl = _links(np.column_stack([an(t[:, 0]), an(t[:, 1])]))
        nl /= np.maximum(np.linalg.norm(nl, axis=1, keepdims=True), 1e-9)
        xz, y = np.column_stack([an(self.xz[:, 0]), an(self.xz[:, 1])]), an(self.y)
        weg = np.arange(0.0, spielimport.SEITE_WEITE_M + 1e-6, spielimport.SEITE_QUER_M)
        code = np.array([F.CODES.get(g.klasse) for g in ph.gruppen] + [None], dtype=object)
        klassen = ph.klassen
        zaun = np.array([k == "fangzaun" for k in klassen])
        proben: Dict[str, list] = {}
        neigungen: List[dict] = []
        for seite, richtung, w in (("links", nl, an(links)), ("rechts", -nl, an(rechts))):
            rand = xz + richtung * w[:, None]
            X, Z = (rand[:, None, k] + weg[None] * richtung[:, None, k] for k in (0, 1))
            g, h = ph.proben(X.ravel(), Z.ravel(), np.repeat(y, len(weg)), hoch=6.0, tief=12.0)
            g, h = g.reshape(X.shape), h.reshape(X.shape)
            innen = 1.0                                            # Mauern stehen auch direkt auf dem Fahrbahnrand
            strahl = spielimport.SEITE_WEITE_M + innen
            anteil, mauer = ph.mauern(rand - richtung * innen, rand + richtung * spielimport.SEITE_WEITE_M, y)
            waende, mauer = _zusammenhaengend(anteil * strahl - innen, mauer)     # ohne Baumstämme und Masten
            liste = []
            for k in range(n):
                wand = None if not np.isfinite(waende[k]) else max(0.0, float(waende[k]))
                grenze = spielimport.SEITE_WEITE_M if wand is None else wand
                m = int(np.count_nonzero(weg < grenze))
                codes = [code[v] for v in g[k, :m]]
                if wand is None:                                   # offen: Streifen bis zum Ende von Kies oder Asphalt
                    fest = [j for j, c in enumerate(codes[:int(OFFEN_WEITE_M / spielimport.SEITE_QUER_M)])
                            if c in spielimport.KIES_CODES + spielimport.ASPHALT_CODES]
                    streifen = max(OFFEN_STREIFEN_M, (fest[-1] + 1) * spielimport.SEITE_QUER_M if fest else 0.0)
                    p = spielimport.profil_werte(codes[:int(streifen / spielimport.SEITE_QUER_M)], streifen)
                    p["barriere_art"] = "keine"
                else:
                    p = spielimport.profil_werte(codes, wand, code[mauer[k]])
                    p["barriere_art"] = str(klassen[mauer[k]]) if klassen[mauer[k]] in F.MAUERN else "mauer"
                liste.append(p)
            if zaun.any():
                self._zaun_auf_mauer(liste, rand, richtung, y, innen, strahl)
            proben[seite] = liste
            neigungen += _rand_neigungen(h, weg, np.array([p["barriere"] for p in liste]), seite, L)
        # Auslauf und Randsteine wie beim Spielstrecken-Import, Barrieren feiner: Stadtkurse haben Mauern 1 … 4 m neben der
        # Fahrbahn, dort sind 2-m-Stufen und 40-m-Abschnitte zu grob
        abschnitte, info = spielimport.abschnitte_aus_proben(
            {seite: [dict(p, barriere=20.0, barriere_art="mauer") for p in liste] for seite, liste in proben.items()}, L)
        for ab in abschnitte:
            ab.pop("barriere_abstand", None)
        for seite, liste in proben.items():
            abschnitte += _barriere_abschnitte(np.array([p["barriere"] for p in liste]), [p["barriere_art"] for p in liste], seite, L)
        abschnitte += neigungen
        for ab in abschnitte:
            ab["quelle"] = "import"
        info["abschnitte"] = len(abschnitte)
        info["ohne_barriere_anteil"] = round(float(np.mean([p["barriere_art"] == "keine" for w in proben.values() for p in w])), 3)
        return abschnitte, info

    # ------------------------------------------------------------------ Gelände
    def gelaende(self, d: dict) -> Tuple[dict, dict]:
        """Bodenform rund um die Strecke als Höhenkarte (``gelaende.hoehenkarte``) passend zu ``d`` (``definition``):
        zuerst die Fahrphysik, dann füllt das sichtbare Gelände den Rest. Rückgabe: (Eintrag, Info)."""
        from . import hoehenkarte as hk
        meta = d["editor_import"]
        f = import_transform(meta)
        karte = hk.feld_karte(meta.get("versatz_m") or [0.0, 0.0, 0.0], quelle="ac:%s" % self.layout.name)
        lo = np.array([karte.x0, karte.z0]) - 50.0
        hi = np.array([karte.x0 + karte.raster * karte.nx, karte.z0 + karte.raster * karte.nz]) + 50.0
        tabelle = D.oberflaechen(self.layout.oberflaechen)
        punkte = {"gelaende": 0, "sichtbar": 0, "strassen": 0}
        # Straßen zuletzt und nur in Lücken: Auf einer Brücke läge die Fahrbahn sonst als Berg im Gelände darunter, und an der
        # Strecke gilt ohnehin die erzeugte Höhe
        strassen: List[np.ndarray] = []
        for nur_physik in (True, False):
            for teil in self.layout.modelle:
                with F.modell_oeffnen(teil) as k:
                    for n in k.netze:
                        if F.ist_physik(n.name) != nur_physik or n.indizes < 3 or (not nur_physik and not n.sichtbar):
                            continue
                        mat = k.materialien[n.material] if 0 <= n.material < len(k.materialien) else None
                        klasse = None
                        if nur_physik:
                            rest = n.name.lstrip("0123456789").lstrip("_- ")
                            klasse = F.klasse_bestimmen(rest, mat.name if mat else "", tabelle)
                            if klasse not in F.BOEDEN:
                                continue
                        elif not F.ist_gelaende(n.name, mat.name if mat else "", mat.shader if mat else ""):
                            continue
                        p, _n, _uv, t = F.geometrie(k, n, teil, self.layout.groesse)
                        q, _grad = f(p[:, (0, 2)])
                        v = np.column_stack([q[:, 0], p[:, 1] - self.hoehe_0, q[:, 1]])
                        nah = ((v[t][:, :, (0, 2)].max(1) > lo) & (v[t][:, :, (0, 2)].min(1) < hi)).all(1)
                        t = t[nah]
                        if not len(t) or (not nur_physik and F.liegend(v[t]) < 0.6):
                            continue
                        if klasse in (F.STRASSE, F.RANDSTEIN, F.BOX):
                            strassen.append(v[t].astype(np.float32))
                        else:
                            punkte["gelaende" if nur_physik else "sichtbar"] += hk.dreiecke_rastern(
                                karte, v, t, nur_leere=not nur_physik)
        luecken = hk.luecken_fuellen(karte)
        if strassen:
            P = np.concatenate(strassen).astype(float)
            punkte["strassen"] = hk.dreiecke_rastern(karte, P.reshape(-1, 3), np.arange(3 * len(P)).reshape(-1, 3), nur_leere=True)
            luecken += hk.luecken_fuellen(karte)
        if not np.isfinite(karte.H).any():
            raise ImportFehler("The model of this track contains no terrain.")
        karte.H[np.abs(karte.H) > hk.HOEHE_MAX_M] = np.nan
        info = {"punkte_je_quelle": punkte, "luecken_gefuellt": luecken, "massstab": meta.get("massstab", 1.0),
                "fortgesetzt": hk.fortsetzen(karte)}
        info.update(karte.kennwerte())
        karte.naehe = GELAENDE_NAEHE_M
        return hk.kodieren(karte), info

    def _zaun_auf_mauer(self, liste, rand, richtung, y, innen, strahl) -> None:
        """Fangzaun höchstens 1,2 m hinter oder vor einer Mauer: eine Barriere ``fangzaun_auf_mauer``."""
        ph = self.physik
        def abstand(klasse):
            ja = np.array([g.klasse == klasse for g in ph.gruppen])
            teil = F.Fahrphysik()
            teil.gruppen, teil.M, teil.mg = ph.gruppen, ph.M[ja[ph.mg]], ph.mg[ja[ph.mg]]
            teil.fertig()
            a, _g = teil.mauern(rand - richtung * innen, rand + richtung * (strahl - innen), y)
            return a * strahl - innen
        z, m = abstand("fangzaun"), abstand("mauer")
        for k, p in enumerate(liste):
            if p["barriere_art"] in ("mauer", "fangzaun") and abs(z[k] - m[k]) < 1.2 and min(z[k], m[k]) < p["barriere"] + 0.6:
                p["barriere_art"] = "fangzaun_auf_mauer"


def importieren(pfad, layout: Optional[str] = None, ordner: Optional[str] = None, einpassen: bool = False,
                punktabstand_m: Optional[float] = None, rennlogik: bool = True, seitenraum: bool = True,
                protokoll=None, groesse: float = 1.0) -> Tuple[dict, AcStrecke]:
    """Layout einer Assetto-Corsa-Strecke → (Rohdefinition, ``AcStrecke`` für Gelände und Kulisse). ``groesse``: 1 = Original,
    1,5 = alles anderthalbfach (``GROESSE_GRENZEN``)."""
    if not GROESSE_GRENZEN[0] <= float(groesse) <= GROESSE_GRENZEN[1]:
        raise ImportFehler("Size must be between %.0f %% and %.0f %%." % tuple(100 * g for g in GROESSE_GRENZEN))
    try:
        gewaehlt = D.layout_waehlen(pfad, layout, ordner)
    except D.AcFehler as e:
        raise ImportFehler(str(e))
    gewaehlt.groesse = float(groesse)
    st = AcStrecke(gewaehlt, protokoll)
    return st.definition(einpassen, punktabstand_m, rennlogik, seitenraum), st


def vollstaendig(pfad, modellziel: Optional[str] = None, layout: Optional[str] = None, ordner: Optional[str] = None,
                 einpassen: bool = False, punktabstand_m: Optional[float] = None, rennlogik: bool = True,
                 seitenraum: bool = True, gelaende: bool = True, kulisse: bool = True, katalog="spiel",
                 protokoll=None, groesse: float = 1.0) -> Tuple[dict, Optional[dict]]:
    """Import mit allem, was der Nutzer angehakt hat: (Rohdefinition, ``umgebung.json``-Daten oder None).

    ``modellziel``: Projekt- oder Entwurfsordner für die Kulissenmodelle (``modelle/``); ohne ihn entfällt die Kulisse.
    ``katalog``: Umgebungskatalog für die Bäume; ``"spiel"`` = aus dem Spielordner. Fehler bei Gelände oder Kulisse brechen den
    Import nicht ab, sie stehen als Hinweis in ``editor_import.warnungen``."""
    d, st = importieren(pfad, layout, ordner, einpassen, punktabstand_m, rennlogik, seitenraum, protokoll, groesse)
    meta = d["editor_import"]
    if not meta["passt_in_ao"]:                    # zu groß: der Editor fragt erst nach dem Verkleinern und ruft neu auf
        return d, None
    eintrag, umgebung_daten = None, None
    if gelaende and st.layout.modelle:
        try:
            eintrag, meta["gelaende"] = st.gelaende(d)
        except (ValueError, OSError) as e:
            meta["warnungen"].append("Terrain not imported: %s" % e)
    if kulisse and modellziel and st.layout.modelle:
        from . import ac_kulisse, umgebung
        if katalog == "spiel":
            try:
                katalog = umgebung.katalog()
            except (umgebung.UmgebungFehler, OSError, ValueError):
                katalog = None
        try:
            umgebung_daten, info = ac_kulisse.uebernehmen(st, d, modellziel, katalog, eintrag, protokoll=protokoll)
            meta["kulisse"] = info
            if info.get("baeume_ohne_katalog"):
                meta["warnungen"].append("%d trees were not imported: they are replaced by trees of F1 25, and the game folder was "
                                         "not found." % info["baeume_ohne_katalog"])
            if info.get("dreiecke_ausgelassen"):
                meta["warnungen"].append("The scenery is very detailed: %d of %d triangles were left out, small and distant "
                                         "parts first." % (info["dreiecke_ausgelassen"],
                                                           info["dreiecke_ausgelassen"] + info["dreiecke"]))
        except (ValueError, OSError) as e:
            meta["warnungen"].append("Scenery not imported: %s" % e)
    if eintrag is not None:
        umgebung_daten = umgebung_daten or {"schema": 1, "bodenbewuchs": True, "objekte": []}
        umgebung_daten.setdefault("gelaende", {})["hoehenkarte"] = eintrag
    return d, umgebung_daten
