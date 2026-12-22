"""B2 Randsteine nach Fahrlinie (Assistent ``randstein``, ``docs/mapeditor/assistenten_plan.md`` §4).

Aus der Querlage der Fahrlinie: Wo sie am Kurvenausgang den äußeren Rand berührt, kommt ein abgesenkter Randstein
dahinter (Track Limits ohne Strafe für ein Rad daneben). Schnelle Kurven (Scheitel ≥ 200 km/h) bekommen innen einen
Doppelrandstein (erhöht + abgesenkt). Wo die Linie im Scheitel innen am Rand liegt, setzt die Einstellung *Track
limits* Wulstrandsteine hinter den Randstein: ``locker`` keine, ``mittel`` in langsamen Kurven (< 140 km/h) 0,10 m,
``streng`` bis 200 km/h 0,15 m und zusätzlich am Ausgang. Der Wulst liegt immer mindestens 2,2 m neben der Fahrlinie
(Regel WU-01 verlangt 2 m). Vorhandene Randsteinwerte ersetzt der Vorschlag wie beim Auslauf (``ersetzt``) und setzt dann
auch die Randsteinbreite, weil ein Import dort „kein Randstein“ (0 m) eingetragen haben kann.
"""

from __future__ import annotations

import numpy as np

from .assistenten import quelle

STRENGE = ("locker", "mittel", "streng")
#: Strenge → (Wulst innen bis Scheiteltempo km/h, Wulsthöhe m, Wulst am Ausgang)
WULST = {"locker": (0.0, 0.0, False), "mittel": (140.0, 0.10, False), "streng": (200.0, 0.15, True)}
DOPPEL_AB_KMH = 200.0
BERUEHRT_M = 0.6            # Linie so nah am Rand (über dem Sicherheitsabstand) gilt als „berührt“
WULST_ABSTAND_LINIE_M = 2.2
FELDER = ("randstein_breite", "randstein_hoehe", "tief_breite", "tief_tiefe", "wulst_hoehe")
FARBEN = {"tief": "#9C6ADE", "doppelt": "#E07B39", "wulst": "#FFD166"}


def _randabstand(lage, seite, ss):
    """Abstand der Fahrzeugmitte auf der Fahrlinie zum Fahrbahnrand auf ``seite`` (m)."""
    q = lage.querlage(ss)
    w = lage.kante(seite, ss)
    return w - q if seite == "links" else w + q


def vorschlagen(lage, einstellungen):
    strenge = einstellungen.get("strenge", "mittel")
    if strenge not in WULST:
        raise ValueError("Unknown track-limit setting: %s" % strenge)
    wulst_bis, wulst_hoehe, wulst_ausgang = WULST[strenge]
    sicherheit = float(lage.param["ideallinie"].get("sicherheitsabstand_m", 1.5))
    schwelle = sicherheit + BERUEHRT_M
    rs_breite = float(lage.param["randstein"].get("breite", 1.5))
    ersetzen = bool(einstellungen.get("ersetzen", False))
    eintraege, baender, linien = [], [], []
    zaehler = {"tief": 0, "doppelt": 0, "wulst": 0}
    for kv in lage.kurven():
        innen, aussen = kv["richtung"], lage.aussen(kv)
        teile = []                       # (Art, Seite, von, bis, Felder)
        ss_scheitel = kv["s_scheitel"] + np.arange(-15.0, 15.1, 2.0)
        d_innen = float(_randabstand(lage, innen, ss_scheitel).min())
        laenge_aus = (kv["s_ende"] + 40.0 - kv["s_scheitel"]) % lage.L
        ss_aus = kv["s_scheitel"] + np.arange(0.0, laenge_aus + 0.1, 2.0)
        d_aussen = float(_randabstand(lage, aussen, ss_aus).min())
        if d_aussen <= schwelle:
            teile.append(("tief", aussen, kv["s_scheitel"], kv["s_ende"] + 40.0,
                          {"tief_breite": 1.0, "tief_tiefe": 0.05}))
        if kv["v_min"] >= DOPPEL_AB_KMH:
            teile.append(("doppelt", innen, kv["s_anfang"] - 10.0, kv["s_ende"] + 10.0,
                          {"randstein_hoehe": 0.04, "tief_breite": 1.0, "tief_tiefe": 0.05}))
        if d_innen <= schwelle and kv["v_min"] < wulst_bis:
            abstand = round(max(0.1, WULST_ABSTAND_LINIE_M - d_innen - rs_breite), 1)
            teile.append(("wulst", innen, kv["s_scheitel"] - 12.0, kv["s_scheitel"] + 12.0,
                          {"wulst_hoehe": wulst_hoehe, "wulst_breite": 0.6, "wulst_abstand": abstand}))
        if wulst_ausgang and d_aussen <= schwelle and kv["v_min"] < wulst_bis:
            teile.append(("wulst", aussen, kv["s_ende"] + 40.0, kv["s_ende"] + 70.0,
                          {"wulst_hoehe": 0.10, "wulst_breite": 0.6,
                           "wulst_abstand": 1.0 + (1.0 if any(t[0] == "tief" for t in teile) else 0.0)}))
        if not teile:
            continue
        abschnitte, arten, da = [], [], set()
        for art, seite, von, bis, felder in teile:
            idx = lage.indizes(von, bis)
            if lage.boxen_maske(seite)[idx].any():
                continue
            vorher = lage.vorhandene(seite, idx, FELDER)
            if vorher:
                da.add(vorher)
                felder = dict({"randstein_breite": rs_breite}, **felder)
            abschnitte.append({"von_s": lage.eingabe_s(von), "bis_s": lage.eingabe_s(bis), "seite": seite, **felder,
                               "quelle": quelle("randstein")})
            arten.append(art)
            if art == "wulst":
                mitte = rs_breite + felder["wulst_abstand"] + felder["wulst_breite"] / 2.0
                innen_l, _ = lage.band(seite, von, bis, mitte, mitte, schritt=2.0)
                linien.append({"key": kv["name"], "punkte": innen_l, "farbe": FARBEN["wulst"], "breite_px": 5})
            else:
                rand_innen, rand_aussen = lage.band(seite, von, bis, 0.0, rs_breite + felder.get("tief_breite", 0.0))
                baender.append({"key": kv["name"], "innen": rand_innen, "aussen": rand_aussen, "farbe": FARBEN[art]})
        if not abschnitte:
            continue
        status = "eigen" if "eigen" in da else "neu"
        aktiv = status == "neu" or ersetzen
        for art in arten if aktiv else ():
            zaehler[art] += 1
        eintraege.append({"key": kv["name"], "aktiv": aktiv, "status": status,
                          "werte": {"kurve": kv["name"], "v_min": round(kv["v_min"]), "arten": arten,
                                    "wulst_hoehe": wulst_hoehe if "wulst" in arten else None,
                                    "ersetzt": "eigen" if "eigen" in da else "import" if da else None},
                          "daten": {"abschnitte": abschnitte, "ersetzt": bool(da)}})
    kennwerte = {"kurven": sum(1 for e in eintraege if e["aktiv"]), **zaehler,
                 "eigen": sum(1 for e in eintraege if e["status"] == "eigen" and not e["aktiv"])}
    return eintraege, {"baender": baender, "linien": linien}, kennwerte
