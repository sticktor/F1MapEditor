"""Fahrbahnbreite einzelner Kontrollpunkte örtlich halten (Erstnutzer-Test 28.12.2026).

Der Generator interpoliert die Breite nur zwischen Punkten mit eigenem Wert. Ein einziger Punkt mit 18 m machte deshalb die ganze
Runde 18 m breit. Wie bei der Querneigung (``neigung.set_values``) schreibt der Editor beim Ändern die Nachbarpunkte auf ihre
bisherige Breite fest; der Generator und gespeicherte Projekte bleiben, wie sie sind.
"""

from __future__ import annotations

from .neigung import interpoliert
from .project import point_xyz

KEYS = ("breite", "breite_links", "breite_rechts")
STANDARD = 12.0           # wie strecke.definition (fahrbahn.breite)


def _halften(werte):
    """(links, rechts) aus ``breite``/``breite_links``/``breite_rechts``; None = nicht angegeben."""
    if not isinstance(werte, dict):
        return None, None
    gesamt = werte.get("breite")
    links = rechts = float(gesamt) / 2 if gesamt is not None else None
    if werte.get("breite_links") is not None:
        links = float(werte["breite_links"])
    if werte.get("breite_rechts") is not None:
        rechts = float(werte["breite_rechts"])
    return links, rechts


def standard(raw):
    """Halbbreiten der ganzen Strecke (``fahrbahn``)."""
    links, rechts = _halften(raw.get("fahrbahn"))
    return STANDARD / 2 if links is None else links, STANDARD / 2 if rechts is None else rechts


def wirksam(raw, closed):
    """[(links, rechts)] je Kontrollpunkt wie im Generator, ohne Abschnitte."""
    punkte, basis = raw["mittellinie"].get("punkte", []), standard(raw)
    eigene = [_halften(p) for p in punkte]
    seiten = [interpoliert(punkte, [(i, e[k]) for i, e in enumerate(eigene) if e[k] is not None], closed, basis[k])
              for k in (0, 1)]
    return list(zip(*seiten))


def _setzen(punkt, links, rechts):
    for key in KEYS:
        punkt.pop(key, None)
    if abs(links - rechts) < 1e-6:
        punkt["breite"] = round(links + rechts, 3)
    else:
        punkt["breite_links"], punkt["breite_rechts"] = round(links, 3), round(rechts, 3)


def _aufraeumen(raw):
    """Entsprechen alle Punktbreiten dem Standard der Strecke, verschwinden sie (eigene linke/rechte Werte nie)."""
    basis = standard(raw)
    if any(isinstance(p, dict) and (p.get("breite_links") is not None or p.get("breite_rechts") is not None)
           for p in raw["mittellinie"]["punkte"]):
        return
    for p in raw["mittellinie"]["punkte"]:
        links, rechts = _halften(p)
        if (links is not None and abs(links - basis[0]) > 1e-6) or (rechts is not None and abs(rechts - basis[1]) > 1e-6):
            return
    for p in raw["mittellinie"]["punkte"]:
        if isinstance(p, dict):
            for key in KEYS:
                p.pop(key, None)


def nachbarn_halten(raw, index, vorher, closed):
    """Nach einer Änderung an Punkt ``index``: Die Nachbarn ohne eigene Breite behalten ihre bisherige (``vorher`` =
    ``wirksam`` vor der Änderung). Ein geleerter Wert hält nichts fest, er gibt die Stelle wieder frei."""
    punkte = raw["mittellinie"]["punkte"]
    n = len(punkte)
    if any(w is not None for w in _halften(punkte[index])):
        for j in (index - 1, index + 1):
            if closed:
                j %= n
            if not 0 <= j < n or j == index:
                continue
            eigen = _halften(punkte[j])
            if None not in eigen:
                continue
            if not isinstance(punkte[j], dict):
                x, y, z = point_xyz(punkte[j])
                punkte[j] = {"x": x, "y": y, "z": z}
            _setzen(punkte[j], *(e if e is not None else v for e, v in zip(eigen, vorher[j])))
    else:
        _aufraeumen(raw)


def standard_geaendert(raw, vorher):
    """Neue Breite der ganzen Strecke: Punkte, die genau auf dem alten Standard ``vorher`` standen, ziehen mit."""
    ml = raw.get("mittellinie") or {}
    if ml.get("art") != "kontrollpunkte":
        return
    neu = standard(raw)
    for p in ml.get("punkte", []):
        eigen = _halften(p)
        if None not in eigen and abs(eigen[0] - vorher[0]) < 1e-6 and abs(eigen[1] - vorher[1]) < 1e-6:
            _setzen(p, *neu)
    _aufraeumen(raw)
