"""B1 Auslauf und Barrieren nach Tempo (Assistent ``auslauf``, ``docs/mapeditor/assistenten_plan.md`` §4).

Je Kurve eine Energiestufe aus dem Tempo der Fahrlinie: Kennwert = max(Tempo im Scheitel, 0,7 × Tempo am Bremspunkt)
(eine Haarnadel nach langer Geraden braucht so viel Auslauf wie eine schnelle Kurve). Stufe niedrig < 130 km/h ≤ mittel
< 190 km/h ≤ hoch. Daraus je Stil Auslaufart, Barrierenabstand (innerhalb der Spanne nach Tempo, begrenzt durch
*Max. width*, den freien Platz und den Rand des Spielfelds) und eine Vorbarriere. Der Abschnitt liegt auf der Kurvenaußenseite vom Bremspunkt
−30 m bis Kurvenende +60 m.

Kurven neben der Boxengasse bleiben unverändert, ebenso Seiten, die der Nutzer ausdrücklich ohne Barriere lässt. Gibt es
schon Auslauf-/Barrierenwerte, ersetzt der Vorschlag sie (``ersetzt``): bei unveränderten Abschnitten eines
Spielstrecken-Imports mit Häkchen, bei Werten des Nutzers erst mit eigenem Häkchen oder *Also replace existing values*.
"""

from __future__ import annotations

import numpy as np

from .assistenten import quelle
from .definition import VORBARRIERE_LUECKE_M, VORBARRIERE_TIEFEN_M

STILE = ("modern", "klassisch", "strasse")
STUFEN = ("niedrig", "mittel", "hoch")
#: Stil → Stufe → (Auslauf, Breite von, Breite bis, Vorbarriere, Barrierenart, Vorbarriere so weit vor der Mauer)
VORSCHLAG = {
    "modern": {"niedrig": ("asphalt", 8.0, 12.0, None, None, 0.0),
               "mittel": ("asphalt", 15.0, 20.0, None, None, 0.0),
               "hoch": ("kies", 30.0, 45.0, "tecpro", None, 0.0)},
    "klassisch": {"niedrig": ("gras", 6.0, 6.0, None, None, 0.0),
                  "mittel": ("kies", 15.0, 25.0, None, None, 0.0),
                  "hoch": ("kies", 35.0, 50.0, "reifen", None, 0.0)},
    "strasse": {"niedrig": ("asphalt", 1.5, 1.5, None, None, 0.0),
                "mittel": ("asphalt", 3.0, 3.0, "tecpro", None, 0.0),
                "hoch": ("asphalt", 6.0, 8.0, "tecpro", "fangzaun_auf_mauer", 3.5)},
}
#: Kennwert (km/h) je Stufe: untere und obere Grenze (für die Breite innerhalb der Spanne)
GRENZEN = {"niedrig": (60.0, 130.0), "mittel": (130.0, 190.0), "hoch": (190.0, 300.0)}
#: Rot bleibt Fehlern vorbehalten (Erstnutzer-Test, Befund 33)
FARBEN = {"niedrig": "#4FC3F7", "mittel": "#4CAF50", "hoch": "#FF9F43"}
FELDER = ("auslauf", "barriere_abstand", "barriere_art", "vorbarriere_art", "tecpro_abstand", "barriere")
VOR_M, NACH_M = 30.0, 60.0
#: Abstand der Barriere zum Rand des Spielfelds (Mauerdicke, Kappen, Geländeanschluss)
FELDRAND_M = 6.0


def kennwert(v_vor, v_min) -> float:
    return max(float(v_min), 0.7 * float(v_vor))


def stufe(wert) -> str:
    return "hoch" if wert >= GRENZEN["hoch"][0] else "mittel" if wert >= GRENZEN["mittel"][0] else "niedrig"


def vorschlagen(lage, einstellungen, versatz=(0.0, 0.0, 0.0)):
    stil = einstellungen.get("stil", "modern")
    if stil not in VORSCHLAG:
        raise ValueError("Unknown run-off style: %s" % stil)
    max_breite = float(einstellungen.get("max_breite_m", 45.0))
    mit_vor = bool(einstellungen.get("vorbarriere", True))
    nur = set(einstellungen.get("kurven") or ())
    ersetzen = bool(einstellungen.get("ersetzen", False))
    gruen = float(lage.param["gruenstreifen"].get("breite", 2.0))
    eintraege, baender, marken = [], [], []
    zaehler = {k: 0 for k in STUFEN}
    for kv in lage.kurven():
        if nur and kv["name"] not in nur:
            continue
        wert = kennwert(kv["v_vor"], kv["v_min"])
        st = stufe(wert)
        auslauf, b0, b1, vor, art, vor_mauer = VORSCHLAG[stil][st]
        lo, hi = GRENZEN[st]
        breite = b0 + (b1 - b0) * float(np.clip((wert - lo) / (hi - lo), 0.0, 1.0))
        breite = min(breite, max_breite)
        aussen = lage.aussen(kv)
        von = min(kv["s_bremse"], kv["s_anfang"]) - VOR_M
        bis = kv["s_ende"] + NACH_M
        if (bis - von) % lage.L > lage.L / 2:
            bis = von + lage.L / 2
        idx = lage.indizes(von, bis)
        frei = np.asarray(lage.qp.seiten[aussen]["frei"], float)[idx]
        platz = float(np.percentile(np.minimum(frei, 500.0), 10)) if len(frei) else breite     # frei: inf ohne Nachbar
        # Feldrand: sonst bricht der Bau ab (KO-02). Ragt die Strecke schon heute darüber hinaus (sie braucht einen anderen
        # Spielweltversatz), bleibt es mindestens beim jetzigen Barrierenabstand
        platz = min(platz, max(lage.bis_feldrand(aussen, idx, versatz) - FELDRAND_M,
                               float(np.median(lage.qp.seiten[aussen]["e"][idx, 5]))))
        status = "neu"
        if breite > platz + 0.05:
            breite = max(platz, 1.5)
            status = "eng"
        da = lage.vorhandene(aussen, idx, FELDER)
        if lage.boxen_maske(aussen)[idx].any():
            status, da = "boxengasse", None
        elif da in ("eigen", "offen"):
            status = da
        breite = round(breite, 1)
        abschnitt = {"von_s": lage.eingabe_s(von), "bis_s": lage.eingabe_s(bis), "seite": aussen,
                     "barriere_abstand": breite, "quelle": quelle("auslauf")}
        if auslauf:
            abschnitt["auslauf"] = auslauf
        if art:
            abschnitt["barriere_art"] = art
        vorbarriere = vor if (vor and mit_vor) else None
        if vorbarriere:
            abstand = breite - VORBARRIERE_TIEFEN_M[vorbarriere] - max(VORBARRIERE_LUECKE_M, vor_mauer)
            if abstand >= 0.5:
                abschnitt["vorbarriere_art"] = vorbarriere
                abschnitt["vorbarriere_abstand"] = round(abstand, 1)
                if vor_mauer > VORBARRIERE_LUECKE_M:            # die Mauer steht um die Lücke hinter der Vorbarriere
                    abschnitt["vorbarriere_luecke"] = vor_mauer
            else:
                vorbarriere = None
        if stil == "strasse":
            abschnitt["gruenstreifen_breite"] = 0.0              # Asphalt bis an die Mauer
        if da in ("import", "eigen"):
            # alles ausdrücklich setzen, damit nichts aus den vorhandenen Abschnitten durchscheint
            abschnitt.setdefault("gruenstreifen_breite", gruen)
            abschnitt.setdefault("barriere_art", "mauer")
            abschnitt.setdefault("vorbarriere_art", "keine")
        aktiv = status in ("neu", "eng") or (status == "eigen" and ersetzen)
        if aktiv:
            zaehler[st] += 1
        key = kv["name"]
        eintraege.append({"key": key, "aktiv": aktiv, "status": status,
                          "werte": {"kurve": kv["name"], "v_min": round(kv["v_min"]), "v_vor": round(kv["v_vor"]),
                                    "stufe": st, "auslauf": auslauf, "breite_m": breite, "seite": aussen,
                                    "vorbarriere": vorbarriere, "barriere_art": art, "ersetzt": da},
                          "daten": {} if status in ("boxengasse", "offen") else
                          {"abschnitte": [abschnitt], "ersetzt": da in ("import", "eigen")}})
        innen, aussen_linie = lage.band(aussen, von, bis, 0.0, max(breite, 1.0))
        baender.append({"key": key, "innen": innen, "aussen": aussen_linie, "farbe": FARBEN[st]})
        vz = 1.0 if aussen == "links" else -1.0
        p = lage.punkte([kv["s_scheitel"]], vz * (lage.kante(aussen, [kv["s_scheitel"]])[0] + breite + 6.0))[0]
        marken.append({"key": key, "x": p[0], "z": p[1], "text": kv["name"], "farbe": FARBEN[st]})
    kennwerte = {"kurven": len(eintraege), "aktiv": sum(1 for e in eintraege if e["aktiv"]),
                 "stufen": zaehler, "vorbarrieren": sum(1 for e in eintraege if e["aktiv"] and e["werte"]["vorbarriere"]),
                 "eigen": sum(1 for e in eintraege if e["status"] == "eigen" and not e["aktiv"])}
    return eintraege, {"baender": baender, "marken": marken}, kennwerte
