"""Gleichmäßiger Bogen in schnellen Kurven (25.12.2026, ``ergebnisse/ki_schnelle_kurven.md``).

Die Linie kleinster Krümmung hat am Scheitel eine Spitze (Zandvoort, 95 – 89 – **86** – 94 – 113 m), die Linien des Spiels halten den
Radius dort 70–200 m lang fast gleich (97–107 m). Für die KI zählt nur die engste Stelle: Sie bestimmt das Tempo der ganzen Kurve, und
zwischen 60 und 110 m kosten 10 % Radius rund 15 % Tempo.

``ausrunden`` verteilt die Spitze: kleinste Krümmung wie bisher, dazu eine hohe Potenz der Krümmung im Bogen jeder schnellen Kurve
(engster Radius ``R_VON`` … ``R_BIS``). Langsame Kurven samt Umgebung bleiben, wie sie sind. Dazwischen liegen unabhängige
Streckenteile; jeder bekommt die neue Linie nur, wenn die KI-Runde (``ki_tempo.rundenzeit``) dadurch kürzer wird.

Der Bogen beginnt und endet nicht schlagartig: Ein zweiter Zusatz bremst die Änderung der Krümmung, so dass sie sich über rund
``UEBERGANG_M`` aufbaut wie auf den Linien des Spiels. Ohne ihn sprang sie innerhalb von 15 m auf den vollen Wert. Aus 320 km/h kam die KI
in einer Kurve mit 75 m Radius dann 3 m weit von ihrer Linie ab und war langsamer als vorher (Fahrtests ``kx_zr3``, ``km_madrid``).
Danach fehlten dort noch 2 m. Das lag nicht am Bogen, sondern am zu späten Kurvenanfang der KI (``kurvenlinien``); ein weicheres Einlenken
davor hielt die KI zwar auch auf der Linie, kostete aber 0,1–0,8 s je Runde und ist seit 26.12.2026 wieder draußen.

Verfahren: Um die jeweils letzte Linie linearisiert (wie ``rennlinie.minimale_kruemmung``). Die Aufgabe ist dann konvex, ein
Innere-Punkte-Verfahren löst sie; je Schritt ein zyklisches System mit sieben Diagonalen (``band_loesen``).
"""
from __future__ import annotations

import math
from typing import List, Tuple

import numpy as np

#: Kurven mit diesem engsten Radius (m) bekommen den gleichmäßigen Bogen
R_VON, R_BIS = 50.0, 170.0
#: Gewicht und Potenz des Zusatzes A·κ₀²·|κ/κ₀|^p (κ₀ = Spitze der Kurve)
GEWICHT, POTENZ = 2.0, 12
#: Übergang: Zusatz B·κ₀²·|κ'·Länge/κ₀|^q auf die Änderung der Krümmung. 35 m ergeben Übergänge von 40–60 m. Gemessen an 154 Kurven der
#: Spiel-Linien mit 50–170 m Radius: am Eingang im Median 35–51 m, nur 5 % unter 26–31 m (``ki_schnelle_kurven.md``)
UEBERGANG_M, UEBERGANG_GEWICHT, UEBERGANG_POTENZ = 35.0, 1.0, 4
#: Stützstellenabstand (m), Durchläufe, Abbruch bei kleinerer Verschiebung (m)
SCHRITT_M, DURCHLAEUFE, TOLERANZ_M = 3.0, 15, 0.02
#: Mindestgewinn der KI-Runde (s) je Streckenteil
MIN_GEWINN_S = 0.02
#: Mindestabstand zweier Kurvenspitzen, Suchweite um ihren Ort und längster Bogen je Seite (m)
SPITZEN_ABSTAND_M, SUCHWEITE_M, BOGEN_MAX_M = 40.0, 45.0, 250.0


def band_loesen(band: np.ndarray, rhs: np.ndarray, m: int = 64) -> np.ndarray:
    """Zyklisches System mit 2k + 1 Diagonalen lösen; ``band[d + k][i]`` = Eintrag (i, i + d). Blöcke der Länge ``m`` mit je k
    Trennern, gebündelt mit ``np.linalg.solve`` (rund 10 ms bei 3.000 Unbekannten und sieben Diagonalen)."""
    band = np.asarray(band)
    n, k = len(rhs), (len(band) - 1) // 2
    p = max(2, n // (m + k))
    grenzen = np.linspace(0, n, p + 1).astype(int)
    laenge = np.diff(grenzen) - k                                           # innere Unbekannte je Block
    M = int(laenge.max())
    A, R = np.zeros((p, M, M)), np.zeros((p, M, 1 + 2 * k))
    innen, gueltig = np.zeros((p, M), int), np.zeros((p, M), bool)
    trenner = np.stack([grenzen[:-1] + j for j in range(k)], 1)             # je Block die ersten k Unbekannten
    for b in range(p):
        innen[b, :laenge[b]], gueltig[b, :laenge[b]] = np.arange(grenzen[b] + k, grenzen[b + 1]), True
    zeile, b = np.arange(M), np.arange(p)
    for d in range(-k, k + 1):
        j = zeile + d
        ok = (j >= 0) & (j < M)
        A[:, zeile[ok], j[ok]] = np.where(gueltig[:, ok] & gueltig[:, j[ok]], band[d + k][innen][:, ok], 0.0)
    A[:, zeile, zeile] = np.where(gueltig, A[:, zeile, zeile], 1.0)
    R[:, :, 0] = np.where(gueltig, rhs[innen], 0.0)
    for j in range(k):
        for z in range(k):
            if j <= z:                                                      # j-te innere Unbekannte und Trenner z davor
                R[:, j, 1 + z] = band[z - j][innen[:, j]]
            if z + j < k:                                                   # j-te von hinten und Trenner z dahinter
                e = laenge - 1 - j
                R[b, e, 1 + k + z] = band[k + z + 1 + j][innen[b, e]]
    Y = np.linalg.solve(A, R)                                               # innen = Y0 − Y · (Trenner davor, Trenner dahinter)
    S, t, danach = np.zeros((k * p, k * p)), rhs[trenner].reshape(-1).copy(), np.roll(b, -1)
    for z in range(k):
        i, r = trenner[:, z], k * b + z
        for d in range(-k, k + 1):
            w, stelle = band[d + k][i], z + d
            if 0 <= stelle < k:
                S[r, k * b + stelle] += w
                continue
            q = b if stelle >= k else np.roll(b, 1)
            y = Y[q, stelle - k] if stelle >= k else Y[q, laenge[q] + stelle]
            t[r] -= w * y[:, 0]
            for c in range(k):
                np.add.at(S, (r, k * q + c), -w * y[:, 1 + c])
                np.add.at(S, (r, k * danach[q] + c), -w * y[:, 1 + k + c])
    xs = np.linalg.solve(S, t)
    s = xs.reshape(-1, k)
    x = np.empty(n)
    x[trenner.reshape(-1)] = xs
    q = Y[:, :, 0] - np.einsum("bjc,bc->bj", Y[:, :, 1:1 + k], s) - np.einsum("bjc,bc->bj", Y[:, :, 1 + k:], s[danach])
    x[innen[gueltig]] = q[gueltig]
    return x


def _verschiebung(mitte, quelle, bezug, lo, hi, fest, sprung=None, max_iter: int = 80, rest_m: float = 5e-4) -> np.ndarray:
    """Seitlicher Versatz x mit kleinster Summe y² + GEWICHT·bezug²·|y/bezug|^POTENZ, y = x₋₁ + mitte·x + x₊₁ + quelle, in [lo, hi];
    ``fest``: Versatz 0. ``bezug`` = inf: nur y². ``sprung``: Bezug (Maß von y₊₁ − y) und Gewicht des Übergangs je Stelle, dazu kommt dann
    Summe gewicht·|(y₊₁ − y)/maß|^UEBERGANG_POTENZ.

    Innere-Punkte-Verfahren (konvexe Aufgabe): Die Ränder werden nie berührt. Ein Newton-Schritt mit Abschneiden am Rand macht dort
    Knicke, deren Krümmung die hohe Potenz so teuer macht, dass er stecken bleibt."""
    p, frei, qp = POTENZ, ~fest & (hi - lo > 1e-6), UEBERGANG_POTENZ
    mass, gew = sprung if sprung is not None else (np.ones(len(mitte)), np.zeros(len(mitte)))
    x = np.zeros(len(mitte))
    if not frei.any():
        return x
    u = np.where(np.isfinite(bezug), bezug, 1.0)
    a = np.where(np.isfinite(bezug), GEWICHT, 0.0)
    mal = lambda v: np.roll(v, 1) + mitte * v + np.roll(v, -1)              # noqa: E731
    ziel = lambda y: float((y * y + a * u * u * np.abs(y / u) ** p + gew * np.abs((np.roll(y, -1) - y) / mass) ** qp).sum())  # noqa: E731
    luft = np.minimum(0.02, 0.2 * (hi - lo))
    x[frei] = np.clip(0.0, (lo + luft)[frei], (hi - luft)[frei])
    s, r = np.where(frei, x - lo, 1.0), np.where(frei, hi - x, 1.0)         # Abstand zum unteren und oberen Rand
    y = mal(x) + quelle

    def ableitung(y):
        z = np.abs(y / u)
        w = (np.roll(y, -1) - y) / mass
        g = gew * qp * np.sign(w) * np.abs(w) ** (qp - 1) / mass
        return (np.where(frei, mal(2 * y + a * u * p * np.sign(y) * z ** (p - 1) + np.roll(g, 1) - g), 0.0),
                2 + a * p * (p - 1) * z ** (p - 2), gew * qp * (qp - 1) * np.abs(w) ** (qp - 2) / mass ** 2)
    grad, c, c2 = ableitung(y)
    mu = max(float(np.mean(np.abs(grad[frei]) * np.minimum(s, r)[frei])), 1e-9)
    zs, zr = np.where(frei, mu / s, 0.0), np.where(frei, mu / r, 0.0)
    eins, m = np.where(frei, 1.0, 0.0), int(frei.sum())
    for _ in range(max_iter):
        rest = np.abs(x - np.clip(x - grad / 12.0, lo, hi))[frei].max()     # 12 = Diagonale ohne Zusatz: Rest in Metern
        if rest < rest_m:
            break
        mu = 0.1 * float((s * zs + r * zr)[frei].sum()) / (2 * m)
        cn, cv, mn = np.roll(c, -1), np.roll(c, 1), np.roll(mitte, -1)
        # Übergang: y₊₁ − y = −x₋₁ + (1 − mitte)·x + (mitte₊₁ − 1)·x₊₁ + x₊₂
        e1, e2, vor, zurueck = 1.0 - mitte, mn - 1.0, (lambda v, j=1: np.roll(v, -j)), (lambda v, j=1: np.roll(v, j))
        d1 = (c * mitte + cn * mn - vor(c2 * e1) + c2 * e1 * e2 + zurueck(c2 * e2)) * eins * np.roll(eins, -1)
        d2 = (cn - vor(c2 * e2) + c2 * e1) * eins * np.roll(eins, -2)
        d3 = -vor(c2) * eins * np.roll(eins, -3)
        d0 = np.where(frei, cv + mitte * mitte * c + cn + vor(c2) + c2 * e1 ** 2 + zurueck(c2 * e2 ** 2) + zurueck(c2, 2) + zs / s + zr / r, 1.0)
        dx = band_loesen(np.array([np.roll(d3, 3), np.roll(d2, 2), np.roll(d1, 1), d0, d1, d2, d3]), np.where(frei, -grad + mu / s - mu / r, 0.0))
        ds, dr = np.where(frei, mu / s - zs - zs / s * dx, 0.0), np.where(frei, mu / r - zr + zr / r * dx, 0.0)

        def weite(*paare):
            w = 1.0
            for v, d in paare:
                k = d < 0
                if k.any():
                    w = min(w, 0.995 * float(np.min(-v[k] / d[k])))
            return w
        w, wz = weite((s, dx), (r, -dx)), weite((zs, ds), (zr, dr))
        merit = lambda y, s, r: ziel(y) - mu * float((np.log(s) + np.log(r))[frei].sum())     # noqa: E731
        f, steigung = merit(y, s, r), float((grad - mu / s + mu / r)[frei] @ dx[frei])
        while True:
            xn = x + w * dx
            sn, rn, yn = np.where(frei, xn - lo, 1.0), np.where(frei, hi - xn, 1.0), mal(xn) + quelle
            if merit(yn, sn, rn) <= f + 1e-4 * w * steigung or w < 1e-8:
                break
            w *= 0.5
        x, y, s, r = xn, yn, sn, rn
        zs, zr = zs + wz * ds, zr + wz * dr
        grad, c, c2 = ableitung(y)
    return x


def _spitzen(ak: np.ndarray, h: float) -> List[int]:
    n, w = len(ak), int(SPITZEN_ABSTAND_M / h)
    fenster = np.max([np.roll(ak, j) for j in range(-w, w + 1)], axis=0)
    return [int(i) for i in np.flatnonzero((ak >= fenster) & (ak > 1.0 / R_BIS))]


def verteilen(ml, alpha, sicherheit: float) -> Tuple[np.ndarray, dict]:
    """Neuer Versatz auf dem feinen Bezugsgitter und Bericht (``kurven``: Ort s, Radius vorher und nachher), ohne Annahmeprüfung."""
    from . import rennlinie as rl
    L, ref, mf = ml.laenge, ml.ref, len(ml.ref.s)
    n = max(32, int(round(L / SCHRITT_M)))
    links, rechts = ref.punkt(ml.wl)[:, [0, 2]], ref.punkt(-ml.wr)[:, [0, 2]]
    fenster = int(math.ceil(60.0 / ml.ds))
    pkt, s_ml = ref.punkt(alpha)[:, [0, 2]], ref.s.copy()
    abstand = lambda a, b: (a - b + L / 2) % L - L / 2                      # noqa: E731
    schnell, pins, weit, vorher, runde = None, [], np.inf, None, 0
    for runde in range(1, DURCHLAEUFE + 1):
        lin = rl._linie_abtasten(pkt, n, s_ml, L)
        h, kappa, sm = lin["h"], lin["kappa"], lin["s_ml"]
        glatt = rl.periodisch_gauss(kappa, 4.0 / h)
        ak = np.abs(glatt)
        if schnell is None:                                                 # einmal festlegen, was schnell und was fest ist
            alle = _spitzen(ak, h)
            schnell = [dict(s=float(sm[i]), seite=float(np.sign(glatt[i])), r_vorher=float(1 / ak[i])) for i in alle if 1 / ak[i] >= R_VON]
            for i in (i for i in alle if 1 / ak[i] < R_VON):                # bis die Krümmung auf ein Viertel gefallen ist
                a = b = 0
                while a * h < 15 or (ak[(i - a) % n] > 0.25 * ak[i] and a * h < 200):
                    a += 1
                while b * h < 15 or (ak[(i + b) % n] > 0.25 * ak[i] and b * h < 200):
                    b += 1
                pins.append((float(sm[(i - a) % n]), float(sm[(i + b) % n])))
            if not schnell:
                break
            if not pins:                                                    # nur schnelle Kurven: an der geradesten Stelle festhalten
                i = int(np.argmin(rl.periodisch_gauss(ak, 60.0 / h)))
                pins.append((float(sm[i]), float(sm[(i + 2) % n])))
        j0 = np.round(sm / ml.ds).astype(int) % mf
        dl, sl = rl.strahl_schnitt(lin["pos"], lin["nl"], links, j0, fenster, mit_winkel=True)
        dr, sr = rl.strahl_schnitt(lin["pos"], -lin["nl"], rechts, j0, fenster, mit_winkel=True)
        if not (np.isfinite(dl).all() and np.isfinite(dr).all()):
            return np.asarray(alpha, float).copy(), {"kurven": [], "abbruch": "Normale schneidet Fahrbahnrand nicht"}
        lo = np.minimum(-(dr - sicherheit / np.maximum(sr, 0.5)), 0.0)
        hi = np.maximum(dl - sicherheit / np.maximum(sl, 0.5), 0.0)
        fest = np.zeros(n, bool)
        for a, b in pins:
            fest |= (sm - a) % L <= (b - a) % L
        bezug = np.full(n, np.inf)
        for q in schnell:
            nah = np.flatnonzero((np.abs(abstand(sm, q["s"])) < SUCHWEITE_M) & ~fest & (glatt * q["seite"] > 0))
            if not len(nah):
                continue
            i = int(nah[np.argmax(ak[nah])])
            q["r_nachher"] = float(1 / ak[i])
            for r in (1, -1):
                j = 0 if r == 1 else 1
                while j * h < BOGEN_MAX_M and not fest[(i + r * j) % n] and glatt[(i + r * j) % n] * q["seite"] > 0:
                    x = (i + r * j) % n
                    bezug[x] = min(bezug[x], ak[i])
                    j += 1
        # Übergang: gilt auch kurz vor dem Bogen, wo die Linie noch gerade ist
        w = int(1.5 * UEBERGANG_M / h)
        rand = np.min([np.roll(bezug, j) for j in range(-w, w + 1)], axis=0)
        da = np.isfinite(rand)
        k0 = np.where(da, rand, 1.0) * h * h
        d = _verschiebung(-2 + (h * kappa) ** 2, h * h * kappa, bezug * h * h, np.maximum(lo, -weit), np.minimum(hi, weit), fest,
                          sprung=(k0 * h / UEBERGANG_M, np.where(da, UEBERGANG_GEWICHT * k0 ** 2, 0.0)))
        gross = float(np.abs(d).max())
        if vorher is not None and gross > 0.6 * vorher:                     # schwingt oder kommt kaum voran: kürzere Schritte
            weit = 0.5 * min(weit, gross)
        vorher = gross
        pkt, s_ml = lin["pos"] + d[:, None] * lin["nl"], sm
        if gross < TOLERANZ_M:
            break
    if not schnell:
        return np.asarray(alpha, float).copy(), {"kurven": []}
    lin = rl._linie_abtasten(pkt, max(64, int(round(L / 0.5))), s_ml, L)
    s_auf = np.unwrap(lin["s_ml"], period=L)
    s_auf -= np.floor(s_auf[0] / L) * L
    neu = rl.strahl_schnitt(ref.pos[:, [0, 2]], ref.nl, lin["pos"], np.searchsorted(s_auf, ref.s) % len(lin["pos"]), 40)
    if not np.isfinite(neu).all():
        return np.asarray(alpha, float).copy(), {"kurven": [], "abbruch": "Rückprojektion auf die Mittellinie"}
    return np.clip(neu, -(ref.wr - sicherheit / 2), ref.wl - sicherheit / 2), {"kurven": schnell, "durchlaeufe": runde}


def _radien_eintragen(ml, alpha, kurven: List[dict]) -> None:
    """``r_nachher`` jeder Kurve aus der endgültigen Linie (verworfene Streckenteile behalten ihren Radius)."""
    from . import rennlinie as rl
    L = ml.laenge
    lin = rl._linie_abtasten(ml.ref.punkt(alpha)[:, [0, 2]], max(32, int(round(L / SCHRITT_M))), ml.ref.s.copy(), L)
    glatt = rl.periodisch_gauss(lin["kappa"], 4.0 / lin["h"])
    for q in kurven:
        nah = (np.abs((lin["s_ml"] - q["s"] + L / 2) % L - L / 2) < SUCHWEITE_M) & (glatt * q["seite"] > 0)
        q["r_nachher"] = float(1.0 / np.abs(glatt[nah]).max()) if nah.any() else None


def ausrunden(ml, alpha, sicherheit: float) -> Tuple[np.ndarray, dict]:
    """Schnelle Kurven ausrunden und je Streckenteil nur behalten, was die KI-Runde verkürzt. Rückgabe (Versatz, Bericht)."""
    from . import ki_tempo
    alpha = np.asarray(alpha, float)
    neu, info = verteilen(ml, alpha, sicherheit)
    unterschied = np.abs(neu - alpha)
    if not info["kurven"] or unterschied.max() < TOLERANZ_M:
        return alpha.copy(), dict(info, teile=[])
    n = len(alpha)
    anders = unterschied > 0.005
    start = 0 if anders.all() else int(np.argmin(anders))
    reihe = (start + np.arange(n)) % n
    folge, teile, i = anders[reihe], [], 0
    while i < n:
        if not folge[i]:
            i += 1
            continue
        e = i
        while e < n and folge[e:e + 12].any():
            e += 1
        if unterschied[reihe[i:e]].max() >= TOLERANZ_M:
            teile.append(reihe[i:e])
        i = e

    def zeit(a):
        p = ml.ref.punkt(a)
        p[:, 1] = ml.hoehe_quer(ml.ref, a)
        return ki_tempo.rundenzeit(p)
    aus, bericht = alpha.copy(), []
    beste = vorher = zeit(aus)
    for T in teile:
        wahl = None
        for anteil in (1.0, 0.5):
            probe = aus.copy()
            probe[T] = alpha[T] + anteil * (neu[T] - alpha[T])
            t = zeit(probe)
            if t < beste - MIN_GEWINN_S and (wahl is None or t < wahl[0]):
                wahl = (t, probe, anteil)
            elif anteil == 1.0 and t > beste + 0.5:                         # deutlich langsamer: die halbe Verschiebung lohnt nicht
                break
        bericht.append(dict(von_m=round(float(ml.ref.s[T[0]]), 1), bis_m=round(float(ml.ref.s[T[-1]]), 1),
                            anteil=wahl[2] if wahl else 0.0, gewinn_s=round(beste - wahl[0], 3) if wahl else 0.0))
        if wahl:
            beste, aus = wahl[0], wahl[1]
    _radien_eintragen(ml, aus, info["kurven"])
    return aus, dict(info, teile=bericht, ki_runde_vorher_s=round(vorher, 3), ki_runde_nachher_s=round(beste, 3))
