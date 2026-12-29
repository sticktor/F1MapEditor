"""Neutrale Streckenlogik im Zuschnitt von TrackSpace, AISplineData, TS, TM und pkg.

Alle Fortschrittswerte beziehen sich auf die 3D-Polygonbogenlänge der ausgegebenen TrackSpace-Spline
ab Knoten 0. Die Hauptlinie ist geschlossen, pit_1 offen. Koordinaten: Meter, XYZ, Y oben,
rechtshändig; KI-Normalen zeigen nach rechts. Die Regeln für erzeugte Zonen sind
Entwurfsentscheidungen, keine Spieltestbelege.
"""

import uuid
import numpy as np
from . import zonen
from .mittellinie import laeufe, periodisch_gauss, periodisch_interp
from .geometrie import STARTPLATZ_QUER_M
from .querprofil import (
    PIT_AUSFAHRT_STREIFEN_M,
    boxen_spurversatz,
    boxen_u,
    pit_entry_inset,
)

# Portimão's early exit has about 1.5–2 m between the pit driving limit and
# its outer TrackSpace edge. Keep that lookup strip separate from the paint.
PIT_EXIT_LOOKUP_MARGIN_M = 1.75
#: Mindestbreite der Pit-Volumes jenseits der Fahrspur auf der Streckenseite (Test: Torpunkte > 0,1 m auseinander)
PIT_TS_RAND_MIN_M = 0.25
#: Torabstand der Boxenroute an den Übergängen der weißen Linien (sonst logik.gate_schritt_m)
PIT_TOR_DICHT_M = 5.0
#: TS-Volumen der Hauptliste müssen die Fahrbahn bis zu den Streckengrenzen enthalten: Das Spiel ordnet beim Laden die
#: Punkte der TrackSpace- und KI-Linie einem Volumen zu und liest ohne Treffer einen Nullzeiger (``F1_25.exe+0x45f661a``
#: in ``StateLoadSession``). Die Kanten eines Volumens sind Geraden zwischen zwei Toren; in engen Kurven schneidet die
#: äußere Kante sonst die Fahrbahn ab (Monaco-Verlauf 4.12.2026: Tore alle 24 m, Kurve mit R ≈ 12 m, Mauer 2 m neben der
#: Strecke → Mittellinie außerhalb; das Original-Monaco hat 538 statt 135 Tore). ``_ts_stationen_verdichten`` halbiert
#: jedes Volumen, in dem ein Prüfpunkt (Mitte und beide Grenzen alle ``TS_PRUEF_SCHRITT_M``) außerhalb liegt.
TS_PRUEF_SCHRITT_M = 2.0
TS_VERDICHTEN_RUNDEN = 10
TS_TOR_MIN_M = 1.0


def _einheit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def _punkt(ml, s, d):
    st = ml.stationen(np.atleast_1d(s))
    d = np.broadcast_to(d, st.s.shape)
    p = st.punkt(d)
    p[:, 1] = ml.hoehe_quer(st, d)
    return p


def _polygon_s(pos, geschlossen):
    p = np.vstack([pos, pos[:1]]) if geschlossen else pos
    return np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]


def _smoothstep5(t):
    """Quintic blend with zero slope and curvature at both ends."""
    t = np.clip(np.asarray(t, float), 0.0, 1.0)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def _pit_racing_weight(u, boundary_end, racing_join):
    """Blend between the open end of the pit corridor and the racing line."""
    span = racing_join - boundary_end
    if span == 0.0:
        return np.zeros_like(u)
    return _smoothstep5((u - boundary_end) / span)


class Fortschritt:
    """Zuordnung Entwurfsbogenlänge -> Bogenlänge der tatsächlich exportierten Knoten."""

    def __init__(self, s, pos, geschlossen=False, laenge=None):
        self.s = np.r_[s, laenge] if geschlossen else np.asarray(s)
        self.bogen = _polygon_s(pos, geschlossen)
        self.laenge = float(self.bogen[-1])
        self.periode = laenge if geschlossen else None

    def an(self, s):
        s = np.asarray(s, dtype=float)
        if self.periode is not None:
            s = np.mod(s, self.periode)
        return np.interp(s, self.s, self.bogen) / self.laenge


def _matrix(pos, vorwaerts, oben=(0.0, 1.0, 0.0)):
    """pkg-Zeilenvektormatrix; lokale +Z vorwärts, -X rechts, +Y oben.

    Beleg: Bahrain-VehiclePlacement, alle 22 GridSlot-Matrizen mit +Z entlang der Startgeraden
    zur Pole (Skalarprodukt 0,99909…0,99948). Kein Spieltest.
    """
    t = _einheit(np.asarray(vorwaerts, float))
    rechts = _einheit(np.cross(t, oben))
    up = _einheit(np.cross(rechts, t))
    m = np.eye(4)
    m[:3, :3] = [-rechts, up, t]
    m[3, :3] = pos
    return m.ravel().tolist()


def _tor(ml, qp, s, param):
    st = ml.stationen(np.atleast_1d(s))
    p, _ = qp.an(st.s, ml.laenge)
    aussen = param['barriere']['dicke']
    ds = (-(st.wr + p['rechts']['e'][:, 5] + aussen), -st.wr, st.wl, st.wl + p['links']['e'][:, 5] + aussen)
    pkt = [_punkt(ml, st.s, d) for d in ds]
    return [dict(zip(('point1', 'point2', 'point3', 'point4'), [v[i].tolist() for v in pkt])) for i in range(len(st.s))]


def im_viereck_xz(viereck, punkte, toleranz: float = 0.0) -> np.ndarray:
    """Liegen die Punkte (n, 3) im Umriss ``viereck`` (4, 3) in der x/z-Ebene? Strahlverfahren, vektorisiert;
    ``toleranz``: auch Punkte bis zu diesem Abstand vom Rand (z. B. genau auf einer gemeinsamen Torlinie) zählen."""
    v = np.asarray(viereck, float)
    pts = np.atleast_2d(np.asarray(punkte, float))
    x, z = pts[:, 0], pts[:, 2]
    innen = np.zeros(len(pts), bool)
    for i in range(4):
        (x1, z1), (x2, z2) = v[i, (0, 2)], v[(i + 1) % 4, (0, 2)]
        kreuzt = (z1 > z) != (z2 > z)
        with np.errstate(divide="ignore", invalid="ignore"):
            xs = (x2 - x1) * (z - z1) / (z2 - z1) + x1
        innen ^= kreuzt & (x < xs)
    if toleranz > 0.0 and not innen.all():
        p = np.c_[x, z]
        for i in range(4):
            a, b = v[i, (0, 2)], v[(i + 1) % 4, (0, 2)]
            d = b - a
            t = np.clip((p - a) @ d / max(float(d @ d), 1e-12), 0.0, 1.0)
            innen |= np.linalg.norm(a + t[:, None] * d - p, axis=1) <= toleranz
    return innen


def ts_viereck(tor_a, tor_b) -> np.ndarray:
    """Umriss eines TS-Volumens aus seinen Toren: point1 → point4 am ersten, point4 → point1 am zweiten."""
    return np.array([tor_a["point1"], tor_a["point4"], tor_b["point4"], tor_b["point1"]], float)


def _ts_fahrbahn_innen(ml, tor_a, tor_b, s_a, s_b) -> bool:
    """Liegt die Fahrbahn zwischen zwei Toren (Stationen ``s_a`` < ``s_b``, auch über die Ziellinie) im Volumen?"""
    n = max(1, int(np.floor((s_b - s_a) / TS_PRUEF_SCHRITT_M)))
    s = np.mod(s_a + np.arange(1, n + 1) / (n + 1) * (s_b - s_a), ml.laenge)
    st = ml.stationen(s)
    punkte = np.vstack([_punkt(ml, st.s, d) for d in (-st.wr, np.zeros_like(st.s), st.wl)])
    return bool(np.all(im_viereck_xz(ts_viereck(tor_a, tor_b), punkte)))


def _ts_stationen_verdichten(ml, qp, vs, param, gesperrt=None):
    """Tor-Stationen der Haupt-TS so verdichten, dass jedes Volumen die Fahrbahn zwischen seinen Toren enthält
    (Halbieren, höchstens ``TS_VERDICHTEN_RUNDEN`` Runden). ``gesperrt(s)``: dort kein neues Tor (geschützte
    Boxenausfahrt). Gerade Strecken und weite Kurven bleiben unverändert."""
    L = ml.laenge
    vs = np.sort(np.mod(np.asarray(vs, float), L))
    for _ in range(TS_VERDICHTEN_RUNDEN):
        tore = _tor(ml, qp, vs, param)
        neu = []
        for i in range(len(vs)):
            a, b = vs[i], vs[(i + 1) % len(vs)]
            if b <= a:
                b += L
            if b - a < 2.0 * TS_TOR_MIN_M or _ts_fahrbahn_innen(ml, tore[i], tore[(i + 1) % len(vs)], a, b):
                continue
            m = float(np.mod(0.5 * (a + b), L))
            if gesperrt is None or not gesperrt(m):
                neu.append(m)
        if not neu:
            break
        vs = np.sort(np.r_[vs, neu])
    return vs


def _volumes(tore, geschlossen, name, typ):
    n = len(tore) if geschlossen else len(tore) - 1
    return {
        'name': name,
        'type': typ,
        'closed': geschlossen,
        'numVolumes': n,
        'volumes': [{'id': i, 'gates': [tore[i], tore[(i + 1) % len(tore)]]} for i in range(n)],
    }


def _querabstand(pos, normale, rand, index, erwartet, fenster=70):
    """Schnitt mit benachbarten Randsegmenten statt nur Projektion auf die Normale.

    Findet das Fenster (±``fenster`` Randpunkte) keinen Schnitt, wird einmal mit ±250 gesucht
    (4.11.2026: der Außenrand der sehr breiten ersten Kurve von Austin liegt weiter entfernt);
    sonst bleibt das Ergebnis gleich.
    """
    n = len(rand)
    idx = (index + np.arange(-fenster, fenster + 1)) % n
    a, b = rand[idx], rand[(idx + 1) % n]
    e = b[:, [0, 2]] - a[:, [0, 2]]
    ao = a[:, [0, 2]] - pos[[0, 2]]
    d = normale[[0, 2]]
    den = d[0] * e[:, 1] - d[1] * e[:, 0]
    with np.errstate(divide='ignore', invalid='ignore'):
        ell = (ao[:, 0] * e[:, 1] - ao[:, 1] * e[:, 0]) / den
        u = (ao[:, 0] * d[1] - ao[:, 1] * d[0]) / den
    ok = (np.abs(den) > 1e-12) & (u >= -1e-8) & (u <= 1 + 1e-8)
    if not np.any(ok):
        if fenster < 250 and n > 2 * fenster + 1:
            return _querabstand(pos, normale, rand, index, erwartet, 250)
        raise ValueError('AI gate does not cross a track limit')
    kandidaten = ell[ok]
    return float(kandidaten[np.argmin(np.abs(kandidaten - erwartet))])


#: Boxenlinie an Ein- und Ausfahrt: ein Auto (Halbbreite) plus Sicherheitsrand bleibt ganz auf Asphalt (Hauptfahrbahn
#: und Gasse). Vorher lief die Linie genau auf die Fahrbahnkante und dann mitten in der erst schmalen Gasse: über rund
#: 27 m ragte ein Auto bis 1 m über den Rand ins Gras (Issue #8, I8-2, 28.11.2026)
BOX_AUTO_HALBBREITE_M = 1.0
BOX_RAND_M = 0.5
BOX_GLAETTUNG_M = 12.0
BOX_GLAETTUNG_DURCHGAENGE = 6


#: Bremslinien der Hauptroute, die ein Grundpaket mit in die Kurven bringt (Portimão 15), und ihr Mindestabstand in Toren
BREMSLINIEN_JE_RUNDE, BREMSLINIEN_ABSTAND_TORE = 15, 3
#: Abstand der KI-Tore nach dem Radius der Ideallinie, Median der 9.271 Tore aller 28 Spielstrecken: Radius (m) → Abstand (m). Bis 25.12.2026
#: standen unsere Tore überall 15 m auseinander; in Haarnadeln las die KI dadurch einen um die Hälfte zu großen Radius
TOR_RADIUS_M = (15.0, 30.0, 55.0, 80.0, 110.0, 165.0, 275.0, 525.0, 1100.0, 3000.0)
TOR_SCHRITT_M = (6.5, 8.0, 9.4, 10.2, 11.0, 11.6, 12.8, 14.8, 16.0, 26.0)
#: Bei diesem Wert von ``logik.gate_schritt_m`` gelten genau diese Abstände, sonst im Verhältnis größer oder kleiner
TOR_BEZUG_M = 15.0
#: Krümmung und Abstand ändern sich gleitend (m)
TOR_KRUEMMUNG_GLATT_M, TOR_ABSTAND_GLATT_M = 5.0, 12.0
#: So viele Tore bekommt die Hauptroute höchstens (Originale mit Boxengasse höchstens 571); lange Strecken bekommen größere Abstände
TORE_MAX = 500
#: Um diesen Faktor dürfen die Tore für die Bremslinien des Grundpakets höchstens zusammenrücken
TOR_ENGER_MIN = 0.4


def tore_verteilen(L: float, s, kruemmung, schritt: float, streckung=1.0) -> np.ndarray:
    """Stationen der KI-Tore einer Runde, das erste an Station 0: dicht in engen Kurven, weit auf Geraden wie im Spiel (``TOR_RADIUS_M``).
    ``kruemmung``: Krümmung der Ideallinie (1/m) an den gleichmäßigen Stationen ``s``, ``streckung``: ihr Weg je Meter Mittellinie."""
    ds = L / len(s)
    k = periodisch_gauss(np.abs(np.asarray(kruemmung, float)), TOR_KRUEMMUNG_GLATT_M / ds)
    abstand = np.interp(1.0 / np.maximum(k, 1e-6), TOR_RADIUS_M, TOR_SCHRITT_M) * schritt / TOR_BEZUG_M
    dichte = periodisch_gauss(np.asarray(streckung, float) / abstand, TOR_ABSTAND_GLATT_M / ds)
    summe = np.r_[0.0, np.cumsum(dichte)] * ds
    n = int(np.clip(round(summe[-1]), 16, TORE_MAX))
    return np.interp(np.arange(n) * summe[-1] / n, summe, np.r_[np.asarray(s, float), L])


def _tore(pl, kurven, ml, rl) -> np.ndarray:
    """Stationen der KI-Tore der Hauptroute. Auf Runden mit wenigen kurzen Kurven rücken sie zusammen (25.12.2026): Alle Bremslinien des
    Grundpakets liegen in Kurven, mindestens drei Tore auseinander; ein Oval mit zwei Kurven von 100 m Radius hatte dafür zu wenige
    Tore (KI-04, Bau brach ab), ohne dass man im Editor etwas tun konnte. Die Probe ist dieselbe wie im Bau."""
    L = ml.laenge
    schritt = float(pl['gate_schritt_m'])
    if pl.get('gate_verteilung', 'radius') == 'gleichmaessig':
        verteilen = lambda f: np.arange(max(16, int(round(L / (schritt * f))))) * L / max(16, int(round(L / (schritt * f))))      # noqa: E731,E501
    else:
        k = periodisch_interp(ml.s, rl.s_ml, rl.kappa, L)
        p = _punkt(ml, ml.s, rl.alpha_ml)[:, [0, 2]]
        weg = np.hypot(*(np.roll(p, -1, axis=0) - p).T) * len(ml.s) / L
        verteilen = lambda f: tore_verteilen(L, ml.s, k, schritt * f, weg)                                                      # noqa: E731
    sg = verteilen(1.0)
    grenzen = [(kv['i_anfang'] * ml.ds, kv['i_ende'] * ml.ds) for kv in kurven]
    in_kurve = lambda sg, a, e: int(((sg - a) % L <= (e - a) % L).sum())                                                        # noqa: E731
    if not grenzen or sum(int(np.ceil(in_kurve(sg, a, e) / 5)) for a, e in grenzen) >= BREMSLINIEN_JE_RUNDE:
        return sg
    from . import spiel_welt

    def reicht(sg):
        orte = _punkt(ml, sg, periodisch_interp(sg, ml.s, rl.alpha_ml, L))
        tor = lambda ss: {'gate_id': naechstes_tor(sg, ss, L)}               # noqa: E731
        probe = {'gates': [{'id': i, 'name': '', 'progress': float(x / L), 'position': p} for i, (x, p) in enumerate(zip(sg, orte))],
                 'brake_lines': [], 'corner_start_lines': [tor(a) for a, _e in grenzen], 'corner_end_lines': [tor(e) for _a, e in grenzen]}
        try:
            spiel_welt._bremslinien_in_kurven(probe, BREMSLINIEN_JE_RUNDE, BREMSLINIEN_ABSTAND_TORE, {})
        except spiel_welt.WeltFehler:
            return False
        return True
    f = 1.0
    while f > TOR_ENGER_MIN and not reicht(sg):
        f = max(TOR_ENGER_MIN, f - 0.04)
        sg = verteilen(f)
    return sg


def naechstes_tor(sg, station: float, L: float) -> int:
    """Nummer des Tors, das der Station (m) am nächsten liegt."""
    x = float(station) % L
    i = int(np.searchsorted(sg, x)) % len(sg)
    davor = (i - 1) % len(sg)
    return i if (sg[i] - x) % L < (x - sg[davor]) % L else davor


#: Auf den beiden Haupttoren, an denen die KI-Boxenroute abzweigt und einmündet, liegt in keiner der 28 Spielstrecken eine dieser Linien,
#: und die Verbindung ist nie kürzer als 6,2 m (Monza). Ein Bau, in dem beides nicht stimmte, stürzte beim Laden ab (Velopark, 26.12.2026).
BOX_ANSCHLUSS_LINIEN = ('corner_start_lines', 'corner_end_lines', 'brake_lines', 'retire_lines')
BOX_ANSCHLUSS_MIN_M = 6.0
#: So viele Tore weit wird ein freies gesucht
BOX_ANSCHLUSS_SUCHE = 12


def box_anschluesse(ai) -> list:
    """Abzweig und Einmündung der KI-Boxenroute: ``link`` (Eintrag aus ``links``), ``feld`` (Seite des Haupttors), ``tor``, ``boxentor``,
    ``meter`` in Fahrtrichtung zwischen beiden (negativ: rückwärts), ``linien`` auf dem Haupttor und ``frei`` (nächstes Haupttor
    entgegen bzw. in Fahrtrichtung ohne Linie und mit genug Abstand, None: keins)."""
    route = next((r for r in ai.get('routes', []) if r.get('type') == 'pit'), None)
    if route is None:
        return []
    links = {int(l['id']): l for l in ai['links']}
    ort = {int(g['id']): np.asarray(g['position'], float)[[0, 2]] for g in ai['gates']}
    haupt = sorted(int(g['id']) for g in ai['gates'] if 'pit' not in g['name'])
    nr, n = {g: i for i, g in enumerate(haupt)}, len(haupt)
    linien = {}
    for k in BOX_ANSCHLUSS_LINIEN:
        for l in ai.get(k, []):
            linien.setdefault(int(l['gate_id']), []).append(k)

    def meter(tor, boxentor, richtung):
        t = ort[haupt[(nr[tor] + 1) % n]] - ort[haupt[(nr[tor] - 1) % n]]
        return float((ort[tor] - ort[boxentor]) @ t) * richtung / max(float(np.hypot(*t)), 1e-9)
    aus = []
    for link, feld, gegen, richtung in ((links.get(int(route['from_link'])), 'from_gate', 'to_gate', -1),
                                        (links.get(int(route['to_link'])), 'to_gate', 'from_gate', 1)):
        if link is None or int(link[feld]) not in nr or int(link[gegen]) not in ort:
            continue
        tor, boxentor = int(link[feld]), int(link[gegen])
        kandidaten = (haupt[(nr[tor] + richtung * k) % n] for k in range(min(BOX_ANSCHLUSS_SUCHE, n)))
        aus.append({'link': link, 'feld': feld, 'tor': tor, 'boxentor': boxentor, 'meter': meter(tor, boxentor, richtung),
                    'linien': linien.get(tor, []),
                    'frei': next((k for k in kandidaten if k not in linien and meter(k, boxentor, richtung) >= BOX_ANSCHLUSS_MIN_M), None)})
    return aus


def boxenanschluesse_freihalten(ai) -> list:
    """Legt Abzweig und Einmündung der KI-Boxenroute auf ein freies Haupttor (siehe ``BOX_ANSCHLUSS_LINIEN``), wenn auf dem jetzigen eine
    Linie liegt oder das Boxentor zu nah ist. Läuft, wenn alle Linien feststehen. Rückgabe: Änderungen fürs Protokoll."""
    geaendert = []
    for a in box_anschluesse(ai):
        if a['frei'] is not None and a['frei'] != a['tor']:
            a['link'][a['feld']] = a['frei']
            geaendert.append({'seite': 'einfahrt' if a['feld'] == 'from_gate' else 'ausfahrt', 'von': a['tor'], 'nach': a['frei'],
                              'meter': round(a['meter'], 1), 'linien': a['linien']})
    return geaendert


#: Querneigung zur Kurveninnenseite (m je m, negativ = nach außen), ab der ein KI-Tor sie mitbekommt (``ki_neigung``, Wirkung in
#: ``spiel_ki.kurvenfaktor``)
KI_NEIGUNG_AB = 0.01
#: racing limit der KI mit ``ideallinie.randstein_nutzen`` so weit innerhalb der weißen Linie (Originale: Median 0,2 m)
KI_RACING_RESERVE_M = 0.2

#: Einfahrtsspur der KI (I8-3, Issue #8): Bei den 30 Spielstrecken beginnt die KI-Boxenroute im Median 188 m (49–515 m)
#: vor dem Verlassen der Fahrbahn und weicht allmählich von der Ideallinie ab (100 m vorher 1,6 m, 50 m vorher 5,9 m;
#: ``analyse/boxeneinfahrt_originale.py``). Bis 28.11.2026 begann sie 30 m vorher und zog quer über die Bahn.
BOX_EINFAHRT_RAND_M = 3.0          # Ziel der Spur: so weit innerhalb des Fahrbahnrands der Boxenseite
BOX_EINFAHRT_ANTEIL = 0.6          # nach diesem Anteil der Spur ist die Boxenseite erreicht
BOX_EINFAHRT_MAX_M = 250.0         # nie weiter als die Verlängerung der Boxen-Spline (spiel_welt, 300 m) reicht
BOX_EINFAHRT_NACH_KURVE_M = 30.0   # Spur beginnt frühestens so weit hinter dem Ende der vorigen Kurve


def einfahrt_spur_laenge(ml, kurven, s_ende, gewuenscht, schritt):
    """Länge der Einfahrtsspur vor ``s_ende`` (Beginn der Boxenroute auf der Strecke): höchstens ``gewuenscht`` und
    ``BOX_EINFAHRT_MAX_M``; beginnt nie in der Kurve davor (dort fährt die KI auf der Boxenroute mit deren Fahrdaten, die
    keine Kurve kennen – wie bei der Ausfahrtsspur, Spieltest 3.11.2026); unter zwei Torabständen entfällt sie."""
    L = ml.laenge
    spur = min(float(gewuenscht or 0.0), BOX_EINFAHRT_MAX_M)
    for kv in kurven or []:
        ende = kv['i_ende']*ml.ds
        zurueck = (s_ende - ende) % L               # Weg vom Kurvenende bis zum Spurende
        if zurueck < L - 300.0:
            spur = min(spur, zurueck - BOX_EINFAHRT_NACH_KURVE_M)
    return spur if spur >= 2*schritt else 0.0


def _auf_asphalt(lat, w, e2, u):
    """Seitlichen Abstand der Boxenlinie (positiv zur Boxenseite) so begrenzen, dass das Auto auf Hauptfahrbahn bzw.
    Gasse bleibt; danach über ``BOX_GLAETTUNG_M`` glätten und erneut begrenzen (kein Knick, kein neuer Überhang)."""
    grenze = w + np.maximum(e2, 0.0) - (BOX_AUTO_HALBBREITE_M + BOX_RAND_M)
    lat = np.minimum(lat, grenze)
    if not np.any(lat >= grenze - 1e-9):
        return lat                                   # nirgends begrenzt: Linie unverändert
    schritt = max(float(np.median(np.diff(u))), 1e-6)
    k = int(round(BOX_GLAETTUNG_M / schritt))
    if k > 1:
        kern = np.ones(k) / k
        # Grenze selbst glätten (gleitendes Minimum, dann Mittelwert): bleibt unter der echten Grenze, knickt aber nicht
        # dort, wo eine kurze Gasse schnell breiter wird (12 m auf 25 m Anlauf: Radius der Grenze unter 10 m)
        h = k // 2
        rand = np.concatenate([np.full(h, grenze[0]), grenze, np.full(k - h, grenze[-1])])
        tief = np.lib.stride_tricks.sliding_window_view(rand, k + 1).min(axis=1)[:len(grenze)]
        rand = np.concatenate([np.full(k, tief[0]), tief, np.full(k, tief[-1])])
        grenze = np.minimum(np.convolve(rand, kern, mode="same")[k:-k], grenze)
        lat = np.minimum(lat, grenze)
        # abwechselnd glätten und begrenzen: die Linie legt sich tangential an die Grenze statt sie zu schneiden
        for _ in range(BOX_GLAETTUNG_DURCHGAENGE):
            rand = np.concatenate([np.full(k, lat[0]), lat, np.full(k, lat[-1])])
            lat = np.minimum(np.convolve(rand, kern, mode="same")[k:-k], grenze)
    return lat


def _boxpfad(ml, qp, rl, param, kurven=None):
    if qp.box is None:
        return None
    pb = param['boxengasse']
    L, U = ml.laenge, qp.box['laenge_entlang_strecke']
    start = qp.box['s_einfahrt']
    release_m = float(pb.get('limiter_release_m', pb['anlauf_m']))
    # Continue smoothly from the racing line before the entry boundary through
    # the exit merge point, including both editable AI merge spans.
    anlauf = qp.box['pit_entry_boundary_end_u']
    entry_start_u = qp.box['pit_entry_boundary_start_u']
    entry_length = anlauf - entry_start_u
    # Einfahrtsspur (I8-3): höchstens 250 m, nie in der Kurve davor
    entry_merge_length = einfahrt_spur_laenge(ml, kurven, float(start + entry_start_u), pb.get('einfahrt_spur_m', 0.0),
                                              float(param['logik']['gate_schritt_m']))
    entry_merge_start_u = entry_start_u - entry_merge_length
    u_start = min(-anlauf, entry_merge_start_u)
    exit_start_u = float(qp.box.get('pit_exit_boundary_start_u', U - release_m))
    exit_end_u = float(qp.box.get(
        'pit_exit_boundary_end_u',
        exit_start_u + float(pb.get('pit_exit_boundary_m', release_m + anlauf + 40.0)),
    ))
    route_end_u = float(qp.box.get(
        'pit_exit_merge_end_u',
        max(U, exit_end_u + max(float(pb.get('ausfahrt_spur_m', 0.0)), 0.0)),
    ))
    if kurven and route_end_u > exit_end_u:
        # zusätzlich 30 m vor dem Bremspunkt der nächsten Kurve: Auf der Spur gelten die Fahrdaten der Boxenroute, die keine
        # Kurve kennen (Spieltest 3.11.2026, „Kurz Links“)
        s0 = start + exit_end_u
        frei = route_end_u - exit_end_u
        for kv in kurven:
            a = kv['i_anfang']*ml.ds
            dist = np.mod(a - rl.s_ml, L)
            kand = np.flatnonzero((dist < 250) & (rl.a_laengs < -0.5))
            b = float(rl.s_ml[kand[np.argmax(dist[kand])]]) if len(kand) else a
            dd = (b - 30.0 - s0) % L
            frei = min(frei, 0.0 if dd > L - 300.0 else dd)
        route_end_u = max(U, exit_end_u + max(frei, 0.0))
    if route_end_u - exit_end_u < 2*float(param['logik']['gate_schritt_m']):
        route_end_u = max(U, exit_end_u)                 # zu kurze Spur entfällt (wie vor PR #9)
    u_end = min(route_end_u, L - 0.25)
    landmarks = [entry_merge_start_u, entry_start_u, 0.0, anlauf, U, exit_start_u, exit_end_u, route_end_u]
    u = np.unique(np.r_[
        np.linspace(u_start, u_end, int(np.ceil(u_end - u_start)) + 1),
        [mark for mark in landmarks if u_start <= mark <= u_end],
    ])
    s = start + u
    st = ml.stationen(s)
    prof, _ = qp.an(s, L)
    e = prof[pb['seite']]['e']
    vz = 1 if pb['seite'] == 'links' else -1
    w = st.wl if vz > 0 else st.wr
    lane_width = e[:, 2] - e[:, 1]
    lane_edge = vz * (w + e[:, 1] - pit_entry_inset(u, w, qp.box))
    lane_center = lane_edge + vz * lane_width / 2
    alpha = periodisch_interp(st.s, ml.s, rl.alpha_ml, L)

    # Mirror the exit merge: reach the lane centre at the open end of the
    # white line. A zero lead-in uses the marked length to complete the blend.
    entry_blend_end_u = entry_start_u if entry_merge_length > 0 else anlauf
    entry_blend = _pit_racing_weight(u, entry_blend_end_u, entry_merge_start_u)

    # Boxenlinie auf der schnellen Spur: im vollbreiten Abschnitt zur Strecke hin versetzt, mit schmaler Fahrspur.
    r = np.clip(np.minimum(u - pb['anlauf_m'], U - pb['anlauf_m'] - u) / pb['uebergang_m'], 0, 1)
    r = r * r * (3 - 2 * r)
    v_spur = boxen_spurversatz(pb) * r
    d = (1 - entry_blend) * lane_center + entry_blend * alpha
    # Gassenmitte bleibt Bezug für Boxen und Garagen
    mitte = _punkt(ml, s, d)
    # Boxenlinie auf der schnellen Spur wie bei allen Originalen (PR #9 legte sie in die Gassenmitte; zurück 29.11.2026).
    # ``r`` ist an Ein- und Ausfahrt 0, die weißen Linien und die Übergaben bleiben unberührt.
    d = d - vz * v_spur
    # Bis zum Ende der weißen Ausfahrtslinie in der Gasse (PR #9). Danach zwei Stufen: auf den ersten
    # ``PIT_AUSFAHRT_STREIFEN_M`` vom Asphaltstreifen an den Fahrbahnrand der Boxenseite, auf der Ausfahrtsspur dort
    # bleiben und ab 40 % weich auf die Ideallinie (Ausfahrtsspur vor PR #9, Spieltests 3.11.2026)
    spur_ist = route_end_u - exit_end_u
    if spur_ist > 0:
        t1 = _smoothstep5((u - exit_end_u) / min(PIT_AUSFAHRT_STREIFEN_M, spur_ist))
        t = np.clip((u - exit_end_u) / spur_ist, 0.0, 1.0)
        t2 = np.where(t < 0.4, 0.0, 0.5 - 0.5*np.cos(np.pi*(t - 0.4)/0.6))
        ziel = (1 - t2) * vz * (w - BOX_EINFAHRT_RAND_M) + t2 * alpha
        d = (1 - t1) * d + t1 * ziel
    # I8-2: Auto bleibt auf Hauptfahrbahn bzw. Gasse
    d = vz * _auf_asphalt(vz * d, w, e[:, 2], u)
    pos = _punkt(ml, s, d)

    # Querschnitt der offenen Spline bleibt an den Anschlussknoten nicht entartet.
    breite = lane_width.copy()
    ueber = np.minimum(np.clip(u / pb['anlauf_m'], 0, 1), np.clip((U - u) / pb['anlauf_m'], 0, 1))
    active_pit_corridor = (((u >= entry_start_u) & (u <= anlauf))
                           | ((u >= U) & (u <= route_end_u)))
    outside_pit_corridor = ~active_pit_corridor
    breite[outside_pit_corridor] = np.maximum(
        breite[outside_pit_corridor],
        (1 - ueber[outside_pit_corridor])
        * (st.wl[outside_pit_corridor] + st.wr[outside_pit_corridor]),
    )
    spur_halb = breite / 2
    if v_spur.max() > 0:
        spur_halb = (1 - r) * spur_halb + r * np.minimum(spur_halb, float(pb['spur_halbbreite_m']))
    # An Ein- und Ausfahrtstrichter Korridor auf volle Gassenbreite öffnen, um Zonenstrafen zu vermeiden.
    entry_mask = np.clip((anlauf - u) / anlauf, 0, 1)
    exit_mask = np.clip((u - (U - anlauf)) / anlauf, 0, 1)
    taper_mask = np.maximum(entry_mask, exit_mask)
    spur_halb = np.maximum(spur_halb, taper_mask * (breite / 2))

    entry_u = np.linspace(
        entry_start_u,
        anlauf,
        max(2, int(np.ceil(entry_length / 2.0)) + 1),
    )
    # Both painted lines follow the track-side edge of the paved corridor.
    # The AI gate width can be wider and can change abruptly at the pit markers.
    entry_boundary_d = np.interp(entry_u, u, lane_edge)
    markierungen = {'entry': {'u': entry_u.tolist(), 'd': entry_boundary_d.tolist()}}

    exit_start_u = float(qp.box.get('pit_exit_boundary_start_u', U - release_m))
    exit_end_u = float(qp.box.get('pit_exit_boundary_end_u', exit_start_u))
    exit_u = np.unique(np.r_[
        np.linspace(exit_start_u, exit_end_u, max(2, int(np.ceil((exit_end_u - exit_start_u) / 2.0)) + 1)),
        U if exit_start_u <= U <= exit_end_u else [],
    ])
    exit_boundary_d = np.interp(exit_u, u, lane_edge)
    markierungen['exit'] = {'u': exit_u.tolist(), 'd': exit_boundary_d.tolist()}

    entry_merge_idx = int(np.argmin(np.abs(u - entry_merge_start_u)))
    exit_merge_idx = int(np.argmin(np.abs(u - route_end_u)))
    ai_merge_markers = {
        'entry': pos[entry_merge_idx].tolist(),
        'exit': pos[exit_merge_idx].tolist(),
    }

    spur_v = vz * v_spur
    sb = _polygon_s(pos, False)
    t = _einheit(np.gradient(pos, axis=0))
    normal = _einheit(np.cross(t, [0, 1, 0]))
    exit_idx = int(np.argmin(np.abs(u - U)))
    return {'position': pos, 'mitte': mitte, 's': sb, 'main_s': s, 'u': u, 'breite': breite,
            'lane_width': lane_width, 'lane_edge': lane_edge,
            'spur_halb': spur_halb, 'spur_v': spur_v, 't': t, 'normal': normal, 'laenge': float(sb[-1]),
            'einfahrt_s': float(np.interp(0, u, sb)), 'ausfahrt_s': float(np.interp(U, u, sb)), 'offset': d,
            'markierungen': markierungen, 'ai_merge_markers': ai_merge_markers,
            'ausfahrt_position': pos[exit_idx].tolist(),
            'einfahrt_spur': float(entry_merge_length), 'ausfahrt_spur': float(max(route_end_u - exit_end_u, 0.0)),
            'merge_end_u': float(route_end_u)}


def _linien_kurven(ml, kurven, s_aus_ende, s_ein_anfang):
    """Für BO-08: Kurve, in der das offene Ende der weißen Einfahrtslinie liegt (Index oder None), und Weg vom Ende der
    weißen Ausfahrtslinie bis zum Anfang der nächsten Kurve (m, None ohne Kurven); ``ausfahrt_frueher_m``: um so viel muss die Linie
    früher enden, damit ``PIT_AUSFAHRT_VOR_KURVE_M`` frei bleiben."""
    from .querprofil import PIT_AUSFAHRT_VOR_KURVE_M
    L = ml.laenge
    ein_kurve, aus_m, frueher = None, None, 0.0
    for i, kv in enumerate(kurven or []):
        a, e = kv['i_anfang']*ml.ds, kv['i_ende']*ml.ds
        if (s_ein_anfang - a) % L <= (e - a) % L:
            ein_kurve = i
        d = (a - s_aus_ende) % L
        if (s_aus_ende - a) % L <= (e - a) % L or d > L - 300.0:
            d = 0.0                  # endet in der Kurve oder knapp dahinter (Donington: Ausfahrt mündet in Redgate)
            frueher = max(frueher, PIT_AUSFAHRT_VOR_KURVE_M + (s_aus_ende - a) % L)
        else:
            frueher = max(frueher, PIT_AUSFAHRT_VOR_KURVE_M - d)
        aus_m = d if aus_m is None else min(aus_m, d)
    return {'einfahrt_in_kurve': ein_kurve, 'ausfahrt_bis_kurve_m': None if aus_m is None else float(aus_m),
            'ausfahrt_frueher_m': float(frueher)}


def _offen_an(box, s, feld):
    v = np.asarray(box[feld])
    if v.ndim == 1:
        return np.interp(s, box['s'], v)
    return np.array([np.interp(s, box['s'], v[:, i]) for i in range(v.shape[1])]).T


def _pit_gate_limits(ml, box, side, s, normals, release, boundary_end):
    """Left/right offsets and track-side paint weight for the AI pit gates."""
    st = ml.stationen(_offen_an(box, s, 'main_s'))
    d = _offen_an(box, s, 'offset')
    inner = _offen_an(box, s, 'lane_edge')
    outer = inner + side * _offen_an(box, s, 'lane_width')
    left, right = (outer, inner) if side > 0 else (inner, outer)
    join = _pit_racing_weight(s, boundary_end, s[-1])
    left = (1 - join) * left + join * st.wl
    right = (1 - join) * right - join * st.wr

    # Express both limits in the gate's right-pointing normal, with zero at
    # the route centre. Use the same widths for the track, white and racing
    # limits so none of the waypoints can sit outside its own track limit.
    normal_factor = np.clip(-np.einsum('ij,ij->i', st.nl, normals[:, [0, 2]]), 0.0, 1.0)
    left = np.minimum((d - left) * normal_factor, 0.0)
    right = np.maximum((d - right) * normal_factor, 0.0)
    legacy_half_width = _offen_an(box, s, 'spur_halb')
    approach = _smoothstep5((s - release + 20.0) / 20.0)
    left = approach * left - (1 - approach) * legacy_half_width
    right = approach * right + (1 - approach) * legacy_half_width
    return left, right, approach * (1 - join)


#: Ausdehnung der Träger-Tafel quer zur Fläche (lokal −Z, Modell por_dressing_brake_marker_a: Z −0,88 … 0,06 m)
BREMSMARKER_TIEFE_M = 0.9


def bremsmarker_berechnen(ml, qp, rl, kurven, param):
    """Entfernungstafeln vor Kurven mit starker Bremsung (25.10.2026).

    Je Kurve: Geschwindigkeitsabbau = höchste Geschwindigkeit auf der Geraden davor minus kleinste in der Kurve
    (Generatorprofil der Ideallinie). Tafeln in ``abstaende_m`` vor dem Kurvenanfang (Mittellinie):
    100 m ab ``min_abbau_kmh`` Abbau, je 50 m mehr Tafel 50 km/h mehr Abbau (250 m ab 200 km/h);
    die 50-m-Tafel steht wie die 100-m-Tafel an jeder Kurve ab ``min_abbau_kmh``; jeweils soweit die
    Gerade (−20 m) reicht. Seite der Ideallinie (außen), ``rand_m`` neben dem Fahrbahnrand, höchstens bis
    1,2 m vor die Barriere; Boxenseite im Boxenbereich wird gemieden; Tafeln näher als 4 m an einem anderen
    Streckenteil entfallen. Matrix im pkg-Layout (Zeilenvektor, Translation 12–14): lokales X gegen die
    Fahrtrichtung (Tafelfläche zu den Fahrern wie in Portimão), Y oben.
    """
    pb = param.get('bremsmarker') or {}
    if not pb.get('aktiv', True) or not kurven:
        return []
    L, ds = ml.laenge, ml.ds
    s_rl = np.asarray(rl.s_ml, float)
    v, a_l = np.asarray(rl.v, float), np.asarray(rl.a_laengs, float)
    alpha = rl.alpha_ml
    box = getattr(qp, 'box', None) or {}
    mitte = ml.ref.pos[:, [0, 2]]
    ordnung = sorted(kurven, key=lambda k: k['i_anfang'])
    from . import kurven_einzeln
    je_kurve = kurven_einzeln.zuordnen(ordnung, (param.get('kurven') or {}).get('einzeln'), ds, L)
    out = []
    for n, kv in enumerate(ordnung):
        modus = (je_kurve.get(n) or {}).get('bremsmarker', 'auto')       # kurven.einzeln
        if modus == 'aus':
            continue
        min_abbau = 0.0 if modus == 'an' else float(pb.get('min_abbau_kmh', 50.0))
        s_k = kv['i_anfang'] * ds
        vorher = ordnung[n - 1]
        gerade = ((s_k - vorher['i_ende'] * ds) % L) if len(ordnung) > 1 else L
        d = np.mod(s_k - s_rl, L)
        auf_gerade = d <= gerade
        in_kurve = np.mod(s_rl - s_k, L) <= max(10.0, (kv['i_ende'] - kv['i_anfang']) * ds)
        if not auf_gerade.any() or not in_kurve.any():
            continue
        abbau = (float(v[auf_gerade].max()) - float(v[in_kurve].min())) * 3.6
        if abbau < min_abbau:
            continue
        bremst = auf_gerade & (a_l < -1.5)
        bremsweg = float(d[bremst].max()) if bremst.any() else 0.0
        for meter in sorted(int(m) for m in pb.get('abstaende_m', [50, 100, 150, 200, 250])):
            if abbau < min_abbau + max(0, meter - 100) or meter > gerade - 20.0:
                continue
            s_b = (s_k - meter) % L
            st = ml.stationen([s_b])
            seite = 1 if float(periodisch_interp([s_b], ml.s, alpha, L)[0]) >= 0 else -1
            name = 'links' if seite > 0 else 'rechts'
            if box and box.get('seite') == name:
                a0 = float(box['s_einfahrt']) - 50.0
                if (s_b - a0) % L <= float(box['laenge_entlang_strecke']) + 100.0:
                    seite, name = -seite, ('rechts' if seite > 0 else 'links')
            prof, _ = qp.an([s_b], L)
            breite = float(st.wl[0] if seite > 0 else st.wr[0])
            barriere = float(prof[name]['e'][0][5])
            rand = max(1.5, min(float(pb.get('rand_m', 6.0)), barriere - 1.2))
            pos = _punkt(ml, s_b, seite * (breite + rand + (BREMSMARKER_TIEFE_M if seite > 0 else 0.0)))[0]
            fern = np.abs((ml.ref.s - s_b + L / 2) % L - L / 2) > meter + 150.0
            if (
                fern.any()
                and float(np.min(np.linalg.norm(mitte[fern] - pos[[0, 2]], axis=1)))
                < max(float(np.max(ml.wl)), float(np.max(ml.wr))) + 4.0
            ):
                continue
            t = np.array([st.t3[0][0], 0.0, st.t3[0][2]])
            x = -t / np.linalg.norm(t)
            y = np.array([0.0, 1.0, 0.0])
            z = np.cross(x, y)
            out.append({
                'kurve': int(kurven.index(kv)),
                'meter': meter,
                'seite': name,
                's_m': float(s_b),
                'abbau_kmh': round(abbau, 1),
                'bremsweg_m': round(bremsweg, 1),
                'position': pos.tolist(),
                'matrix': x.tolist() + [0.0] + y.tolist() + [0.0] + z.tolist() + [0.0] + pos.tolist() + [1.0],
            })
    return out


def logik_berechnen(ml, qp, rl, param, kurven, kreuzungen=None):
    """Liefert vollständig JSON-fähige Felder für spätere Binärformat-Adapter."""
    L = ml.laenge
    pl = param['logik']
    schritt = float(pl['trackspace_schritt_m'])
    if not 7 <= schritt <= 11:
        raise ValueError('TrackSpace step must be 7–11 m')
    ns = max(3, int(round(L / schritt)))
    s_ts = np.arange(ns) * L / ns
    pos_ts = ml.stationen(s_ts).pos
    fort = Fortschritt(s_ts, pos_ts, True, L)
    splines = [{'name': 'maintrack', 'closed': True, 'position': pos_ts.tolist(),
                'progress': fort.an(s_ts).tolist(), 'laenge_m': fort.laenge}]
    box = _boxpfad(ml, qp, rl, param, kurven)
    pitfort = None
    if box is not None:
        exit_paint = box['markierungen']['exit']
        exit_u = np.asarray(exit_paint['u'], float)
        exit_s = np.interp(exit_u, box['u'], box['s'])
        exit_d = np.asarray(exit_paint['d'], float)
        exit_main_s = qp.box['s_einfahrt'] + exit_u
        exit_paint_pos = _punkt(ml, exit_main_s, exit_d)
        nb = max(1, int(round(box['laenge'] / schritt)))
        s_pit = np.linspace(0, box['laenge'], nb + 1)
        pitpos = _offen_an(box, s_pit, 'position')
        pitfort = Fortschritt(s_pit, pitpos)
        splines.append({
            'name': 'pit_1',
            'closed': False,
            'position': pitpos.tolist(),
            'progress': pitfort.an(s_pit).tolist(),
            'laenge_m': pitfort.laenge,
        })

    if param['sektoren']['anzahl'] != 3:
        raise ValueError('The game formats expect three sectors')
    grenzen = [0.0]
    feste = param['sektoren'].get('grenzen_m')
    for frac in (1 / 3, 2 / 3) if not feste else ():
        radius = min(float(param['sektoren']['suchbereich_anteil']), 0.12) * L
        kand = np.flatnonzero(np.abs(ml.s - frac * L) <= radius)
        wert = np.abs(ml.kappa_glatt[kand]) + 1e-7 * np.abs(ml.s[kand] - frac * L)
        grenzen.append(float(ml.s[kand[np.argmin(wert)]]))
    if not feste and kreuzungen:
        # Brücken (docs/bruecken.md §17): keine Sektorgrenze zwischen den beiden Durchfahrten einer Kreuzung
        from . import kreuzung as _kreuzung
        if any(_kreuzung.sektorgrenze_verletzt(kreuzungen, g) for g in grenzen[1:]):
            frei = _kreuzung.sektorgrenzen_waehlen(kreuzungen, ml.s, ml.kappa_glatt, L)
            if frei is not None:
                grenzen[1:] = list(frei)
    if feste:
        if len(feste) != 2 or not 0 < float(feste[0]) < float(feste[1]) < L:
            raise ValueError('sektoren.grenzen_m needs two values 0 < a < b < length (metres from the finish)')
        grenzen += [float(feste[0]), float(feste[1])]
    grenzen.append(L)
    sektoren = [
        {
            'nummer': i + 1,
            's_start_m': grenzen[i],
            's_ende_m': grenzen[i + 1],
            'Start': float(fort.an(grenzen[i])),
            'End': 1.0 if i == 2 else float(fort.an(grenzen[i + 1])),
        }
        for i in range(3)
    ]

    st = ml.ref
    sicher = param['ideallinie']['sicherheitsabstand_m']
    weiss = param['fahrbahn']['randlinie_breite']/2
    # Racing-Grenzen schließen die Ideallinie immer ein: die iterative Linie hält den Abstand euklidisch,
    # entlang der Mittellinien-Normalen kann sie wenige cm über wl-sicher hinausragen.
    grenzen_d = {'left_racing_limit': np.maximum(st.wl-sicher, rl.alpha_ml),
                 'right_racing_limit': np.minimum(-st.wr+sicher, rl.alpha_ml),
                 'left_track_limit': st.wl, 'right_track_limit': -st.wr,
                 'left_white_line': st.wl-weiss, 'right_white_line': -st.wr+weiss,
                 'left_run_off': st.wl+np.maximum(qp.seiten['links']['e'][:, 5]-1, 0),
                 'right_run_off': -st.wr-np.maximum(qp.seiten['rechts']['e'][:, 5]-1, 0)}
    anteil = float(param['ideallinie'].get('randstein_nutzen', 0.0) or 0.0)
    if anteil > 0:
        # I8-6: KI-Grenzen wie bei den Spielstrecken – racing limit bis an die weiße Linie plus Randsteinanteil (Originale:
        # Median 0,2 m innerhalb der weißen Linie, 11–50 % der Tore darüber), Track Limit schließt den Randstein ein
        k_l = np.asarray(qp.seiten['links']['randstein'], float)
        k_r = np.asarray(qp.seiten['rechts']['randstein'], float)
        grenzen_d['left_racing_limit'] = np.maximum(st.wl - weiss - KI_RACING_RESERVE_M + anteil*k_l, rl.alpha_ml)
        grenzen_d['right_racing_limit'] = np.minimum(-st.wr + weiss + KI_RACING_RESERVE_M - anteil*k_r, rl.alpha_ml)
        grenzen_d['left_track_limit'] = st.wl + k_l
        grenzen_d['right_track_limit'] = -st.wr - k_r
    if param['ideallinie'].get('wandgrenzen'):               # neben Mauern des Originals auch die KI beim Überholen nicht näher heran
        from .rennlinie import wandgrenzen_an
        w_l, w_r = wandgrenzen_an(ml, param['ideallinie'])
        grenzen_d['left_racing_limit'] = np.maximum(np.minimum(grenzen_d['left_racing_limit'], w_l), rl.alpha_ml)
        grenzen_d['right_racing_limit'] = np.minimum(np.maximum(grenzen_d['right_racing_limit'], -w_r), rl.alpha_ml)
    raender = {name: _punkt(ml, ml.s, d) for name, d in grenzen_d.items()}
    sg = _tore(pl, kurven, ml, rl)
    ng = len(sg)
    alpha = periodisch_interp(sg, ml.s, rl.alpha_ml, L)
    gpos = _punkt(ml, sg, alpha)
    gt = periodisch_interp(sg, rl.s_ml, rl.t, L)
    normal = _einheit(np.column_stack([-gt[:, 1], np.zeros(ng), gt[:, 0]]))
    typen = (
        'left_racing_limit',
        'right_racing_limit',
        'left_track_limit',
        'right_track_limit',
        'racing_line',
        'left_white_line',
        'right_white_line',
        'left_run_off',
        'right_run_off',
    )
    gates = []
    for i, (p, norm, ss, aa) in enumerate(zip(gpos, normal, sg, alpha)):
        idx = int(round(ss / ml.ds)) % ml.anzahl
        weg = []
        for j, typ in enumerate(typen):
            erwartet = 0 if typ == 'racing_line' else aa - grenzen_d[typ][idx]
            try:
                ell = 0.0 if typ == 'racing_line' else _querabstand(p, norm, raender[typ], idx, erwartet)
            except ValueError:
                if typ.endswith('run_off'):
                    ell = float(erwartet)   # Auslaufrand faltet sich innen in einer engen Kehre: Abstand aus dem Querprofil
                else:                       # enge, breite Kehre (Spa, La Source): Die Torlinie läuft am Innenrand vorbei, dort zählt sein nächster Punkt
                    nah = raender[typ][(idx + np.arange(-70, 71)) % ml.anzahl][:, [0, 2]] - p[[0, 2]]
                    ell = float(np.sign(erwartet) or 1.0) * float(np.linalg.norm(nah, axis=1).min())
            if typ == 'left_racing_limit' and 0 < ell < 0.01:
                ell = 0.0
            if typ == 'right_racing_limit' and -0.01 < ell < 0:
                ell = 0.0
            weg.append({'id': j, 'type': typ, 'length': ell})
        gates.append({
            'id': i,
            'name': 'ai_gate_track_%03d' % i,
            'position': p.tolist(),
            'normal': norm.tolist(),
            'progress': float(fort.an(ss)),
            'waypoints': weg,
        })
    # Querneigung zur Kurveninnenseite an den Toren (Höhe je Meter): Überhöhte Kurven bekommen einen höheren Kurvenfaktor der KI, nach außen
    # geneigte einen kleineren (spiel_ki.kurvenfaktor). Nur Werte ab der Schwelle, damit die Logik ebener Strecken gleich bleibt
    quer = (_punkt(ml, sg, alpha + 2.0)[:, 1] - _punkt(ml, sg, alpha - 2.0)[:, 1]) / 4.0          # + = links höher
    nach_innen = -quer * np.sign(periodisch_interp(sg, rl.s_ml, rl.kappa, L))                      # Krümmung + = Linkskurve
    ki_neigung = [{'gate_id': int(i), 'neigung': round(float(nach_innen[i]), 4)} for i in np.flatnonzero(np.abs(nach_innen) > KI_NEIGUNG_AB)]
    links = [{'id': 0, 'from_gate': ng - 1, 'to_gate': 0}]
    links += [{'id': i, 'from_gate': i - 1, 'to_gate': i} for i in range(1, ng)]
    routes = [{'id': 0, 'type': 'track', 'from_link': 0, 'to_link': ng - 1, 'from_route': 'track', 'to_route': 'track'}]

    if box is not None:
        # Pit approach/merge gates need finer spacing than the main spline so
        # the quintic joins are represented by a smooth sequence in the game.
        # 29.11.2026: dicht (PIT_TOR_DICHT_M) nur an den Übergängen der weißen Linien, sonst im normalen Torabstand. Mit 3 m
        # auf der ganzen Route (PR #9) hatte LongBoy 1.080 statt 710 KI-Tore (KI-05: Originale höchstens 571, ein
        # Editor-Bau mit 598 Toren stürzte beim Laden ab)
        pb = param['boxengasse']
        pit_route_end_s = float(box['s'][-1])
        schritt_g = float(pl['gate_schritt_m'])
        dicht = min(schritt_g, PIT_TOR_DICHT_M)
        ein_u = box['markierungen']['entry']['u']
        bereiche = [(float(ein_u[0]) - 30.0, float(ein_u[-1])),
                    (float(exit_u[0]), float(exit_u[-1]) + PIT_AUSFAHRT_STREIFEN_M)]
        teile = [np.linspace(0, pit_route_end_s, max(4, int(np.ceil(pit_route_end_s / schritt_g)) + 1))]
        for ua, ub in bereiche:
            sa, sb_ = (float(np.clip(np.interp(x, box['u'], box['s']), 0.0, pit_route_end_s)) for x in (ua, ub))
            if sb_ > sa:
                teile.append(np.linspace(sa, sb_, max(2, int(np.ceil((sb_ - sa) / dicht)) + 1)))
        sbg = np.unique(np.concatenate(teile))
        # keine fast gleichen Tore (normales Raster und dichter Abschnitt überlappen)
        sbg = sbg[np.r_[True, np.diff(sbg) > 0.4 * dicht]]
        sbg[-1] = pit_route_end_s
        # Represent the limiter and the paint end exactly, omitting any
        # regular samples that would leave nearly coincident gates.
        anchors = exit_s[[0, -1]]
        anchors = anchors[(anchors >= 0.5) & (anchors <= pit_route_end_s - 0.5)]
        near_anchor = np.any(np.abs(sbg[:, None] - anchors) < 0.5, axis=1)
        sbg = np.unique(np.r_[sbg[~near_anchor], anchors])
        seite = 1.0 if pb['seite'] == 'links' else -1.0
        bpos = _offen_an(box, sbg, 'position')
        bnorm = _einheit(_offen_an(box, sbg, 'normal'))
        left, right, paint_weight = _pit_gate_limits(ml, box, seite, sbg, bnorm, exit_s[0], exit_s[-1])
        track_side = 'right' if seite > 0 else 'left'
        for i, (l_limit, r_limit) in enumerate(zip(left, right)):
            weg = []
            for j, typ in enumerate(typen[:7]):
                if typ == 'racing_line':
                    val = 0.0
                else:
                    limit = l_limit if typ.startswith('left') else r_limit
                    width = abs(limit)
                    if 'racing_limit' in typ:
                        inset = min(sicher, width * 0.4)
                    elif 'white_line' in typ:
                        paint = paint_weight[i] if typ.startswith(track_side) else 0.0
                        inset = min(weiss * (1 - paint), width * 0.4, sicher)
                    else:
                        inset = 0.0
                    val = np.copysign(width - inset, limit)
                weg.append({'id': j, 'type': typ, 'length': float(val)})
            gates.append({
                'id': ng + i,
                'name': 'ai_gate_track_pit_%03d' % i,
                'position': bpos[i].tolist(),
                'normal': bnorm[i].tolist(),
                'progress': float(pitfort.an(sbg[i])),
                'waypoints': weg,
            })

        ein = naechstes_tor(sg, box['main_s'][0], L)
        # The nearest racing gate can be behind the pit route's merge point.
        # Leave at least a metre before the first forward gate to avoid a short
        # or reversed link at the handover.
        exit_join_gate = int(np.searchsorted(sg, (box['main_s'][-1] + 1.0) % L, side='right')) % ng
        nb = len(sbg)
        kanten = [(ein, ng)] + [(ng + i, ng + i + 1) for i in range(nb - 1)] + [(ng + nb - 1, exit_join_gate)]
        links += [{'id': ng + i, 'from_gate': a, 'to_gate': b} for i, (a, b) in enumerate(kanten)]
        routes.append({'id': 1, 'type': 'pit', 'from_link': ng, 'to_link': len(links) - 1, 'from_route': 'track', 'to_route': 'track'})

    def gate_id(ss):
        return naechstes_tor(sg, ss, L)

    kurvenlinien = []
    bremslinien = []
    kurven_tempo = []
    kurven_ki_faktor = []
    from . import kurven_einzeln
    je_kurve = kurven_einzeln.zuordnen(kurven, (param.get('kurven') or {}).get('einzeln'), ml.ds, L)
    for i, kv in enumerate(kurven):
        a = kv['i_anfang']*ml.ds
        e = kv['i_ende']*ml.ds
        kurvenlinien.append({'id': i, 'start_gate': gate_id(a), 'end_gate': gate_id(e),
                            'apex_gate': gate_id(kv['i_scheitel']*ml.ds)})
        # Tempoabbau je Kurve (für spiel_welt.kurven_begrenzen: Vollgas-Knicke zuerst streichen, Issue #8 LongBoy)
        bereich = np.mod(rl.s_ml - a, L) <= (e - a) % L
        vorher = np.mod(a - rl.s_ml, L) <= 300.0
        v_min = float(rl.v[bereich].min()) if bereich.any() else float(periodisch_interp([a], rl.s_ml, rl.v, L)[0])
        v_vor = float(rl.v[vorher].max()) if vorher.any() else v_min
        # Bremsbedarf nur dieser Kurve: höchstes Tempo seit dem langsamsten Punkt der Kurve davor minus eigenes
        # Mindesttempo (für das Zusammenlegen; ``abbau_kmh`` zählt in Kurvenfolgen die Gerade vor der ersten mit)
        s_min = float(rl.s_ml[np.flatnonzero(bereich)[np.argmin(rl.v[bereich])]]) if bereich.any() else float(a)
        davor = kurven[i - 1] if len(kurven) > 1 else None
        if davor is not None:
            da, de = davor['i_anfang']*ml.ds, davor['i_ende']*ml.ds
            vb = np.mod(rl.s_ml - da, L) <= (de - da) % L
            s_davor = float(rl.s_ml[np.flatnonzero(vb)[np.argmin(rl.v[vb])]]) if vb.any() else float(de)
            seit = np.mod(rl.s_ml - s_davor, L) <= (s_min - s_davor) % L
            v_seit = float(rl.v[seit].max()) if seit.any() else v_vor
        else:
            v_seit = v_vor
        kurven_tempo.append({'start_gate': gate_id(a), 'end_gate': gate_id(e), 'v_min_kmh': round(v_min*3.6, 1),
                             'abbau_kmh': round(max(0.0, v_vor - v_min)*3.6, 1),
                             'bremsbedarf_kmh': round(max(0.0, v_seit - v_min)*3.6, 1)})
        # Bremspunkt aus dem berechneten Profil vor dem Kurvenanfang.
        dist = np.mod(a-rl.s_ml, L)
        kand = np.flatnonzero((dist<250) & (rl.a_laengs < -0.5))
        ss = rl.s_ml[kand[np.argmax(dist[kand])]] if len(kand) else a
        bremslinien.append({
            'id': i * 10,
            'gate_id': gate_id(ss),
            'max_speed_m_s': float(periodisch_interp([a], rl.s_ml, rl.v, L)[0]),
        })
        if (je_kurve.get(i) or {}).get('ki_faktor') is not None:
            # kurven.einzeln: eigener Kurventempo-Faktor für die Bremslinien vom Bremspunkt bis zum Kurvenende (spiel_ki)
            kurven_ki_faktor.append({'start_gate': gate_id(ss), 'end_gate': gate_id(e),
                                     'faktor': float(je_kurve[i]['ki_faktor'])})

    retired = []
    for i, kv in enumerate(kurven):
        ss = kv['i_ende'] * ml.ds
        seite = 'right' if kv['richtung'] == 'links' else 'left'
        d = grenzen_d['right_run_off' if seite == 'right' else 'left_run_off'][kv['i_ende']]
        retired.append({
            'id': i,
            'gate_id': gate_id(ss),
            'side': seite,
            'position': _punkt(ml, ss, d)[0].tolist(),
        })

    vs = np.arange(max(16, int(round(L / pl['volume_schritt_m']))))
    vs = vs * L / len(vs)
    if box is not None:
        # On a protected exit, main and pit lookup volumes share the painted
        # divider. Leaving the main volume at full runoff width would let it
        # claim a car that is still wholly on the pit side of the white line.
        main_exit_s = np.mod(exit_main_s, L)
        rel_vs = np.mod(vs - qp.box['s_einfahrt'], L)
        keep = (rel_vs < exit_u[0] - 1e-8) | (rel_vs > exit_u[-1] + 1e-8)
        vs = np.sort(np.r_[vs[keep], main_exit_s])
        vs = _ts_stationen_verdichten(ml, qp, vs, param, gesperrt=lambda s: exit_u[0] - 1e-8 <= float(
            np.mod(s - qp.box['s_einfahrt'], L)) <= exit_u[-1] + 1e-8)
        main_gates = _tor(ml, qp, vs, param)
        outer = 'point4' if param['boxengasse']['seite'] == 'links' else 'point1'
        # Wo die weiße Linie am Fahrbahnrand endet, mindestens PIT_TS_RAND_MIN_M außerhalb bleiben (sonst entartetes Tor)
        vz_m = 1.0 if param['boxengasse']['seite'] == 'links' else -1.0
        st_e = ml.stationen(main_exit_s)
        rand_e = st_e.wl if vz_m > 0 else st_e.wr
        d_aussen = vz_m * np.maximum(vz_m * exit_d, rand_e + PIT_TS_RAND_MIN_M)
        exit_main_pos = _punkt(ml, main_exit_s, d_aussen)
        for i, point in zip(np.searchsorted(vs, main_exit_s), exit_main_pos):
            main_gates[i][outer] = point.tolist()
    else:
        vs = _ts_stationen_verdichten(ml, qp, vs, param)
        main_gates = _tor(ml, qp, vs, param)
    volumes = [_volumes(main_gates, True, 'trackspace_0', 'main')]
    if box is not None:
        s_vol_start = float(box['einfahrt_s'])
        s_vol_end = float(box['s'][-1])
        bs = np.linspace(
            s_vol_start,
            s_vol_end,
            max(2, int(round(max(s_vol_end - s_vol_start, 1.0) / pl['volume_schritt_m'])) + 1),
        )
        # Sample the protected stretch at the painted boundary's own stations.
        # Coarser gates can cut across the paint on a curved exit.
        bs = np.unique(np.r_[bs[(bs < exit_s[0]) | (bs > exit_s[-1])], exit_s])
        exit_width = np.interp(exit_u, box['u'], box['lane_width'])
        pos = _offen_an(box, bs, 'position')
        norm = _einheit(_offen_an(box, bs, 'normal'))
        hw = _offen_an(box, bs, 'breite') / 2
        spur = _offen_an(box, bs, 'spur_halb')
        versatz = _offen_an(box, bs, 'spur_v')
        pbg = param['boxengasse']
        seite_sign = 1.0 if pbg['seite'] == 'links' else -1.0
        entry_shift_m = 4.0
        extra = pbg.get('gebaeude_tiefe_m', 0.0) + 2 if (qp.box.get('garagen_u') is not None) else 0.0
        ext_r, ext_l = (extra, 0.0) if pbg['seite'] == 'rechts' else (0.0, extra)
        vz_g = 1.0 if pbg['seite'] == 'rechts' else -1.0
        tore = []
        exit_indices = {s: i for i, s in enumerate(exit_s)}
        for s, p, n, w, sp, v in zip(bs, pos, norm, hw, spur, versatz):
            if s in exit_indices:
                i = exit_indices[s]
                outside_d = exit_d[i] + seite_sign * exit_width[i]
                flank = outside_d + seite_sign * (4 + extra)
                trackside_lookup = exit_d[i] - seite_sign * PIT_EXIT_LOOKUP_MARGIN_M
                outside, edge_of_runoff, lookup = _punkt(
                    ml, [exit_main_s[i]] * 3, [outside_d, flank, trackside_lookup]
                )
                inside = exit_paint_pos[i]
                points = (lookup, inside, outside, edge_of_runoff) if seite_sign > 0 else (
                    edge_of_runoff, outside, inside, lookup
                )
                tore.append(dict(zip(('point1', 'point2', 'point3', 'point4'), [q.tolist() for q in points])))
                continue
            # The entry offset must not shift the exit corridor under a car
            # driving out along the middle of the pit lane.
            p_eff = p + n * (seite_sign * entry_shift_m) if s < exit_s[0] else p
            # Streckenseite schmal wie in PR #9, aber nie 0: sonst fallen point1/point2 zusammen (entartetes TS-Tor,
            # strecke_test seit PR #9 rot)
            lookup_margin = PIT_EXIT_LOOKUP_MARGIN_M if s > exit_s[-1] else PIT_TS_RAND_MIN_M
            if pbg['seite'] == 'links':
                d_vals = (sp + lookup_margin, sp, -sp, -w - 4 - ext_l + vz_g * v)
            else:
                d_vals = (w + 4 + ext_r + vz_g * v, sp, -sp, -sp - lookup_margin)
            tore.append(dict(zip(('point1', 'point2', 'point3', 'point4'), [(p_eff + n * d).tolist() for d in d_vals])))
        volumes.append(_volumes(tore, False, 'trackspace_pit_0', 'pit'))

    pg = param['startaufstellung']
    if pg['abstand_pole_m'] + (pg['anzahl'] - 1) * pg['abstand_m'] + pg['fahrzeuglaenge_m'] / 2 >= L:
        raise ValueError('Grid is longer than the track')
    plaetze = []
    for i in range(pg['anzahl']):
        ss = -pg['abstand_pole_m'] - i * pg['abstand_m']
        stp = ml.stationen([ss])
        vz = (1 if pg['pole_seite'] == 'links' else -1) * (-1 if i % 2 else 1)
        off = pg['seitenversatz_m']
        off = float(off) if off is not None else float((stp.wl[0] + stp.wr[0]) / 4)
        # 30.11.2026: um die Mitte des Asphalts statt um die Mittellinie (bei asymmetrischer Breite lag eine Reihe sonst
        # neben der Fahrbahn, Generatorfehler „Grid slot lies outside the road“); symmetrisch ist die Verschiebung 0
        d = float((stp.wl[0] - stp.wr[0]) / 2) + vz * off - STARTPLATZ_QUER_M
        if not -stp.wr[0] + 1 <= d <= stp.wl[0] - 1:
            raise ValueError('Grid slot lies outside the road')
        pos = _punkt(ml, ss, d)[0]
        links3 = np.array([stp.nl[0, 0], np.tan(stp.bank[0]), stp.nl[0, 1]])
        oben = _einheit(np.cross(stp.t3[0], links3))
        plaetze.append({
            'name': 'VehiclePlacement$GridSlot%d' % (i + 1),
            'template': 'VehiclePlacement',
            'VehPlacement': {'Group': 'GridWheelMarker', 'Id': i + 1},
            's_hinter_linie_m': ss,
            'progress': float(fort.an(ss)),
            'position': pos.tolist(),
            'matrix': _matrix(pos, stp.t3[0], oben),
        })

    boxen = []
    if box is not None:
        pb = param['boxengasse']
        us = boxen_u(pb, qp.box['laenge_entlang_strecke'])
        for i, u in enumerate(us):
            ss = qp.box['s_einfahrt'] + u
            stp = ml.stationen([ss])
            prof, _ = qp.an([ss], L)
            e = prof[pb['seite']]['e'][0]
            vz = 1 if pb['seite'] == 'links' else -1
            w = stp.wl[0] if vz > 0 else stp.wr[0]
            d = vz * (w + e[1] + 0.75 * (e[2] - e[1]))
            pos = _punkt(ml, ss, d)[0]
            bs = float(np.interp(u, box['u'], box['s']))
            t = _offen_an(box, np.array([bs]), 't')[0]
            boxen.append({
                'name': 'VehiclePlacement$PitBox%d' % (i + 1),
                'template': 'VehiclePlacement',
                'VehPlacement': {'Group': 'Pit'},
                'progress': float(pitfort.an(bs)),
                'main_progress': float(fort.an(ss)),
                'position': pos.tolist(),
                'matrix': _matrix(pos, t),
            })

    drs = []
    for z in zonen.drs_zonen(ml, param):
        drs.append(dict(z, erkennung=float(fort.an(z['erkennung_s_m'])), aktivierung=float(fort.an(z['aktivierung_s_m'])), ende=float(fort.an(z['ende_s_m']))))
    xmode = zonen.xmode_zonen(ml, param)
    markup = []

    def zone(name, typ, start, end, spline='maintrack', props=None):
        markup.append({'Name': name, 'Start': float(start), 'End': float(end), 'SplineName': spline, 'Type': typ, 'Properties': props or {}})

    for sec in sektoren:
        zone('sector%d' % sec['nummer'], 'sector_%d' % sec['nummer'], sec['Start'], sec['End'])
    for d in drs:
        zone('drs_det_%d' % d['ID'], 'drs_det', d['erkennung'], (d['erkennung'] + .003) % 1, props={'ID': d['ID']})
        zone('drs_act_%d' % d['ID'], 'drs_act', d['aktivierung'], d['ende'], props={'ID': d['ID']})
    markup.extend(zonen.xmode_markup(xmode, fort))
    zone('grid_park_osd', 'grid_park_osd', fort.an(-pg['abstand_pole_m'] - (pg['anzahl'] - 1) * pg['abstand_m'] - 10), fort.an(-pg['abstand_pole_m']))
    zone('rolling_start_zone', 'rolling_start_zone', fort.an(-300), fort.an(-20), props={'ID': 0})
    zone('tt_invalidate_lap', 'tt_invalidate_lap', 0, 1)
    zone('safety_car_main', 'safety_car_main', 0, 1)
    zone('safety_car_player_control_countdown', 'safety_car_player_control_countdown', fort.an(-300), 0)

    pitinfo = None
    if box is not None:
        ein, aus = pitfort.an(box['einfahrt_s']), pitfort.an(box['ausfahrt_s'])
        anlauf_m = float(param['boxengasse']['anlauf_m'])
        limiter_start_u = float(qp.box.get('limiter_start_u', anlauf_m))     # querprofil: frei oder Ende des Anlaufs
        lim_a = pitfort.an(float(np.interp(limiter_start_u, box['u'], box['s'])))
        # Limiter release is the painted speed-limit line. The exit-zone boundary
        # is later, at the white pit-exit line, so crossing the former is not itself
        # treated as crossing the pit-exit boundary.
        release_m = float(param['boxengasse'].get('limiter_release_m', anlauf_m))
        lim_b = pitfort.an(exit_s[0])
        entry_boundary_start_u = float(box['markierungen']['entry']['u'][0])
        entry_boundary_start_progress = pitfort.an(float(np.interp(entry_boundary_start_u, box['u'], box['s'])))
        entry_boundary_end_u = float(box['markierungen']['entry']['u'][-1])
        entry_boundary_end_progress = pitfort.an(float(np.interp(entry_boundary_end_u, box['u'], box['s'])))
        exit_boundary_end_u = float(exit_u[-1])
        exit_boundary_end_progress = pitfort.an(exit_s[-1])
        exit_merge_end_u = float(box.get('merge_end_u', qp.box.get('pit_exit_merge_end_u', exit_boundary_end_u)))
        exit_merge_end_s = float(np.interp(exit_merge_end_u, box['u'], box['s']))
        exit_merge_end_progress = pitfort.an(exit_merge_end_s)
        entry_merge_position = box['ai_merge_markers']['entry']
        exit_merge_position = box['ai_merge_markers']['exit']
        for name, a, b in [
            ('pit_lane_entry_zone', entry_boundary_start_progress, entry_boundary_end_progress),
            ('pit_ent_osd', entry_boundary_start_progress, entry_boundary_end_progress),
            ('pit_lim_on', lim_a, lim_b),
            ('pit_sc_exempt', 0, 1),
            ('pitlane_exit_zone', lim_b, exit_boundary_end_progress),
            ('show_pitstop_zone', lim_a, lim_b),
            ('plr_pit_trgr', lim_a, exit_boundary_end_progress),
            ('ai_pit_trigger', 0, 1),
            ('drl', 0, 1),
            ('safety_car_pit', 0, 1),
        ]:
            zone('drl_pit' if name == 'drl' else name, name, a, b, 'pit_1')
        # I8-3: 100 m vor der Einfahrt (vorher 30 m)
        zone('pit_ai_yield', 'pit_ai_yield', fort.an(qp.box['s_einfahrt'] - 100), fort.an(qp.box['s_einfahrt']))
        pitinfo = {
            'einfahrt_main_progress': float(fort.an(qp.box['s_einfahrt'])),
            'ausfahrt_main_progress': float(fort.an(qp.box['s_einfahrt'] + qp.box['laenge_entlang_strecke'])),
            'einfahrt_pit_progress': float(ein),
            'ausfahrt_pit_progress': float(aus),
            'tempolimit_ende_pit_progress': float(lim_b),
            'pit_entry_boundary_end_progress': float(entry_boundary_end_progress),
            'pit_entry_boundary_start_progress': float(entry_boundary_start_progress),
            'pit_exit_boundary_end_progress': float(exit_boundary_end_progress),
            'pit_exit_merge_end_progress': float(exit_merge_end_progress),
            'faltung': qp.box.get('faltung'),
            'linien_kurven': _linien_kurven(ml, kurven, qp.box['s_einfahrt'] + exit_u[-1],
                                            qp.box['s_einfahrt'] + float(box['markierungen']['entry']['u'][0])),
            'pit_exit_join_main_progress': gates[exit_join_gate]['progress'],
            # Ende der weißen Ausfahrtslinie auf der Hauptlinie: hier mündet die Gasse (Safety Car, ZO-05)
            'pit_exit_boundary_end_main_progress': float(fort.an(exit_main_s[-1] % L)),
            'limiter_release_m': float(qp.box['laenge_entlang_strecke'] - qp.box.get('pit_exit_boundary_start_u',
                                                                                     qp.box['laenge_entlang_strecke'] - release_m)),
            'limiter_ende_verschoben_m': float(qp.box.get('limiter_ende_verschoben_m', 0.0)),
            'limiter_start_m': float(limiter_start_u),
            'limiter_start_verschoben_m': float(qp.box.get('limiter_start_verschoben_m', 0.0)),
            'pit_entry_boundary_m': float(entry_boundary_end_u - entry_boundary_start_u),
            'pit_exit_boundary_m': float(exit_u[-1] - exit_u[0]),
            'tempolimit_ende_pit_position': _punkt(
                ml,
                float(exit_main_s[0]),
                float(np.interp(exit_u[0], box['u'], box['offset']))
            ).tolist(),
            'pit_exit_position': box['position'][-1].tolist(),
            'pit_exit_boundary_position': exit_paint_pos[-1:].tolist(),
            'ai_merge_markers': {
                'entry': entry_merge_position,
                'exit': exit_merge_position,
            },
            'tempolimit_kmh': param['boxengasse']['tempolimit_kmh'],
            'laenge_m': box['laenge'],
            'position': box['position'].tolist(),
            'mitte_position': box['mitte'].tolist(),
            'seite': param['boxengasse']['seite'],
            # tatsächliche Längen nach den Kurvenregeln (Prüfregeln, spiel_welt)
            'einfahrt_spur_m': float(box['einfahrt_spur']),
            'ausfahrt_spur_m': float(box['ausfahrt_spur']),
            'gebaeude': qp.box.get('garagen_u') is not None,
            'tor_abstand_m': 0.25 * param['boxengasse']['breite'],
            'gebaeude_tiefe_m': float(param['boxengasse'].get('gebaeude_tiefe_m', 0.0)),
            'gebaeude_modell': param['boxengasse'].get('gebaeude_modell', 'generiert'),
            'breite': float(param['boxengasse']['breite']),
            'markierungen': box['markierungen'],
            'mauer_abstand_m': float(param['boxengasse'].get('mauer_abstand_m', 0.6)),
            'mauer_dicke': float(param['boxengasse'].get('mauer_dicke', 0.4)),
            'progress': pitfort.an(box['s']).tolist(),
            'main_progress': fort.an(box['main_s']).tolist(),
        }

    for platz in plaetze + boxen:
        platz['uniqueid'] = uuid.uuid5(uuid.NAMESPACE_URL, 'ego-strecke:' + param['name'] + ':' + platz['name']).hex

    return {
        'format': 'ego-strecke-logik',
        'version': 1,
        'name': param['name'],
        'koordinatensystem': {'achsen': 'y_oben_rechtshaendig', 'einheit': 'm'},
        'fortschritt': '3D-Polygonbogenlänge der genannten TrackSpace-Spline ab Knoten 0, normiert 0…1',
        'laenge_m': L,
        'ideallinie_laenge_m': rl.laenge,
        'rundenzeit_s': rl.rundenzeit,
        'fahrzeug': param['fahrzeug'],
        'optimierung': rl.optimierung['info'],
        'sektoren': sektoren,
        'drs': drs,
        'x_mode': xmode,
        'start_ziel': {
            'progress': 0.0,
            'punkte': [_punkt(ml, 0, -ml.ref.wr[0])[0].tolist(), _punkt(ml, 0, ml.ref.wl[0])[0].tolist()],
        },
        'startplaetze': plaetze,
        'boxenplaetze': boxen,
        'boxengasse': pitinfo,
        'bremsmarker': bremsmarker_berechnen(ml, qp, rl, kurven, param),
        'kurven': kurven,
        'kurven_tempo': kurven_tempo,
        'kurven_ki_faktor': kurven_ki_faktor,
        **({'ki_neigung': ki_neigung} if ki_neigung else {}),
        'streckengrenzen': {
            'progress': fort.an(ml.s).tolist(),
            'links': raender['left_track_limit'].tolist(),
            'rechts': raender['right_track_limit'].tolist(),
        },
        'ideallinie': {
            'position': rl.pos.tolist(),
            'progress': fort.an(rl.s_ml).tolist(),
            'geschwindigkeit_m_s': rl.v.tolist(),
            'kruemmung_1_m': rl.kappa_roh.tolist(),
        },
        'spielformate': {
            'TrackSpace': {'splines': splines},
            'AISplineData': {
                'name': 'default',
                'gates': gates,
                'links': links,
                'routes': routes,
                'brake_lines': bremslinien,
                'corner_start_lines': [{'id': k['id'], 'gate_id': k['start_gate']} for k in kurvenlinien],
                'corner_end_lines': [{'id': k['id'], 'gate_id': k['end_gate']} for k in kurvenlinien],
                'retire_lines': retired,
            },
            'TS': {'Version': 'ts_data_v3.002', 'volume_lists': volumes},
            'TM': {'Version': 'ts_data_v3.002', 'markup': markup},
            'vehicles_layer': {
                'matrixkonvention': 'Zeilenvektor; Position m[12:15]; lokale +Z vorwärts',
                'placements': plaetze + boxen,
            },
        },
        'annahmen': [
            'TM-Zonenbereiche sind Generatorregeln; Pflichtumfang und Wirkung nicht im Spiel geprüft',
            'VehiclePlacement-Template und VehPlacement-Gruppen aus passendem Träger übernehmen',
            'Garagen und corner_start_lines/pair_id brauchen Template-/Adapterregeln',
            'Tempolimit ist Metadatum; kein unbekanntes TM-Property dafür erfunden',
        ],
    }
