"""Assistenten B/C im Editor (20.12.2026, Plan ``docs/mapeditor/assistenten_plan.md``): Logik ohne Qt.

Ein Assistent rechnet im Arbeitsprozess (``adapter.calculate_assistant`` → Werkzeugkasten ``strecke.assistenten``) einen
Vorschlag; hier entsteht daraus beim Übernehmen ganz normale Projektdaten, alles in **einem** Rückgängig-Schritt:

* Seitenraum-Abschnitte (B1 Auslauf, B2 Randsteine) stehen **vor** den vorhandenen Abschnitten (der spätere Abschnitt
  gewinnt je Feld, eigene Werte bleiben also oben auf); Vorschläge, die Vorhandenes ersetzen (``ersetzt``), stehen
  **dahinter**, die alten Werte gelten nach dem Entfernen wieder,
* DRS-Zonen (B4) hinter den eigenen, Boxengasse und Ziellinie (B3) direkt, Höhenkarte (C3) ersetzt,
* Umgebungsobjekte (C1, C2, C4) mit neuen Kennungen und der Gruppe „Assistant: …“, Look-Werte in ``manifest["bauen"]``.

**Herkunft:** Einträge tragen ``quelle: "assistent:<id>"``; der Fingerabdruck jedes geschriebenen Eintrags steht im
Zustand des Assistenten (B: ``manifest["assistenten"][id]``, C: ``umgebung["assistenten"][id]``, damit reine
Umgebungsänderungen die Fahrlinie nicht neu rechnen lassen). Ein neuer Lauf ersetzt nur Einträge, deren Fingerabdruck
noch stimmt; von Hand geänderte verlieren die Herkunft und bleiben. **Veraltet:** Der Zustand merkt sich den Stand
der Strecke (``streckenstand``); ändert sie sich, zeigt die Karte „outdated“.
"""

from __future__ import annotations

import copy
import datetime
import hashlib
import json

from . import i18n, traeger, umgebung
from .i18n import N_, tr, trn


def zahl(*args):
    """Anzahl im Format der Oberfläche (``ux.zahl``, erst beim Formatieren geladen: die Logik bleibt ohne Qt)."""
    from .ux import zahl as formatieren
    return formatieren(*args)

#: Assistenten je Arbeitsbereich in der Reihenfolge der Seite
STRECKE = ("auslauf", "randstein", "boxengasse", "drs")
KULISSE = ("kulisse", "tribuenen", "gelaende", "wald")
ALLE = STRECKE + KULISSE
#: Assistenten, deren Zustand in der Umgebung liegt
IN_UMGEBUNG = ("kulisse", "tribuenen", "gelaende", "wald")
#: Assistenten, die den Objektkatalog brauchen
MIT_KATALOG = ("kulisse", "tribuenen", "wald")

#: Feld: (Schlüssel, Art, Beschriftung, Vorgabe, Auswahl bzw. (min, max, Schritt, Einheit), Tooltip)
KARTEN = {
    "auslauf": {"titel": N_("Run-off and barriers by speed"),
                "text": N_("Gravel, asphalt and barrier distance on the outside of each corner, from the corner speeds "
                           "of the racing line."),
                "felder": (("stil", "auswahl", N_("Style"), "modern",
                            (("modern", N_("Modern GP")), ("klassisch", N_("Classic gravel")),
                             ("strasse", N_("Street circuit"))),
                            N_("Modern GP: asphalt in slow corners, gravel and TecPro in fast ones. Classic gravel: "
                               "grass and gravel. Street circuit: walls close to the track, TecPro where it matters.")),
                           ("max_breite_m", "zahl", N_("Max. width"), 45.0, (5.0, 80.0, 1.0, "m"),
                            N_("The run-off never gets wider than this; the space next to other track parts also "
                               "limits it.")),
                           ("vorbarriere", "haken", N_("TecPro / tyres at hard impacts"), True, None,
                            N_("Puts a TecPro or tyre wall in front of the barrier in high-energy corners.")),
                           ("ersetzen", "haken", N_("Also replace existing values"), False, None,
                            N_("Off: corners with your own values are listed without a tick. Values that came with an "
                               "imported game track are ticked from the start. The old values stay underneath and return "
                               "when you remove the assistant's entries.")))},
    "randstein": {"titel": N_("Kerbs by racing line"),
                  "text": N_("Negative kerbs where the racing line runs wide at the exit, double kerbs in fast corners "
                             "and sausage kerbs where drivers would cut the apex."),
                  "felder": (("strenge", "auswahl", N_("Track limits"), "mittel",
                              (("locker", N_("Lenient")), ("mittel", N_("Medium")), ("streng", N_("Strict"))),
                              N_("Lenient: no sausage kerbs. Medium: sausage kerbs in slow corners. Strict: higher "
                                 "sausage kerbs up to 200 km/h and at the exits.")),
                             ("ersetzen", "haken", N_("Also replace existing values"), False, None,
                              N_("Off: corners with your own values are listed without a tick. Values that came with an "
                                 "imported game track are ticked from the start. The old values stay underneath and return "
                                 "when you remove the assistant's entries.")))},
    "boxengasse": {"titel": N_("Place the pit lane"),
                      "text": N_("Looks for places where pit lane, garages and starting grid fit, rates them and shows only "
                              "those that pass the checks. DRS zones, Straight Mode zones and corner settings stay where "
                              "they are when the finish line moves."),
                   "felder": (("ziel_verschieben", "haken", N_("Move finish line onto the straight"), True, None,
                               N_("Off: only the straight at the current finish line is considered.")),
                              ("anzahl", "zahl", N_("Candidates"), 3.0, (1.0, 3.0, 1.0, ""),
                               N_("How many places are suggested; choose one in the list.")))},
    "drs": {"titel": N_("DRS and overtaking spots"),
            "text": N_("Rates every braking zone for overtaking and puts DRS zones on the straights before the best "
                       "ones."),
            "felder": (("anzahl", "zahl", N_("DRS zones"), 2.0, (1.0, 3.0, 1.0, ""),
                        N_("Number of DRS zones (1 to 3); further overtaking spots are listed without a zone.")),)},
    "kulisse": {"titel": N_("Dress the track"),
                "text": N_("Grandstands, buildings, tents behind the pits and trees in the style of a theme. The bar "
                           "below the list estimates objects and package size."),
                "felder": (("thema", "auswahl", N_("Theme"), "park",
                            (("strasse", N_("Street circuit")), ("park", N_("Parkland")), ("wueste", N_("Desert")),
                             ("kueste", N_("Coast"))),
                            N_("The theme picks grandstand family, buildings, tree kinds and the look.")),
                           ("tribuenen", "regler", N_("Grandstands"), 50, (0, 100),
                            N_("0 = none, 100 = six grandstands at the best spots.")),
                           ("gebaeude", "regler", N_("Buildings"), 40, (0, 100),
                            N_("Buildings of the theme's game tracks in rows behind the barrier (each model adds "
                               "roughly 8 MB to the package).")),
                           ("zelte", "regler", N_("Tents"), 50, (0, 100),
                            N_("Tents and marquees behind the pit garages (needs a pit lane).")),
                           ("baeume", "regler", N_("Trees"), 50, (0, 100), N_("Density of the tree belt.")),
                           ("look", "haken", N_("Also set look"), False, None,
                            N_("Also sets wall advertising, grandstand crowd and landscape under Look and identity.")))},
    "tribuenen": {"titel": N_("Grandstands at the best spots"),
                  "text": N_("Looks for the spots with the best view of start, braking zones and apexes, hidden by the "
                             "terrain, and turns the grandstands towards the track."),
                  "felder": (("anzahl", "zahl", N_("Number"), 3.0, (1.0, 8.0, 1.0, ""),
                              N_("How many grandstands (at least 150 m apart).")),
                             ("familie", "auswahl", N_("Family"), "silverstone",
                              (("silverstone", N_("Silverstone")), ("austria", N_("Austria")), ("monza", N_("Monza")),
                               ("spa_francorchamps", N_("Spa")), ("zandvoort", N_("Zandvoort")),
                               ("melbourne", N_("Melbourne")), ("abu_dhabi", N_("Abu Dhabi"))),
                              N_("Grandstand models of this game track; the largest that fits is taken.")),
                             ("zuschauer", "haken", N_("With crowd"), True, None,
                              N_("Fills the grandstands with the stock crowd (Look and identity → Grandstand "
                                 "crowd).")))},
    "gelaende": {"titel": N_("Fit terrain to track"),
                 "text": N_("Brings the height map to the height of the track next to it and blends it into the "
                            "terrain further out. Needs a height map (imported or painted)."),
                 "felder": (("innen_m", "zahl", N_("Track height up to"), 20.0, (5.0, 60.0, 1.0, "m"),
                             N_("Up to this distance from the road edge the terrain takes the height of the track.")),
                            ("uebergang_m", "zahl", N_("Transition width"), 60.0, (20.0, 150.0, 5.0, "m"),
                             N_("Over this width the terrain blends back into the height map.")),
                            ("stufen_entfernen", "haken", N_("Remove steps between track parts"), True, None,
                             N_("Between two track parts at different heights the terrain becomes a slope instead of "
                                "a step.")))},
    "wald": {"titel": N_("Tree belt along the track"),
             "text": N_("Plants trees in a belt behind the barrier and keeps the view free where it matters."),
             "felder": (("von_m", "zahl", N_("From"), 40.0, (5.0, 300.0, 5.0, "m"),
                         N_("Distance behind the barrier where the belt starts.")),
                        ("bis_m", "zahl", N_("To"), 120.0, (20.0, 500.0, 5.0, "m"),
                         N_("Distance behind the barrier where the belt ends.")),
                        ("dichte_ha", "zahl", N_("Density"), 40.0, (5.0, 150.0, 5.0, "/ha"),
                         N_("Trees per hectare.")),
                        ("art", "auswahl", N_("Kind"), "laub",
                         (("laub", N_("Broadleaf")), ("nadel", N_("Conifers")), ("allee", N_("Avenue trees")),
                          ("wueste", N_("Desert")), ("kueste", N_("Coastal / palms")), ("gemischt", N_("Mixed"))),
                         N_("Tree models from the catalogue (base assets, small package).")),
                        ("sicht_frei", "haken", N_("Keep sightlines free"), True, None,
                         N_("No trees on the inside of tight corners and in front of grandstands.")))},
}


def vorgaben(aid: str) -> dict:
    return {f[0]: f[3] for f in KARTEN[aid]["felder"]}


# ------------------------------------------------------------------ Herkunft und Stand
def quelle(aid: str) -> str:
    return "assistent:%s" % aid


def fingerabdruck(eintrag: dict) -> str:
    daten = {k: v for k, v in eintrag.items() if k != "id"}
    return hashlib.sha1(json.dumps(daten, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


#: Teile der Definition, deren Änderung einen Vorschlag veralten lässt
STAND_SCHLUESSEL = {"auslauf": ("mittellinie", "fahrbahn"), "randstein": ("mittellinie", "fahrbahn"),
                    "boxengasse": ("mittellinie", "fahrbahn", "start_ziel"), "drs": ("mittellinie", "fahrbahn")}


def streckenstand(raw: dict, aid: str) -> str:
    teile = STAND_SCHLUESSEL.get(aid, ("mittellinie", "fahrbahn", "boxengasse"))
    daten = {k: (raw or {}).get(k) for k in teile}
    return hashlib.sha1(json.dumps(daten, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:12]


def zustand(manifest, env, aid) -> dict | None:
    ablage = (env or {}) if aid in IN_UMGEBUNG else (manifest or {})
    z = (ablage.get("assistenten") or {}).get(aid)
    return z if isinstance(z, dict) else None


def veraltet(raw, manifest, env, aid) -> bool | None:
    """None: nie übernommen; sonst True, wenn sich die Strecke seitdem geändert hat."""
    z = zustand(manifest, env, aid)
    if not z:
        return None
    return z.get("stand") != streckenstand(raw, aid)


def _listen(raw, env, aid):
    """Listen, in denen der Assistent Einträge hat: [(Liste, Kennzeichen)]."""
    if aid in ("auslauf", "randstein"):
        return [((raw.get("seitenraum") or {}).get("abschnitte") or [])]
    if aid == "drs":
        return [((raw.get("drs") or {}).get("zonen") or [])]
    if aid in ("kulisse", "tribuenen", "wald"):
        return [((env or {}).get("objekte") or [])]
    return []


def eigene(raw, manifest, env, aid) -> dict:
    """Einträge des Assistenten: {"unveraendert": n, "geaendert": n}."""
    z = zustand(manifest, env, aid) or {}
    abdruecke = set(z.get("abdruecke") or ())
    n_gleich = n_anders = 0
    for liste in _listen(raw, env, aid):
        for e in liste:
            if isinstance(e, dict) and e.get("quelle") == quelle(aid):
                if fingerabdruck(e) in abdruecke:
                    n_gleich += 1
                else:
                    n_anders += 1
    return {"unveraendert": n_gleich, "geaendert": n_anders}


def _bereinigen(liste, aid, abdruecke):
    """Unveränderte eigene Einträge entfernen, geänderte behalten ohne Herkunft (gehören jetzt dem Nutzer)."""
    neu = []
    for e in liste:
        if isinstance(e, dict) and e.get("quelle") == quelle(aid):
            if fingerabdruck(e) in abdruecke:
                continue
            e = {k: v for k, v in e.items() if k != "quelle"}
        neu.append(e)
    liste[:] = neu


def ohne_eigene(raw, manifest, env, aid):
    """(raw, env) als Kopien ohne die unveränderten Einträge des Assistenten (Eingang eines neuen Laufs)."""
    raw, env = copy.deepcopy(raw), copy.deepcopy(env)
    z = zustand(manifest, env, aid) or {}
    abdruecke = set(z.get("abdruecke") or ())
    for liste in _listen(raw, env, aid):
        _bereinigen(liste, aid, abdruecke)
    return raw, env


def eigene_merken(raw, manifest):
    """Unveränderte eigene Einträge merken, bevor ein Befehl der ganzen Strecke (Ziellinie, Fahrtrichtung) ihre Stationen
    umrechnet. Rückgabe: Funktion, die danach ihre Fingerabdrücke erneuert, damit sie ihre Herkunft behalten."""
    gemerkt = []
    for aid in STRECKE:
        z = zustand(manifest, None, aid) or {}
        alt = set(z.get("abdruecke") or ())
        eintraege = [e for liste in _listen(raw, None, aid) for e in liste
                     if e.get("quelle") == quelle(aid) and fingerabdruck(e) in alt]
        if eintraege:
            gemerkt.append((z, eintraege))

    def erneuern():
        for z, eintraege in gemerkt:
            z["abdruecke"] = [fingerabdruck(e) for e in eintraege]
    return erneuern


def ziel_verlegen(raw, manifest, versatz, laenge, boxen_fest=False) -> int:
    """Werte ab Ziel umrechnen, wenn die Ziellinie um ``versatz`` Meter rückt (``kopieren.zielmeter_verschieben``);
    unveränderte DRS-Zonen des Assistenten behalten dabei ihre Herkunft. Vor dem Ändern von ``start_ziel`` aufrufen.
    ``boxen_fest``: Auch die Boxengasse bleibt an ihrem Ort (behaltene Originalstrecke, 27.12.2026); sonst zieht sie mit um."""
    from .kopieren import zielmeter_verschieben
    erneuern = eigene_merken(raw, manifest)
    box = raw.get("boxengasse") or {}
    if boxen_fest and laenge and all(box.get(k) is not None for k in ("einfahrt_vor_start_m", "ausfahrt_nach_start_m")):
        weg = (float(versatz) + float(laenge) / 2) % float(laenge) - float(laenge) / 2
        box["einfahrt_vor_start_m"] = round(float(box["einfahrt_vor_start_m"]) + weg, 1)
        box["ausfahrt_nach_start_m"] = round(float(box["ausfahrt_nach_start_m"]) - weg, 1)
    n = zielmeter_verschieben(raw, versatz, laenge)
    erneuern()
    return n


# ------------------------------------------------------------------ Übernehmen
def gewaehlt(ergebnis, keys) -> list:
    keys = set(keys)
    return [e for e in ergebnis.get("eintraege") or [] if e["key"] in keys]


def uebernehmen(raw, manifest, env, aid, ergebnis, keys, einstellungen) -> dict:
    """Vorschlag in die Projektdaten schreiben (verändert ``raw``/``manifest``/``env``). ``env`` muss bei Assistenten
    der Umgebung ein Wörterbuch sein. Rückgabe: Zahl der geschriebenen Einträge je Art."""
    z = zustand(manifest, env, aid) or {}
    abdruecke_alt = set(z.get("abdruecke") or ())
    for liste in _listen(raw, env, aid):
        _bereinigen(liste, aid, abdruecke_alt)
    neu_abdruecke, zahl_ = [], {"abschnitte": 0, "zonen": 0, "objekte": 0, "boxengasse": 0, "hoehenkarte": 0, "look": 0}
    abschnitte, darueber, zonen, objekte = [], [], [], []
    for e in gewaehlt(ergebnis, keys):
        d = e.get("daten") or {}
        (darueber if d.get("ersetzt") else abschnitte).extend(dict(a, quelle=quelle(aid)) for a in d.get("abschnitte") or [])
        if d.get("zone"):
            zonen.append(dict(d["zone"], quelle=quelle(aid)))
        objekte += [dict(o, quelle=quelle(aid)) for o in d.get("objekte") or []]
        if d.get("boxengasse"):
            raw.setdefault("boxengasse", {}).update(copy.deepcopy(d["boxengasse"]))
            if d.get("start_ziel_s") is not None:
                if d.get("laenge_m"):
                    ziel_verlegen(raw, manifest, d.get("ziel_versatz_m") or 0.0, d["laenge_m"])
                sz = raw.setdefault("start_ziel", {})
                sz["s"] = d["start_ziel_s"]
                sz.pop("punkt", None)
            zahl_["boxengasse"] += 1
        if d.get("hoehenkarte"):
            env.setdefault("gelaende", {})["hoehenkarte"] = copy.deepcopy(d["hoehenkarte"])
            zahl_["hoehenkarte"] += 1
        if d.get("look"):
            manifest.setdefault("bauen", {}).update(copy.deepcopy(d["look"]))
            zahl_["look"] += 1
    if abschnitte or darueber:
        seitenraum = raw.setdefault("seitenraum", {})
        seitenraum["abschnitte"] = abschnitte + list(seitenraum.get("abschnitte") or []) + darueber
        abschnitte = abschnitte + darueber
    if zonen:
        drs = raw.setdefault("drs", {})
        drs["zonen"] = list(drs.get("zonen") or []) + zonen
    if objekte:
        ids = umgebung.naechste_ids(umgebung.alle_ids(env), len(objekte))
        for o, kennung in zip(objekte, ids):
            o["id"] = kennung
        env.setdefault("objekte", []).extend(umgebung.normalisiere_objekt(o) for o in objekte)
        objekte = env["objekte"][-len(objekte):]
    neu_abdruecke = [fingerabdruck(x) for x in abschnitte + zonen + objekte]
    zahl_.update(abschnitte=len(abschnitte), zonen=len(zonen), objekte=len(objekte))
    stand = {"zeit": datetime.date.today().isoformat(), "stand": streckenstand(raw, aid),
             "abdruecke": neu_abdruecke, "einstellungen": copy.deepcopy(einstellungen or {}),
             "eintraege": sum(1 for _ in gewaehlt(ergebnis, keys))}
    ablage = env if aid in IN_UMGEBUNG else manifest
    ablage.setdefault("assistenten", {})[aid] = stand
    return zahl_


def entfernen(raw, manifest, env, aid) -> int:
    """Unveränderte Einträge des Assistenten löschen (Knopf „Remove“); Zahl der entfernten."""
    z = zustand(manifest, env, aid) or {}
    abdruecke = set(z.get("abdruecke") or ())
    vorher = sum(len(liste) for liste in _listen(raw, env, aid))
    for liste in _listen(raw, env, aid):
        _bereinigen(liste, aid, abdruecke)
    ablage = env if aid in IN_UMGEBUNG else manifest
    (ablage.get("assistenten") or {}).pop(aid, None)
    if isinstance(ablage, dict) and ablage.get("assistenten") == {}:
        ablage.pop("assistenten")
    return vorher - sum(len(liste) for liste in _listen(raw, env, aid))


# ------------------------------------------------------------------ Texte der Liste
RUNOFF_NAMEN = {"asphalt": N_("Asphalt"), "kies": N_("Gravel"), "gras": N_("Grass"), None: N_("Wall")}
STUFEN_NAMEN = {"niedrig": N_("low"), "mittel": N_("medium"), "hoch": N_("high")}
VORBARRIERE_NAMEN = {"tecpro": N_("TecPro"), "reifen": N_("Tyres")}
SEITEN_NAMEN = {"links": N_("left"), "rechts": N_("right")}
ELEMENT_NAMEN = {"tribuenen": N_("Grandstands"), "gebaeude": N_("Buildings"), "zelte": N_("Tents"),
                 "baeume": N_("Trees")}
WERBUNG_NAMEN = {"silverstone": N_("Silverstone"), "monaco": N_("Monaco"), "baku": N_("Baku")}


def eintrag_text(aid, e) -> str:
    """Zeile der Vorschau-Liste (fehlen Werte, die Kennung des Eintrags)."""
    try:
        return _eintrag_text(aid, e)
    except (KeyError, TypeError, ValueError):
        return str(e.get("key", ""))


def _eintrag_text(aid, e) -> str:
    w = e.get("werte") or {}
    status = e.get("status")
    if aid == "auslauf":
        if status == "offen":
            return tr("{kurve} · no barrier on purpose, unchanged", kurve=w["kurve"])
        if status == "boxengasse":
            return tr("{kurve} · next to the pit lane, unchanged", kurve=w["kurve"])
        teile = [tr("{kurve} · {v} km/h ({stufe})", kurve=w["kurve"], v=w["v_min"], stufe=tr(STUFEN_NAMEN[w["stufe"]])),
                 tr("{art} {breite}", art=tr(RUNOFF_NAMEN.get(w.get("auslauf"), RUNOFF_NAMEN[None])),
                    breite=zahl(w["breite_m"], 1, "m"))]
        if w.get("vorbarriere"):
            teile.append(tr(VORBARRIERE_NAMEN[w["vorbarriere"]]))
        if w.get("barriere_art") == "fangzaun_auf_mauer":
            teile.append(tr("catch fence"))
        if status == "eng":
            teile.append(tr("limited by space"))
        if w.get("ersetzt"):
            teile.append(tr("replaces your values") if w["ersetzt"] == "eigen" else tr("replaces imported values"))
        return " · ".join(teile)
    if aid == "randstein":
        namen = {"tief": tr("negative kerb at the exit"), "doppelt": tr("double kerb"),
                 "wulst": tr("sausage kerb {h}", h=zahl(w.get("wulst_hoehe") or 0.1, 2, "m"))}
        teile = [w["kurve"]] + list(dict.fromkeys(namen[a] for a in w.get("arten") or []))
        if w.get("ersetzt"):
            teile.append(tr("replaces your values") if w["ersetzt"] == "eigen" else tr("replaces imported values"))
        return " · ".join(teile)
    if aid == "boxengasse":
        text = tr("{nr} · {seite} · straight {laenge} · exit {abstand} before the next corner · {punkte} points",
                  nr=w["nummer"], seite=tr(SEITEN_NAMEN[w["seite"]]), laenge=zahl(w["laenge_m"], 0, "m"),
                  abstand=zahl(w["ausfahrt_kurve_m"], 0, "m"), punkte=w["punkte"])
        if w.get("konflikte"):
            text += " · " + tr("conflicts: {regeln}", regeln=", ".join(w["konflikte"]))
        return text
    if aid == "drs":
        if status == "vorhanden":
            return tr("{kurve} · {punkte} points · you already have a DRS zone here", kurve=w["kurve"], punkte=w["punkte"])
        if not e.get("daten"):
            return tr("{kurve} · {punkte} points · straight too short for DRS", kurve=w["kurve"], punkte=w["punkte"])
        return tr("{kurve} · {punkte} points · −{abbau} km/h after {gerade} · DRS {zone}", kurve=w["kurve"],
                  punkte=w["punkte"], abbau=w["abbau_kmh"], gerade=zahl(w["gerade_m"], 0, "m"),
                  zone=zahl(w["zone_m"], 0, "m"))
    if aid == "gelaende":
        return tr("{n} height points · up to +{hub} / −{senk}", n=w["punkte"], hub=zahl(w["hub_max_m"], 1, "m"),
                  senk=zahl(w["senk_max_m"], 1, "m"))
    if aid == "wald":
        return tr("{n} trees · {arten} kinds · {von}–{bis}", n=w["baeume"], arten=w["arten"],
                  von=zahl(w["von_m"], 0), bis=zahl(w["bis_m"], 0, "m"))
    if e["key"] == "look":
        teile = []
        if w.get("werbung"):
            teile.append(tr("advertising {name}", name=tr(WERBUNG_NAMEN.get(w["werbung"], w["werbung"]))))
        if w.get("zuschauer"):
            teile.append(tr("grandstand crowd"))
        if w.get("biom"):
            teile.append(tr("desert landscape"))
        return tr("Look: {teile}", teile=", ".join(teile))
    if aid == "tribuenen":
        gruende = {"start": tr("start/finish"), "bremse": tr("braking {kurve}", kurve=w.get("kurve", "")),
                   "scheitel": tr("apex {kurve}", kurve=w.get("kurve", "")), "strecke": tr("track")}
        return tr("{nr} · {modell} ({breite}) · view {sicht} % · {grund}", nr=w["nummer"], modell=w["modell"],
                  breite=zahl(w["breite_m"], 0, "m"), sicht=w["sicht"], grund=gruende.get(w.get("grund"), ""))
    if aid == "kulisse":
        text = tr("{element}: {n}", element=tr(ELEMENT_NAMEN.get(w.get("element"), w.get("element", ""))),
                  n=w.get("anzahl", 0))
        if w.get("modelle"):
            text += " · " + tr("{n} models", n=w["modelle"])
        return text
    return e["key"]


def zusammenfassung(aid, ergebnis) -> str:
    k = ergebnis.get("kennwerte") or {}
    if aid == "auslauf":
        st = k.get("stufen") or {}
        return tr("{n} corners · {hoch} high, {mittel} medium, {niedrig} low energy · {vor} front barriers",
                  n=k.get("aktiv", 0), hoch=st.get("hoch", 0), mittel=st.get("mittel", 0),
                  niedrig=st.get("niedrig", 0), vor=k.get("vorbarrieren", 0))
    if aid == "randstein":
        return tr("{n} corners · {tief} negative, {doppelt} double, {wulst} sausage kerbs", n=k.get("kurven", 0),
                  tief=k.get("tief", 0), doppelt=k.get("doppelt", 0), wulst=k.get("wulst", 0))
    if aid == "boxengasse":
        return tr("{n} candidates · pit lane {m} · choose one", n=k.get("kandidaten", 0),
                  m=zahl(k.get("gasse_m", 0), 0, "m"))
    if aid == "drs":
        return tr("{n} overtaking spots · {d} DRS zones", n=k.get("stellen", 0), d=k.get("drs", 0))
    if aid == "gelaende":
        return tr("{n} height points change", n=k.get("punkte", 0))
    if aid == "tribuenen":
        return tr("{n} grandstands · {k} spots checked · package +{mb}", n=k.get("tribuenen", 0),
                  k=k.get("kandidaten", 0), mb=zahl(k.get("paket_mb", 0), 0, "MB"))
    if aid == "wald":
        return tr("{n} trees", n=k.get("baeume", 0))
    if aid == "kulisse":
        return tr("Objects {n} · package +{mb} · grandstands {t}", n=k.get("objekte", 0),
                  mb=zahl(k.get("paket_mb", 0), 0, "MB"), t=k.get("tribuenen", 0))
    return ""


def hinweise(aid, ergebnis, grundpaket=None) -> list:
    """Hinweise des Editors zum Vorschlag, zusätzlich zu den Meldungen des Werkzeugkastens. ``grundpaket``: Schlüssel, wenn das Land ringsum
    daraus kommt; Wüste mitten in grünen Feldern soll niemanden überraschen (zweiter Erstnutzer-Test, Befund 32)."""
    biom = next((w["biom"] for w in (e.get("werte") or {} for e in ergebnis.get("eintraege") or []) if w.get("biom")), None)
    if aid == "kulisse" and biom and (text := traeger.landscape_note(grundpaket, biom)):
        return [text]
    n = (ergebnis.get("kennwerte") or {}).get("eigen") or 0
    if aid in ("auslauf", "randstein") and n:
        return [trn(n, "{n} corner already has your own values: tick it to replace them.",
                    "{n} corners already have your own values: tick them to replace the values.")]
    return []


def stand_text(raw, manifest, env, aid) -> str:
    z = zustand(manifest, env, aid)
    if not z:
        return ""
    datum = z.get("zeit") or ""
    try:
        datum = i18n.datum(datetime.date.fromisoformat(datum), zeit=False)
    except ValueError:
        pass
    alt = veraltet(raw, manifest, env, aid)
    return (tr("Last applied {datum} · outdated – the track changed", datum=datum) if alt else
            tr("Last applied {datum} · up to date", datum=datum))
