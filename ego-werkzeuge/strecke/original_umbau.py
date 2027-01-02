"""Rennlogik des Originals umstellen: Ziellinie verlegt, Fahrtrichtung umgekehrt, Boxengasse geändert (27.12.2026,
docs/original_1zu1.md). Gelände, Gebäude, Zuschauer und Licht bleiben dabei, wo sie sind.

* **Ziellinie** (``ursprung_verschieben``): Die Runde beginnt an einer anderen Stelle, sonst ändert sich nichts. Fortschritt 0 ist im Spiel
  die Zeitnahmelinie, die Startaufstellung steht unabhängig davon (Suzuka 304 m dahinter); beide rücken um denselben Weg. Linie, KI-Tore,
  Kurven und Volumen behalten ihren Ort und bekommen neue Nummern; Zonen, die zur Linie gehören (Anlauf, Safety Car, Startaufstellung),
  wandern mit, alle anderen bleiben liegen.
* **Fahrtrichtung**: Vorbild sind Zandvoort, Österreich und Silverstone, die das Spiel in beiden Richtungen hat. Dort laufen Haupt- und
  Boxenlinie über genau dieselben Knoten zurück, Boxentore der KI liegen gleich (links ↔ rechts), Kurven der Boxengasse tauschen Anfang und
  Ende, und Box n wird Box 13 − n. Die Hauptstrecke bekommt die Fahrlinie des Generators, die Boxengasse ist die umgekehrte des Originals.
* **Boxengasse**: Haupttore und Zonen des Originals bleiben, Boxenlinie, Boxentore, Volumen und Boxenzonen kommen aus dem Generator.

Alle Funktionen rechnen mit dem neutralen Format aus ``spielformat.neutral_aus_strecke`` in Spielkoordinaten.
"""
from __future__ import annotations

import copy
import re
from typing import Dict, List, Optional, Tuple

import numpy as np

from .original_logik import TOR_HOEHE_M, Ring

#: Liegt ein Tor höchstens so nah (m) an der neuen Ziellinie, rückt es genau dorthin; sonst kommt eines dazu (im Spiel liegt Tor 0 auf ihr)
TOR_AUF_LINIE_M, VOLUMEN_AUF_LINIE_M = 5.0, 3.0
#: Knoten näher an der Linie gelten als Knoten auf der Linie
KNOTEN_AUF_LINIE_M = 0.3
#: Zonen, deren Meter ab der Ziellinie zählen; alle anderen gehören zu ihrem Ort an der Strecke
ZUR_LINIE = ("rolling_start_zone", "ai_flying_lap_trigger", "tt_invalidate_lap", "safety_car_player_control_countdown", "grid_park_osd",
             "ai_celebration", "ai_celebration_cancel", "first_corner_zone", "safety_car_main")
#: Zonen auf der Hauptlinie, die zur Einfahrt der Boxengasse gehören
ZUR_EINFAHRT = ("pit_ai_yield", "safety_car_pit")
#: Zonen auf der Boxenlinie, die ihren Ort behalten, wenn sie andersherum befahren wird (Klang, Darstellung)
BOX_AM_ORT = re.compile(r"^(aud_|audio_|screen_|planar_)")
#: Abzweig und Einmündung der Boxenroute: mindestens so weit (m) vor bzw. hinter dem ersten und letzten Boxentor
ANSCHLUSS_M = 3.0


# ---------------------------------------------------------------------------------------------- Hilfen
def _haupt(n: dict) -> dict:
    return next(s for s in n["TrackSpace"]["splines"] if s["closed"])


def _boxlinie(n: dict) -> dict:
    return next(s for s in n["TrackSpace"]["splines"] if not s["closed"])


def _ist_box(g: dict) -> bool:
    return "pit" in g["name"]


def _mit_nummer(g: dict, i: int) -> dict:
    return dict(g, id=i, name=re.sub(r"\d+$", "%03d" % i, g["name"]))


def _mitte(tor: dict) -> np.ndarray:
    return np.mean([tor["point%d" % i] for i in (1, 2, 3, 4)], axis=0)


def _volumen(tore: List[dict], geschlossen: bool) -> List[dict]:
    n = len(tore)
    return [{"id": i, "gates": [tore[i], tore[(i + 1) % n]]} for i in range(n if geschlossen else n - 1)]


def _tore_der_liste(liste: dict) -> List[dict]:
    """Tore einer Volumenliste in Fahrtrichtung (offene Liste: samt letztem Tor)."""
    tore = [v["gates"][0] for v in liste["volumes"]]
    return tore if liste["closed"] else tore + [liste["volumes"][-1]["gates"][1]]


def _zwischen(a: dict, b: dict, w: float, box: bool = False) -> dict:
    """KI-Tor zwischen zwei Nachbarn (Anteil ``w`` von ``a`` nach ``b``)."""
    p = np.asarray(a["position"], float) * (1 - w) + np.asarray(b["position"], float) * w
    n = np.asarray(a["normal"], float) * (1 - w) + np.asarray(b["normal"], float) * w
    n /= max(float(np.linalg.norm(n)), 1e-9)
    wb = {x["type"]: float(x["length"]) for x in b["waypoints"]}
    return dict(a, position=[float(v) for v in p], normal=[float(v) for v in n],
                waypoints=[dict(x, length=float(x["length"]) * (1 - w) + wb.get(x["type"], float(x["length"])) * w) for x in a["waypoints"]])


def _tor_zwischen(a: dict, b: dict, w: float) -> dict:
    return {k: [float(x * (1 - w) + y * w) for x, y in zip(a[k], b[k])] for k in ("point1", "point2", "point3", "point4")}


def _pit_kette(ai: dict) -> List[Tuple[int, int]]:
    """Verbindungen der Boxenroute: (Abzweig, erstes Boxentor) … (letztes Boxentor, Einmündung)."""
    r = next(x for x in ai["routes"] if x["type"] != "track")
    return [(int(l["from_gate"]), int(l["to_gate"])) for l in ai["links"][int(r["from_link"]):int(r["to_link"]) + 1]]


def _routen(ai: dict, n: int, kette: List[Tuple[int, int]]) -> None:
    """Links und Routen für ``n`` Haupttore und die Boxenkette neu schreiben (Aufbau wie im Spiel)."""
    links = [((i - 1) % n, i) for i in range(n)] + list(kette)
    ai["links"] = [{"id": i, "from_gate": a, "to_gate": b} for i, (a, b) in enumerate(links)]
    ai["routes"] = [dict(r, from_link="0", to_link=str(n - 1)) if r["type"] == "track"
                    else dict(r, from_link=str(n), to_link=str(len(links) - 1)) for r in ai["routes"]]


def _linien_schreiben(ai: dict, haupt: List[tuple], box_a: List[dict], box_e: List[dict]) -> None:
    """Kurvenlinien durchnummeriert: erst die Hauptkurven (Anfang, Ende, Angaben) ab der Ziellinie, dann die der Boxenroute."""
    k = len(haupt)
    ai["corner_start_lines"] = [dict(x, id=str(i), gate_id=str(a)) for i, (a, _e, x) in enumerate(haupt)] + [
        dict(x, id=str(k + i)) for i, x in enumerate(box_a)]
    ai["corner_end_lines"] = [{"id": str(i), "gate_id": str(e)} for i, (_a, e, _x) in enumerate(haupt)] + [
        {"id": str(k + i), "gate_id": str(x["gate_id"])} for i, x in enumerate(box_e)]


def _kurven(ai: dict, boxtore: set):
    """(Hauptkurven als (Anfang, Ende, Angaben), Anfänge der Boxenroute, Enden der Boxenroute)."""
    teilen = lambda liste, box: [x for x in ai[liste] if (int(x["gate_id"]) in boxtore) == box]           # noqa: E731
    haupt = [(int(a["gate_id"]), int(e["gate_id"]), {k: v for k, v in a.items() if k not in ("id", "gate_id")})
             for a, e in zip(teilen("corner_start_lines", False), teilen("corner_end_lines", False))]
    return haupt, teilen("corner_start_lines", True), teilen("corner_end_lines", True)


# ---------------------------------------------------------------------------------------------- Ziellinie
def ursprung_verschieben(n: dict, f0: float, log=print) -> Tuple[dict, dict]:
    """Runde beginnt am Fortschritt ``f0`` der Hauptlinie. Rückgabe: (neue Logik, ``{"f0", "nummern", "tore"}``); ``nummern``: alte →
    neue Nummer der Bremslinien (sie steigen im Spiel ab der Ziellinie, die Fahrzeugdaten werden mit umbenannt)."""
    n1 = copy.deepcopy(n)
    h, ai = _haupt(n1), n1["AISplineData"]
    ring = Ring(h["position"])
    L, f0 = ring.L, float(f0) % 1.0
    # --- Knoten
    m = f0 * L
    j = int(np.clip(np.searchsorted(ring.cum, m, "right") - 1, 0, len(ring.p) - 1))
    t = (m - ring.cum[j]) / max(float(ring.l[j]), 1e-9)
    if min(t, 1 - t) * ring.l[j] < KNOTEN_AUF_LINIE_M:
        k = (j if t < 0.5 else j + 1) % len(ring.p)
        f0, punkte = float(ring.cum[k] / L), np.roll(ring.p, -k, axis=0)
    else:
        punkte = np.vstack([ring.p[j] * (1 - t) + ring.q[j] * t, np.roll(ring.p, -(j + 1), axis=0)])
    if f0 <= 1e-9:
        return n1, {"f0": 0.0, "nummern": {}, "tore": sum(not _ist_box(g) for g in ai["gates"])}
    neu = Ring(punkte)
    h.update(position=punkte.tolist(), progress=(neu.cum[:-1] / neu.L).tolist(), laenge_m=neu.L)
    um = lambda f: float((float(f) - f0) % 1.0)              # noqa: E731
    # --- KI-Tore
    boxtore = {int(g["id"]) for g in ai["gates"] if _ist_box(g)}
    haupt = [g for g in ai["gates"] if not _ist_box(g)]
    fm = np.mod(ring.fortschritt([g["position"] for g in haupt])[0] - f0, 1.0)
    order = np.argsort(np.where(fm > 1.0 - 1e-6, fm - 1.0, fm), kind="stable")
    erstes, letztes = haupt[order[0]], haupt[order[-1]]
    danach = float((fm[order[0]] + 0.5) % 1.0 - 0.5) * L
    davor = float((-fm[order[-1]] + 0.5) % 1.0 - 0.5) * L
    folge = [(int(haupt[i]["id"]), haupt[i]) for i in order]
    w = davor / max(davor + danach, 1e-6)
    if danach <= TOR_AUF_LINIE_M:
        folge[0] = (folge[0][0], _zwischen(letztes, erstes, w) if danach > 0.01 else erstes)
    elif davor <= TOR_AUF_LINIE_M:
        folge = [(folge[-1][0], _zwischen(letztes, erstes, w))] + folge[:-1]
    else:
        folge = [(None, _zwischen(letztes, erstes, w))] + folge
    zahl = len(folge)
    nr = {alt: i for i, (alt, _g) in enumerate(folge) if alt is not None}
    kette = _pit_kette(ai)
    boxfolge = [b for _a, b in kette[:-1]]
    nr.update({alt: zahl + i for i, alt in enumerate(boxfolge)})
    alle = {int(g["id"]): g for g in ai["gates"]}
    linien_haupt, box_a, box_e = _kurven(ai, boxtore)
    ai["gates"] = [_mit_nummer(g, i) for i, (_alt, g) in enumerate(folge)] + [_mit_nummer(alle[a], nr[a]) for a in boxfolge]
    _routen(ai, zahl, [(nr[a], nr[b]) for a, b in kette])
    umnummern = lambda x: dict(x, gate_id=str(nr[int(x["gate_id"])]),                                     # noqa: E731
                               **({"pair_id": str(nr[int(x["pair_id"])])} if "pair_id" in x else {}))
    liste = sorted(((nr[a], nr[e], {k: (str(nr[int(v)]) if k == "pair_id" else v) for k, v in x.items()}) for a, e, x in linien_haupt),
                   key=lambda q: q[0])
    _linien_schreiben(ai, liste, [umnummern(x) for x in box_a], [umnummern(x) for x in box_e])
    brems = [dict(l, gate_id=str(nr[int(l["gate_id"])])) for l in ai["brake_lines"]]
    vorn, hinten = [l for l in brems if int(l["gate_id"]) < zahl], [l for l in brems if int(l["gate_id"]) >= zahl]
    vorn.sort(key=lambda l: int(l["gate_id"]))
    ids = sorted(int(l["id"]) for l in vorn)
    nummern = {int(l["id"]): i for l, i in zip(vorn, ids)}
    ai["brake_lines"] = [dict(l, id=str(i)) for l, i in zip(vorn, ids)] + hinten
    ai["retire_lines"] = [dict(l, id=str(i)) for i, l in enumerate(sorted(
        (dict(l, gate_id=str(nr[int(l["gate_id"])])) for l in ai.get("retire_lines", [])), key=lambda l: int(l["gate_id"])))]
    # --- Volumen
    vl = next(v for v in n1["TS"]["volume_lists"] if v["closed"])
    vl["volumes"] = _volumen(_volumen_ab(_tore_der_liste(vl), neu), True)
    vl["numVolumes"] = len(vl["volumes"])
    # --- Zonen
    ende0 = [ring.fortschritt([alle[e]["position"]])[0][0] for _a, e, _x in linien_haupt]
    _zonen_verschieben(n1, h["name"], um, L, [um(f) for f in ende0], ende0)
    log("Finish line: the lap starts %.0f m further on, %d waypoints (%d before)" % (f0 * L if f0 < 0.5 else (f0 - 1.0) * L, zahl, len(haupt)))
    return n1, {"f0": f0, "nummern": {a: b for a, b in nummern.items() if a != b}, "tore": zahl}


def _volumen_ab(tore: List[dict], ring: Ring) -> List[dict]:
    """Volumentore der Hauptlinie so gedreht, dass das erste auf der Ziellinie liegt (wie im Spiel); notfalls kommt eines dazu."""
    f = np.array([ring.fortschritt([_mitte(t)])[0][0] for t in tore])
    f = np.where(f > 1.0 - 0.5 / ring.L, f - 1.0, f)
    k = int(np.argmin(f))
    tore, f = tore[k:] + tore[:k], np.roll(f, -k)
    danach, davor = float(f[0]) * ring.L, float(1.0 - f[-1]) * ring.L
    if danach <= VOLUMEN_AUF_LINIE_M:
        return tore
    if davor <= VOLUMEN_AUF_LINIE_M:
        return tore[-1:] + tore[:-1]
    return [_tor_zwischen(tore[-1], tore[0], davor / (davor + danach))] + tore


def _zonen_verschieben(n1: dict, haupt: str, um, L: float, enden: List[float], enden_alt: List[float]) -> None:
    """Zonen der Hauptlinie auf den neuen Rundenanfang umrechnen (siehe ``ZUR_LINIE``). Gleichnamige Zonen teilen sich einen Bereich."""
    zonen = [z for z in n1["TM"]["markup"] if z["SplineName"] == haupt]
    neu: Dict[str, Tuple[float, float]] = {}
    sektor = {z["Type"]: z for z in zonen if z["Type"] in ("sector_1", "sector_2", "sector_3")}
    if len(sektor) == 3:                                     # Grenzen bleiben am Ort, Sektor 1 beginnt an der Linie
        g = sorted(um(sektor[k]["End"]) for k in ("sector_1", "sector_2"))
        for k, (a, e) in zip(("sector_1", "sector_2", "sector_3"), ((0.0, g[0]), (g[0], g[1]), (g[1], 1.0))):
            neu[sektor[k]["Name"]] = (a, e)
    for z in zonen:
        s, e = float(z["Start"]), float(z["End"])
        if z["Name"] in neu or (s <= 1e-9 and e >= 0.999):   # ganze Runde
            continue
        if z["Type"] == "first_corner_zone":                 # bis hinter die erste Kurve nach der Linie
            rest = (e - max((x for x in enden_alt if x <= e), default=e)) % 1.0
            neu[z["Name"]] = (s, min(min(enden) + min(rest, 100.0 / L), 0.5))
        elif z["Type"] == "safety_car_main":                 # endet hinter der Einmündung der Boxengasse, sonst wie bisher nach der Linie
            neu[z["Name"]] = (s, um(e) if 0.0 < um(e) < 0.5 else e)
        elif z["Type"] in ZUR_LINIE or z["Name"] in ZUR_LINIE:
            neu[z["Name"]] = (s, e)
        else:
            neu[z["Name"]] = (um(s), um(e) or 1.0)
    for z in zonen:
        if z["Name"] in neu:
            z["Start"], z["End"] = (round(x, 6) for x in neu[z["Name"]])


# ---------------------------------------------------------------------------------------------- Boxengasse als Teil
def boxen_teil(n: dict) -> dict:
    """Boxengasse einer Rennlogik: Linie, KI-Tore in Fahrtrichtung, Anschlüsse (Orte), Kurven, Bremslinien (Nummern im Teil), Volumentore
    und Zonen."""
    ai, linie = n["AISplineData"], _boxlinie(n)
    tore = {int(g["id"]): g for g in ai["gates"]}
    kette = _pit_kette(ai)
    folge = [b for _a, b in kette[:-1]]
    ort = {g: i for i, g in enumerate(folge)}
    im = lambda liste: [ort[int(l["gate_id"])] for l in ai[liste] if int(l["gate_id"]) in ort]           # noqa: E731
    vl = next(v for v in n["TS"]["volume_lists"] if not v["closed"])
    return {"linie": np.asarray(linie["position"], float), "tore": [copy.deepcopy(tore[g]) for g in folge],
            "abzweig": np.asarray(tore[kette[0][0]]["position"], float), "einmuendung": np.asarray(tore[kette[-1][1]]["position"], float),
            "anfaenge": im("corner_start_lines"), "enden": im("corner_end_lines"),
            "bremsen": [(ort[int(l["gate_id"])], int(l["id"])) for l in ai["brake_lines"] if int(l["gate_id"]) in ort],
            "volumen": copy.deepcopy(_tore_der_liste(vl)),
            "zonen": [copy.deepcopy(z) for z in n["TM"]["markup"] if z["SplineName"] == linie["name"]]}


def _anker(zonen: List[dict]) -> List[float]:
    wert = lambda typ, feld: next(float(z[feld]) for z in zonen if z["Type"] == typ)                      # noqa: E731
    return [0.0, wert("pit_lane_entry_zone", "Start"), wert("pit_lim_on", "Start"), wert("pit_lim_on", "End"),
            wert("pitlane_exit_zone", "End"), 1.0]


def boxen_umkehren(teil: dict) -> dict:
    """Dieselbe Boxengasse andersherum, wie Codemasters es bei den drei Rückwärtsstrecken macht."""
    n = len(teil["tore"])

    def tor(g):
        w = {x["type"]: float(x["length"]) for x in g["waypoints"]}
        seite = lambda t: ("right_" + t[5:]) if t.startswith("left_") else ("left_" + t[6:]) if t.startswith("right_") else t   # noqa: E731
        return dict(g, normal=[-float(v) for v in g["normal"]],
                    waypoints=[dict(x, length=-w.get(seite(x["type"]), 0.0) + 0.0) for x in g["waypoints"]])
    xa = _anker(teil["zonen"])
    xn = [0.0, 1.0 - xa[4], 1.0 - xa[3], 1.0 - xa[2], 1.0 - xa[1], 1.0]
    zonen = []
    am_ort = {z["Name"] for z in teil["zonen"] if BOX_AM_ORT.match(z["Type"])}               # gleichnamige Zonen teilen sich einen Bereich (Montréal)
    for z in teil["zonen"]:
        s, e = float(z["Start"]), float(z["End"])
        s, e = (1.0 - e, 1.0 - s) if z["Name"] in am_ort else (float(np.interp(x, xa, xn)) for x in (s, e))
        zonen.append(dict(z, Start=round(s, 6), End=round(e, 6)))
    anfaenge, enden = sorted(n - 1 - i for i in teil["enden"]), sorted(n - 1 - i for i in teil["anfaenge"])
    neu = {"linie": teil["linie"][::-1].copy(), "tore": [tor(g) for g in teil["tore"][::-1]], "abzweig": teil["einmuendung"],
           "einmuendung": teil["abzweig"], "anfaenge": anfaenge, "enden": enden,
           "volumen": [{"point%d" % (5 - i): t["point%d" % i] for i in (1, 2, 3, 4)} for t in teil["volumen"][::-1]], "zonen": zonen}
    neu["volumen"] = [{k: t[k] for k in sorted(t)} for t in neu["volumen"]]
    neu["bremsen"] = _boxen_bremsen(neu, sorted(k for _g, k in teil["bremsen"]))
    return neu


def _boxen_bremsen(teil: dict, nummern: List[int]) -> List[Tuple[int, int]]:
    """Eine Bremslinie je Kurve der Boxenroute: am Anfang der Kurve, in der das Tempolimit beginnt, sonst an ihrer engsten Stelle."""
    p = np.array([g["position"] for g in teil["tore"]], float)[:, (0, 2)]
    a, b = np.roll(p, 1, axis=0), np.roll(p, -1, axis=0)
    flaeche = np.abs((p[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1]) - (p[:, 1] - a[:, 1]) * (b[:, 0] - a[:, 0]))
    kr = 2.0 * flaeche / np.maximum(np.linalg.norm(p - a, axis=1) * np.linalg.norm(b - p, axis=1) * np.linalg.norm(b - a, axis=1), 1e-6)
    kr[[0, -1]] = 0.0
    kr = np.convolve(kr, np.ones(3) / 3.0, mode="same")
    linie = teil["linie"]
    weg = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(linie, axis=0), axis=1))]
    limit = _anker(teil["zonen"])[2] * weg[-1]
    s = np.array([weg[np.argmin(np.linalg.norm(linie[:, (0, 2)] - q, axis=1))] for q in p])
    aus = []
    for i, e in zip(teil["anfaenge"], teil["enden"]):
        am_limit = s[e] - s[i] > 150.0 and s[i] - 100.0 <= limit <= s[e]
        aus.append(i if am_limit or e <= i else i + 1 + int(np.argmax(kr[i + 1:e + 1])))
    return list(zip(aus, nummern))


#: Über so viele Meter läuft die Fahrspur des Generators hinter der Schnittstelle aus der des Originals
MISCHEN_M = 30.0


def _wege(linie) -> np.ndarray:
    return np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(np.asarray(linie, float), axis=0), axis=1))]


def _weg_an(linie, weg, p) -> float:
    """Meter auf der Boxenlinie, die einem Punkt am nächsten liegen (zwischen den Knoten)."""
    p = np.asarray(p, float)
    d = linie[1:] - linie[:-1]
    t = np.clip(np.einsum("ij,ij->i", p - linie[:-1], d) / np.maximum(np.einsum("ij,ij->i", d, d), 1e-9), 0.0, 1.0)
    j = int(np.argmin(np.linalg.norm(linie[:-1] + t[:, None] * d - p, axis=1)))
    return float(weg[j] + t[j] * (weg[j + 1] - weg[j]))


def boxen_mischen(alt: dict, neu: dict, schnitt, ende: str) -> dict:
    """Boxengasse aus zwei Teilen: ``ende`` ``"aus"`` = Original bis zum Ort ``schnitt``, danach die neue Ausfahrt; ``"ein"`` = neue Einfahrt bis
    dorthin, danach das Original. An der Schnittstelle läuft die Fahrspur der neuen über ``MISCHEN_M`` in die des Originals."""
    if ende == "ein":                                        # rückwärts gerechnet ist die Einfahrt eine Ausfahrt
        return _spiegeln(boxen_mischen(_spiegeln(alt), _spiegeln(neu), schnitt, "aus"))
    A, N = np.asarray(alt["linie"], float), np.asarray(neu["linie"], float)
    wa, wn = _wege(A), _wege(N)
    ca, cn = _weg_an(A, wa, schnitt), _weg_an(N, wn, schnitt)
    ort = lambda l, w, x: np.array([np.interp(x, w, l[:, c]) for c in range(3)])                      # noqa: E731
    versatz = ort(A, wa, ca) - ort(N, wn, cn)

    def schieben(p, x):
        t = np.clip((x - cn) / MISCHEN_M, 0.0, 1.0)
        return np.asarray(p, float) + versatz * (1.0 - t * t * (3.0 - 2.0 * t))
    linie = np.vstack([A[wa < ca - 1.0], [ort(A, wa, ca)], [schieben(p, x) for p, x in zip(N, wn) if x > cn + 1.0]])
    ta = [_weg_an(A, wa, g["position"]) for g in alt["tore"]]
    tn = [_weg_an(N, wn, g["position"]) for g in neu["tore"]]
    ka, kn = [i for i, x in enumerate(ta) if x <= ca], [i for i, x in enumerate(tn) if x > cn + 4.0]
    if not ka or not kn:
        raise ValueError("the changed pit lane does not join the original one")
    tore = [alt["tore"][i] for i in ka] + [dict(neu["tore"][i], position=[float(v) for v in schieben(neu["tore"][i]["position"], tn[i])]) for i in kn]
    na, erstes = len(ka), kn[0]
    kurven = [(a, e) for a, e in zip(alt["anfaenge"], alt["enden"]) if e < na]
    offen = next(((a, e) for a, e in zip(alt["anfaenge"], alt["enden"]) if a < na <= e), None)       # Kurve über der Schnittstelle (Tempolimit)
    gen = [(a, e) for a, e in zip(neu["anfaenge"], neu["enden"]) if e >= erstes]
    if offen is not None:
        passt = next((e for a, e in gen if a < erstes), None)
        kurven.append((offen[0], na + passt - erstes if passt is not None else na - 1))
    kurven += [(na + a - erstes, na + e - erstes) for a, e in gen if a >= erstes]
    kurven = [(a, e) for a, e in kurven if e > a]
    orte = sorted([i for i, _k in alt["bremsen"] if i < na] + [na + i - erstes for i, _k in neu["bremsen"] if i >= erstes])
    ids = sorted(k for _i, k in alt["bremsen"])
    while len(ids) < len(orte):
        ids.append(max(ids or [908]) + 1)
    va, vn = ([_weg_an(l, w, _mitte(t)) for t in teil["volumen"]] for l, w, teil in ((A, wa, alt), (N, wn, neu)))
    volumen = [t for t, x in zip(alt["volumen"], va) if x <= ca] + [t for t, x in zip(neu["volumen"], vn) if x > cn + 6.0]
    # Zonen: Meter bis zur Schnittstelle wie im Original, dahinter nach den Ankern der neuen Ausfahrt
    W = _wege(linie)
    xa, xn = np.array(_anker(alt["zonen"])) * wa[-1], np.array(_anker(neu["zonen"])) * wn[-1]
    ziel = np.where(xn > cn, xn - cn + ca, xa)
    ziel[:3] = np.where(xa[:3] <= ca, xa[:3], ziel[:3])
    ziel[0], ziel[-1] = 0.0, W[-1]
    ziel = np.maximum.accumulate(ziel)
    f = lambda x: float(np.interp(x * wa[-1], xa, ziel) / W[-1])                                      # noqa: E731
    zonen = [dict(z, Start=round(min(f(float(z["Start"])), 1.0), 6), End=round(min(f(float(z["End"])), 1.0), 6)) for z in alt["zonen"]]
    return {"linie": linie, "tore": tore, "abzweig": alt["abzweig"], "einmuendung": neu["einmuendung"], "anfaenge": [a for a, _e in kurven],
            "enden": [e for _a, e in kurven], "bremsen": list(zip(orte, ids)), "volumen": volumen, "zonen": zonen}


def tempolimit_setzen(teil: dict, neu: dict, beginn: bool, ende: bool) -> dict:
    """Beginn oder Ende des Tempolimits an den Ort in ``neu``; die übrigen Zonen dazwischen strecken sich mit."""
    A, N = np.asarray(teil["linie"], float), np.asarray(neu["linie"], float)
    wa, wn = _wege(A), _wege(N)
    xa = np.array(_anker(teil["zonen"]))
    xn = xa.copy()
    for i, an in ((2, beginn), (3, ende)):
        if an:
            x = _anker(neu["zonen"])[i] * wn[-1]
            xn[i] = _weg_an(A, wa, [np.interp(x, wn, N[:, c]) for c in range(3)]) / wa[-1]
    if np.any(np.diff(xn) < 0):
        return teil
    return dict(teil, zonen=[z if BOX_AM_ORT.match(z["Type"]) else dict(
        z, Start=round(float(np.interp(float(z["Start"]), xa, xn)), 6), End=round(float(np.interp(float(z["End"]), xa, xn)), 6)) for z in teil["zonen"]])


def _spiegeln(teil: dict) -> dict:
    """Reihenfolge eines Teils umkehren, ohne an den Toren etwas zu ändern (Hilfsmittel für ``boxen_mischen``, zweimal = gleich)."""
    n = len(teil["tore"])
    typen = {"pit_lane_entry_zone": "pitlane_exit_zone", "pitlane_exit_zone": "pit_lane_entry_zone"}
    return {"linie": np.asarray(teil["linie"])[::-1].copy(), "tore": teil["tore"][::-1], "abzweig": teil["einmuendung"], "einmuendung": teil["abzweig"],
            "anfaenge": [n - 1 - i for i in teil["enden"][::-1]], "enden": [n - 1 - i for i in teil["anfaenge"][::-1]],
            "bremsen": sorted((n - 1 - i, k) for i, k in teil["bremsen"]), "volumen": teil["volumen"][::-1],
            "zonen": [dict(z, Type=typen.get(z["Type"], z["Type"]), Start=1.0 - float(z["End"]), End=1.0 - float(z["Start"])) for z in teil["zonen"]]}


def _anschluss(ring: Ring, fm: np.ndarray, ort, boxtor, vor: bool) -> int:
    """Haupttor für Abzweig (``vor``) oder Einmündung: das nächste am Ort des Originals, aber vor bzw. hinter dem Boxentor daneben."""
    f = float(ring.fortschritt([ort])[0][0])
    i = int(np.argmin(np.abs((fm - f + 0.5) % 1.0 - 0.5)))
    b = float(ring.fortschritt([boxtor["position"]])[0][0])
    for _ in range(4):
        d = ((b - fm[i] if vor else fm[i] - b) + 0.5) % 1.0 - 0.5
        if d * ring.L >= ANSCHLUSS_M:
            break
        i = (i - 1 if vor else i + 1) % len(fm)
    return i


def boxen_einsetzen(n: dict, teil: dict, vorher: Optional[dict] = None, log=print) -> dict:
    """Boxengasse einer Rennlogik durch ``teil`` ersetzen. ``vorher``: die bisherige; um ihren Unterschied rücken die Zonen der
    Hauptlinie, die zur Boxengasse gehören."""
    from .kurvenlinien import boxenkurven_verknuepfen
    from .logik import boxenanschluesse_freihalten
    vorher = boxen_teil(n) if vorher is None else vorher
    n1 = copy.deepcopy(n)
    ai, h, linie = n1["AISplineData"], _haupt(n1), _boxlinie(n1)
    ring = Ring(h["position"])
    boxtore = {int(g["id"]) for g in ai["gates"] if _ist_box(g)}
    haupt = [g for g in ai["gates"] if not _ist_box(g)]
    zahl = len(haupt)
    if [int(g["id"]) for g in haupt] != list(range(zahl)):
        raise ValueError("main gates are not numbered consecutively")
    fm = ring.fortschritt([g["position"] for g in haupt])[0]
    ab, zu = _anschluss(ring, fm, teil["abzweig"], teil["tore"][0], True), _anschluss(ring, fm, teil["einmuendung"], teil["tore"][-1], False)
    kurven, _a, _e = _kurven(ai, boxtore)
    muster = next((g["name"] for g in ai["gates"] if _ist_box(g)), "ai_gate_track_pit_000")
    ai["gates"] = haupt + [_mit_nummer(dict(g, name=muster), zahl + i) for i, g in enumerate(teil["tore"])]
    k = len(teil["tore"])
    _routen(ai, zahl, [(ab, zahl)] + [(zahl + i, zahl + i + 1) for i in range(k - 1)] + [(zahl + k - 1, zu)])
    _linien_schreiben(ai, [(a, e, {q: v for q, v in x.items() if q != "pair_id"}) for a, e, x in kurven],
                      [{"gate_id": str(zahl + i)} for i in teil["anfaenge"]], [{"gate_id": str(zahl + i)} for i in teil["enden"]])
    ai["brake_lines"] = [l for l in ai["brake_lines"] if int(l["gate_id"]) not in boxtore] + [
        {"id": str(nr), "gate_id": str(zahl + i)} for i, nr in teil["bremsen"]]
    linie.update(position=teil["linie"].tolist())
    weg = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(teil["linie"], axis=0), axis=1))]
    linie.update(progress=(weg / weg[-1]).tolist(), laenge_m=float(weg[-1]))
    vl = next(v for v in n1["TS"]["volume_lists"] if not v["closed"])
    vl["volumes"] = _volumen(copy.deepcopy(teil["volumen"]), False)
    vl["numVolumes"] = len(vl["volumes"])
    # Zonen: die der Boxenlinie aus dem Teil, auf der Hauptlinie rückt mit, was zu Einfahrt oder Ausfahrt gehört
    def bezug(t, i):
        w = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(t["linie"], axis=0), axis=1))]
        x = _anker(t["zonen"])[i] * w[-1]
        q = [float(np.interp(x, w, t["linie"][:, c])) for c in range(3)]
        return float(ring.fortschritt([q])[0][0])
    ein, aus = ((bezug(teil, i) - bezug(vorher, i) + 0.5) % 1.0 - 0.5 for i in (1, 4))
    # gleichnamige Zonen teilen sich einen Bereich (Silverstone: ``ai_override_04`` steht zweimal da), sie rücken gemeinsam
    zur_einfahrt = {z["Name"] for z in n1["TM"]["markup"] if z["SplineName"] == h["name"] and z["Type"] in ZUR_EINFAHRT}
    for z in n1["TM"]["markup"]:
        if z["SplineName"] != h["name"]:
            continue
        if z["Name"] in zur_einfahrt:
            z["Start"], z["End"] = (round((float(z[q]) + ein) % 1.0, 6) for q in ("Start", "End"))
        elif z["Type"] == "safety_car_main" and float(z["End"]) < 0.5 and 0.0 < float(z["End"]) + aus < 0.5:
            z["End"] = round(float(z["End"]) + aus, 6)
    n1["TM"]["markup"] = [z for z in n1["TM"]["markup"] if z["SplineName"] != linie["name"]] + [
        dict(copy.deepcopy(z), SplineName=linie["name"]) for z in teil["zonen"]]
    boxenkurven_verknuepfen(ai)
    boxenanschluesse_freihalten(ai)
    for liste in ("corner_start_lines",):
        ai[liste] = [{q: str(v) for q, v in x.items()} for x in ai[liste]]
    log("Pit route: %d waypoints, leaves at waypoint %d, joins at waypoint %d" % (k, _pit_kette(ai)[0][0], _pit_kette(ai)[-1][1]))
    return n1


def hauptvolumen_begrenzen(n: dict, vorher: dict) -> int:
    """Neben dem neuen Teil der Boxengasse enden die Hauptvolumen vor ihr (``spiel_welt.haupt_ts_begrenzen``). Wo die Boxengasse des
    Originals (``vorher``) geblieben ist, ändert sich nichts. An Ort und Stelle; Rückgabe: Zahl der geänderten Torkanten."""
    from . import spiel_welt
    from .logik import im_viereck_xz

    def volumen(x, geschlossen):
        return next(v for v in x["TS"]["volume_lists"] if bool(v["closed"]) == geschlossen)["volumes"]

    def mitte(v):
        return np.mean([g["point%d" % i] for g in v["gates"] for i in (1, 2, 3, 4)], axis=0)
    haupt, alt = volumen(n, True), np.array([mitte(v) for v in volumen(vorher, False)])
    neu = []
    for v in volumen(n, False):
        m = mitte(v)
        if np.linalg.norm((alt - m)[:, (0, 2)], axis=1).min() < 0.5:
            continue
        # Verlängerungen auf der Fahrbahn selbst zählen nicht: Dort liegt die Mitte zwischen den Track Limits
        if not any(im_viereck_xz(np.array([h["gates"][k][p] for k, p in ((0, "point2"), (0, "point3"), (1, "point3"), (1, "point2"))], float),
                                 m[None, :])[0] for h in haupt):
            neu.append(v["gates"])
    if not neu:
        return 0
    bisher = copy.deepcopy(haupt)
    zahl = spiel_welt.haupt_ts_begrenzen(haupt, neu)
    # auch die Boxenlinie muss überall in einem Volumen liegen, an der Ausfahrt vor einer Kurve deckt sie oft nur das der Strecke (Madrid: ZO-06, das
    # Spiel stürzt sonst beim Laden ab)
    linien = {"splines": [dict(s, closed=True) for s in n["TrackSpace"]["splines"]]}
    spiel_welt._haupt_ts_zurueckweiten({"spielformate": dict(n, TrackSpace=linien)}, haupt, bisher, n["TS"]["volume_lists"])
    return zahl


#: Liegt die Fahrlinie näher als so viele Meter vor dem Tempolimit noch in einem Boxenvolumen, beginnt der Hinweis später
HINWEIS_FREI_M = 100.0
#: Rand der Boxenvolumen neben dem Beginn des Tempolimits (m; Spielstrecken an der Einfahrt 0,4 bis 1,2)
RAND_EINFAHRT_M = 1.0


def boxenhinweis_freihalten(n: dict) -> float:
    """Einfahrtszone und Hinweis der Boxengasse beginnen erst, wo die Fahrlinie der Strecke in keinem Boxenvolumen mehr liegt; sonst zeigt das
    Spiel kurz vor dem Tempolimit auch im Vorbeifahren „80 km/h“ an (Spielberg mit der Boxengasse außen an der letzten Kurve, 27.12.2026; auf
    den Spielstrecken liegt diese Stelle mindestens 100 m vor dem Limit). An Ort und Stelle; Rückgabe: um so viel später (m)."""
    from .logik import im_viereck_xz, ts_viereck
    l = _boxlinie(n)
    P = np.asarray(l["position"], float)
    weg = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    zonen = [z for z in n["TM"]["markup"] if z["SplineName"] == l["name"]]
    limit = float(next(z for z in zonen if z["Type"] == "pit_lim_on")["Start"]) * weg[-1]
    haupt = np.array([g["position"] for g in n["AISplineData"]["gates"] if not _ist_box(g)], float)
    u = np.linspace(0.0, 1.0, 12, endpoint=False)[:, None]
    fahrt = np.concatenate([a + u * (b - a) for a, b in zip(haupt, np.roll(haupt, -1, axis=0))])
    volumen, letzte = next(v for v in n["TS"]["volume_lists"] if not v["closed"])["volumes"], 0.0
    enden = [[float(weg[np.argmin(np.linalg.norm(P - np.add(g["point2"], g["point3"]) / 2.0, axis=1))]) for g in v["gates"]] for v in volumen]
    # Umgekehrt wird aus der Ausfahrt mit ihrem breiten Rand die Einfahrt (Monza, Melbourne): Liegt die Fahrlinie nur in diesem Rand, endet er knapp
    # neben der Gasse wie an den Einfahrten der Spielstrecken
    drin = lambda v, *ecken: bool(im_viereck_xz(np.array([v["gates"][k][q] for k, q in ecken], float), fahrt).any())            # noqa: E731
    gekuerzt = {}
    for v, (von, bis) in zip(volumen, enden):
        if bis <= limit - HINWEIS_FREI_M or von > limit + HINWEIS_FREI_M or drin(v, (0, "point2"), (0, "point3"), (1, "point3"), (1, "point2")):
            continue
        for aussen, innen in (("point1", "point2"), ("point4", "point3")):
            if drin(v, (0, innen), (0, aussen), (1, aussen), (1, innen)):
                gekuerzt.update({(aussen, tuple(np.round(g[innen], 3))): None for g in v["gates"]})
    for v in volumen if gekuerzt else []:                    # jedes Tor steht in zwei Volumen
        for g in v["gates"]:
            for aussen, innen in (("point1", "point2"), ("point4", "point3")):
                a, i = np.array(g[aussen], float), np.array(g[innen], float)
                if (aussen, tuple(np.round(g[innen], 3))) in gekuerzt and np.linalg.norm(a - i) > RAND_EINFAHRT_M:
                    g[aussen] = (i + (a - i) / np.linalg.norm(a - i) * RAND_EINFAHRT_M).tolist()
    for v, (von, bis) in zip(volumen, enden):
        if von < limit and im_viereck_xz(ts_viereck(*v["gates"]), fahrt).any():
            letzte = max(letzte, bis)
    beginn, spaeter = min(letzte / weg[-1], limit / weg[-1] - 0.005), 0.0
    for z in zonen if letzte > limit - HINWEIS_FREI_M else []:
        if z["Type"] in ("pit_lane_entry_zone", "pit_ent_osd") and float(z["Start"]) < beginn:
            spaeter = max(spaeter, (beginn - float(z["Start"])) * weg[-1])
            z["Start"] = round(float(beginn), 6)
    return round(spaeter, 1)


# ---------------------------------------------------------------------------------------------- Höhen
def auf_boden(n: dict, boden, knoten_hoehe: float, nur_haupt: bool = False) -> int:
    """Linien, KI-Tore und Volumen des Generators auf die Fahrphysik des Originals setzen (an Ort und Stelle). Rückgabe: Orte ohne Boden."""
    ohne = 0

    def hoch(p, ueber, toleranz=4.0):
        nonlocal ohne
        p = np.atleast_2d(np.asarray(p, float)).copy()
        h = boden.hoehe(p[:, (0, 2)], p[:, 1], toleranz)
        ohne += int(np.count_nonzero(~np.isfinite(h)))
        p[:, 1] = np.where(np.isfinite(h), h + ueber, p[:, 1])
        return p
    for s in n["TrackSpace"]["splines"]:
        if s["closed"] or not nur_haupt:
            s["position"] = hoch(s["position"], knoten_hoehe).tolist()
            if s["closed"]:
                r = Ring(s["position"])
                s.update(progress=(r.cum[:-1] / r.L).tolist(), laenge_m=r.L)
    for g in n["AISplineData"]["gates"]:
        if not (_ist_box(g) and nur_haupt):
            g["position"] = [float(v) for v in hoch([g["position"]], TOR_HOEHE_M)[0]]
    for vl in n["TS"]["volume_lists"]:
        if nur_haupt and not vl["closed"]:
            continue
        tore = _tore_der_liste(vl)
        m = np.array([_mitte(t) for t in tore])
        dy = hoch(m, knoten_hoehe)[:, 1] - m[:, 1]
        vl["volumes"] = _volumen([{k: [float(p[0]), float(p[1]) + float(d), float(p[2])] for k, p in t.items() if k.startswith("point")}
                                  for t, d in zip(tore, dy)], vl["closed"])
        vl["numVolumes"] = len(vl["volumes"])
    return ohne


def hauptvolumen_umkehren(n0: dict, ziel: dict) -> None:
    """Volumen der Hauptlinie: die des Originals in umgekehrter Folge, beginnend an der Ziellinie von ``ziel`` (an Ort und Stelle)."""
    alt = next(v for v in n0["TS"]["volume_lists"] if v["closed"])
    tore = [{"point%d" % i: list(t["point%d" % (5 - i)]) for i in (1, 2, 3, 4)} for t in _tore_der_liste(alt)[::-1]]
    vl = next(v for v in ziel["TS"]["volume_lists"] if v["closed"])
    vl["volumes"] = _volumen(_volumen_ab(tore, Ring(_haupt(ziel)["position"])), True)
    vl["numVolumes"] = len(vl["volumes"])


def fortschritt(n: dict, punkt) -> float:
    """Fortschritt eines Punkts auf der Hauptlinie."""
    return float(Ring(_haupt(n)["position"]).fortschritt([punkt])[0][0])


def abstand_m(n: dict, von: float, bis: float) -> float:
    """Meter von einem Fortschritt zum anderen, höchstens eine halbe Runde, mit Vorzeichen in Fahrtrichtung."""
    return float(((bis - von + 0.5) % 1.0 - 0.5) * float(_haupt(n)["laenge_m"]))

