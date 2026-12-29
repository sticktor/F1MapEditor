"""Kreuzungen der Strecke mit sich selbst (Brücken, B1 4.12.2026, Entwurf ``docs/bruecken.md``).

Eine Kreuzung ist ein Schnittpunkt der Mittellinie in der Draufsicht. Der höhere Ast liegt *oben* und führt über
eine Brücke. Je Ast gibt es eine **Brückenzone** (Bereich von s), in der sein Korridor (Fahrbahn plus Seitenraum
bis zur Außenkante der Barriere) den Korridor des anderen Asts überdeckt. Der **Höhenabstand** ist der kleinste
Abstand der beiden Fahrbahnflächen über der Überdeckung; er muss die Plattendicke plus die lichte Höhe erreichen
(``bruecke.dicke_m`` + ``bruecke.lichte_hoehe_m``, Suzuka 1,78 + 4,41 m).

Ohne Querprofil (vor ``querprofil_berechnen``) nimmt der Korridor ``barriere.abstand`` + ``barriere.dicke`` je
Seite an (größte mögliche Ausdehnung); mit Querprofil die berechneten Abstände bis zur Barriere.
"""
import math

import numpy as np

from . import mittellinie as _ml

#: Halbe Fensterlänge (m) um den Kreuzungspunkt, in der die Zonen gesucht werden
FENSTER_M = 150.0
#: Abtastschritt entlang der Äste (m) und Zahl der Punkte quer über den Korridor
SCHRITT_M = 0.5
QUER_PUNKTE = 13
#: Kreuzungswinkel, unter dem BR-02 warnt (Grad)
WINKEL_WARNUNG_GRAD = 30.0
#: Zuschlag (m) an beiden Enden der Zonen, in dem der andere Ast den Seitenraum nicht begrenzt (``freiraum``)
RAND_M = 30.0


#: Werte, die je Brücke einzeln gesetzt werden können (``bruecke.einzeln``, 5.12.2026), und ihre Grenzen
EINZELN_FELDER = {"dicke_m": (0.3, 5.0), "lichte_hoehe_m": (2.5, 20.0), "schulter_m": (0.5, 10.0),
                  "verjuengung": (0.05, 1.0), "boeschung_grad": (10.0, 80.0)}
#: Ein Eintrag gilt für die Kreuzung, deren Kreuzungspunkt (Draufsicht) höchstens so weit von ``x``/``z`` liegt
EINZELN_RADIUS_M = 60.0


def einzeln_index(param, position):
    """Index des Eintrags in ``bruecke.einzeln``, der zur Kreuzung am Punkt ``position`` ([x, y, z] oder [x, z])
    gehört (nächster innerhalb ``EINZELN_RADIUS_M``), sonst None."""
    liste = ((param or {}).get("bruecke") or {}).get("einzeln") or []
    if position is None or not liste:
        return None
    px, pz = (float(position[0]), float(position[-1]))
    best, beste = None, EINZELN_RADIUS_M
    for i, e in enumerate(liste):
        try:
            d = math.hypot(float(e["x"]) - px, float(e["z"]) - pz)
        except (KeyError, TypeError, ValueError):
            continue
        if d <= beste:
            best, beste = i, d
    return best


def einzeln_pruefen(liste):
    """``bruecke.einzeln`` prüfen; ValueError mit englischer Meldung."""
    if liste is None:
        return
    if not isinstance(liste, list):
        raise ValueError("bruecke.einzeln must be a list")
    for i, e in enumerate(liste):
        ort = "bruecke.einzeln[%d]" % i
        if not isinstance(e, dict) or e.get("x") is None or e.get("z") is None:
            raise ValueError("%s needs x and z (crossing point)" % ort)
        float(e["x"]), float(e["z"])
        for name, (unten, oben) in EINZELN_FELDER.items():
            if e.get(name) is not None and not unten <= float(e[name]) <= oben:
                raise ValueError("%s.%s must be between %g and %g" % (ort, name, unten, oben))


def _param_bruecke(param, position=None):
    """Brückenwerte (allgemein aus ``bruecke``, mit ``position`` dazu der passende Eintrag aus ``bruecke.einzeln``)."""
    b = dict((param or {}).get("bruecke") or {})
    erg = {"dicke_m": float(b.get("dicke_m", 1.5)), "lichte_hoehe_m": float(b.get("lichte_hoehe_m", 4.0)),
           "schulter_m": float(b.get("schulter_m", 2.0)), "verjuengung": float(b.get("verjuengung", 0.25)),
           "boeschung_grad": float(b.get("boeschung_grad", 35.0))}
    i = einzeln_index(param, position)
    if i is not None:
        e = b["einzeln"][i]
        erg.update({k: float(e[k]) for k in EINZELN_FELDER if e.get(k) is not None})
    return erg


def _param_von(kr, param):
    """Brückenwerte einer berechneten Kreuzung (``kr['param']``, sonst aus ``param`` am Kreuzungspunkt)."""
    return kr.get("param") or _param_bruecke(param, kr.get("position"))


def _korridor(ml, s, qp=None, param=None):
    """Außenabstände links/rechts (m, ab Mittellinie) an den Bogenlängen s."""
    st = ml.stationen(s)
    if qp is not None:
        prof, _ = qp.an(s, ml.laenge)
        dicke = float(param["barriere"]["dicke"]) if param else 0.6
        return st, st.wl + prof["links"]["e"][:, 5] + dicke, st.wr + prof["rechts"]["e"][:, 5] + dicke
    pb = (param or {}).get("barriere") or {}
    rand = float(pb.get("abstand", 20.0)) + float(pb.get("dicke", 0.6))
    return st, st.wl + rand, st.wr + rand


def _fenster(ml, s0):
    """Bogenlängen um s0 (periodisch, unnormiert: s0 − F … s0 + F)."""
    f = min(FENSTER_M, ml.laenge / 2 - SCHRITT_M)
    return s0 + np.arange(-f, f + 1e-9, SCHRITT_M)


def _im_polygon(poly, p):
    """Punkte p (n, 2) im Polygon poly (m, 2) (Strahlverfahren, in Blöcken)."""
    erg = np.zeros(len(p), bool)
    lo, hi = poly.min(0), poly.max(0)
    kand = np.flatnonzero(np.all((p >= lo) & (p <= hi), axis=1))
    a, b = poly[None, :, :], np.roll(poly, -1, 0)[None, :, :]
    for k in range(0, len(kand), 1024):
        idx = kand[k:k + 1024]
        x, z = p[idx, 0][:, None], p[idx, 1][:, None]
        kreuzt = (a[..., 1] > z) != (b[..., 1] > z)
        with np.errstate(divide="ignore", invalid="ignore"):
            xs = a[..., 0] + (z - a[..., 1]) * (b[..., 0] - a[..., 0]) / (b[..., 1] - a[..., 1])
        erg[idx] = np.count_nonzero(kreuzt & (x < xs), axis=1) % 2 == 1
    return erg


def _quer(ml, s, qp, param):
    """Querschnitte an s: Punkte (n, Q, 3) mit Höhe, Abstände d (n, Q)."""
    st, al, ar = _korridor(ml, s, qp, param)
    t = np.linspace(0.0, 1.0, QUER_PUNKTE)
    d = -ar[:, None] + (al + ar)[:, None] * t[None, :]
    P = np.empty(d.shape + (3,))
    for k in range(QUER_PUNKTE):
        P[:, k] = st.punkt(d[:, k])
        P[:, k, 1] = ml.hoehe_quer(st, d[:, k])
    return st, P, d, al, ar


def _zone(s, getroffen, s0):
    """Zusammenhängender Bereich von getroffen um s0 (s aufsteigend) → (von, bis) oder None."""
    i0 = int(np.argmin(np.abs(s - s0)))
    if not getroffen[i0]:
        naechste = np.flatnonzero(getroffen)
        if not len(naechste):
            return None
        i0 = int(naechste[np.argmin(np.abs(naechste - i0))])
    a = i0
    while a > 0 and getroffen[a - 1]:
        a -= 1
    e = i0
    while e < len(s) - 1 and getroffen[e + 1]:
        e += 1
    return float(s[a]), float(s[e])


def _hoehe_unter(ml, st_u, P2, s_u):
    """Fahrbahnhöhe des Asts (Stationen st_u) unter den Punkten P2 (n, 2): nächste Station, seitlicher Abstand."""
    c = st_u.pos[:, (0, 2)]
    i = np.concatenate([((P2[k:k + 1024, None, :] - c[None, :, :]) ** 2).sum(-1).argmin(1)
                        for k in range(0, len(P2), 1024)]) if len(P2) else np.zeros(0, int)
    sub = ml.stationen(np.mod(s_u[i], ml.laenge))
    d = ((P2 - c[i]) * st_u.nl[i]).sum(1)
    return ml.hoehe_quer(sub, d)


def kreuzungen(ml, param=None, qp=None):
    """Alle Kreuzungen der Mittellinie mit Zonen und Höhenabstand.

    Rückgabe: Liste von Dicts mit ``s_oben``, ``s_unten`` (m), ``position`` [x, y unten, z], ``winkel_grad``,
    ``hoehe_oben``/``hoehe_unten`` (Mittellinie am Kreuzungspunkt), ``hoehenabstand_m`` (kleinster Abstand der
    Fahrbahnflächen über der Überdeckung), ``noetig_m``, ``zone_oben``/``zone_unten`` ((von, bis), unnormiert um
    s_oben/s_unten, ggf. über 0 bzw. L hinaus), ``ok``."""
    st = ml.ref
    c = st.pos[:, (0, 2)]
    nachbarn = max(3, int(round(60.0 / max(float(np.median(np.diff(st.s))), 1e-6))))
    roh = _ml.polylinien_schnitte([c], nachbarn=nachbarn)
    erg = []
    L = ml.laenge
    for sch in roh:
        ia, ib = sch["index_a"], sch["index_b"]
        p = np.array(sch["punkt"])

        def s_an(i):
            a, b = c[i], c[(i + 1) % len(c)]
            t = float(np.dot(p - a, b - a) / max(np.dot(b - a, b - a), 1e-12))
            s1 = st.s[(i + 1) % len(c)] if i + 1 < len(c) else L
            return float(st.s[i] + t * (s1 - st.s[i]))
        sa, sb = s_an(ia), s_an(ib)
        pb = _param_bruecke(param, p)                       # je Brücke eigene Werte (bruecke.einzeln)
        noetig = pb["dicke_m"] + pb["lichte_hoehe_m"]
        ya, yb = (float(_ml.periodisch_interp([x], st.s, st.pos[:, 1], L)[0]) for x in (sa, sb))
        s_o, s_u = (sa, sb) if ya >= yb else (sb, sa)
        ta = ml.stationen([s_o, s_u]).t
        winkel = math.degrees(math.acos(min(1.0, abs(float(np.dot(ta[0], ta[1]))))))
        # Korridore in den Fenstern
        so = _fenster(ml, s_o)
        su = _fenster(ml, s_u)
        st_o, P_o, d_o, al_o, ar_o = _quer(ml, np.mod(so, L), qp, param)
        st_u, P_u, d_u, al_u, ar_u = _quer(ml, np.mod(su, L), qp, param)
        poly_u = np.vstack([P_u[::4, -1, (0, 2)], P_u[::-4, 0, (0, 2)]])
        poly_o = np.vstack([P_o[::4, -1, (0, 2)], P_o[::-4, 0, (0, 2)]])
        innen_o = _im_polygon(poly_u, P_o[:, :, (0, 2)].reshape(-1, 2)).reshape(P_o.shape[:2])
        innen_u = _im_polygon(poly_o, P_u[:, :, (0, 2)].reshape(-1, 2)).reshape(P_u.shape[:2])
        zone_o = _zone(so, innen_o.any(1), s_o)
        zone_u = _zone(su, innen_u.any(1), s_u)
        # Höhenabstand über der Überdeckung (nur Punkte der oberen Querschnitte über dem unteren Korridor)
        if innen_o.any():
            Q = P_o[innen_o]
            dy = Q[:, 1] - _hoehe_unter(ml, st_u, Q[:, (0, 2)], su)
            abstand = float(dy.min())
        else:
            abstand = float(max(ya, yb) - min(ya, yb))
        erg.append({"s_oben": float(np.mod(s_o, L)), "s_unten": float(np.mod(s_u, L)),
                    "position": [float(p[0]), min(ya, yb), float(p[1])], "winkel_grad": winkel,
                    "hoehe_oben": max(ya, yb), "hoehe_unten": min(ya, yb),
                    "hoehenabstand_m": abstand, "noetig_m": noetig,
                    "zone_oben": zone_o, "zone_unten": zone_u, "ok": abstand >= noetig - 1e-6, "param": pb,
                    "einzeln": einzeln_index(param, p)})
    erg.sort(key=lambda k: k["s_unten"])
    return erg


def _in_zone(s, zone, L):
    if zone is None:
        return False
    a, b = zone
    return any(a - 1e-6 <= s + k * L <= b + 1e-6 for k in (-1, 0, 1))


def schnitt_erklaert(sch, kr, L):
    """True, wenn der Randschnitt (Dict aus ``raender_pruefen`` mit s_a/s_b) zur Kreuzung kr gehört."""
    for a, b in ((sch["s_a"], sch["s_b"]), (sch["s_b"], sch["s_a"])):
        if _in_zone(a, kr["zone_oben"], L) and _in_zone(b, kr["zone_unten"], L):
            return True
    return False


def schnitte_ohne_kreuzung(pruefung, liste, L):
    """Randschnitte aus ``raender_pruefen``, die zu keiner Kreuzung gehören."""
    return [sch for sch in pruefung["schnitte"] if not any(schnitt_erklaert(sch, kr, L) for kr in liste)]


def zonen_ueberlappen(liste, L):
    """Kreuzungen, deren Zonen sich auf einem Ast überschneiden: Liste von Dicts {i, j, art}.

    ``art`` = ``gleich``: der gemeinsame Ast liegt bei beiden oben (eine lange Brücke über zwei Fahrbahnen) oder
    bei beiden unten (zwei Brücken kurz nacheinander); baubar, die Zonen werden zusammengefasst.
    ``gegen``: der gemeinsame Ast liegt bei der einen Kreuzung oben, bei der anderen unten (er wäre an derselben
    Stelle Brücke und Unterführung). ``drei``: drei Kreuzungen überlappen paarweise (drei Ebenen übereinander).
    Nur ``gegen`` und ``drei`` meldet BR-04."""
    zonen = []
    for k, kr in enumerate(liste):
        for rolle in ("oben", "unten"):
            z = kr["zone_" + rolle]
            if z is not None:
                zonen.append((k, rolle, z))
    paare = {}
    for x in range(len(zonen)):
        for y in range(x + 1, len(zonen)):
            (i, ri, (a0, a1)), (j, rj, (b0, b1)) = zonen[x], zonen[y]
            if i == j or not any(a0 <= b1 + k * L and b0 + k * L <= a1 for k in (-1, 0, 1)):
                continue
            schluessel = (min(i, j), max(i, j))
            art = "gleich" if ri == rj else "gegen"
            if paare.get(schluessel) != "gegen":
                paare[schluessel] = art
    nachbarn = {}
    for i, j in paare:
        nachbarn.setdefault(i, set()).add(j)
        nachbarn.setdefault(j, set()).add(i)
    for (i, j) in list(paare):
        if nachbarn.get(i, set()) & nachbarn.get(j, set()):
            paare[(i, j)] = "drei"
    return [{"i": i, "j": j, "art": art} for (i, j), art in sorted(paare.items())]


def zonen_konflikte(liste, L):
    """Die Überschneidungen, die BR-04 meldet (``gegen``, ``drei``)."""
    return [u for u in zonen_ueberlappen(liste, L) if u["art"] != "gleich"]


def konflikte_setzen(liste, ml, qp, param):
    """Trägt je Kreuzung ``konflikte`` ein (BR-03): Zonen in der Boxengasse (Ein- bis Ausfahrt) oder in der
    Startaufstellung (Pole bis letzter Platz, Startlinie)."""
    L = ml.laenge
    bereiche = []
    box = getattr(qp, "box", None)
    if box:
        s0 = float(box["s_einfahrt"]) + float(box.get("pit_entry_boundary_start_u", 0.0))
        s1 = float(box["s_einfahrt"]) + float(box.get("pit_exit_surface_end_u", box.get("laenge_entlang_strecke", 0.0)))
        bereiche.append(("boxengasse", s0, s1))
    sa = (param or {}).get("startaufstellung") or {}
    hinten = (float(sa.get("abstand_pole_m", 6.0)) + max(int(sa.get("anzahl", 24)) - 1, 0) * float(sa.get("abstand_m", 8.0))
              + float(sa.get("fahrzeuglaenge_m", 5.6)))
    bereiche.append(("startaufstellung", L - hinten, L + float((param or {}).get("start_ziel", {}).get("linienbreite", 1.0))))
    for kr in liste:
        kr["konflikte"] = []
        for name, a, b in bereiche:
            for z in (kr["zone_oben"], kr["zone_unten"]):
                if z is None:
                    continue
                if any(z[0] <= b + k * L and a + k * L <= z[1] for k in (-2, -1, 0, 1, 2)):
                    if name not in kr["konflikte"]:
                        kr["konflikte"].append(name)
    return liste


# ============================================================================ B2: Querschnitt und Netz
def zonen_abstand(s, zonen, L):
    """Abstand (m) der Bogenlängen s zur nächsten Zone (a, b) (0 innerhalb, periodisch)."""
    s = np.asarray(s, float)
    d = np.full(s.shape, np.inf)
    for a, b in zonen:
        for k in (-1, 0, 1):
            x = s + k * L
            d = np.minimum(d, np.maximum(np.maximum(a - x, x - b), 0.0))
    return d


def zonen_vereinigen(zonen, L):
    """Überlappende Zonen (a, b) zu einer zusammenfassen (Brücke über zwei Fahrbahnen, BR-04 „gleich“)."""
    z = sorted(((a % L, a % L + (b - a)) for a, b in zonen if b > a))
    erg = []
    for a, b in z:
        if erg and a <= erg[-1][1]:
            erg[-1] = (erg[-1][0], max(erg[-1][1], b))
        else:
            erg.append((a, b))
    if len(erg) > 1 and erg[-1][1] - L >= erg[0][0]:          # über s = 0 hinweg
        a, b = erg.pop()
        erg[0] = (a - L if a > erg[0][0] else a, max(erg[0][1], b - L))
    return erg


def oben_zonen(liste, L):
    """Brückenzonen der oberen Äste aller gültigen Kreuzungen, zusammengefasst."""
    return zonen_vereinigen([k["zone_oben"] for k in liste if k["ok"] and k["zone_oben"]], L)


def kappe_oben(ml, liste, param):
    """Barrierenabstand (m ab Fahrbahnrand) je Station von ``ml.ref`` für die oberen Äste: ``schulter_m`` auf der
    Brücke, davor und danach mit ``verjuengung`` (m je m) zunehmend; np.inf ohne Brücke. Dazu die Maske „auf der
    Brücke“. Ohne gültige Kreuzung (None, None)."""
    gueltig = [k for k in liste if k["ok"] and k["zone_oben"]]
    if not gueltig:
        return None, None
    kappe = np.full(len(ml.ref.s), np.inf)
    auf = np.zeros(len(ml.ref.s), bool)
    for k in gueltig:                                    # je Brücke eigene Schulter und Verjüngung (bruecke.einzeln)
        pb = _param_von(k, param)
        d = zonen_abstand(ml.ref.s, zonen_vereinigen([k["zone_oben"]], ml.laenge), ml.laenge)
        kappe = np.minimum(kappe, pb["schulter_m"] + pb["verjuengung"] * d)
        auf |= d <= 0.0
    return kappe, auf


def zonen_param(liste, a, b, param, L):
    """Brückenwerte für eine zusammengefasste Zone [a, b] des oberen Asts: je Feld das Maximum der Kreuzungen, deren
    Zone darin liegt (gleiche Werte wie bisher, wenn keine Brücke eigene hat)."""
    werte = [_param_von(k, param) for k in liste if k["ok"] and k["zone_oben"]
             and zonen_abstand(np.array([(k["zone_oben"][0] + k["zone_oben"][1]) / 2]), [(a, b)], L)[0] <= 0.0]
    if not werte:
        return _param_bruecke(param)
    return {f: max(w[f] for w in werte) for f in werte[0]}


def widerlager(ml, liste, param, qp, s, d_wand):
    """Zielhöhe der Barriere eines Asts an den Bogenlängen s (seitlicher Abstand ``d_wand`` = Mitte der Barriere).

    Liegt die Barriere unter dem Korridor einer oberen Strecke, reicht sie als Widerlagerwand bis an die
    Plattenunterseite (Fahrbahnfläche oben − ``dicke_m``); daneben läuft sie von der Höhe des oberen Außenrands mit
    ``boeschung_grad`` aus (Stützmauer des Damms). Rückgabe (ziel_y, unter): NaN, wo keine Kreuzung wirkt."""
    s = np.asarray(s, float)
    L = ml.laenge
    ziel = np.full(len(s), np.nan)
    unter = np.zeros(len(s), bool)
    st = ml.stationen(np.mod(s, L))
    P = st.punkt(d_wand)[:, (0, 2)]
    for kr in liste:
        if not kr["ok"] or kr["zone_unten"] is None:
            continue
        pb = _param_von(kr, param)                       # je Brücke eigene Plattendicke und Böschung
        tan = math.tan(math.radians(pb["boeschung_grad"]))
        reichweite = (kr["hoehe_oben"] - kr["hoehe_unten"]) / max(tan, 1e-3) + 30.0
        nah = np.flatnonzero(zonen_abstand(s, [kr["zone_unten"]], L) <= reichweite)
        if not len(nah):
            continue
        so = _fenster(ml, kr["s_oben"])
        st_o, al, ar = _korridor(ml, np.mod(so, L), qp, param)
        c = st_o.pos[:, (0, 2)]
        Q = P[nah]
        i = np.concatenate([((Q[k:k + 1024, None, :] - c[None, :, :]) ** 2).sum(-1).argmin(1)
                            for k in range(0, len(Q), 1024)])
        rel = Q - c[i]
        laengs = np.abs((rel * st_o.t[i]).sum(1))
        d = (rel * st_o.nl[i]).sum(1)
        gueltig = laengs <= SCHRITT_M + 1e-6                 # Lot trifft den Ast innerhalb des Fensters
        sub = ml.stationen(np.mod(so[i], L))
        rand_d = np.clip(d, -ar[i], al[i])
        innen = (d <= al[i]) & (d >= -ar[i])
        y = ml.hoehe_quer(sub, rand_d)
        z = np.where(innen, y - pb["dicke_m"], y - np.abs(d - rand_d) * tan)
        z = np.where(gueltig, z, np.nan)
        ziel[nah] = np.fmax(ziel[nah], z)
        unter[nah] |= innen & gueltig
    return ziel, unter


# ============================================================================ Zeitnahme (Sektorgrenzen)
#: UDP-Messung Pentagramm 5.12.2026 (docs/bruecken.md §17): Auf dem später befahrenen Ast einer Kreuzung rechnet das
#: Spiel 0,03–0,7 s lang mit der Rundendistanz des früher befahrenen Asts (oben wie unten, Höhe zählt nicht). Liegt
#: dazwischen eine Sektorgrenze, wird sie beim Zurückspringen rückwärts überfahren: Sektor 3 → 1 zählt eine Runde,
#: 2 → 1 setzt die Rundenuhr zurück, beim Wiedereintritt nach 3 → 2 schließt das Spiel Sektor 2 erneut ab und die
#: Rundenzeit stimmt nicht mehr. Ein Sprung innerhalb eines Sektors bleibt folgenlos.
ZEITNAHME_RAND_M = 60.0
SEKTOR_MIN_M = 200.0


def zeitnahme_intervalle(liste, rand_m=ZEITNAHME_RAND_M):
    """Je Kreuzung (früher, später befahrene Durchfahrt) als Intervall [früh − rand, spät + rand] in Metern."""
    return [(min(k["s_oben"], k["s_unten"]) - rand_m, max(k["s_oben"], k["s_unten"]) + rand_m) for k in liste]


#: Anlauf im Zeitfahren (27.12.2026): Das Spiel setzt den Wagen rund 100 m hinter dem Anfang von ``rollingstart_tt`` ab und fährt ihn gut 300 m selbst.
#: So weit bleibt der Anfang hinter der später befahrenen Durchfahrt (Original Suzuka 219 m) bzw. davor
ANLAUF_NACH_M, ANLAUF_VOR_M = 200.0, 450.0


def anlauf_verlegen(liste, start_m, laenge, spanne=(500.0, 2500.0)):
    """Anfang der Anlaufzone (m ab Ziel), nächste Stelle, an der keine später befahrene Durchfahrt in der Nähe liegt; ``None``, wenn es keine gibt.

    Suzuka auf Montreal: Zone ab 4.554 m, Brücke bei 4.622 m, und der Wagen fuhr mit 480 km/h an; 270 m weiter begonnen fährt er normal. Vermutung: Das
    Spiel rechnet mit der Distanz des früheren Asts. Das Original beginnt allerdings selbst 82 m vor der Brücke, ohne diesen Fehler. ``spanne``: erlaubter Abstand vor der Ziellinie."""
    spaet = [max(k["s_oben"], k["s_unten"]) for k in liste]

    def frei(s):
        return not any(s - ANLAUF_NACH_M < q < s + ANLAUF_VOR_M for q in spaet)
    if frei(start_m):
        return start_m
    for d in range(1, int(spanne[1])):
        for s in (start_m + d, start_m - d):
            if laenge - spanne[1] <= s <= laenge - spanne[0] and frei(s):
                return float(s)
    return None


def sektorgrenze_verletzt(liste, grenze_m, rand_m=ZEITNAHME_RAND_M):
    """Kreuzungen, zwischen deren Durchfahrten die Sektorgrenze ``grenze_m`` liegt."""
    return [k for k, (a, b) in zip(liste, zeitnahme_intervalle(liste, rand_m)) if a < grenze_m < b]


def sektorgrenzen_waehlen(liste, s, kappa, laenge, rand_m=ZEITNAHME_RAND_M, min_m=SEKTOR_MIN_M, schritt_m=5.0):
    """Grenzen Sektor 1/2 und 2/3 (m) außerhalb aller Zeitnahme-Intervalle, möglichst nah an 1/3 und 2/3 der Runde,
    jeder Sektor mindestens ``min_m`` lang; bei gleicher Lage die geradere Stelle. ``None``, wenn keine Lage passt."""
    s = np.asarray(s, float)
    kappa = np.abs(np.asarray(kappa, float))
    frei = (s >= min_m) & (s <= laenge - min_m)
    for a, b in zeitnahme_intervalle(liste, rand_m):
        frei &= ~((s > a) & (s < b))
    kand = np.flatnonzero(frei)
    if len(kand) < 2:
        return None
    # auf ein ``schritt_m``-Raster ausdünnen (je Raster die geradeste Stelle)
    raster = np.floor(s[kand] / schritt_m)
    wahl = {}
    for i, r in zip(kand, raster):
        if r not in wahl or kappa[i] < kappa[wahl[r]]:
            wahl[r] = i
    kand = np.array(sorted(wahl.values()))
    sa, ka = s[kand], kappa[kand]
    A, B = np.meshgrid(np.arange(len(kand)), np.arange(len(kand)), indexing="ij")
    ok = sa[B] - sa[A] >= min_m
    if not ok.any():
        return None
    wert = (np.abs(sa[A] - laenge / 3) + np.abs(sa[B] - 2 * laenge / 3)) / laenge + 1e-3 * (ka[A] + ka[B])
    wert = np.where(ok, wert, np.inf)
    i, j = np.unravel_index(int(np.argmin(wert)), wert.shape)
    return float(sa[i]), float(sa[j])


# ============================================================================ B5: Brücke anheben (Editor)
#: Zugabe über dem nötigen Höhenabstand und größte Steigung der Rampen beim Anheben
ANHEBEN_ZUGABE_M = 0.5
ANHEBEN_STEIGUNG = 0.05


def _punkt_hoehe(p):
    if isinstance(p, dict):
        return float(p.get("y", p.get("hoehe", 0.0)))
    return float(p[2]) if len(p) == 3 else 0.0


def _punkt_setzen(p, y):
    y = round(float(y), 3)
    if isinstance(p, dict):
        q = dict(p)
        q.pop("hoehe", None)
        q["y"] = y
        return q
    return [p[0], p[1], y]


def _zone_bis_punkte(s_p, zone, L):
    """Brückenzone (von, bis) bis zum letzten Kontrollpunkt davor und zum ersten dahinter erweitert."""
    von, bis = float(zone[0]), float(zone[1])
    return von - float(np.min(np.mod(von - s_p, L))), bis + float(np.min(np.mod(s_p - bis, L)))


def anheben(raw, basisordner=".", zugabe_m=ANHEBEN_ZUGABE_M, steigung=ANHEBEN_STEIGUNG, runden=4):
    """Hebt die oberen Äste aller zu niedrigen Kreuzungen an (Editor: BR-01 „Raise the upper part“).

    Nur für ``mittellinie.art = kontrollpunkte``: Über der Brückenzone steigt jeder Kontrollpunkt um den fehlenden
    Höhenabstand plus ``zugabe_m``, davor und danach mit einer Kosinusrampe, deren größte Steigung ``steigung`` ist.
    Die Höhenglättung verringert den Zuwachs etwas; deshalb wird nachgemessen und bis zu ``runden``-mal nachgelegt.
    Liegen die Punkte so weit auseinander, dass keiner oder nur einer in der Brückenzone liegt, kommt fast nichts davon an
    (Erstnutzer-Test 28.12.2026: 3,0 statt 5,5 m). Reicht es nach ``runden`` nicht, beginnt der Vorgang neu und die Zone gilt bis zu
    den Punkten davor und dahinter (``_zone_bis_punkte``).
    Rückgabe (neue Rohdefinition, Bericht {kreuzungen, angehoben_m, punkte, ok})."""
    neu, bericht = _anheben(raw, basisordner, zugabe_m, steigung, runden, False)
    if not bericht["ok"]:
        neu2, bericht2 = _anheben(raw, basisordner, zugabe_m, steigung, runden, True)
        if bericht2["ok"] or bericht2["angehoben_m"] > bericht["angehoben_m"]:
            return neu2, bericht2
    return neu, bericht


def _anheben(raw, basisordner, zugabe_m, steigung, runden, bis_punkte):
    """Ein Durchgang von ``anheben``; ``bis_punkte``: Zone bis zu den benachbarten Kontrollpunkten."""
    import copy
    from . import definition, mittellinie
    raw = copy.deepcopy(raw)
    ml_roh = raw.get("mittellinie") or {}
    if ml_roh.get("art") != "kontrollpunkte":
        raise ValueError("Raising a bridge works on control points only")
    punkte = ml_roh["punkte"]
    gesamt = np.zeros(len(punkte))
    bericht = {"kreuzungen": 0, "angehoben_m": 0.0, "punkte": 0, "ok": False}
    for runde in range(runden + 1):
        d = definition.aus_dict(raw, basisordner=basisordner)
        ml = mittellinie.Mittellinie(d)
        if d.param["mittellinie"].get("umkehren"):
            raise ValueError("Raising a bridge does not work on a reversed centre line")
        liste = kreuzungen(ml, d.param)
        niedrig = [k for k in liste if not k["ok"]]
        if bericht["kreuzungen"] == 0:
            bericht["kreuzungen"] = len(niedrig)
        if not niedrig:
            bericht["ok"] = True
            break
        if runde == runden:                       # nur noch nachgemessen
            break
        L = ml.laenge
        s_p = np.mod(np.asarray(ml.s_eingabe, float) - ml.s_start, L)
        for k in niedrig:
            delta = k["noetig_m"] + zugabe_m - k["hoehenabstand_m"]
            rampe = max(40.0, delta * math.pi / (2 * steigung))
            zone = _zone_bis_punkte(s_p, k["zone_oben"], L) if bis_punkte else k["zone_oben"]
            abst = zonen_abstand(s_p, [zone], L)
            w = np.where(abst <= 0.0, 1.0, np.where(abst < rampe, np.cos(0.5 * math.pi * abst / rampe) ** 2, 0.0))
            for i in np.flatnonzero(w > 1e-4):
                punkte[i] = _punkt_setzen(punkte[i], _punkt_hoehe(punkte[i]) + delta * w[i])
            gesamt += delta * w
    bericht["angehoben_m"] = round(float(gesamt.max()), 2) if len(gesamt) else 0.0
    bericht["punkte"] = int(np.count_nonzero(gesamt > 1e-3))
    return raw, bericht
