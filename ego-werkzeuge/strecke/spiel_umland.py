"""Anschlussgelände der Spiel-Grundpakete im Baufeld (25.12.2026, ``docs/traeger_andere.md``).

Der Bau rechnet bei jeder Spielstrecke mit einem freien Feld von rund 2 × 2 km. In Portimão und Silverstone hat das äußere
Gelände dort wirklich ein Loch. In Spielberg, Interlagos, am Hungaroring, in Monza, Shanghai, Singapur, Austin und Zandvoort liegt
es nur um die Originalstrecke herum frei und bedeckt sonst 50–80 % des Felds. Die Grundfläche schmiegt sich ihm deshalb knapp
darunter an (``spiel_geometrie.grundflaeche``). Liegt die neue Strecke tiefer, lief sie bis hierher **unter** dem alten Gelände
hindurch: von unten unsichtbar (Rückseiten zeichnet das Spiel nicht), aber es warf Schatten. Ein halber Kilometer Strecke auf
„Zandvoort reverse“ war fast schwarz.

``ausschneiden`` nimmt die Dreiecke des Anschlussgeländes heraus, die über der neuen Strecke oder deutlich über dem neuen Boden
liegen. Sie werden im Indexpuffer entartet (drei gleiche Indizes): Knoten, Hüllkörper, Puffergrößen und die Namen für die
Sichtbarkeitsliste bleiben, wie sie sind. ``boeschung`` begrenzt vorher die Neigung des neuen Bodens neben der Strecke.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

#: Raster der neuen Oberfläche ohne Bodengitter (m)
RASTER_M = 4.0
#: So weit darf das alte Gelände über dem neuen Boden bleiben (er liegt von selbst 0,5 m darunter)
UEBER_BODEN_M = 1.0
#: Ab diesem Abstand unter dem alten Gelände gilt ein Bodenpunkt als abgesenkt (von selbst liegt er 0,5 m darunter). Nur in Zellen
#: mit einem solchen Punkt wird geschnitten: Dazwischen weicht der Boden an Geländekämmen bis 1,5 m ab, das bleibt stehen.
GESENKT_M = 0.8
#: Über der Strecke darf es nirgends liegen (kleine Reserve, damit nichts flimmert)
UEBER_STRECKE_M = -0.1
#: Neigung der Böschung zwischen Streckenrand und Umland (Höhe je Meter, 0,6 ≈ 31°)
BOESCHUNG = 0.6
#: Endet das alte Gelände mehr als so viel über unserem Boden, führt eine Böschung von seiner Kante hinunter. Ohne sie schwebte der Rand in
#: Shanghai auf 700 m bis 4 m hoch 35 m neben der Strecke, in Austin 41 m daneben (26.12.2026)
KANTE_AB_M = 0.25
#: Längste Teilstücke der Kante, damit der Fuß dem Boden folgt, und so tief steckt er darin (m)
KANTE_TEIL_M, KANTE_TIEFE_M = 4.0, 0.15


def boeschung(H: np.ndarray, bedeckt: np.ndarray, frei: np.ndarray, zelle: float, neigung: float = BOESCHUNG) -> int:
    """Bodenhöhen ``H`` (Gitter, in place) an den Punkten ``frei`` auf höchstens ``neigung`` gegenüber den Streckenpunkten
    ``bedeckt`` begrenzen, nach oben (Einschnitt) wie nach unten (Damm). Rückgabe: Zahl der geänderten Punkte."""
    oben, unten = np.where(bedeckt, H, np.inf), np.where(bedeckt, H, -np.inf)
    if not np.isfinite(oben).any():
        return 0
    schritte = [(dj, di, float(np.hypot(dj, di)) * zelle * neigung) for dj in (-1, 0, 1) for di in (-1, 0, 1) if dj or di]

    def nachbar(A, dj, di, leer):
        B = np.full_like(A, leer)
        n, m = A.shape
        B[max(dj, 0):n + min(dj, 0), max(di, 0):m + min(di, 0)] = A[max(-dj, 0):n + min(-dj, 0), max(-di, 0):m + min(-di, 0)]
        return B
    for _ in range(max(H.shape)):
        o, u = oben, unten
        for dj, di, d in schritte:
            o = np.minimum(o, nachbar(oben, dj, di, np.inf) + d)
            u = np.maximum(u, nachbar(unten, dj, di, -np.inf) - d)
        # weiter draußen als der größte Höhenunterschied wirkt die Grenze nicht mehr
        fertig = np.array_equal(o, oben) and np.array_equal(u, unten) or not ((frei & (o < H) & (oben > o)) | (frei & (u > H) & (unten < u))).any()
        oben, unten = o, u
        if fertig:
            break
    neu = np.clip(H, unten, oben)
    anders = frei & (np.abs(neu - H) > 1e-6)
    H[anders] = neu[anders]
    return int(anders.sum())


def trichter(hoehe: np.ndarray, bedeckt: np.ndarray, schritt: float, weite_m: float = 80.0, neigung: float = BOESCHUNG) -> np.ndarray:
    """Oberste erlaubte Bodenhöhe bis ``weite_m`` neben der Strecke: Streckenhöhe plus ``neigung`` je Meter Abstand (sonst inf)."""
    oben = np.where(bedeckt, hoehe, np.inf)
    n, m = oben.shape
    for _ in range(int(np.ceil(weite_m / schritt))):
        neu = oben.copy()
        for dj in (-1, 0, 1):
            for di in (-1, 0, 1):
                if dj or di:
                    z, s = slice(max(dj, 0), n + min(dj, 0)), slice(max(di, 0), m + min(di, 0))
                    q, r = slice(max(-dj, 0), n + min(-dj, 0)), slice(max(-di, 0), m + min(-di, 0))
                    neu[z, s] = np.minimum(neu[z, s], oben[q, r] + float(np.hypot(dj, di)) * schritt * neigung)
        oben = neu
    return oben


@dataclass
class Oberflaeche:
    """Neue Oberfläche im Baufeld: Höhe je Rasterpunkt (−inf = nichts) und wo die Strecke liegt."""
    x0: float
    z0: float
    schritt: float
    hoehe: np.ndarray                  # [j (z), i (x)]
    strecke: np.ndarray
    #: jeder wievielte Rasterpunkt ist ein Gitterpunkt des neuen Bodens (nur dort ist seine Höhe genau)
    teiler: int = 1

    @classmethod
    def bauen(cls, loch: dict, strecke_dreiecke: np.ndarray, boden_dreiecke: Optional[np.ndarray], zellen: Optional[int] = None):
        """Aus den Dreiecken der Strecke und des neuen Bodens (je (N, 3, 3), Weltkoordinaten) über dem Feld ``loch``. ``zellen``:
        Zellen des Bodengitters je Kante (``grundflaeche`` → ``anzahl``), ohne Angabe ein Raster von ``RASTER_M``."""
        from .spiel_geometrie import _abdeckung
        n = 2 * int(zellen) if zellen else int(round(loch["kante"] / RASTER_M))
        s = loch["kante"] / n
        hs = _abdeckung(np.asarray(strecke_dreiecke, float), loch["x0"], loch["z0"], s, n)
        h = hs
        if boden_dreiecke is not None and len(boden_dreiecke):
            hb = _abdeckung(np.asarray(boden_dreiecke, float), loch["x0"], loch["z0"], s, n)
            h = np.where(np.isfinite(hs), hs, hb)
        return cls(float(loch["x0"]), float(loch["z0"]), s, h, np.isfinite(hs), 2 if zellen else 1)

    def gesenkt(self, T: np.ndarray) -> np.ndarray:
        """Bodenzellen, in denen mindestens eine Ecke unter dem alten Gelände ``T`` abgesenkt ist oder auf der Strecke liegt."""
        from .spiel_geometrie import _abdeckung
        alt = _abdeckung(T, self.x0, self.z0, self.schritt, self.hoehe.shape[0] - 1)[::self.teiler, ::self.teiler]
        with np.errstate(invalid="ignore"):
            e = np.isfinite(alt) & (alt - self.hoehe[::self.teiler, ::self.teiler] > GESENKT_M) | self.strecke[::self.teiler, ::self.teiler]
        return e[:-1, :-1] | e[1:, :-1] | e[:-1, 1:] | e[1:, 1:]

    def bei(self, x: np.ndarray, z: np.ndarray):
        """(Höhe, auf der Strecke?) an Punkten; außerhalb und in Lücken −inf. Bilinear, neben Lücken der nächste Punkt."""
        n = self.hoehe.shape[0] - 1
        fx, fz = (x - self.x0) / self.schritt, (z - self.z0) / self.schritt
        drin = (fx >= 0) & (fz >= 0) & (fx <= n) & (fz <= n)
        i, j = np.clip(np.floor(fx).astype(np.int64), 0, n - 1), np.clip(np.floor(fz).astype(np.int64), 0, n - 1)
        u, w = np.clip(fx - i, 0, 1), np.clip(fz - j, 0, 1)
        E = np.stack([self.hoehe[j, i], self.hoehe[j, i + 1], self.hoehe[j + 1, i], self.hoehe[j + 1, i + 1]])
        G = np.stack([(1 - u) * (1 - w), u * (1 - w), (1 - u) * w, u * w])
        S = np.stack([self.strecke[j, i], self.strecke[j, i + 1], self.strecke[j + 1, i], self.strecke[j + 1, i + 1]])
        ganz = np.isfinite(E).all(0)
        glatt = (np.where(np.isfinite(E), E, 0.0) * G).sum(0)
        k = G.argmax(0)
        naechst = np.take_along_axis(E, k[None], 0)[0]
        return np.where(drin, np.where(ganz, glatt, naechst), -np.inf), drin & ((S * G).sum(0) > 0.5)


def darueber(T: np.ndarray, neu: Oberflaeche, ueber_boden: float = UEBER_BODEN_M, ueber_strecke: float = UEBER_STRECKE_M) -> np.ndarray:
    """Maske der Dreiecke ``T`` (N, 3, 3), die über der neuen Strecke oder, wo der Boden abgesenkt ist, mehr als ``ueber_boden``
    über ihm liegen. Geprüft werden Ecken, Kantenmitten, Schwerpunkt und alle Rasterpunkte im Dreieck."""
    T = np.asarray(T, float)
    weg = np.zeros(len(T), bool)
    if not len(T):
        return weg
    zellen, weite = neu.gesenkt(T), neu.schritt * neu.teiler

    def pruefen(sel, P):
        h, auf = neu.bei(P[:, 0], P[:, 2])
        i = np.clip(np.floor((P[:, 0] - neu.x0) / weite), 0, zellen.shape[1] - 1).astype(np.int64)
        j = np.clip(np.floor((P[:, 2] - neu.z0) / weite), 0, zellen.shape[0] - 1).astype(np.int64)
        with np.errstate(invalid="ignore"):
            d = P[:, 1] - h
            weg[sel[np.isfinite(h) & np.where(auf, d > ueber_strecke, zellen[j, i] & (d > ueber_boden))]] = True
    alle = np.arange(len(T))
    for g in ((1, 0, 0), (0, 1, 0), (0, 0, 1), (.5, .5, 0), (0, .5, .5), (.5, 0, .5), (1 / 3, 1 / 3, 1 / 3)):
        pruefen(alle, np.einsum("k,nkc->nc", np.array(g, float), T))
    # Rasterpunkte in größeren Dreiecken; kleine gemeinsam, die wenigen großen einzeln
    n, s = neu.hoehe.shape[0] - 1, neu.schritt
    lo, hi = T.min(1), T.max(1)
    i0 = np.clip(np.ceil((lo[:, 0] - neu.x0) / s), 0, n).astype(np.int64)
    i1 = np.clip(np.floor((hi[:, 0] - neu.x0) / s), -1, n).astype(np.int64)
    j0 = np.clip(np.ceil((lo[:, 2] - neu.z0) / s), 0, n).astype(np.int64)
    j1 = np.clip(np.floor((hi[:, 2] - neu.z0) / s), -1, n).astype(np.int64)
    a, b, c = T[:, 0], T[:, 1], T[:, 2]
    det = (b[:, 0] - a[:, 0]) * (c[:, 2] - a[:, 2]) - (c[:, 0] - a[:, 0]) * (b[:, 2] - a[:, 2])
    ni, nj = np.maximum(i1 - i0 + 1, 0), np.maximum(j1 - j0 + 1, 0)
    offen = ~weg & (np.abs(det) > 1e-9) & (ni * nj > 0)

    def innen(m, ii, jj):
        x, z = neu.x0 + ii * s, neu.z0 + jj * s
        l1 = ((x - a[m, 0]) * (c[m, 2] - a[m, 2]) - (c[m, 0] - a[m, 0]) * (z - a[m, 2])) / det[m]
        l2 = ((b[m, 0] - a[m, 0]) * (z - a[m, 2]) - (x - a[m, 0]) * (b[m, 2] - a[m, 2])) / det[m]
        drin = (l1 >= -1e-7) & (l2 >= -1e-7) & (l1 + l2 <= 1 + 1e-7)
        y = a[m, 1] + l1 * (b[m, 1] - a[m, 1]) + l2 * (c[m, 1] - a[m, 1])
        pruefen(m[drin], np.c_[x, y, z][drin])
    klein = np.flatnonzero(offen & (np.maximum(ni, nj) <= 6))
    for di in range(6):
        for dj in range(6):
            m = klein[(di < ni[klein]) & (dj < nj[klein])]
            if len(m):
                innen(m, i0[m] + di, j0[m] + dj)
    for k in np.flatnonzero(offen & (np.maximum(ni, nj) > 6)):
        jj, ii = np.meshgrid(np.arange(j0[k], j1[k] + 1), np.arange(i0[k], i1[k] + 1), indexing="ij")
        innen(np.full(ii.size, k), ii.ravel(), jj.ravel())
    return weg


def ausschneiden(archiv, kennung: str, neu: Oberflaeche) -> dict:
    """Dreiecke des Geländes ``kennung`` herausnehmen, die über der neuen Oberfläche liegen (siehe Modulkopf).

    Rückgabe {kennung, dreiecke, entfernt, flaeche_m2}; ohne Treffer bleibt die Ressource bitgleich."""
    from ego import grafik as g
    erg = {"kennung": kennung.rsplit("/", 1)[-1].split("?")[0], "dreiecke": 0, "entfernt": 0, "flaeche_m2": 0.0}
    res = archiv.find(kennung) if kennung else None
    if res is None:
        return erg
    t = g.Terrain.aus_bytes(res.data())
    ib_res = archiv.find(t.ib_kennung)
    ib = g.GfxPuffer.aus_ressource(ib_res).indizes().copy()
    punkte, ecken, stellen = {}, [], []
    for z in t.zeichnungen:
        vbs = [v for v in t.material_puffer[z.material] if v >= 0]
        if not vbs or z.index_anzahl < 3:
            continue
        if vbs[0] not in punkte:
            p = g.GfxPuffer.aus_ressource(archiv.find(t.vb_kennungen[vbs[0]]))
            punkte[vbs[0]] = np.frombuffer(p.daten, "<f4").reshape(-1, p.stride // 4)[:, :3]
        teil = ib[z.start_index:z.start_index + z.index_anzahl // 3 * 3].reshape(-1, 3)
        ecken.append(punkte[vbs[0]][teil.astype(np.int64) + z.basis_vertex].astype(float))
        stellen.append(z.start_index + 3 * np.arange(len(teil)))
    if not ecken:
        return erg
    T, wo = np.concatenate(ecken), np.concatenate(stellen)
    erg["dreiecke"] = len(T)
    kante = neu.schritt * (neu.hoehe.shape[0] - 1)
    nah = np.flatnonzero((T[:, :, 0].max(1) >= neu.x0) & (T[:, :, 0].min(1) <= neu.x0 + kante)
                         & (T[:, :, 2].max(1) >= neu.z0) & (T[:, :, 2].min(1) <= neu.z0 + kante))
    weg = nah[darueber(T[nah], neu)]
    if len(weg):
        q = T[weg]
        erg["entfernt"] = int(len(weg))
        erg["flaeche_m2"] = round(float(0.5 * np.abs((q[:, 1, 0] - q[:, 0, 0]) * (q[:, 2, 2] - q[:, 0, 2])
                                                     - (q[:, 2, 0] - q[:, 0, 0]) * (q[:, 1, 2] - q[:, 0, 2])).sum()))
        for k in (1, 2):
            ib[wo[weg] + k] = ib[wo[weg]]                                           # entartet: drei gleiche Indizes
        ib_res.set_fragment_data(1, ib.astype(ib.dtype.newbyteorder("<")).tobytes())
    return erg


def randkanten(T: np.ndarray):
    """Kanten der Dreiecke ``T`` (N, 3, 3), die nur zu einem Dreieck gehören: (Anfang, Ende, Außenrichtung am Anfang, am Ende) mit
    waagerechten Einheitsvektoren, an gemeinsamen Ecken gemittelt. Deckungsgleiche Ecken (2 cm) gelten als eine."""
    leer = np.zeros((0, 3))
    if not len(T):
        return leer, leer, leer[:, :2], leer[:, :2]
    _u, nr = np.unique(np.round(T.reshape(-1, 3) * 50.0).astype(np.int64), axis=0, return_inverse=True)
    nr = nr.reshape(-1, 3)
    a, b, c = (np.concatenate([T[:, (i + d) % 3] for i in range(3)]) for d in range(3))
    na, nb = (np.concatenate([nr[:, (i + d) % 3] for i in range(3)]) for d in range(2))
    _k, erste, zahl = np.unique(np.sort(np.c_[na, nb], axis=1), axis=0, return_index=True, return_counts=True)
    r = erste[zahl == 1]
    a, b, c, na, nb = a[r], b[r], c[r], na[r], nb[r]
    d = (b - a)[:, (0, 2)]
    lang = np.hypot(*d.T)
    ok = (lang > 1e-3) & (na != nb)
    a, b, c, na, nb, d, lang = a[ok], b[ok], c[ok], na[ok], nb[ok], d[ok], lang[ok]
    n = np.c_[d[:, 1], -d[:, 0]] / lang[:, None]
    n *= np.where((n * (c - a)[:, (0, 2)]).sum(1) > 0, -1.0, 1.0)[:, None]                  # weg vom Dreieck
    summe = np.zeros((nr.max() + 1, 2))
    np.add.at(summe, na, n)
    np.add.at(summe, nb, n)
    laenge = np.hypot(*summe.T)
    mittel = lambda i: np.where(laenge[i, None] > 0.2, summe[i] / np.maximum(laenge[i, None], 1e-9), n)      # noqa: E731
    return a, b, mittel(na), mittel(nb)


def kanten_boeschen(T: np.ndarray, neu: Oberflaeche):
    """Böschungen von den freien Kanten des alten Geländes ``T`` hinunter auf den neuen Boden: (Punkte, Dreiecke), beidseitig sichtbar.

    Der Fuß liegt mit ``BOESCHUNG`` nach außen versetzt; stünde er auf der Strecke oder im Leeren, geht es senkrecht hinunter."""
    a, b, na, nb = randkanten(np.asarray(T, float))
    if not len(a):
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64)
    teile = np.maximum(1, np.ceil(np.hypot(*(b - a)[:, (0, 2)].T) / KANTE_TEIL_M)).astype(np.int64)
    k = np.repeat(np.arange(len(a)), teile)
    j = np.arange(len(k)) - np.repeat(np.cumsum(teile) - teile, teile)

    def ort(u):
        n = na[k] + (nb - na)[k] * u[:, None]
        return a[k] + (b - a)[k] * u[:, None], n / np.maximum(np.hypot(*n.T), 1e-9)[:, None]
    oben, fuss, hoch = [], [], []
    for u in (j / teile[k], (j + 1) / teile[k]):
        p, n = ort(u)
        h, _auf = neu.bei(p[:, 0], p[:, 2])
        with np.errstate(invalid="ignore"):
            d = p[:, 1] - h
        weit = np.where(np.isfinite(d), np.maximum(d, 0.0), 0.0) / BOESCHUNG
        f = p[:, (0, 2)] + n * weit[:, None]
        hf, auf = neu.bei(f[:, 0], f[:, 1])
        schlecht = auf | ~np.isfinite(hf) | (hf > p[:, 1])
        f = np.where(schlecht[:, None], p[:, (0, 2)], f)
        hoch.append(d)
        oben.append(p)
        fuss.append(np.c_[f[:, 0], np.minimum(np.where(schlecht, h, hf), p[:, 1]) - KANTE_TIEFE_M, f[:, 1]])
    with np.errstate(invalid="ignore"):
        nimm = np.isfinite(hoch[0]) & np.isfinite(hoch[1]) & (np.maximum(*hoch) > KANTE_AB_M)
    m = int(nimm.sum())
    P = np.concatenate([oben[0][nimm], oben[1][nimm], fuss[1][nimm], fuss[0][nimm]])
    i = np.arange(m)
    D = np.concatenate([np.c_[i, i + m, i + 2 * m], np.c_[i, i + 2 * m, i + 3 * m]])
    return np.concatenate([P, P]), np.concatenate([D, D[:, ::-1] + 4 * m])      # eigene Ecken je Seite: jede Seite hat ihre Normalen


def dreiecke_im_feld(archiv, kennung: str, neu: Oberflaeche) -> np.ndarray:
    """Dreiecke (N, 3, 3) des Geländes ``kennung`` über dem Feld, ohne die von ``ausschneiden`` entarteten."""
    from ego import grafik_terrain as gt
    if not kennung or archiv.find(kennung) is None:
        return np.zeros((0, 3, 3))
    T = np.concatenate([np.asarray(n.positionen, float)[n.dreiecke] for n in gt.terrain_lesen(archiv, kennung)])
    kante = neu.schritt * (neu.hoehe.shape[0] - 1)
    nah = ((T[:, :, 0].max(1) >= neu.x0) & (T[:, :, 0].min(1) <= neu.x0 + kante) & (T[:, :, 2].max(1) >= neu.z0) & (T[:, :, 2].min(1) <= neu.z0 + kante))
    T = T[nah]
    q = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    return T[np.linalg.norm(q, axis=1) > 1e-6]
