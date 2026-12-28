"""Kurventempo und Rundenzeit der Spiel-KI als Modell (25.12.2026, ``ergebnisse/ki_schnelle_kurven.md``).

Gemessen im Zeitfahren, auf Spielstrecken und eigenen Bauten gleich: An einer Bremslinie fährt die KI ``Anteil × Tabelle(engster
Radius) × Kurvenfaktor``. Die Tabelle (``AICornering`` je Auto) ist hier als Formel angenähert; der Anteil liegt bei 0,88, in engen
Kurven bei 0,72. Dazwischen gibt die KI Gas, begrenzt nur vom Griff des Autos. Auf Suzuka und Zandvoort (je Original und Neubau) trifft
das Modell die gefahrene Rundenzeit auf 0,3–1,8 s, die Unterschiede zwischen zwei Linien auf rund 0,5 s.

``bremsvorgaenge.tempoprofil`` rechnet vorsichtiger und mit jeder Stelle einer Kurve; dort geht es um Bremspunkte, hier um den Vergleich
zweier Fahrlinien.
"""
from __future__ import annotations

from typing import Callable, Optional

import numpy as np

#: Tabelle bei 800 kg als Querbeschleunigung A0 + A1·v² (m/s²), höchstens A_MAX
A0, A1, A_MAX = 18.4, 0.00564, 44.0
#: Radius (m) → Anteil der Tabelle, den die KI fährt
ANTEIL_R, ANTEIL = (20.0, 40.0, 60.0, 90.0), (0.72, 0.76, 0.84, 0.88)
#: Kurven bis zu diesem Radius bremsen die KI, darüber gibt sie Vollgas
KURVE_MAX_M = 200.0
#: Mindestabstand zweier Kurven und Halbbreite der Stelle mit Kurventempo (m)
KURVEN_ABSTAND_M, STELLE_M = 45.0, 12.0
#: Stützstellen für den Radius (m), über fünf gemittelt. Dichter als die Tore unserer Bauten (15 m): Mit 15 m erklärt das Modell nur
#: gut die Hälfte des gefahrenen Rückstands der alten Linie, mit 5–11 m stimmt er (Zandvoort 2,2–2,9 statt 3,4 s, Suzuka 3,0–3,5 statt 2,8 s)
TOR_M = 10.6
V_MAX = 345.0 / 3.6
_FAHRZEUG = None


def kurventempo(radius_m, faktor=1.0) -> np.ndarray:
    """Tempo (m/s) der KI an einer Bremslinie; ``radius_m`` = engster Radius ihrer Linie dort."""
    r = np.maximum(np.asarray(radius_m, float), 1.0)
    rest = np.maximum(1.0 / r - A1, A0 / (A_MAX * 1e4))                     # Abtrieb hebt die Fliehkraft auf: A_MAX begrenzt
    tabelle = np.sqrt(np.minimum(A0 / rest, A_MAX * r))
    return np.minimum(np.interp(r, ANTEIL_R, ANTEIL) * tabelle * np.asarray(faktor, float), V_MAX)


def tor_radius(tore) -> np.ndarray:
    """Radius je Tor einer geschlossenen Linie: Kreis durch drei Tore, die Krümmung über fünf gemittelt (``spiel_ki.tor_radien``)."""
    q = np.asarray(tore, float)[:, [0, -1]]
    a, c = np.roll(q, 1, 0), np.roll(q, -1, 0)
    u, v = q - a, c - q
    k = np.abs(2 * (u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])) / np.maximum(
        np.hypot(*u.T) * np.hypot(*v.T) * np.hypot(*(c - a).T), 1e-12)
    return 1.0 / np.maximum(np.convolve(np.r_[k[-2:], k, k[:2]], np.ones(5) / 5, "valid"), 1e-9)


def rundenzeit(linie, faktor: Optional[Callable] = None, tor_m: float = TOR_M) -> float:
    """Rundenzeit (s) der KI auf der geschlossenen Linie ``linie`` (n, 3). ``faktor``: Radius → Kurvenfaktor (Standard wie im Bau)."""
    return float(tempoverlauf(linie, faktor, tor_m)["rundenzeit"])


def tempoverlauf(linie, faktor: Optional[Callable] = None, tor_m: float = TOR_M) -> dict:
    """Tempo ``v`` (m/s) der KI alle ``h`` m auf der geschlossenen Linie und die ``rundenzeit`` (s)."""
    global _FAHRZEUG
    from . import rennlinie as rl
    from .definition import STANDARD
    from .mittellinie import PeriodischerSpline, periodisch_gauss
    from .spiel_ki import KURVENFAKTOR_BEZUG, kurvenfaktor
    if _FAHRZEUG is None:
        _FAHRZEUG = rl.fahrzeug_erzeugen(dict(STANDARD["fahrzeug"], parametersatz="f1_25_ki_portimao"))
    fz, faktor = _FAHRZEUG, faktor or (lambda r: kurvenfaktor(r, KURVENFAKTOR_BEZUG))      # an geneigten Spielstrecken geeicht
    spl = PeriodischerSpline(np.asarray(linie, float))
    L = spl.laenge
    m = max(16, int(round(L / tor_m)))
    R = tor_radius(spl.auswerten(spl.param_aus_s(np.arange(m) * L / m)))
    n = max(64, int(round(L / 2.0)))
    h = L / n
    t = spl.param_aus_s(np.arange(n) * h)
    p, d1, d2 = spl.auswerten(t), spl.auswerten(t, 1), spl.auswerten(t, 2)
    k = periodisch_gauss((d2[:, 0] * d1[:, 2] - d2[:, 2] * d1[:, 0]) / np.hypot(d1[:, 0], d1[:, 2]) ** 3, 4.0 / h)
    v = np.minimum(np.asarray(fz.v_kurve(np.abs(k)), float), V_MAX)
    w = max(1, int(round(KURVEN_ABSTAND_M * m / L)))
    engste = np.min([np.roll(R, j) for j in range(-w, w + 1)], axis=0)
    for i in np.flatnonzero((R <= engste) & (R < KURVE_MAX_M)):
        dort = np.abs((np.arange(n) * h - i * L / m + L / 2) % L - L / 2) <= STELLE_M
        v[dort] = np.minimum(v[dort], float(kurventempo(R[i], faktor(R[i]))))
    # Das Profil rechnet mit einer Krümmung: die einsetzen, bei der das Fahrzeugmodell genau dieses Tempo zulässt
    ersatz = np.maximum(fz.mu_q * rl.G / v ** 2 + fz.mu_q * fz.k_a, 0.0)
    return dict(rl.profil_berechnen(ersatz, h, fz, hoehe=p[:, 1]), h=h)


def langsamste_kurve_kmh(logik: dict) -> float:
    """Tempo (km/h) der KI in ihrer langsamsten Kurve, mit dem höchsten Kurvenfaktor, den der Bau dort setzen kann; 0 ohne KI-Tore."""
    from .spiel_ki import faktor_mittelschnell, hoehenkruemmung, kurvenfaktor, tor_radien
    ai = (logik.get("spielformate") or {}).get("AISplineData") or {}
    tore = {int(g["id"]): g for g in ai.get("gates") or []}
    radien, senke = tor_radien(tore), hoehenkruemmung(tore)
    neigung = {int(x["gate_id"]): float(x["neigung"]) for x in logik.get("ki_neigung") or []}

    def faktor(i, r):
        n = neigung.get(i, 0.0)
        return max(kurvenfaktor(r, n), faktor_mittelschnell(r, n, senke.get(i, 0.0)))
    return min((float(kurventempo(r, faktor(i, r))) * 3.6 for i, r in radien.items()), default=0.0)
