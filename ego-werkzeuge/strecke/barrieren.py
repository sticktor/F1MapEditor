"""Barrierenarten je Seitenraum-Abschnitt (I8-15, 4.12.2026): Lage der Modellreihen im Generator.

``seitenraum.abschnitte[].barriere_art`` = mauer (Standard, Betonprisma wie bisher) | leitplanke | tecpro | reifen |
fangzaun. Bei einer Modellart bleibt die Mauer als Kollision in der Fahrphysik (``geometrie``: Mauerdreiecke mit
``unsichtbar``), sichtbar ist eine Reihe aus Spielmodellen von ``core_assets`` (Bestand: ``analyse/barrieren_bestand.py``,
``ergebnisse/barrieren_bestand.md``). Alle Modelle reichen vom Ursprung entlang +x (Stücklänge), y nach oben, z quer.

Die Reihe steht an der Fahrbahnseite der Mauer (``e5``): Die Stücke folgen der Mauerkante als Sehnen, so dass die
Fahrbahn auf der Seite ``VORNE_Z`` des Modells liegt; ihre Vorderkante (``z_vorne``) sitzt auf der Kante, der Rest
steckt in der unsichtbaren Mauer. Die Stückzahl je Lauf wird gerundet und die Stücke in x gestreckt oder gestaucht,
damit die Reihe genau von Anfang bis Ende reicht; Leitplanke und Fangzaun bekommen Endstücke. Neigung entlang der
Reihe folgt dem Gelände. Der Bau setzt sie mit ``spiel_barrieren.einsetzen``.
"""
import math

import numpy as np

from .definition import BARRIERENARTEN

CORE = "eaid://environment_package/core_assets/objects/idf/"
#: Seite des Modells, die zur Fahrbahn zeigt (−1: −z). Im Spieltest zu bestätigen (Fangzaun: Netz bei z ≈ 0, Stützen +z).
VORNE_Z = -1.0
#: Je Art: Hauptstück, Länge = Abstand der Stücke in der Reihe (m), Endstücke (Anfang, Ende), Vorderkante z des
#: Hauptstücks (aus der AABB); ``kasten_laenge_m``: Länge des Modells, wenn die Stücke ineinandergreifen
ARTEN = {
    "leitplanke": {"modell": CORE + "barriers/core_armco_a_main", "laenge_m": 4.0, "z_vorne": -0.01, "z_hinten": 0.09,
                   "y": (0.0, 1.0), "anfang": CORE + "barriers/core_armco_a_left", "ende": CORE + "barriers/core_armco_a_right"},
    # TecPro: Blöcke greifen ineinander; Abstand aus den Kettenmodellen _m02 … _m06 (3,24 / 4,72 / … / 9,15 m):
    # 1,478 m statt der Boxlänge 1,76 m (Nutzer 4.12.2026: sonst Lücken zwischen den Blöcken)
    "tecpro": {"modell": CORE + "dynamic/s_tecpro_dynamic_main_a", "laenge_m": 1.478, "kasten_laenge_m": 1.764,
               "z_vorne": -0.31, "z_hinten": 0.31, "y": (0.0, 1.2)},
    "reifen": {"modell": CORE + "barriers/physical_tyres_base_static_a", "laenge_m": 4.0, "z_vorne": -0.51,
               "z_hinten": 0.51, "y": (0.0, 1.11)},
    "fangzaun": {"modell": CORE + "barriers_static/core_barr_debris_b_main_01", "laenge_m": 3.97, "z_vorne": -0.06,
                 "z_hinten": 0.42, "y": (0.0, 3.5), "anfang": CORE + "barriers_static/core_barr_debris_b_left_01",
                 "ende": CORE + "barriers_static/core_barr_debris_b_right_01"},
}
#: Abtastung der Mauerkante (m) und kürzester Lauf, der eine Reihe bekommt
SCHRITT_M = 0.5
MIN_LAUF_M = 2.0
MAX_STUECKE = 20000


def modelle() -> list:
    """Alle Modelle, die eine Reihe verwenden kann (für Katalog und Bau)."""
    out = []
    for a in ARTEN.values():
        out += [a[k] for k in ("modell", "anfang", "ende") if a.get(k)]
    return out


def _laeufe(art, L, ds):
    """Zusammenhängende Läufe gleicher Art > 0 auf dem Ring: [(art_index, s_anfang, s_ende)] (s_ende > s_anfang)."""
    n = len(art)
    if not np.any(art > 0):
        return []
    if np.all(art == art[0]):
        return [(int(art[0]), 0.0, L)]
    start = int(np.flatnonzero(art != np.roll(art, 1))[0])       # Beginn eines Laufs: dort wechselt die Art
    out, i = [], 0
    while i < n:
        j = i
        a = art[(start + i) % n]
        while j < n and art[(start + j) % n] == a:
            j += 1
        if a > 0:
            out.append((int(a), (start + i) * ds, (start + j) * ds))
        i = j
    return out


def berechnen(ml, qp, param) -> list:
    """Modellreihen aller Seiten: [{art, seite, nr, modell, s_m, matrix}] im Generatorsystem (Zeilenvektor-Matrix
    wie ``pkg``: Achsen x, y, z, dann Verschiebung; ``platzierung`` setzt sie im Bau in die Welt)."""
    abschnitte = (param.get("seitenraum") or {}).get("abschnitte") or []
    if not any(ab.get("barriere_art") not in (None, "mauer") for ab in abschnitte):
        return []
    L = ml.laenge
    s = np.arange(0.0, L, SCHRITT_M)
    sub = ml.stationen(s)
    prof, _ = qp.an(sub.s, L)
    out = []
    for seite, vz in (("links", 1.0), ("rechts", -1.0)):
        art = np.asarray(prof[seite]["barriere_art"], int) * np.asarray(prof[seite]["barriere"], bool)
        for a_idx, s0, s1 in _laeufe(art, L, SCHRITT_M):
            name = BARRIERENARTEN[a_idx]
            a = ARTEN.get(name)
            if a is None or s1 - s0 < MIN_LAUF_M:
                continue
            ss = np.arange(s0, s1 + 1e-9, SCHRITT_M)
            if ss[-1] < s1 - 1e-6:
                ss = np.append(ss, s1)
            st = ml.stationen(np.mod(ss, L))
            pr, _ = qp.an(st.s, L)
            w = st.wl if vz > 0 else st.wr
            d = vz * (w + pr[seite]["e"][:, 5])                       # Fahrbahnseite der Mauer
            kante = st.punkt(d)
            kante[:, 1] = ml.hoehe_quer(st, d)
            # Reihenrichtung: Fahrbahn auf der Seite VORNE_Z des Modells (z = x × y zeigt rechts der Laufrichtung)
            if (vz > 0) == (VORNE_Z < 0):
                kante = kante[::-1]
            bogen = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(kante[:, (0, 2)], axis=0), axis=1))]
            laenge = float(bogen[-1])
            if laenge < MIN_LAUF_M:
                continue
            anzahl = max(1, int(round(laenge / a["laenge_m"])))
            if anzahl + len(out) > MAX_STUECKE:
                raise ValueError("Too many barrier pieces (more than %d)" % MAX_STUECKE)
            grenzen = np.linspace(0.0, laenge, anzahl + 1)
            pkt = np.column_stack([np.interp(grenzen, bogen, kante[:, k]) for k in range(3)])
            for k in range(anzahl):
                p0, p1 = pkt[k], pkt[k + 1]
                x = p1 - p0
                lx = float(np.linalg.norm(x))
                if lx < 1e-6:
                    continue
                xe = x / lx
                ze = np.cross(xe, [0.0, 1.0, 0.0])
                ze /= max(float(np.linalg.norm(ze)), 1e-9)
                ye = np.cross(ze, xe)
                # Knickt die Reihe zur Fahrbahn hin ab (Barriere außen in der Kurve), öffnet sich hinten ein Keil von
                # Tiefe × tan(Knick): das Stück um so viel verlängern (vorne überlappen die Stücke dann leicht)
                verlaengerung = 0.0
                if k + 1 < anzahl:
                    x2 = pkt[k + 2] - pkt[k + 1]
                    l2 = float(np.linalg.norm(x2))
                    if l2 > 1e-6 and float(np.dot(x2 / l2, ze)) * (-VORNE_Z) < 0.0:
                        knick = math.acos(max(-1.0, min(1.0, float(np.dot(xe, x2 / l2)))))
                        verlaengerung = min((a["z_hinten"] - a["z_vorne"]) * math.tan(min(knick, 1.0)),
                                            0.25 * a["laenge_m"])
                # Vorderkante (z_vorne bzw. z_hinten, je nach VORNE_Z) auf die Mauerkante, der Rest steckt in der Mauer
                ursprung = p0 - ze * (a["z_vorne"] if VORNE_Z < 0 else a["z_hinten"])
                modell = a["modell"]
                if k == 0 and a.get("anfang") and anzahl > 2:
                    modell = a["anfang"]
                elif k == anzahl - 1 and a.get("ende") and anzahl > 2:
                    modell = a["ende"]
                sx = (lx + verlaengerung) / a["laenge_m"]
                matrix = (list(xe * sx) + [0.0] + list(ye) + [0.0] + list(ze) + [0.0] + list(ursprung) + [1.0])
                # Kasten im Modellraum [Länge, y unten, y oben, z vorne, z hinten] für Vorschauen (Mapeditor-3D-Ansicht)
                kasten = [a.get("kasten_laenge_m", a["laenge_m"]), a["y"][0], a["y"][1], a["z_vorne"], a["z_hinten"]]
                out.append({"art": name, "seite": seite, "nr": k + 1, "modell": modell, "kasten": kasten,
                            "s_m": round(float(s0 + k * (s1 - s0) / anzahl) % L, 2),
                            "matrix": [round(float(v), 5) for v in matrix]})
    return out
