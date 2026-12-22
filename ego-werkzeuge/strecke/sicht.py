"""Sichtlinien über dem Gelände (C2 Tribünen, ``docs/mapeditor/assistenten_plan.md`` §5).

``sichtbar`` prüft je Ziel, ob die Linie vom Auge (Punkt + Augenhöhe) zum Ziel über der Höhenkarte bleibt. Ohne
Höhenkarte folgt die Grundfläche der Strecke (harmonisch zwischen Strecken- und Lochrand), dann verdeckt nichts.
"""

from __future__ import annotations

import numpy as np

#: Stützpunkte je Sichtlinie (Anfang und Ende ausgenommen)
SCHRITTE = 8
#: Spielraum über dem Gelände (m): kleine Kuppen verdecken nicht
SPIELRAUM_M = 1.0


def sichtbar(auge_xz, auge_y, ziele_xz, ziele_y, karte=None) -> np.ndarray:
    """Maske der sichtbaren Ziele (n,) vom Auge (x, z) in Höhe ``auge_y``; ``karte``: ``hoehenkarte.Hoehenkarte``."""
    ziele_xz = np.asarray(ziele_xz, float).reshape(-1, 2)
    ziele_y = np.asarray(ziele_y, float).reshape(-1)
    if karte is None or not len(ziele_xz):
        return np.ones(len(ziele_xz), bool)
    t = np.linspace(0.0, 1.0, SCHRITTE + 2)[1:-1]
    a = np.asarray(auge_xz, float).reshape(1, 1, 2)
    p = a + (ziele_xz[:, None, :] - a) * t[None, :, None]
    linie = float(auge_y) + (ziele_y[:, None] - float(auge_y)) * t[None, :]
    boden = karte.abtasten(p[..., 0], p[..., 1])
    verdeckt = np.isfinite(boden) & (boden > linie + SPIELRAUM_M)
    return ~verdeckt.any(1)
