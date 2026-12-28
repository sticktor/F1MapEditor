"""Boxengasse ändern, ohne die Boxen des Originals zu verlieren (27.12.2026, docs/original_1zu1.md).

Der Import beschreibt die Boxengasse nur ungefähr: fester Abstand zur Strecke, 11 Boxen in der Mitte. In den Originalen liegt die Fahrspur
woanders und die Boxen weit daneben (Suzuka 13 m, Zandvoort 7 m). Verlängert jemand nur die Ausfahrt, läge die neue Gasse sonst im
Boxengebäude und die Boxen rutschten mit. Deshalb misst ``lage`` die Gasse des Originals, und ``angleichen`` gibt dem Generator Abstand,
Breite und Fahrspur dieser Gasse vor. Ändert der Nutzer Seite, Abstand, Breite oder Form selbst, gelten seine Angaben.
"""
from __future__ import annotations

import copy
from typing import Optional

import numpy as np

#: Angaben, mit denen der Nutzer die Lage der Gasse selbst bestimmt; Ein- und Ausfahrt, Tempolimit-Linien und Spuren gehören nicht dazu
EIGENE_LAGE = ("seite", "breite", "abstand_fahrbahn", "verlauf", "hinter_box_m", "gebaeude", "gebaeude_modell", "gebaeude_tiefe_m", "box_abstand_m",
               "mauer_abstand_m", "mauer_dicke", "aktiv")
#: Garagentor hinter der Mitte einer Box (m), wie beim Generator
TOR_M = 3.0
#: Zwischen Fahrbahn und Gasse bleibt mindestens so viel Platz für die Boxenmauer (m)
MAUER_PLATZ_M = 1.6
#: So weit (m) liegen die Boxen mindestens innerhalb des Stücks, in dem die Gasse ihre volle Breite hat
BOX_RESERVE_M = 5.0
#: So weit (m) vor der ersten und hinter der letzten Box steht noch keine neue Barriere: Dort beginnt das Boxengebäude
BOX_FREI_M = 18.0


def lage(teil: dict, boxen: dict, linie, seite: str) -> Optional[dict]:
    """Lage der Boxengasse des Originals neben der Projektstrecke. ``teil``: ``original_umbau.boxen_teil``, ``boxen``: Nummer → Ort,
    ``linie``: ``original_gelaende.Linie`` der neuen Strecke. None, wenn sie auf der anderen Seite liegt oder nicht messbar ist.

    ``s``/``innen``/``mitte``: je KI-Tor der vollen Gasse Station, Abstand des inneren Rands und der Fahrspur vom Fahrbahnrand;
    ``tor``: Abstand der Garagentore, ``boxen_s``: Stationen der ersten und letzten Box."""
    from .original_gelaende import _querlage
    if not boxen:
        return None
    vz = 1.0 if seite == "links" else -1.0
    B = np.array([boxen[k] for k in sorted(boxen)], float)
    sb, db = _querlage(linie, B, np.zeros(len(B)))
    P = np.array([g["position"] for g in teil["tore"]], float)
    s, d = _querlage(linie, P, np.zeros(len(P)))
    if np.median(vz * db) <= 0:
        return None
    halb = lambda x: (lambda w: w[2] if vz > 0 else -w[3])(linie.an(x))      # noqa: E731
    # innerer Rand der Spur: zur Strecke hin, bei Boxen rechts also links
    innen_typ, vz_rand = ("right_track_limit", 1.0) if vz > 0 else ("left_track_limit", -1.0)
    kante = np.array([next(float(w["length"]) for w in g["waypoints"] if w["type"] == innen_typ) for g in teil["tore"]]) * vz_rand
    mitte = vz * d - halb(s)
    innen = mitte - kante
    L = linie.L
    rel = lambda x: np.mod(np.asarray(x, float) - sb[0] + L / 2, L) - L / 2                       # noqa: E731  Meter ab der ersten Box
    voll = (np.abs(rel(s)) < 900.0) & (innen > 0.5)                                                  # von der Fahrbahn getrennt
    an_boxen = voll & (rel(s) > rel(sb).min() - 10.0) & (rel(s) < rel(sb).max() + 10.0)
    if an_boxen.sum() < 2:
        return None
    # zusammenhängend um die Boxen herum
    folge = np.argsort(rel(s))
    r = rel(s)[folge]
    gut = voll[folge]
    k0 = int(np.flatnonzero(an_boxen[folge])[0])
    a = k0
    while a > 0 and gut[a - 1] and r[a] - r[a - 1] < 60.0:
        a -= 1
    e = k0
    while e < len(r) - 1 and gut[e + 1] and r[e + 1] - r[e] < 60.0:
        e += 1
    nr = folge[a:e + 1]
    return {"s": s[nr], "rel": r[a:e + 1], "innen": innen[nr], "mitte": mitte[nr], "tor": float(np.median(vz * db - halb(sb))) + TOR_M,
            "boxen_rel": (float(rel(sb).min()), float(rel(sb).max())), "bezug": float(sb[0]), "L": L}


def eigene_lage(box: dict, box0: dict) -> bool:
    """Hat der Nutzer die Lage der Gasse selbst geändert?"""
    from .original import _nahe
    return not all(_nahe(box.get(k), box0.get(k), 0.05) for k in EIGENE_LAGE)


def angleichen(definition: dict, param: dict, m: dict, start: float = 0.0) -> tuple:
    """(Definition mit der gemessenen Lage der Gasse, bleiben die Boxen des Originals stehen?). ``param``: vollständige Parameter der neuen
    Strecke, ``m``: ``lage``, ``start``: Meter der Ziellinie auf der Eingabelinie (``Mittellinie.s_start``).

    Die Garagen und ihr Gebäude sind die des Originals: Das neue Band endet am Tor, an den Boxen steht keine neue Barriere."""
    d = copy.deepcopy(definition)
    box = d.setdefault("boxengasse", {})
    p = param["boxengasse"]
    vor, nach, L = float(p["einfahrt_vor_start_m"]), float(p["ausfahrt_nach_start_m"]), m["L"]
    ein = float(np.mod(-vor - m["bezug"] + L / 2, L) - L / 2)                                       # Beginn der Einfahrt, Meter ab der ersten Box
    U = vor + nach
    an_boxen = (m["rel"] >= m["boxen_rel"][0] - 10.0) & (m["rel"] <= m["boxen_rel"][1] + 10.0)
    innen, mitte = float(np.median(m["innen"][an_boxen])), float(np.median(m["mitte"][an_boxen]))
    innen = max(innen, MAUER_PLATZ_M)
    breite = max(m["tor"] - innen, 8.0)
    # Stützstellen an festen Orten, damit eine längere Ein- oder Ausfahrt die übrige Gasse nicht verändert
    fest = np.arange(np.ceil((ein + 5.0) / 40.0), np.floor((ein + U - 5.0) / 40.0) + 1) * 40.0 - ein
    u = np.r_[0.0, fest, U] if len(fest) else np.array([0.0, U])
    abstand = np.interp(ein + u, m["rel"], m["innen"])
    abstand = np.clip(np.where(np.abs(abstand - innen) < 0.4, innen, abstand), 0.0, None)            # kleine Schwankungen glatt
    abstand = np.maximum(abstand, MAUER_PLATZ_M)
    box["verlauf"] = [[round(float(x), 1), round(float(y), 2)] for x, y in zip(u, abstand)]
    box["breite"] = round(breite, 2)
    box["spur_versatz_m"] = round(max(breite / 2.0 - (mitte - innen), 0.0), 2)
    # volle Breite hat die Gasse erst nach Anlauf und Übergang
    rand = float(p["anlauf_m"]) + BOX_RESERVE_M
    bleiben = ein + rand <= m["boxen_rel"][0] and ein + U - rand >= m["boxen_rel"][1]
    if bleiben:
        box["gebaeude"], box["hinter_box_m"] = False, 0.5
        a, e = (float(np.mod(m["bezug"] + x + start, L)) for x in (m["boxen_rel"][0] - BOX_FREI_M, m["boxen_rel"][1] + BOX_FREI_M))
        seite = d.setdefault("seitenraum", {})
        d["seitenraum"] = dict(seite, abschnitte=list(seite.get("abschnitte") or []) + [
            {"von_s": round(x, 1), "bis_s": round(y, 1), "seite": p["seite"], "barriere": False, "barriere_abstand": 1.0, "gruenstreifen_breite": 0.2,
             "auslauf": "asphalt", "quelle": "original"} for x, y in ([(a, e)] if a < e else [(a, L), (0.0, e)]) if y - x > 0.05])
    return d, bool(bleiben)
