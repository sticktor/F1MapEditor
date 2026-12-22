"""Assistenten für Ausstattung (B) und Kulisse (C), Plan ``docs/mapeditor/assistenten_plan.md`` (20.12.2026).

Ein Assistent rechnet aus der Strecke einen **Vorschlag**: eine Liste von Einträgen, die der Editor mit Häkchen zeigt
und beim Übernehmen als ganz normale Projektdaten schreibt (Seitenraum-Abschnitte, Boxengasse, DRS-Zonen,
Umgebungsobjekte, Höhenkarte). Hier wird nur gerechnet, nichts geschrieben.

Gemeinsame Grundlage ist ``Lage``: Mittellinie, Kurven und Querprofil (schnell, < 1 s) und die Fahrlinie. Die Fahrlinie
kostet 4–50 s; der Editor reicht deshalb seine Auswertung (``adapter.analysis_summary``: ``linie``, ``kurven``) mit,
nur ohne sie rechnet ``Lage`` sie selbst (Werkzeugkasten-Tests, Kommandozeile).

Ergebnis von ``rechnen`` (JSON-fähig)::

    {"assistent": "auslauf", "eintraege": [{"key", "aktiv", "status", "werte": {…}, "daten": {…}}, …],
     "vorschau": {"baender": […], "linien": […], "marken": […], "objekte": […], "zellen": {…}},
     "kennwerte": {…}, "warnungen": [Text, …]}

``werte`` sind Zahlen und Codes für die Anzeige (der Editor formatiert und übersetzt), ``daten`` das, was beim
Übernehmen geschrieben wird. Stationen: Generator-Stationen ``s`` zählen ab der Ziellinie; Seitenraum-Abschnitte
(``von_s``/``bis_s``) zählen ab dem Eingabeursprung (``eingabe_s``), DRS-Zonen in Metern ab Ziel.
"""

from __future__ import annotations

import numpy as np

from . import definition, mittellinie, querprofil

#: Kennungen der Assistenten (B: Strecke ausstatten, C: Kulisse)
ASSISTENTEN = ("auslauf", "randstein", "boxengasse", "drs", "gelaende", "tribuenen", "kulisse", "wald")
#: Herkunft geschriebener Einträge
QUELLE = "assistent:%s"
#: Herkunft der Seitenraum-Abschnitte eines Spielstrecken-Imports (``spielimport.seitenraum``), solange unverändert
QUELLE_IMPORT = "import"


def quelle(aid: str) -> str:
    return QUELLE % aid


def _periodisch_interp(sq, s, werte, L):
    s = np.asarray(s, float)
    werte = np.asarray(werte, float)
    sq = np.mod(np.asarray(sq, float), L)
    s_ext = np.concatenate([s[-1:] - L, s, s[:1] + L])
    w_ext = np.concatenate([werte[-1:], werte, werte[:1]])
    return np.interp(sq, s_ext, w_ext)


class Lage:
    """Strecke für die Assistenten: Mittellinie, Kurven, Querprofil und Fahrlinie (Tempo, Querlage)."""

    def __init__(self, raw: dict, analyse: dict | None = None, basis: str = "."):
        self.raw, self.basis = raw, basis
        self.defn = definition.aus_dict(raw, basisordner=basis)
        self.param = self.defn.param
        self.ml = mittellinie.Mittellinie(self.defn)
        pk = self.param["kurven"]
        self.kurven_ml = mittellinie.kurven_finden(self.ml, pk["kruemmung_schwelle"], pk["mindestwinkel_grad"],
                                                   pk["zusammenfassen_m"])
        self.qp = querprofil.querprofil_berechnen(self.ml, self.param, self.kurven_ml)
        self.L = float(self.ml.laenge)
        self.ds = float(self.ml.ds)
        self.s_start = float(getattr(self.ml, "s_start", 0.0))
        self.st = self.ml.ref
        self.analyse = analyse or None
        self._fahrt = None
        self._kurven = None

    # ------------------------------------------------------------------ Stationen
    def eingabe_s(self, s) -> float:
        """Generator-Station → Meter ab Eingabeursprung (Seitenraum-Abschnitte), auf 0,1 m."""
        return round(float((float(s) + self.s_start) % self.L), 1)

    def ziel_s(self, s) -> float:
        """Generator-Station auf die Runde gelegt (Meter ab Ziel, DRS-Zonen), auf 0,1 m."""
        return round(float(float(s) % self.L), 1)

    def indizes(self, von, bis) -> np.ndarray:
        """Stationsindizes von ``von`` bis ``bis`` (Generator-Stationen, über das Rundenende hinweg)."""
        n = len(self.st.s)
        laenge = (float(bis) - float(von)) % self.L
        a = int(np.floor((float(von) % self.L) / self.ds))
        k = max(1, int(np.ceil(laenge / self.ds)) + 1)
        return (a + np.arange(min(k, n))) % n

    def punkte(self, ss, d) -> list:
        """[[x, z], …] an den Stationen ``ss`` im seitlichen Abstand ``d`` (> 0 links)."""
        sub = self.ml.stationen(np.asarray(ss, float))
        p = sub.punkt(np.broadcast_to(np.asarray(d, float), (len(sub.s),)))
        return np.round(p[:, [0, 2]], 2).tolist()

    def bis_feldrand(self, seite, idx, versatz) -> float:
        """Kleinster Abstand (m) vom Fahrbahnrand nach außen bis zum Rand des Spielfelds an den Stationen ``idx``: Loch des
        Außengeländes (KO-02) und X/Z ±1024 m (KO-01); ``versatz``: Spielweltversatz."""
        from .pruefregeln import AO_HALBBREITE_M
        from .umgebung import LOCH
        grenzen = [(max(u, -AO_HALBBREITE_M), min(u + LOCH[2], AO_HALBBREITE_M)) for u in LOCH[:2]]
        vz = 1.0 if seite == "links" else -1.0
        p = self.st.punkt(vz * (self.st.wl if vz > 0 else self.st.wr))[idx][:, [0, 2]] + np.array([versatz[0], versatz[2]], float)
        r = self.st.nl[idx] * vz
        weg = np.full(len(idx), np.inf)
        for k, (unten, oben) in enumerate(grenzen):
            with np.errstate(divide="ignore", invalid="ignore"):
                weg = np.minimum(weg, np.where(r[:, k] > 1e-9, (oben - p[:, k]) / r[:, k],
                                               np.where(r[:, k] < -1e-9, (unten - p[:, k]) / r[:, k], np.inf)))
        return float(weg.min())

    def kante(self, seite, ss) -> np.ndarray:
        """Halbe Fahrbahnbreite auf ``seite`` an den Stationen ``ss``."""
        sub = self.ml.stationen(np.asarray(ss, float))
        return np.asarray(sub.wl if seite == "links" else sub.wr, float)

    def band(self, seite, von, bis, innen, aussen, schritt=4.0) -> tuple:
        """Umriss eines Bands neben der Fahrbahn (innen/außen = Abstand vom Fahrbahnrand): (innen [[x,z]], außen)."""
        laenge = (float(bis) - float(von)) % self.L
        ss = float(von) + np.linspace(0.0, laenge, max(2, int(np.ceil(laenge / schritt)) + 1))
        vz = 1.0 if seite == "links" else -1.0
        w = self.kante(seite, ss)
        return (self.punkte(ss, vz * (w + innen)), self.punkte(ss, vz * (w + aussen)))

    # ------------------------------------------------------------------ Fahrlinie
    def fahrt(self):
        """(s, v km/h, x, z) der Fahrlinie, nach s sortiert (Generator-Stationen)."""
        if self._fahrt is None:
            linie = (self.analyse or {}).get("linie") or {}
            if len(linie.get("s") or []) > 10:
                s = np.mod(np.asarray(linie["s"], float), self.L)
                v = np.asarray(linie["v"], float)
                x, z = np.asarray(linie["x"], float), np.asarray(linie["z"], float)
            else:
                from . import rennlinie
                rl = rennlinie.ideallinie_berechnen(
                    rennlinie.mit_randstein(self.ml, self.qp, self.param["ideallinie"].get("randstein_nutzen", 0.0)),
                    self.param)
                s = np.mod(np.asarray(rl.s_ml, float), self.L)
                v = np.asarray(rl.v, float) * 3.6
                x, z = np.asarray(rl.pos, float)[:, 0], np.asarray(rl.pos, float)[:, 2]
            o = np.argsort(s, kind="stable")
            s, v, x, z = s[o], v[o], x[o], z[o]
            neu = np.concatenate([[True], np.diff(s) > 1e-6])
            self._fahrt = (s[neu], v[neu], x[neu], z[neu])
        return self._fahrt

    def tempo(self, ss) -> np.ndarray:
        s, v, _x, _z = self.fahrt()
        return _periodisch_interp(ss, s, v, self.L)

    def querlage(self, ss) -> np.ndarray:
        """Seitlicher Abstand der Fahrlinie von der Mittellinie an ``ss`` (> 0 links)."""
        s, _v, x, z = self.fahrt()
        px, pz = _periodisch_interp(ss, s, x, self.L), _periodisch_interp(ss, s, z, self.L)
        sub = self.ml.stationen(np.asarray(ss, float))
        return (px - sub.pos[:, 0]) * sub.nl[:, 0] + (pz - sub.pos[:, 2]) * sub.nl[:, 1]

    def tempo_bereich(self, von, bis, schritt=2.0):
        laenge = (float(bis) - float(von)) % self.L
        ss = float(von) + np.arange(0.0, laenge + schritt, schritt)
        return ss, self.tempo(ss)

    def bremsbeginn(self, s_langsam, bis_m=600.0, abfall_kmh=5.0) -> float:
        """Station, an der vor dem langsamsten Punkt ``s_langsam`` gebremst wird: rückwärts das höchste Tempo, bis es um
        mehr als ``abfall_kmh`` darunter fällt (dort liegt die Kurve davor). Kleine Dellen unterbrechen die Suche nicht.

        Bis 22.12.2026 begann sie am geometrischen Scheitel; lag der langsamste Punkt davor, endete sie sofort
        (Donington T1: Anbremstempo 111 statt rund 250 km/h)."""
        ss = float(s_langsam) - np.arange(0.0, bis_m, 2.0)
        v = self.tempo(ss)
        hoch = np.maximum.accumulate(v)
        ende = np.flatnonzero(hoch - v > abfall_kmh)
        n = int(ende[0]) if len(ende) else len(v)
        return float(ss[int(np.argmax(v[:n] >= hoch[n - 1] - 0.5))])       # erste Stelle (nahe der Kurve) mit Höchsttempo

    # ------------------------------------------------------------------ Kurven
    def kurven(self) -> list:
        """Kurven mit Namen wie im Spiel (aus der Auswertung) oder nummeriert: name, richtung, s_anfang, s_scheitel,
        s_ende (Generator-Stationen), r_min, v_min, v_vor (km/h), s_bremse."""
        if self._kurven is None:
            liste = []
            tabelle = (self.analyse or {}).get("kurven")
            if tabelle:
                for kv in tabelle:
                    liste.append({"name": "T%s" % kv.get("spiel", kv.get("nr")), "richtung": kv["richtung"],
                                  "s_anfang": float(kv["s_anfang"]), "s_scheitel": float(kv["s_scheitel"]),
                                  "s_ende": float(kv["s_ende"]), "r_min": float(kv.get("r_min") or 0.0)})
            else:
                for i, kv in enumerate(self.kurven_ml):
                    liste.append({"name": "T%d" % (i + 1), "richtung": kv["richtung"],
                                  "s_anfang": kv["i_anfang"] * self.ds, "s_scheitel": kv["i_scheitel"] * self.ds,
                                  "s_ende": kv["i_ende"] * self.ds, "r_min": float(kv["min_radius_m"])})
            for kv in liste:
                ss, v = self.tempo_bereich(kv["s_anfang"], kv["s_ende"])
                kv["v_min"] = float(v.min())
                kv["s_bremse"] = self.bremsbeginn(ss[int(np.argmin(v))])
                kv["v_vor"] = float(self.tempo([kv["s_bremse"]])[0])
            self._kurven = liste
        return self._kurven

    # ------------------------------------------------------------------ Boxengasse, eigene Abschnitte
    def boxen_maske(self, seite=None) -> np.ndarray:
        """Stationen neben der Boxengasse (auf ihrer Seite, ``seite`` None = jede)."""
        box = self.qp.box
        n = len(self.st.s)
        if not box or (seite is not None and box.get("seite") != seite):
            return np.zeros(n, bool)
        return np.asarray(box.get("bereich"), bool) if box.get("bereich") is not None else np.zeros(n, bool)

    def eigene_abschnitte(self, felder) -> list:
        """Seitenraum-Abschnitte des Nutzers, die eines der ``felder`` setzen: [(Maske, Seite, Eintrag)].

        Der Editor schickt die Definition ohne die unveränderten Einträge des Assistenten; alles, was hier noch steht,
        gehört dem Nutzer."""
        s_e = np.mod(self.st.s + self.s_start, self.L)
        aus = []
        for ab in (self.param.get("seitenraum") or {}).get("abschnitte") or []:
            if not any(ab.get(f) is not None for f in felder):
                continue
            von, bis = float(ab["von_s"]) % self.L, float(ab["bis_s"]) % self.L
            if float(ab["bis_s"]) - float(ab["von_s"]) >= self.L - 1e-6:
                maske = np.ones(len(s_e), bool)
            else:
                maske = (s_e >= von) & (s_e <= bis) if von <= bis else (s_e >= von) | (s_e <= bis)
            aus.append((maske, ab.get("seite", "beide"), ab))
        return aus

    def vorhandene(self, seite, idx, felder) -> str | None:
        """Was im Bereich schon eines der ``felder`` setzt: None (nichts), ``import`` (nur unveränderte Abschnitte eines
        Spielstrecken-Imports), ``offen`` (Seite ausdrücklich ohne Barriere) oder ``eigen`` (Werte des Nutzers).

        Vorschläge über ``import`` und ``eigen`` tragen ``ersetzt``: Der Editor legt sie **hinter** die vorhandenen
        Abschnitte (der spätere gewinnt je Feld). Die alten Werte bleiben stehen und gelten wieder, sobald der
        Vorschlag entfernt wird."""
        treffer = [ab for m, s, ab in self.eigene_abschnitte(felder) if s in ("beide", seite) and m[idx].any()]
        if not treffer:
            return None
        if any(ab.get("barriere") is False for ab in treffer):
            return "offen"
        return "import" if all(ab.get("quelle") == QUELLE_IMPORT for ab in treffer) else "eigen"

    def aussen(self, kv) -> str:
        return "rechts" if kv["richtung"] == "links" else "links"


def _ergebnis(aid, eintraege, vorschau=None, kennwerte=None, warnungen=None) -> dict:
    return {"assistent": aid, "eintraege": eintraege, "vorschau": vorschau or {}, "kennwerte": kennwerte or {},
            "warnungen": list(warnungen or [])}


def rechnen(raw: dict, aufgabe: str, einstellungen: dict | None = None, analyse: dict | None = None,
            umgebung: dict | None = None, katalog: dict | None = None, basis: str = ".",
            versatz=(0.0, 0.0, 0.0)) -> dict:
    """Vorschlag des Assistenten ``aufgabe`` (siehe ``ASSISTENTEN``).

    ``analyse``: Auswertung des Fahrlinienlaufs im Editor (sonst rechnet die Fahrlinie hier); ``umgebung``:
    ``umgebung.json``-Daten (Höhenkarte, vorhandene Objekte); ``katalog``: Katalog der Umgebungsmodelle (C1/C2/C4)."""
    if aufgabe not in ASSISTENTEN:
        raise ValueError("Unknown assistant: %s" % aufgabe)
    einstellungen = dict(einstellungen or {})
    lage = Lage(raw, analyse, basis)
    if aufgabe == "auslauf":
        from . import assistent_auslauf as modul
        return _ergebnis(aufgabe, *modul.vorschlagen(lage, einstellungen, versatz))
    if aufgabe == "randstein":
        from . import assistent_randstein as modul
        return _ergebnis(aufgabe, *modul.vorschlagen(lage, einstellungen))
    if aufgabe == "boxengasse":
        from . import assistent_boxengasse as modul
        return _ergebnis(aufgabe, *modul.vorschlagen(lage, einstellungen, versatz))
    if aufgabe == "drs":
        from . import assistent_drs as modul
        return _ergebnis(aufgabe, *modul.vorschlagen(lage, einstellungen))
    if aufgabe == "gelaende":
        from . import hoehenkarte
        return _ergebnis(aufgabe, *hoehenkarte.assistent(lage, einstellungen, umgebung))
    from . import assistent_kulisse as modul
    if aufgabe == "tribuenen":
        return _ergebnis(aufgabe, *modul.tribuenen(lage, einstellungen, umgebung, katalog, versatz))
    if aufgabe == "wald":
        return _ergebnis(aufgabe, *modul.wald(lage, einstellungen, umgebung, katalog, versatz))
    return _ergebnis(aufgabe, *modul.ausstatten(lage, einstellungen, umgebung, katalog, versatz))
