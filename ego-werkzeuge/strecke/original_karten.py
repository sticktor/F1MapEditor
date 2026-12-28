"""Bodenkarten, Gummispur und Umgebungsverdeckung des Originals im geänderten Abschnitt nachführen (24.12.2026,
docs/original_1zu1.md).

Die Karten liegen in der Draufsicht über dem Gelände (zweites UV-Paar): Blendkarte (Anteile der Bodenschichten), Makrokarte
(Luftbild) und Grashöhe (Bodenbewuchs). Ändert sich eine Stelle von Asphalt zu Gras oder umgekehrt, bekommt sie Werte aus
ihrer Nachbarschaft: wie mit einem Kopierstempel die von Originaltexeln derselben Bodenart und derselben Randlage. Alle anderen
Texel bleiben bitgleich, auch in den Mip-Stufen – neu kodiert werden nur die berührten Blöcke.

Die TrackInfo-Karte (Spalte = Rundenfortschritt, Zeile = Querlage) trägt die Gummispur; neue Fahrbahn bekommt den Fortschritt des
Stücks, das sie ersetzt, und dort die neue Ideallinie. Der AO-Atlas (Schicht 0 = Gelände) wird im Ausschnitt hell.
"""
from __future__ import annotations

import copy
import io
import os
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from ego import erp, grafik, grafik_textur, grafik_textur_schreiben as gts, licht

#: Bodenarten im Klassenraster
NICHTS, HART, GRAS, KIES = 0, 1, 2, 3
#: Gras näher als das an harten Flächen gilt als Rand (niedriger, erdiger) und bekommt Werte vom Rand
RAND_M = 3.0
#: So weit um den Ausschnitt suchen die Texel nach Vorbildern
UMKREIS_M = 60.0
#: Ersatzwerte ohne Vorbild in der Nähe (RGBA je Bodenart, Mittelwerte der Originale): Grashöhe (R = Höhe der Halme, G = feste
#: Fläche), Blendkarte, Makrokarte
ERSATZ = {HART: ((0, 235, 0, 255), (0, 0, 0, 0), (128, 128, 127, 0)),
          GRAS: ((130, 0, 0, 255), (60, 60, 20, 200), (105, 112, 95, 4)),
          KIES: ((0, 0, 0, 255), (0, 160, 0, 0), (147, 141, 128, 0))}
#: Kacheln, in denen große Bereiche gerechnet werden (Texel)
KACHEL = 640
#: zstd-Stufe für diese großen, schon blockkomprimierten Texturen: Stufe 19 kostet je Karte 8 s und spart 4 %
PACKSTUFE = 9


class KartenFehler(ValueError):
    pass


# ---------------------------------------------------------------------------------------------- Texturen blockweise ändern
class Kartenbild:
    """Alle Mip-Stufen einer blockkomprimierten 2D-Textur (auch die ausgelagerten); ``aendern`` kodiert nur berührte Blöcke neu."""

    def __init__(self, archiv, kennung: str, suchordner: Sequence[str] = (), schicht: int = 0):
        r = archiv.find(kennung)
        if r is not None and r.resource_type == "GfxSRVResource":
            r = archiv.find(grafik.TexturSicht.aus_bytes(r.fragments[0].read()).bild)
        if r is None or r.resource_type != "GfxSurfaceRes":
            raise KartenFehler("Texture not found: %s" % kennung)
        t = grafik.Textur.aus_ressource(r)
        if t.format_info is None or not t.format_info[2]:
            raise KartenFehler("Texture %s has no block format" % kennung)
        extern = []
        if t.extern_mips:
            pfad = grafik_textur.extern_datei_finden(t, list(suchordner))
            if pfad is None:
                raise KartenFehler("Texture file not found in the game folder: %s" % t.extern_pfad)
            extern = grafik_textur.extern_stufen(t, pfad)
        self.archiv, self.res, self.t, self.schicht = archiv, r, t, schicht
        self.dxgi, self.bpb = t.format_info[0], t.format_info[1]
        f = 1 << len(extern)
        self.breite, self.hoehe = t.breite * f, t.hoehe * f
        self.stufen: List[np.ndarray] = []
        self._basis = []                                     # Anfang je Stufe in ``t.daten`` (nur ohne ausgelagerte Stufen)
        pos, w, h = 0, self.breite, self.hoehe
        n = t.mips + len(extern)
        groesse = lambda w, h: max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * self.bpb
        if t.schichten > 1:                                  # Schichten hintereinander, je volle Mip-Kette
            kette = sum(groesse(max(1, w >> k), max(1, h >> k)) for k in range(n))
            pos = kette * schicht
        for k in range(n):
            g = groesse(w, h)
            if k < len(extern):
                roh = extern[k]
            else:
                roh = t.daten[pos:pos + g]
                self._basis.append(pos)
                pos += g
            self.stufen.append(np.frombuffer(roh, np.uint8).reshape(max(1, (h + 3) // 4), max(1, (w + 3) // 4), self.bpb).copy())
            w, h = max(1, w // 2), max(1, h // 2)
        self.extern = len(extern)
        self.geaendert = 0

    def masse(self, k: int) -> Tuple[int, int]:
        return max(1, self.breite >> k), max(1, self.hoehe >> k)

    def _dekodieren(self, bloecke: np.ndarray) -> np.ndarray:
        """Blöcke (zeilen, spalten, bpb) → RGBA (4·zeilen, 4·spalten, 4)."""
        from PIL import Image
        h, w = bloecke.shape[:2]
        dxgi = grafik_textur.DEKODIER_ERSATZ.get(self.dxgi, self.dxgi)
        roh = grafik_textur.dds_bytes(w * 4, h * 4, dxgi, 1, bloecke.tobytes(), 1, False, True, self.bpb)
        bild = Image.open(io.BytesIO(roh))
        if bild.mode == "L":
            a = np.asarray(bild)
            return np.dstack([a, a, a, np.full_like(a, 255)])
        return np.asarray(bild.convert("RGBA")).copy()

    def lesen(self, x0: int, y0: int, x1: int, y1: int, k: int = 0) -> np.ndarray:
        """RGBA des Ausschnitts [x0, x1) × [y0, y1) der Stufe ``k``."""
        bx0, by0, bx1, by1 = x0 // 4, y0 // 4, (x1 + 3) // 4, (y1 + 3) // 4
        a = self._dekodieren(self.stufen[k][by0:by1, bx0:bx1])
        return a[y0 - by0 * 4:y1 - by0 * 4, x0 - bx0 * 4:x1 - bx0 * 4]

    def aendern(self, x0: int, y0: int, maske: np.ndarray, werte: np.ndarray) -> int:
        """Texel ``maske`` (Höhe, Breite) ab (x0, y0) der größten Stufe auf ``werte`` (RGBA) setzen; alle kleineren Stufen folgen
        dort, wo sie betroffen sind. Rückgabe: Zahl der neu kodierten Blöcke."""
        maske = np.asarray(maske, bool)
        if not maske.any():
            return 0
        h, w = maske.shape
        werte = np.asarray(werte, np.float32).reshape(h, w, 4)
        anzahl = 0
        for k in range(len(self.stufen)):
            W, H = self.masse(k)
            # auf gerade Blockgrenzen erweitern, damit die nächste Stufe ganze 2×2-Gruppen findet
            ax0, ay0 = x0 // 8 * 8, y0 // 8 * 8
            ax1, ay1 = min(W, -(-(x0 + maske.shape[1]) // 8) * 8), min(H, -(-(y0 + maske.shape[0]) // 8) * 8)
            voll = self.lesen(ax0, ay0, max(ax1, ax0 + 1), max(ay1, ay0 + 1), k).astype(np.float32)
            m = np.zeros(voll.shape[:2], bool)
            zy, zx = slice(y0 - ay0, y0 - ay0 + maske.shape[0]), slice(x0 - ax0, x0 - ax0 + maske.shape[1])
            teil = m[zy, zx]
            hh, ww = teil.shape
            m[zy, zx] = maske[:hh, :ww]
            voll[zy, zx] = np.where(maske[:hh, :ww, None], werte[:hh, :ww], voll[zy, zx])
            anzahl += self._bloecke_schreiben(k, ax0, ay0, voll, m)
            if k + 1 == len(self.stufen):
                break
            # nächste Stufe: Mittel je 2×2 (an einer Kante der Länge 1 nur in der anderen Richtung)
            fx, fy = 2 if W > 1 else 1, 2 if H > 1 else 1
            hh, ww = voll.shape[0] // fy * fy, voll.shape[1] // fx * fx
            if not hh or not ww:
                break
            werte = voll[:hh, :ww].reshape(hh // fy, fy, ww // fx, fx, 4).mean(axis=(1, 3))
            maske = m[:hh, :ww].reshape(hh // fy, fy, ww // fx, fx).any(axis=(1, 3))
            x0, y0 = ax0 // fx, ay0 // fy
        self.geaendert += anzahl
        return anzahl

    def _bloecke_schreiben(self, k, x0, y0, rgba, maske) -> int:
        h, w = maske.shape
        ph, pw = (-h) % 4, (-w) % 4
        if ph or pw:
            rgba = np.pad(rgba, ((0, ph), (0, pw), (0, 0)), mode="edge")
            maske = np.pad(maske, ((0, ph), (0, pw)))
        zh, zw = rgba.shape[0] // 4, rgba.shape[1] // 4
        by, bx = np.nonzero(maske.reshape(zh, 4, zw, 4).any(axis=(1, 3)))
        if not len(by):
            return 0
        bl = rgba.reshape(zh, 4, zw, 4, 4).transpose(0, 2, 1, 3, 4)[by, bx]          # (n, 4, 4, 4)
        streifen = np.clip(np.round(bl), 0, 255).astype(np.uint8).transpose(1, 0, 2, 3).reshape(4, -1, 4)
        if self.t.format == 63:                              # BC4 (AO): ein Kanal
            roh = _bc4_kodieren(streifen[:, :, 0])
        else:
            roh = gts.bild_kodieren(np.ascontiguousarray(streifen), self.t.format)
        ziel = self.stufen[k]
        yy, xx = by + y0 // 4, bx + x0 // 4
        ok = (yy < ziel.shape[0]) & (xx < ziel.shape[1])
        ziel[yy[ok], xx[ok]] = np.frombuffer(roh, np.uint8).reshape(-1, self.bpb)[ok]
        return int(ok.sum())

    def speichern(self) -> dict:
        """Geänderte Textur ins Archiv: vollständig intern, gleiches Format, gleiche Größe."""
        t = self.t
        if t.schichten > 1:                                  # nur die eine Schicht ändern
            daten = bytearray(t.daten)
            for pos, s in zip(self._basis, self.stufen):
                daten[pos:pos + s.size] = s.tobytes()
            self.res.set_fragment_data(1, bytes(daten), level=PACKSTUFE)
            return {"kennung": self.res.identifier, "bloecke": self.geaendert}
        daten = b"".join(s.tobytes() for s in self.stufen)
        kopf = grafik.TEXTUR_KOPF.pack(t.dimension, t.flags, t.format, self.breite, self.hoehe, 1, len(self.stufen), 1, *t.reserviert)
        neu = []
        for vorlage, roh in zip(self.res.fragments[:2], (kopf, daten)):
            f = copy.copy(vorlage)
            f.set_data(roh, level=PACKSTUFE)
            neu.append(f)
        self.res.fragments = neu
        self.res.update_hash()
        for srv in self.archiv:
            if srv.resource_type != "GfxSRVResource":
                continue
            sicht = grafik.TexturSicht.aus_bytes(srv.fragments[0].read())
            if sicht.bild == self.res.identifier and sicht.mips != len(self.stufen):
                sicht.mips = len(self.stufen)
                srv.set_fragment_data(0, sicht.to_bytes())
        return {"kennung": self.res.identifier, "bloecke": self.geaendert, "bytes": len(daten)}


class Vollbild:
    """Wie ``Kartenbild`` für unkomprimierte RGBA-Texturen (Sektormasken der Minimap): Der Rest bleibt auch so gleich, nur die
    Mip-Stufen werden neu gerechnet."""

    def __init__(self, archiv, kennung: str, suchordner: Sequence[str] = ()):
        r = archiv.find(kennung)
        if r is not None and r.resource_type == "GfxSRVResource":
            r = archiv.find(grafik.TexturSicht.aus_bytes(r.fragments[0].read()).bild)
        if r is None or r.resource_type != "GfxSurfaceRes":
            raise KartenFehler("Texture not found: %s" % kennung)
        t = grafik.Textur.aus_ressource(r)
        if t.format != 15:
            raise KartenFehler("Texture %s has an unsupported format" % kennung)
        extern = []
        if t.extern_mips:
            pfad = grafik_textur.extern_datei_finden(t, list(suchordner))
            if pfad is None:
                raise KartenFehler("Texture file not found in the game folder: %s" % t.extern_pfad)
            extern = grafik_textur.extern_stufen(t, pfad)
        self.archiv, self.kennung = archiv, r.identifier
        self.breite, self.hoehe = t.breite << len(extern), t.hoehe << len(extern)
        roh = extern[0] if extern else t.daten[:self.breite * self.hoehe * 4]
        self.bild = np.frombuffer(roh, np.uint8).reshape(self.hoehe, self.breite, 4).copy()

    def lesen(self, x0, y0, x1, y1) -> np.ndarray:
        return self.bild[y0:y1, x0:x1].copy()

    def aendern(self, x0, y0, maske, werte) -> int:
        teil = self.bild[y0:y0 + maske.shape[0], x0:x0 + maske.shape[1]]
        teil[maske] = np.asarray(werte)[maske]
        return int(maske.sum())

    def speichern(self) -> dict:
        return gts.textur_ersetzen(self.archiv, self.kennung, self.bild)


def kartenbild(archiv, kennung: str, suchordner: Sequence[str] = ()):
    """``Kartenbild`` oder, bei unkomprimierten Texturen, ``Vollbild``."""
    r = archiv.find(kennung)
    if r is not None and r.resource_type == "GfxSRVResource":
        r = archiv.find(grafik.TexturSicht.aus_bytes(r.fragments[0].read()).bild)
    if r is not None and r.resource_type == "GfxSurfaceRes" and grafik.Textur.aus_ressource(r, mit_daten=False).format == 15:
        return Vollbild(archiv, kennung, suchordner)
    return Kartenbild(archiv, kennung, suchordner)


def _bc4_kodieren(grau: np.ndarray) -> bytes:
    """BC4: zwei Endpunkte und acht Stufen je 4×4-Block."""
    b = np.asarray(grau, np.float32).reshape(4, -1, 4).transpose(1, 0, 2).reshape(-1, 16)
    hi, lo = np.clip(np.round(b.max(1)), 0, 255), np.clip(np.round(b.min(1)), 0, 255)      # gleich → nur Index 0 (6 und 7 wären 0/255)
    aus = np.zeros((len(b), 8), np.uint8)
    aus[:, 0], aus[:, 1] = hi, lo
    w = np.array([7, 0, 6, 5, 4, 3, 2, 1], np.float32) / 7.0                         # Index 0 = r0, 1 = r1, 2…7 dazwischen
    pal = lo[:, None] + (hi - lo)[:, None] * w[None]
    idx = np.argmin(np.abs(b[:, :, None] - pal[:, None, :]), axis=2).astype(np.uint64)
    idx[hi == lo] = 0
    bits = np.zeros(len(b), np.uint64)
    for i in range(16):
        bits |= idx[:, i] << np.uint64(3 * i)
    for i in range(6):
        aus[:, 2 + i] = ((bits >> np.uint64(8 * i)) & np.uint64(255)).astype(np.uint8)
    return aus.tobytes()


# ---------------------------------------------------------------------------------------------- Bodenarten je Texel
def bodenart(archiv, t) -> np.ndarray:
    """Je Geländematerial ``HART``, ``GRAS``, ``KIES`` oder ``NICHTS`` (Aufkleber: liegen über anderem Boden)."""
    from .original_gelaende import material_arten
    aus = []
    for kennung, art in zip(t.materialien, material_arten(archiv, t)):
        name = kennung.rsplit("/", 1)[-1].lower()
        aus.append(NICHTS if art == "aufkleber" else GRAS if art == "gras" else KIES if "gravel" in name else HART)
    return np.array(aus)


class Raster:
    """Texel [x0, x1) × [y0, y1) einer Karte mit ``n`` Texeln je Kante; ``karte``: ``original_gelaende.Weltbild``."""

    def __init__(self, karte, n: int, lo, hi):
        self.karte, self.n = karte, n
        self.m = karte.meter / n                             # Meter je Texel
        self.x0, self.y0 = (int(v) for v in np.clip(np.floor(np.asarray(lo, float)), 0, n - 1))
        self.x1, self.y1 = (int(v) for v in np.clip(np.ceil(np.asarray(hi, float)), 1, n))
        self.b, self.h = max(0, self.x1 - self.x0), max(0, self.y1 - self.y0)

    @classmethod
    def um(cls, karte, n: int, xz, rand_m: float) -> "Raster":
        """Kleinster Ausschnitt um Punkte der Spielwelt (Draufsicht) mit Rand."""
        q = karte.uv(xz) * n
        r = rand_m * n / karte.meter
        return cls(karte, n, q.min(0) - r, q.max(0) + r)

    def punkte(self) -> np.ndarray:
        """Texelmitten in der Spielwelt (Draufsicht), zeilenweise."""
        X, Y = np.meshgrid(np.arange(self.x0, self.x1) + 0.5, np.arange(self.y0, self.y1) + 0.5)
        return self.karte.welt(np.c_[X.ravel(), Y.ravel()] / self.n)

    def arten(self, netze, art_je_material) -> np.ndarray:
        """Bodenart der obersten Fläche je Texel (h, b)."""
        from .spiel_weltkarten import hoehenraster
        n = max(self.b, self.h)
        lo, hi = np.array([self.x0, self.y0]) - 1.0, np.array([self.x0, self.y0]) + n + 1.0      # in Texeln
        teile = {}
        for netz in netze:
            k = int(art_je_material[netz.material])
            if k == NICHTS or not len(netz.dreiecke):
                continue
            P = np.asarray(netz.positionen, float)
            P = np.insert(self.karte.uv(P[:, (0, 2)]) * self.n, 1, P[:, 1], axis=1)      # x, z in Texeln, y bleibt in Metern
            q = P[netz.dreiecke][:, :, (0, 2)]
            nah = np.all((q.max(1) >= lo) & (q.min(1) <= hi), axis=1)
            if nah.any():
                teile.setdefault(k, []).append(P[netz.dreiecke[nah]])
        aus, oben = np.zeros((self.h, self.b), np.int8), np.full((self.h, self.b), -np.inf)
        for k, T in sorted(teile.items()):
            T = np.concatenate(T)
            N = np.cross((T[:, 1] - T[:, 0]) * (self.m, 1.0, self.m), (T[:, 2] - T[:, 0]) * (self.m, 1.0, self.m))
            T = T[np.abs(N[:, 1]) > 0.17 * np.linalg.norm(N, axis=1)]        # keine senkrechten Flächen
            T = T[np.argsort(T[:, :, 1].mean(1), kind="stable")]             # das spätere Dreieck gilt: die obere Fläche zuletzt
            h = hoehenraster(T.reshape(-1, 3), np.arange(len(T) * 3).reshape(-1, 3), float(self.x0), float(self.y0), float(n), n)[:self.h, :self.b]
            m = np.nan_to_num(h, nan=-np.inf) > oben
            aus[m], oben[m] = k, h[m]
        return aus


def nahe(maske: np.ndarray, radius: float) -> np.ndarray:
    """Texel, die höchstens ``radius`` Texel von der Maske entfernt sind (Kreis)."""
    h, w = maske.shape
    aus, r = np.zeros((h, w), bool), int(radius)
    summe = np.zeros((h, w + 1), np.int32)
    np.cumsum(maske, axis=1, out=summe[:, 1:])
    for dy in range(-r, r + 1):
        b = int(np.sqrt(max(radius * radius - dy * dy, 0.0)))
        x = np.arange(w)
        zeile = summe[:, np.minimum(x + b + 1, w)] - summe[:, np.maximum(x - b, 0)] > 0
        aus[max(0, dy):min(h, h + dy)] |= zeile[max(0, -dy):min(h, h - dy)]
    return aus


def naechste(quelle: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Je Texel das nächste Texel mit ``quelle`` (Jump Flooding): (Zeile, Spalte); −1 ohne Quelle."""
    h, w = quelle.shape
    y, x = np.mgrid[0:h, 0:w]
    qy, qx = np.where(quelle, y, -1).astype(np.int32), np.where(quelle, x, -1).astype(np.int32)
    d = np.where(quelle, 0.0, np.inf)
    schritt = max(1, 1 << int(np.ceil(np.log2(max(h, w, 2)))) >> 1)
    folge = []
    while schritt >= 1:
        folge.append(schritt)
        schritt //= 2
    for s in folge + [1]:
        for dy in (-s, 0, s):
            for dx in (-s, 0, s):
                if (not dy and not dx) or abs(dy) >= h or abs(dx) >= w:
                    continue
                zy, zx = slice(max(0, dy), min(h, h + dy)), slice(max(0, dx), min(w, w + dx))
                ay, ax = slice(max(0, -dy), min(h, h - dy)), slice(max(0, -dx), min(w, w - dx))
                ny, nx = qy[ay, ax], qx[ay, ax]
                nd = np.where(ny >= 0, (ny - y[zy, zx]) ** 2.0 + (nx - x[zy, zx]) ** 2.0, np.inf)
                besser = nd < d[zy, zx]
                d[zy, zx] = np.where(besser, nd, d[zy, zx])
                qy[zy, zx] = np.where(besser, ny, qy[zy, zx])
                qx[zy, zx] = np.where(besser, nx, qx[zy, zx])
    return qy, qx


#: Verschiebungen (Texel), aus denen der Kopierstempel wählt: zwölf Richtungen, sieben Weiten
SCHIEBUNGEN = [(int(round(r * np.sin(w))), int(round(r * np.cos(w)))) for r in (12, 20, 32, 48, 70, 100, 140)
               for w in np.arange(12) * np.pi / 6]


def vorbilder(gesucht: np.ndarray, vorhanden: np.ndarray, erlaubt: np.ndarray, ziel: np.ndarray):
    """Je Texel aus ``ziel`` ein Originaltexel derselben Art: ``gesucht``/``vorhanden`` Artnummern je Texel, ``erlaubt``: Texel,
    deren Wert als Vorbild taugt. Wie ein Kopierstempel: Zusammenhängende Flächen kommen mit einer gemeinsamen Verschiebung aus der
    Umgebung, damit ihr Muster erhalten bleibt; was keine trifft, nimmt das nächste Texel. Rückgabe (Zeile, Spalte), −1 ohne Vorbild."""
    h, w = gesucht.shape
    ay, ax = np.full((h, w), -1, np.int32), np.full((h, w), -1, np.int32)
    for art in np.unique(gesucht[ziel]):
        q = erlaubt & (vorhanden == art)
        if not q.any():
            continue
        py, px = np.nonzero(ziel & (gesucht == art))
        offen = np.arange(len(py))

        def treffer(i, d):
            y, x = py[i] + d[0], px[i] + d[1]
            gut = (y >= 0) & (x >= 0) & (y < h) & (x < w)
            gut[gut] = q[y[gut], x[gut]]
            return gut
        for _ in range(12):                                  # größte Fläche zuerst
            if not len(offen):
                break
            probe = offen[::max(1, len(offen) // 3000)]
            zahl = [int(treffer(probe, d).sum()) for d in SCHIEBUNGEN]
            k = int(np.argmax([z / (1.0 + np.hypot(*d) / 60.0) for z, d in zip(zahl, SCHIEBUNGEN)]))      # lieber aus der Nähe
            if zahl[k] < max(1, 0.03 * len(probe)):
                break
            gut = treffer(offen, SCHIEBUNGEN[k])
            i = offen[gut]
            ay[py[i], px[i]], ax[py[i], px[i]] = py[i] + SCHIEBUNGEN[k][0], px[i] + SCHIEBUNGEN[k][1]
            offen = offen[~gut]
        if len(offen):
            ny, nx = naechste(q)
            ay[py[offen], px[offen]], ax[py[offen], px[offen]] = ny[py[offen], px[offen]], nx[py[offen], px[offen]]
    return ay, ax


def abstand_m(maske: np.ndarray, m: float) -> np.ndarray:
    """Abstand jedes Texels zum nächsten Texel der Maske in Metern (unendlich, wenn sie leer ist)."""
    if not maske.any():
        return np.full(maske.shape, np.inf)
    ny, nx = naechste(maske)
    y, x = np.mgrid[0:maske.shape[0], 0:maske.shape[1]]
    return np.hypot(ny - y, nx - x) * m


# ---------------------------------------------------------------------------------------------- Bodenkarten
def _suchordner(spielordner: Optional[str]) -> List[str]:
    if not spielordner:
        return []
    return [os.path.join(spielordner, "2025_asset_groups"), os.path.join(spielordner, "2021_asset_groups"), spielordner]


def kartensaetze(archiv) -> List[Tuple[str, str, str]]:
    """Verschiedene (Grashöhe, Blendkarte, Makrokarte) der Grasmaterialien; Kennungen, leer wo nicht vorhanden."""
    from . import spiel_weltkarten as wk
    aus = []
    for _r, m in wk.grasmaterialien(archiv):
        t = m.texturen()
        s = tuple(t.get(k, "") for k in ("me_grassHeightTex", "me_blendMap", "me_macroMap"))
        if any(s) and s not in aus:
            aus.append(s)
    return aus


def bodenkarten(archiv, *, ergebnis: dict, spielordner: Optional[str], log=print) -> dict:
    """Blend-, Makro- und Grashöhenkarte im geänderten Bereich. ``ergebnis``: Rückgabe von ``original_gelaende.einsetzen``."""
    er, karte, art = ergebnis["ersetzer"], ergebnis["weltbild"], ergebnis["bodenart"]
    vierecke = np.concatenate([g.q for g in (er.gebiet, er.alt) if g])
    kaesten = karte.uv(vierecke.reshape(-1, 2)).reshape(-1, 4, 2)
    kaesten = np.c_[kaesten.min(1), kaesten.max(1)]          # je Viereck (u0, v0, u1, v1)
    bericht = {"karten": [], "texel": 0}
    fertig = set()
    kacheln: Dict[int, list] = {}

    def vorbereitet(n: int) -> list:
        """Je Kachel mit Änderungen (Raster, Texel mit neuen Werten, Vorbild, neue Bodenart) für Karten mit ``n`` Texeln."""
        if n in kacheln:
            return kacheln[n]
        rand = UMKREIS_M * n / karte.meter
        aus = []
        i = np.floor(kaesten * n / KACHEL).astype(int)
        felder = sorted({(x, z) for a in i for x in range(a[0], a[2] + 1) for z in range(a[1], a[3] + 1)})
        for x, z in felder:
            lo = np.array([x, z], float) * KACHEL
            R = Raster(karte, n, lo - rand, lo + KACHEL + rand)
            if not R.b or not R.h:
                continue
            xz = R.punkte()
            drin = er.gebiet.enthaelt(xz)
            if er.alt:
                drin |= er.alt.enthaelt(xz)
            drin = drin.reshape(R.h, R.b)
            if not drin.any():
                continue
            alt, neu = R.arten(ergebnis["netze_alt"], art), R.arten(ergebnis["netze_neu"], art)
            fest = lambda a: (a == HART) | (a == KIES)

            def mit_rand(a):                                 # Ränder von Gras und Kies als eigene Arten (andere Mischung)
                aus = np.where((a == GRAS) & nahe(fest(a), RAND_M / R.m), 10 + GRAS, a)
                return np.where((a == KIES) & nahe(a != KIES, RAND_M / R.m), 10 + KIES, aus)
            a0, a1 = mit_rand(alt), mit_rand(neu)
            ziel = nahe(drin, RAND_M / R.m + 1.0) & (a0 != a1) & (a1 != NICHTS)
            ay, ax = vorbilder(a1, a0, ~ziel & (a0 != NICHTS), ziel)
            kern = np.zeros(ziel.shape, bool)                # nur das Innere der Kachel schreiben, der Rand ist Suchraum
            kern[max(0, z * KACHEL - R.y0):(z + 1) * KACHEL - R.y0, max(0, x * KACHEL - R.x0):(x + 1) * KACHEL - R.x0] = True
            ziel &= kern
            if ziel.any():
                aus.append((R, ziel, ay, ax, neu))
        kacheln[n] = aus
        return aus
    for satz in kartensaetze(archiv):
        for nr, kennung in enumerate(satz):
            if not kennung or kennung in fertig:
                continue
            fertig.add(kennung)
            try:
                k = Kartenbild(archiv, kennung, _suchordner(spielordner))
            except (KartenFehler, grafik_textur.TexturFehler, OSError) as e:
                bericht["karten"].append({"kennung": kennung.rsplit("/", 1)[-1], "grund": str(e)})
                continue
            if k.breite != k.hoehe:
                continue
            texel = ersatz = bloecke = 0
            stuecke = []
            for R, ziel, ay, ax, neu in vorbereitet(k.breite):      # erst alle lesen, dann schreiben (Vorbilder bleiben Original)
                wert = k.lesen(R.x0, R.y0, R.x1, R.y1).astype(np.float32)
                hat = ziel & (ay >= 0)
                aus = wert.copy()
                aus[hat] = wert[ay[hat], ax[hat]]
                for a, w in ERSATZ.items():
                    m = ziel & (ay < 0) & (neu == a)
                    aus[m] = w[nr]
                    ersatz += int(m.sum())
                stuecke.append((R, ziel, aus))
                texel += int(ziel.sum())
            for R, ziel, aus in stuecke:
                bloecke += k.aendern(R.x0, R.y0, ziel, aus)
            if bloecke:
                k.speichern()
            bericht["karten"].append({"kennung": kennung.rsplit("/", 1)[-1], "texel": texel, "bloecke": bloecke, "groesse": k.breite,
                                      "ohne_vorbild": ersatz})
            bericht["texel"] = max(bericht["texel"], texel)
    log("Bodenkarten im geänderten Bereich nachgeführt: %s" % (", ".join(
        "%s (%d Texel)" % (x["kennung"], x["texel"]) for x in bericht["karten"] if "texel" in x) or "keine"))
    return bericht


# ---------------------------------------------------------------------------------------------- Umgebungsverdeckung
def ao_aufhellen(archiv, gebiete, karte, uids: Sequence[str] = (), log=print) -> dict:
    """AO-Atlas im Ausschnitt und an der alten Strecke hell (die Verdeckung stammt von Mauern und Tribünen, die weg sind);
    ``uids``: neue Objekte bekommen ein weißes Stück des Atlas."""
    r = archiv.find(licht.AO_KENNUNG)
    if r is None:
        return {"grund": "kein AO-Atlas"}
    bericht = {}
    gebiete = [g for g in gebiete if g]
    if gebiete:
        k = Kartenbild(archiv, licht.AO_KENNUNG, schicht=0)
        R = Raster.um(karte, k.breite, np.concatenate([g.q.reshape(-1, 2) for g in gebiete]), 6.0)
        xz = R.punkte()
        drin = np.zeros(len(xz), bool)
        for g in gebiete:
            drin |= g.enthaelt(xz)
        drin = drin.reshape(R.h, R.b)
        d = abstand_m(drin, R.m)
        alt = k.lesen(R.x0, R.y0, R.x1, R.y1).astype(np.float32)
        w = np.clip(1.0 - d / 4.0, 0.0, 1.0)[..., None]      # weicher Rand von 4 m
        m = (w[..., 0] > 0) & (alt[..., 0] < 250)
        bericht["bloecke"] = k.aendern(R.x0, R.y0, m, alt * (1 - w) + 255.0 * w)
        if bericht["bloecke"]:
            k.speichern()
    if uids:
        bericht["neue_objekte"] = lichtkarte_ergaenzen(archiv, uids)
    log("Umgebungsverdeckung: %d Blöcke aufgehellt, %d neue Objekte eingetragen" % (
        bericht.get("bloecke", 0), bericht.get("neue_objekte", 0)))
    return bericht


def lichtkarte_ergaenzen(archiv, uids: Sequence[str]) -> int:
    """Neue Instanzen auf ein freies, ganz weißes Stück des Atlas; ohne Eintrag gälte die Verdeckung eines fremden Objekts."""
    r, bild = archiv.find(licht.LML_KENNUNG), archiv.find(licht.AO_KENNUNG)
    if r is None or bild is None:
        return 0
    karte = licht.Lichtkarte.aus_bytes(r.fragments[0].read())
    t = grafik.Textur.aus_ressource(bild)
    bekannt = set(karte.nach_uid())
    platz = None
    for schicht in range(1, t.schichten):
        for kante in (32, 16, 8):
            frei = licht.weisse_rechtecke(t, schicht, kante, karte.eintraege, 1)
            if frei:
                platz = (schicht, kante / float(t.breite), *frei[0])
                break
        if platz:
            break
    if platz is None:
        return 0
    n = 0
    for uid in uids:
        b = bytes.fromhex(uid)
        if b not in bekannt:
            karte.eintraege.append(licht.LichtkartenEintrag(b, *platz))
            bekannt.add(b)
            n += 1
    if n:
        r.set_fragment_data(0, karte.to_bytes())
    return n


# ---------------------------------------------------------------------------------------------- Gummispur
def gummispur(archiv, *, stuecke: List[dict], profil, spielordner: Optional[str], log=print) -> dict:
    """Neue Ideallinie in die TrackInfo-Karte, nur in den Spalten der geänderten Stücke. ``stuecke``: aus
    ``original_gelaende.einsetzen`` (``z0``, ``z1`` Fortschritt des ersetzten Stücks auf der Karte, ``linie``: Funktion Anteil im
    Stück → (Querlage 0…1, Fahrbahnbreite m)). Zeile und Helligkeit wie im Original (``spiel_weltkarten.trackinfo_bild``)."""
    kennung = None
    for r in archiv:
        if r.resource_type == "GfxMaterialRes" and r.identifier.endswith("/terrain/materials/" + profil.klassen["asphalt"][0]):
            kennung = grafik.Material.aus_bytes(r.data()).texturen().get("me_trackInfoMap")
            break
    if not kennung or not stuecke:
        return {"grund": "keine TrackInfo-Karte" if stuecke else "Verlauf unverändert"}
    try:
        k = Kartenbild(archiv, kennung, _suchordner(spielordner))
    except (KartenFehler, grafik_textur.TexturFehler, OSError) as e:
        return {"grund": str(e)}
    spalten = 0
    mitte = k.lesen(0, k.hoehe // 4, k.breite, max(k.hoehe // 4 + 1, 3 * k.hoehe // 4), 0).astype(np.float32)
    voll = np.percentile(mitte[..., (0, 3)], 97, axis=(0, 1))    # hellste Spur des Originals (Suzuka 244), nicht 255
    for x in stuecke:
        breite = (x["z1"] - x["z0"]) % 1.0
        a, b = int(np.floor(x["z0"] * k.breite)), int(np.ceil((x["z0"] + breite) * k.breite))
        c = np.arange(a, b)
        t = np.clip(((c + 0.5) / k.breite - x["z0"]) / max(breite, 1e-9), 0.0, 1.0)
        quer, meter = x["linie"](t)
        zeilen = ((np.arange(k.hoehe) + 0.5) / k.hoehe)[:, None]
        abstand = np.abs(zeilen - quer[None, :]) * meter[None, :]
        spur = np.clip((3.0 - abstand) / (3.0 - 1.1), 0, 1)
        # Stückweise an der Naht der Karte (Ende der Runde) teilen
        for von, bis in ((a, min(b, k.breite)), (max(a, k.breite), b)):
            if bis <= von:
                continue
            s0 = von % k.breite
            alt = k.lesen(s0, 0, s0 + bis - von, k.hoehe).astype(np.float32)
            sp = spur[:, von - a:bis - a]
            u = np.minimum(t[von - a:bis - a], 1.0 - t[von - a:bis - a]) * max(x["laenge"], 1.0)
            w = np.clip(u / 15.0, 0.0, 1.0)[None, :]         # an beiden Enden in die Spur des Originals
            neu = alt.copy()
            tief = np.percentile(alt[..., 3], 5)
            neu[..., 0] = alt[..., 0] * (1 - w) + voll[0] * sp * w
            neu[..., 3] = alt[..., 3] * (1 - w) + (tief + max(voll[1] - tief, 0.0) * sp) * w
            k.aendern(s0, 0, np.ones(alt.shape[:2], bool), neu)
            spalten += bis - von
    k.speichern()
    log("Gummispur: neue Ideallinie auf %d von %d Spalten der TrackInfo-Karte" % (spalten, k.breite))
    return {"kennung": kennung.rsplit("/", 1)[-1], "spalten": spalten, "von": k.breite}


# ---------------------------------------------------------------------------------------------- Minimap
def _abstand_linie(xy: np.ndarray, linie: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(Abstand, Querabstand mit Vorzeichen, Nummer des Linienstücks) je Punkt zur Polylinie (n, 2) in Bildpunkten."""
    a, b = linie[:-1], linie[1:]
    d = b - a
    l2 = np.maximum((d ** 2).sum(1), 1e-12)
    ab, quer, nr = np.full(len(xy), np.inf), np.zeros(len(xy)), np.zeros(len(xy), int)
    for k in range(0, len(xy), 4000):
        q = xy[k:k + 4000]
        r = q[:, None] - a[None]
        t = np.clip((r * d[None]).sum(2) / l2, 0.0, 1.0)
        e = np.hypot(r[:, :, 0] - t * d[None, :, 0], r[:, :, 1] - t * d[None, :, 1])
        j = np.argmin(e, axis=1)
        i = np.arange(len(q))
        ab[k:k + 4000] = e[i, j]
        kreuz = (d[j, 0] * r[i, j, 1] - d[j, 1] * r[i, j, 0]) / np.sqrt(l2[j])
        quer[k:k + 4000] = np.sign(kreuz) * e[i, j]
        nr[k:k + 4000] = j
    return ab, quer, nr


def _bilinear(bild: np.ndarray, xy: np.ndarray) -> np.ndarray:
    h, w = bild.shape[:2]
    x, y = np.clip(xy[:, 0] - 0.5, 0, w - 1.001), np.clip(xy[:, 1] - 0.5, 0, h - 1.001)
    i, j = x.astype(int), y.astype(int)
    fx, fy = (x - i)[:, None], (y - j)[:, None]
    return ((bild[j, i] * (1 - fx) + bild[j, i + 1] * fx) * (1 - fy) + (bild[j + 1, i] * (1 - fx) + bild[j + 1, i + 1] * fx) * fy)


def minimap_abschnitt(bild: np.ndarray, alt: np.ndarray, neu: np.ndarray, stuecke: Sequence[dict], schritt_px: float) -> Tuple[np.ndarray, np.ndarray]:
    """Geänderte Stücke im Kartenbild des Spiels ersetzen: (Bild, geänderte Texel). ``alt``/``neu``: geschlossene Mittellinien in
    Bildpunkten (Punkte im gleichen Meterabstand), ``stuecke``: Indexbereiche ``{"alt": (von, bis), "neu": (von, bis)}``. Das
    Strichbild (Rand, Farbe, Durchsicht quer zur Linie) kommt von der unveränderten Strecke davor bzw. dahinter."""
    h, w = bild.shape[:2]
    aus = bild.astype(np.float32).copy()
    geaendert = np.zeros((h, w), bool)
    folge = lambda p, a, b: p[np.arange(a, b + 1 if b >= a else b + 1 + len(p)) % len(p)]                       # noqa: E731
    radius = max(4.0, 13.0 * w / 1024.0)
    quer = np.linspace(-radius, radius, int(radius * 4) + 1)
    n = max(3, int(round(6.0 * radius / max(schritt_px, 1e-6))))
    for x in stuecke:
        a0, a1 = x["alt"]
        b0, b1 = x["neu"]
        rest = folge(alt, a1, a0 - 1 if a0 > 0 else len(alt) - 1)            # unveränderte Runde vom Ende bis zum Anfang des Stücks
        linie0, linie1 = folge(alt, a0, a1), folge(neu, b0, b1)
        profile = []
        for p in (folge(alt, a0 - n, a0 - 2), folge(alt, a1 + 2, a1 + n)):   # davor, dahinter
            m, t = (p[1:] + p[:-1]) / 2.0, p[1:] - p[:-1]
            t = t / np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)
            links = np.c_[-t[:, 1], t[:, 0]]
            q = m[:, None] + quer[None, :, None] * links[:, None]
            profile.append(np.median(_bilinear(aus, q.reshape(-1, 2)).reshape(len(m), len(quer), -1), axis=0))
        grund = np.median([p[[0, -1]] for p in profile], axis=(0, 1))
        beide = np.concatenate([linie0, linie1])
        lo, hi = np.floor(beide.min(0) - radius - 2).astype(int), np.ceil(beide.max(0) + radius + 2).astype(int)
        lo, hi = np.maximum(lo, 0), np.minimum(hi, (w, h))
        gx, gy = np.meshgrid(np.arange(lo[0], hi[0]), np.arange(lo[1], hi[1]))
        xy = np.c_[gx.ravel() + 0.5, gy.ravel() + 0.5]
        dr = _abstand_linie(xy, rest)[0]
        d0 = _abstand_linie(xy, linie0)[0]
        weg = (d0 < radius) & (d0 <= dr)
        d1, q1, nr = _abstand_linie(xy, linie1)
        teil = aus[lo[1]:hi[1], lo[0]:hi[0]].reshape(-1, aus.shape[2])
        teil[weg] = grund
        malen = (d1 < radius) & (d1 <= dr)
        halb = nr < (len(linie1) - 1) / 2.0
        wert = np.stack([np.where(halb, np.interp(q1, quer, profile[0][:, c]), np.interp(q1, quer, profile[1][:, c]))
                         for c in range(aus.shape[2])], axis=1)
        staerker = malen & ((wert[:, 3] >= teil[:, 3]) | (teil[:, 3] < 2.0))
        teil[staerker] = wert[staerker]
        aus[lo[1]:hi[1], lo[0]:hi[0]] = teil.reshape(hi[1] - lo[1], hi[0] - lo[0], -1)
        geaendert[lo[1]:hi[1], lo[0]:hi[0]] |= (weg | staerker).reshape(hi[1] - lo[1], hi[0] - lo[0])
    return np.clip(np.round(aus), 0, 255).astype(np.uint8), geaendert


def minimap_nachfuehren(archiv, minimap: dict, linie_alt, linie_neu, bereiche: List, vergleich, suchordner: Sequence[str] = (),
                        ausgabe: Optional[str] = None) -> int:
    """Alle Kartenbilder aus ``minimap`` (``ui/minimap.json``) an den geänderten Stücken nachführen; Rückgabe Zahl der Bilder.
    ValueError, wenn die Karte gedreht oder vergrößert abgelegt ist (dann zeichnet ``spiel_minimap`` sie neu)."""
    if minimap.get("rotation") or float(minimap.get("zoom_factor") or 1.0) != 1.0:
        raise KartenFehler("The minimap of the base package is rotated")
    alt = linie_alt.an(np.arange(0.0, linie_alt.L, 2.0))[0][:, (0, 2)]
    neu = linie_neu.an(np.arange(0.0, linie_neu.L, 2.0))[0][:, (0, 2)]
    i = lambda s, p: int(round(float(s) / 2.0)) % len(p)                     # noqa: E731
    stuecke = [{"alt": (i(x["alt_von"], alt), i(x["alt_bis"], alt)), "neu": (i(b.stationen[0], neu), i(b.stationen[-1], neu))}
               for x, b in zip(vergleich.verlauf, bereiche)]
    fertig = set()
    for gruppe in ("textures", "textures_om_xm"):
        ecken = minimap[gruppe]["corners"]
        lo, hi = np.array(ecken["bottom_left"], float), np.array(ecken["top_right"], float)
        for art, kennung in minimap[gruppe]["resources"].items():
            if kennung in fertig:
                continue
            fertig.add(kennung)
            k = kartenbild(archiv, kennung, suchordner)
            mass = np.array([k.breite, k.hoehe]) / (hi - lo)
            bild = k.lesen(0, 0, k.breite, k.hoehe)
            b, maske = minimap_abschnitt(bild, (alt - lo) * mass, (neu - lo) * mass, stuecke, 2.0 * float(mass[0]))
            k.aendern(0, 0, maske, b)
            k.speichern()
            if ausgabe:
                from PIL import Image
                for name, x in (("vorher", bild), ("nachher", k.lesen(0, 0, k.breite, k.hoehe))):
                    Image.fromarray(x).save(os.path.join(ausgabe, "%s%s_%s.png" % (art, "_xmode" if gruppe != "textures" else "", name)))
    return len(fertig)
