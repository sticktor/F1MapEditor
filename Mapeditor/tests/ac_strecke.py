"""Künstliche Assetto-Corsa-Strecke mit bekannten Maßen für die Tests des Imports (Issue #12, 23.12.2026).

Schreibt ``.kn5``, ``fast_lane.ai``, ``pit_lane.ai`` und die INI-Dateien selbst; es werden keine fremden Dateien gebraucht. Auch
``ego-werkzeuge/tests/ac_import_test.py`` nutzt dieses Modul.

Strecke: Rundkurs im Uhrzeigersinn, Rechteck 600 × 250 m mit Eckradius 60 m, 12 m breit, Länge ≈ 2.077 m. Achsen x Ost, y oben,
z Süd. Gelände ``hoehe(x, z)``: 1 % Gefälle nach Westen und ein Hügel im Nordosten, 100 m über null. Querabstand ``q`` ist links
positiv. Ziellinie auf der oberen Geraden bei s = 200 m, Pole rechts, Boxengasse rechts (innen).
"""

from __future__ import annotations

import io
import math
import struct
from pathlib import Path

import numpy as np

LAENGE_X, LAENGE_Z, RADIUS, BREITE = 600.0, 250.0, 60.0, 12.0
UMFANG = 2 * (LAENGE_X + LAENGE_Z) + 2 * math.pi * RADIUS
ZIEL_S = 200.0
HUEGEL = (560.0, -230.0, 12.0, 60.0)               # x, z, Höhe, Breite
#: Stationen: Ecken beginnen/enden (s), Kiesbett außen an Ecke 1, Leitplanke links der oberen Geraden
ECKE = math.pi * RADIUS / 2
KIES = (LAENGE_X, LAENGE_X + ECKE, 6.0, 22.0)
LEITPLANKE = (60.0, 560.0, 10.0)
GEBAEUDE = (250.0, -70.0, 20.0, 8.0, 12.0)         # Mitte x, z, Kanten x, Höhe, Kante z
BAEUME = [(-150.0 + 12.0 * i, 420.0 + 3.0 * (i % 2)) for i in range(12)]
BUESCHEL = [(-150.0 + 12.0 * i, 460.0) for i in range(12)]          # 0,45 m hoch: in keiner Größe ein Baum


def achse(s):
    """Mittellinie: (x, z, Tangente x, Tangente z) je Station s (m)."""
    einzeln = np.ndim(s) == 0
    s = np.mod(np.atleast_1d(np.asarray(s, float)), UMFANG)
    teile = [("g", LAENGE_X), ("b", ECKE), ("g", LAENGE_Z), ("b", ECKE)] * 2
    x, z, w = 0.0, 0.0, 0.0                         # Start oben links, Fahrtrichtung Ost (w = Winkel, im Bild rechts herum)
    aus = np.zeros((4,) + s.shape)
    s0 = 0.0
    for art, lang in teile:
        i = (s >= s0) & (s < s0 + lang + 1e-9)
        d = s - s0
        if art == "g":
            aus[0][i], aus[1][i] = x + d[i] * math.cos(w), z + d[i] * math.sin(w)
            aus[2][i], aus[3][i] = math.cos(w), math.sin(w)
            x, z = x + lang * math.cos(w), z + lang * math.sin(w)
        else:
            mx, mz = x - RADIUS * math.sin(w), z + RADIUS * math.cos(w)      # Mittelpunkt rechts der Fahrtrichtung
            v = w + d[i] / RADIUS
            aus[0][i], aus[1][i] = mx + RADIUS * np.sin(v), mz - RADIUS * np.cos(v)
            aus[2][i], aus[3][i] = np.cos(v), np.sin(v)
            w += lang / RADIUS
            x, z = mx + RADIUS * math.sin(w), mz - RADIUS * math.cos(w)
        s0 += lang
    return aus[:, 0] if einzeln else aus


def hoehe(x, z):
    hx, hz, hh, hb = HUEGEL
    return 100.0 + 0.01 * np.asarray(x) + hh * np.exp(-((np.asarray(x) - hx) ** 2 + (np.asarray(z) - hz) ** 2) / (2 * hb ** 2))


def punkt(s, q=0.0, dy=0.0):
    """Punkt q m links der Mitte (Welt x, y, z)."""
    x, z, tx, tz = achse(s)
    px, pz = x + np.asarray(q) * tz, z - np.asarray(q) * tx
    return np.stack([px, hoehe(px, pz) + dy, pz], -1)


# ------------------------------------------------------------------ Netze
def band(s0, s1, q0, q1, dy, schritt=4.0, quer=3.0):
    """Boden zwischen zwei Querabständen: (Vertices, Normalen, UV, Dreiecke); Normalen nach oben, Umlauf dazu passend."""
    s = np.linspace(s0, s1, max(2, int(math.ceil(abs(s1 - s0) / schritt)) + 1))
    q = np.linspace(q0, q1, max(2, int(math.ceil(abs(q1 - q0) / quer)) + 1))
    p = np.stack([punkt(s, qq, dy) for qq in q], 1)
    return _gitter(p)


def _gitter(p):
    n, m = p.shape[:2]
    i = (np.arange(n - 1)[:, None] * m + np.arange(m - 1)[None]).ravel()
    t = np.concatenate([np.stack([i, i + 1, i + m], 1), np.stack([i + 1, i + m + 1, i + m], 1)])
    v = p.reshape(-1, 3)
    e = v[t]
    if np.cross(e[:, 1] - e[:, 0], e[:, 2] - e[:, 0])[:, 1].mean() < 0:
        t = t[:, ::-1]
    nrm = np.tile([0.0, 1.0, 0.0], (len(v), 1))
    uv = np.stack(np.meshgrid(np.arange(m, dtype=float), np.arange(n, dtype=float)), -1).reshape(-1, 2)
    return v, nrm, uv, t


def mauer(s0, s1, q, hoch, schritt=4.0):
    s = np.linspace(s0, s1, max(2, int(math.ceil((s1 - s0) / schritt)) + 1))
    p = np.stack([punkt(s, q, -0.2), punkt(s, q, hoch)], 1)
    v, _n, uv, t = _gitter(p)
    e = v[t]
    n = np.cross(e[:, 1] - e[:, 0], e[:, 2] - e[:, 0])
    nrm = np.zeros_like(v)
    for k in range(3):
        np.add.at(nrm, t[:, k], n)
    return v, nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9), uv, t


def quader(x, y, z, bx, by, bz):
    """Geschlossener Quader (Mitte unten), Flächen nach außen."""
    v, n, uv, t = [], [], [], []
    for achse_, vorz in ((0, 1), (0, -1), (1, 1), (1, -1), (2, 1), (2, -1)):
        a, b = [k for k in range(3) if k != achse_]
        ecken = np.zeros((4, 3))
        ecken[:, achse_] = vorz
        ecken[:, a], ecken[:, b] = [-1, 1, 1, -1], [-1, -1, 1, 1]
        nrm = np.zeros(3)
        nrm[achse_] = vorz
        d = [(0, 1, 2), (0, 2, 3)]
        if np.dot(np.cross(ecken[1] - ecken[0], ecken[2] - ecken[0]), nrm) < 0:
            d = [(0, 2, 1), (0, 3, 2)]
        basis = 4 * len(v)
        v.append(ecken * np.array([bx, by, bz]) / 2 + np.array([x, y + by / 2, z]))
        n.append(np.tile(nrm, (4, 1)))
        uv.append(np.array([(0, 1), (1, 1), (1, 0), (0, 0)], float))
        t += [tuple(basis + k for k in f) for f in d]
    return np.concatenate(v), np.concatenate(n), np.concatenate(uv), np.array(t)


def baumkarten(orte, hoch=9.0, breit=5.0):
    """Je Baum zwei gekreuzte senkrechte Karten in einem gemeinsamen Netz (Shader ksTree)."""
    v, n, uv, t = [], [], [], []
    for x, z in orte:
        y = float(hoehe(x, z))
        for dx, dz in ((1.0, 0.0), (0.0, 1.0)):
            b = 4 * len(v)
            v.append(np.array([(x - dx * breit / 2, y, z - dz * breit / 2), (x + dx * breit / 2, y, z + dz * breit / 2),
                               (x + dx * breit / 2, y + hoch, z + dz * breit / 2), (x - dx * breit / 2, y + hoch, z - dz * breit / 2)]))
            n.append(np.tile([-dz, 0.0, dx], (4, 1)))
            uv.append(np.array([(0, 1), (1, 1), (1, 0), (0, 0)], float))
            t += [(b, b + 1, b + 2), (b, b + 2, b + 3)]
    return np.concatenate(v), np.concatenate(n), np.concatenate(uv), np.array(t)


# ------------------------------------------------------------------ KN5 schreiben
def _text(s):
    b = s.encode("utf-8")
    return struct.pack("<i", len(b)) + b


def netz(name, material, geometrie, sichtbar=True, lod=(0.0, 0.0)):
    return {"art": 2, "name": name, "material": material, "geometrie": geometrie, "sichtbar": sichtbar, "lod": lod}


def knoten(name, matrix=None, kinder=()):
    return {"art": 1, "name": name, "matrix": np.eye(4) if matrix is None else matrix, "kinder": list(kinder)}


def lage(p, vorne=(0.0, 1.0)):
    """Matrix eines Hilfspunkts: Verschiebung ``p``, +z zeigt nach ``vorne`` (x, z)."""
    m = np.eye(4)
    fx, fz = vorne
    m[0, :3], m[2, :3], m[3, :3] = (fz, 0.0, -fx), (fx, 0.0, fz), p
    return m


def _knoten_bytes(k):
    if k["art"] == 1:
        aus = struct.pack("<i", 1) + _text(k["name"]) + struct.pack("<iB", len(k["kinder"]), 1)
        aus += np.asarray(k["matrix"], "<f4").tobytes()
        return aus + b"".join(_knoten_bytes(c) for c in k["kinder"])
    v, n, uv, t = k["geometrie"]
    daten = np.zeros((len(v), 11), "<f4")
    daten[:, :3], daten[:, 3:6], daten[:, 6:8], daten[:, 8] = v, n, uv, 1.0
    s = int(k["sichtbar"])
    aus = struct.pack("<i", 2) + _text(k["name"]) + struct.pack("<iB", 0, 1) + struct.pack("<3B", 1, s, 0)
    aus += struct.pack("<i", len(v)) + daten.tobytes() + struct.pack("<i", t.size) + np.asarray(t, "<u2").tobytes()
    return aus + struct.pack("<ii2f4fB", k["material"], 0, *k["lod"], 0, 0, 0, 1000.0, s)


def kn5_bytes(texturen, materialien, wurzel, version=6):
    """``texturen`` = [(Name, Bytes)], ``materialien`` = [(Name, Shader, {Wert: float}, {Platz: Textur}, Alphatest)]."""
    aus = b"sc6969" + struct.pack("<i", version) + (struct.pack("<i", 0) if version > 5 else b"")
    aus += struct.pack("<i", len(texturen))
    for name, daten in texturen:
        aus += struct.pack("<i", 1) + _text(name) + struct.pack("<i", len(daten)) + daten
    aus += struct.pack("<i", len(materialien))
    for name, shader, werte, plaetze, alphatest in materialien:
        aus += _text(name) + _text(shader) + struct.pack("<BBi", 0, int(alphatest), 0) + struct.pack("<i", len(werte))
        for k, w in werte.items():
            aus += _text(k) + struct.pack("<10f", w, *([0.0] * 9))
        aus += struct.pack("<i", len(plaetze))
        for i, (platz, tex) in enumerate(plaetze.items()):
            aus += _text(platz) + struct.pack("<i", i) + _text(tex)
    return aus + _knoten_bytes(wurzel)


# ------------------------------------------------------------------ KI-Linien
def ki_bytes(p, links=None, rechts=None, version=7):
    p = np.asarray(p, float)
    if version == -1:
        aus = np.zeros((len(p), 5), "<f4")
        aus[:, :3] = p
        return struct.pack("<2i", -1, len(p)) + aus.tobytes()
    weg = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    kopf = np.zeros(len(p), np.dtype([("p", "<f4", 3), ("weg", "<f4"), ("nummer", "<i4")]))
    kopf["p"], kopf["weg"], kopf["nummer"] = p, weg, np.arange(len(p))
    zusatz = np.zeros((len(p), 18), "<f4")
    if links is not None:
        zusatz[:, 5], zusatz[:, 6] = links, rechts
    return struct.pack("<4i", 7, len(p), 0, 0) + kopf.tobytes() + struct.pack("<i", len(p)) + zusatz.tobytes() + struct.pack("<i", 0)


def png(farbe, alpha=False):
    from PIL import Image
    a = np.zeros((64, 64, 4), np.uint8)
    a[...] = (*farbe, 255)
    a[::8, :, :3] = 20
    if alpha:
        a[:, :16, 3] = 0
    puffer = io.BytesIO()
    Image.fromarray(a, "RGBA").save(puffer, "PNG")
    return puffer.getvalue()


# ------------------------------------------------------------------ Strecke
def schreiben(ordner, ki=True, kulisse=True, name="Testring", layout=None, box=True, pole_s=-5.0, box_s=(-260.0, 260.0)):
    """Streckenordner schreiben; Rückgabe: Pfad. ``ki=False``: ohne ``fast_lane.ai``; ``layout``: Unterordner-Layout;
    ``pole_s``/``box_s``: Lage der Pole und der Boxengasse (Anfang, Ende) in Metern ab der Zeitlinie."""
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    mats = [("asphalt", "ksPerPixel", {"ksDiffuse": 0.4, "ksAmbient": 0.4}, {}, False),
            ("kerb_red", "ksPerPixel", {}, {}, False), ("grass", "ksMultilayer", {}, {}, False),
            ("gravel", "ksPerPixel", {}, {}, False), ("armco", "ksPerPixel", {}, {}, False),
            ("house", "ksPerPixel", {"ksDiffuse": 0.4, "ksAmbient": 0.4}, {"txDiffuse": "house.png"}, False),
            ("trees", "ksTree", {}, {"txDiffuse": "tree.png"}, True), ("lines", "ksPerPixel", {}, {}, False)]
    A, K, G, S, W, H, B, L = range(8)
    x = np.arange(-240.0, 881.0, 16.0)
    z = np.arange(-300.0, 681.0, 16.0)
    X, Z = np.meshgrid(x, z, indexing="ij")
    kinder = [netz("1GRASS_ground", G, _gitter(np.stack([X, hoehe(X, Z), Z], -1))),
              netz("1ROAD_main", A, band(0.0, UMFANG, -BREITE / 2, BREITE / 2, 0.05)),
              # Einmündung links: gleiche Oberfläche, darf die Fahrbahn nicht breiter machen
              netz("1ROAD_junction", A, band(1100.0, 1130.0, 5.0, 40.0, 0.04)),
              netz("1SAND_trap", S, band(KIES[0], KIES[1], KIES[2], KIES[3], 0.03)),
              netz("1WALL_armco", W, mauer(LEITPLANKE[0], LEITPLANKE[1], LEITPLANKE[2], 1.1))]
    for i in range(4):                                             # Randsteine innen (rechts) in jeder Ecke
        s0 = [LAENGE_X, LAENGE_X + ECKE + LAENGE_Z, 2 * LAENGE_X + 2 * ECKE + LAENGE_Z, 2 * (LAENGE_X + LAENGE_Z) + 3 * ECKE][i]
        kinder.append(netz("1KERB_%d" % i, K, band(s0, s0 + ECKE, -BREITE / 2 - 1.5, -BREITE / 2, 0.07)))
    def hilfspunkt(n, s, q):
        _x, _z, tx, tz = achse(s)
        return knoten(n, lage(punkt(s, q), (float(tx), float(tz))))
    kinder += [hilfspunkt("AC_TIME_0_L", ZIEL_S, 7.0), hilfspunkt("AC_TIME_0_R", ZIEL_S, -7.0),
               hilfspunkt("AC_TIME_1_L", ZIEL_S + 700, 7.0), hilfspunkt("AC_TIME_1_R", ZIEL_S + 700, -7.0),
               hilfspunkt("AC_TIME_2_L", ZIEL_S + 1400, 7.0), hilfspunkt("AC_TIME_2_R", ZIEL_S + 1400, -7.0)]
    kinder += [hilfspunkt("AC_START_%d" % i, ZIEL_S + pole_s - 9.0 * i, -3.0 if i % 2 == 0 else 3.0) for i in range(8)]
    if box:
        kinder += [hilfspunkt("AC_PIT_%d" % i, ZIEL_S + 60.0 - 12.0 * i, -24.0) for i in range(8)]
    if kulisse:
        gx, gz, bx, by, bz = GEBAEUDE
        kinder += [netz("HOUSE_1", H, quader(gx, float(hoehe(gx, gz)), gz, bx, by, bz)),
                   netz("BOX_on_track", H, quader(*(float(v) for v in punkt(1300.0, 0.0)), 3.0, 2.0, 3.0)),
                   netz("HOUSE_far", H, quader(gx, float(hoehe(gx, gz)), gz, bx, by, bz), lod=(400.0, 0.0)),
                   netz("BOLT_close", H, quader(0.0, 100.0, 330.0, 2.0, 2.0, 2.0), lod=(0.0, 40.0)),
                   netz("ARMCO_visual", W, mauer(LEITPLANKE[0], LEITPLANKE[1], LEITPLANKE[2] + 0.3, 1.0)),
                   netz("LINES_white", L, band(0.0, 400.0, 5.7, 5.9, 0.06)),
                   netz("SKY_dome", H, quader(300.0, 100.0, 200.0, 5000.0, 900.0, 5000.0)),
                   netz("TREES", B, baumkarten(BAEUME)), netz("TREES_tufts", B, baumkarten(BUESCHEL, 0.45, 0.5))]
    datei = ordner / (ordner.name + ".kn5")
    datei.write_bytes(kn5_bytes([("house.png", png((190, 150, 110))), ("tree.png", png((60, 130, 60), True))], mats,
                                knoten("root", kinder=kinder)))
    unter = ordner / layout if layout else ordner
    if layout:
        (ordner / ("models_%s.ini" % layout)).write_text("[MODEL_0]\nFILE=%s\nPOSITION=0,0,0\nROTATION=0,0,0\n" % datei.name)
    (unter / "ai").mkdir(parents=True, exist_ok=True)
    (unter / "data").mkdir(parents=True, exist_ok=True)
    s = ZIEL_S + np.arange(0.0, UMFANG, 1.5)
    q = 2.5 * np.sin(2 * math.pi * s / UMFANG * 3)                 # Ideallinie pendelt über die Fahrbahn
    if ki:
        links, rechts = BREITE / 2 - q, BREITE / 2 + q
        offen = (np.mod(s, UMFANG) > 1100) & (np.mod(s, UMFANG) < 1130)
        links[offen] += 34.0                                       # an der Einmündung reißt die Angabe aus
        (unter / "ai" / "fast_lane.ai").write_bytes(ki_bytes(punkt(s, q, 0.05), links, rechts))
        if box:
            sb = np.arange(ZIEL_S + box_s[0], ZIEL_S + box_s[1] + 1.0, 2.0)
            weg = np.clip(np.minimum(sb - sb[0], sb[-1] - sb) / 60.0, 0.0, 1.0)
            (unter / "ai" / "pit_lane.ai").write_bytes(ki_bytes(punkt(sb, -2.0 - 18.0 * weg, 0.05)))
    (unter / "data" / "drs_zones.ini").write_text("[ZONE_0]\nDETECTION=0.80 ; vor der letzten Ecke\nSTART=0.92\nEND=0.10\n")
    (ordner / "data").mkdir(exist_ok=True)
    (ordner / "data" / "surfaces.ini").write_text(
        "[SURFACE_0]\nKEY=ROAD\nIS_VALID_TRACK=1\nFRICTION=0.99\n[SURFACE_1]\nKEY=SAND\nIS_VALID_TRACK=0\nFRICTION=0.6\nWAV=sand.wav\n")
    ui = ordner / "ui" / layout if layout else ordner / "ui"
    ui.mkdir(parents=True, exist_ok=True)
    (ui / "ui_track.json").write_text('{"name": "%s", "author": "Test Author", "length": "2,077 m", "pitboxes": "8",\n '
                                      '"description": "Zeilenumbruch\nim Text",}' % name, encoding="utf-8")
    return ordner
