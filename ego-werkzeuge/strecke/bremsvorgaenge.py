"""Bremsvorgänge auf der KI-Linie und die Bremslinien dazu (23.12.2026).

Die KI des Spiels richtet sich immer nach der **nächsten** Bremslinie. Sie liest dort die Krümmung der Linie, leitet daraus das
Kurventempo ab und bremst rechtzeitig davor. Daraus folgen zwei Regeln, die alle 28 Spielstrecken einhalten
(``ergebnisse/bremsvorgaenge.md``, Tabelle ``bremsvorgaenge_originale.md``):

1. **Jeder Bremsvorgang hat eine Linie**, dort, wo das Kurventempo zuerst erreicht ist (272 Vorgänge ab 20 km/h, Lage im Median genau
   dort, 90 % zwischen 19 m davor und 13 m dahinter, höchstens 42 m daneben).
2. **Keine Linie steht im Bremsweg einer späteren, langsameren Kurve.** Ein Knick vor einer engen Kurve verlangt selbst kein Bremsen.
   Bekommt er eine Linie, sieht die KI die Kurve dahinter erst, wenn sie den Knick passiert hat, und bremst zu spät (Hanoi T1/T2:
   195 statt 126 km/h, Mauerkontakt). In den Originalen liegt nur eine von 382 Linien so (Suzuka, Einfahrt T1).

Gerechnet wird mit den Toren der KI-Linie, denn deren Krümmung liest auch das Spiel. Quer- und Bremsvermögen sind an der Spiel-KI
gemessen (Rennen auf Singapur, Österreich und Jeddah): quer 1,3 g + 0,00048·v², Verzögerung bis zur Linie 1,9 g + 0,0004·v².

Tore zählen als Index 0 … n−1 in Fahrtrichtung, Stationen in Metern entlang der KI-Linie, Kurven als ``(Anfang, Ende)`` in Tor-Indizes;
``Ende`` darf über die Ziellinie hinaus ≥ n sein.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

G = 9.81
RASTER_M = 5.0
QUER_G, QUER_ABTRIEB = 1.3, 0.00048
BREMS_G, BREMS_ABTRIEB = 1.9, 0.0004
#: Antrieb (m/s²): höchstens so viel, sonst Leistung je Masse durch Tempo, abzüglich Luftwiderstand (Höchsttempo ≈ 320 km/h)
ANTRIEB_MAX, LEISTUNG, LUFT = 11.0, 495.0, 0.0007
V_MAX = 95.0

#: Ab diesem Tempoverlust (km/h) zählt ein Bremsvorgang
VORGANG_AB_KMH = 20.0
#: Kurventempo erreicht: erster Punkt mit höchstens diesem Vielfachen des langsamsten Tempos
ZIEL_ANTEIL = 1.02
#: Eine Linie bedient einen Bremsvorgang, wenn sie so weit davor (−) oder dahinter liegt (Originale: 97 % darin)
FENSTER_M = (-35.0, 25.0)
#: So viel schneller (km/h) als für die Kurve dahinter erlaubt darf die KI an einer Linie sein (Originale: 95 % genau 0)
UEBERSCHUSS_KMH = 10.0
#: Krümmung am Tor der Linie mindestens dieser Anteil der stärksten im Fenster (wie ``spiel_welt.BREMSLINIE_SCHEITEL_ANTEIL``)
SCHEITEL_ANTEIL = 0.92
#: Ein Knick wird nur mit einer Kurve zusammengelegt, die höchstens so weit dahinter beginnt
KNICK_GERADE_MAX_M = 120.0


@dataclass
class Profil:
    """Tempoprofil der KI auf der geschlossenen Linie durch ihre Tore."""
    s: np.ndarray                      # Station je Tor
    laenge: float
    kruemmung: np.ndarray              # Betrag je Tor (1/m), Kreis durch die Nachbartore
    x: np.ndarray                      # Raster
    v: np.ndarray                      # Tempo im Raster (m/s)
    v_quer: np.ndarray                 # Tempo, das die Kurve an der Stelle selbst erlaubt

    def bei(self, station: float, werte: Optional[np.ndarray] = None) -> float:
        w = self.v if werte is None else werte
        return float(np.interp(station % self.laenge, np.r_[self.x, self.laenge], np.r_[w, w[0]]))

    def abstand(self, von: float, nach: float) -> float:
        """Vorzeichenbehafteter Weg von ``von`` nach ``nach`` (kürzeste Richtung)."""
        return (nach - von + self.laenge / 2) % self.laenge - self.laenge / 2


@dataclass
class Vorgang:
    """Ein Bremsvorgang: ``beginn`` (höchstes Tempo davor), ``ziel`` (Kurventempo zuerst erreicht), ``tief`` (langsamste Stelle)."""
    beginn: float
    ziel: float
    tief: float
    v_beginn: float
    v_ziel: float

    @property
    def abfall_kmh(self) -> float:
        return (self.v_beginn - self.v_ziel) * 3.6

    def als_dict(self) -> dict:
        return {"beginn_m": round(self.beginn, 1), "ziel_m": round(self.ziel, 1), "von_kmh": round(self.v_beginn * 3.6),
                "auf_kmh": round(self.v_ziel * 3.6)}


@dataclass
class Zuordnung:
    """Ergebnis von ``zuordnen``: Tor-Indizes der Linien, die verbliebenen Kurven und was mit den übrigen geschah."""
    linien: List[int]
    kurven: List[Tuple[int, int]]
    zusammengelegt: List[Tuple[int, int]] = field(default_factory=list)       # (Ende, Anfang) der entfallenen Kurvengrenzen
    gestrichen: List[Tuple[int, int]] = field(default_factory=list)
    ohne_linie: List[Vorgang] = field(default_factory=list)


def _antrieb(v: float) -> float:
    return min(ANTRIEB_MAX, LEISTUNG / max(v, 1.0)) - LUFT * v * v


def quertempo(kruemmung) -> np.ndarray:
    """Kurventempo (m/s) der KI bei einer Krümmung (1/m)."""
    rest = np.abs(np.asarray(kruemmung, float)) / G - QUER_ABTRIEB
    return np.where(rest <= QUER_G / V_MAX ** 2, V_MAX, np.sqrt(QUER_G / np.maximum(rest, 1e-9)))


def tempoprofil(tore: Sequence[Sequence[float]]) -> Profil:
    """Profil aus den Torpositionen ``(x, z)`` der geschlossenen Hauptroute."""
    P = np.asarray(tore, float).reshape(-1, 2)
    vor, nach = np.roll(P, 1, 0), np.roll(P, -1, 0)
    schritt = np.hypot(*(nach - P).T)
    s, L = np.r_[0.0, np.cumsum(schritt)[:-1]], float(schritt.sum())
    u, w = P - vor, nach - P
    nenner = np.hypot(*u.T) * np.hypot(*w.T) * np.hypot(*(nach - vor).T)
    k = 2 * (u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0]) / np.maximum(nenner, 1e-9)
    n = max(8, int(round(L / RASTER_M)))
    x = np.arange(n) * L / n
    fein = np.interp(x, np.r_[s, L], np.r_[k, k[0]])                     # mit Vorzeichen: Gegenkurven heben sich nicht auf
    fein = (np.roll(fein, 1) + fein + np.roll(fein, -1)) / 3.0
    quer = quertempo(fein)
    schritt_m = L / n
    v = quer.tolist()
    for _ in range(2):                                                    # rückwärts: rechtzeitig bremsen
        for i in range(n - 1, -1, -1):
            z = v[(i + 1) % n]
            v[i] = min(v[i], math.sqrt(z * z + 2 * (BREMS_G + BREMS_ABTRIEB * z * z) * G * schritt_m))
    for _ in range(2):                                                    # vorwärts: nicht schneller als der Antrieb
        for i in range(n):
            j = (i + 1) % n
            v[j] = min(v[j], math.sqrt(max(v[i] ** 2 + 2 * schritt_m * _antrieb(v[i]), 0.0)))
    return Profil(s, L, np.abs(k), x, np.array(v), quer)


def vorgaenge(p: Profil, ab_kmh: float = VORGANG_AB_KMH) -> List[Vorgang]:
    """Bremsvorgänge ab ``ab_kmh`` Tempoverlust in Fahrtrichtung; dazwischen steigt das Tempo um mindestens die Hälfte davon."""
    ab, n = ab_kmh / 3.6, len(p.v)
    start = int(np.argmax(p.v))
    v = np.r_[p.v[start:], p.v[:start + 1]]
    aus: List[Vorgang] = []

    def merken(hoch: int, tief: int) -> None:
        ziel = next(i for i in range(hoch, tief + 1) if v[i] <= v[tief] * ZIEL_ANTEIL)
        ort = lambda i: float(p.x[(start + i) % n])                       # noqa: E731
        aus.append(Vorgang(ort(hoch), ort(ziel), ort(tief), float(v[hoch]), float(v[tief])))
    hoch, tief = 0, None
    for i in range(1, len(v)):
        if tief is None:
            if v[i] >= v[hoch]:
                hoch = i
            elif v[hoch] - v[i] >= ab:
                tief = i
        elif v[i] < v[tief]:
            tief = i
        elif v[i] - v[tief] >= ab / 2:
            merken(hoch, tief)
            hoch, tief = i, None
    if tief is not None:
        merken(hoch, tief)
    return sorted(aus, key=lambda a: a.ziel)


def ueberschuss(p: Profil, liste: Sequence[Vorgang], station: float) -> Tuple[float, Optional[Vorgang]]:
    """Wie viel schneller (km/h) wäre die KI an ``station``, wenn sie den laufenden Bremsvorgang noch nicht sähe? Dazu der Vorgang.

    0 heißt: Die Kurve an der Stelle bestimmt das Tempo selbst, eine Bremslinie verdeckt dort nichts."""
    for a in liste:
        weg = (station - a.beginn) % p.laenge
        if not 0.0 < weg < (a.tief - a.beginn) % p.laenge:
            continue
        w, schritt = a.v_beginn, p.laenge / len(p.x)
        for i in range(int(weg / schritt)):
            w = min(w, p.bei(a.beginn + i * schritt, p.v_quer))
            w = min(V_MAX, math.sqrt(max(w * w + 2 * schritt * _antrieb(w), 0.0)))
        w = min(w, p.bei(station, p.v_quer))
        return max(0.0, w - p.bei(station)) * 3.6, a
    return 0.0, None


def bedient(p: Profil, vorgang: Vorgang, stationen: Sequence[float]) -> bool:
    """Liegt eine der Linien dort, wo der Vorgang sein Kurventempo erreicht?"""
    return any(FENSTER_M[0] <= p.abstand(vorgang.ziel, s) <= FENSTER_M[1] for s in stationen)


def maengel(p: Profil, liste: Sequence[Vorgang], stationen: Sequence[float]) -> Dict[str, list]:
    """Verstöße gegen die beiden Regeln: ``ohne_linie`` (Vorgänge) und ``verdeckt`` (Station, Überschuss in km/h, Vorgang)."""
    verdeckt = []
    for s in stationen:
        u, a = ueberschuss(p, liste, s)
        if u >= UEBERSCHUSS_KMH:
            verdeckt.append((s, u, a))
    return {"ohne_linie": [a for a in liste if not bedient(p, a, stationen)], "verdeckt": verdeckt}


def in_kurve(tor: int, kurve: Sequence[int], n: int) -> bool:
    """Liegt das Tor in der Kurve? Der Anfang zählt nicht mit: Folgt eine Kurve direkt auf die andere, teilen sie sich dieses Tor."""
    return 0 < (tor - kurve[0]) % n <= (kurve[1] - kurve[0]) % n


def zuordnen(p: Profil, liste: Sequence[Vorgang], kurven: Sequence[Tuple[int, int]], anzahl: int, min_abstand: int = 3) -> Zuordnung:
    """``anzahl`` Bremslinien nach den beiden Regeln verteilen; jede Kurve behält oder bekommt eine Linie.

    Linien liegen nur in Kurven und mindestens ``min_abstand`` Tore auseinander (sonst Absturz, Spieltests 15.10.2026). Reicht die
    Anzahl nicht, gehen die kleinsten Bremsvorgänge leer aus; Kurven ohne Linie entfallen (kein Bremsen) oder werden mit der
    nächsten zusammengelegt."""
    n = len(p.s)
    kurven = sorted([int(a), int(e) if e > a else int(e) + n] for a, e in kurven)
    linien: List[int] = []
    aus = Zuordnung(linien, [])
    ort = lambda i: float(p.s[i % n])                                     # noqa: E731

    def innen(kv) -> List[int]:
        return list(range(kv[0] + 1, kv[1] + 1)) or [kv[0]]

    def frei(i: int) -> bool:
        return all(min((i - b) % n, (b - i) % n) >= min_abstand for b in linien)

    def verdeckt(i: int) -> bool:
        return ueberschuss(p, liste, ort(i))[0] >= UEBERSCHUSS_KMH

    def wunsch(tore: List[int], ziel: Optional[float] = None) -> List[int]:
        """Frühestes Tor mit ≥ ``SCHEITEL_ANTEIL`` der stärksten Krümmung, dann die nächsten dazu."""
        stark = max(p.kruemmung[i % n] for i in tore)
        erstes = next(i for i in tore if p.kruemmung[i % n] >= SCHEITEL_ANTEIL * stark)
        mitte = ort(erstes) if ziel is None else ziel
        return [erstes] + sorted((i for i in tore if i != erstes), key=lambda i: abs(p.abstand(mitte, ort(i))))

    def hat_linie(kv) -> bool:
        return any(in_kurve(i, kv, n) for i in linien)

    def abfall(kv) -> float:
        tief = min(p.bei(ort(i)) for i in innen(kv))
        return (max(p.bei(ort(kv[0]) - d) for d in np.arange(0.0, 300.0, RASTER_M)) - tief) * 3.6

    def luecke(j: int) -> float:
        """Gerade von Kurve j bis zum Anfang der nächsten (m)."""
        return (ort(kurven[(j + 1) % len(kurven)][0]) - ort(kurven[j][1])) % p.laenge if kurven[(j + 1) % len(kurven)][0] % n \
            != kurven[j][1] % n else 0.0

    def zusammenlegen(j: int) -> None:
        """Kurve j und die nächste werden eine."""
        k = (j + 1) % len(kurven)
        aus.zusammengelegt.append((kurven[j][1] % n, kurven[k][0] % n))
        kurven[j][1] = kurven[j][0] + (kurven[k][1] - kurven[j][0]) % n
        del kurven[k]

    # 1. je Bremsvorgang eine Linie, die größten zuerst
    for a in sorted(liste, key=lambda a: -a.abfall_kmh):
        tore = sorted({i for kv in kurven for i in innen(kv) if FENSTER_M[0] <= p.abstand(a.ziel, ort(i)) <= FENSTER_M[1]},
                      key=lambda i: p.abstand(a.ziel, ort(i)))
        i = next((i for i in wunsch(tore, a.ziel) if frei(i)), None) if tore and len(linien) < anzahl else None
        if i is None:
            aus.ohne_linie.append(a)
        else:
            linien.append(i % n)
    # 2. Knicke im Bremsweg gehören zur Kurve dahinter
    j = 0
    while j < len(kurven) and len(kurven) > 1:
        if hat_linie(kurven[j]) or not verdeckt(wunsch(innen(kurven[j]))[0]):
            j += 1
        elif luecke(j) <= KNICK_GERADE_MAX_M:
            zusammenlegen(j)
            j = min(j, len(kurven) - 1) if j < len(kurven) else 0
        else:
            aus.gestrichen.append((kurven[j][0] % n, kurven[j][1] % n))
            del kurven[j]
    # 3. übrige Kurven: eigene Linie, solange es welche gibt, die mit dem größten Tempoverlust zuerst
    while True:
        rest = [kv for kv in kurven if not hat_linie(kv)]
        if not rest:
            break
        kv = min(rest, key=lambda kv: (-abfall(kv), -max(p.kruemmung[i % n] for i in innen(kv))))
        platz = [i for i in wunsch(innen(kv)) if frei(i)]
        i = next((i for i in platz if not verdeckt(i)), platz[0] if platz and len(kurven) == 1 else None)
        if i is not None and len(linien) < anzahl:
            linien.append(i % n)
            continue
        if len(kurven) == 1:
            break
        if len(linien) >= anzahl:                                         # keine Linie mehr übrig: die unwichtigste Kurve zuerst
            kv = min(rest, key=abfall)
        j = kurven.index(kv)
        if abfall(kv) < VORGANG_AB_KMH:
            aus.gestrichen.append((kv[0] % n, kv[1] % n))
            del kurven[j]
        else:                                                             # an die nähere Nachbarkurve
            zusammenlegen(j if luecke(j) <= luecke(j - 1) else (j - 1) % len(kurven))
    # 4. Rest in die längsten Kurven, stärkste freie Krümmung, reihum; lieber nichts verdecken
    for streng in (True, False):
        vorher = -1
        while vorher != len(linien) < anzahl:
            vorher = len(linien)
            for kv in sorted(kurven, key=lambda kv: kv[0] - kv[1]):
                tore = [i for i in innen(kv) if frei(i) and not (streng and verdeckt(i))]
                if tore and len(linien) < anzahl:
                    linien.append(max(tore, key=lambda i: p.kruemmung[i % n]) % n)
    linien.sort()
    aus.kurven = sorted((a % n, e % n) for a, e in kurven)
    return aus
