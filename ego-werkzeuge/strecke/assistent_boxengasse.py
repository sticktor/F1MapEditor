"""B3 Boxengasse platzieren (Assistent ``boxengasse``, ``docs/mapeditor/assistenten_plan.md`` §4).

Suche (22.12.2026, vorher ein Platz je Gerade ohne Gegenprüfung): Ziellinie alle 20 m (mit *Move finish line*, sonst nur
die jetzige), Gasse in Normallänge oder so kurz, wie Boxen und Übergänge es erlauben, vier Lagen der Gasse um das Ziel,
beide Seiten. Ausgeschlossen sind Lagen, bei denen

* die Startaufstellung in einer Kurve oder auf Querneigung läge (SA-01),
* die Ausfahrt in einer Kurve oder weniger als 120 m vor einer liegt oder die Einfahrtslinie in einer beginnt (BO-08),
* eine Kurve zur Gassenseite enger ist als der Außenrand samt Garagen (BO-09),
* Gasse und Garagen den Spielbereich verlassen oder eine Kreuzung (Brücke) in der Gasse liegt.

Bewertung (100 Punkte): Länge der Geraden am Ziel (40), Abstand der Ausfahrt zur nächsten Kurve (25, voll ab 250 m), Tempo
an der Einfahrt (20, langsam besser), Platz bis 120 m daneben (15); gekürzte Gassen verlieren 10 Punkte.

Die besten Lagen (mindestens 300 m auseinander) rechnet ``pruefen`` neu und befragt die **echten Prüfregeln**, dazu die
Streckenlogik mit den Boxen-Schritten des Baus (ZO-06); nur Plätze ohne Befund erscheinen. Gibt es keinen, kommen die besten mit ihren Konflikten,
ohne Häkchen.
"""

from __future__ import annotations

import copy

import numpy as np

from . import definition, mittellinie, querprofil
from .mittellinie import laeufe
from .querprofil import BOX_FALTUNG_ANTEIL, BOXEN_MIN, PIT_AUSFAHRT_VOR_KURVE_M

FARBEN = ("#FF9F43", "#54A0FF", "#A29BFE")
#: Spielbereich (Loch des Außengeländes) in Weltkoordinaten (wie ``umgebung.WELT_*`` des Editors)
WELT_X, WELT_Z = (-920.0, 1128.0), (-1008.0, 1040.0)
SCHRITT_M = 20.0
NORMAL_M = 600.0                         # Gasse in Normallänge (±300 m um das Ziel)
ANTEILE = (0.5, 0.6, 0.4, 0.7)           # Anteil der Gasse vor der Ziellinie
MIN_ARM_M = 120.0                        # Ein- und Ausfahrt mindestens so weit von der Ziellinie
ABSTAND_M = 300.0                        # Vorschläge mindestens so weit auseinander
MAX_PRUEFUNGEN = 8


def _gassenlaenge(param) -> float:
    pb = param["boxengasse"]
    boxen = max(BOXEN_MIN, int(pb.get("boxen") or 11), int((param.get("startaufstellung") or {}).get("anzahl", 24)) // 2)
    return boxen * float(pb["box_abstand_m"]) + 2.0 * (float(pb["anlauf_m"]) + float(pb["uebergang_m"]))


def _im_spielbereich(punkte, versatz, rand=5.0) -> np.ndarray:
    p = np.asarray(punkte, float)
    wx, wz = p[:, 0] + float(versatz[0]), p[:, 1] + float(versatz[2])
    return ((wx >= WELT_X[0] + rand) & (wx <= WELT_X[1] - rand) & (wz >= WELT_Z[0] + rand) & (wz <= WELT_Z[1] - rand))


class _Runde:
    """Umlaufende Stationsmaske mit schneller Frage „liegt in [von, bis] etwas davon?“."""

    def __init__(self, maske, ds):
        m = np.asarray(maske, bool)
        self.n, self.ds = len(m), ds
        self.summe = np.concatenate([[0], np.cumsum(np.concatenate([m, m]))])

    def trifft(self, von, bis) -> bool:
        a = int(np.floor(von / self.ds))
        k = min(int(np.ceil((bis - von) / self.ds)) + 1, self.n)
        a %= self.n
        return bool(self.summe[a + k] > self.summe[a])


def anwenden(raw, daten) -> dict:
    """Definition mit dem Vorschlag (Boxengasse, Ziellinie), wie der Editor sie schreibt."""
    r = copy.deepcopy(raw)
    r.setdefault("boxengasse", {}).update(daten["boxengasse"])
    if daten.get("start_ziel_s") is not None:
        r["start_ziel"] = {k: v for k, v in (r.get("start_ziel") or {}).items() if k != "punkt"}
        r["start_ziel"]["s"] = daten["start_ziel_s"]
    return r


def grobe_linie(ml, param):
    """Fahrlinie für ``volumen_luecken``: eine Iteration, 8 m; sie bestimmt dort nur die Lage der KI-Tore."""
    from . import rennlinie
    return rennlinie.ideallinie_berechnen(
        ml, dict(param, ideallinie=dict(param["ideallinie"], mindestzeit=False, iterationen=1, schritt_m=8.0)))


def linie_verschieben(rl, ml_alt, ml_neu, versatz):
    """``rl`` (auf ``ml_alt``) für dieselbe Strecke mit der Ziellinie ``versatz`` m weiter (``ml_neu``), ohne neue Rechnung:
    Die Linie auf der Fahrbahn bleibt, nur Stationen und Anfang wandern."""
    from .mittellinie import periodisch_interp
    n = len(rl.s_ml)
    s = np.mod(np.asarray(rl.s_ml, float) - versatz, ml_neu.laenge)
    anfang = int(np.argmin(s))
    neu = copy.copy(rl)
    for name, wert in vars(rl).items():
        if name not in ("s", "zeit", "alpha_ml") and isinstance(wert, np.ndarray) and len(wert) == n:
            setattr(neu, name, np.roll(wert, -anfang, axis=0))
    neu.s_ml = np.roll(s, -anfang)
    neu.alpha_ml = periodisch_interp(np.mod(ml_neu.s + versatz, ml_alt.laenge), ml_alt.s, rl.alpha_ml, ml_alt.laenge)
    return neu


def volumen_luecken(ml, qp, param, kurven, linie=None) -> int:
    """Punkte der TrackSpace- und KI-Linie außerhalb aller TS-Volumen (ZO-06), nachdem der Bau die Boxenlinie verlängert
    und angepasst hat (``spiel_welt.logik_vorbereiten``). Erst dort entsteht die Lücke, die Generatorlogik allein ist sauber.
    ``linie``: fertige Fahrlinie zu ``ml`` (sonst ``grobe_linie``); kein Netz."""
    from . import kreuzung, logik, pruefregeln, spiel_welt
    kreuzungen = kreuzung.kreuzungen(ml, param, qp)
    if kreuzungen:
        kreuzung.konflikte_setzen(kreuzungen, ml, qp, param)
    rl = grobe_linie(ml, param) if linie is None else linie
    lg = logik.logik_berechnen(ml, qp, rl, param, kurven, kreuzungen=kreuzungen or [])
    spur = float((lg.get("boxengasse") or {}).get("ausfahrt_spur_m") or 0.0)
    spiel_welt.boxenlinie_verlaengern(lg, nach_m=max(spiel_welt.BOXEN_VERLAENGERUNG_NACH_M, spur + 50.0), stetig=True)
    spiel_welt.boxen_korrektur(lg, {})
    spiel_welt.ts_an_boxenlinie_anpassen(lg)
    m = []
    pruefregeln._ts_abdeckung(pruefregeln._Logik(lg), m)
    return sum(int(x["ist"]) for x in m)


def pruefen(raw, daten, basis=".", mit_startplaetzen=True, linie=None) -> list:
    """Kürzel der Prüfregeln, die der Vorschlag auslöst (SA-01, BO-06, BO-08, BO-09, ZO-06).

    ``linie``: Funktion ``(ml_neu, versatz) → Fahrlinie`` für ZO-06 (sonst rechnet jede Prüfung ihre eigene)."""
    from . import logik, pruefregeln
    d = definition.aus_dict(anwenden(raw, daten), basisordner=basis)
    ml = mittellinie.Mittellinie(d)
    pk = d.param["kurven"]
    kurven = mittellinie.kurven_finden(ml, pk["kruemmung_schwelle"], pk["mindestwinkel_grad"], pk["zusammenfassen_m"])
    qp = querprofil.querprofil_berechnen(ml, d.param, kurven)
    m, befunde = [], []
    pruefregeln._geometrie_pruefen(ml, d.param, m, lambda s: None)
    regeln = {"GRID_IN_KURVE": "SA-01", "BOX_BEGRENZT": "BO-06"}
    befunde += [regeln[x["id"]] for x in m if x["id"] in regeln and (mit_startplaetzen or x["id"] != "GRID_IN_KURVE")]
    box = qp.box
    if not box:
        return befunde + ["BO-00"]
    geteilt = mittellinie.kurven_teilen(ml, kurven, pk.get("teilen_ab_grad"))
    lk = logik._linien_kurven(ml, geteilt,
                              box["s_einfahrt"] + box["pit_exit_boundary_end_u"],
                              box["s_einfahrt"] + box["pit_entry_boundary_start_u"])
    if lk["einfahrt_in_kurve"] is not None or (lk["ausfahrt_bis_kurve_m"] is not None
                                               and lk["ausfahrt_bis_kurve_m"] < pruefregeln.BOX_AUSFAHRT_VOR_KURVE_M):
        befunde.append("BO-08")
    if (box.get("faltung") or {}).get("anteil", 0.0) > BOX_FALTUNG_ANTEIL:
        befunde.append("BO-09")
    if not befunde:                                                    # teuerste Prüfung zuletzt
        fertig = linie(ml, float(daten.get("ziel_versatz_m") or 0.0)) if linie else None
        if volumen_luecken(ml, qp, d.param, geteilt, fertig):
            befunde.append("ZO-06")
    return befunde


def _kandidaten(lage, ziel_verschieben, versatz, streng=True) -> list:
    """Lagen mit Bewertung; ``streng`` False lässt Verstöße gegen SA-01/BO-08 zu (für „nur mit Konflikten“)."""
    from .pruefregeln import GRID_MAX_QUERNEIGUNG_GRAD, GRID_MIN_RADIUS_M
    param, pb, ml = lage.param, lage.param["boxengasse"], lage.ml
    L, ds, st = lage.L, lage.ds, lage.st
    n = len(st.s)
    kappa = np.abs(ml.kappa_glatt)
    grid = param.get("startaufstellung") or {}
    grid_m = float(grid.get("abstand_pole_m", 6.0)) + (int(grid.get("anzahl", 24)) - 1) * float(grid.get("abstand_m", 8.0)) + 5.0
    schief = _Runde((kappa > 1.0 / GRID_MIN_RADIUS_M) | (np.degrees(np.abs(ml.bank)) > GRID_MAX_QUERNEIGUNG_GRAD), ds)
    in_kurve = np.zeros(n, bool)
    vor_kurve = np.zeros(n, bool)
    anfaenge = []
    for kv in lage.kurven_ml:
        a, e = int(kv["i_anfang"]), int(kv["i_ende"])
        in_kurve[np.arange(a, max(e, a) + 1) % n] = True
        vor_kurve[np.arange(a - int(np.ceil((PIT_AUSFAHRT_VOR_KURVE_M + 5.0) / ds)), a + 1) % n] = True
        anfaenge.append((a % n) * ds)
    kreuz = np.zeros(n, bool)
    try:
        from . import kreuzung
        for k in kreuzung.kreuzungen(ml, param):
            for s in (k["s_unten"], k["s_oben"]):
                kreuz[lage.indizes(s - 40.0, s + 40.0)] = True
    except (KeyError, ValueError, TypeError):
        pass
    kreuz = _Runde(kreuz, ds)
    tiefe = float(pb["abstand_fahrbahn"]) + float(pb["breite"]) + float(pb.get("hinter_box_m", 4.0))
    garage = tiefe + (float(pb.get("gebaeude_tiefe_m", 15.0)) if pb.get("gebaeude", True) else 0.0)
    seiten = {}
    for seite, vz in (("links", 1.0), ("rechts", -1.0)):
        w = st.wl if vz > 0 else st.wr
        eng = np.maximum(vz * st.kappa, 0.0) * (w + garage) > BOX_FALTUNG_ANTEIL
        aussen = st.punkt(vz * (w + garage + 5.0))[:, [0, 2]]
        weit = st.punkt(vz * (w + 120.0))[:, [0, 2]]
        seiten[seite] = (_Runde(eng, ds), _Runde(~_im_spielbereich(aussen, versatz), ds),
                         _Runde(~_im_spielbereich(weit, versatz), ds))
    gerade = np.zeros(n)
    for a, e in laeufe(kappa <= float(param["drs"]["kruemmung_gerade"])):
        gerade[np.arange(a, e) % n] = (e - a) * ds
    noetig = _gassenlaenge(param)
    normal, kurz = max(noetig + 80.0, NORMAL_M), noetig + 20.0
    aus = []
    for f in (np.arange(0.0, L, SCHRITT_M) if ziel_verschieben else (0.0,)):
        if ziel_verschieben and (streng and schief.trifft(f - grid_m, f) or gerade[int(f / ds) % n] < 150.0):
            continue
        for laenge in (normal, kurz):
            for anteil in ANTEILE:
                vor, nach = laenge * anteil, laenge * (1.0 - anteil)
                if min(vor, nach) < MIN_ARM_M:
                    continue
                p0, p1 = f - vor, f + nach
                i1, i0 = int(round(p1 / ds)) % n, int(round((p0 - 70.0) / ds)) % n
                if streng and (in_kurve[i1] or vor_kurve[i1] or in_kurve[i0]) or kreuz.trifft(p0, p1):
                    continue
                naechste = min(((a - p1) % L for a in anfaenge), default=L)
                v_ein = float(lage.tempo([p0])[0])
                for seite, (eng, draussen, knapp) in seiten.items():
                    if eng.trifft(p0, p1) or draussen.trifft(p0, p1):
                        continue
                    punkte = (40.0 * min(gerade[int(f / ds) % n] / 800.0, 1.0) + 25.0 * min(naechste / 250.0, 1.0)
                              + 20.0 * float(np.clip((320.0 - v_ein) / 220.0, 0.0, 1.0))
                              + (0.0 if knapp.trifft(p0, p1) else 15.0) - (10.0 if laenge == kurz else 0.0))
                    aus.append({"f": float(f), "vor": vor, "nach": nach, "seite": seite, "punkte": punkte,
                                "gerade": float(gerade[int(f / ds) % n]), "naechste": naechste, "v_ein": v_ein})
    aus.sort(key=lambda c: (-c["punkte"], c["f"], c["seite"]))
    return aus


def _daten(lage, c, ziel_verschieben) -> dict:
    return {"boxengasse": {"aktiv": True, "seite": c["seite"], "einfahrt_vor_start_m": round(c["vor"], 0),
                           "ausfahrt_nach_start_m": round(c["nach"], 0)},
            "start_ziel_s": lage.eingabe_s(c["f"]) if ziel_verschieben else None,
            # Werte ab Ziel (DRS, Straight Mode, Kurven, Sektoren) rechnet der Editor beim Übernehmen um
            "ziel_versatz_m": round(c["f"], 1) if ziel_verschieben else 0.0, "laenge_m": round(lage.L, 3)}


def vorschlagen(lage, einstellungen, versatz=(0.0, 0.0, 0.0)):
    ziel_verschieben = bool(einstellungen.get("ziel_verschieben", True))
    anzahl = max(1, int(einstellungen.get("anzahl", 3)))
    pb = lage.param["boxengasse"]
    L = lage.L

    def weit_genug(c, liste):
        # bei festem Ziel unterscheiden sich die Vorschläge nur in Seite und Lage der Gasse: je Seite einer
        if not ziel_verschieben:
            return all(c["seite"] != g["seite"] for g in liste)
        return all(abs(((c["f"] - g["f"] + L / 2) % L) - L / 2) >= ABSTAND_M for g in liste)

    def fast_gleich(c, liste):
        return any(c["seite"] == g["seite"] and abs(((c["f"] - g["f"] + L / 2) % L) - L / 2) < 60.0
                   and abs(c["vor"] - g["vor"]) < 30.0 and abs(c["nach"] - g["nach"]) < 30.0 for g in liste)

    grob = []

    def linie(ml_neu, versatz_m):                        # einmal rechnen: sie hängt weder von Gasse noch von Ziel ab
        if not grob:
            grob.append(grobe_linie(lage.ml, lage.param))
        return linie_verschieben(grob[0], lage.ml, ml_neu, versatz_m)

    gut, schlecht, geprueft = [], [], 0
    for streng in (True, False):
        for c in _kandidaten(lage, ziel_verschieben, versatz, streng):
            if len(gut) >= anzahl or geprueft >= MAX_PRUEFUNGEN * (1 if streng else 2) or (not streng and len(schlecht) >= anzahl):
                break
            if not weit_genug(c, gut) or fast_gleich(c, schlecht) or (not streng and not weit_genug(c, schlecht)):
                continue
            geprueft += 1
            c["konflikte"] = pruefen(lage.raw, _daten(lage, c, ziel_verschieben), lage.basis, ziel_verschieben, linie)
            (schlecht if c["konflikte"] else gut).append(c)
        if gut:
            break
    gewaehlt = list(gut)
    if not gut:                                          # auch hier verschiedene Plätze, nicht dreimal fast derselbe
        for c in sorted(schlecht, key=lambda c: (len(c["konflikte"]), -c["punkte"])):
            if len(gewaehlt) < anzahl and weit_genug(c, gewaehlt):
                gewaehlt.append(c)
    eintraege, flaechen, marken = [], [], []
    innen_m, breite_m = float(pb["abstand_fahrbahn"]), float(pb["breite"])
    for nr, c in enumerate(gewaehlt, 1):
        key, farbe = "P%d" % nr, FARBEN[(nr - 1) % len(FARBEN)]
        vz = 1.0 if c["seite"] == "links" else -1.0
        innen, aussen = lage.band(c["seite"], c["f"] - c["vor"], c["f"] + c["nach"], innen_m, innen_m + breite_m)
        flaechen.append({"key": key, "innen": innen, "aussen": aussen, "farbe": farbe})
        p = lage.punkte([c["f"]], vz * (lage.kante(c["seite"], [c["f"]])[0] + innen_m + breite_m / 2.0))[0]
        marken.append({"key": key, "x": p[0], "z": p[1], "text": str(nr), "farbe": farbe})
        eintraege.append({"key": key, "aktiv": nr == 1 and not c["konflikte"],
                          "status": "konflikt" if c["konflikte"] else "neu",
                          "werte": {"nummer": nr, "seite": c["seite"], "laenge_m": round(c["gerade"]),
                                    "gasse_m": round(c["vor"] + c["nach"]), "ausfahrt_kurve_m": round(c["naechste"]),
                                    "v_einfahrt": round(c["v_ein"]), "punkte": round(c["punkte"]),
                                    "ziel_m": round(c["f"]), "konflikte": c["konflikte"]},
                          "daten": _daten(lage, c, ziel_verschieben)})
    kennwerte = {"kandidaten": len(eintraege), "geprueft": geprueft, "einzeln": True,
                 "gasse_m": round(gewaehlt[0]["vor"] + gewaehlt[0]["nach"]) if gewaehlt else 0}
    warnungen = []
    if not eintraege:
        warnungen.append("No straight has room for the pit lane")
    elif not gut:
        warnungen.append("No place for the pit lane passes all checks; the best ones are listed with their conflicts")
    return eintraege, {"baender": flaechen, "marken": marken}, kennwerte, warnungen
