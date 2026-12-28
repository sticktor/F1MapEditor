"""Original behalten (24.12.2026, docs/original_1zu1.md): Grundpaket und importierte Strecke sind dieselbe Spielstrecke.

Ein Grundpaket enthält die vollständige Strecke des Spiels. Wird genau diese Strecke importiert, muss der Bau sie nicht
nachbilden: Alles, was im Projekt unverändert ist, bleibt das Original (Gelände, Fahrphysik, Objekte, Licht, Logik, KI).
Dafür merkt sich der Import seinen eigenen Stand in der Definition (``editor_import.original``, gepackt), und
``vergleichen`` sagt später, was sich gegenüber diesem Stand geändert hat:

* ``verlauf``: Bereiche, in denen Mittellinie, Höhe, Breite oder Querneigung abweichen,
* ``links``/``rechts``: Bereiche, in denen nur der Seitenraum abweicht (Randstein, Auslauf, Barriere),
* ``angaben``: geänderte Gruppen der Rennlogik (``start_ziel``, ``boxengasse``, ``drs`` …),
* ``gegenrichtung``: Die Strecke wird andersherum befahren. Verglichen wird dann mit dem umgekehrten Original (``umkehren``), die
  übrigen Änderungen stehen also in der neuen Richtung,
* ``box_neu``, ``start_verlegt``, ``start_neu``: was mit Boxengasse, Ziellinie und Startaufstellung geschieht (``original_umbau``).

Stationen sind Meter ab der Ziellinie, ``von``/``bis`` in der neuen und ``alt_von``/``alt_bis`` in der originalen Strecke.
Koordinaten: Der Import legt die Mitte der Strecke in den Ursprung und dreht für das eigene Grundpaket nicht; Spielwelt =
Projekt + ``versatz(d)``.
"""
from __future__ import annotations

import base64
import json
import zlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

SCHEMA = 1
#: Angaben der Definition ohne Einfluss auf das Spiel
BEIWERK = ("name", "beschreibung", "editor_import")
#: Gruppen, die Fahrbahn und Seitenraum formen; ihre Wirkung zeigt der Vergleich der Querschnitte
FORM = ("mittellinie", "fahrbahn", "randstein", "gruenstreifen", "wulst", "seitenraum", "kiesbett", "barriere", "bruecke",
        "kunstrasen", "geometrie", "kurven", "oberflaechen_codes", "ausgabe")
#: Rechenvorgaben des Generators: wirken nur dort, wo ohnehin neu gebaut wird, und zählen deshalb nicht als Änderung
RECHENVORGABEN = ("ideallinie", "fahrzeug", "logik", "bremsmarker")
#: Das 26er-Raster setzt der Bau in seine Eingabekopie; am Original bleibt die Startaufstellung (``original_bau`` sagt es dem Nutzer)
RASTER_ANGABEN = ("startaufstellung.anzahl", "boxengasse.boxen")
#: Ab hier gilt eine Stelle als geändert (m, Grad); darunter liegen nur Rundung und Glättung
TOLERANZ_LAGE_M, TOLERANZ_HOEHE_M, TOLERANZ_BREITE_M, TOLERANZ_NEIGUNG_GRAD = 0.10, 0.05, 0.05, 0.15
#: Unveränderte Stücke zwischen zwei Änderungen, die kürzer sind, gehören zur Änderung
LUECKE_M = 40.0
#: Meterangaben ab der Ziellinie (Zonen, Sektoren, Lage der Boxengasse) gelten bis zu diesem Unterschied (m) als unverändert: Der Editor
#: rechnet sie beim Verlegen der Ziellinie und beim Umkehren um und rundet dabei
TOLERANZ_ANGABE_M = 1.0
#: Boxengasse und Startaufstellung: so weit davor und dahinter (m) gehört die Strecke dazu
BOX_RAND_M = 30.0
#: Startaufstellung: so weit (m) hinter der Startlinie stehen Autos, so weit davor beginnt sie
START_HINTER_M, START_VOR_M = 220.0, 15.0


class OriginalFehler(ValueError):
    pass


# ---------------------------------------------------------------------------------------------- Stand beim Import
def _stand(d: dict) -> dict:
    return {k: v for k, v in d.items() if k not in BEIWERK}


def merken(d: dict) -> dict:
    """Stand der frisch importierten Definition in ihr selbst ablegen (Zeichenkette, damit Kopien im Editor nichts kosten)."""
    roh = json.dumps(_stand(d), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    d["editor_import"]["original"] = {"schema": SCHEMA, "stand": base64.b64encode(zlib.compress(roh, 9)).decode("ascii")}
    return d


def stand(d: dict) -> Optional[dict]:
    """Definition, wie sie der Import geliefert hat, oder None (andere Quelle, älterer Import)."""
    e = ((d.get("editor_import") or {}).get("original") or {})
    if e.get("schema") != SCHEMA or not e.get("stand"):
        return None
    try:
        return json.loads(zlib.decompress(base64.b64decode(e["stand"])).decode("utf-8"))
    except (ValueError, zlib.error):
        return None


def moeglich(d: dict, strecke: Optional[str]) -> Tuple[bool, str]:
    """(geht, Grund): Kann der Bau auf dem Grundpaket ``strecke`` das Original behalten?"""
    meta = d.get("editor_import") or {}
    grund = ""                                               # Zuweisungen an ``grund`` findet die Übersetzungspflege des Editors
    if meta.get("art") != "spielstrecke" or not meta.get("code"):
        grund = "The track was not loaded from the game."
    elif not strecke or meta["code"] != strecke:
        grund = "The base package is another track than the imported one."
    elif stand(d) is None:
        grund = "The track was imported as a copy. Import it again to keep the original."
    elif abs(float(meta.get("massstab", 1.0)) - 1.0) > 1e-9 or abs(float(meta.get("drehung_grad", 0.0))) > 1e-9:
        grund = "The imported track was rotated or scaled. Import it again for its own base package."
    return not grund, grund


def versatz(d: dict) -> Tuple[float, float, float]:
    """Verschiebung Projekt → Spielwelt, mit der die Strecke genau am Ort des Originals liegt."""
    x, _y, z = d["editor_import"]["verschiebung_m"]
    return (float(x), 0.0, float(z))


# ---------------------------------------------------------------------------------------------- Vergleich
@dataclass
class Vergleich:
    verlauf: List[dict] = field(default_factory=list)
    links: List[dict] = field(default_factory=list)
    rechts: List[dict] = field(default_factory=list)
    angaben: List[str] = field(default_factory=list)
    laenge_m: float = 0.0
    laenge_alt_m: float = 0.0
    #: Definition für den Generator: Unverändertes an seinem Ort (``mitfuehren``)
    definition: Optional[dict] = None
    #: je Seite: Stationen (gleichmäßig über die Runde), an denen der Nutzer Auslauf oder Barriere geändert hat
    rand: Dict[str, np.ndarray] = field(default_factory=dict)
    #: Die Strecke wird andersherum befahren (Editor: „Reverse driving direction“, 25.12.2026)
    gegenrichtung: bool = False
    #: Stand, gegen den verglichen wurde: der Import oder (Gegenrichtung) der umgekehrte Import
    stand: Optional[dict] = None
    #: Boxengasse nach dem Projekt neu bauen; sonst bleibt die des Originals an ihrem Ort
    box_neu: bool = False
    #: Ziellinie verlegt (um ``ziel_m`` Meter in Fahrtrichtung)
    start_verlegt: bool = False
    ziel_m: float = 0.0
    #: Startplätze folgen der neuen Strecke (Verlauf dort geändert) bzw. der geänderten Startaufstellung
    start_neu: bool = False

    def rand_geaendert(self, seite: str, s) -> np.ndarray:
        """Hat der Nutzer an den Stationen ``s`` (m) Auslauf oder Barriere dieser Seite geändert?"""
        m = self.rand.get(seite)
        if m is None or not len(m):
            return np.zeros(len(np.atleast_1d(s)), bool)
        return np.asarray(m)[np.round(np.mod(np.atleast_1d(s), self.laenge_m) / self.laenge_m * len(m)).astype(int) % len(m)]

    @property
    def geometrie(self) -> bool:
        return bool(self.verlauf or self.links or self.rechts)

    @property
    def unveraendert(self) -> bool:
        return not self.geometrie and not self.angaben and not self.gegenrichtung

    def als_dict(self) -> dict:
        return {"unveraendert": self.unveraendert, "verlauf": self.verlauf, "links": self.links, "rechts": self.rechts,
                "angaben": self.angaben, "laenge_m": round(self.laenge_m, 1), "laenge_alt_m": round(self.laenge_alt_m, 1),
                "gegenrichtung": self.gegenrichtung, "box_neu": self.box_neu, "start_verlegt": self.start_verlegt,
                "ziel_m": round(self.ziel_m, 1), "start_neu": self.start_neu}


def _querschnitte(d: dict):
    from . import definition as dfn, mittellinie, querprofil
    defn = dfn.aus_dict(d)
    ml = mittellinie.Mittellinie(defn)
    pk = defn.param["kurven"]
    kurven = mittellinie.kurven_finden(ml, pk["kruemmung_schwelle"], pk["mindestwinkel_grad"], pk["zusammenfassen_m"])
    return defn, ml, querprofil.querprofil_berechnen(ml, defn.param, kurven)


def zuordnen(p, t, q, tq, laenge_q, ds_q, block: int = 512) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Je Punkt ``p`` (x, y, z) mit Richtung ``t`` die Station der Linie ``q`` (gleiche Richtung, höchstens 4 m Höhenabstand,
    sonst träfe eine Brücke die Strecke darunter): (Station, seitlicher Abstand, Höhenabstand); ohne Treffer unendlich."""
    n = len(p)
    s, quer, dy = np.zeros(n), np.full(n, np.inf), np.full(n, np.inf)
    for a in range(0, n, block):
        P, T = p[a:a + block], t[a:a + block]
        d2 = (P[:, None, 0] - q[None, :, 0]) ** 2 + (P[:, None, 2] - q[None, :, 2]) ** 2
        falsch = (T @ tq.T < 0.8) | (np.abs(P[:, None, 1] - q[None, :, 1]) > 4.0)
        d2 = np.where(falsch, np.inf, d2)
        j = np.argmin(d2, axis=1)
        ok = np.isfinite(d2[np.arange(len(P)), j])
        dx, dz = P[:, 0] - q[j, 0], P[:, 2] - q[j, 2]
        laengs = np.clip(dx * tq[j, 0] + dz * tq[j, 1], -2.0 * ds_q, 2.0 * ds_q)
        s[a:a + block] = np.mod(j * ds_q + laengs, laenge_q)
        k = (j + np.where(laengs >= 0, 1, -1)) % len(q)
        w = np.abs(laengs) / ds_q
        w = np.clip(w, 0.0, 1.0)
        fx, fy, fz = (q[j, c] * (1 - w) + q[k, c] * w for c in range(3))
        quer[a:a + block] = np.where(ok, np.hypot(P[:, 0] - fx, P[:, 2] - fz), np.inf)
        dy[a:a + block] = np.where(ok, P[:, 1] - fy, np.inf)
    return s, quer, dy


def _andersherum(ml, ml0) -> bool:
    """Liegt die Strecke noch auf dem Original, läuft aber in Gegenrichtung?"""
    _s, quer, _dy = zuordnen(ml.ref.pos, -ml.ref.t, ml0.ref.pos, ml0.ref.t, ml0.laenge, ml0.ds)
    return bool(np.mean(quer <= 1.0) > 0.5)


def _bereiche(maske: np.ndarray, s: np.ndarray, ds: float, laenge: float, luecke_m: float = LUECKE_M) -> List[Tuple[float, float]]:
    """Zusammenhängende Stationen als (von, bis) in Metern; kurze Lücken geschlossen, über die Ziellinie hinweg bis < von."""
    n = len(maske)
    if not maske.any():
        return []
    if maske.all():
        return [(0.0, laenge)]
    m = np.asarray(maske, bool).copy()
    weit = max(1, int(round(luecke_m / ds)))
    start = int(np.flatnonzero(m)[0])
    m = np.roll(m, -start)                                   # beginnt in einer Änderung
    idx = np.flatnonzero(m)
    for a, b in zip(idx[:-1], idx[1:]):
        if 1 < b - a <= weit:
            m[a:b] = True
    if n - idx[-1] <= weit:
        m[idx[-1]:] = True
    kanten = np.diff(np.r_[False, m, False].astype(int))
    anf, end = np.flatnonzero(kanten == 1), np.flatnonzero(kanten == -1) - 1
    if len(anf) > 1 and m[0] and m[-1]:                      # letzter Lauf gehört vor den ersten
        anf, end = np.r_[anf[-1], anf[1:-1]], np.r_[end[0] + n, end[1:-1]]
    aus = [(float(((a + start) % n) * ds), float(((b + start) % n) * ds)) for a, b in zip(anf, end)]
    return sorted(aus)


def _seite_anders(a: dict, i: np.ndarray, b: dict, j: np.ndarray) -> np.ndarray:
    """Weicht der Seitenraum an den Stationen ``i`` von den Stationen ``j`` des Originals ab?"""
    tol = TOLERANZ_BREITE_M
    ea, eb = a["e"][i], b["e"][j]
    anders = np.any(np.abs(ea - eb) > 2 * tol, axis=1)
    breit = (np.diff(ea, axis=1) > 2 * tol) | (np.diff(eb, axis=1) > 2 * tol)
    anders |= np.any((a["band"][i] != b["band"][j]) & breit, axis=1)
    for name in ("barriere", "barriere_art", "vorbarriere_art", "rs_klasse"):
        if name in a:
            anders |= np.asarray(a[name])[i] != np.asarray(b[name])[j]
    for name in ("barriere_hoehe", "vorbarriere_abstand"):
        if name in a:
            anders |= np.abs(np.asarray(a[name], float)[i] - np.asarray(b[name], float)[j]) > tol
    anders |= np.any(np.abs(a["teile"][i] - b["teile"][j]) > 0.02, axis=1)
    for name in ("hoehe", "breite", "abstand"):
        wa, wb = a["wulst"][name][i], b["wulst"][name][j]
        anders |= (np.abs(wa - wb) > 0.02) & ((a["wulst"]["hoehe"][i] > 0) | (b["wulst"]["hoehe"][j] > 0))
    return anders


def _pfade(neu, alt, pfad="") -> List[str]:
    """Geänderte Angaben als Pfade (``boxengasse.tempolimit_kmh``); Listen zählen als ein Wert."""
    if isinstance(neu, dict) and isinstance(alt, dict):
        return [x for k in sorted(set(neu) | set(alt)) for x in _pfade(neu.get(k), alt.get(k), pfad + "." + k if pfad else k)]
    return [] if neu == alt or pfad in RASTER_ANGABEN else [pfad]


def _nahe(a, b, toleranz: float = TOLERANZ_ANGABE_M) -> bool:
    """Gleiche Angabe bis auf Rundung der Meterwerte?"""
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a) == set(b) and all(_nahe(a[k], b[k], toleranz) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_nahe(x, y, toleranz) for x, y in zip(a, b))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return abs(a - b) <= toleranz
    return a == b


def _boxen_unveraendert(neu: dict, alt: dict, ziel_m: float) -> bool:
    """Liegt die Boxengasse noch, wo sie im Original liegt? Sie ist ab der Ziellinie angegeben: Verlegt jemand nur die Linie, bleibt sie
    stehen, ob ihre Meter mitgerechnet wurden oder nicht. Das Tempolimit steht in den Renndaten und zählt hier nicht."""
    ohne = lambda b: {k: w for k, w in b.items() if k not in ("einfahrt_vor_start_m", "ausfahrt_nach_start_m", "tempolimit_kmh", "boxen",    # noqa: E731
                                                              "tempolimit_sprint_kmh")}
    if not _nahe(ohne(neu), ohne(alt), 0.05):
        return False
    e, a = (float(neu.get(k) or 0.0) - float(alt.get(k) or 0.0) for k in ("einfahrt_vor_start_m", "ausfahrt_nach_start_m"))
    return any(abs(e - m) <= 2.0 and abs(a + m) <= 2.0 for m in (0.0, ziel_m))


def _karte(s_alt, s_neu, laenge_alt: float, laenge_neu: float):
    """Abbildung alte → neue Station aus zugeordneten Paaren; dazwischen (geänderte Stücke) linear."""
    o = np.argsort(s_alt)
    a, b = np.asarray(s_alt, float)[o], np.asarray(s_neu, float)[o]
    b = np.unwrap(b, period=laenge_neu)
    behalten = np.r_[True, np.diff(b) > -1e-6]
    a, b = a[behalten], b[behalten]
    a = np.r_[a, a[0] + laenge_alt]
    b = np.r_[b, b[0] + laenge_neu]

    def f(s):
        x = a[0] + np.mod(np.asarray(s, float) - a[0], laenge_alt)
        return np.mod(np.interp(x, a, b), laenge_neu)
    return f


def mitfuehren(d: dict, alt: dict, f_eingabe, f_ziel) -> dict:
    """Kopie von ``d``, in der jede unveränderte Angabe an ihrem Ort bleibt, auch wenn eine Änderung davor die Runde verlängert:
    Bereiche in Metern der Eingabelinie (``f_eingabe``) und Meter ab der Ziellinie (``f_ziel``), alte → neue Station."""
    import copy
    aus = copy.deepcopy(d)
    schluessel = lambda e: json.dumps({k: v for k, v in e.items() if k != "quelle"}, sort_keys=True)

    def liste(gruppe, name, felder, f):
        neu, vorher = (aus.get(gruppe) or {}).get(name), (alt.get(gruppe) or {}).get(name)
        if not isinstance(neu, list) or not isinstance(vorher, list):
            return
        bekannt = {schluessel(e) for e in vorher if isinstance(e, dict)}
        for e in neu:
            if isinstance(e, dict) and schluessel(e) in bekannt:
                for k in felder:
                    if e.get(k) is not None:
                        ganz = float(e[k]) > 0 and k in ("bis_s", "bis_m", "ende_m") and abs(float(f(float(e[k])))) < 1e-6
                        e[k] = round(float(f(float(e[k]) - (1e-6 if ganz else 0.0))), 3)
    liste("seitenraum", "abschnitte", ("von_s", "bis_s"), f_eingabe)
    liste("fahrbahn", "abschnitte", ("von_s", "bis_s"), f_eingabe)
    liste("drs", "zonen", ("erkennung_m", "aktivierung_m", "ende_m"), f_ziel)
    liste("x_mode", "zonen", ("von_m", "bis_m"), f_ziel)
    liste("kurven", "einzeln", ("von_m", "bis_m"), f_ziel)
    g, g0 = (aus.get("sektoren") or {}).get("grenzen_m"), (alt.get("sektoren") or {}).get("grenzen_m")
    if g and g == g0:
        aus["sektoren"]["grenzen_m"] = sorted(round(float(f_ziel(float(x))), 1) for x in g)
    rot, rot0 = (aus.get("fahrbahn") or {}).get("asphalt_rot"), (alt.get("fahrbahn") or {}).get("asphalt_rot")
    if rot and rot == rot0:
        aus["fahrbahn"]["asphalt_rot"] = [round(float(f_eingabe(x)), 3) for x in rot]
    sz, sz0 = aus.get("start_ziel") or {}, alt.get("start_ziel") or {}
    if sz.get("s") is not None and sz.get("s") == sz0.get("s") and sz.get("punkt") is None:
        sz["s"] = round(float(f_eingabe(float(sz["s"]))), 3)
    return aus


#: Felder eines Seitenraum-Abschnitts, die Auslauf und Barriere bestimmen
RAND_FELDER = ("auslauf", "gruenstreifen_breite", "barriere", "barriere_abstand", "barriere_art", "barriere_hoehe", "vorbarriere_art",
               "vorbarriere_abstand", "vorbarriere_luecke", "tecpro_abstand", "rand_neigung")


def _angefasst(p_neu: dict, p_alt: dict, s_eingabe, laenge: float, seite: str, felder=None) -> np.ndarray:
    """Stationen, an denen der Nutzer etwas am Seitenraum geändert hat: Bereiche neuer, geänderter und entfernter Abschnitte
    (± 10 m); eine geänderte allgemeine Angabe gilt für die ganze Runde. Rechnerische Verschiebungen (freier Platz neben einer
    geänderten Stelle, Glättung) sind keine Änderung. ``p_alt``: Original, seine Abschnitte schon mitgeführt (``mitfuehren``).
    ``felder``: nur Abschnitte, in denen sich eines dieser Felder unterscheidet."""
    ohne = lambda p: {k: ({q: w for q, w in p[k].items() if q not in ("abschnitte", "farbe", "asphalt_rot")}
                          if isinstance(p.get(k), dict) else p.get(k)) for k in FORM if k not in ("mittellinie", "ausgabe")}
    if ohne(p_neu) != ohne(p_alt):
        return np.ones(len(s_eingabe), bool)
    schluessel = lambda x: json.dumps({k: (round(v, 1) if isinstance(v, float) else v) for k, v in x.items() if k != "quelle"},
                                      sort_keys=True)
    neu, alt = ([x for x in p["seitenraum"]["abschnitte"] if x.get("seite", "beide") in (seite, "beide")] for p in (p_neu, p_alt))
    if felder is not None:
        neu, alt = ([{k: v for k, v in x.items() if k in ("von_s", "bis_s", "seite") + tuple(felder)} for x in liste
                     if any(k in x for k in felder)] for liste in (neu, alt))
    kn, ka = {schluessel(x) for x in neu}, {schluessel(x) for x in alt}
    maske = np.zeros(len(s_eingabe), bool)
    for x in [x for x in neu if schluessel(x) not in ka] + [x for x in alt if schluessel(x) not in kn]:
        breite = (float(x["bis_s"]) - float(x["von_s"])) % laenge or laenge
        maske |= np.mod(s_eingabe - float(x["von_s"]) + 10.0, laenge) <= breite + 20.0
    return maske


def vergleichen(d: dict, alt: Optional[dict] = None) -> Vergleich:
    """Was unterscheidet ``d`` vom Stand des Imports? (rechnet beide Querschnitte, etwa 2 s, nur bei Änderungen)"""
    from . import definition as dfn, mittellinie
    alt = stand(d) if alt is None else alt
    if alt is None:
        raise OriginalFehler("The definition holds no original to compare with.")
    neu = _stand(d)
    if neu == alt:
        return Vergleich(definition=d, stand=alt)
    p_neu, p_alt = dfn.zusammenfuehren(dfn.STANDARD, neu), dfn.zusammenfuehren(dfn.STANDARD, alt)
    erg = Vergleich(definition=d, stand=alt)
    if all(p_neu.get(k) == p_alt.get(k) for k in FORM + ("start_ziel", "boxengasse")):
        erg.angaben = [x for k in sorted(set(p_neu) | set(p_alt)) if k not in FORM + BEIWERK + RECHENVORGABEN
                       for x in _pfade(p_neu.get(k), p_alt.get(k), k)]
        erg.start_neu = any(x.startswith("startaufstellung.") for x in erg.angaben)
        return erg
    alt_d = {**alt, "name": "x"}
    ml, ml0 = mittellinie.Mittellinie(dfn.aus_dict(d)), mittellinie.Mittellinie(dfn.aus_dict(alt_d))
    alt_ort = alt                                            # Original, seine Angaben am selben Ort der neuen Strecke
    if neu.get("mittellinie") != alt.get("mittellinie") or neu.get("start_ziel") != alt.get("start_ziel"):
        # Zuordnung alte → neue Station; Unverändertes bleibt an seinem Ort (Abschnitte stehen in Metern der Eingabelinie)
        s0, quer, dy = zuordnen(ml.ref.pos, ml.ref.t, ml0.ref.pos, ml0.ref.t, ml0.laenge, ml0.ds)
        gut = (quer <= TOLERANZ_LAGE_M) & (np.abs(dy) <= 1.0)
        if np.mean(gut) < 0.5 and _andersherum(ml, ml0):
            from .umkehren import definition_umkehren
            erg = vergleichen(d, definition_umkehren(alt, ml0.laenge))
            erg.gegenrichtung = True
            erg.laenge_m, erg.laenge_alt_m = erg.laenge_m or float(ml.laenge), erg.laenge_alt_m or float(ml0.laenge)
            return erg
        if np.count_nonzero(gut) >= 16:
            ein0, ein1 = np.mod(s0[gut] + ml0.s_start, ml0.laenge), np.mod(ml.s[gut] + ml.s_start, ml.laenge)
            f_ein = _karte(ein0, ein1, ml0.laenge, ml.laenge)
            sz = neu.get("start_ziel") or {}
            s_start1 = float(f_ein(ml0.s_start)) if sz == (alt.get("start_ziel") or {}) else ml.s_start
            f_ziel = lambda s: np.mod(f_ein(np.mod(np.asarray(s, float) + ml0.s_start, ml0.laenge)) - s_start1, ml.laenge)
            d, alt_ort = mitfuehren(d, alt, f_ein, f_ziel), mitfuehren(alt, alt, f_ein, f_ziel)
            erg.definition = d
    p_neu, p_ort = dfn.zusammenfuehren(dfn.STANDARD, _stand(d)), dfn.zusammenfuehren(dfn.STANDARD, alt_ort)
    _dn, ml, q = _querschnitte(d)
    _da, ml0, q0 = _querschnitte(alt_d)
    st, st0 = ml.ref, ml0.ref
    erg.laenge_m, erg.laenge_alt_m = float(ml.laenge), float(ml0.laenge)
    s0, quer, dy = zuordnen(st.pos, st.t, st0.pos, st0.t, ml0.laenge, ml0.ds)
    j = np.round(s0 / ml0.ds).astype(int) % len(ml0.s)
    verlauf = (quer > TOLERANZ_LAGE_M) | (np.abs(dy) > TOLERANZ_HOEHE_M)
    # Breite und Querneigung gegen die drei nächsten Stationen: Die Stationen beider Linien liegen bis 0,5 m versetzt, an einer
    # Breitenspitze (Baku) reicht das schon für 0,1 m
    def ausserhalb(neu_w, alt_w, toleranz):
        drei = np.stack([alt_w[(j + k) % len(alt_w)] for k in (-1, 0, 1)])
        return (neu_w < drei.min(0) - toleranz) | (neu_w > drei.max(0) + toleranz)
    verlauf |= ausserhalb(ml.wl, ml0.wl, TOLERANZ_BREITE_M) | ausserhalb(ml.wr, ml0.wr, TOLERANZ_BREITE_M)
    verlauf |= ausserhalb(np.degrees(ml.bank), np.degrees(ml0.bank), TOLERANZ_NEIGUNG_GRAD)
    n = len(ml.s)

    def alt_station(s):                                      # Station des Originals an einer unveränderten Grenze
        return float(s0[int(round(s / ml.ds)) % n])

    def eintrag(a, b):
        return {"von": round(a, 1), "bis": round(b, 1), "alt_von": round(alt_station(a), 1), "alt_bis": round(alt_station(b), 1)}
    for von, bis in _bereiche(verlauf, ml.s, ml.ds, ml.laenge):
        erg.verlauf.append(eintrag((von - 2.0 * ml.ds) % ml.laenge, (bis + 2.0 * ml.ds) % ml.laenge))
    in_verlauf = np.zeros(n, bool)
    for b in erg.verlauf:
        in_verlauf |= ((ml.s >= b["von"]) & (ml.s <= b["bis"]) if b["von"] <= b["bis"]
                       else (ml.s >= b["von"]) | (ml.s <= b["bis"]))
    for name in ("links", "rechts"):
        # Die Stationen beider Linien liegen bis 0,5 m versetzt: Es genügt, wenn eine der drei nächsten passt (Rampen, Kanten)
        s_ein = np.mod(ml.s + ml.s_start, ml.laenge)
        erg.rand[name] = _angefasst(p_neu, p_ort, s_ein, ml.laenge, name, RAND_FELDER)
        anders = ~in_verlauf & _angefasst(p_neu, p_ort, s_ein, ml.laenge, name)
        for k in (0, -1, 1, -2, 2):
            if anders.any():
                anders &= _seite_anders(q.seiten[name], np.arange(n), q0.seiten[name], (j + k) % len(ml0.s))
        # einzelne Meter an Abschnittsgrenzen sind Rundung; ein echtes Stück ist mindestens 4 m lang
        setattr(erg, name, [eintrag(a, b) for a, b in _bereiche(anders, ml.s, ml.ds, ml.laenge, 5.0)
                            if (b - a) % ml.laenge >= 3.0])
    erg.angaben = [x for k in sorted(set(p_neu) | set(p_alt)) if k not in FORM + BEIWERK + RECHENVORGABEN + ("start_ziel",)
                   for x in _pfade(p_neu.get(k), p_alt.get(k), k)]
    if (p_neu.get("randstein") or {}).get("farbe") != (p_alt.get("randstein") or {}).get("farbe"):
        erg.angaben.append("randstein.farbe")
    for k in ("drs", "x_mode", "sektoren"):                  # nur mitgeführt oder umgerechnet, nicht geändert
        if _nahe(p_neu.get(k) or {}, p_ort.get(k) or {}):
            erg.angaben = [x for x in erg.angaben if not x.startswith(k + ".")]
    # Ziellinie: Weg vom alten Ort in Fahrtrichtung; liegt sie in einem geänderten Stück, zählt die nächste unveränderte Station
    gut = np.flatnonzero((quer <= 2.0) & np.isfinite(dy))
    if len(gut):
        k = int(gut[np.argmin(np.minimum(ml.s[gut], ml.laenge - ml.s[gut]))])
        vor = float(ml.s[k]) if ml.s[k] <= ml.laenge / 2 else float(ml.s[k]) - ml.laenge
        erg.ziel_m = float(np.mod(s0[k] - vor + ml0.laenge / 2, ml0.laenge) - ml0.laenge / 2)
    if float(np.hypot(*(st.pos[0] - st0.pos[0])[[0, 2]])) > 0.5 and abs(erg.ziel_m) > 0.5:
        erg.angaben.append("start_ziel")
        erg.start_verlegt = True
    else:
        erg.ziel_m = 0.0
    # Boxengasse: bleibt, solange sie am alten Ort liegt und die Strecke daneben unverändert ist
    box, box0 = p_neu["boxengasse"], p_alt["boxengasse"]
    trifft = lambda a, e, liste: any(_ueberlappt(x["von"], x["bis"], a % ml.laenge, e % ml.laenge, ml.laenge) for x in liste)    # noqa: E731
    if box0.get("aktiv"):
        m = erg.ziel_m
        lage = (-float(box0["einfahrt_vor_start_m"]) - m, float(box0["ausfahrt_nach_start_m"]) - m)           # Original ab der neuen Linie
        daneben = erg.verlauf + (erg.links if box0["seite"] == "links" else erg.rechts)
        if not _boxen_unveraendert(box, box0, m) or trifft(lage[0] - BOX_RAND_M, lage[1] + BOX_RAND_M, daneben):
            erg.box_neu = bool(box.get("aktiv"))
        if not erg.box_neu:
            erg.angaben = [x for x in erg.angaben if not x.startswith("boxengasse.") or x.startswith("boxengasse.tempolimit")]
    if erg.box_neu:                                          # ganze neue Boxengasse samt Garagen auf ihrer Seite neu bauen
        a, e = -float(box["einfahrt_vor_start_m"]) - BOX_RAND_M, float(box["ausfahrt_nach_start_m"]) + BOX_RAND_M
        # die Asphaltfläche der Gasse läuft hinter der Ausfahrt (und vor der Einfahrt) noch weiter aus; endete der Umbau vorher, träfe die KI dort auf die
        # stehen gebliebene Mauer (Bahrain, Melbourne, Imola, 28.12.2026)
        gasse = q.seiten[box["seite"]]
        flaeche = (gasse["band"][:, 1] == dfn.OBERFLAECHE["boxengasse"]) & (gasse["e"][:, 2] - gasse["e"][:, 1] > 0.1)
        maske = ((np.mod(ml.s - a, ml.laenge) <= e - a) | flaeche) & ~in_verlauf
        for b in getattr(erg, box["seite"]):
            maske |= (np.mod(ml.s - b["von"], ml.laenge) <= np.mod(b["bis"] - b["von"], ml.laenge)) & ~in_verlauf
        setattr(erg, box["seite"], [eintrag(x, y) for x, y in _bereiche(maske, ml.s, ml.ds, ml.laenge, 5.0) if (y - x) % ml.laenge >= 3.0])
    if any(x.startswith("startaufstellung.") for x in erg.angaben) or trifft(-START_HINTER_M, START_VOR_M, erg.verlauf):
        erg.start_neu = True
    return erg


def seite_vergleichen(neu: dict, alt: dict, seite: str, ausser: List[dict]) -> List[dict]:
    """Bereiche, in denen sich der Seitenraum zweier Definitionen derselben Strecke unterscheidet, ohne die Stücke ``ausser``."""
    (_a, ml, q), (_b, ml0, q0) = _querschnitte(neu), _querschnitte(alt)
    st, st0, n = ml.ref, ml0.ref, len(ml.s)
    s0, _quer, _dy = zuordnen(st.pos, st.t, st0.pos, st0.t, ml0.laenge, ml0.ds)
    j = np.round(s0 / ml0.ds).astype(int) % len(ml0.s)
    anders = np.ones(n, bool)
    for b in ausser:
        anders &= ~(np.mod(ml.s - b["von"], ml.laenge) <= np.mod(b["bis"] - b["von"], ml.laenge))
    for k in (0, -1, 1, -2, 2):
        if anders.any():
            anders &= _seite_anders(q.seiten[seite], np.arange(n), q0.seiten[seite], (j + k) % len(ml0.s))
    station = lambda s: round(float(s0[int(round(s / ml.ds)) % n]), 1)                               # noqa: E731
    return [{"von": round(a, 1), "bis": round(b, 1), "alt_von": station(a), "alt_bis": station(b)}
            for a, b in _bereiche(anders, ml.s, ml.ds, ml.laenge) if (b - a) % ml.laenge >= 3.0]


def _ueberlappt(von: float, bis: float, a: float, e: float, L: float) -> bool:
    """Berühren sich die Bereiche von→bis und a→e (Meter, über die Ziellinie hinweg)?"""
    return (a - von) % L <= (bis - von) % L or (von - a) % L <= (e - a) % L
