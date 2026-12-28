"""Fahrtrichtung der ganzen Strecke umkehren (Menü „Bearbeiten → Fahrtrichtung umkehren“, 25.12.2026).

Die Strecke bleibt, wo sie ist; nur die Autos fahren andersherum. Umgeschrieben werden die Daten selbst (nicht der Schalter
``mittellinie.umkehren`` des Werkzeugkastens, der nur Punkte, Breiten und Querneigung dreht), danach lässt sich alles weiter
bearbeiten. Vorbild sind die Strecken, die das Spiel in beiden Richtungen hat (Zandvoort, Austria, Silverstone):

* Ziellinie und Boxengasse bleiben am Ort: Seite links ↔ rechts, Einfahrt ↔ Ausfahrt. Die Pole bleibt auf derselben Seite des
  Asphalts, in Fahrtrichtung also auf der anderen.
* DRS- und Straight-Mode-Zonen gelten auf denselben Geraden: aus dem Ende wird der Beginn (im Spiel bei 6 von 7 DRS-Zonen,
  meist 20–140 m versetzt). Der Erkennungspunkt liegt so weit vor der Aktivierung wie vorher.
* Abschnitte (Fahrbahn, Seitenraum), Einstellungen je Kurve und Sektorgrenzen bleiben an ihrem Ort.
* Umgebung und Höhenkarte liegen in festen Koordinaten und bleiben unberührt.

Stationen: Der erste Eingabepunkt bleibt der erste, also wird aus ``s`` immer ``Rundenlänge − s``. Dafür braucht es die genaue
Länge der Mittellinie aus der Vorschau (``braucht_laenge``).
"""

from __future__ import annotations

import math

from . import assistenten
from .input_geometry import segment_shape, transition_pieces
from .kopieren import hat_zielmeter
from .project import point_xyz

ANDERE_SEITE = {"links": "rechts", "rechts": "links"}
#: Vorgaben des Werkzeugkastens (``strecke.definition.STANDARD``), wenn ein Projekt den Wert nicht setzt
BOX_STANDARD = {"seite": "rechts", "einfahrt_vor_start_m": 400.0, "ausfahrt_nach_start_m": 400.0, "anlauf_m": 50.0,
                "limiter_release_m": 50.0}
POLE_STANDARD = "links"
MAX_SCHLIESSFEHLER_M = 50.0


def braucht_laenge(raw) -> bool:
    """Hängen Angaben an Streckenmetern? Dann geht das Umkehren nur mit der genauen Rundenlänge."""
    fahrbahn = raw.get("fahrbahn") or {}
    return bool(fahrbahn.get("abschnitte") or fahrbahn.get("asphalt_rot") or (raw.get("seitenraum") or {}).get("abschnitte")
                or (raw.get("start_ziel") or {}).get("s") or hat_zielmeter(raw)
                or (raw.get("mittellinie") or {}).get("art") == "csv" or (raw.get("mittellinie") or {}).get("umkehren"))


def aus_vorschau(raw, preview) -> dict:
    """Maße der aktuellen Vorschau für ``anwenden``: Rundenlänge, Länge der Boxengasse, Station des künftigen ersten Punkts."""
    if not preview or not preview.get("length"):
        return {}
    ml, laenge, erster = raw["mittellinie"], float(preview["length"]), 0.0
    if (ml.get("art") == "csv" or ml.get("umkehren")) and preview.get("object_s"):
        erster = (float(preview["object_s"][0 if ml.get("umkehren") else -1]) + float(preview.get("s_start") or 0)) % laenge
    return {"laenge": laenge, "erster_s": erster, "boxen_m": (preview.get("pit_gap") or {}).get("laenge")}


def linie(preview) -> dict:
    """Vorschau mit der Mittellinie in Gegenrichtung ab der Ziellinie (für die Berechnung der Kameras)."""
    pos = preview["pos"]
    return dict(preview, pos=[pos[0]] + pos[:0:-1])


def reihenfolge(ml, geschlossen=True) -> list:
    """Alte Nummern der Eingabepunkte bzw. Segmente in der neuen Reihenfolge. In der geschlossenen Runde bleibt der erste Punkt
    der erste (Nullpunkt der Streckenmeter), ein doppelter Endpunkt (= erster Punkt) bleibt am Ende."""
    if ml.get("art") == "segmente":
        return list(range(len(ml.get("segmente") or [])))[::-1]
    punkte = ml.get("punkte") or []
    n = len(punkte)
    if not geschlossen or n < 3:
        return list(range(n))[::-1]
    ende = n - 1 if math.dist(point_xyz(punkte[0]), point_xyz(punkte[-1])) < 1e-3 else n
    return [0] + list(range(ende - 1, 0, -1)) + list(range(ende, n))


# ------------------------------------------------------------------ Eingabelinie
def _seiten_tauschen(e):
    """Breiten links ↔ rechts, Querneigung mit anderem Vorzeichen (positiv = in Fahrtrichtung links höher)."""
    links, rechts = e.pop("breite_links", None), e.pop("breite_rechts", None)
    if rechts is not None:
        e["breite_links"] = rechts
    if links is not None:
        e["breite_rechts"] = links
    if e.get("querneigung_grad"):
        e["querneigung_grad"] = -e["querneigung_grad"]


def _punkte(ml, geschlossen):
    punkte = ml.get("punkte") or []
    for p in punkte:
        if isinstance(p, dict):
            _seiten_tauschen(p)
    punkte[:] = [punkte[i] for i in reihenfolge(ml, geschlossen)]


def _kette(quelle):
    """(Endpunkt, Drehung im Bogenmaß, Höhen an den Segmentgrenzen) der Segmentkette ohne Übergänge."""
    start = quelle.get("start") or {}
    x, z = float(start.get("x", 0)), float(start.get("z", 0))
    hoehen = [float(start.get("hoehe", start.get("y", 0)))]
    phi0 = phi = math.radians(float(start.get("richtung_grad", 0)))
    for seg in quelle["segmente"]:
        laenge, k0, k1 = segment_shape(seg)
        n = 1 if k0 == k1 else max(8, min(512, math.ceil(laenge)))      # Bögen exakt, Klothoiden in Stücken
        for j in range(n):
            k = k0 + (k1 - k0) * (j + .5) / n
            dreh = k * laenge / n
            sehne = laenge / n if abs(dreh) < 1e-12 else 2 * math.sin(dreh / 2) / k
            x += sehne * math.cos(phi + dreh / 2)
            z -= sehne * math.sin(phi + dreh / 2)
            phi += dreh
        if seg.get("hoehe_ende") is not None:
            hoehen.append(float(seg["hoehe_ende"]))
        else:
            hoehen.append(hoehen[-1] + laenge * float(seg.get("steigung_prozent") or 0) / 100)
    return (x, z), phi - phi0, hoehen


def _segmente(quelle, regeln=None, max_fehler=MAX_SCHLIESSFEHLER_M):
    """Segmentkette in Gegenrichtung: Reihenfolge, Bogenrichtung, Klothoidenradien, Übergänge und Höhen. Der Startpunkt
    bleibt (geschlossene Kette), damit der Werkzeugkasten den Schließfehler genauso verteilt und die Strecke liegen bleibt."""
    segmente = quelle.get("segmente") or []
    if not segmente:
        return
    start = quelle.setdefault("start", {})
    (xe, ze), drehung, hoehen = _kette(quelle)
    x0, z0 = float(start.get("x", 0)), float(start.get("z", 0))
    phi0 = math.radians(float(start.get("richtung_grad", 0)))
    phi = phi0 + drehung + math.pi
    if math.hypot(xe - x0, ze - z0) <= max_fehler:
        # Übergang über den Start: Der Werkzeugkasten setzt die Kette so an, dass das erste Segment genau auf der Eingabe
        # liegt (``segmente_zu_punkten``). In Gegenrichtung ist das erste ein anderes, der Startpunkt rückt um den Unterschied.
        quer = 0.0
        if isinstance(regeln, dict) and regeln.get("aktiv") is True:
            uebergaenge = transition_pieces(segmente, regeln)[1]
            if uebergaenge and uebergaenge[-1][0] == len(segmente) - 1:
                _, laenge, dk = uebergaenge[-1]
                quer = -dk * laenge * laenge / 48
        x = x0 - quer * math.sin(phi0) + quer * math.sin(phi)
        z = z0 - quer * math.cos(phi0) + quer * math.cos(phi)
        dy = hoehen[0] - hoehen[-1]                    # Höhenfehler am Rundenschluss: verteilt der Werkzeugkasten
    else:
        x, z, dy = xe, ze, 0.0                         # offene Kette: beginnt am alten Ende
    start["x"], start["z"] = round(x, 4), round(z, 4)
    start["richtung_grad"] = round((math.degrees(phi) + 180) % 360 - 180, 6)
    start.pop("y", None)
    start["hoehe"] = round(hoehen[-1] + dy, 4)
    for seg, anfang in zip(segmente, hoehen):
        if seg.get("richtung") in ANDERE_SEITE:
            seg["richtung"] = ANDERE_SEITE[seg["richtung"]]
        if seg.get("typ") == "klothoide":
            seg["radius_anfang"], seg["radius_ende"] = seg.get("radius_ende"), seg.get("radius_anfang")
        if seg.get("hoehe_ende") is not None:
            seg["hoehe_ende"] = round(anfang + dy, 4)
        elif seg.get("steigung_prozent"):
            seg["steigung_prozent"] = -seg["steigung_prozent"]
        if isinstance(seg.get("uebergang"), dict):
            seg["uebergang"] = {{"anfang": "ende", "ende": "anfang"}.get(k, k): v for k, v in seg["uebergang"].items()}
        _seiten_tauschen(seg)
    segmente.reverse()


# ------------------------------------------------------------------ Streckenmeter
def _ordnen(liste, von, bis, laenge, seite=None):
    """Nach dem Beginn sortieren, wenn sich keine zwei Einträge überlappen; sonst entscheidet die Reihenfolge, wer gewinnt."""
    def weit(a, b):
        return (float(b) - float(a)) % laenge

    def trifft(a, b):
        if seite and "beide" not in (a.get(seite, "beide"), b.get(seite, "beide")) and a.get(seite) != b.get(seite):
            return False
        return weit(a[von], b[von]) < (weit(a[von], a[bis]) or laenge)
    if any(e.get(von) is None or e.get(bis) is None for e in liste):
        return
    if not any(trifft(a, b) for i, a in enumerate(liste) for j, b in enumerate(liste) if i != j):
        liste.sort(key=lambda e: float(e[von]))


def _bereiche(raw, laenge, erster_s):
    """Abschnitte in Metern der Eingabelinie: aus ``von … bis`` wird ``L − bis … L − von``. Rückgabe: Anzahl."""
    def neu(von, bis):
        if float(bis) - float(von) >= laenge - .1:      # ganze Runde bleibt ganze Runde
            return von, bis
        a, b = (erster_s - float(bis)) % laenge, (erster_s - float(von)) % laenge
        return round(a, 1) if a < laenge - .05 else 0.0, round(b, 1) or round(laenge, 1)
    n = 0
    for gruppe in ("fahrbahn", "seitenraum"):
        liste = (raw.get(gruppe) or {}).get("abschnitte") or []
        for e in liste:
            n += 1
            if e.get("von_s") is not None and e.get("bis_s") is not None:
                e["von_s"], e["bis_s"] = neu(e["von_s"], e["bis_s"])
            _seiten_tauschen(e)
            if e.get("seite") in ANDERE_SEITE:
                e["seite"] = ANDERE_SEITE[e["seite"]]
        _ordnen(liste, "von_s", "bis_s", laenge, "seite" if gruppe == "seitenraum" else None)
    fahrbahn = raw.get("fahrbahn") or {}
    if fahrbahn.get("asphalt_rot"):                     # Ende 0 = Rundenende
        von, bis = fahrbahn["asphalt_rot"]
        fahrbahn["asphalt_rot"] = list(neu(von, bis or laenge))
        n += 1
    return n


def _zonen(raw, laenge):
    """Werte ab der Ziellinie: DRS- und Straight-Mode-Zonen, Einstellungen je Kurve, Sektorgrenzen. Rückgabe: Zahl der Zonen."""
    def neu(s):
        return round((laenge - float(s)) % laenge, 1) % laenge
    drs = (raw.get("drs") or {}).get("zonen") or []
    for z in drs:
        if any(z.get(k) is None for k in ("erkennung_m", "aktivierung_m", "ende_m")):
            continue
        vorher = (float(z["aktivierung_m"]) - float(z["erkennung_m"])) % laenge
        z["aktivierung_m"], z["ende_m"] = neu(z["ende_m"]), neu(z["aktivierung_m"])
        z["erkennung_m"] = round((z["aktivierung_m"] - vorher) % laenge, 1) % laenge
    _ordnen(drs, "aktivierung_m", "ende_m", laenge)
    n = len(drs)
    for gruppe, name in (("x_mode", "zonen"), ("kurven", "einzeln")):
        liste = (raw.get(gruppe) or {}).get(name) or []
        for e in liste:
            if e.get("von_m") is not None and e.get("bis_m") is not None:
                e["von_m"], e["bis_m"] = neu(e["bis_m"]), neu(e["von_m"])
        _ordnen(liste, "von_m", "bis_m", laenge)
        n += len(liste) if gruppe == "x_mode" else 0
    sektoren = raw.get("sektoren") or {}
    if sektoren.get("grenzen_m"):
        sektoren["grenzen_m"] = sorted(neu(g) for g in sektoren["grenzen_m"])
    return n


def _boxengasse(raw, laenge_m=None):
    """Boxengasse am selben Ort: andere Seite, Ein- und Ausfahrt getauscht, Verlauf und Tempolimit gespiegelt.
    ``laenge_m``: tatsächliche Länge der Gasse (der Werkzeugkasten kürzt sie vor engen Kurven). Rückgabe: neue Seite."""
    box = raw.get("boxengasse")
    if not isinstance(box, dict) or not box:
        return None
    wert = lambda k: float(box[k]) if box.get(k) is not None else BOX_STANDARD[k]                      # noqa: E731
    box["seite"] = ANDERE_SEITE[box.get("seite") or BOX_STANDARD["seite"]]
    vor, nach = wert("einfahrt_vor_start_m"), wert("ausfahrt_nach_start_m")
    if vor != nach:
        box["einfahrt_vor_start_m"], box["ausfahrt_nach_start_m"] = nach, vor
    if box.get("verlauf"):
        gesamt = laenge_m or vor + nach
        box["verlauf"] = [[round(gesamt - float(u), 1), a] for u, a in reversed(box["verlauf"])]
    if box.get("limiter_start_m") is not None or box.get("limiter_release_m") is not None:
        beginn = wert("anlauf_m") if box.get("limiter_start_m") is None else float(box["limiter_start_m"])
        box["limiter_start_m"], box["limiter_release_m"] = wert("limiter_release_m"), beginn
    return box["seite"] if box.get("aktiv") else None


# ------------------------------------------------------------------ Alles zusammen
def anwenden(raw, manifest, laenge=None, geschlossen=True, erster_s=0.0, boxen_m=None, kameras=None) -> dict:
    """Kehrt die Fahrtrichtung an Ort und Stelle um. Zweimal angewendet ergibt sich wieder die Ausgangsstrecke.

    ``laenge``: genaue Rundenlänge (nötig, wenn ``braucht_laenge``). ``erster_s``: Station des Eingabepunkts, der danach der
    erste ist (nur für Punkte aus einer Datei und schon umgekehrte Definitionen, sonst 0). ``boxen_m``: Länge der Boxengasse.
    ``kameras``: neu berechnete Lage der Kameras; ohne sie gelten wieder die Kameras des Grundpakets.
    Rückgabe: ``{"boxen": neue Seite oder None, "abschnitte": n, "zonen": n, "kameras": "neu" | "verworfen" | None}``."""
    ml = raw["mittellinie"]
    if laenge is None and braucht_laenge(raw):
        raise ValueError("length required")
    fertig = assistenten.eigene_merken(raw, manifest)
    if ml.get("art") == "csv" or ml.get("umkehren"):    # die Punkte dreht der Werkzeugkasten
        if not ml.pop("umkehren", False):
            ml["umkehren"] = True
    elif ml.get("art") == "segmente":
        _segmente(ml, ml.get("uebergaenge"), float(ml.get("max_schliessfehler_m") or MAX_SCHLIESSFEHLER_M))
    else:
        _punkte(ml, geschlossen)
        if isinstance(ml.get("editor_segmentquelle"), dict):    # Herkunft einer umgewandelten Segmentstrecke
            _segmente(ml["editor_segmentquelle"])
    fahrbahn = raw.get("fahrbahn")
    if isinstance(fahrbahn, dict):
        _seiten_tauschen(fahrbahn)
    bericht = {"boxen": _boxengasse(raw, boxen_m), "abschnitte": 0, "zonen": 0, "kameras": None}
    if laenge is not None:
        laenge = float(laenge)
        bericht["abschnitte"], bericht["zonen"] = _bereiche(raw, laenge, erster_s), _zonen(raw, laenge)
        ziel = raw.get("start_ziel")
        if isinstance(ziel, dict) and ziel.get("s"):
            ziel["s"] = round((erster_s - float(ziel["s"])) % laenge, 1) % laenge
        elif erster_s and not (ziel or {}).get("punkt"):        # Ziellinie bleibt, auch wenn ein anderer Punkt der erste ist
            raw.setdefault("start_ziel", {})["s"] = round(erster_s % laenge, 1)
    aufstellung = raw.setdefault("startaufstellung", {})
    aufstellung["pole_seite"] = ANDERE_SEITE[aufstellung.get("pole_seite") or POLE_STANDARD]
    k = raw.get("kameras")
    if isinstance(k, dict) and (k.get("objekte") or k.get("gruppen")):
        k.pop("objekte", None)
        k.pop("gruppen", None)                          # Verschiebungen galten für Orte in der alten Richtung
        if kameras:
            k["objekte"] = kameras
        elif not k:
            raw.pop("kameras")
        bericht["kameras"] = "neu" if kameras else "verworfen"
    fertig()
    return bericht
