"""Umgebung (Bäume, Büsche, Gebäude …): Projektdatei ``umgebung.json``, Streuen und Abstand zur Strecke.

Reine Logik ohne Qt und ohne Werkzeugkasten. Das Dateiformat steht im Vertrag
``docs/zwischenstand/umgebung_vertrag.md`` (Abschnitt 1); Koordinaten sind Definitionskoordinaten wie die
Kontrollpunkte. Der Bau selbst (Instanzen, Layer, Ressourcen) gehört dem Werkzeugkasten; hier entsteht nur die
Planung im Editor.
"""

from __future__ import annotations

import copy
import json
import math
import random
import re

import numpy as np

from .i18n import N_, tr

SCHEMA = 1
DATEI = "umgebung.json"
#: Reihenfolge der Schlüssel beim Schreiben (unbekannte Schlüssel folgen danach)
KOPF_SCHLUESSEL = ("schema", "bodenbewuchs", "gelaende", "vorderseiten", "objekte")
OBJEKT_SCHLUESSEL = ("id", "modell", "x", "z", "hoehe_m", "drehung_grad", "skala", "gruppe", "boden", "ueber_fahrbahn")
#: Bodenbezug je Objekt (optionales Feld ``boden``, wie ``strecke.umgebung.BODEN_MODI``): ``auto`` = Grundriss auf den
#: tiefsten Bodenpunkt, Geometrie über dem Ursprung mit der Unterkante; ``ursprung`` = Modellursprung auf den Boden
#: (bis 14.11.2026); ``unterkante`` = Unterkante der AABB immer auf den Boden. Siehe docs/mapeditor/objekte_ausrichtung.md
#: ``fundament`` (20.11.2026): der Bau ebnet das Gelände unter dem Grundriss auf die höchste Stelle ein (Objekte am Hang)
#: ``absolut`` (23.12.2026): ``hoehe_m`` ist die Höhe selbst (Höhenbezug der Strecke), unabhängig vom Boden
BODEN_MODI = ("auto", "ursprung", "unterkante", "fundament", "absolut")
BODEN_NAMEN = {"auto": N_("Automatic (lowest point)"), "ursprung": N_("Model origin"),
               "unterkante": N_("Bottom of the model"), "fundament": N_("Foundation"), "absolut": N_("Fixed height")}
#: Große Kacheln (importierte Kulisse) zeichnet die Karte ab diesem Radius nur als Umriss
KACHEL_RADIUS_M = 40.0


def ist_kachel(objekt, radius_m):
    """Importierte Kulissenkachel: ein Modell mit vielen Gebäuden in fester Höhe, das die Strecke überdecken darf."""
    return objekt.get("boden") == "absolut" and bool(objekt.get("ueber_fahrbahn")) and radius_m >= KACHEL_RADIUS_M


def objekt_hoehe(objekt, boden_hoehe):
    """Höhe des Modellursprungs in der 3D-Ansicht: Boden an der Stelle + ``hoehe_m``, in fester Höhe nur ``hoehe_m``."""
    h = float(objekt.get("hoehe_m", 0.0))
    if objekt.get("boden") == "absolut" or boden_hoehe is None:
        return h
    return float(boden_hoehe(objekt["x"], objekt["z"])) + h


#: Herkunft der Vorderseite: Projekt (umgebung.json → vorderseiten), Originalstrecken, Annahme aus dem Grundriss
VORNE_QUELLEN = {"projekt": N_("set in this project"), "spiel": N_("from the game's tracks"),
                 "annahme": N_("assumed (long side)")}
SKALA_MIN, SKALA_MAX = 0.2, 5.0
#: weit gefasst, weil ``hoehe_m`` in fester Höhe (``boden: absolut``) die Höhe selbst ist und Strecken über 100 m Höhenunterschied haben
HOEHE_MIN, HOEHE_MAX = -500.0, 1500.0
#: Grenze der Hinweisregel UMG_VIELE (UM-05)
VIELE_OBJEKTE = 3000
#: Streuen: so viele Objekte höchstens je Vorgang (Schutz vor versehentlich riesigen Flächen)
MAX_STREUUNG = 10000
#: Standard-Mindestabstand zur Fahrbahn: hinter der Mauer (Vorgabe des Auftrags)
STANDARD_ABSTAND_FAHRBAHN = 15.0
#: Loch des Außenterrains in Weltkoordinaten (Vertrag Regel UMG_AUSSERHALB): x −920…1128, z −1008…1040
WELT_X = (-920.0, 1128.0)
WELT_Z = (-1008.0, 1040.0)
#: Rand, den das Streuen zum Außenterrain-Loch einhält
WELT_RAND = 5.0
#: Garagengebäude hinter der Boxengasse (Schätzung, der Bau legt sie nach Boxenparametern an)
BOXEN_ZUSATZ_M = 15.0

#: Geländeformen (Vertrag Abschnitt 1a): ``huegel`` in der Grundfläche (sichtbar und Fahrphysik, negativ = Senke),
#: ``berge`` im Außenterrain außerhalb des Streckenbereichs (nur sichtbar). Grenzen wie im Werkzeugkasten.
FORM_ARTEN = ("huegel", "berge")
FORM_SCHLUESSEL = ("id", "x", "z", "hoehe_m", "radius_m")
FORM_GRENZEN = {"huegel": {"hoehe_m": (-60.0, 200.0), "radius_m": (30.0, 800.0)},
                "berge": {"hoehe_m": (10.0, 2000.0), "radius_m": (100.0, 5000.0)}}
FORM_STANDARD = {"huegel": {"hoehe_m": 40.0, "radius_m": 200.0}, "berge": {"hoehe_m": 400.0, "radius_m": 450.0}}
FORM_PRAEFIX = {"huegel": "h", "berge": "b"}
FORM_NAMEN = {"huegel": N_("Hill"), "berge": N_("Mountain")}
#: Berge: Mitte höchstens so weit von der Mitte des Streckenbereichs (Regel UMG_BERG_LAGE)
BERG_ENTFERNUNG_MAX = 12000.0
#: Berge: Lochrand bleibt fest (10 m), Übergang 150 m (Regel UMG_BERG_RAND)
BERG_RAND_M = 160.0

KATEGORIEN = ("tribuene", "baum", "busch", "palme", "gebaeude", "zelt", "moebel", "flagge", "licht", "sonstiges")
KATEGORIE_NAMEN = {"tribuene": N_("Grandstands"), "baum": N_("Trees"), "busch": N_("Bushes"), "palme": N_("Palms"), "gebaeude": N_("Buildings"),
                   "zelt": N_("Tents"), "moebel": N_("Furniture"), "flagge": N_("Flags"), "licht": N_("Lights"),
                   "sonstiges": N_("Other")}
KATEGORIE_FARBEN = {"tribuene": "#67D9F5", "baum": "#4CAF50", "busch": "#9CCC65", "palme": "#26C6A0", "gebaeude": "#C8B08A", "zelt": "#EF6F6C",
                    "moebel": "#BA68C8", "flagge": "#FFB74D", "licht": "#FFE45C", "sonstiges": "#90A4AE"}
UNBEKANNT_FARBE = "#8D9BA9"
UNBEKANNT_RADIUS_M = 3.0


# ------------------------------------------------------------------ Datei
def neu(bodenbewuchs=True):
    """Leere Umgebungsdatei (Bodenbewuchs ist bei neuen Dateien an)."""
    return {"schema": SCHEMA, "bodenbewuchs": bool(bodenbewuchs), "objekte": []}


def _zahl(wert, name, standard=None):
    if wert is None and standard is not None:
        return float(standard)
    if isinstance(wert, bool) or not isinstance(wert, (int, float)) or not math.isfinite(wert):
        raise ValueError(tr("{name}: a number is expected", name=name))
    return float(wert)


def normalisiere_objekt(objekt):
    """Ein Objekt mit Standardwerten; unbekannte Schlüssel bleiben erhalten (``ValueError`` bei ungültigen Werten)."""
    if not isinstance(objekt, dict):
        raise ValueError(tr("Object: an entry is expected"))
    ergebnis = dict(objekt)
    if not isinstance(objekt.get("id"), str) or not objekt["id"]:
        raise ValueError(tr("Object: id (text) is missing"))
    if not isinstance(objekt.get("modell"), str) or not objekt["modell"]:
        raise ValueError(tr("Object {id}: modell is missing", id=objekt["id"]))
    ergebnis["x"] = _zahl(objekt.get("x"), "x")
    ergebnis["z"] = _zahl(objekt.get("z"), "z")
    ergebnis["hoehe_m"] = _zahl(objekt.get("hoehe_m"), "hoehe_m", 0.0)
    ergebnis["drehung_grad"] = _zahl(objekt.get("drehung_grad"), "drehung_grad", 0.0)
    ergebnis["skala"] = _zahl(objekt.get("skala"), "skala", 1.0)
    gruppe = objekt.get("gruppe", "")
    ergebnis["gruppe"] = "" if gruppe is None else str(gruppe)
    if "boden" in objekt and objekt["boden"] not in BODEN_MODI:
        raise ValueError(tr("Object {id}: boden must be one of {werte}", id=objekt["id"], werte=", ".join(BODEN_MODI)))
    if "ueber_fahrbahn" in objekt:     # Tor/Brücke über der Bahn, gewollt (20.11.2026)
        if not isinstance(objekt["ueber_fahrbahn"], bool):
            raise ValueError(tr("Object {id}: ueber_fahrbahn must be true or false", id=objekt["id"]))
        if not objekt["ueber_fahrbahn"]:
            ergebnis.pop("ueber_fahrbahn")
    return ergebnis


def normalisieren(daten):
    """Standardwerte setzen, Typen prüfen; unbekannte Schlüssel bleiben (``ValueError`` bei ungültigen Daten)."""
    if not isinstance(daten, dict):
        raise ValueError(tr("umgebung.json: a JSON object is expected"))
    if daten.get("schema", SCHEMA) != SCHEMA:
        raise ValueError(tr("umgebung.json: unknown version {fassung}", fassung=daten.get("schema")))
    ergebnis = dict(daten)
    ergebnis["schema"] = SCHEMA
    ergebnis["bodenbewuchs"] = bool(daten.get("bodenbewuchs", True))
    objekte = daten.get("objekte", [])
    if not isinstance(objekte, list):
        raise ValueError(tr("{name}: a list is expected", name="objekte"))
    ergebnis["objekte"] = [normalisiere_objekt(o) for o in objekte]
    ids = [o["id"] for o in ergebnis["objekte"]]
    if "gelaende" in daten:
        gelaende = daten["gelaende"]
        if not isinstance(gelaende, dict):
            raise ValueError(tr("{name}: an entry is expected", name="gelaende"))
        gelaende = dict(gelaende)
        for art in FORM_ARTEN:
            liste = gelaende.get(art, [])
            if not isinstance(liste, list):
                raise ValueError(tr("{name}: a list is expected", name="gelaende." + art))
            gelaende[art] = [normalisiere_form(art, f) for f in liste]
            ids += [f["id"] for f in gelaende[art]]
        ergebnis["gelaende"] = gelaende
    if len(set(ids)) != len(ids):
        raise ValueError(tr("objekte: every id may occur only once"))
    if "vorderseiten" in daten:
        vs = daten["vorderseiten"]
        if not isinstance(vs, dict):
            raise ValueError(tr("{name}: an entry is expected", name="vorderseiten"))
        ergebnis["vorderseiten"] = {str(m): _zahl(w, f"vorderseiten {m}") % 360.0 for m, w in vs.items()}
    return ergebnis


def normalisiere_form(art, form):
    """Hügel oder Berg mit geprüften Werten (``ValueError`` bei Fehlern); unbekannte Schlüssel bleiben."""
    if not isinstance(form, dict) or not isinstance(form.get("id"), str) or not form["id"]:
        raise ValueError(tr("{name}: an entry with an id is expected", name="gelaende." + art))
    ergebnis = dict(form)
    for feld in ("x", "z", "hoehe_m", "radius_m"):
        ergebnis[feld] = _zahl(form.get(feld), feld)
    for feld, (unten, oben) in FORM_GRENZEN[art].items():
        if not unten <= ergebnis[feld] <= oben:
            raise ValueError(tr("{id}: {feld} {wert} is outside {unten}…{oben}", id=form["id"], feld=feld,
                                wert="%g" % ergebnis[feld], unten="%g" % unten, oben="%g" % oben))
    return ergebnis


def geordnet(daten):
    """Kopie mit fester Schlüsselreihenfolge (Kopf, Objekte; unbekannte Schlüssel zuletzt)."""
    ergebnis = {k: daten[k] for k in KOPF_SCHLUESSEL if k in daten}
    ergebnis.update({k: v for k, v in daten.items() if k not in ergebnis})
    ergebnis["objekte"] = [
        {**{k: o[k] for k in OBJEKT_SCHLUESSEL if k in o}, **{k: v for k, v in o.items() if k not in OBJEKT_SCHLUESSEL}}
        for o in daten.get("objekte", [])]
    if "gelaende" in daten:
        gelaende = {art: daten["gelaende"][art] for art in FORM_ARTEN if art in daten["gelaende"]}
        gelaende.update({k: v for k, v in daten["gelaende"].items() if k not in gelaende})
        for art in FORM_ARTEN:
            if art in gelaende:
                gelaende[art] = [{**{k: f[k] for k in FORM_SCHLUESSEL if k in f},
                                  **{k: v for k, v in f.items() if k not in FORM_SCHLUESSEL}} for f in gelaende[art]]
        ergebnis["gelaende"] = gelaende
    return ergebnis


def als_text(daten):
    """UTF-8-Text der Datei: Einrückung 2, feste Schlüsselreihenfolge, Zeilenende ``\\n``."""
    return json.dumps(geordnet(daten), ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def lade_text(text):
    """Text einer ``umgebung.json`` lesen und normalisieren (``ValueError`` bei Fehlern)."""
    try:
        return normalisieren(json.loads(text.lstrip("﻿")))
    except json.JSONDecodeError as fehler:
        raise ValueError(tr("umgebung.json: not valid JSON ({fehler})", fehler=fehler)) from fehler


# ------------------------------------------------------------------ Objekte
def naechste_ids(vorhanden, anzahl=1):
    """``anzahl`` freie Kennungen ``o<n>`` (fortlaufend nach der höchsten vorhandenen Nummer)."""
    belegt = set(vorhanden)
    hoechste = max((int(m.group(1)) for k in belegt if (m := re.fullmatch(r"o(\d+)", k))), default=0)
    ergebnis = []
    while len(ergebnis) < anzahl:
        hoechste += 1
        if f"o{hoechste}" not in belegt:
            ergebnis.append(f"o{hoechste}")
    return ergebnis


def neues_objekt(vorhanden_ids, modell, x, z, hoehe_m=0.0, drehung_grad=0.0, skala=1.0, gruppe=""):
    kennung = naechste_ids(vorhanden_ids)[0]
    return {"id": kennung, "modell": modell, "x": round(float(x), 2), "z": round(float(z), 2),
            "hoehe_m": round(float(hoehe_m), 2), "drehung_grad": round(float(drehung_grad) % 360.0, 1),
            "skala": round(min(max(float(skala), SKALA_MIN), SKALA_MAX), 2), "gruppe": gruppe}


def formen(daten):
    """Alle Geländeformen als Liste ``(art, form)`` (Hügel zuerst)."""
    gelaende = (daten or {}).get("gelaende") or {}
    return [(art, f) for art in FORM_ARTEN for f in gelaende.get(art, [])]


def alle_ids(daten):
    """Kennungen aller Objekte und Geländeformen (gemeinsamer Namensraum)."""
    return {o["id"] for o in (daten or {}).get("objekte", [])} | {f["id"] for _, f in formen(daten)}


def neue_form(vorhanden_ids, art, x, z, hoehe_m=None, radius_m=None):
    """Neuer Hügel (Kennung ``h<n>``) bzw. Berg (``b<n>``); Werte auf die Grenzen begrenzt."""
    praefix = FORM_PRAEFIX[art]
    belegt = set(vorhanden_ids)
    n = max((int(m.group(1)) for k in belegt if (m := re.fullmatch(praefix + r"(\d+)", k))), default=0) + 1
    while f"{praefix}{n}" in belegt:
        n += 1
    return {"id": f"{praefix}{n}", "x": round(float(x), 1), "z": round(float(z), 1),
            "hoehe_m": form_wert(art, "hoehe_m", FORM_STANDARD[art]["hoehe_m"] if hoehe_m is None else hoehe_m),
            "radius_m": form_wert(art, "radius_m", FORM_STANDARD[art]["radius_m"] if radius_m is None else radius_m)}


def form_wert(art, feld, wert):
    unten, oben = FORM_GRENZEN[art][feld]
    return round(min(max(float(wert), unten), oben), 1)


def form_art(daten, kennung):
    return next((art for art, f in formen(daten) if f["id"] == kennung), None)


def rand_abstand(x, z, versatz=(0.0, 0.0, 0.0)):
    """Abstand (m) des Definitionspunkts vom Streckenbereich nach außen; 0 innen."""
    wx, wz = x + versatz[0], z + versatz[2]
    dx = max(WELT_X[0] - wx, wx - WELT_X[1], 0.0)
    dz = max(WELT_Z[0] - wz, wz - WELT_Z[1], 0.0)
    return math.hypot(dx, dz)


def form_problem(art, form, versatz=(0.0, 0.0, 0.0)):
    """Kurzer Text, wenn die Form nach den Regeln UMG_HUEGEL_LAGE/UMG_BERG_LAGE/UMG_BERG_RAND falsch liegt, sonst None."""
    aussen = rand_abstand(form["x"], form["z"], versatz)
    if art == "huegel":
        return N_("Centre outside the track area") if aussen > 0 else None
    mitte = ((WELT_X[0] + WELT_X[1]) / 2, (WELT_Z[0] + WELT_Z[1]) / 2)
    if aussen <= 0:
        return N_("Centre inside the track area: only hills work here")
    if math.hypot(form["x"] + versatz[0] - mitte[0], form["z"] + versatz[2] - mitte[1]) > BERG_ENTFERNUNG_MAX:
        return N_("more than 12 km from the centre")
    if aussen < form["radius_m"] * 0.5 + BERG_RAND_M:
        return N_("reaches the track area and is cut off there")
    return None


def katalog_index(katalog):
    """{Modell-Kennung: Eintrag} aus einem Katalog (leer, wenn keiner geladen ist)."""
    return {m["modell"]: m for m in (katalog or {}).get("modelle", []) if m.get("modell")}


def mit_begleitern(objekte, index):
    """Objekte plus die Begleitmodelle streckeneigener Gebäude (Fenster, Schilder; Katalogfeld ``begleiter``) an
    derselben Stelle, wie sie der Bau setzt (``strecke.umgebung.einsetzen``). Für die 3D-Ansicht; die Begleiter haben
    die Kennung ``<id>~b<k>`` und ``begleiter_von``."""
    aus = list(objekte)
    for o in objekte:
        for k, b in enumerate((index.get(o.get("modell")) or {}).get("begleiter") or ()):
            if b in index:
                aus.append(dict(o, id="%s~b%d" % (o["id"], k + 1), modell=b, begleiter_von=o["id"]))
    return aus


def kurzname(modell):
    """Anzeigename eines Modells ohne Pfad (letztes Stück der Kennung)."""
    return str(modell).rsplit("/", 1)[-1]


def objekt_radius(objekt, index):
    """Radius des Kreises auf der Karte in Metern (Katalogradius mal Skala)."""
    eintrag = index.get(objekt.get("modell")) or {}
    return float(eintrag.get("radius_m") or UNBEKANNT_RADIUS_M) * float(objekt.get("skala", 1.0))


# ------------------------------------------------------------------ Ausrichtung (15.11.2026)
# Gleiche Konvention wie der Bau (``strecke.umgebung.lagematrix``): Winkel a = Richtung (cos a, −sin a) in x/z; in der
# Draufsicht (x rechts, z unten) gegen den Uhrzeigersinn ab +x. Das Modell dreht einen lokalen Winkel a auf
# a + drehung_grad. Details und Belege: docs/mapeditor/objekte_ausrichtung.md.
def richtung(grad):
    """Einheitsvektor (dx, dz) des Winkels ``grad``."""
    w = math.radians(float(grad))
    return math.cos(w), -math.sin(w)


def winkel(dx, dz):
    """Winkel (0…360°) des Vektors (dx, dz) in derselben Konvention."""
    return math.degrees(math.atan2(-float(dz), float(dx))) % 360.0


def vorderseite(modell, index, korrekturen=None):
    """(Vorderseite im Modellraum in Grad, Quelle ``projekt``/``spiel``/``annahme``).

    ``korrekturen``: ``umgebung.json`` → ``vorderseiten``; sonst der Katalogwert ``vorne_grad`` (Werkzeugkasten,
    aus den Originalstrecken oder angenommen); ohne ihn wie der Werkzeugkasten quer zur längeren Grundrissseite."""
    if korrekturen and modell in korrekturen:
        return float(korrekturen[modell]) % 360.0, "projekt"
    eintrag = (index or {}).get(modell) or {}
    if eintrag.get("vorne_grad") is not None:
        return float(eintrag["vorne_grad"]) % 360.0, eintrag.get("vorne_quelle") or "spiel"
    lo, hi = eintrag.get("aabb_min"), eintrag.get("aabb_max")
    if lo and hi:
        return (270.0 if hi[0] - lo[0] >= hi[2] - lo[2] else 0.0), "annahme"
    return 270.0, "annahme"


def vorne_welt(objekt, index, korrekturen=None):
    """Richtung der Vorderseite in der Karte (Grad, Konvention oben)."""
    return (vorderseite(objekt.get("modell"), index, korrekturen)[0] + float(objekt.get("drehung_grad", 0.0))) % 360.0


def grundriss(objekt, index):
    """Ecken [(x, z)] × 4 der Modell-AABB auf der Karte (gedreht und skaliert wie im Bau) oder None ohne AABB."""
    eintrag = (index or {}).get(objekt.get("modell")) or {}
    lo, hi = eintrag.get("aabb_min"), eintrag.get("aabb_max")
    if not lo or not hi:
        return None
    w = math.radians(float(objekt.get("drehung_grad", 0.0)))
    k = float(objekt.get("skala", 1.0))
    c, s = math.cos(w) * k, math.sin(w) * k
    x0, z0 = float(objekt["x"]), float(objekt["z"])
    # Zeilenvektor [lx, 0, lz] × Lagematrix: x' = lx c + lz s, z' = −lx s + lz c
    return [(x0 + lx * c + lz * s, z0 - lx * s + lz * c)
            for lx, lz in ((lo[0], lo[2]), (hi[0], lo[2]), (hi[0], hi[2]), (lo[0], hi[2]))]


#: Kategorien, die als Pflanzen gelten: Sie dürfen dicht stehen und ersetzen höchstens eine andere Pflanze an derselben Stelle
PFLANZEN = ("baum", "busch", "palme")
#: Pflanzen verschwinden, wenn ihr Stamm unter dem neuen Modell oder so nah daneben steht (m)
STAMM_ABSTAND_M = 1.0
#: andere Objekte, wenn das neue Modell mindestens diesen Anteil ihres Grundrisses bedeckt
ERSETZT_AB = 0.5


#: Gruppennamen, die der Werkzeugkasten vergibt (``strecke/assistent_kulisse.py``): gespeichert bleiben sie englisch, gezeigt übersetzt
GRUPPEN_NAMEN = {"Assistant: Grandstands": N_("Assistant: Grandstands"), "Assistant: Tree belt": N_("Assistant: Tree belt"),
                 "Assistant: Street circuit": N_("Assistant: Street circuit"), "Assistant: Parkland": N_("Assistant: Parkland"),
                 "Assistant: Desert": N_("Assistant: Desert"), "Assistant: Coast": N_("Assistant: Coast")}


def gruppe_anzeige(gruppe) -> str:
    """Name einer Objektgruppe in der Sprache der Oberfläche (zweiter Erstnutzer-Test, Befund 26: „Assistant: Parkland“)."""
    return tr(GRUPPEN_NAMEN[gruppe]) if gruppe in GRUPPEN_NAMEN else str(gruppe or "")


def gruppe_gespeichert(text) -> str:
    """Umkehrung für Eingabefelder: der übersetzte Name wird wieder der gespeicherte."""
    return next((g for g in GRUPPEN_NAMEN if gruppe_anzeige(g) == text), text)


def kategorie_von(objekt, index):
    """Katalogkategorie eines gesetzten Objekts (None, wenn das Modell unbekannt ist)."""
    return ((index or {}).get(objekt.get("modell")) or {}).get("kategorie")


def _umlauf(ecken):
    """Doppelte Fläche eines Vielecks mit Vorzeichen (positiv gegen den Uhrzeigersinn in x/z)."""
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ecken, ecken[1:] + ecken[:1]))


def ueberdeckung(a, b):
    """Gemeinsame Fläche zweier konvexer Grundrisse in m² (Sutherland–Hodgman)."""
    rest, rand = list(a), list(b) if _umlauf(b) >= 0 else list(b)[::-1]
    for (ax, az), (bx, bz) in zip(rand, rand[1:] + rand[:1]):
        seite = [(bx - ax) * (z - az) - (bz - az) * (x - ax) for x, z in rest]
        neu = []
        for i, (p, sp) in enumerate(zip(rest, seite)):
            q, sq = rest[(i + 1) % len(rest)], seite[(i + 1) % len(rest)]
            if sp >= 0:
                neu.append(p)
            if (sp >= 0) != (sq >= 0):
                t = sp / (sp - sq)
                neu.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
        rest = neu
        if len(rest) < 3:
            return 0.0
    return abs(_umlauf(rest)) / 2.0


def im_grundriss(ecken, x, z, rand=0.0):
    """Liegt (x, z) im konvexen Grundriss oder höchstens ``rand`` Meter neben einer Kante?"""
    ecken = list(ecken) if _umlauf(ecken) >= 0 else list(ecken)[::-1]
    for (ax, az), (bx, bz) in zip(ecken, ecken[1:] + ecken[:1]):
        lang = math.hypot(bx - ax, bz - az)
        if lang > 1e-9 and ((bx - ax) * (z - az) - (bz - az) * (x - ax)) / lang < -rand:
            return False
    return True


def verdeckt(neue, vorhanden, index) -> set:
    """Kennungen der Objekte, die ``neue`` ersetzen (Nutzer 2.1.2027; zweiter Erstnutzer-Test, Befund 11): Pflanzen, deren Stamm unter dem
    neuen Modell steht, und andere Objekte, die es mindestens zur Hälfte bedeckt. Eine Bank im Zelt oder zwei Tribünen dicht nebeneinander
    bleiben also stehen. Eine neue Pflanze ersetzt nur eine andere an derselben Stelle (zweiter Klick auf denselben Baum), ein Tor über der
    Fahrbahn wird nie ersetzt."""
    alte = [o for o in vorhanden if not o.get("ueber_fahrbahn")]
    weg = set()
    if not alte:
        return weg
    index = index or {}
    lage = np.array([(float(o["x"]), float(o["z"])) for o in alte])
    weite = np.array([_reichweite(o, index) for o in alte])
    for o in neue:
        if kategorie_von(o, index) in PFLANZEN:
            nah = np.hypot(lage[:, 0] - float(o["x"]), lage[:, 1] - float(o["z"])) <= STAMM_ABSTAND_M
            weg.update(alte[i]["id"] for i in np.flatnonzero(nah) if kategorie_von(alte[i], index) in PFLANZEN)
            continue
        ecken = grundriss(o, index)
        if not ecken:
            continue                                 # unbekannte Größe: nichts ersetzen
        reichweite = _reichweite(o, index)
        nah = np.hypot(lage[:, 0] - float(o["x"]), lage[:, 1] - float(o["z"])) <= reichweite + weite + STAMM_ABSTAND_M
        for i in np.flatnonzero(nah):
            alt = alte[i]
            if alt["id"] in weg:
                continue
            if kategorie_von(alt, index) in PFLANZEN:
                treffer = im_grundriss(ecken, float(alt["x"]), float(alt["z"]), STAMM_ABSTAND_M)
            else:
                andere = grundriss(alt, index)
                flaeche = abs(_umlauf(andere)) / 2.0 if andere else 0.0
                treffer = flaeche > 0 and ueberdeckung(andere, ecken) >= ERSETZT_AB * flaeche
            if treffer:
                weg.add(alt["id"])
    return weg


def _reichweite(objekt, index):
    """Abstand des fernsten Grundrisspunkts vom Aufstellpunkt in Metern (ohne AABB der Kreis der Karte)."""
    eintrag = index.get(objekt.get("modell")) or {}
    lo, hi = eintrag.get("aabb_min"), eintrag.get("aabb_max")
    if not lo or not hi:
        return objekt_radius(objekt, index)
    return math.hypot(max(abs(lo[0]), abs(hi[0])), max(abs(lo[2]), abs(hi[2]))) * float(objekt.get("skala", 1.0))


def drehung_zur_strecke(objekt, index, punkt, korrekturen=None):
    """``drehung_grad``, mit der die Vorderseite des Objekts auf ``punkt`` (x, z) zeigt (gerundet auf 0,1°)."""
    ziel = winkel(punkt[0] - float(objekt["x"]), punkt[1] - float(objekt["z"]))
    return round((ziel - vorderseite(objekt.get("modell"), index, korrekturen)[0]) % 360.0, 1) % 360.0


def naechster_punkt(punkte, x, z):
    """Nächster Punkt (x, z) eines Linienzugs ``punkte`` [(x, z)] zu (x, z) (Strecken zwischen den Punkten zählen)."""
    best, best_d = None, float("inf")
    for (ax, az), (bx, bz) in zip(punkte, list(punkte[1:]) + list(punkte[:1])):
        dx, dz = bx - ax, bz - az
        l2 = dx * dx + dz * dz
        t = 0.0 if l2 <= 1e-12 else min(max(((x - ax) * dx + (z - az) * dz) / l2, 0.0), 1.0)
        px, pz = ax + t * dx, az + t * dz
        d = (px - x) ** 2 + (pz - z) ** 2
        if d < best_d:
            best, best_d = (px, pz), d
    return best


def objekt_farbe(objekt, index):
    eintrag = index.get(objekt.get("modell"))
    return KATEGORIE_FARBEN.get(kategorie(eintrag), UNBEKANNT_FARBE) if eintrag else UNBEKANNT_FARBE


def kategorie(eintrag):
    """Kategorie, unter der der Editor ein Modell zeigt: die des Katalogs, Tribünen aber für sich (sie lagen unter
    „Buildings“ zwischen 1.500 Gebäuden; Erstnutzer-Test, Befund 13). ``eintrag["kategorie"]`` bleibt, wie sie ist."""
    art = (eintrag or {}).get("kategorie")
    if art in ("gebaeude", "sonstiges") and "grandstand" in str(eintrag.get("name") or eintrag.get("modell") or "").lower():
        return "tribuene"
    return art


def gruppen(objekte):
    """Namen der Gruppen (ohne leere), nach erstem Auftreten."""
    return list(dict.fromkeys(o.get("gruppe") for o in objekte if o.get("gruppe")))


def neue_gruppe(objekte, vorlage="Streuung {n}"):
    """Freier Gruppenname ``Streuung 1``, ``Streuung 2`` …"""
    belegt = set(gruppen(objekte))
    n = 1
    while vorlage.format(n=n) in belegt:
        n += 1
    return vorlage.format(n=n)


def im_weltbereich(x, z, versatz=(0.0, 0.0, 0.0), rand=0.0):
    """Liegt der Definitionspunkt (x, z) im Loch des Außenterrains (Welt = Definition + Versatz)?"""
    wx, wz = x + versatz[0], z + versatz[2]
    return WELT_X[0] + rand <= wx <= WELT_X[1] - rand and WELT_Z[0] + rand <= wz <= WELT_Z[1] - rand


# ------------------------------------------------------------------ Abstand zur Strecke
class Hindernis:
    """Abstand eines Punkts zur Strecke (Fahrbahn, Randbänder, Mauer) aus der Vorschaugeometrie.

    Je Mittellinienstation: Position, linke Normale und Abstand der äußersten Kante (Mauer) nach links/rechts.
    Der Abstand ist negativ auf der Strecke und sonst der Seitenabstand zur Mauer; er ist nie größer als der
    wahre Abstand (Streuen bleibt auf der sicheren Seite). Zusätzlich lassen sich Linien (Boxengasse) mit einem
    Zusatzradius sperren.
    """

    def __init__(self, pos, normale, links, rechts, linien=(), linien_zusatz=BOXEN_ZUSATZ_M):
        self.pos = np.asarray(pos, float).reshape(-1, 2)
        self.normale = np.asarray(normale, float).reshape(-1, 2)
        self.links = np.asarray(links, float).reshape(-1)
        self.rechts = np.asarray(rechts, float).reshape(-1)
        self.linien = [np.asarray(l, float).reshape(-1, 2) for l in linien if len(l)]
        self.linien_zusatz = float(linien_zusatz)

    @classmethod
    def aus_vorschau(cls, vorschau, analyse=None):
        """Aus der Generatorvorschau (``sides[...].distances`` = Abstände der Bänder, letzte Kante = Mauer)."""
        pos = np.asarray(vorschau["pos"], float)[:, [0, 2]]
        außen = []
        for seite, breite in (("links", vorschau["wl"]), ("rechts", vorschau["wr"])):
            abstaende = np.asarray(vorschau["sides"][seite]["distances"], float)
            außen.append(np.asarray(breite, float) + abstaende[:, -1])
        linien = []
        box = (analyse or {}).get("boxengasse")
        if box:
            linien.append(np.column_stack([box["x"], box["z"]]))
        return cls(pos, vorschau["normal"], außen[0], außen[1], linien)

    @classmethod
    def aus_eingabe(cls, eingabe, mauer_m=22.0):
        """Aus der Eingabegeometrie (ohne Vorschau): Fahrbahnbreite plus ein Standardabstand der Mauer."""
        pos = np.asarray(eingabe["pos"], float).reshape(-1, 3)[:, [0, 2]]
        if len(pos) < 2:
            return None
        tangente = np.gradient(pos, axis=0)
        norm = np.maximum(np.hypot(tangente[:, 0], tangente[:, 1]), 1e-3)
        normale = np.column_stack([tangente[:, 1] / norm, -tangente[:, 0] / norm])
        return cls(pos, normale, np.asarray(eingabe["wl"], float) + mauer_m, np.asarray(eingabe["wr"], float) + mauer_m)

    def abstand(self, punkte):
        """Abstand je Punkt (m): < 0 auf der Strecke, sonst Abstand zur Mauer bzw. zu den gesperrten Linien."""
        punkte = np.asarray(punkte, float).reshape(-1, 2)
        ergebnis = np.full(len(punkte), np.inf)
        if len(self.pos):
            for a in range(0, len(punkte), 1024):
                teil = punkte[a:a + 1024]
                d2 = ((teil[:, None, :] - self.pos[None, :, :]) ** 2).sum(-1)
                i = d2.argmin(1)
                seitlich = ((teil - self.pos[i]) * self.normale[i]).sum(1)
                außen = np.where(seitlich >= 0, self.links[i], self.rechts[i])
                ergebnis[a:a + 1024] = np.abs(seitlich) - außen
        for linie in self.linien:
            for a in range(0, len(punkte), 1024):
                teil = punkte[a:a + 1024]
                d = np.sqrt(((teil[:, None, :] - linie[None, :, :]) ** 2).sum(-1)).min(1) - self.linien_zusatz
                ergebnis[a:a + 1024] = np.minimum(ergebnis[a:a + 1024], d)
        return ergebnis


# ------------------------------------------------------------------ Streuen
class StreuFehler(ValueError):
    """Streuen nicht möglich; ``code`` benennt den Grund (``keine_modelle``, ``keine_flaeche``, ``zu_viele``)."""

    def __init__(self, code, text, **werte):
        super().__init__(text)
        self.code, self.werte = code, werte


class Gebiet:
    """Fläche zum Streuen: Rechteck (x0, z0, x1, z1) oder Pinselstrich (Mittelpunkte und Radius)."""

    def __init__(self, form, rechteck=None, punkte=None, radius=0.0):
        self.form = form
        if form == "rechteck":
            x0, z0, x1, z1 = (float(v) for v in rechteck)
            self.box = (min(x0, x1), min(z0, z1), max(x0, x1), max(z0, z1))
            self.punkte = None
        elif form == "pinsel":
            radius = float(radius)
            if radius <= 0 or not punkte:
                raise StreuFehler("keine_flaeche", "Pinsel ohne Fläche")
            self.punkte = self._ausduennen(np.asarray(punkte, float).reshape(-1, 2), radius)
            self.box = (self.punkte[:, 0].min() - radius, self.punkte[:, 1].min() - radius,
                        self.punkte[:, 0].max() + radius, self.punkte[:, 1].max() + radius)
        else:
            raise ValueError(form)
        self.radius = float(radius)

    @staticmethod
    def _ausduennen(punkte, radius, maximum=500):
        """Pinselstrich als dichte Punktfolge: zwischen weit auseinanderliegenden Mausstellen wird eingefügt (Abstand
        höchstens Radius/2), dicht liegende Punkte entfallen; höchstens ``maximum`` Punkte."""
        schritt = radius / 2
        folge = [tuple(punkte[0])]
        for p in punkte[1:]:
            q = folge[-1]
            laenge = math.dist(p, q)
            if laenge < radius / 3:
                continue
            teile = max(1, int(math.ceil(laenge / schritt)))
            folge += [(q[0] + (p[0] - q[0]) * k / teile, q[1] + (p[1] - q[1]) * k / teile) for k in range(1, teile + 1)]
        feld = np.asarray(folge, float)
        if len(feld) > maximum:
            feld = feld[np.linspace(0, len(feld) - 1, maximum).astype(int)]
        return feld

    def enthaelt(self, xz):
        xz = np.asarray(xz, float).reshape(-1, 2)
        innen = ((xz[:, 0] >= self.box[0]) & (xz[:, 0] <= self.box[2]) & (xz[:, 1] >= self.box[1]) & (xz[:, 1] <= self.box[3]))
        if self.form == "pinsel":
            nah = np.zeros(len(xz), bool)
            for a in range(0, len(xz), 2048):
                teil = xz[a:a + 2048]
                nah[a:a + 2048] = (((teil[:, None, :] - self.punkte[None]) ** 2).sum(-1).min(1) <= self.radius ** 2)
            innen &= nah
        return innen

    def flaeche_m2(self):
        breite, tiefe = self.box[2] - self.box[0], self.box[3] - self.box[1]
        if self.form == "rechteck":
            return breite * tiefe
        # Vereinigung von Kreisen: Anteil eines festen Rasters (deterministisch)
        n = 80
        gx = np.linspace(self.box[0], self.box[2], n)
        gz = np.linspace(self.box[1], self.box[3], n)
        gitter = np.array([(x, z) for z in gz for x in gx])
        return float(self.enthaelt(gitter).mean()) * breite * tiefe


def streuen(gebiet, modelle, dichte_ha, seed, *, hindernis=None, abstand_fahrbahn=STANDARD_ABSTAND_FAHRBAHN,
            abstand_objekte=3.0, skala=(0.8, 1.2), drehung_zufall=True, hoehe_m=0.0, gruppe="", vorhanden=(),
            versatz=(0.0, 0.0, 0.0), maximum=MAX_STREUUNG):
    """Objekte zufällig, aber reproduzierbar über ``gebiet`` verteilen.

    ``dichte_ha``: Objekte je Hektar (ohne die Flächen, die wegen des Abstands zur Strecke entfallen: die Zahl
    gilt für die gewählte Fläche, danach werden Punkte auf der Strecke und nahe an ihr verworfen). Gleicher Saatwert
    und gleiche Eingaben liefern dieselben Objekte. ``vorhanden``: bereits vorhandene Objekte (Mindestabstand
    auch zu ihnen, Kennungen laufen danach weiter). Rückgabe: (Objektliste, Auskunft).
    """
    modelle = list(modelle)
    if not modelle:
        raise StreuFehler("keine_modelle", "Kein Modell gewählt")
    flaeche = gebiet.flaeche_m2()
    if flaeche <= 0:
        raise StreuFehler("keine_flaeche", "Keine Fläche")
    wunsch = int(round(float(dichte_ha) * flaeche / 10000.0))
    if wunsch > maximum:
        raise StreuFehler("zu_viele", "Zu viele Objekte", anzahl=wunsch, maximum=maximum)
    auskunft = {"gewuenscht": wunsch, "flaeche_ha": flaeche / 10000.0, "verworfen_strecke": 0,
                "verworfen_abstand": 0, "verworfen_welt": 0}
    if wunsch <= 0:
        return [], auskunft
    zufall = random.Random(int(seed))
    skala_min, skala_max = sorted((float(skala[0]), float(skala[1])))
    skala_min, skala_max = max(skala_min, SKALA_MIN), min(skala_max, SKALA_MAX)
    abstand_objekte = max(float(abstand_objekte), 0.0)
    zelle = max(abstand_objekte, 1.0)
    raster = {}

    def zelle_von(x, z):
        return int(math.floor(x / zelle)), int(math.floor(z / zelle))

    def frei(x, z):
        if abstand_objekte <= 0:
            return True
        cx, cz = zelle_von(x, z)
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for px, pz in raster.get((cx + dx, cz + dz), ()):
                    if (px - x) ** 2 + (pz - z) ** 2 < abstand_objekte ** 2:
                        return False
        return True

    for o in vorhanden:
        raster.setdefault(zelle_von(o["x"], o["z"]), []).append((o["x"], o["z"]))
    gesetzt = []
    for _runde in range(10):
        if len(gesetzt) >= wunsch:
            break
        anzahl = max(256, int((wunsch - len(gesetzt)) * 2.5))
        kandidaten = np.array([(zufall.uniform(gebiet.box[0], gebiet.box[2]), zufall.uniform(gebiet.box[1], gebiet.box[3]))
                               for _ in range(anzahl)])
        ok = gebiet.enthaelt(kandidaten)
        welt = np.array([im_weltbereich(x, z, versatz, WELT_RAND) for x, z in kandidaten])
        auskunft["verworfen_welt"] += int((ok & ~welt).sum())
        ok &= welt
        if hindernis is not None and ok.any():
            weit = hindernis.abstand(kandidaten[ok]) >= float(abstand_fahrbahn)
            auskunft["verworfen_strecke"] += int((~weit).sum())
            ok[np.flatnonzero(ok)[~weit]] = False
        for x, z in kandidaten[ok]:
            if len(gesetzt) >= wunsch:
                break
            if not frei(x, z):
                auskunft["verworfen_abstand"] += 1
                continue
            raster.setdefault(zelle_von(x, z), []).append((x, z))
            gesetzt.append((float(x), float(z), zufall.choice(modelle), zufall.uniform(skala_min, skala_max),
                            zufall.uniform(0.0, 360.0) if drehung_zufall else 0.0))
    ids = naechste_ids({o["id"] for o in vorhanden}, len(gesetzt))
    objekte = [{"id": kennung, "modell": modell, "x": round(x, 2), "z": round(z, 2), "hoehe_m": round(float(hoehe_m), 2),
                "drehung_grad": round(drehung, 1), "skala": round(s, 2), "gruppe": gruppe}
               for kennung, (x, z, modell, s, drehung) in zip(ids, gesetzt)]
    auskunft["gesetzt"] = len(objekte)
    return objekte, auskunft


# ------------------------------------------------------------------ Entlang der Strecke (20.11.2026)
SEITEN = ("links", "rechts", "beide")
SEITEN_NAMEN = {"links": N_("Left"), "rechts": N_("Right"), "beide": N_("Both sides")}
AUSRICHTUNGEN = ("strecke", "laengs")
AUSRICHTUNG_NAMEN = {"strecke": N_("Front faces the track"), "laengs": N_("Front in driving direction")}
MAX_REIHE = 2000


class Linie:
    """Mittellinie als geschlossener Zug: Station ``s`` (m ab dem ersten Punkt, bei der Vorschau die Start-/Ziellinie),
    Richtung und rechte Normale je Punkt (Karte: x rechts, z unten)."""

    def __init__(self, punkte):
        self.p = np.asarray(punkte, float).reshape(-1, 2)
        if len(self.p) < 3:
            raise ValueError("Mittellinie zu kurz")
        d = np.hypot(*np.diff(np.vstack([self.p, self.p[:1]]), axis=0).T)
        self.s = np.r_[0.0, np.cumsum(d)[:-1]]
        self.laenge = float(d.sum())
        t = np.roll(self.p, -1, axis=0) - np.roll(self.p, 1, axis=0)
        t /= np.maximum(np.hypot(t[:, 0], t[:, 1]), 1e-9)[:, None]
        self.t = t
        self.r = np.column_stack([-t[:, 1], t[:, 0]])

    def index(self, s):
        s = float(s) % self.laenge
        return int(np.clip(np.searchsorted(self.s, s, side="right") - 1, 0, len(self.s) - 1))

    def naechster(self, xz):
        """(Index, seitlicher Abstand, rechts positiv) des nächsten Punkts je Punkt in ``xz``."""
        xz = np.asarray(xz, float).reshape(-1, 2)
        i = np.empty(len(xz), int)
        for a in range(0, len(xz), 1024):
            teil = xz[a:a + 1024]
            i[a:a + 1024] = ((teil[:, None, :] - self.p[None]) ** 2).sum(-1).argmin(1)
        seitlich = ((xz - self.p[i]) * self.r[i]).sum(1)
        return i, seitlich

    def innen(self, xz):
        """Liegen die Punkte im Inneren der Runde? (Strahltest)"""
        xz = np.asarray(xz, float).reshape(-1, 2)
        x0, z0 = self.p[:, 0], self.p[:, 1]
        x1, z1 = np.roll(x0, -1), np.roll(z0, -1)
        nenner = np.where(z1 == z0, 1e-12, z1 - z0)
        ergebnis = np.zeros(len(xz), bool)
        for k, (x, z) in enumerate(xz):
            kreuz = ((z0 > z) != (z1 > z)) & (x < (x1 - x0) * (z - z0) / nenner + x0)
            ergebnis[k] = bool(np.count_nonzero(kreuz) % 2)
        return ergebnis


def _rand(hindernis, linie, i, seite):
    """Abstand Mittellinie → Mauer (m) an Index ``i`` auf ``seite``; ohne passende Vorschau 0 (dann ab Mittellinie)."""
    if hindernis is None or len(hindernis.pos) != len(linie.p):
        return 0.0
    return float(hindernis.rechts[i] if seite == "rechts" else hindernis.links[i])


def _im_bereich(s, von, bis, laenge):
    """Station ``s`` zwischen ``von`` und ``bis`` (über die Ziellinie hinweg, wenn ``bis`` < ``von``)."""
    s = np.asarray(s, float) % laenge
    von, bis = float(von) % laenge, float(bis) % laenge
    return (von <= s) & (s <= bis) if von <= bis else (s >= von) | (s <= bis)


def reihen_breite(eintrag, vorne_grad=270.0, ausrichtung="strecke"):
    """Ausdehnung eines Modells entlang der Strecke, wenn es in einer Reihe steht (``ausrichtung`` wie bei ``reihe``)."""
    lo, hi = (eintrag or {}).get("aabb_min"), (eintrag or {}).get("aabb_max")
    if not lo or not hi:
        return 0.0
    ex, ez = float(hi[0]) - float(lo[0]), float(hi[2]) - float(lo[2])
    vx, vz = (abs(v) for v in richtung(vorne_grad))
    return vz * ex + vx * ez if ausrichtung == "strecke" else vx * ex + vz * ez


def reihe(linie, modell, von_s, bis_s, schritt_m, seite, abstand_m, *, hindernis=None, ausrichtung="strecke",
          vorne_grad=270.0, skala=1.0, hoehe_m=0.0, gruppe="", vorhanden=(), versatz=(0.0, 0.0, 0.0),
          maximum=MAX_REIHE):
    """Objekte in gleichem Abstand entlang der Strecke (Tribünen, Zäune, Fahnen …).

    ``abstand_m``: hinter der Mauer (mit Vorschau), sonst ab der Mittellinie. ``ausrichtung``: ``strecke`` = Vorderseite
    zur Mittellinie, ``laengs`` = Vorderseite in Fahrtrichtung. Rückgabe (Objekte, Auskunft)."""
    if seite not in SEITEN or ausrichtung not in AUSRICHTUNGEN:
        raise ValueError("Seite oder Ausrichtung unbekannt")
    schritt_m = float(schritt_m)
    if schritt_m <= 0:
        raise StreuFehler("keine_flaeche", "Abstand muss größer als 0 sein")
    spanne = (float(bis_s) - float(von_s)) % linie.laenge
    anzahl = int(math.floor(spanne / schritt_m + 1e-6)) + 1
    seiten = ("links", "rechts") if seite == "beide" else (seite,)
    if anzahl * len(seiten) > maximum:
        raise StreuFehler("zu_viele", "Zu viele Objekte", anzahl=anzahl * len(seiten), maximum=maximum)
    gesetzt, verworfen = [], 0
    for k in range(anzahl):
        i = linie.index(float(von_s) + k * schritt_m)
        p, t, r = linie.p[i], linie.t[i], linie.r[i]
        for sd in seiten:
            vz = 1.0 if sd == "rechts" else -1.0
            quer = _rand(hindernis, linie, i, sd) + float(abstand_m)
            x, z = p + r * vz * quer
            if not im_weltbereich(x, z, versatz, WELT_RAND):
                verworfen += 1
                continue
            if ausrichtung == "strecke":
                grad = winkel(-r[0] * vz, -r[1] * vz) - float(vorne_grad)
            else:
                grad = winkel(t[0], t[1]) - float(vorne_grad)
            gesetzt.append((float(x), float(z), grad % 360.0))
    ids = naechste_ids({o["id"] for o in vorhanden}, len(gesetzt))
    objekte = [{"id": kennung, "modell": modell, "x": round(x, 2), "z": round(z, 2), "hoehe_m": round(float(hoehe_m), 2),
                "drehung_grad": round(g, 1), "skala": round(float(skala), 2), "gruppe": gruppe}
               for kennung, (x, z, g) in zip(ids, gesetzt)]
    return objekte, {"gesetzt": len(objekte), "verworfen_welt": verworfen,
                     "ab_mauer": hindernis is not None and len(hindernis.pos) == len(linie.p)}


class _GebietRaster:
    """Gemeinsame Teile für Flächen aus der Mittellinie: Fläche über ein festes Raster geschätzt."""
    form = "raster"

    def flaeche_m2(self):
        x0, z0, x1, z1 = self.box
        n = 120
        gx, gz = np.linspace(x0, x1, n), np.linspace(z0, z1, n)
        gitter = np.array([(x, z) for z in gz for x in gx])
        return float(self.enthaelt(gitter).mean()) * (x1 - x0) * (z1 - z0)


class GebietBand(_GebietRaster):
    """Streifen neben der Strecke zwischen zwei Stationen: ``abstand_min`` bis ``abstand_max`` hinter der Mauer
    (mit Vorschau, sonst ab der Mittellinie) auf einer oder beiden Seiten."""
    form = "band"

    def __init__(self, linie, von_s, bis_s, seite, abstand_min, abstand_max, hindernis=None):
        if seite not in SEITEN:
            raise ValueError(seite)
        self.linie, self.von, self.bis, self.seite = linie, float(von_s), float(bis_s), seite
        self.dmin, self.dmax = sorted((float(abstand_min), float(abstand_max)))
        if self.dmax - self.dmin <= 0:
            raise StreuFehler("keine_flaeche", "Band ohne Breite")
        self.hindernis = hindernis if hindernis is not None and len(hindernis.pos) == len(linie.p) else None
        drin = _im_bereich(linie.s, self.von, self.bis, linie.laenge)
        if not drin.any():
            raise StreuFehler("keine_flaeche", "Keine Station im Bereich")
        rand = max(self.hindernis.links.max(), self.hindernis.rechts.max()) if self.hindernis is not None else 0.0
        weit = rand + self.dmax
        pts = linie.p[drin]
        self.box = (pts[:, 0].min() - weit, pts[:, 1].min() - weit, pts[:, 0].max() + weit, pts[:, 1].max() + weit)

    def enthaelt(self, xz):
        i, seitlich = self.linie.naechster(xz)
        ok = _im_bereich(self.linie.s[i], self.von, self.bis, self.linie.laenge)
        rechts = seitlich >= 0
        mauer = (np.where(rechts, self.hindernis.rechts[i], self.hindernis.links[i])
                 if self.hindernis is not None else 0.0)
        quer = np.abs(seitlich) - mauer
        ok &= (quer >= self.dmin) & (quer <= self.dmax)
        if self.seite == "rechts":
            ok &= rechts
        elif self.seite == "links":
            ok &= ~rechts
        return ok


class GebietInnen(_GebietRaster):
    """Innenfeld der Runde (alles innerhalb der Mittellinie; den Abstand zur Strecke hält ``streuen`` ein)."""
    form = "innen"

    def __init__(self, linie):
        self.linie = linie
        self.box = (linie.p[:, 0].min(), linie.p[:, 1].min(), linie.p[:, 0].max(), linie.p[:, 1].max())

    def enthaelt(self, xz):
        xz = np.asarray(xz, float).reshape(-1, 2)
        x0, z0, x1, z1 = self.box
        ok = (xz[:, 0] >= x0) & (xz[:, 0] <= x1) & (xz[:, 1] >= z0) & (xz[:, 1] <= z1)
        if ok.any():
            ok[ok] = self.linie.innen(xz[ok])
        return ok


def kopie(daten):
    return copy.deepcopy(daten)
