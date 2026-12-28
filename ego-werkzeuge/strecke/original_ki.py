"""KI-Fahrdaten des Originals für einen geänderten Abschnitt umlegen (24.12.2026, docs/original_1zu1.md).

Jedes Auto bringt Kurven über den Rundenfortschritt mit (Zeit ``VPTimes``, Verbrauch, ERS, Reifenverschleiß). Außerhalb der
geänderten Stücke bleiben ihre Zuwächse je Meter unverändert. In einem geänderten Stück

* kommt die Zeit aus dem Geschwindigkeitsprofil der neuen Ideallinie, mit dem Tempo des jeweiligen Autos: Verhältnis seiner Zeit
  auf der unveränderten Strecke zu der des Modells dort,
* wachsen Verbrauch, ERS und Verschleiß mit dem Weg (Form des Originals, auf die neue Länge gestreckt).

Bremslinien behalten ihre Fahrzeugdaten; neue Nummern bekommen das Muster der ersten Linie (``spiel_ki._bremsen``), der
Kurvenfaktor folgt an geänderten Linien dem Radius.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

import numpy as np

from ego import bxml, erp, ki_daten, parallel

#: Felder mit Rundenfortschritt in ERS-Strategien und Reifendaten
KURVEN_TYPEN = ("VPTimes", "FuelBurnGran", "ERSUseGran", "TyreWearData", "ERSBoost", "AIBrakeSettings")


def _luecken(stuecke) -> List[Tuple[float, float, float, float, int]]:
    """Folge (alt von, alt bis, neu von, neu bis, Stück oder −1) über eine Runde ab dem ersten Stück; Werte dürfen über 1 gehen."""
    st = sorted(stuecke, key=lambda x: x["alt"][0])
    aus = []
    for i, x in enumerate(st):
        a0, e0 = x["alt"]
        a1, e1 = x["neu"]
        e0 = a0 + (e0 - a0) % 1.0
        e1 = a1 + (e1 - a1) % 1.0
        nach = st[(i + 1) % len(st)]
        n0 = e0 + (nach["alt"][0] - e0) % 1.0
        n1 = e1 + (nach["neu"][0] - e1) % 1.0
        aus += [(a0, e0, a1, e1, x["nr"]), (e0, n0, e1, n1, -1)]
    return aus


def umlegen(werte, n: int, stuecke, zuwachs=None, formen=None) -> np.ndarray:
    """Aufsummierte Größe über den Fortschritt (gleichmäßige Stützstellen 0…1) auf die geänderte Runde umlegen: ``n`` neue
    Stützstellen. ``zuwachs[nr]``: Gesamtzuwachs im Stück (Standard: der alte),
    ``formen[nr]``: (Anteil des Wegs, Anteil des Zuwachses) statt der Form des Originals."""
    w = np.asarray(werte, float)
    p = np.linspace(0.0, 1.0, len(w))
    gesamt = w[-1] - w[0]

    def alt(x):
        k = np.floor(x + 1e-12)
        return k * gesamt + np.interp(x - k, p, w) - w[0]
    q = np.linspace(0.0, 1.0, n)
    folge = _luecken(stuecke)
    start_neu = folge[0][2]
    x = start_neu + np.mod(q - start_neu, 1.0)
    neu = np.zeros(n)
    basis = 0.0
    for a0, e0, a1, e1, nr in folge:
        m = (x >= a1 - 1e-12) & (x <= e1 + 1e-12)
        t = np.clip((x[m] - a1) / max(e1 - a1, 1e-12), 0.0, 1.0)
        a_wert = alt(np.array([a0]))[0]
        ganz = float(alt(np.array([e0]))[0] - a_wert)
        verlauf = alt(a0 + t * (e0 - a0)) - a_wert
        if nr >= 0:
            z = ganz if zuwachs is None else float(zuwachs[nr])
            if formen is not None:
                verlauf = z * np.interp(t, formen[nr][0], formen[nr][1])
            else:
                verlauf = verlauf * (z / ganz) if abs(ganz) > 1e-12 else z * t
            ganz = z
        neu[m] = basis + verlauf
        basis += ganz
    if start_neu <= 1e-12:
        neu[-1] = basis
        return w[0] + neu
    # ``neu`` zählt ab dem Anfang des ersten Stücks; die Runde beginnt bei ``neu[0]`` (dort steht der Wert an ihrem Ende)
    return w[0] + np.where(q < start_neu, neu - neu[0], neu - neu[0] + basis)


def modellzeiten(lg: dict, stuecke, laenge_m: float) -> Tuple[Dict[int, float], Dict[int, tuple], float]:
    """(Zeit je Stück, Form je Stück, Rundenzeit) des Geschwindigkeitsmodells auf der neuen Ideallinie. ``stuecke`` mit
    ``von``/``laenge`` in Metern ab der Ziellinie (Generator)."""
    from . import spiel_ki
    neu = spiel_ki.geschwindigkeit_neu(lg)
    ideal = neu["ideallinie"]
    s = np.asarray(ideal["progress"], float) * laenge_m
    v = np.maximum(np.asarray(ideal["geschwindigkeit_m_s"], float), 5.0)
    P = np.asarray(ideal["position"], float)
    ds = np.linalg.norm(np.roll(P, -1, axis=0) - P, axis=1)
    dt = 2.0 * ds / (v + np.roll(v, -1))
    zeit = np.r_[0.0, np.cumsum(dt)]
    S = np.r_[s, laenge_m]
    runde = float(zeit[-1])

    def t(x):
        k = np.floor(np.asarray(x, float) / laenge_m)
        return k * runde + np.interp(np.asarray(x, float) - k * laenge_m, S, zeit)
    dauer, form = {}, {}
    for x in stuecke:
        q = np.linspace(0.0, 1.0, 101)
        w = t(x["von"] + q * x["laenge"]) - t(x["von"])
        dauer[x["nr"]] = float(w[-1])
        form[x["nr"]] = (q, w / max(float(w[-1]), 1e-9))
    return dauer, form, runde


def _ressource(auftrag):
    """Eine KI-Ressource umlegen (Arbeitsprozess, wie ``spiel_ki._ki_ressource``)."""
    from . import spiel_ki
    typ, quelle = auftrag
    roh = [erp.fragment_entpacken(*f) for f in quelle]
    g = parallel.gemeinsam()
    st, laenge = g["stuecke"], g["laengenfaktor"]
    d = ki_daten.fragmente_lesen(typ, roh)
    if typ == "VPTimes":
        for s in d.vp_tabellen[0].saetze:
            alt = np.asarray(s.zeiten, float)
            weg = sum(_zuwachs(alt, x["alt"]) for x in st)
            takt = (float(alt[-1] - alt[0]) - weg) / max(g["runde"] - sum(g["dauer"].values()), 1e-6)
            n = max(2, int(round((s.anzahl - 1) * laenge)) + 1)
            neu = umlegen(alt, n, st, {k: v * takt for k, v in g["dauer"].items()}, g["form"])
            s.zeiten_setzen(np.maximum.accumulate(neu).tolist())
    elif typ == "AIBrakeSettings":
        spiel_ki._bremsen(d, g["gates"], g["linien"], None, None, "erweitern", None, None, g["kurvenfaktoren"])
    else:
        obj = d.inhalt()
        if typ in ("FuelBurnGran", "ERSUseGran"):
            liste, feld = (("fuel_mix_list", "fuel_burn_samples") if typ == "FuelBurnGran" else ("ers_mode_list", "ers_use_samples"))
            for i, s in enumerate(obj[liste]):
                alt = np.asarray(s[feld], float)
                z = {x["nr"]: _zuwachs(alt, x["alt"]) * x["streckung"] for x in st}
                d.setzen([liste, i, feld], umlegen(alt, len(alt), st, z).tolist())
        elif typ == "TyreWearData":
            _reifen(d, obj, st)
        elif typ == "ERSBoost":
            zeit = g["zeitfaktor"]
            for feld, f in (("baseLapTime", zeit), ("baseFuelUsage", laenge), ("baseERS", laenge)):
                if feld in obj:
                    d.setzen([feld], format(float(obj[feld]) * f, ".6f"))
            for i, s in enumerate(obj.get("ers_boost_list") or []):
                for feld in ("progress_start", "progress_end"):
                    if s.get(feld):
                        d.setzen(["ers_boost_list", i, feld], [float(np.interp(x, g["karte"][0], g["karte"][1]) % 1.0) for x in s[feld]])
    raw = [ki_daten.schreiben(d)]
    if len(roh) > 1:
        raw.append(bxml.compute_tsmd(d.dokument))
    if all(a == b for a, b in zip(raw, roh)):
        return typ, None
    return typ, [(x, erp.fragment_packen(x)) for x in raw]


def _zuwachs(w, ab) -> float:
    p = np.linspace(0.0, 1.0, len(w))
    a, e = ab
    f = lambda x: float(np.interp(x, p, w))
    return f(e) - f(a) if e >= a else (f(1.0) - f(a)) + (f(e) - f(0.0))


def _reifen(d, obj, st):
    """Verschleiß je Startzustand: Stützstellen sind Fortschritte, Werte der Verschleiß am Rundenende (wie im Spiel)."""
    faktor = 1.0 + sum(((x["alt"][1] - x["alt"][0]) % 1.0) * (x["streckung"] - 1.0) for x in st)
    for i, t in enumerate(obj["tyre_list"]):
        for j, m in enumerate(t["mass_list"]):
            for k, diff in enumerate(m["difficulty_list_"]):
                for l, s in enumerate(diff["startingWears_list"]):
                    start = float(s["wear"])
                    d.setzen(["tyre_list", i, "mass_list", j, "difficulty_list_", k, "startingWears_list", l, "samples_endingWear"],
                             [min(1.0, start + (float(v) - start) * faktor) for v in s["samples_endingWear"]])


def anpassen(archiv, *, verbunden: dict, n1: dict, bereiche: List, linie_l: float, lg: dict, brems_neu: List[int], neigungen=None,
             log=print) -> dict:
    """KI-Daten aller Autos im Archiv umlegen. ``verbunden``: Info aus ``original_logik.Verbinder.verbinden``, ``n1``: neue Logik
    (schon im Archiv), ``bereiche``: geänderte Stücke, ``lg``: Generatorlogik (Ideallinie), ``brems_neu``: Tore der neuen Bremslinien,
    ``neigungen``: [(Ort in der Spielwelt, Querneigung nach innen)] der überhöhten neuen Stellen."""
    from . import spiel_ki
    l0, l1 = verbunden["laenge_alt_m"], verbunden["laenge_m"]
    st = []
    for nr, (x, b) in enumerate(zip(verbunden["stuecke"], bereiche)):
        d0, d1 = (x["alt"][1] - x["alt"][0]) % 1.0 * l0, (x["neu"][1] - x["neu"][0]) % 1.0 * l1
        st.append(dict(nr=nr, alt=tuple(x["alt"]), neu=tuple(x["neu"]), streckung=d1 / max(d0, 1e-6), von=float(b.stationen[0]),
                       laenge=float(b.laenge)))
    dauer, form, runde = modellzeiten(lg, st, linie_l)
    gates, linien = spiel_ki._ai(archiv)
    radien = spiel_ki.tor_radien(gates)
    quer = spiel_ki.neigungen_nach_ort(gates, neigungen)
    neue = {int(l["id"]) for l in linien if int(l["gate_id"]) in brems_neu}
    faktoren = {nr: f for nr, f in spiel_ki.faktoren_berechnen(linien, radien, quer, spiel_ki.hoehenkruemmung(gates)).items()
                if nr in neue}
    folge = _luecken(st)
    kx = np.array([f[0] for f in folge] + [folge[-1][1]])
    ky = np.array([f[2] for f in folge] + [folge[-1][3]])
    karte = (np.r_[kx - 1.0, kx, kx + 1.0], np.r_[ky - 1.0, ky, ky + 1.0])
    gemeinsam = {"stuecke": st, "laengenfaktor": l1 / l0, "dauer": dauer, "form": form, "runde": runde, "gates": gates, "linien": linien,
                 "kurvenfaktoren": faktoren, "karte": karte, "zeitfaktor": 1.0}
    ziele = [r for r in archiv if r.resource_type in KURVEN_TYPEN and "/ai/" in r.identifier]
    # Zeitverhältnis der ganzen Runde für ERS-Strategien aus einem Bezugsauto
    vp = next((r for r in ziele if r.resource_type == "VPTimes" and "/f1_2025_vehicle_package/ferrari/" in r.identifier),
              next((r for r in ziele if r.resource_type == "VPTimes"), None))
    if vp is not None:
        z = np.asarray(ki_daten.ressourcen_lesen(vp).vp_tabellen[0].saetze[0].zeiten, float)
        weg = sum(_zuwachs(z, x["alt"]) for x in st)
        takt = (float(z[-1] - z[0]) - weg) / max(runde - sum(dauer.values()), 1e-6)
        gemeinsam["zeitfaktor"] = (float(z[-1] - z[0]) - weg + takt * sum(dauer.values())) / float(z[-1] - z[0])
    auftraege = [(r.resource_type, [(f.read_packed(), f.size, f.compression) for f in r.fragments]) for r in ziele]
    ergebnisse = parallel.abbilden(_ressource, auftraege, gemeinsam, aufwand=[sum(f[1] for f in a[1]) for a in auftraege])
    geaendert = 0
    for r, (_typ, neu) in zip(ziele, ergebnisse):
        if neu is not None:
            geaendert += 1
            for i, (x, gepackt) in enumerate(neu):
                r.set_fragment_data(i, x, gepackt=gepackt)
    log("KI-Fahrdaten umgelegt: %d von %d Ressourcen, Rundenzeit × %.4f, neues Stück %s s im Modell" % (
        geaendert, len(ziele), gemeinsam["zeitfaktor"], ", ".join("%.1f" % v for v in dauer.values())))
    return {"ressourcen": len(ziele), "geaendert": geaendert, "zeitfaktor": round(gemeinsam["zeitfaktor"], 5),
            "modell_s": {str(k): round(v, 2) for k, v in dauer.items()}, "kurvenfaktoren": faktoren}


# ---------------------------------------------------------------------------------------------- Ziellinie verlegt (27.12.2026)
def _ab(werte, p, f0: float, q):
    """Aufsummierte Größe ``werte`` an den Fortschritten ``p`` (0…1), neu gezählt ab ``f0``, an den Stellen ``q``."""
    w, p, q = np.asarray(werte, float), np.asarray(p, float), np.asarray(q, float)
    x = q + f0
    k = np.floor(x + 1e-12)
    ganz = w[-1] - w[0]
    aus = w[0] + k * ganz + (np.interp(x - k, p, w) - w[0]) - (np.interp(f0, p, w) - w[0])
    aus[0], aus[-1] = w[0], w[-1]
    return aus


def _ursprung(auftrag):
    """Eine KI-Ressource auf den neuen Rundenanfang umrechnen (Arbeitsprozess)."""
    typ, quelle = auftrag
    g = parallel.gemeinsam()
    f0, nummern = g["f0"], g["nummern"]
    roh = [erp.fragment_entpacken(*f) for f in quelle]
    d = ki_daten.fragmente_lesen(typ, roh)
    gleich = lambda n: np.linspace(0.0, 1.0, n)              # noqa: E731
    if typ == "VPTimes":
        for s in d.vp_tabellen[0].saetze:
            w = np.asarray(s.zeiten, float)
            s.zeiten_setzen(np.maximum.accumulate(_ab(w, gleich(len(w)), f0, gleich(len(w)))).tolist())
    elif typ == "AIBrakeSettings":
        for gruppe in d.dokument.root.elements:
            linien = gruppe.findall("brake_line")
            if not linien:
                continue
            for e in linien:
                e.set("id", str(nummern.get(int(e.get("id")), int(e.get("id")))))
            linien.sort(key=lambda e: int(e.get("id")))
            folge = iter(linien)
            gruppe.children = [next(folge) if isinstance(e, bxml.Element) and e.name == "brake_line" else e for e in gruppe.children]
    else:
        obj = d.inhalt()
        if typ in ("FuelBurnGran", "ERSUseGran"):
            liste, feld = (("fuel_mix_list", "fuel_burn_samples") if typ == "FuelBurnGran" else ("ers_mode_list", "ers_use_samples"))
            for i, s in enumerate(obj[liste]):
                w = np.asarray(s[feld], float)
                d.setzen([liste, i, feld], _ab(w, gleich(len(w)), f0, gleich(len(w))).tolist())
        elif typ == "TyreWearData":
            for i, t in enumerate(obj["tyre_list"]):
                for j, m in enumerate(t["mass_list"]):
                    for k, diff in enumerate(m["difficulty_list_"]):
                        for l, s in enumerate(diff["startingWears_list"]):
                            p = np.asarray(s["samples_progress"], float)
                            d.setzen(["tyre_list", i, "mass_list", j, "difficulty_list_", k, "startingWears_list", l, "samples_endingWear"],
                                     np.maximum.accumulate(_ab(s["samples_endingWear"], p, f0, p)).tolist())
        elif typ == "ERSBoost":
            for i, s in enumerate(obj.get("ers_boost_list") or []):
                for feld in ("progress_start", "progress_end"):
                    if s.get(feld):
                        d.setzen(["ers_boost_list", i, feld], [float((x - f0) % 1.0) for x in s[feld]])
    raw = [ki_daten.schreiben(d)]
    if len(roh) > 1:
        raw.append(bxml.compute_tsmd(d.dokument))
    if all(a == b for a, b in zip(raw, roh)):
        return typ, None
    return typ, [(x, erp.fragment_packen(x)) for x in raw]


def _im_archiv(archiv, arbeit, gemeinsam: dict, typen=KURVEN_TYPEN) -> Tuple[int, int]:
    ziele = [r for r in archiv if r.resource_type in typen and "/ai/" in r.identifier]
    auftraege = [(r.resource_type, [(f.read_packed(), f.size, f.compression) for f in r.fragments]) for r in ziele]
    ergebnisse = parallel.abbilden(arbeit, auftraege, gemeinsam, aufwand=[sum(f[1] for f in a[1]) for a in auftraege])
    geaendert = 0
    for r, (_typ, neu) in zip(ziele, ergebnisse):
        if neu is not None:
            geaendert += 1
            for i, (x, gepackt) in enumerate(neu):
                r.set_fragment_data(i, x, gepackt=gepackt)
    return len(ziele), geaendert


def ursprung_verschieben(archiv, f0: float, nummern: Dict[int, int], log=print) -> dict:
    """KI-Fahrdaten aller Autos ab dem Fortschritt ``f0`` neu zählen; ``nummern``: umbenannte Bremslinien. Tempo und Verbrauch an jeder
    Stelle der Strecke bleiben gleich."""
    alle, geaendert = _im_archiv(archiv, _ursprung, {"f0": float(f0), "nummern": dict(nummern)})
    log("KI-Fahrdaten auf die neue Ziellinie umgerechnet: %d von %d Ressourcen" % (geaendert, alle))
    return {"ressourcen": alle, "geaendert": geaendert}


def _bremsnummern(auftrag):
    typ, quelle = auftrag
    from . import spiel_ki
    g = parallel.gemeinsam()
    roh = [erp.fragment_entpacken(*f) for f in quelle]
    d = ki_daten.fragmente_lesen(typ, roh)
    spiel_ki._bremsen(d, g["gates"], g["linien"], None, None, "erweitern", None, None, None)
    raw = [ki_daten.schreiben(d)]
    if len(roh) > 1:
        raw.append(bxml.compute_tsmd(d.dokument))
    if all(a == b for a, b in zip(raw, roh)):
        return typ, None
    return typ, [(x, erp.fragment_packen(x)) for x in raw]


def bremslinien_angleichen(archiv, log=print) -> dict:
    """Jede Reifengruppe der Bremseinstellungen nennt genau die Bremslinien der Rennlogik (geänderte Boxengasse, Verlauf wie im Spiel)."""
    from . import spiel_ki
    gates, linien = spiel_ki._ai(archiv)
    alle, geaendert = _im_archiv(archiv, _bremsnummern, {"gates": gates, "linien": linien}, ("AIBrakeSettings",))
    log("Bremseinstellungen angeglichen: %d von %d Ressourcen" % (geaendert, alle))
    return {"ressourcen": alle, "geaendert": geaendert}
