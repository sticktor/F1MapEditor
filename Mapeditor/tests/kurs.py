"""Einfache geschlossene Rundkurse mit bekannten Radien für Tests der KI-Linie (Bremslinien, Kurvennummern; 23.12.2026).

Auch ``ego-werkzeuge/tests/bremsvorgaenge_test.py`` nutzt dieses Modul."""

import math

import numpy as np

#: Abstand der KI-Tore wie im Generator (m)
TOR_M = 15.0


def linie(teile, tor_m=TOR_M):
    """Geschlossener Rundkurs aus ``(Länge, Radius)``; Radius None = gerade, negativ = rechts. Rückgabe: (Tore x/z, Stationen der Teile).

    Den Rückweg bilden zwei Linksbögen mit R 450 m und eine Gerade: Dort muss niemand bremsen."""
    punkte, x, z, w, orte, s = [], 0.0, 0.0, 0.0, [], 0.0
    for laenge, radius in teile:
        orte.append(s)
        n = max(1, int(round(laenge)))
        for _ in range(n):
            punkte.append((x, z))
            w += (laenge / n) / radius if radius else 0.0
            x, z = x + laenge / n * math.cos(w), z + laenge / n * math.sin(w)
        s += laenge
    # Rückweg (Dubins, links–gerade–links): Mittelpunkte der Bögen liegen links von Ende und Anfang
    R = 450.0
    m0, m1 = np.array([x - R * math.sin(w), z + R * math.cos(w)]), np.array([0.0, R])
    d = m1 - m0
    g = math.atan2(d[1], d[0])
    bogen0, bogen1 = (g - w) % (2 * math.pi), (0.0 - g) % (2 * math.pi)
    rest = [m0 + R * np.array([math.sin(w + t), -math.cos(w + t)]) for t in np.arange(0.0, bogen0, 1.0 / R)]
    rest += [rest[-1] + d / np.hypot(*d) * s_ for s_ in np.arange(1.0, np.hypot(*d), 1.0)]
    rest += [m1 + R * np.array([math.sin(g + t), -math.cos(g + t)]) for t in np.arange(1.0 / R, bogen1, 1.0 / R)]
    alle = np.vstack([np.array(punkte), np.array(rest)])
    weg = np.r_[0.0, np.cumsum(np.hypot(*np.diff(np.vstack([alle, alle[:1]]), axis=0).T))]
    n = int(round(weg[-1] / tor_m))
    ziel = np.arange(n) * weg[-1] / n
    voll = np.vstack([alle, alle[:1]])
    return np.column_stack([np.interp(ziel, weg, voll[:, k]) for k in (0, 1)]), orte


def ai_daten(tore, kurven):
    """AISplineData mit Haupttoren, zwei Boxentoren und den Kurvenlinien (Anfangs-, End-Tor)."""
    n = len(tore)
    gates = [{"id": i, "name": "ai_gate_track_%03d" % i, "position": [float(x), 0.0, float(z)], "progress": i / n} for i, (x, z) in enumerate(tore)]
    gates += [{"id": n + i, "name": "ai_gate_track_pit_%03d" % i, "position": [0.0, 0.0, 30.0 + i], "progress": i / 2} for i in range(2)]
    return {"gates": gates, "brake_lines": [], "corner_start_lines": [{"id": i, "gate_id": a} for i, (a, _e) in enumerate(kurven)],
            "corner_end_lines": [{"id": i, "gate_id": e} for i, (_a, e) in enumerate(kurven)]}
