"""Höhenkarte der Grundfläche im Editor (G1/G3, 8.12.2026): gleiches Format wie der Werkzeugkasten
(``ego-werkzeuge/strecke/hoehenkarte.py``), hier ohne dessen Import, dazu der Geländepinsel.

``umgebung.json`` → ``gelaende.hoehenkarte``: Raster von Sollhöhen in Projektkoordinaten, int16 in ``einheit_m``,
zlib, base64; ``LEER`` = keine Sollhöhe (dort bleibt die erzeugte Grundfläche)."""

from __future__ import annotations

import base64
import math
import zlib

import numpy as np

LEER = -32768
EINHEIT_M = 0.05
RASTER_M = 8.0
ABSTAND_STRECKE_M = 10.0
UEBERGANG_STRECKE_M = 40.0
ABSTAND_RAND_M = 8.0
UEBERGANG_RAND_M = 60.0
HOEHE_MAX_M = 1500.0
#: Pinselarten (G3)
PINSEL_ARTEN = ("heben", "senken", "glaetten", "ebnen", "loeschen")


class Hoehenkarte:
    """Sollhöhen ``H`` (nz × nx, NaN = keine) ab (x0, z0) im Abstand ``raster``."""

    def __init__(self, H, x0, z0, raster=RASTER_M, quelle=""):
        self.H = np.asarray(H, np.float64)
        self.x0, self.z0, self.raster = float(x0), float(z0), float(raster)
        self.quelle = quelle
        self.naehe = (ABSTAND_STRECKE_M, UEBERGANG_STRECKE_M)      # (Abstand, Übergang) der Wirkung an der Strecke

    @property
    def nz(self):
        return self.H.shape[0]

    @property
    def nx(self):
        return self.H.shape[1]

    @classmethod
    def leer(cls, x0, z0, x1, z1, raster=RASTER_M, quelle=""):
        nx = int(math.ceil((x1 - x0) / raster)) + 1
        nz = int(math.ceil((z1 - z0) / raster)) + 1
        return cls(np.full((nz, nx), np.nan), x0, z0, raster, quelle)

    def kopie(self):
        k = Hoehenkarte(self.H.copy(), self.x0, self.z0, self.raster, self.quelle)
        k.naehe = self.naehe
        return k

    def gitter(self):
        return np.meshgrid(self.x0 + np.arange(self.nx) * self.raster, self.z0 + np.arange(self.nz) * self.raster)

    def abtasten(self, x, z):
        """Bilinear; NaN außerhalb oder wenn eine Ecke keine Sollhöhe hat."""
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
        h = ((H[i, j] * (1 - tx) + H[i, j + 1] * tx) * (1 - tz) + (H[i + 1, j] * (1 - tx) + H[i + 1, j + 1] * tx) * tz)
        return np.where(drin, h, np.nan)

    def kennwerte(self):
        ok = np.isfinite(self.H)
        if not ok.any():
            return {"punkte": 0}
        return {"punkte": int(ok.sum()), "min_m": float(np.nanmin(self.H)), "max_m": float(np.nanmax(self.H))}


def kodieren(karte, einheit_m=EINHEIT_M):
    H = karte.H
    endlich = np.isfinite(H)
    q = np.clip(np.round(np.where(endlich, H, 0.0) / einheit_m), LEER + 1, 32767).astype("<i2")
    q[~endlich] = LEER
    d = {"x0": round(karte.x0, 3), "z0": round(karte.z0, 3), "raster_m": karte.raster, "nx": karte.nx,
         "nz": karte.nz, "einheit_m": einheit_m,
         "daten": base64.b64encode(zlib.compress(q.tobytes(), 9)).decode("ascii")}
    if karte.quelle:
        d["quelle"] = karte.quelle
    if tuple(karte.naehe) != (ABSTAND_STRECKE_M, UEBERGANG_STRECKE_M):
        d["abstand_strecke_m"], d["uebergang_strecke_m"] = karte.naehe
    return d


def dekodieren(d):
    if not isinstance(d, dict):
        raise ValueError("gelaende.hoehenkarte: object expected")
    nx, nz = int(d["nx"]), int(d["nz"])
    roh = zlib.decompress(base64.b64decode(d["daten"]))
    if len(roh) != nx * nz * 2:
        raise ValueError("gelaende.hoehenkarte: size does not match the data")
    q = np.frombuffer(roh, "<i2").reshape(nz, nx)
    H = np.where(q == LEER, np.nan, q.astype(np.float64) * float(d.get("einheit_m", EINHEIT_M)))
    karte = Hoehenkarte(H, d["x0"], d["z0"], float(d.get("raster_m", RASTER_M)), str(d.get("quelle") or ""))
    karte.naehe = (min(max(float(d.get("abstand_strecke_m", ABSTAND_STRECKE_M)), 0.0), 200.0),
                   min(max(float(d.get("uebergang_strecke_m", UEBERGANG_STRECKE_M)), 1.0), 500.0))
    return karte


_CACHE = {}


def aus_gelaende(gelaende):
    """Karte aus ``gelaende`` (oder None); dekodiert nur bei geändertem Eintrag (die 3D-Ansicht fragt oft)."""
    eintrag = (gelaende or {}).get("hoehenkarte")
    if not eintrag:
        return None
    schluessel = (eintrag.get("daten"), eintrag.get("x0"), eintrag.get("z0"), eintrag.get("nx"),
                  eintrag.get("abstand_strecke_m"), eintrag.get("uebergang_strecke_m"))
    karte = _CACHE.get(schluessel)
    if karte is None:
        try:
            karte = dekodieren(eintrag)
        except (KeyError, TypeError, ValueError, zlib.error):
            return None
        _CACHE.clear()
        _CACHE[schluessel] = karte
    return karte


def _glatt(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def gewicht(abstand_strecke, abstand_rand=None, naehe=(ABSTAND_STRECKE_M, UEBERGANG_STRECKE_M)):
    """Anteil der Sollhöhe (0 … 1) nach Abstand zur Strecke und zum Lochrand (m), wie im Bau; ``naehe``: ``karte.naehe``."""
    w = _glatt((np.asarray(abstand_strecke, float) - naehe[0]) / naehe[1])
    if abstand_rand is not None:
        w = w * _glatt((np.asarray(abstand_rand, float) - ABSTAND_RAND_M) / UEBERGANG_RAND_M)
    return w


#: Streckenbereich wie im Werkzeugkasten (``umgebung.LOCH``, Portimão-Feld) und halbe Kartenkante (``FELD_HALB_M``)
LOCH = (-920.13, -1008.23, 2048.0)
FELD_HALB_M = 1300.0


def feld_karte(versatz, raster=RASTER_M, quelle="pinsel"):
    """Leere Karte über dem Streckenbereich in Projektkoordinaten (wie ``strecke.hoehenkarte.feld_karte``)."""
    x0, z0, kante = LOCH
    mx, mz = x0 + kante / 2.0 - float(versatz[0]), z0 + kante / 2.0 - float(versatz[2])
    return Hoehenkarte.leer(mx - FELD_HALB_M, mz - FELD_HALB_M, mx + FELD_HALB_M, mz + FELD_HALB_M, raster, quelle)


def _fenster(karte, x, z, radius):
    j0 = max(int(math.floor((x - radius - karte.x0) / karte.raster)), 0)
    j1 = min(int(math.ceil((x + radius - karte.x0) / karte.raster)), karte.nx - 1)
    i0 = max(int(math.floor((z - radius - karte.z0) / karte.raster)), 0)
    i1 = min(int(math.ceil((z + radius - karte.z0) / karte.raster)), karte.nz - 1)
    if j1 < j0 or i1 < i0:
        return None
    X, Z = np.meshgrid(karte.x0 + np.arange(j0, j1 + 1) * karte.raster, karte.z0 + np.arange(i0, i1 + 1) * karte.raster)
    d = np.hypot(X - x, Z - z)
    f = np.where(d < radius, 0.5 * (1.0 + np.cos(np.pi * np.clip(d / radius, 0, 1))), 0.0)
    return (slice(i0, i1 + 1), slice(j0, j1 + 1)), f


def pinsel(karte, art, x, z, radius, staerke, basis=0.0, ziel=None):
    """Ein Pinseltupfer (G3) an (x, z) mit Kosinus-Abfall bis ``radius``: ``heben``/``senken`` um bis zu ``staerke`` m,
    ``glaetten`` zum Mittel der Nachbarn, ``ebnen`` zur Höhe ``ziel``, ``loeschen`` entfernt die Sollhöhe. Punkte ohne
    Sollhöhe starten bei ``basis`` (erzeugte Grundhöhe). Verändert ``karte``; Rückgabe: True, wenn etwas geschah."""
    fe = _fenster(karte, x, z, radius)
    if fe is None:
        return False
    sel, f = fe
    aktiv = f > 0
    if not aktiv.any():
        return False
    H = karte.H[sel]
    if art == "loeschen":
        weg = f > 0.3
        H[weg] = np.nan
    elif art == "glaetten":
        ok = np.isfinite(H)
        P = np.pad(np.where(ok, H, 0.0), 1, mode="edge")
        Q = np.pad(ok.astype(float), 1, mode="edge")
        summe = sum(P[1 + di:P.shape[0] - 1 + di, 1 + dj:P.shape[1] - 1 + dj]
                    for di in (-1, 0, 1) for dj in (-1, 0, 1))
        zahl = sum(Q[1 + di:Q.shape[0] - 1 + di, 1 + dj:Q.shape[1] - 1 + dj]
                   for di in (-1, 0, 1) for dj in (-1, 0, 1))
        mittel = np.where(zahl > 0, summe / np.maximum(zahl, 1), np.nan)
        neu = ok & aktiv & np.isfinite(mittel)
        H[neu] += 0.5 * f[neu] * (mittel[neu] - H[neu])
    else:
        leer = aktiv & ~np.isfinite(H)
        H[leer] = float(basis)
        if art == "heben":
            H[aktiv] += float(staerke) * f[aktiv]
        elif art == "senken":
            H[aktiv] -= float(staerke) * f[aktiv]
        elif art == "ebnen":
            z0 = float(basis if ziel is None else ziel)
            H[aktiv] += 0.5 * f[aktiv] * (z0 - H[aktiv])
        else:
            raise ValueError("Unknown brush: %s" % art)
        np.clip(H, -HOEHE_MAX_M, HOEHE_MAX_M, out=H)
    karte.H[sel] = H
    return True


def strich(karte, art, a, b, radius, staerke, basis=0.0, ziel=None):
    """Tupfer von Punkt ``a`` bis ``b`` (je (x, z)) im Abstand von höchstens einem Drittel des Radius (ohne ``a``)."""
    dx, dz = b[0] - a[0], b[1] - a[1]
    schritte = max(1, int(math.ceil(math.hypot(dx, dz) / max(radius / 3.0, 1.0))))
    getan = False
    for k in range(1, schritte + 1):
        t = k / schritte
        getan |= pinsel(karte, art, a[0] + t * dx, a[1] + t * dz, radius, staerke, basis, ziel)
    return getan
