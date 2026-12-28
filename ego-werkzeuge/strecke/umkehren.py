"""Definition einer importierten Spielstrecke in Gegenrichtung (27.12.2026, docs/original_1zu1.md).

Der Editor kehrt die Fahrtrichtung um, indem er die Daten umschreibt (``mapeditor/umkehren.py``). Will der Bau dabei das Original
behalten, braucht er zum Vergleich denselben Schritt für den Stand des Imports. Dieselben Regeln, nur für das, was ein Import liefert
(Kontrollpunkte, keine Segmente, keine Kameras). ``Mapeditor/tests/test_original.py`` prüft, dass beide dasselbe ergeben.
"""
from __future__ import annotations

import copy
import math

ANDERE_SEITE = {"links": "rechts", "rechts": "links"}
BOX_STANDARD = {"seite": "rechts", "einfahrt_vor_start_m": 400.0, "ausfahrt_nach_start_m": 400.0, "anlauf_m": 50.0, "limiter_release_m": 50.0}
POLE_STANDARD = "links"


def _ort(p):
    if isinstance(p, dict):
        return float(p["x"]), float(p.get("y", p.get("hoehe", 0.0))), float(p["z"])
    return float(p[0]), float(p[2]) if len(p) > 2 else 0.0, float(p[1])


def _seiten_tauschen(e):
    links, rechts = e.pop("breite_links", None), e.pop("breite_rechts", None)
    if rechts is not None:
        e["breite_links"] = rechts
    if links is not None:
        e["breite_rechts"] = links
    if e.get("querneigung_grad"):
        e["querneigung_grad"] = -e["querneigung_grad"]


def _ordnen(liste, von, bis, laenge, seite=None):
    """Nach dem Beginn sortieren, wenn sich keine zwei Einträge überlappen; sonst entscheidet die Reihenfolge, wer gewinnt."""
    weit = lambda a, b: (float(b) - float(a)) % laenge       # noqa: E731

    def trifft(a, b):
        if seite and "beide" not in (a.get(seite, "beide"), b.get(seite, "beide")) and a.get(seite) != b.get(seite):
            return False
        return weit(a[von], b[von]) < (weit(a[von], a[bis]) or laenge)
    if any(e.get(von) is None or e.get(bis) is None for e in liste):
        return
    if not any(trifft(a, b) for i, a in enumerate(liste) for j, b in enumerate(liste) if i != j):
        liste.sort(key=lambda e: float(e[von]))


def definition_umkehren(d: dict, laenge: float) -> dict:
    """Kopie von ``d`` andersherum befahren; ``laenge``: genaue Rundenlänge (``Mittellinie.laenge``). Die Strecke bleibt, wo sie ist:
    Ziellinie und Boxengasse am Ort, links ↔ rechts, aus ``s`` wird ``Rundenlänge − s``."""
    roh, L = copy.deepcopy(d), float(laenge)
    ml = roh["mittellinie"]
    if ml.get("art") != "kontrollpunkte" or ml.get("umkehren"):
        raise ValueError("only control points can be reversed")
    punkte = ml.get("punkte") or []
    for p in punkte:
        if isinstance(p, dict):
            _seiten_tauschen(p)
    n = len(punkte)
    if n >= 3:
        ende = n - 1 if math.dist(_ort(punkte[0]), _ort(punkte[-1])) < 1e-3 else n
        punkte[:] = [punkte[i] for i in [0] + list(range(ende - 1, 0, -1)) + list(range(ende, n))]
    fahrbahn = roh.get("fahrbahn")
    if isinstance(fahrbahn, dict):
        _seiten_tauschen(fahrbahn)

    def strecke(von, bis):
        if float(bis) - float(von) >= L - .1:                # ganze Runde bleibt ganze Runde
            return von, bis
        a, b = -float(bis) % L, -float(von) % L
        return round(a, 1) if a < L - .05 else 0.0, round(b, 1) or round(L, 1)
    for gruppe in ("fahrbahn", "seitenraum"):
        liste = (roh.get(gruppe) or {}).get("abschnitte") or []
        for e in liste:
            if e.get("von_s") is not None and e.get("bis_s") is not None:
                e["von_s"], e["bis_s"] = strecke(e["von_s"], e["bis_s"])
            _seiten_tauschen(e)
            if e.get("seite") in ANDERE_SEITE:
                e["seite"] = ANDERE_SEITE[e["seite"]]
        _ordnen(liste, "von_s", "bis_s", L, "seite" if gruppe == "seitenraum" else None)
    if (fahrbahn or {}).get("asphalt_rot"):
        von, bis = fahrbahn["asphalt_rot"]
        fahrbahn["asphalt_rot"] = list(strecke(von, bis or L))
    neu = lambda s: round((L - float(s)) % L, 1) % L         # noqa: E731  Meter ab der Ziellinie
    drs = (roh.get("drs") or {}).get("zonen") or []
    for z in drs:
        if any(z.get(k) is None for k in ("erkennung_m", "aktivierung_m", "ende_m")):
            continue
        vorher = (float(z["aktivierung_m"]) - float(z["erkennung_m"])) % L
        z["aktivierung_m"], z["ende_m"] = neu(z["ende_m"]), neu(z["aktivierung_m"])
        z["erkennung_m"] = round((z["aktivierung_m"] - vorher) % L, 1) % L
    _ordnen(drs, "aktivierung_m", "ende_m", L)
    for gruppe, name in (("x_mode", "zonen"), ("kurven", "einzeln")):
        liste = (roh.get(gruppe) or {}).get(name) or []
        for e in liste:
            if e.get("von_m") is not None and e.get("bis_m") is not None:
                e["von_m"], e["bis_m"] = neu(e["bis_m"]), neu(e["von_m"])
        _ordnen(liste, "von_m", "bis_m", L)
    sektoren = roh.get("sektoren") or {}
    if sektoren.get("grenzen_m"):
        sektoren["grenzen_m"] = sorted(neu(g) for g in sektoren["grenzen_m"])
    box = roh.get("boxengasse")
    if isinstance(box, dict) and box:
        wert = lambda k: float(box[k]) if box.get(k) is not None else BOX_STANDARD[k]                  # noqa: E731
        box["seite"] = ANDERE_SEITE[box.get("seite") or BOX_STANDARD["seite"]]
        vor, nach = wert("einfahrt_vor_start_m"), wert("ausfahrt_nach_start_m")
        if vor != nach:
            box["einfahrt_vor_start_m"], box["ausfahrt_nach_start_m"] = nach, vor
        if box.get("verlauf"):
            box["verlauf"] = [[round(vor + nach - float(u), 1), a] for u, a in reversed(box["verlauf"])]
        if box.get("limiter_start_m") is not None or box.get("limiter_release_m") is not None:
            beginn = wert("anlauf_m") if box.get("limiter_start_m") is None else float(box["limiter_start_m"])
            box["limiter_start_m"], box["limiter_release_m"] = wert("limiter_release_m"), beginn
    ziel = roh.get("start_ziel")
    if isinstance(ziel, dict) and ziel.get("s"):
        ziel["s"] = round(-float(ziel["s"]) % L, 1) % L
    aufstellung = roh.setdefault("startaufstellung", {})
    aufstellung["pole_seite"] = ANDERE_SEITE[aufstellung.get("pole_seite") or POLE_STANDARD]
    return roh
