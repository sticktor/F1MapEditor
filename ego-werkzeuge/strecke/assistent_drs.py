"""B4 DRS und Überholstellen (Assistent ``drs``, ``docs/mapeditor/assistenten_plan.md`` §4).

Überholstellen sind die Bremszonen vor Kurven. Punktzahl = Tempoabbau (km/h) × Länge der Geraden davor (km) ×
Fahrbahnbreite / 12 m. Die besten 1–3 Stellen bekommen eine DRS-Zone auf der Geraden davor: Aktivierung 60 m nach
Beginn der Geraden, Ende am Bremspunkt, Erkennung am Scheitel der Kurve davor (höchstens 400 m vor der Aktivierung,
sonst 150 m davor). Geraden unter 300 m tragen keine Zone; wo schon eine eigene Zone liegt, kommt keine zweite (DR-03).
"""

from __future__ import annotations

import numpy as np

from .assistenten import quelle

FARBE_DRS = "#3DDC84"
FARBE_STELLE = "#7FB2E5"
MIN_ZONE_M = 300.0
MIN_ABBAU_KMH = 40.0


def _gerade_davor(lage, s_bremse) -> float:
    """Beginn der Beschleunigungsstrecke vor ``s_bremse``: rückwärts bis zum Tempotiefpunkt der Kurve davor, dann
    vorwärts bis zur ersten geraden Stelle (schnelle Knicke dazwischen bleiben Teil der Geraden)."""
    ss = float(s_bremse) - np.arange(0.0, 2500.0, 4.0)
    v = lage.tempo(ss)
    j = 0
    while j + 1 < len(v) and v[j + 1] <= v[j] + 0.5:
        j += 1
    grenze = float(lage.param["drs"]["kruemmung_gerade"]) * 1.5
    vorwaerts = ss[j] + np.arange(0.0, (float(s_bremse) - ss[j]) + 0.1, 4.0)
    k = np.abs(lage.ml.stationen(vorwaerts).kappa)
    i = int(np.argmax(k <= grenze)) if (k <= grenze).any() else len(vorwaerts) - 1
    return float(vorwaerts[i])


def vorschlagen(lage, einstellungen):
    anzahl = int(np.clip(int(einstellungen.get("anzahl", 2)), 1, 3))
    breite = float(np.mean(lage.st.wl + lage.st.wr))
    kurven = sorted(lage.kurven(), key=lambda k: k["s_scheitel"])
    stellen = []
    for i, kv in enumerate(kurven):
        abbau = kv["v_vor"] - kv["v_min"]
        if abbau < MIN_ABBAU_KMH:
            continue
        start = _gerade_davor(lage, kv["s_bremse"])
        laenge = (kv["s_bremse"] - start) % lage.L
        punkte = abbau * (laenge / 1000.0) * (breite / 12.0)
        davor = kurven[i - 1] if len(kurven) > 1 else None
        aktivierung = start + 60.0
        erkennung = aktivierung - 150.0
        if davor is not None:
            abstand = (aktivierung - davor["s_scheitel"]) % lage.L
            if 30.0 <= abstand <= 400.0:
                erkennung = davor["s_scheitel"]
        stellen.append({"kv": kv, "abbau": abbau, "laenge": laenge, "punkte": punkte, "aktivierung": aktivierung,
                        "ende": kv["s_bremse"], "erkennung": erkennung})
    stellen.sort(key=lambda s: -s["punkte"])
    eintraege, linien, marken = [], [], []
    vorhanden = [(float(z["aktivierung_m"]) % lage.L, float(z["ende_m"]) % lage.L)
                 for z in (lage.param.get("drs") or {}).get("zonen") or []]

    def belegt(a, b):
        """Berührt [a, b] eine vorhandene Zone (umlaufend)?"""
        return any((x - a) % lage.L <= (b - a) % lage.L or (a - x) % lage.L <= (y - x) % lage.L for x, y in vorhanden)
    drs = 0
    for st in stellen:
        kv = st["kv"]
        zone_m = st["laenge"] - 60.0
        lang = zone_m >= MIN_ZONE_M
        doppelt = lang and belegt(st["aktivierung"], st["ende"])
        lang = lang and not doppelt
        mit_drs = drs < anzahl and lang
        if mit_drs:
            drs += 1
        zone = {"erkennung_m": lage.ziel_s(st["erkennung"]), "aktivierung_m": lage.ziel_s(st["aktivierung"]),
                "ende_m": lage.ziel_s(st["ende"]), "quelle": quelle("drs")}
        key = kv["name"]
        eintraege.append({"key": key, "aktiv": mit_drs, "status": "vorhanden" if doppelt else "neu" if lang else "kurz",
                          "werte": {"kurve": kv["name"], "punkte": round(st["punkte"]), "abbau_kmh": round(st["abbau"]),
                                    "gerade_m": round(st["laenge"]), "zone_m": round(zone_m)},
                          "daten": {"zone": zone} if lang else {}})
        p = lage.punkte([kv["s_bremse"]], [0.0])[0]
        marken.append({"key": key, "x": p[0], "z": p[1], "text": "%s · %d" % (kv["name"], round(st["punkte"])),
                       "farbe": FARBE_STELLE})
        if lang:
            ss = st["aktivierung"] + np.arange(0.0, zone_m + 0.1, 8.0)
            linien.append({"key": key, "punkte": lage.punkte(ss, 0.0), "farbe": FARBE_DRS, "breite_px": 6})
            q = lage.punkte([st["erkennung"]], [0.0])[0]
            marken.append({"key": key, "x": q[0], "z": q[1], "text": "D", "farbe": FARBE_DRS})
    kennwerte = {"stellen": len(eintraege), "drs": drs}
    return eintraege, {"linien": linien, "marken": marken}, kennwerte
