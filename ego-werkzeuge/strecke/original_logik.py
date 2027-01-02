"""Rennlogik des Originals mit einem geänderten Abschnitt verbinden (24.12.2026, docs/original_1zu1.md).

Grundlage ist das neutrale Schema (``spielformat.neutral_aus_strecke``): Haupt- und Boxenlinie (TrackSpace), KI-Tore mit
Ideallinie und Grenzen, Kurven- und Bremslinien, TS-Volumen, Zonen (TM). Außerhalb der geänderten Stücke bleibt jeder Eintrag
der des Spiels, die Boxengasse immer. In einem geänderten Stück kommen Linie, Tore, Kurven und Volumen aus dem Generator:

* Die Ideallinie des Generators läuft an Anfang und Ende auf ``LINIE_UEBERGANG_M`` in die des Originals.
* Höhen folgen der gebauten Fahrbahn, mit demselben Abstand wie im Original (Tore 0,10 m darüber).
* Fortschritte (Zonen, Sektoren) werden stückweise linear auf die neue Rundenlänge abgebildet.
* Bremslinien behalten ihre Nummern; in geänderten Kurven stehen sie nach den Regeln aus ``bremsvorgaenge`` (jeder Bremsvorgang
  eine, keine im Bremsweg der nächsten Kurve). Neue bekommen frei gewordene Nummern, sonst eine zwischen den Nachbarn (wie 5, 45,
  115 im Spiel) – deren Fahrzeugdaten legt ``original_ki`` an.
"""
from __future__ import annotations

import math
import re
from typing import Dict, List, Optional, Tuple

import numpy as np

LINIE_UEBERGANG_M = 70.0
#: So weit hinter dem neuen Stück kann die KI schneller ankommen als im Original
DAHINTER_M = 300.0
TOR_HOEHE_M = 0.10
#: Abstand der neuen Knoten der Hauptlinie (Suzuka 8,6 m) und Mindestabstand neuer zu alten Einträgen
KNOTEN_M, ABSTAND_TOR_M, ABSTAND_TS_M = 8.5, 5.0, 8.0


def _sanft(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


class Ring:
    """Geschlossene Polylinie mit 3D-Bogenlänge: Punkt ↔ Fortschritt."""

    def __init__(self, punkte):
        self.p = np.asarray(punkte, float)
        self.q = np.roll(self.p, -1, axis=0)
        self.l = np.linalg.norm(self.q - self.p, axis=1)
        self.cum = np.r_[0.0, np.cumsum(self.l)]
        self.L = float(self.cum[-1])

    def fortschritt(self, x) -> Tuple[np.ndarray, np.ndarray]:
        """(Fortschritt 0…1, Abstand) der nächsten Stelle; Höhe zählt mit (Brücken)."""
        x = np.atleast_2d(np.asarray(x, float))
        d = self.q - self.p
        aus, ab = np.zeros(len(x)), np.zeros(len(x))
        for i, z in enumerate(x):
            t = np.clip(np.einsum("ij,ij->i", z - self.p, d) / np.maximum(self.l ** 2, 1e-12), 0.0, 1.0)
            r = np.linalg.norm(self.p + t[:, None] * d - z, axis=1)
            j = int(np.argmin(r))
            aus[i], ab[i] = (self.cum[j] + t[j] * self.l[j]) / self.L, r[j]
        return aus % 1.0, ab


def _in(p, a, b):
    """Liegt der Fortschritt im Bereich a → b (über 1 hinweg)?"""
    p = np.asarray(p, float)
    return ((p - a) % 1.0) < ((b - a) % 1.0)


class Verbinder:
    def __init__(self, n0: dict, ng: dict, *, linie, linie_alt, bereiche: List, boden, log=print):
        """``n0``: Original, ``ng``: Generator (beide ``spielformate``, Spielkoordinaten); ``linie``: neue Strecke
        (``original_gelaende.Linie``), ``bereiche``: geänderte Stücke des Verlaufs (``original_gelaende.Bereich``), ``boden``:
        Höhenabfrage der gebauten Fahrphysik."""
        self.n0, self.ng, self.linie, self.boden, self.log = n0, ng, linie, boden, log
        self.haupt0 = next(s for s in n0["TrackSpace"]["splines"] if s["closed"])
        self.r0 = Ring(self.haupt0["position"])
        kn = np.asarray(self.haupt0["position"], float)
        h = boden.hoehe(kn[:, (0, 2)], kn[:, 1], 3.0)
        self.knoten_hoehe = float(np.nanmedian(kn[:, 1] - h)) if np.isfinite(h).any() else 0.0
        self.stuecke = []
        for b in bereiche:
            a, e = linie.punkt([b.stationen[0]], [0.0])[0], linie.punkt([b.stationen[-1]], [0.0])[0]
            (fa, fe), ab = self.r0.fortschritt([a, e])
            if ab.max() > 1.5:
                raise ValueError("The changed section does not end on the original track (%.1f m beside it)" % ab.max())
            self.stuecke.append(dict(b=b, fa=float(fa), fe=float(fe), a=a, e=e))
        self.stuecke.sort(key=lambda x: x["fa"])
        q = np.arange(int(linie.L)) * (linie.L / int(linie.L))
        self.q, self.cq = q, linie.an(q)[0]
        self._linie_bauen()

    # -------------------------------------------------------------------------- Hilfen
    def station(self, x) -> np.ndarray:
        """Station der neuen Strecke (Meter ab Ziellinie) zu Punkten der Spielwelt."""
        x = np.atleast_2d(np.asarray(x, float))
        d = (x[:, None, 0] - self.cq[None, :, 0]) ** 2 + (x[:, None, 2] - self.cq[None, :, 2]) ** 2 + 4.0 * (
            x[:, None, 1] - self.cq[None, :, 1]) ** 2
        return self.q[np.argmin(d, axis=1)]

    def auf_boden(self, p, hoehe: float) -> np.ndarray:
        p = np.atleast_2d(np.asarray(p, float)).copy()
        h = self.boden.hoehe(p[:, (0, 2)], p[:, 1], 4.0)
        p[:, 1] = np.where(np.isfinite(h), h + hoehe, p[:, 1])
        return p

    def _rel(self, stueck, s):
        """Meter ab Anfang des Stücks; −1, wenn außerhalb."""
        b = stueck["b"]
        r = np.mod(np.asarray(s, float) - b.stationen[0], self.linie.L)
        return np.where(r <= b.laenge, r, -1.0)

    # -------------------------------------------------------------------------- Hauptlinie und Fortschritt
    def _linie_bauen(self):
        kn, f0 = self.r0.p, self.r0.cum[:-1] / self.r0.L
        drin = np.zeros(len(kn), bool)
        for x in self.stuecke:
            rand = 2.0 / self.r0.L
            drin |= _in(f0, (x["fa"] - rand) % 1.0, (x["fe"] + rand) % 1.0)
            n = max(2, int(round(x["b"].laenge / KNOTEN_M)))
            s = np.mod(x["b"].stationen[0] + np.linspace(0.0, x["b"].laenge, n + 1), self.linie.L)
            p = self.auf_boden(self.linie.punkt(s, np.zeros(len(s))), self.knoten_hoehe)
            p[0, 1], p[-1, 1] = self._hoehe0(x["fa"]), self._hoehe0(x["fe"])
            x["neu"] = p
        eintraege = [(float(f), 0, k, None) for k, f in enumerate(f0) if not drin[k]]
        for i, x in enumerate(self.stuecke):
            # Stück über Knoten 0 hinweg (die Zeitnahme beginnt dort): am selben Anteil teilen
            breite = (x["fe"] - x["fa"]) % 1.0
            for j, p in enumerate(x["neu"]):
                f = (x["fa"] + breite * j / (len(x["neu"]) - 1)) % 1.0
                eintraege.append((f, 1, i, (j, p)))
        eintraege.sort(key=lambda e: (e[0], e[1]))
        self.knoten = np.array([kn[k] if art == 0 else info[1] for _f, art, k, info in eintraege])
        self.r1 = Ring(self.knoten)
        f1 = self.r1.cum[:-1] / self.r1.L
        for n, (_f, art, i, info) in enumerate(eintraege):
            if art == 1 and info[0] == 0:
                self.stuecke[i]["ga"] = float(f1[n])
            if art == 1 and info[0] == len(self.stuecke[i]["neu"]) - 1:
                self.stuecke[i]["ge"] = float(f1[n])
        # Stützstellen alt → neu: alle behaltenen Knoten und die Grenzen der Stücke. Nur zwischen den Grenzen zu rechnen genügt nicht:
        # Der Vieleckzug wird an den Nahtstellen um Zentimeter bis 1 m kürzer oder länger, und die Ziellinie läge daneben (Baku)
        paare = [(float(f0[k]), float(f1[n])) for n, (_f, art, k, _x) in enumerate(eintraege) if art == 0]
        paare += [(x["fa"], x["ga"]) for x in self.stuecke] + [(x["fe"], x["ge"]) for x in self.stuecke]
        paare.sort()
        a, b = (np.unwrap(np.array(w) * 2 * math.pi) / (2 * math.pi) for w in zip(*paare))
        ok = np.r_[True, (np.diff(a) > 1e-9) & (np.diff(b) > 0)]
        a, b = a[ok], b[ok]
        self._a, self._b = np.r_[a, a[0] + 1.0], np.r_[b, b[0] + 1.0]

    def _hoehe0(self, f):
        j = int(np.clip(np.searchsorted(self.r0.cum, f * self.r0.L, "right") - 1, 0, len(self.r0.p) - 1))
        t = (f * self.r0.L - self.r0.cum[j]) / max(self.r0.l[j], 1e-9)
        return float(self.r0.p[j, 1] * (1 - t) + self.r0.q[j, 1] * t)

    def neu(self, f):
        """Fortschritt im Original → Fortschritt auf der neuen Hauptlinie."""
        x = self._a[0] + np.mod(np.asarray(f, float) - self._a[0], 1.0)
        return np.mod(np.interp(x, self._a, self._b), 1.0)

    def geaendert(self, f) -> np.ndarray:
        m = np.zeros(np.shape(f), bool)
        for x in self.stuecke:
            m |= _in(f, x["fa"], x["fe"])
        return m

    # -------------------------------------------------------------------------- KI-Tore
    def tore(self):
        """Liste der Haupttore in Fahrtrichtung mit ``f`` (neuer Fortschritt) und ``alt`` (alte Nummer oder None)."""
        haupt0 = [g for g in self.n0["AISplineData"]["gates"] if "pit" not in g["name"]]
        f0, _ = self.r0.fortschritt([g["position"] for g in haupt0])
        aus = []
        for g, f in zip(haupt0, f0):
            nah = any(min((f - x["fa"]) % 1.0, (x["fa"] - f) % 1.0, (f - x["fe"]) % 1.0, (x["fe"] - f) % 1.0) * self.r0.L
                      < ABSTAND_TOR_M and _in(f, x["fa"], x["fe"]) for x in self.stuecke)
            if not self.geaendert(f) or (nah and False):
                aus.append(dict(f=float(self.neu(f)), alt=int(g["id"]), tor={k: v for k, v in g.items()}))
        hauptg = [g for g in self.ng["AISplineData"]["gates"] if "pit" not in g["name"]]
        sg = self.station([g["position"] for g in hauptg])
        for x in self.stuecke:
            r = self._rel(x, sg)
            nimm = [i for i in np.argsort(r) if ABSTAND_TOR_M <= r[i] <= x["b"].laenge - ABSTAND_TOR_M]
            if not nimm:
                continue
            versatz = self._linienversatz(x, haupt0, f0, hauptg, sg)
            for i in nimm:
                t = self._tor(hauptg[i], float(versatz(r[i])))
                f, _d = self.r1.fortschritt([t["position"]])
                aus.append(dict(f=float(f[0]), alt=None, tor=t, station=float(sg[i]), gen=int(hauptg[i]["id"])))
        aus.sort(key=lambda e: e["f"])
        self.liste = aus
        for i, e in enumerate(aus):
            e["id"] = i
        return aus

    def _quer(self, p, s):
        """Querabstand (links positiv) eines Punkts zur neuen Mittellinie an Station ``s``."""
        c, nl, *_ = self.linie.an([s])
        return float((p[0] - c[0, 0]) * nl[0, 0] + (p[2] - c[0, 2]) * nl[0, 1])

    def _linienversatz(self, x, haupt0, f0, hauptg, sg):
        """Um so viel (m, links positiv) weicht die Ideallinie des Originals an den Enden von der des Generators ab;
        Rückgabe: Funktion der Meter im Stück, die beides ineinander laufen lässt."""
        enden = []
        for f, s in ((x["fa"], x["b"].stationen[0]), (x["fe"], x["b"].stationen[-1])):
            i = int(np.argmin(np.minimum((f0 - f) % 1.0, (f - f0) % 1.0)))
            j = int(np.argmin(np.minimum(np.mod(sg - s, self.linie.L), np.mod(s - sg, self.linie.L))))
            po, pg = haupt0[i]["position"], hauptg[j]["position"]
            enden.append(self._quer(po, float(self.station([po])[0])) - self._quer(pg, float(sg[j])))
        u = min(LINIE_UEBERGANG_M, x["b"].laenge / 2.0)
        return lambda r: enden[0] * (1.0 - _sanft(np.asarray(r) / u)) + enden[1] * (1.0 - _sanft((x["b"].laenge - np.asarray(r)) / u))

    def _tor(self, g, links_m: float) -> dict:
        """Tor des Generators mit verschobener Ideallinie (Meter nach links) auf der gebauten Fahrbahn."""
        n = np.asarray(g["normal"], float)
        w = {e["type"]: float(e["length"]) for e in g["waypoints"]}
        p = np.asarray(g["position"], float)
        rechts = n / max(np.linalg.norm(n), 1e-9)             # die Normale eines Tors zeigt quer nach rechts, dorthin zählen die Längen
        lo, hi = w.get("left_racing_limit", -3.0) + 0.2, w.get("right_racing_limit", 3.0) - 0.2
        d = float(np.clip(-links_m, min(lo, 0.0), max(hi, 0.0)))
        q = self.auf_boden(p + d * rechts, TOR_HOEHE_M)[0]
        return dict(name=g["name"], position=[float(v) for v in q], normal=[float(v) for v in n],
                    waypoints=[{"type": t, "length": 0.0 if t == "racing_line" else l - d} for t, l in w.items()])

    def tor_bei(self, f: float) -> int:
        """Nummer des Haupttors, das dem neuen Fortschritt am nächsten liegt."""
        fs = np.array([e["f"] for e in self.liste])
        return int(np.argmin(np.minimum((fs - f) % 1.0, (f - fs) % 1.0)))

    # -------------------------------------------------------------------------- alles zusammen
    def verbinden(self) -> Tuple[dict, dict]:
        import copy
        n1 = copy.deepcopy(self.n0)
        self.tore()
        ai0, ai1, n = self.n0["AISplineData"], n1["AISplineData"], len(self.liste)
        box0 = [g for g in ai0["gates"] if "pit" in g["name"]]
        nr = {e["alt"]: e["id"] for e in self.liste if e["alt"] is not None}
        nr.update({int(g["id"]): n + i for i, g in enumerate(box0)})
        haupt0 = [g for g in ai0["gates"] if "pit" not in g["name"]]
        f0 = dict(zip([int(g["id"]) for g in haupt0], self.r0.fortschritt([g["position"] for g in haupt0])[0]))

        def neu_nr(alt):
            alt = int(alt)
            return nr[alt] if alt in nr else self.tor_bei(float(self.neu(f0[alt])))

        def mit_nummer(g, i):
            return dict(g, id=i, name=re.sub(r"\d+$", "%03d" % i, g["name"]))
        ai1["gates"] = [mit_nummer(e["tor"], e["id"]) for e in self.liste] + [mit_nummer(g, n + i) for i, g in enumerate(box0)]
        # Routen: Hauptring neu, Boxenkette mit neuen Nummern
        links = [(n - 1, 0)] + [(i, i + 1) for i in range(n - 1)]
        routen = []
        for r in ai0["routes"]:
            if r["type"] == "track":
                routen.append(dict(r, from_link="0", to_link=str(n - 1)))
            else:
                kette = [(neu_nr(l["from_gate"]), neu_nr(l["to_gate"]))
                         for l in ai0["links"][int(r["from_link"]):int(r["to_link"]) + 1]]
                routen.append(dict(r, from_link=str(len(links)), to_link=str(len(links) + len(kette) - 1)))
                links += kette
        ai1["links"] = [{"id": i, "from_gate": a, "to_gate": b} for i, (a, b) in enumerate(links)]
        ai1["routes"] = routen
        kurven = self._kurven(ai0, neu_nr, f0, n)
        brems = self._bremslinien(ai0, ai1, neu_nr, f0, n, kurven)
        self._kurven_schreiben(ai1, kurven, neu_nr, n)
        from .kurvenlinien import anfaenge_setzen
        anfaenge_setzen(ai1, nur={ia for ia, _ib in kurven["neu"]})                # die Kurven des Originals bleiben, wie sie sind
        ai1["retire_lines"] = self._ausrollplaetze(ai0, neu_nr, f0)
        from .logik import boxenanschluesse_freihalten
        boxenanschluesse_freihalten(ai1)                       # neue Tore und Linien neben Abzweig oder Einmündung der Boxenroute
        n1["TrackSpace"]["splines"] = [
            dict(name=s["name"], closed=True, position=self.knoten.tolist(), progress=(self.r1.cum[:-1] / self.r1.L).tolist(),
                 laenge_m=self.r1.L) if s["closed"] else s for s in self.n0["TrackSpace"]["splines"]]
        ts = self._ts(n1)
        haupt = self.haupt0["name"]
        for z in n1["TM"]["markup"]:
            if z["SplineName"] == haupt:
                ganz = float(z["End"]) >= 1.0 - 1e-9
                z["Start"] = 0.0 if float(z["Start"]) <= 1e-9 else round(float(self.neu(float(z["Start"]))), 6)
                z["End"] = 1.0 if ganz else round(float(self.neu(float(z["End"]))), 6)
        info = {"laenge_alt_m": round(self.r0.L, 1), "laenge_m": round(self.r1.L, 1), "tore": n, "tore_neu": sum(
            e["alt"] is None for e in self.liste), "kurven": {"entfernt": len(kurven["entfernt"]), "neu": len(kurven["neu"]),
                                                              "haupt": kurven["haupt"], "ohne_bremsen": kurven["gestrichen"]},
            "bremslinien": brems, "ts_volumen": ts,
            "stuecke": [{"alt": [round(x["fa"], 5), round(x["fe"], 5)], "neu": [round(x["ga"], 5), round(x["ge"], 5)]}
                        for x in self.stuecke]}
        self.log("Race logic joined: lap %.0f → %.0f m, %d of %d waypoints new, corners −%d +%d, braking lines −%d "
                 "+%d%s" % (
            self.r0.L, self.r1.L, info["tore_neu"], n, len(kurven["entfernt"]), len(kurven["neu"]), brems["entfernt"], brems["neu"],
            " (new numbers %s)" % ", ".join(map(str, brems["neue_ids"])) if brems["neue_ids"] else ""))
        return n1, info

    def _kurven(self, ai0, neu_nr, f0, n):
        """Kurvenlinien: Paare aus Anfang und Ende (``paare`` behalten, ``neu`` aus dem Generator in geänderten Stücken). Ragt eine
        Kurve des Originals ins geänderte Stück, entfällt sie ganz; für ihren unveränderten Teil gelten dann auch die Kurven des
        Generators (Madrid: sonst hatte die Kurve vor dem Stück weder Kurven- noch Bremslinie)."""
        paare, entfernt, weg = [], [], []
        # Hauptkurven: Anfang und Ende in derselben Reihenfolge; die Boxenroute hat in Melbourne ein Ende mehr als Anfänge
        haupt, boxenroute = ([[l for l in ai0[k] if (int(l["gate_id"]) in f0) == h] for k in ("corner_start_lines", "corner_end_lines")]
                             for h in (True, False))
        for s, e in zip(*haupt):
            a, b = int(s["gate_id"]), int(e["gate_id"])
            if a in f0 and b in f0:
                treffer = any(_in(f0[a], x["fa"], x["fe"]) or _in(f0[b], x["fa"], x["fe"]) or _in(x["fa"], f0[a], f0[b])
                              for x in self.stuecke)
                if treffer:
                    entfernt.append((f0[a], f0[b]))
                    weg.append((float(self.neu(f0[a])), float(self.neu(f0[b]))))
                    continue
            paare.append((neu_nr(a), neu_nr(b), s))
        gen = {e["gen"]: e["id"] for e in self.liste if e["alt"] is None}
        g_ai = self.ng["AISplineData"]
        st = dict(zip([int(g["id"]) for g in g_ai["gates"]], self.station([g["position"] for g in g_ai["gates"]])))
        box = {int(g["id"]) for g in g_ai["gates"] if "pit" in g["name"]}
        belegt = [(a, b) for a, b, _s in paare if a < n and b < n]
        neue_tore = [i for i, e in enumerate(self.liste) if e["alt"] is None]
        neu = []

        def im_wegfall(sa, sb):
            """Liegt die Kurve des Generators (Meter ab der Ziellinie) auf einer entfallenen Kurve des Originals?"""
            fa, fb = (float(self.r1.fortschritt([self.linie.punkt([x], [0.0])[0]])[0][0]) for x in (sa, sb))
            return any(_in(fa, a, b) or _in(fb, a, b) or _in(a, fa, fb) for a, b in weg)
        for s, e in zip(g_ai["corner_start_lines"], g_ai["corner_end_lines"]):
            a, b = int(s["gate_id"]), int(e["gate_id"])
            if a in box or b in box:
                continue
            sa, sb = st[a], st[b]
            if not any(self._rel(x, sa) >= 0 or self._rel(x, sb) >= 0
                       or np.mod(x["b"].stationen[0] - sa, self.linie.L) < np.mod(sb - sa, self.linie.L) for x in self.stuecke) \
                    and not im_wegfall(sa, sb):
                continue
            ia = gen.get(a, self.tor_bei(float(self.r1.fortschritt([self.linie.punkt([sa], [0.0])[0]])[0][0])))
            ib = gen.get(b, self.tor_bei(float(self.r1.fortschritt([self.linie.punkt([sb], [0.0])[0]])[0][0])))
            for c, d in belegt:                              # nicht in eine behaltene Kurve hineinragen, keine verschlucken
                lang = (ib - ia) % n
                if 0 < (c - ia) % n and (c - ia) % n <= (d - ia) % n < lang:
                    davor = sum((t - ia) % n < (c - ia) % n for t in neue_tore)
                    danach = sum((d - ia) % n < (t - ia) % n <= lang for t in neue_tore)
                    ia, ib = ((d + 1) % n, ib) if danach >= davor else (ia, (c - 1) % n)
                    continue
                if (ib - c) % n <= (d - c) % n:
                    ib = (c - 1) % n
                if (ia - c) % n <= (d - c) % n:
                    ia = (d + 1) % n
            if 2 <= (ib - ia) % n < n // 2:
                neu.append((ia, ib))
                belegt.append((ia, ib))
        return {"entfernt": entfernt, "paare": paare, "neu": sorted(neu), "gestrichen": 0, "haupt": 0, "box": boxenroute}

    def _kurven_schreiben(self, ai1, kurven, neu_nr, n):
        """Hauptkurven neu durchnummeriert, danach die der Boxenroute wie im Original (nur neue Tornummern)."""
        haupt = sorted(kurven["paare"] + [(a, b, {}) for a, b in kurven["neu"]], key=lambda p: p[0])
        kurven["haupt"] = k = len(haupt)

        def anfang(i, tor, s):
            return dict({"id": str(i), "gate_id": str(tor)}, **({"pair_id": str(neu_nr(s["pair_id"]))} if "pair_id" in s else {}))
        starts, enden = kurven["box"]
        ai1["corner_start_lines"] = ([anfang(i, a, s) for i, (a, _b, s) in enumerate(haupt)]
                                     + [anfang(k + i, neu_nr(s["gate_id"]), s) for i, s in enumerate(starts)])
        ai1["corner_end_lines"] = ([{"id": str(i), "gate_id": str(b)} for i, (_a, b, _s) in enumerate(haupt)]
                                   + [{"id": str(k + i), "gate_id": str(neu_nr(e["gate_id"]))} for i, e in enumerate(enden)])

    def _linien_verteilen(self, tore, kurven, fest, hoechstens, behalten=()):
        """Tore neuer Bremslinien in ``kurven`` (Paare von Tornummern, Kurven ohne sinnvolle Linie entfallen daraus); ``fest``: Tore
        der behaltenen Linien, ``behalten``: Kurven des Originals. Kommt die KI durch das neue Stück schneller an eine von ihnen,
        bekommt auch sie eine Linie (Madrid). Regeln wie ``bremsvorgaenge.zuordnen``, das die ganze Runde verteilt."""
        from . import bremsvorgaenge as bv
        from .pruefregeln import BREMSLINIEN_MIN_ABSTAND_GATES as ABSTAND
        n = len(tore)
        p = bv.tempoprofil([(g["position"][0], g["position"][2]) for g in tore])
        liste, linien = bv.vorgaenge(p), []
        ort = lambda i: float(p.s[i % n])                                 # noqa: E731
        innen = lambda kv: [(kv[0] + j) % n for j in range(1, (kv[1] - kv[0]) % n + 1)] or [kv[0]]   # noqa: E731
        frei = lambda i: all(min((i - b) % n, (b - i) % n) >= ABSTAND for b in linien + fest)        # noqa: E731
        verdeckt = lambda i: bv.ueberschuss(p, liste, ort(i))[0] >= bv.UEBERSCHUSS_KMH               # noqa: E731

        def wunsch(auswahl, ziel=None):
            """Frühestes Tor mit fast der stärksten Krümmung (dort liest das Spiel den Radius), dann die nächsten dazu."""
            stark = max(p.kruemmung[i] for i in auswahl)
            erstes = next(i for i in auswahl if p.kruemmung[i] >= bv.SCHEITEL_ANTEIL * stark)
            mitte = ort(erstes) if ziel is None else ziel
            return [erstes] + sorted((i for i in auswahl if i != erstes), key=lambda i: abs(p.abstand(mitte, ort(i))))
        neue_tore = [i for i, e in enumerate(self.liste) if e["alt"] is None]
        for a in sorted(liste, key=lambda a: -a.abfall_kmh):              # je Bremsvorgang eine Linie, die größten zuerst
            if len(linien) >= hoechstens or bv.bedient(p, a, [ort(i) for i in fest + linien]):
                continue
            betroffen = any(0.0 <= p.abstand(ort(j), a.ziel) <= DAHINTER_M for j in neue_tore)
            auswahl = sorted({i for kv in list(kurven) + (list(behalten) if betroffen else []) for i in innen(kv)
                              if bv.FENSTER_M[0] <= p.abstand(a.ziel, ort(i)) <= bv.FENSTER_M[1]}, key=lambda i: p.abstand(a.ziel, ort(i)))
            wahl = [i for i in wunsch(auswahl, a.ziel) if frei(i)] if auswahl else []
            i = next((i for i in wahl if not verdeckt(i)), wahl[0] if wahl else None)
            if i is not None:
                linien.append(i)
        for kv in list(kurven):                                           # jede übrige Kurve braucht eine, die nichts verdeckt
            if any(bv.in_kurve(i, kv, n) for i in linien + fest):
                continue
            i = next((i for i in wunsch(innen(kv)) if frei(i) and not verdeckt(i)), None) if len(linien) < hoechstens else None
            if i is None:
                kurven.remove(kv)
            else:
                linien.append(i)
        m = bv.maengel(p, liste, [ort(i) for i in fest + linien])
        return linien, {"ohne_linie": [a.als_dict() for a in m["ohne_linie"]], "verdeckt": len(m["verdeckt"])}

    def _bremslinien(self, ai0, ai1, neu_nr, f0, n, kurven):
        from .spiel_welt import BREMSLINIEN_MAX
        behalten, frei = [], []
        for l in ai0["brake_lines"]:
            g = int(l["gate_id"])
            if g in f0 and (self.geaendert(f0[g]) or any(_in(f0[g], a, b) for a, b in kurven["entfernt"])):
                frei.append(int(l["id"]))
                continue
            behalten.append((neu_nr(g), int(l["id"])))
        fest = [g for g, _k in behalten if g < n]
        vorher = len(kurven["neu"])
        neu, stand = self._linien_verteilen(ai1["gates"][:n], kurven["neu"], fest, max(1, BREMSLINIEN_MAX - len(fest)),
                                            [(a, b) for a, b, _s in kurven["paare"] if a < n and b < n])
        kurven["gestrichen"] = vorher - len(kurven["neu"])
        vergeben = {k for _g, k in behalten}
        neue_ids = []
        frei = sorted(frei)
        eintraege = list(behalten)
        alt_ids = {int(l["id"]) for l in ai0["brake_lines"]}
        for i in sorted(neu):
            haupt = sorted(e for e in eintraege if e[0] < n)
            davor = max([k for g, k in haupt if g < i], default=-1)
            danach = min([k for g, k in haupt if g > i], default=max([k for _g, k in haupt] + [0]) + 20)
            k = next((x for x in frei if davor < x < danach), None)
            if k is None:
                k = next((x for x in range((davor + danach) // 2, danach) if x not in vergeben and x > davor), None)
                if k is None:
                    k = next(x for x in range(1, 899) if x not in vergeben)
            else:
                frei.remove(k)
            if k not in alt_ids:
                neue_ids.append(k)
            vergeben.add(k)
            eintraege.append((i, k))
        eintraege.sort(key=lambda e: (e[0] >= n, e[1]))
        ai1["brake_lines"] = [{"id": str(k), "gate_id": str(g)} for g, k in eintraege]
        return {"entfernt": len(ai0["brake_lines"]) - len(behalten), "neu": len(neu), "neue_ids": neue_ids, "neue_tore": sorted(neu),
                "weggefallene_ids": sorted(alt_ids - vergeben), "anzahl": len(eintraege), "maengel": stand}

    def _ausrollplaetze(self, ai0, neu_nr, f0):
        aus = []
        for l in ai0.get("retire_lines", []):
            g = int(l["gate_id"])
            if g in f0 and self.geaendert(f0[g]):
                continue
            aus.append(dict(l, gate_id=str(neu_nr(g))))
        return [dict(l, id=str(i)) for i, l in enumerate(aus)]

    def _ts(self, n1):
        """TS-Volumen der Hauptlinie als Folge gemeinsamer Tore; im geänderten Stück die des Generators."""
        liste = next(v for v in n1["TS"]["volume_lists"] if v["closed"])
        tore0 = [v["gates"][0] for v in liste["volumes"]]
        mitte = lambda t: np.mean([t["point%d" % i] for i in (1, 2, 3, 4)], axis=0)
        f0, _ = self.r0.fortschritt([mitte(t) for t in tore0])
        eintraege = []
        for t, f in zip(tore0, f0):
            nah = any(min((f - x["fa"]) % 1.0, (x["fa"] - f) % 1.0, (f - x["fe"]) % 1.0, (x["fe"] - f) % 1.0) * self.r0.L < 1.0
                      for x in self.stuecke)
            if not self.geaendert(f) and not nah:
                eintraege.append((float(self.neu(f)), t))
        gliste = next(v for v in self.ng["TS"]["volume_lists"] if v["closed"])
        gtore = [v["gates"][0] for v in gliste["volumes"]]
        gm = np.array([mitte(t) for t in gtore])
        sg, neu = self.station(gm), 0
        for x in self.stuecke:
            r = self._rel(x, sg)
            for i in np.flatnonzero((r >= 0) & (r <= x["b"].laenge)):
                m = gm[i].copy()
                f, _d = self.r1.fortschritt([m])
                if any(min((f[0] - e) % 1.0, (e - f[0]) % 1.0) * self.r1.L < ABSTAND_TS_M for e, _t in eintraege):
                    continue
                dy = float(self.auf_boden([m], self.knoten_hoehe)[0][1] - m[1])
                t = {k: [float(p[0]), float(p[1]) + dy, float(p[2])] for k, p in gtore[i].items() if k.startswith("point")}
                eintraege.append((float(f[0]), t))
                neu += 1
        eintraege.sort(key=lambda e: e[0])
        # Beginn wie im Original: das Tor, das vorher das erste war (sonst das kleinste)
        tore = [t for _f, t in eintraege]
        if tore0[0] in tore:
            k = tore.index(tore0[0])
            tore = tore[k:] + tore[:k]
        liste["volumes"] = [{"id": i, "gates": [t, tore[(i + 1) % len(tore)]]} for i, t in enumerate(tore)]
        liste["numVolumes"] = len(tore)
        return {"alt": len(tore0), "neu": neu, "anzahl": len(tore)}

    # -------------------------------------------------------------------------- Zonen, die der Nutzer geändert hat
    def zonen_uebernehmen(self, n1: dict, typen: Tuple[str, ...]) -> Dict[str, int]:
        """Zonen dieser Typen durch die des Generators ersetzen (geänderte DRS- und Straight-Mode-Zonen, Sektoren): Meter ab der
        Ziellinie des Projekts werden Fortschritte auf der Linie des Spiels. Namen und Nummern wie im Spiel fortlaufend."""
        haupt = self.haupt0["name"]
        lg = next(s for s in self.ng["TrackSpace"]["splines"] if s["closed"])

        def f(x):                                                         # Fortschritt im Generator → Fortschritt im Spiel
            x = float(x)
            s = (x % 1.0) * float(lg["laenge_m"])
            return round(float(self.r1.fortschritt([self.linie.punkt([s % self.linie.L], [0.0])[0]])[0][0]), 6)
        namen = {"drs_det": "drs_detection_%d", "drs_act": "drs_activation_%d"}
        neu, zahl = [], {}
        for z in self.ng["TM"]["markup"]:
            if z["Type"] not in typen or z["SplineName"] != lg["name"]:
                continue
            zahl[z["Type"]] = zahl.get(z["Type"], 0) + 1
            e = {str(k): str(v) for k, v in (z.get("Properties") or {}).items()}
            name = z["Name"]
            if z["Type"] in namen:
                e["ID"] = str(zahl[z["Type"]])
                name = namen[z["Type"]] % zahl[z["Type"]]
            neu.append({"Name": name, "Type": z["Type"], "SplineName": haupt, "Start": f(z["Start"]), "End": f(z["End"]), "Properties": e})
        n1["TM"]["markup"] = [z for z in n1["TM"]["markup"] if z["Type"] not in typen or z["SplineName"] != haupt] + neu
        return zahl


def trainingsprogramm(archiv, code: str, vb: "Verbinder") -> Optional[dict]:
    """Scheitelpunkte des Trainingsprogramms (Fortschritte) auf die neue Runde abbilden; None ohne Trainingsprogramm."""
    from ego import bxml
    from .spiel_reste import TA_KENNUNG
    r = archiv.find(TA_KENNUNG % code)
    if r is None:
        return None
    doc = bxml.read_resource(r)
    n = 0
    for e in doc.root.iter("Position"):
        if "progressDelta" in e.attrib:
            e.set("progressDelta", "%.6f" % float(vb.neu(float(e.get("progressDelta")))))
            n += 1
    if n:
        bxml.write_resource(r, doc)
    return {"scheitel": n}
