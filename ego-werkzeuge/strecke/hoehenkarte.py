"""Höhenkarte der Grundfläche (G1, 8.12.2026, docs/forum_wuensche_gelaende_assets.md).

Ein Raster von Sollhöhen im Streckenbereich in **Projektkoordinaten** (wie Objekte und Hügel, ohne Spielweltversatz) in
``umgebung.json`` → ``gelaende.hoehenkarte``::

    {"x0": -1024.0, "z0": -1024.0, "raster_m": 8.0, "nx": 257, "nz": 257, "einheit_m": 0.05,
     "daten": "<base64(zlib(int16 little endian, Zeile für Zeile, z dann x))>", "quelle": "…"}

Punkt (i, j) liegt bei x = x0 + j·raster, z = z0 + i·raster. Wert ``LEER`` (−32768) = keine Sollhöhe (dort bleibt die
erzeugte Grundfläche). Die Höhen gelten im Höhenbezug der Strecke (Mittellinie ``y``); der Bau addiert wie bei der
Strecke den Spielweltversatz.

Wahlweise ``abstand_strecke_m``/``uebergang_strecke_m`` (23.12.2026): so nah reicht die Karte an die Strecke heran. Fehlen
sie, gelten 10 m + 40 m; der Import aus Assetto Corsa setzt kleinere Werte, weil Strecke und Gelände aus einer Quelle kommen.

Wirkung im Bau (``anwenden``, wie ``spiel_geometrie.huegel_anwenden``): Die Grundfläche geht zur Sollhöhe über, an
der Strecke (bis ``abstand_strecke``, dann ``uebergang_strecke``) und am Lochrand (Anschluss an das Außengelände) bleibt
die erzeugte Höhe. Die 3D-Ansicht des Editors rechnet genauso (``Mapeditor/src/mapeditor/ansicht3d.boden``).
"""

from __future__ import annotations

import base64
import math
import zlib
from typing import Optional, Tuple

import numpy as np

LEER = -32768
EINHEIT_M = 0.05
RASTER_M = 8.0
#: Wirkung der Höhenkarte an der Strecke: bis zu diesem Abstand zur Strecke die erzeugte Höhe, dann Übergang
ABSTAND_STRECKE_M = 10.0
UEBERGANG_STRECKE_M = 40.0
#: am Lochrand (Anschluss an das Außengelände des Grundpakets) ebenso
ABSTAND_RAND_M = 8.0
UEBERGANG_RAND_M = 60.0
#: größter Betrag einer Sollhöhe (m)
HOEHE_MAX_M = 1500.0


class HoehenkarteFehler(ValueError):
    pass


class Hoehenkarte:
    """Sollhöhen ``H`` (nz × nx, NaN = keine) auf dem Raster ab (x0, z0)."""

    def __init__(self, H, x0: float, z0: float, raster_m: float = RASTER_M, quelle: str = ""):
        self.H = np.asarray(H, np.float64)
        if self.H.ndim != 2 or min(self.H.shape) < 2:
            raise HoehenkarteFehler("Height map needs at least 2 × 2 points")
        self.x0, self.z0, self.raster = float(x0), float(z0), float(raster_m)
        if not self.raster > 0:
            raise HoehenkarteFehler("Height map: raster_m must be positive")
        self.quelle = quelle
        #: (Abstand, Übergang) der Wirkung an der Strecke (m)
        self.naehe: Tuple[float, float] = (ABSTAND_STRECKE_M, UEBERGANG_STRECKE_M)

    @property
    def nz(self) -> int:
        return self.H.shape[0]

    @property
    def nx(self) -> int:
        return self.H.shape[1]

    @classmethod
    def leer(cls, x0: float, z0: float, x1: float, z1: float, raster_m: float = RASTER_M, quelle: str = ""):
        """Karte ohne Sollhöhen über dem Rechteck (x0, z0) … (x1, z1) (Projektkoordinaten)."""
        nx = int(math.ceil((x1 - x0) / raster_m)) + 1
        nz = int(math.ceil((z1 - z0) / raster_m)) + 1
        return cls(np.full((nz, nx), np.nan), x0, z0, raster_m, quelle)

    def gitter(self) -> Tuple[np.ndarray, np.ndarray]:
        """Koordinaten der Rasterpunkte: (X, Z) je nz × nx."""
        return np.meshgrid(self.x0 + np.arange(self.nx) * self.raster, self.z0 + np.arange(self.nz) * self.raster)

    def abtasten(self, x, z) -> np.ndarray:
        """Bilinear interpoliert; NaN außerhalb der Karte oder wenn eine der vier Ecken keine Sollhöhe hat."""
        x = np.asarray(x, np.float64)
        z = np.asarray(z, np.float64)
        fx = (x - self.x0) / self.raster
        fz = (z - self.z0) / self.raster
        drin = (fx >= 0) & (fz >= 0) & (fx <= self.nx - 1) & (fz <= self.nz - 1)
        j = np.clip(np.floor(fx).astype(int), 0, self.nx - 2)
        i = np.clip(np.floor(fz).astype(int), 0, self.nz - 2)
        tx = np.clip(fx - j, 0.0, 1.0)
        tz = np.clip(fz - i, 0.0, 1.0)
        H = self.H
        h = ((H[i, j] * (1 - tx) + H[i, j + 1] * tx) * (1 - tz)
             + (H[i + 1, j] * (1 - tx) + H[i + 1, j + 1] * tx) * tz)
        return np.where(drin, h, np.nan)

    def kennwerte(self) -> dict:
        ok = np.isfinite(self.H)
        if not ok.any():
            return {"punkte": 0}
        return {"punkte": int(ok.sum()), "min_m": round(float(np.nanmin(self.H)), 2),
                "max_m": round(float(np.nanmax(self.H)), 2), "raster_m": self.raster, "quelle": self.quelle}


def kodieren(karte: Hoehenkarte, einheit_m: float = EINHEIT_M) -> dict:
    """Karte → Eintrag für ``gelaende.hoehenkarte`` (int16 in ``einheit_m``, zlib, base64)."""
    H = karte.H
    if np.nanmax(np.abs(H), initial=0.0) > HOEHE_MAX_M:
        raise HoehenkarteFehler("Height map: heights beyond ±%.0f m" % HOEHE_MAX_M)
    q = np.where(np.isfinite(H), np.round(np.nan_to_num(H) / einheit_m), LEER)
    q = np.clip(q, LEER + 1, 32767).astype("<i2")
    q[~np.isfinite(H)] = LEER
    daten = base64.b64encode(zlib.compress(q.tobytes(), 9)).decode("ascii")
    d = {"x0": round(karte.x0, 3), "z0": round(karte.z0, 3), "raster_m": karte.raster, "nx": karte.nx,
         "nz": karte.nz, "einheit_m": einheit_m, "daten": daten}
    if karte.quelle:
        d["quelle"] = karte.quelle
    if tuple(karte.naehe) != (ABSTAND_STRECKE_M, UEBERGANG_STRECKE_M):
        d["abstand_strecke_m"], d["uebergang_strecke_m"] = (round(float(w), 2) for w in karte.naehe)
    return d


def dekodieren(d) -> Hoehenkarte:
    """Eintrag ``gelaende.hoehenkarte`` → Karte (prüft Aufbau und Größe)."""
    if not isinstance(d, dict):
        raise HoehenkarteFehler("gelaende.hoehenkarte must be an object ({…})")
    try:
        nx, nz = int(d["nx"]), int(d["nz"])
        x0, z0 = float(d["x0"]), float(d["z0"])
        raster = float(d.get("raster_m", RASTER_M))
        einheit = float(d.get("einheit_m", EINHEIT_M))
        naehe = (min(max(float(d.get("abstand_strecke_m", ABSTAND_STRECKE_M)), 0.0), 200.0),
                 min(max(float(d.get("uebergang_strecke_m", UEBERGANG_STRECKE_M)), 1.0), 500.0))
        roh = zlib.decompress(base64.b64decode(d["daten"]))
    except (KeyError, TypeError, ValueError, zlib.error) as e:
        raise HoehenkarteFehler("gelaende.hoehenkarte cannot be read: %s" % e)
    if not (2 <= nx <= 4096 and 2 <= nz <= 4096) or len(roh) != nx * nz * 2:
        raise HoehenkarteFehler("gelaende.hoehenkarte: %d × %d points do not match the data" % (nx, nz))
    q = np.frombuffer(roh, "<i2").reshape(nz, nx)
    H = np.where(q == LEER, np.nan, q.astype(np.float64) * einheit)
    karte = Hoehenkarte(H, x0, z0, raster, str(d.get("quelle") or ""))
    karte.naehe = naehe
    return karte


def aus_umgebung(daten) -> Optional[Hoehenkarte]:
    """Karte aus ``umgebung.json``-Daten (oder None)."""
    eintrag = ((daten or {}).get("gelaende") or {}).get("hoehenkarte")
    return dekodieren(eintrag) if eintrag else None


def _glatt(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def gewicht(abstand_strecke, abstand_rand, *, ab_strecke: float = ABSTAND_STRECKE_M,
            uebergang_strecke: float = UEBERGANG_STRECKE_M, ab_rand: float = ABSTAND_RAND_M,
            uebergang_rand: float = UEBERGANG_RAND_M) -> np.ndarray:
    """Anteil der Sollhöhe (0 … 1) nach Abstand zur Strecke und zum Lochrand (m)."""
    return (_glatt((np.asarray(abstand_strecke, float) - ab_strecke) / uebergang_strecke)
            * _glatt((np.asarray(abstand_rand, float) - ab_rand) / uebergang_rand))


def anwenden(gp: np.ndarray, abstand_strecke: np.ndarray, loch: dict, karte: Hoehenkarte, versatz) -> dict:
    """Grundflächen-Vertices ``gp`` (N × 3, Spielkoordinaten) zur Sollhöhe der Karte ziehen (verändert ``gp``).

    ``abstand_strecke``: Abstand jedes Vertex zur Strecke in der Draufsicht (m). ``versatz``: Spielweltversatz
    (Projekt → Spiel, samt Höhe). Rückgabe: Bericht."""
    v = np.asarray(versatz, float)
    x0, z0, kante = float(loch['x0']), float(loch['z0']), float(loch['kante'])
    rand = np.minimum.reduce([gp[:, 0] - x0, x0 + kante - gp[:, 0], gp[:, 2] - z0, z0 + kante - gp[:, 2]])
    soll = karte.abtasten(gp[:, 0] - v[0], gp[:, 2] - v[2]) + v[1]
    w = gewicht(abstand_strecke, rand, ab_strecke=karte.naehe[0], uebergang_strecke=karte.naehe[1])
    ok = np.isfinite(soll) & (w > 0)
    alt = gp[ok, 1].copy()
    gp[ok, 1] = alt + (soll[ok] - alt) * w[ok]
    hub = np.abs(gp[ok, 1] - alt)
    return {"vertices": int(ok.sum()), "voll": int(np.count_nonzero(ok & (w > 0.999))),
            "hub_max_m": round(float(hub.max()), 2) if len(hub) else 0.0,
            "hub_mittel_m": round(float(hub.mean()), 2) if len(hub) else 0.0, **karte.kennwerte()}


def dreiecke_rastern(karte: Hoehenkarte, V, T, nur_leere: bool = False) -> int:
    """Höhen der Dreiecke ``V[T]`` (Projektkoordinaten) an den Rasterpunkten der Karte eintragen; mehrere Lagen: die
    oberste. ``nur_leere``: nur Punkte ohne Sollhöhe füllen (Anschlussgelände nach dem Hauptgelände).
    Rückgabe: Zahl der neu gesetzten Punkte."""
    V = np.asarray(V, np.float64)
    T = np.asarray(T, np.int64)
    if not len(T):
        return 0
    P = V[T]                                                  # (m, 3, 3)
    fx = (P[:, :, 0] - karte.x0) / karte.raster
    fz = (P[:, :, 2] - karte.z0) / karte.raster
    j0 = np.maximum(np.ceil(fx.min(1)).astype(np.int64), 0)
    j1 = np.minimum(np.floor(fx.max(1)).astype(np.int64), karte.nx - 1)
    i0 = np.maximum(np.ceil(fz.min(1)).astype(np.int64), 0)
    i1 = np.minimum(np.floor(fz.max(1)).astype(np.int64), karte.nz - 1)
    nj = np.maximum(j1 - j0 + 1, 0)
    ni = np.maximum(i1 - i0 + 1, 0)
    n = nj * ni
    ok = n > 0
    if not ok.any():
        return 0
    tid = np.repeat(np.flatnonzero(ok), n[ok])
    off = np.arange(len(tid)) - np.repeat(np.cumsum(n[ok]) - n[ok], n[ok])
    jj = j0[tid] + off % nj[tid]
    ii = i0[tid] + off // nj[tid]
    x = karte.x0 + jj * karte.raster
    z = karte.z0 + ii * karte.raster
    a, b, c = P[tid, 0], P[tid, 1], P[tid, 2]
    d = (b[:, 2] - c[:, 2]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 2] - c[:, 2])
    with np.errstate(divide="ignore", invalid="ignore"):
        l1 = ((b[:, 2] - c[:, 2]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (z - c[:, 2])) / d
        l2 = ((c[:, 2] - a[:, 2]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (z - c[:, 2])) / d
        l3 = 1.0 - l1 - l2
        y = l1 * a[:, 1] + l2 * b[:, 1] + l3 * c[:, 1]
    innen = (np.abs(d) > 1e-12) & (l1 >= -1e-9) & (l2 >= -1e-9) & (l3 >= -1e-9) & np.isfinite(y)
    if not innen.any():
        return 0
    neu = np.full(karte.H.shape, -np.inf)
    np.maximum.at(neu, (ii[innen], jj[innen]), y[innen])
    treffer = np.isfinite(neu)
    if nur_leere:
        treffer &= ~np.isfinite(karte.H)
    else:
        neu = np.where(np.isfinite(karte.H), np.maximum(karte.H, neu), neu)
    karte.H[treffer] = neu[treffer]
    return int(treffer.sum())


#: Halbe Kante der Karte um die Mitte des Streckenbereichs (m): deckt auch die größeren Felder von Spa und Suzuka
#: (2.560 m) ab, die der Versatzausgleich auf dieselbe Mitte legt
FELD_HALB_M = 1300.0


def feld_karte(versatz, raster_m: float = RASTER_M, quelle: str = "") -> Hoehenkarte:
    """Leere Karte über dem Streckenbereich in Projektkoordinaten (Mitte des Lochs minus Spielweltversatz)."""
    from .umgebung import LOCH
    x0, z0, kante = LOCH
    mx, mz = x0 + kante / 2.0 - float(versatz[0]), z0 + kante / 2.0 - float(versatz[2])
    return Hoehenkarte.leer(mx - FELD_HALB_M, mz - FELD_HALB_M, mx + FELD_HALB_M, mz + FELD_HALB_M, raster_m, quelle)


def luecken_fuellen(karte: Hoehenkarte, schritte: int = 6) -> int:
    """Kleine Lücken (Punkte ohne Sollhöhe mit Nachbarn, z. B. unter Gebäuden des Spielgeländes) aus dem Mittel der
    gesetzten Nachbarn füllen, höchstens ``schritte`` Raster weit. Rückgabe: Zahl gefüllter Punkte."""
    H = karte.H
    gefuellt = 0
    for _ in range(schritte):
        leer = ~np.isfinite(H)
        if not leer.any():
            break
        summe = np.zeros_like(H)
        zahl = np.zeros_like(H)
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            s = np.roll(np.roll(H, di, 0), dj, 1)
            gueltig = np.isfinite(s)
            if di == 1:
                gueltig[0, :] = False
            elif di == -1:
                gueltig[-1, :] = False
            if dj == 1:
                gueltig[:, 0] = False
            elif dj == -1:
                gueltig[:, -1] = False
            summe += np.where(gueltig, s, 0.0)
            zahl += gueltig
        neu = leer & (zahl >= 2)
        if not neu.any():
            break
        H[neu] = summe[neu] / zahl[neu]
        gefuellt += int(neu.sum())
    return gefuellt


def fortsetzen(karte: Hoehenkarte, hoehe_0: float = 0.0, weite_m: float = 300.0) -> int:
    """Punkte ohne Sollhöhe außerhalb des vorhandenen Geländes füllen (23.12.2026, Import aus Assetto Corsa): am Rand gilt die
    Höhe des nächsten Punkts, bis ``weite_m`` läuft sie weich auf ``hoehe_0`` aus. Sonst stünde dort eine Kante, weil das
    Originalgelände kleiner als das Streckenfeld sein kann. Rückgabe: Zahl gefüllter Punkte."""
    H = karte.H
    bekannt = np.isfinite(H)
    if bekannt.all() or not bekannt.any():
        return 0
    wert, da = np.where(bekannt, H, 0.0), bekannt.copy()
    abstand = np.where(bekannt, 0.0, np.inf)
    for schritt in range(1, max(H.shape) + 1):
        if da.all():
            break
        summe, zahl = np.zeros_like(wert), np.zeros_like(wert)
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            a = np.pad(np.where(da, wert, 0.0), 1)[1 + di:1 + di + H.shape[0], 1 + dj:1 + dj + H.shape[1]]
            b = np.pad(da.astype(float), 1)[1 + di:1 + di + H.shape[0], 1 + dj:1 + dj + H.shape[1]]
            summe += a
            zahl += b
        neu = ~da & (zahl > 0)
        wert[neu] = summe[neu] / zahl[neu]
        abstand[neu] = schritt * karte.raster
        da |= neu
    t = 1.0 - _glatt(abstand / max(weite_m, 1e-6))
    fuellung = hoehe_0 + (wert - hoehe_0) * t
    for _ in range(4):                                       # Streifen des schrittweisen Füllens glätten, Bekanntes bleibt
        p = np.pad(np.where(bekannt, H, fuellung), 1, mode="edge")
        fuellung = (p[1:-1, 1:-1] + p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:]) / 5.0
    H[~bekannt] = fuellung[~bekannt]
    return int((~bekannt).sum())


# ------------------------------------------------------------------ C3 Gelände an die Strecke anpassen (20.12.2026)
#: Assistent ``gelaende`` (docs/mapeditor/assistenten_plan.md §5): Breite des Bereichs mit Streckenhöhe und des Übergangs
ANLEHNEN_INNEN_M = 20.0
ANLEHNEN_UEBERGANG_M = 60.0


def anlehnen(karte: Hoehenkarte, punkte, hoehen, halbbreite, innen_m: float = ANLEHNEN_INNEN_M,
             uebergang_m: float = ANLEHNEN_UEBERGANG_M, ueber_alle: bool = True) -> np.ndarray:
    """Sollhöhen nahe der Strecke an die Streckenhöhe anlehnen (aus ``dtm_an_strecke`` des Monaco-Imports).

    Bis ``innen_m`` neben dem Fahrbahnrand gilt die Höhe der Strecke, bis ``innen_m + uebergang_m`` geht sie glatt in die
    vorhandene Karte über. ``ueber_alle``: Streckenhöhe als inverse Distanz über alle Stationen im Umkreis (zwischen
    übereinanderliegenden Ästen entsteht ein Hang statt einer Stufe), sonst die Höhe der nächsten Station. Punkte ohne
    Sollhöhe bekommen nur im inneren Bereich eine. Rückgabe: neue Höhen (nz × nx), die Karte bleibt unverändert."""
    p = np.asarray(punkte, np.float64).reshape(-1, 2)
    h = np.asarray(hoehen, np.float64).reshape(-1)
    hb = np.asarray(halbbreite, np.float64).reshape(-1)
    X, Z = karte.gitter()
    alt = karte.H.ravel()
    neu = alt.copy()
    reichweite = innen_m + uebergang_m + float(hb.max(initial=0.0))
    lo, hi = p.min(0) - reichweite, p.max(0) + reichweite
    P = np.column_stack([X.ravel(), Z.ravel()])
    kandidat = np.nonzero((P[:, 0] >= lo[0]) & (P[:, 0] <= hi[0]) & (P[:, 1] >= lo[1]) & (P[:, 1] <= hi[1]))[0]
    for a in range(0, len(kandidat), 2048):
        k = kandidat[a:a + 2048]
        d = np.sqrt(((P[k, None, :] - p[None, :, :]) ** 2).sum(-1))
        nah = d.argmin(1)
        rand = d[np.arange(len(k)), nah] - hb[nah]
        if ueber_alle:
            w = np.where(d < reichweite + 40.0, 1.0 / np.maximum(d, 2.0) ** 3, 0.0)
            hs = (w * h[None, :]).sum(1) / np.maximum(w.sum(1), 1e-12)
        else:
            hs = h[nah]
        t = _glatt((rand - innen_m) / max(uebergang_m, 1e-6))
        vorhanden = np.isfinite(alt[k])
        ziel = np.where(vorhanden, hs * (1.0 - t) + np.nan_to_num(alt[k]) * t, np.where(rand <= innen_m, hs, np.nan))
        im_bereich = rand < innen_m + uebergang_m
        neu[k] = np.where(im_bereich, ziel, alt[k])
    return neu.reshape(karte.H.shape)


def assistent(lage, einstellungen, umgebung):
    """Vorschlag des Assistenten ``gelaende`` für ``strecke.assistenten``: (Einträge, Vorschau, Kennwerte, Warnungen)."""
    eintrag = ((umgebung or {}).get("gelaende") or {}).get("hoehenkarte")
    warnungen = []
    if not eintrag:
        warnungen.append("No height map: the ground already follows the track. Import the game terrain or paint "
                         "terrain first.")
        return [], {}, {"punkte": 0}, warnungen
    karte = dekodieren(eintrag)
    st = lage.st
    schritt = max(1, int(round(4.0 / lage.ds)))
    punkte = st.pos[::schritt][:, [0, 2]]
    hoehen = st.pos[::schritt][:, 1]
    halbbreite = np.maximum(st.wl, st.wr)[::schritt]
    neu = anlehnen(karte, punkte, hoehen, halbbreite,
                   innen_m=float(einstellungen.get("innen_m", ANLEHNEN_INNEN_M)),
                   uebergang_m=float(einstellungen.get("uebergang_m", ANLEHNEN_UEBERGANG_M)),
                   ueber_alle=bool(einstellungen.get("stufen_entfernen", True)))
    alt = karte.H
    beide = np.isfinite(neu) & np.isfinite(alt)
    delta = np.where(beide, neu - alt, np.where(np.isfinite(neu) & ~np.isfinite(alt), 0.0, np.nan))
    geaendert = np.isfinite(delta) & ((np.abs(np.nan_to_num(delta)) > 0.25) | (np.isfinite(neu) & ~np.isfinite(alt)))
    X, Z = karte.gitter()
    ii = np.nonzero(geaendert.ravel())[0]
    if len(ii) > 8000:
        ii = ii[np.linspace(0, len(ii) - 1, 8000).astype(int)]
    zellen = {"raster_m": karte.raster,
              "punkte": [[round(float(X.ravel()[i]), 1), round(float(Z.ravel()[i]), 1),
                          round(float(delta.ravel()[i]), 2)] for i in ii]}
    d = np.nan_to_num(delta[geaendert])
    werte = {"punkte": int(geaendert.sum()), "hub_max_m": round(float(d.max(initial=0.0)), 1),
             "senk_max_m": round(float(-d.min(initial=0.0)), 1)}
    if not werte["punkte"]:
        warnungen.append("The terrain already fits the track.")
        return [], {}, werte, warnungen
    quelle_alt = karte.quelle or ""
    ergebnis = Hoehenkarte(neu, karte.x0, karte.z0, karte.raster,
                           (quelle_alt + " + " if quelle_alt else "") + "assistant: fit to track")
    ergebnis.naehe = karte.naehe
    eintraege = [{"key": "gelaende", "aktiv": True, "status": "neu", "werte": werte,
                  "daten": {"hoehenkarte": kodieren(ergebnis, float(eintrag.get("einheit_m", EINHEIT_M)))}}]
    return eintraege, {"zellen": zellen}, werte, warnungen
