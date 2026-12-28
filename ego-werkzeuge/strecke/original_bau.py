"""Bau auf dem Grundpaket derselben Strecke (24.12.2026, docs/original_1zu1.md): das Original bleibt, ersetzt wird nur, was im
Projekt anders ist (``strecke/original.py``). Aufruf aus ``neue_strecke_tool._bauen_original``.

Ohne Folgen für Gelände und Logik: Name, Flagge, Ladebilder, Objekte der Umgebung und eigene Modelle, Fahrbahnoberfläche,
Reifenspuren, Randsteinfarbe. Änderungen am Verlauf und am Seitenraum ersetzen Gelände und Fahrphysik (``original_gelaende``),
Objekte (``original_welt``), Rennlogik (``original_logik``), KI-Fahrdaten (``original_ki``) und Bodenkarten
(``original_karten``) nur im geänderten Bereich. ``hindernis`` nennt Änderungen, bei denen das nicht geht.
"""
from __future__ import annotations

import copy
import json
import os
from types import SimpleNamespace
from typing import List, Optional

import numpy as np

from . import original, platzierung
from .renndaten import LADUNG_MAX_KG

#: Zonenarten je Gruppe der Definition, die der Nutzer auch am Original ändern kann
ZONEN_JE_GRUPPE = {"drs": ("drs_det", "drs_act"), "x_mode": ("x_mode",), "sektoren": ("sector_1", "sector_2", "sector_3")}


def _m(x: float) -> str:
    return "%.0f" % x


def kurzfassung(v: original.Vergleich) -> str:
    if v.unveraendert:
        return "keine"
    teile = []
    for name, liste in (("Verlauf", v.verlauf), ("links", v.links), ("rechts", v.rechts)):
        if liste:
            teile.append("%s %s" % (name, ", ".join("%s–%s m" % (_m(b["von"]), _m(b["bis"])) for b in liste[:8])
                                    + (" …" if len(liste) > 8 else "")))
    if v.gegenrichtung:
        teile.append("andersherum befahren")
    if v.angaben:
        teile.append("Angaben " + ", ".join(v.angaben))
    return "; ".join(teile)


def hindernis(d: dict, v: original.Vergleich) -> str:
    """Grund, aus dem der Bau das Original nicht behalten kann, sonst leer. Seit 27.12.2026 gehören Ziellinie, Fahrtrichtung, Boxengasse und
    die Strecke daneben nicht mehr dazu (``original_umbau``)."""
    if not v.geometrie:
        return ""
    return _kreuzt(v)


def neubau_hinweis(ursache: str) -> str:
    """Meldung, wenn der Bau das Original nicht behalten kann und deshalb alles neu baut."""
    text = "The original track is not kept, everything is rebuilt: %s" % ursache
    return text


def nur_original_hinweis(name: str, ursache: str) -> str:
    """Fehler, wenn das Grundpaket nur seine eigene Strecke trägt (``traegerprofil.NUR_ORIGINAL``, Monaco) und die nicht bleiben kann."""
    text = "The base package %s only works while its original track is kept: %s" % (name, ursache)
    return text


def kulisse_holen(d: dict, umgebung_daten: Optional[dict], log=print) -> tuple:
    """Umgebung für den vollständigen Neubau einer Strecke, die mit „Original behalten“ importiert wurde: Gebäude, Bäume und Gelände
    liegen dann nicht im Projekt und kommen hier aus dem Spiel, wie beim Import mit Kulisse. Eigene Objekte und ein eigener
    Geländepinsel bleiben. Rückgabe: (``umgebung.json``-Daten, Anzahl der Objekte aus dem Spiel)."""
    from . import importe, original_ansicht
    code = d["editor_import"]["code"]
    erp = original_ansicht.erp_finden(code)
    if erp is None:
        raise ValueError("Game track %s not found in the game folder" % code)
    daten, _info = importe.spielstrecke_kulisse(erp, code, d)
    eigen = copy.deepcopy(umgebung_daten or {})
    belegt = {o.get("id") for o in eigen.get("objekte") or []}
    neu = [dict(o, id="original_" + str(o["id"])) if o["id"] in belegt else o for o in daten["objekte"]]
    aus = dict(daten, **{k: w for k, w in eigen.items() if k not in ("objekte", "gelaende")})
    aus["objekte"] = list(eigen.get("objekte") or []) + neu
    gelaende = dict(eigen.get("gelaende") or {})
    if not gelaende.get("hoehenkarte"):
        gelaende["hoehenkarte"], _info = importe.spielstrecke_gelaende(erp, code, d)
    aus["gelaende"] = gelaende
    log("Kulisse aus dem Spiel: %d Objekte und das Gelände der Originalstrecke" % len(neu))
    return aus, len(neu)


def _kreuzt(v: original.Vergleich) -> str:
    """Liegt ein unveränderter Streckenteil im geänderten Bereich (Brücke, Nachbarstück)? Beide Ebenen teilen sich die Draufsicht."""
    from .original_gelaende import ANSCHLUSS_MIN_M, Gebiet, Linie
    from .original_rand import OFFEN_AB_M, bandbreite
    _dn, ml, qp = original._querschnitte(v.definition)
    l = Linie(ml, qp, (0.0, 0.0, 0.0))
    q = np.arange(0.0, l.L, 3.0)
    c, nl, wl, wr, bl, br, _st = l.an(q)
    for x in v.verlauf + v.links + v.rechts:
        n = max(2, int(np.ceil(np.mod(x["bis"] - x["von"], l.L) / 4.0)) + 1)
        s = np.mod(x["von"] + np.linspace(0.0, np.mod(x["bis"] - x["von"], l.L), n), l.L)
        ci, ni, wli, wri, bli, bri, _s = l.an(s)
        prof, _maske = qp.an(s, l.L)                         # breiter Auslauf: dort bleibt meist der des Originals
        el, er = prof["links"]["e"], prof["rechts"]["e"]
        bli = np.where(el[:, 5] >= OFFEN_AB_M, wli + bandbreite(el), bli)
        bri = np.where(er[:, 5] >= OFFEN_AB_M, wri - bandbreite(er), bri)
        a = np.c_[ci[:, 0] + (bri - ANSCHLUSS_MIN_M) * ni[:, 0], ci[:, 2] + (bri - ANSCHLUSS_MIN_M) * ni[:, 1]]
        e = np.c_[ci[:, 0] + (bli + ANSCHLUSS_MIN_M) * ni[:, 0], ci[:, 2] + (bli + ANSCHLUSS_MIN_M) * ni[:, 1]]
        g = Gebiet(np.stack([a[:-1], a[1:], e[1:], e[:-1]], axis=1))
        r = np.mod(q - x["von"] + 60.0, l.L)
        fremd = r > np.mod(x["bis"] - x["von"], l.L) + 120.0
        for t in (0.0, 0.5, 1.0):
            d = wr + t * (wl - wr)
            p = np.c_[c[:, 0] + d * nl[:, 0], c[:, 2] + d * nl[:, 1]]
            treffer = fremd & g.enthaelt(p)
            if treffer.any():
                grund = "The changed section at %s–%s m touches another part of the track at %s m." % (
                    _m(x["von"]), _m(x["bis"]), _m(q[np.flatnonzero(treffer)[0]]))
                return grund
    return ""


#: Prüfregeln, die auch mit erhaltenem Original gelten; die übrigen betreffen Teile, die dann das Spiel selbst liefert
IMMER_GEPRUEFT = ("DEF_UNGUELTIG", "GEO_RAND_FALTUNG", "GEO_RAENDER_SCHNITT")
#: nur, wenn ihre Stelle in einem geänderten Abschnitt liegt
AM_ORT_GEPRUEFT = ("FIA_", "GEO_", "WULST_", "BRUECKE_", "EINGABE_")
#: Lage im Feld eines leeren Grundpakets, Hügel und Berge: ohne Bedeutung, solange das Gelände des Originals bleibt
OHNE_BEDEUTUNG = ("UMG_AUSSERHALB", "UMG_HUEGEL_LAGE", "UMG_BERG_LAGE", "UMG_BERG_RAND", "XMODE_EIGENE_UNGETESTET")


#: Lage im 2.048-m-Feld eines leeren Grundpakets: Auf ihrem eigenen Grundpaket liegt die Strecke dort, wo das Original lag, und passt
LAGE_IM_FELD = ("LAGE_AUSSERHALB_AO", "LAGE_AUSSERHALB_LOCH")


def lage_filtern(bericht: dict) -> dict:
    """Prüfbericht für den vollständigen Neubau auf dem Grundpaket derselben Strecke: ohne die Meldungen zur Lage im Feld."""
    from . import pruefregeln
    return pruefregeln.bericht([m for m in bericht["meldungen"] if m["id"] not in LAGE_IM_FELD], bericht["geprueft"], bericht["stufen"])


def meldungen_filtern(bericht: dict, v: original.Vergleich) -> dict:
    """Prüfbericht (``pruefregeln.vorab_pruefen``) für den Bau mit erhaltenem Original: nur Meldungen zu dem, was neu gebaut wird."""
    from . import pruefregeln
    gruppen = {a.split(".")[0] for a in v.angaben}
    L = max(v.laenge_m, 1.0)

    def geaendert(m) -> bool:
        s = (m.get("ort") or {}).get("station_m")
        return s is not None and any((s - x["von"] + 30.0) % L <= (x["bis"] - x["von"]) % L + 60.0 for x in v.verlauf + v.links + v.rechts)

    def zaehlt(m) -> bool:
        k = m["id"]
        if k in OHNE_BEDEUTUNG:
            return False
        if k in IMMER_GEPRUEFT:
            return v.geometrie or k == "DEF_UNGUELTIG"
        if k.startswith(("UMG_", "MOD_", "FAHRBAHN_")):
            return True
        if k.startswith("BOX_"):
            return v.box_neu
        if k == "GRID_IN_KURVE":
            return v.start_verlegt or v.start_neu or v.gegenrichtung
        if k.startswith("DRS_"):
            return "drs" in gruppen
        if k.startswith("XMODE_"):
            return "x_mode" in gruppen
        return k.startswith(AM_ORT_GEPRUEFT) and geaendert(m)
    return pruefregeln.bericht([m for m in bericht["meldungen"] if zaehlt(m)], bericht["geprueft"], bericht["stufen"])


def neue_meldungen(vorher: List[dict], nachher: List[dict]) -> List[dict]:
    """Meldungen aus ``nachher``, die ``vorher`` nicht schon hatte. Verglichen wird ohne Zahlen, jede alte Meldung deckt eine neue."""
    import re
    from collections import Counter
    form = lambda m: (m["id"], re.sub(r"-?\d+(?:[.,]\d+)?", "#", m["text"]))            # noqa: E731
    genau, bekannt = Counter((m["id"], m["text"]) for m in vorher), Counter(form(m) for m in vorher)
    rest = []
    for m in nachher:                                        # wortgleiche zuerst, sonst deckte eine fremde sie
        k = (m["id"], m["text"])
        if genau[k] > 0:
            genau[k] -= 1
            bekannt[form(m)] -= 1
        else:
            rest.append(m)
    aus = []
    for m in rest:
        if bekannt[form(m)] > 0:
            bekannt[form(m)] -= 1
        elif m["id"] != "LAGE_AUSSERHALB_AO":
            aus.append(m)
    return aus


class Bau:
    """Führt den Bau aus; ``geo``, ``minimap_json``, ``umg_bericht``, ``mips`` und ``info`` braucht danach das Verpacken."""

    def __init__(self, *, args, archiv, zustand, definition, vergleich, bericht, log, phase, generator, fehler):
        self.args, self.a, self.zustand, self.d, self.v = args, archiv, zustand, definition, vergleich
        self.bericht, self.log, self.phase, self.generator, self.fehler = bericht, log, phase, generator, fehler
        self.geo, self.minimap_json, self.umg_bericht, self.mips = None, None, None, []
        self.umg_daten, self.kollision, self.kollision_hinweise = None, None, []
        self.lg = None                                       # Rennlogik des Generators, nur bei Änderungen
        self.neu = None                                      # Ergebnis von original_gelaende.einsetzen
        self.info = None                                     # Ergebnis des Verbinders: Längen, Kurven, Bremslinien
        self.ki = None
        self.minimap_roh = None                              # ui/minimap.json des Grundpakets
        self.raender = {}                                    # original_rand: wo das Original neben der neuen Strecke bleibt
        self.traeger_erp = None                              # Grundpaket als Datei: Vorlage der KI-Daten bei umgekehrter Richtung
        self.verbinder, self.n1, self.seiten = None, None, {}
        self.boxen_bleiben = False                           # neue Boxengasse führt an den Boxen des Originals vorbei
        self.box_enden = []                                  # geänderte Enden: ("ein"/"aus", Station der Schnittstelle)

    # ------------------------------------------------------------------------------------------ Ablauf
    def ausfuehren(self):
        from . import spiel_geometrie, umgebung
        spiel_geometrie.profil_setzen(self.zustand.profil)
        self.spielordner = umgebung.spielordner_finden()
        self.warnen_was_bleibt()
        self.umgebung_laden()
        if self.v.geometrie or self.zonen_typen() or self.v.gegenrichtung or self.v.box_neu or self.aufstellung_geaendert():
            self.phase("generator")
            self.neu_rechnen()
        self.phase("geometrie")
        self.oberflaechen()
        if self.v.geometrie:
            self.gelaende()
        elif self.kollision:
            self.nur_kollision()
        self.phase("minimap")
        self.menue()
        self.phase("umgebung")
        self.umgebung()
        self.phase("welt")
        if self.v.geometrie:
            self.strecke_ausstatten()
        self.welt()
        self.phase("logik")
        if self.lg is not None or self.v.start_verlegt:
            self.logik()
        if self.info or self.v.gegenrichtung or self.v.start_verlegt:
            self.minimap()
        self.phase("licht")
        self.licht_und_karten()

    def warnung(self, text: str):
        self.bericht["warnungen"].append(text)
        self.log("WARNING: " + text)

    def aufstellung_geaendert(self) -> bool:
        return any(x.startswith("startaufstellung.") for x in self.v.angaben)

    def zonen_typen(self) -> tuple:
        return tuple(t for g, typen in ZONEN_JE_GRUPPE.items() if any(x.startswith(g + ".") for x in self.v.angaben) for t in typen)

    def warnen_was_bleibt(self):
        """Angaben, die nur beim vollständigen Neubau wirken."""
        a = self.args
        gruppen = {x.split(".")[0] for x in self.v.angaben}
        if getattr(a, "biom", "standard") != "standard" or getattr(a, "farbton", "standard") != "standard":
            text = "Landscape and colour tone have no effect while the original track is kept"
            self.warnung(text)
        if getattr(a, "werbung", None) not in (None, "aus"):
            text = "Wall advertising has no effect while the original track is kept, its own advertising stays"
            self.warnung(text)
        if getattr(a, "raster", None):
            text = "The grid of 26 cars has no effect while the original track is kept, it stays at 24"
            self.warnung(text)
        if "kameras" in gruppen:
            text = "Replay camera settings have no effect while the original track is kept"
            self.warnung(text)

    # ------------------------------------------------------------------------------------------ Umgebung lesen
    def umgebung_laden(self):
        a = self.args
        if not a.umgebung:
            return
        from . import hoehenkarte, kollision as kol, umgebung as umg
        try:
            self.umg_daten = umg.laden(a.umgebung)
        except umg.UmgebungFehler as e:
            raise self.fehler("Umgebung: %s" % e)
        g = self.umg_daten.get("gelaende") or {}
        if g.get("huegel") or hoehenkarte.aus_umgebung(self.umg_daten) is not None:
            text = "Hills and the terrain brush have no effect while the original track is kept, its own terrain stays"
            self.warnung(text)
        self.kollision, self.kollision_hinweise = kol.objekte(
            self.umg_daten, getattr(a, "modelle_projekt", None) or os.path.dirname(a.umgebung))
        for h in self.kollision_hinweise:
            self.log("Hinweis Kollision: %s" % h)

    # ------------------------------------------------------------------------------------------ Geänderte Abschnitte
    def neu_rechnen(self):
        """Generator mit der mitgeführten Definition (Unverändertes steht an seinem Ort, ``original.mitfuehren``); vorher wird
        bestimmt, wo Auslauf und Barrieren des Originals neben der neuen Strecke stehen bleiben."""
        if self.v.box_neu:
            self._boxen_wie_original()
        if self.v.geometrie:
            from . import original_gelaende, original_rand
            _r, pv, pt, pc, _a, _f = original_gelaende._physik_lesen(self.a)
            self.v.definition, self.raender = original_rand.bestimmen(self.v, pv, pt, pc, platzierung.VERSATZ, self.log)
        if self.v.gegenrichtung or self.v.verlauf:           # die Fahrlinie entsteht neu: Abstand zu den Mauern des Originals halten
            from . import original_gelaende, original_rand
            _r, pv, pt, pc, _a, _f = original_gelaende._physik_lesen(self.a)
            eng = original_rand.wandgrenzen(self.v, pv, pt, pc, platzierung.VERSATZ)
            if eng:
                self.v.definition = dict(self.v.definition, ideallinie=dict(self.v.definition.get("ideallinie") or {}, wandgrenzen=eng))
                self.log("Fahrlinie: auf %.0f m begrenzen Mauern des Originals den Platz" % (len(eng) * original_rand.WAND_SCHRITT_M))
            if self.v.gegenrichtung:
                from . import original_umbau as umbau, spielformat
                n0 = spielformat.neutral_aus_strecke(self.zustand.schreiber.original)["spielformate"]
                tore = [g["position"] for g in n0["AISplineData"]["gates"] if not umbau._ist_box(g)]
                self.v.definition = dict(self.v.definition, ideallinie=dict(
                    self.v.definition.get("ideallinie") or {}, vorlage=original_rand.linienvorlage(self.v, tore, platzierung.VERSATZ)))
        pfad = os.path.join(self.args.ausgabe_ordner, "definition_original.json")
        with open(pfad, "w", encoding="utf-8") as f:
            json.dump(self.v.definition, f, ensure_ascii=False)
        args = copy.copy(self.args)
        args.definition, args.neu_erzeugen, args.werbung = pfad, True, None
        self.npz, logik = self.generator(args)
        with open(logik, encoding="utf-8") as f:
            self.lg = json.load(f)

    def _boxen_wie_original(self):
        """Neue Boxengasse dort, wo die des Originals liegt, solange der Nutzer ihre Lage nicht selbst geändert hat; reicht sie an allen Boxen
        vorbei, bleiben Boxen, Garagen und Boxencrew stehen (``original_box``)."""
        from . import definition as dfn, original_box, original_gelaende, original_start as st, original_umbau as umbau, spielformat
        neu, alt = (dfn.zusammenfuehren(dfn.STANDARD, original._stand(x)) for x in (self.v.definition, self.v.stand))
        if original_box.eigene_lage(neu["boxengasse"], alt["boxengasse"]):
            self.log("Boxengasse nach den Angaben des Projekts, Boxen und Garagen kommen an ihren neuen Ort")
            return
        n0 = spielformat.neutral_aus_strecke(self.zustand.schreiber.original)["spielformate"]
        _dn, ml, qp = original._querschnitte(self.v.definition)
        teil = umbau.boxen_teil(n0)
        boxen = {i: M[3, :3] for (art, i), (_k, _n, M) in st.plaetze_lesen(self.zustand).items() if art == "pitbox"}
        m = original_box.lage(umbau.boxen_umkehren(teil) if self.v.gegenrichtung else teil, boxen,
                              original_gelaende.Linie(ml, qp, platzierung.VERSATZ), neu["boxengasse"]["seite"])
        if m is None:
            self.log("Lage der Boxengasse des Originals nicht messbar, es gelten die Angaben des Projekts")
            return
        seite = neu["boxengasse"]["seite"]
        d, self.boxen_bleiben = original_box.angleichen(self.v.definition, neu, m, float(ml.s_start))
        if self.boxen_bleiben:
            # Die neue Gasse liegt auf der alten: Neu gebaut wird nur, wo sie sich von der alten unterscheidet (ein längeres Ende).
            # Dafür bekommt auch der Stand des Imports die gemessene Lage
            _da, ml0, _q0 = original._querschnitte({**self.v.stand, "name": "x"})
            alt_d, alt_bleiben = original_box.angleichen({**self.v.stand, "name": "x"}, alt, m, float(ml0.s_start))
            if alt_bleiben:
                try:
                    stuecke = original.seite_vergleichen(d, alt_d, seite, self.v.verlauf)
                except ValueError as e:                      # der alte Stand geht mit dieser Lage nicht auf: ganzer Boxenbereich
                    self.log("Boxengasse: Vergleich mit dem Original nicht möglich (%s), der ganze Boxenbereich entsteht neu" % e)
                else:
                    self.log("Boxengasse: neu nur %s" % (", ".join("%.0f–%.0f m" % (x["von"], x["bis"]) for x in stuecke) or "die Rennlogik"))
                    setattr(self.v, seite, stuecke)
                    # vor oder hinter den Boxen? Dort setzt die neue Fahrspur an (``_boxenteil``)
                    mitte = m["bezug"] + sum(m["boxen_rel"]) / 2
                    weit = lambda s: (s - mitte + ml.laenge / 2) % ml.laenge - ml.laenge / 2                # noqa: E731
                    aus = [x["von"] for x in stuecke if weit(x["von"]) > 0]
                    ein = [x["bis"] for x in stuecke if weit(x["bis"]) < 0]
                    self.box_enden = ([("aus", min(aus, key=weit))] if aus else []) + ([("ein", max(ein, key=weit))] if ein else [])
        self.v.definition = d
        b = self.v.definition["boxengasse"]
        self.log("Boxengasse wie im Original gelegt: %.1f m breit, %.1f–%.1f m neben der Fahrbahn, Boxen %s" % (
            b["breite"], min(x[1] for x in b["verlauf"]), max(x[1] for x in b["verlauf"]),
            "bleiben stehen" if self.boxen_bleiben else "rücken an die neue Gasse"))

    def gelaende(self):
        from . import original_gelaende
        self.log("Geänderte Abschnitte ins Original einsetzen …")
        try:
            self.neu = original_gelaende.einsetzen(
                self.a, netz_npz=self.npz, definition=self.v.definition, stand=self.v.stand, vergleich=self.v,
                kollision=self.kollision, kollision_hinweise=self.kollision_hinweise, raender=self.raender, log=self.log)
        except ValueError as e:
            text = "The original track cannot be kept: %s" % e
            raise self.fehler(text)
        self.bericht["schritte"]["geometrie"] = self.neu["bericht"]

    def nur_kollision(self):
        """Eigene Modelle mit Kollision auf der unveränderten Strecke: nur ihre Quader kommen zur Fahrphysik."""
        from . import original_gelaende
        b = original_gelaende.kollision_einsetzen(self.a, self.kollision, self.kollision_hinweise, platzierung.VERSATZ)
        self.bericht["schritte"]["geometrie"] = {"physik": {"kollision": b}}
        self.log("Kollision: %d Quader (%d SCON-Dreiecke) für eigene Modelle in der Fahrphysik" % (b["anzahl"], b["dreiecke"]))

    def _im_abschnitt(self, liste: List[dict], barriere: bool = False) -> List[dict]:
        """Einträge des Generators mit Lagematrix (Barrierenstücke, Tafeln, Poller), die in einem geänderten Abschnitt stehen, auf der
        Höhe der gebauten Strecke; ``barriere``: nicht am offenen Rand, dort steht die des Originals."""
        if not liste:
            return []
        er, l = self.neu["ersetzer"], self.neu["linie"]
        from .original_gelaende import _querlage, rel
        P = np.array([platzierung.matrix(x["matrix"])[12:15] for x in liste], float)
        s, d = _querlage(l, P, np.zeros(len(P)))
        offen = er.offen_an(s, d) if barriere else np.zeros(len(P), bool)
        aus = []
        for b in er.liste:
            r = rel(s, b.von, l.L)
            _c, _n, wl, wr, _bl, _br, _st = l.an(s)
            seite = np.ones(len(P), bool) if b.seite is None else (d >= wl - 0.5 if b.seite == "links" else d <= wr + 0.5)
            m = np.flatnonzero((r >= 0.0) & (r <= b.laenge) & seite & ~offen)
            if not len(m):
                continue
            # Höhe: gebauter Boden an dieser Stelle (am offenen Rand das Gelände des Originals), sonst wie das neue Band
            y = l.punkt(s[m], d[m])[:, 1]
            dy = er.zuschlag(b, s[m], d[m], r[m])
            h = self.neu["boden"].hoehe(P[m][:, (0, 2)], y + dy, 3.0)
            dy = np.where(np.isfinite(h), h - y, dy)
            for i, h in zip(m, dy):
                x = copy.deepcopy(liste[i])
                x["matrix"][13] = float(x["matrix"][13]) + float(h)       # Generatorkoordinaten: y wie im Spiel
                aus.append(x)
        return aus

    def strecke_ausstatten(self):
        """Objekte des Originals im Abschnitt entfernen, Barrierenreihen, Entfernungstafeln und Eckpoller der neuen Strecke setzen."""
        from . import original_welt, spiel_barrieren, spiel_poller, spiel_welt
        er, schritte = self.neu["ersetzer"], self.bericht["schritte"]
        # Vorlagen (Tafeln, Poller) stehen teils im Abschnitt: erst klonen, dann entfernen
        marker, poller, reihen = (self._im_abschnitt(self.lg.get(k) or [], k == "barrieren") for k in ("bremsmarker", "poller", "barrieren"))
        if marker:
            schritte["bremsmarker"] = spiel_welt.bremsmarker_setzen(self.a, self.zustand, marker)
        if poller:
            b = spiel_poller.poller_setzen(self.a, self.zustand, poller, protokoll=self.log)
            self.mips += [m for m in b.pop("mipmaps") if m not in self.mips]
            schritte["poller"] = b
        if reihen:
            b = spiel_barrieren.einsetzen(self.a, self.zustand, reihen, protokoll=self.log)
            self.mips += [m for m in b.pop("mipmaps") if m not in self.mips]
            schritte["barrieren"] = b
        versetzt = set()
        if self.v.box_neu:                                   # kommen gleich an die neuen Boxen (``_umstellen``)
            from . import spiel_reste
            versetzt = set(spiel_welt.garagen_ebenen(self.a, self.zustand.code)) | set(spiel_reste.BOXENMAUER) | {
                k for k in self.zustand.layer_uids if "pit_limits" in k}
        # Startampel und Startbrücke bleiben, auch wenn ihr Mast neben der neuen Boxengasse steht (Monaco); sie rücken höchstens mit der Ziellinie
        from . import original_start as st
        pole = st.plaetze_lesen(self.zustand).get(("gridslot", 1))
        bleibt = {x[1] for x in st.startteile(self.a, self.zustand, pole[2]) if x[4] in ("start", "bruecke")} if pole else set()
        schritte["welt"] = original_welt.ausschneiden(self.a, self.zustand, er, er.fahrraum, self.log, versetzt, bleibt)

    def logik(self):
        """Rennlogik verbinden und schreiben, KI-Fahrdaten umlegen; nur geänderte Zonen: Tore und Linie bleiben. Danach Fahrtrichtung,
        Boxengasse und Ziellinie (``original_umbau``) und was an der Strecke dazugehört (``original_start``)."""
        from . import original_gelaende, original_ki, original_logik, original_umbau as umbau, spielformat, spiel_welt
        v = self.v
        n0 = spielformat.neutral_aus_strecke(self.zustand.schreiber.original)["spielformate"]
        if self.neu is None:                                 # Verlauf unverändert
            _dn, ml, qp = original._querschnitte(v.definition)
            linie = original_gelaende.Linie(ml, qp, platzierung.VERSATZ)
            boden, verlauf = original_gelaende.physik_boden(self.a), []
        else:
            linie, boden = self.neu["linie"], self.neu["boden"]
            verlauf = [b for b in self.neu["ersetzer"].liste if b.seite is None]
        self.linie, self.boden = linie, boden
        info, generator, plaetze_neu = None, None, {}
        if v.gegenrichtung or v.box_neu:
            generator, plaetze_neu = self._generatorlogik(n0, boden)
        if v.gegenrichtung:
            n1 = self._andersherum(n0, generator)
            info_neu = {"gegenrichtung": True, "bremslinien": len(n1["AISplineData"]["brake_lines"])}
        else:
            ng = spiel_welt.logik_platzieren(self.lg)["spielformate"] if self.lg is not None else n0
            try:
                vb = original_logik.Verbinder(n0, ng, linie=linie, linie_alt=(self.neu or {}).get("linie_alt", linie), bereiche=verlauf,
                                              boden=boden, log=self.log)
                n1, info = vb.verbinden() if verlauf else (copy.deepcopy(n0), None)
            except ValueError as e:
                text = "The original track cannot be kept: %s" % e
                raise self.fehler(text)
            typen = self.zonen_typen()
            if typen:
                zahl = vb.zonen_uebernehmen(n1, typen)
                self.log("Zonen aus dem Projekt: %s" % ", ".join("%s %d" % kv for kv in sorted(zahl.items())))
            self.verbinder, info_neu = vb, info or {"zonen": list(typen)}
            if v.box_neu:
                n1 = umbau.boxen_einsetzen(n1, self._boxenteil(umbau.boxen_teil(n0), umbau.boxen_teil(generator["spielformate"])), log=self.log)
        if v.box_neu:
            zahl = umbau.hauptvolumen_begrenzen(n1, n0)
            if zahl:
                self.log("Streckenvolumen neben der neuen Boxengasse begrenzt: %d Torkanten" % zahl)
            spiel_welt.ts_an_boxenlinie_anpassen({"spielformate": n1})       # kein Knoten der Boxenlinie ohne Volumen (Madrid)
        if v.gegenrichtung or v.box_neu and (not self.boxen_bleiben or any(e == "ein" for e, _s in self.box_enden)):
            spaeter = umbau.boxenhinweis_freihalten(n1)
            if spaeter:
                self.log("Boxenhinweis beginnt %.0f m später, wo die Fahrlinie der Strecke in keinem Boxenvolumen mehr liegt" % spaeter)
        schreiben = lambda n, neue: spiel_welt.logik_schreiben(                                                    # noqa: E731
            self.a, self.zustand, {"spielformate": n, "koordinatensystem": {"achsen": "y_oben_rechtshaendig"}}, neue_ids=neue)
        # neue und weggefallene Nummern der Bremslinien tragen danach die KI-Daten ein
        self.bericht["schritte"]["logik"] = info_neu
        self.info = info
        if v.gegenrichtung:
            schreiben(n1, True)
            self.ki = self._ki_andersherum(dict(generator, spielformate=n1))
        elif info:
            schreiben(n1, True)
            self.log("KI-Fahrdaten umlegen …")
            self.ki = original_ki.anpassen(self.a, verbunden=info, n1=n1, bereiche=[x["b"] for x in self.verbinder.stuecke], linie_l=linie.L,
                                           lg=self.lg, brems_neu=info["bremslinien"]["neue_tore"], log=self.log,
                                           neigungen=[(ng["AISplineData"]["gates"][x["gate_id"]]["position"], x["neigung"])
                                                      for x in self.lg.get("ki_neigung") or []])
        elif v.box_neu:
            schreiben(n1, True)
            self.ki = original_ki.bremslinien_angleichen(self.a, self.log)
        # Zeitnahmelinie: Fortschritt 0. Unverändert liegt sie, wo das Spiel sie hat; verlegt rückt sie so weit wie die Startlinie
        start0 = umbau._haupt(n0)["position"][0]
        f0 = umbau.fortschritt(n1, start0) + v.ziel_m / float(umbau._haupt(n1)["laenge_m"])
        f0 = 0.0 if min(f0 % 1.0, -f0 % 1.0) * float(umbau._haupt(n1)["laenge_m"]) < 0.5 else f0 % 1.0
        if f0:
            n1, urs = umbau.ursprung_verschieben(n1, f0, self.log)
            original_ki.ursprung_verschieben(self.a, urs["f0"], urs["nummern"], self.log)
            self._anlauf_an_kreuzung(n1)
        self.f0 = f0
        if v.gegenrichtung or v.box_neu or v.start_verlegt or v.start_neu:
            self._umstellen(n0, n1, generator, plaetze_neu)
        self._logik_pruefen(n0, n1)
        schreiben(n1, bool(info) or v.gegenrichtung or v.box_neu)
        self.n1 = n1
        with open(os.path.join(self.args.ausgabe_ordner, "logik_platziert.json"), "w", encoding="utf-8") as f:       # zum Auswerten von Testfahrten
            json.dump({"spielformate": n1}, f, ensure_ascii=False)
        if v.gegenrichtung:
            from . import spiel_reste
            self.bericht["schritte"]["trainingsprogramm"] = spiel_reste.trainingsprogramm(self.a, self.zustand, {"spielformate": n1})
        elif info or f0:
            vb, f0 = self.verbinder, self.f0
            self.bericht["schritte"]["trainingsprogramm"] = original_logik.trainingsprogramm(
                self.a, self.zustand.code, SimpleNamespace(neu=lambda f: (float(vb.neu(f)) - f0) % 1.0))
        if self.ki is not None:
            self.bericht["schritte"]["ki_daten"] = self.ki

    # ------------------------------------------------------------------------------------------ Fahrtrichtung, Boxengasse, Ziellinie
    def _generatorlogik(self, n0: dict, boden) -> tuple:
        """Vollständige Rennlogik des Generators wie beim Neubau (``spiel_welt.logik_vorbereiten``), auf dem Boden des Originals."""
        from . import original_umbau as umbau, spiel_welt
        lg, plaetze, protokoll = spiel_welt.logik_vorbereiten(self.lg, self.zustand, boxen_korrektur_an=True, neue_ids=True)
        kn = np.asarray(umbau._haupt(n0)["position"], float)
        h = boden.hoehe(kn[:, (0, 2)], kn[:, 1], 3.0)
        self.knoten_hoehe = float(np.nanmedian(kn[:, 1] - h)) if np.isfinite(h).any() else 0.0
        ohne = umbau.auf_boden(lg["spielformate"], boden, self.knoten_hoehe)
        if ohne:
            self.log("Rennlogik: %d Punkte ohne Boden darunter behalten die Höhe des Generators" % ohne)
        self.bericht["schritte"]["generatorlogik"] = {k: protokoll.get(k) for k in ("bremsvorgaenge", "kurven_begrenzt", "anlauf_verlegt_m")}
        return lg, plaetze

    def _andersherum(self, n0: dict, generator: dict) -> dict:
        """Fahrlinie des Generators, Boxengasse des Originals rückwärts (oder die geänderte des Projekts)."""
        from . import original_umbau as umbau, spiel_welt
        n1 = generator["spielformate"]
        self.teil_alt = umbau.boxen_teil(n0)
        if self.v.box_neu and not self.boxen_bleiben:
            self.teil_neu = umbau.boxen_teil(n1)
            return copy.deepcopy(n1)
        self.teil_neu = umbau.boxen_umkehren(self.teil_alt)
        if self.v.box_neu:
            self.teil_neu = self._boxenteil(self.teil_neu, umbau.boxen_teil(n1))
        n1 = umbau.boxen_einsetzen(n1, self.teil_neu, log=self.log)
        if self.v.verlauf:                                   # die Volumen des Originals kennen den neuen Verlauf nicht
            spiel_welt.ts_an_boxenlinie_anpassen({"spielformate": n1})
        else:
            umbau.hauptvolumen_umkehren(n0, n1)
        return n1

    def _boxenteil(self, alt: dict, neu: dict) -> dict:
        """Boxengasse der Rennlogik: Bleiben die Boxen stehen, kommt nur das geänderte Ende vom Generator (``box_enden``)."""
        from . import original_umbau as umbau
        if not self.boxen_bleiben:
            return neu
        for ende, station in self.box_enden:
            try:
                alt = umbau.boxen_mischen(alt, neu, self._boxort(alt, station), ende)
            except ValueError as e:
                text = "The original track cannot be kept: %s" % e
                raise self.fehler(text)
        beginn, schluss = ("boxengasse." + k in self.v.angaben for k in ("limiter_start_m", "limiter_release_m"))
        return umbau.tempolimit_setzen(alt, neu, beginn, schluss) if beginn or schluss else alt

    def _boxort(self, teil: dict, station: float) -> np.ndarray:
        """Punkt der Boxenlinie neben einer Station der Strecke."""
        from .original_gelaende import _querlage
        from .original_start import Bahn
        b = Bahn(teil["linie"], False)
        q = np.arange(0.0, b.L, 2.0)
        p = b.punkt(q)
        s, _d = _querlage(self.linie, p, np.zeros(len(p)))
        return p[int(np.argmin(np.abs(np.mod(s - station + self.linie.L / 2, self.linie.L) - self.linie.L / 2)))]

    def _vp_runde(self) -> float:
        """Rundenzeit eines Bezugsautos in den KI-Daten (s)."""
        from ego import ki_daten
        r = next((r for r in self.a if r.resource_type == "VPTimes" and "/f1_2025_vehicle_package/ferrari/" in r.identifier),
                 next((r for r in self.a if r.resource_type == "VPTimes"), None))
        return float(ki_daten.ressourcen_lesen(r).vp_tabellen[0].saetze[0].zeiten[-1]) if r is not None else 0.0

    def _ki_andersherum(self, lg: dict) -> dict:
        from . import spiel_ki
        self.log("KI-Fahrdaten für die andere Richtung rechnen …")
        vorher = self._vp_runde()
        extra = {"vp_abtastung": self.args.ki_vp_abtastung} if getattr(self.args, "ki_vp_abtastung", None) else {}
        b = spiel_ki.ki_daten_anpassen(self.a, lg, vorlage=self.traeger_erp, modus="profil", profil_fahrzeug="f1_25_ki_portimao",
                                       bremsmodus="erweitern", **extra)
        nachher = self._vp_runde()
        return dict(b if isinstance(b, dict) else {}, zeitfaktor=round(nachher / vorher, 5) if vorher and nachher else 1.0)

    def _anlauf_an_kreuzung(self, n1: dict):
        """Zeitfahren: Beginnt der Anlauf nach dem Umrechnen an einer Brücke, rückt er weg (``kreuzung.anlauf_verlegen``)."""
        from . import kreuzung, original_umbau as umbau
        liste = kreuzung.kreuzungen(self.linie.ml, self.linie.ml.defn.param, self.linie.qp)
        if not liste:
            return
        h = umbau._haupt(n1)
        L, s0 = float(h["laenge_m"]), self._station(h["position"][0])
        liste = [dict(k, **{x: (float(k[x]) - s0) % self.linie.L * L / self.linie.L for x in ("s_oben", "s_unten")}) for k in liste]
        z = next((z for z in n1["TM"]["markup"] if z["Name"] == "rollingstart_tt" and z["SplineName"] == h["name"]), None)
        neu = z and kreuzung.anlauf_verlegen(liste, float(z["Start"]) * L, L)
        schub = (neu - float(z["Start"]) * L) / L if neu else 0.0
        if abs(schub) * L > 0.5:
            namen = {"rollingstart_tt", "ai_flying_lap_trigger"}
            for q in n1["TM"]["markup"]:
                if q["Name"] in namen and q["SplineName"] == h["name"]:
                    q["Start"], q["End"] = (round((float(q[k]) + schub) % 1.0, 6) for k in ("Start", "End"))
            self.log("Anlauf im Zeitfahren %.0f m weiter, weg von der Kreuzung" % (schub * L))

    def _station(self, p) -> float:
        """Station der Projektstrecke (m ab Ziellinie) an einem Ort der Spielwelt."""
        q = np.arange(0.0, self.linie.L, 1.0)
        c = self.linie.an(q)[0]
        return float(q[np.argmin((c[:, 0] - p[0]) ** 2 + (c[:, 2] - p[2]) ** 2 + 4.0 * (c[:, 1] - p[1]) ** 2)])

    def _umstellen(self, n0: dict, n1: dict, generator: Optional[dict], plaetze_neu: dict):
        """Fahrzeugplätze, Startampel, Bemalung, Garagen und Schilder zur umgestellten Rennlogik (``original_start``)."""
        from . import original_gelaende as og, original_rand, original_start as st, original_umbau as umbau, spiel_reste, spiel_welt, streckencode
        v, a, z = self.v, self.a, self.zustand
        b = self.bericht["schritte"]["umstellung"] = {"gegenrichtung": v.gegenrichtung, "box_neu": v.box_neu, "ziel_m": round(v.ziel_m, 1)}
        _r, pv, pt, pc, _x, _f = og._physik_lesen(a)
        alt, neu = st.Bahn(umbau._haupt(n0)["position"]), st.Bahn(umbau._haupt(n1)["position"])
        ver = st.Versetzer(alt, neu, self.boden, original_rand.Waende(pv, pt[np.isin(pc, og.BAUTEIL_CODES)]))
        ver.raender = st.raender(n1, neu)
        weg = umbau.boxen_teil(n1)
        ver.meiden = np.array([weg["abzweig"]] + [g["position"] for g in weg["tore"]] + [weg["einmuendung"]], float)
        _da, ml0, qp0 = original._querschnitte({**v.stand, "name": "x"})
        linie_alt = og.Linie(ml0, qp0, platzierung.VERSATZ)
        s_alt, s_neu = alt.meter(linie_alt.punkt([0.0], [0.0])[0]), neu.meter(self.linie.punkt([0.0], [0.0])[0])
        plaetze = st.plaetze_lesen(z)
        pole = plaetze[("gridslot", 1)][2]
        teile = st.startteile(a, z, pole)
        matrizen = {}                                        # (Art, Nummer) → neue Matrix
        # --- Startaufstellung
        if v.gegenrichtung or v.start_verlegt or v.start_neu:
            zusatz = 0.0
            if v.gegenrichtung and not v.start_verlegt:      # die Startbrücke bleibt stehen und muss vor der Pole liegen
                ampeln = [t for t in teile if t[4] == "start"] or [t for t in teile if t[4] == "bruecke"]
                vorn = [neu.weg(s_neu + alt.weg(s_alt, alt.meter(pole[3, :3])), neu.meter(t[3][3, :3])) for t in ampeln]
                if vorn:
                    zusatz = max(0.0, st.AMPEL_VOR_POLE_M - min(vorn))
            halb = {}
            for (art, i), (_k, _n, M) in plaetze.items():
                if art != "gridslot":
                    continue
                s = s_neu - zusatz + alt.weg(s_alt, alt.meter(M[3, :3]))
                _c, _nl, wl, wr, *_ = self.linie.an([self._station(neu.punkt([s])[0])])
                halb[i] = float(min(wl[0], -wr[0]))
                matrizen[(art, i)] = ver.platz(M, s_alt, s_neu - zusatz, spiegeln=v.gegenrichtung, halb=halb[i])
            if self.aufstellung_geaendert():
                self._aufstellung_aus_projekt(plaetze, matrizen, neu, zusatz)
            b.update(startplaetze=len(halb), zurueckgesetzt_m=round(zusatz, 1))
            q0, R0 = alt.rahmen(alt.meter(pole[3, :3]))
            q1, R1 = neu.rahmen(neu.meter(matrizen[("gridslot", 1)][3, :3]))
            linien = [(st._m4(R0, q0), st._m4(R1, q1), 0.0, 45.0)]
            if v.start_verlegt:
                linien.append((st._m4(*alt.rahmen(0.0)[::-1]), st._m4(*neu.rahmen(0.0)[::-1]), -4.0, 4.0))
            kennungen = [r.identifier for r in a.resources if r.resource_type == "TerrainRes" and "context=render" in r.identifier]
            b["bemalung"] = st.startfelder_versetzen(a, kennungen, [(plaetze[k][2], M) for k, M in sorted(matrizen.items()) if k[0] == "gridslot"],
                                                     linien, self.boden, float(np.median(list(halb.values()))), v.gegenrichtung)
            setzen = {}
            felder = [(plaetze[k][2], M) for k, M in sorted(matrizen.items()) if k[0] == "gridslot"]
            for kurz, uid, _name, M, art in teile:
                if art == "feld":
                    setzen.setdefault(kurz, {})[uid] = st.mit_platz(M, felder)
                elif v.start_verlegt or v.start_neu:
                    setzen.setdefault(kurz, {})[uid] = ver.versetzen(M, s_alt, s_neu, spiegeln=v.gegenrichtung, an_wand=art == "repeater")
                elif art == "start":                         # an der stehenden Brücke umgedreht
                    setzen.setdefault(kurz, {})[uid] = st._m4(st.Y180 @ M[:3, :3], M[3, :3])
                elif art == "repeater":
                    # auf derselben Straßenseite wie im Original; drüben liegt oft die Boxengasse (so macht es auch Zandvoort umgekehrt)
                    setzen.setdefault(kurz, {})[uid] = ver.versetzen(M, s_alt, s_neu - zusatz, spiegeln=True, an_wand=True)
            b["startteile"] = st.matrizen_setzen(a, z, setzen)
        # --- Boxen
        if v.box_neu and self.boxen_bleiben:
            if v.gegenrichtung:
                matrizen.update(st.boxen_umkehren(plaetze))
                b["garagen"] = st.garagen_tauschen(a, z, plaetze)
            b["tafeln"] = st.boxenlimit_tafeln(a, z, umbau.boxen_teil(n0), umbau.boxen_teil(n1), self.boden, v.gegenrichtung)
        elif v.box_neu:
            for (art, i), (kurz, name, _M) in plaetze.items():
                if art != "gridslot" and name in plaetze_neu.get(kurz, {}):
                    matrizen[(art, i)] = np.asarray(plaetze_neu[kurz][name], float).reshape(4, 4)
            self._plaetze_auf_boden(matrizen)
            protokoll = {}
            b["garagen"] = spiel_welt.garagen_versetzen(a, z, generator, protokoll)["layer"]
            b["reste"] = spiel_reste.boxen_versetzen(a, z, generator)
            b["tafeln"] = st.boxenlimit_tafeln(a, z, umbau.boxen_teil(n0), umbau.boxen_teil(n1), self.boden, v.gegenrichtung)
        elif v.gegenrichtung:
            matrizen.update(st.boxen_umkehren(plaetze))
            b["garagen"] = st.garagen_tauschen(a, z, plaetze)
            b["tafeln"] = st.boxenlimit_tafeln(a, z, self.teil_alt, self.teil_neu, self.boden, True)
        if v.gegenrichtung or v.box_neu and not self.boxen_bleiben:      # umgekehrt steht der Stand der ersten Box an der letzten, oft schon an der Mündung
            weg = umbau.boxen_teil(n1)
            weg = np.array([weg["abzweig"]] + [g["position"] for g in weg["tore"]] + [weg["einmuendung"]], float)
            b["staende"] = st.staende_freihalten(a, z, weg, [M[3, :3] for (art, _i), M in matrizen.items() if art == "pitbox"])
            if b["staende"]:
                self.log("Kommandostände neben die Fahrspur gerückt: %d" % b["staende"])
        # --- Schilder und Lichter
        if v.gegenrichtung or self.zonen_typen():
            b["zonenschilder"] = st.zonenschilder(a, z, n0, n1, ver, v.gegenrichtung)
        if v.gegenrichtung:
            b["postenlichter"] = st.postenlichter_umdrehen(a, z)
            tafeln = self._auf_boden(self.lg.get("bremsmarker") or [])
            weg = st.bremstafeln_alt(a, z)
            if tafeln:
                self.bericht["schritte"]["bremsmarker"] = spiel_welt.bremsmarker_setzen(a, z, tafeln)
                b["bremstafeln_entfernt"] = st.entfernen(a, z, weg)
            kurz = "animatedcharacters_pitboard"             # Anzeigetafeln der Teams zeigen in die alte Fahrtrichtung
            b["anzeigetafeln_entfernt"] = st.entfernen(a, z, {kurz: set(z.layer_uids.get(kurz, ()))})
        # --- schreiben: Plätze der Ebene vehicles mit der Rennlogik, die übrigen gleich
        je_ebene = {}
        for k, M in matrizen.items():
            kurz, name, _alt = plaetze[k]
            je_ebene.setdefault(kurz, {})[name] = [float(x) for x in np.asarray(M).ravel()]
        for p in n1["vehicles_layer"]["placements"] if not v.gegenrichtung and not v.box_neu else []:
            if p["name"] in je_ebene.get("vehicles", {}):
                p["matrix"] = je_ebene["vehicles"][p["name"]]
                p["position"] = p["matrix"][12:15]
        if v.gegenrichtung or v.box_neu:
            n1["vehicles_layer"]["placements"] = [
                dict(p, **({"matrix": je_ebene["vehicles"][p["name"]], "position": je_ebene["vehicles"][p["name"]][12:15]}
                           if p["name"] in je_ebene.get("vehicles", {}) else {})) for p in copy.deepcopy(n0["vehicles_layer"]["placements"])]
        b["plaetze"] = spiel_welt.platz_layer_setzen(a, z, je_ebene)
        # Boxenseite und Pole stehen auch in der Spieldatenbank
        s0, s1 = (streckencode.seitenwerte({"spielformate": n}) for n in (n0, n1))
        self.seiten = {k: s1[k] for k in s1 if s0[k] != s1[k]}
        self.log("Umgestellt: %d Fahrzeugplätze, %d Teile an Start und Ziel, %d Teile der Bemalung%s" % (
            len(matrizen), b.get("startteile", 0), (b.get("bemalung") or {}).get("inseln", 0),
            ", Startaufstellung %.0f m zurück hinter die Startbrücke" % b["zurueckgesetzt_m"] if b.get("zurueckgesetzt_m") else ""))

    def _aufstellung_aus_projekt(self, plaetze: dict, matrizen: dict, bahn, zusatz: float):
        """Geänderte Startaufstellung (Pole-Seite, Abstände): Plätze des Generators auf dem Boden des Originals."""
        from . import original_start as st, spiel_welt
        lg = spiel_welt.logik_platzieren(self.lg)
        neu = spiel_welt.plaetze_berechnen(lg, self.zustand, {})
        ver = st.Versetzer(bahn, bahn, self.boden)
        for (art, i), (kurz, name, M) in plaetze.items():
            q = neu.get(kurz, {}).get(name)
            if art == "gridslot" and q is not None:
                q = np.asarray(q, float).reshape(4, 4).copy()
                h, h0 = ver._hoehe(q[3, :3]), ver._hoehe(M[3, :3])
                q[3, 1] = h + (M[3, 1] - h0 if np.isfinite(h0) else 0.0) if np.isfinite(h) else q[3, 1]
                matrizen[(art, i)] = ver.platz(q, 0.0, -zusatz)

    def _plaetze_auf_boden(self, matrizen: dict):
        """Boxen- und Garagenplätze des Generators auf die gebaute Boxengasse: jede Garage so hoch wie ihre Box."""
        dy = {}
        for (art, i), M in matrizen.items():
            if art == "pitbox":
                h = float(self.boden.hoehe(M[None, 3, (0, 2)], M[None, 3, 1][0], 3.0)[0])
                dy[i] = h - M[3, 1] if np.isfinite(h) else 0.0
        for (art, i), M in matrizen.items():
            if art in ("pitbox", "f1garage", "pitgarage"):
                M[3, 1] += dy.get((i + 1) // 2 if art == "pitgarage" else i, 0.0)

    def _auf_boden(self, liste: List[dict]) -> List[dict]:
        """Einträge des Generators mit Lagematrix auf den Boden des Originals (Höhe über dem Gelände des Generators bleibt)."""
        from .original_gelaende import _querlage
        if not liste:
            return []
        P = np.array([platzierung.matrix(x["matrix"])[12:15] for x in liste], float)
        s, d = _querlage(self.linie, P, np.zeros(len(P)))
        y = self.linie.punkt(s, d)[:, 1]
        h = self.boden.hoehe(P[:, (0, 2)], y, 3.0)
        aus = []
        for x, dy in zip(liste, np.where(np.isfinite(h), h - y, 0.0)):
            x = copy.deepcopy(x)
            x["matrix"][13] = float(x["matrix"][13]) + float(dy)
            aus.append(x)
        return aus

    def minimap(self):
        """Minimap mit dem neuen Verlauf: im Kartenbild des Spiels wird nur das geänderte Stück ersetzt. Geht das nicht (gedrehte
        Karte), zeichnet ``spiel_minimap`` sie neu. Ohne Änderung am Verlauf bleibt sie die des Spiels."""
        from . import original_karten, spiel_minimap
        ordner = os.path.join(self.args.ausgabe_ordner, "minimap")
        os.makedirs(ordner, exist_ok=True)
        try:
            roh = self.minimap_roh
            alt = roh if isinstance(roh, dict) else json.loads(bytes(roh).decode("utf-8-sig"))
            try:
                if self.v.gegenrichtung or self.v.start_verlegt:         # Startstrich und Sektoren stehen im Kartenbild: neu zeichnen
                    raise original_karten.KartenFehler("start line moved")
                zahl = original_karten.minimap_nachfuehren(
                    self.a, alt, self.neu["linie_alt"], self.neu["linie"], [b for b in self.neu["ersetzer"].liste if b.seite is None],
                    self.v, original_karten._suchordner(self.spielordner), ordner)
                self.bericht["schritte"]["minimap"] = {"bilder": zahl, "art": "Abschnitt ersetzt"}
                self.log("Minimap: geändertes Stück in %d Kartenbildern ersetzt" % zahl)
                return
            except (ValueError, OSError) as e:               # KartenFehler ist ein ValueError
                self.log("Minimap wird neu gezeichnet: %s" % e)
            v = np.asarray(platzierung.VERSATZ, float)
            haupt = next(s for s in self.n1["TrackSpace"]["splines"] if s["closed"])
            name = haupt["name"]
            pfad = os.path.join(ordner, "logik.json")
            with open(pfad, "w", encoding="utf-8") as f:
                json.dump({"koordinatensystem": "y_oben_rechtshaendig", "spielformate": {
                    "TrackSpace": {"splines": [dict(haupt, name="maintrack", position=(np.asarray(haupt["position"], float) - v).tolist())]},
                    "TM": {"markup": [dict(z, SplineName="maintrack") for z in self.n1["TM"]["markup"] if z["SplineName"] == name]}}}, f)
            vorlage = {"dimensions": 1024.0, "padding": 20.0, "rotation": 0.0, "schema_version": 1, "zoom_factor": 1.0,
                       **{g: {"resources": dict(alt[g]["resources"])} for g in ("textures", "textures_om_xm")}}
            erg = spiel_minimap.minimap_einsetzen(self.a, pfad, ausgabe=ordner, code=self.zustand.code, minimap_vorlage=vorlage)
        except (KeyError, TypeError, ValueError) as e:
            text = "The minimap still shows the original layout: %s" % e
            self.warnung(text)
            return
        self.minimap_json = erg["minimap_json"]
        self.bericht["schritte"]["minimap"] = {"bilder": erg["bericht"]["anzahl_bilder"], "art": "neu gezeichnet"}
        self.log("Minimap mit dem neuen Verlauf gezeichnet (%d Bilder)" % erg["bericht"]["anzahl_bilder"])

    def _logik_pruefen(self, n0, n1):
        """Prüfregeln der Rennlogik: Es zählt nur, was das Original nicht selbst schon hat (gleiche Meldung, andere Zahlen: Mit der
        Rundenlänge verschieben sich alle Fortschritte)."""
        if self.args.pruefregeln == "aus":
            return
        from . import pruefregeln

        def lauf(x):
            # ohne Vergleich der Zeitfahrzonen in Metern: Sie bleiben an ihrem Ort, eine längere Kurve davor ändert nur die Meter
            lg = {"spielformate": x, "fertig": True, "laenge_m": next(s["laenge_m"] for s in x["TrackSpace"]["splines"] if s["closed"])}
            return pruefregeln.logik_pruefen(lg, vorlage_zeitfahr_m=False,
                                             bremslinien_ids={int(q["id"]) for q in x["AISplineData"]["brake_lines"]})
        b = lauf(n1)
        self.regeln = dict(b, meldungen=neue_meldungen(lauf(n0)["meldungen"], b["meldungen"]))

    # ------------------------------------------------------------------------------------------ Licht, Karten
    def licht_und_karten(self):
        from . import original_karten, spiel_welt
        neue = [uid for (k, _n, _t, _p, m, uid) in spiel_welt.welt_positionen(self.a, self.zustand.code)
                if m and uid not in self.zustand.layer_uids.get(k, set())]
        schritte = self.bericht["schritte"]
        if self.neu is None:
            if neue:
                schritte["licht"] = {"neue_objekte": original_karten.lichtkarte_ergaenzen(self.a, neue)}
            return
        er = self.neu["ersetzer"]
        schritte["licht"] = original_karten.ao_aufhellen(self.a, (er.gebiet, er.alt), self.neu["weltbild"], neue, self.log)
        schritte["weltkarten"] = original_karten.bodenkarten(self.a, ergebnis=self.neu, spielordner=self.spielordner, log=self.log)
        if self.info and not self.v.gegenrichtung:
            schritte["trackinfo"] = original_karten.gummispur(
                self.a, stuecke=[dict(x, linie=self._spur(x["bereich"])) for x in self.neu["stuecke"]], profil=self.zustand.profil,
                spielordner=self.spielordner, log=self.log)

    def _spur(self, b):
        """Funktion Anteil im Stück → (Querlage der Ideallinie 0 links … 1 rechts, Fahrbahnbreite) aus den neuen KI-Toren."""
        from .original_gelaende import _querlage, rel
        l = self.neu["linie"]
        P = np.array([e["tor"]["position"] for e in self.verbinder.liste], float)
        s, d = _querlage(l, P, np.zeros(len(P)))
        r = rel(s, b.von, l.L, 60.0)
        m = (r > -59.0) & (r < b.laenge + 59.0)
        o = np.argsort(r[m])
        r, d, s = r[m][o], d[m][o], s[m][o]
        _c, _n, wl, wr, _bl, _br, _st = l.an(s)
        quer, breite = (wl - d) / np.maximum(wl - wr, 1.0), wl - wr
        return lambda t: (np.interp(np.asarray(t) * b.laenge, r, quer), np.interp(np.asarray(t) * b.laenge, r, breite))

    # ------------------------------------------------------------------------------------------ Texturen, Menü
    def oberflaechen(self):
        """Fahrbahnoberfläche, Reifenspuren und Randsteinfarbe tauschen nur Texturen und wirken deshalb auch am Original."""
        from . import asphalt_vorlagen, randstein_farbe
        a, geo = self.args, {"mipmaps": []}
        code, asphalt, skid = self.zustand.code, getattr(a, "asphalt_vorlage", None), getattr(a, "skid_vorlage", None)
        try:
            if asphalt and asphalt != "traeger":
                geo["asphalt_vorlage"] = asphalt_vorlagen.einsetzen(self.a, asphalt, code=code,
                                                                    farbton=getattr(a, "asphalt_farbton", None) or "neutral")
                geo["mipmaps"] += list(geo["asphalt_vorlage"].get("mipmaps") or [])
                self.log("Fahrbahnoberfläche %s eingesetzt" % asphalt)
            if skid and skid != "traeger":
                geo["skid_vorlage"] = asphalt_vorlagen.skid_einsetzen(self.a, skid, code=code)
                geo["mipmaps"] += list(geo["skid_vorlage"].get("mipmaps") or [])
                if geo["skid_vorlage"].get("warnung"):
                    self.warnung(geo["skid_vorlage"]["warnung"])
        except asphalt_vorlagen.VorlagenFehler as e:
            raise self.fehler(str(e))
        farbe = str((self.d.get("randstein") or {}).get("farbe") or "rot")
        if farbe != "rot":
            try:
                geo["randstein_farbe"] = randstein_farbe.einsetzen(self.a, a.traeger, farbe, profil=self.zustand.profil)
            except randstein_farbe.RandsteinFarbeFehler as e:
                text = "Kerb colour %s not applied, the kerbs keep the colour of the base package: %s" % (farbe, e)
                self.warnung(text)
        self.geo = geo
        self.bericht["schritte"]["fahrbahn"] = {k: {q: w for q, w in x.items() if q != "mipmaps"} if isinstance(x, dict) else x
                                                for k, x in geo.items() if k != "mipmaps"}

    def menue(self):
        """Vorschaubilder bleiben die des Originals (die Minimap zeichnet ``minimap``); eigene Ladebilder und Flagge kommen dazu."""
        a = self.args
        if getattr(a, "ladebilder", None):
            from . import ui_bilder
            self.bericht["schritte"]["ladebilder"] = ui_bilder.ladebilder_einsetzen(self.a, self.zustand.code, a.ladebilder)
        if a.flagge:
            from . import spiel_flagge
            self.log("Flagge einsetzen: %s …" % a.flagge)
            self.bericht["schritte"]["flagge"] = {"bild": os.path.abspath(a.flagge), "texturen": [
                t["kennung"] for t in spiel_flagge.flagge_einsetzen(self.a, a.flagge)]}

    # ------------------------------------------------------------------------------------------ Umgebung, Welt
    def umgebung(self):
        a = self.args
        if self.umg_daten is None:
            return
        from . import umgebung as umg
        try:
            katalog = None
            if self.umg_daten["objekte"]:
                try:
                    katalog = umg.katalog(protokoll=self.log)
                except umg.UmgebungFehler as e:
                    self.log("Hinweis: Katalog nicht verfügbar (%s)" % e)
            self.log("Umgebung: %d Objekte aus %s …" % (len(self.umg_daten["objekte"]), a.umgebung))
            self.umg_bericht = umg.einsetzen(self.a, self.umg_daten, code=self.zustand.code, versatz=platzierung.VERSATZ,
                                             katalog_daten=katalog, protokoll=self.log,
                                             projekt=getattr(a, "modelle_projekt", None) or os.path.dirname(a.umgebung))
        except umg.UmgebungFehler as e:
            raise self.fehler("Umgebung: %s" % e)
        b = {k: v for k, v in self.umg_bericht.items() if k not in ("mipmaps", "kategorien_je_id")}
        b.update(datei=a.umgebung, mipmaps=len(self.umg_bericht["mipmaps"]))
        self.bericht["schritte"]["umgebung"] = b
        if self.umg_bericht["gesetzt"]:
            self.log("Umgebung: %d gesetzt (%s), %d übersprungen" % (b["gesetzt"], ", ".join(
                "%s %d" % kv for kv in b["je_layer"].items()), len(b["uebersprungen"])))

    def welt(self):
        a = self.args
        if getattr(a, "zuschauer", "aus") == "modell" and self.umg_bericht and self.umg_bericht["gesetzt"]:
            from . import spiel_zuschauer, umgebung
            if self.spielordner is None:
                raise self.fehler("Set the F1 25 game folder to build stock grandstand crowds.")
            self.bericht["schritte"]["zuschauer"] = b = spiel_zuschauer.einsetzen(
                self.a, self.zustand.code, os.path.join(self.spielordner, umgebung.TRACKS_REL), anhaengen=True)
            for modell in b["unmatched"]:
                text = "No stock seating layout found for %s" % modell
                self.warnung(text)

    # ------------------------------------------------------------------------------------------ Renndaten, Prüfung
    def logik_fuer_renndaten(self):
        """Ohne Swofty Launcher: Länge, Kurven und Renndaten aus der nachgerechneten Strecke (Generator)."""
        if not self.args.renndaten:
            return None
        if self.lg is None:
            self.phase("generator")
            _npz, pfad = self.generator(self.args)
            with open(pfad, encoding="utf-8") as f:
                self.lg = json.load(f)
        return self.lg

    def renndaten(self, zusatz: dict) -> dict:
        """Renndaten der Originalstrecke, angepasst an die geänderte Runde und das Tempolimit des Projekts."""
        v = [float((x.get("boxengasse") or {}).get("tempolimit_kmh") or 80.0) for x in (original.stand(self.d), self.d)]
        box = 0.0
        if v[0] != v[1]:                                     # Strecke unter dem Limit: Die Boxenlinie des Spiels beginnt weit davor
            o = self.zustand.schreiber.original
            z = next((z for z in o.zonen if z.typ == "pit_lim_on"), None)
            linie = next(s for s in o.splines.values() if not s.geschlossen)
            box = (float(z.ende) - float(z.start)) % 1.0 * linie.laenge if z is not None else 300.0
        k = (self.info or {}).get("kurven") or {}
        zusatz = seiten_setzen(zusatz, self.seiten)
        return renndaten_anpassen(zusatz, laenge=(self.info or {}).get("laenge_m", 0.0) / (self.info or {}).get("laenge_alt_m", 1.0) or 1.0,
                                  zeit=(self.ki or {}).get("zeitfaktor", 1.0), kurven_mehr=k.get("neu", 0) - k.get("entfernt", 0),
                                  tempolimit=v if v[0] != v[1] else None, box_m=box)

    def pruefen(self, erp_pfad: str, m: List[dict]) -> set:
        geprueft = set()
        if getattr(self, "regeln", None) is not None:
            m += self.regeln["meldungen"]
            geprueft |= set(self.regeln["geprueft"])
        if self.umg_bericht is not None:
            from . import umgebung as umg
            geprueft |= umg.bau_bewerten(self.umg_bericht, m)
        return geprueft


def seiten_setzen(zusatz: dict, seiten: dict) -> dict:
    """Boxen- und Pole-Seite in den Werten der Spieldatenbank ersetzen (umgekehrte Richtung, Boxengasse auf der anderen Seite)."""
    if not seiten:
        return zusatz
    text = lambda w: "True" if w is True else "False" if w is False else str(w)                                     # noqa: E731
    return dict(zusatz, track_overrides=[e for e in zusatz["track_overrides"] if e["path"] not in seiten]
                + [{"path": k, "value": text(w)} for k, w in seiten.items()])


def renndaten_anpassen(zusatz: dict, *, laenge: float = 1.0, zeit: float = 1.0, kurven_mehr: int = 0, tempolimit=None,
                       box_m: float = 0.0) -> dict:
    """Werte der Spieldatenbank (``spieltraeger.db_overrides``) auf eine geänderte Runde umrechnen: ``laenge`` und ``zeit`` als
    Faktoren gegenüber dem Original, ``tempolimit`` (alt, neu) in km/h mit der Länge der Boxengasse ``box_m``."""
    import re
    if laenge == 1.0 and zeit == 1.0 and not kurven_mehr and not tempolimit:
        return zusatz
    aus = copy.deepcopy(zusatz)
    f, z = float(laenge), float(zeit)
    zahl = lambda w: float(str(w).split(",")[0])             # noqa: E731
    text = lambda w: ("%.3f" % w).rstrip("0").rstrip(".")    # noqa: E731
    runden = {}                                              # Datensatz → Verhältnis der Rundenzahlen

    def liste(w, k, stellen="%.4f"):
        return ",".join(stellen % (float(x) * k) for x in str(w).split(","))
    for e in aus["overrides"]:
        if e["path"].endswith("number_of_laps"):
            alt = [int(float(x)) for x in str(e["value"]).split(",")]
            neu = [max(1, int(round(x / f))) if x > 0 else x for x in alt]       # 0: diese Rennart gibt es in dem Datensatz nicht
            e["value"] = ",".join(map(str, neu))
            for d in e["datasets"]:
                runden[d] = max(neu) / max(max(alt), 1)
    zeitverlust = box_m * 3.6 * (1.0 / tempolimit[1] - 1.0 / tempolimit[0]) if tempolimit else 0.0
    for e in aus["overrides"]:
        p = e["path"]
        if p.endswith("fuel_burn_per_lap") or re.search(r"TrackFuelSettings.*\.(laps_\d+|full|one_shot|short)$", p):
            e["value"] = text(zahl(e["value"]) * f)
        elif re.search(r"TrackFuelSettings.*\.percent_\d+$", p):
            alt = zahl(e["value"])                           # mehr als 110 kg erlaubt das Reglement nicht
            e["value"] = text(min(alt * f * runden.get(e["datasets"][0], 1.0), max(alt, LADUNG_MAX_KG)))
        elif tempolimit and p.endswith("pitSpeedLimit"):
            e["value"] = text(tempolimit[1])
        elif tempolimit and re.search(r"pitStopTime_(Dry|Wet)$", p):
            e["value"] = text(max(zahl(e["value"]) + zeitverlust, 10.0))
    for e in aus["track_overrides"]:
        p = e["path"]
        if p.startswith("ai_track_difficulties.") and p.endswith(".time") and zahl(e["value"]) != 120.0:    # 120: Platzhalter
            e["value"] = liste(e["value"], z)
        elif p == "fuel_burn_per_lap":
            e["value"] = text(zahl(e["value"]) * f)
        elif p == "lb_min_time":
            e["value"] = text(zahl(e["value"]) * z)
        elif p == "length_metres":
            e["value"] = "%.0f" % (zahl(e["value"]) * f)
        elif p == "numberOfCorners" and kurven_mehr:
            e["value"] = "%.0f" % max(1.0, zahl(e["value"]) + kurven_mehr)
    return aus


def bericht_md(b: dict, pfad: str, log=print):
    pr = b["pruefungen"]["haupt"]
    o = b["original"]
    z = ["# Bau mit erhaltenem Original", "",
         "Erzeugt von `neue_strecke_tool.py bauen` am %s (%d s). Definition `%s`, Versatz %s." % (
             b["zeitpunkt"], b["sekunden"], str(b.get("definition", "?")).replace("\\", "/"), tuple(b.get("versatz", ()))), ""]
    if b["warnungen"]:
        z += ["## Warnungen", ""] + ["- %s" % w for w in b["warnungen"]] + [""]
    z += ["## Änderungen gegenüber dem Original", ""]
    if o["unveraendert"]:
        z += ["Keine: Gelände, Fahrphysik, Objekte, Licht, Rennlogik und KI-Daten sind die der Spielstrecke.", ""]
    else:
        z += ["| Teil | Bereich |", "|---|---|"]
        for name, titel in (("verlauf", "Verlauf"), ("links", "Seitenraum links"), ("rechts", "Seitenraum rechts")):
            z += ["| %s | %s–%s m |" % (titel, _m(x["von"]), _m(x["bis"])) for x in o[name]]
        z += ["| Fahrtrichtung | umgekehrt |"] if o.get("gegenrichtung") else []
        z += ["| Ziellinie | %+.0f m |" % o["ziel_m"]] if o.get("start_verlegt") else []
        z += ["| Boxengasse | nach dem Projekt neu |"] if o.get("box_neu") else []
        z += ["| Angabe | %s |" % x for x in o["angaben"]] + [""]
        g = ((b.get("schritte") or {}).get("geometrie") or {}).get("gelaende") or {}
        if "offener_rand_m" in g:
            z += ["Auslauf und Barrieren des Originals bleiben neben den neuen Stücken auf %s m stehen, sonst gibt es dort neue Barrieren."
                  % _m(g["offener_rand_m"]), ""]
    z += ["## Ergebnis", "", "| Prüfung | Ergebnis |", "|---|---|",
          "| Ressourcen / MD5 falsch / lückenlos | %d / %d / %s |" % (pr["ressourcen"], len(pr["md5_falsch"]),
                                                                    "ja" if pr["lueckenlos"] else "nein"),
          "| Unverändert übernommen / geändert / neu | %d / %d / %d |" % (
              pr["ressourcen"] - pr["vergleich"]["daten"] - pr["vergleich"]["nur_b"], pr["vergleich"]["daten"], pr["vergleich"]["nur_b"]),
          "| Geänderte Ressourcen (Typen) | %s |" % (", ".join("%s %d" % kv for kv in pr["geaendert_typen"].items()) or "keine")]
    for name, p in b.get("pakete", {}).items():
        z.append("| Paket `%s` (%.2f GB) | %d Prüfungen, %d Fehler |" % (p["pfad"], p["groesse"] / 1e9, len(p["pruefung"]), p["fehler"]))
    if b.get("renndaten"):
        z.append("| Renndaten | %s |" % b["renndaten"])
    with open(pfad, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(z) + "\n")
    log("Bericht: %s" % pfad)
