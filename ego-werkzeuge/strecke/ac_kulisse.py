"""Kulisse einer Assetto-Corsa-Strecke übernehmen (Issue #12, Stufe 3, 23.12.2026): Gebäude, Tribünen, Schilder und Bäume.

Eingang ist die schon importierte Strecke (``ac_import.AcStrecke`` und ihre Definition). Ergebnis sind

- **Kacheln**: alle übernommenen Netze, räumlich in Modelle bis ``KACHEL_DREIECKE`` Dreiecke geteilt, als eigene Modelle
  (``<ziel>/modelle/*.glb`` + ``modelle.json``, ``strecke/eigene_modelle.py``) und je ein Objekt mit ``boden: absolut``;
- **Bäume**: Standorte aus Baumkarten und -modellen, gesetzt als Bäume des Umgebungskatalogs (LOD, Wind, Schatten des Spiels).

Ausgelassen werden

- Fahrbahn, Gelände, Himmel und Fernkulisse: das erzeugen Generator, Höhenkarte und Grundpaket,
- Randsteine, Leitplanken, Reifenstapel und Zäune an unserer Barriere: der Generator setzt eigene,
- alles, was auf Fahrbahn, Auslauf oder Boxengasse läge (unter ``LICHTE_HOEHE_M``), und der Platz der Boxengebäude,
- flache Aufkleber am Boden (Linien, Schatten) und Modelle, die Assetto Corsa nur aus der Nähe zeichnet.

Nur zum eigenen Gebrauch: Modelle und Texturen gehören ihren Erstellern. Der Editor weist beim Import darauf hin.
"""

from __future__ import annotations

import io
import math
import os
import re
import struct
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np

from ego import kn5, modell_import as M
from . import ac_dateien as D, ac_flaechen as F, hoehenkarte as hk
from .importe import import_transform

#: Lichte Höhe über der Fahrbahn: darüber dürfen Brücken, Tore und Leitungen stehen bleiben (m)
LICHTE_HOEHE_M = 4.5
#: Freihalten neben Fahrbahn und Auslauf, um Boxengasse und -gebäude, an unserer Barriere (m)
RAND_FREI_M, BOX_FREI_M, BARRIERE_FREI_M = 1.5, 22.0, 2.5
#: Kacheln: Dreiecke und Kantenlänge je Modell, Dreiecke insgesamt
KACHEL_DREIECKE, KACHEL_M, DREIECKE_GESAMT = 45000, 250.0, 1_200_000
#: Texturkoordinaten werden in ganzen Schritten dieser Größe an 0 herangerückt
UV_SCHRITT = 16.0
#: Texturen: größte Kante; ab so vielen Texturen halbiert
TEXTUR_MAX, TEXTUREN_VIELE = 1024, 120
#: Modelle, die nur aus der Nähe sichtbar sind (LOD-Ende darunter), entfallen; Fernmodelle ab hier sind Dopplungen (m)
NAH_M = 150.0
#: Bäume: höchstens so viele (die streckennächsten), Mindesthöhe, ab dieser Höhe Baum statt Busch (m)
BAEUME_MAX, BAUM_MIN_M, BAUM_AB_M = 2200, 0.6, 3.0
GRUPPE, GRUPPE_BAEUME = "Assetto Corsa", "Assetto Corsa: trees"

_FERN = re.compile(r"SKY|CLOUD|HORIZON|MOUNTAIN|PANORAMA|BACKDROP|VISTA|CIELO|SHADOW|OMBRA|FLARE|GODRAY")
_BAUM = re.compile(r"TREE|BUSH|SHRUB|HEDGE|PINE(?![A-Z])|SPRUCE|OAK(?![A-Z])|PALM|PLANT(?![A-Z])|FOLIAGE|LEAF|LEAVES|TRUNK|"
                   r"BARK(?![A-Z])|EUCA|BIRCH|POPLAR|CYPRES|CONIF|BAMBOO|VEGET|FOREST|ALBER[IO]|BAUM|BUSCH|ARBRE|CESPUGL|SIEPE")
_KEIN_BAUM = re.compile(r"FENCE|CHAIN|WIRE|TEXT|SIGN|CROWD|PEOPLE|SPECT|PERSON|FLAG|BANNER|NET(?![A-Z])|LOGO")
_NADEL = re.compile(r"PINE(?![A-Z])|SPRUCE|CYPRES|CONIF|FIR(?![A-Z])|NADEL|PINO")
#: Was der Generator an der Strecke selbst setzt; dort entfällt das Original
_BARRIERE = re.compile(r"TYRE|TIRE|ARMCO|GUARD|RAIL|BARRIER|TECPRO|JERSEY|KERB|CURB|CORDOL|FENCE|CHAINLINK|NETTING|"
                       r"(?<![A-Z])RETE(?![A-Z])|WALL|MURO|CONE(?![A-Z])|MARKER|BRAKE_?BOARD|DISTANCE")


def _text(*teile) -> str:
    return "|".join(str(t).upper() for t in teile)


# =============================================================================== Netze zerlegen
def komponenten(tri: np.ndarray, p: np.ndarray) -> np.ndarray:
    """Nummer des zusammenhängenden Stücks je Dreieck; Vertices an derselben Stelle (1 mm) zählen als verbunden."""
    if not len(tri):
        return np.zeros(0, np.int64)
    q = np.round(p * 1000.0).astype(np.int64)
    ordnung = np.lexsort(q.T)
    neu = np.r_[True, (q[ordnung[1:]] != q[ordnung[:-1]]).any(axis=1)]
    knoten = np.empty(len(p), np.int64)
    knoten[ordnung] = np.cumsum(neu) - 1
    t = knoten[tri]
    marke = np.arange(int(neu.sum()))
    a, b = np.r_[t[:, 0], t[:, 1]], np.r_[t[:, 1], t[:, 2]]
    while True:                                              # kleinste Nummer entlang der Kanten, mit Zeigersprüngen
        m = np.minimum(marke[a], marke[b])
        n = marke.copy()
        np.minimum.at(n, a, m)
        np.minimum.at(n, b, m)
        np.minimum.at(n, marke[a], m)
        np.minimum.at(n, marke[b], m)
        n = n[n]
        if np.array_equal(n, marke):
            break
        marke = n
    return np.unique(marke[t[:, 0]], return_inverse=True)[1]


def _je_stueck(nr: np.ndarray, P: np.ndarray):
    """Hüllen (unten, oben), Dreieckszahl und Anteil waagerechter Fläche je Stück."""
    n = int(nr.max()) + 1
    unten, oben = np.full((n, 3), np.inf), np.full((n, 3), -np.inf)
    np.minimum.at(unten, nr, P.min(1))
    np.maximum.at(oben, nr, P.max(1))
    f = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    a = np.linalg.norm(f, axis=1)
    flaeche, liegt = np.bincount(nr, a, n), np.bincount(nr, np.abs(f[:, 1]), n)
    return unten, oben, np.bincount(nr, minlength=n), liegt / np.maximum(flaeche, 1e-12)


# =============================================================================== Freihalteflächen
class Freihalten:
    """Höhenraster (1 m) der Flächen, die frei bleiben müssen: Fahrbahn und Auslauf, Boxenbereich, unsere Barriere."""

    def __init__(self, netz: dict, rand_m: float = 40.0):
        from .definition import OBERFLAECHEN
        V, T, o = (np.asarray(netz[k]) for k in ("vertices", "dreiecke", "oberflaeche"))
        namen = list(OBERFLAECHEN)
        lo, hi = V[:, (0, 2)].min(0) - rand_m, V[:, (0, 2)].max(0) + rand_m
        klasse = lambda *k: np.isin(o, [namen.index(n) for n in k if n in namen])       # noqa: E731
        def karte(wahl, weite):
            c = hk.Hoehenkarte.leer(lo[0], lo[1], hi[0], hi[1], 1.0)
            if wahl.any():
                hk.dreiecke_rastern(c, V, T[wahl])
                _ausdehnen(c.H, weite)
            return c
        self.fahrbahn = karte(~klasse("gras", "mauer", "gebaeude"), RAND_FREI_M)
        self.box = karte(klasse("boxengasse"), BOX_FREI_M)
        # Mauern stehen senkrecht: ihre Vertices als Punkte eintragen
        self.barriere = hk.Hoehenkarte.leer(lo[0], lo[1], hi[0], hi[1], 1.0)
        mv = V[np.unique(T[klasse("mauer")])] if klasse("mauer").any() else np.zeros((0, 3))
        if len(mv):
            i = np.round((mv[:, 2] - self.barriere.z0)).astype(int)
            j = np.round((mv[:, 0] - self.barriere.x0)).astype(int)
            H = np.full(self.barriere.H.shape, -np.inf)
            np.maximum.at(H, (i, j), mv[:, 1])
            self.barriere.H = np.where(np.isfinite(H), H, np.nan)
            _ausdehnen(self.barriere.H, BARRIERE_FREI_M + 1.0)       # +1: Vertices der Mauer liegen bis 2 m auseinander

    @staticmethod
    def _an(karte, x, z):
        j = np.round(x - karte.x0).astype(np.int64)
        i = np.round(z - karte.z0).astype(np.int64)
        ok = (i >= 0) & (j >= 0) & (i < karte.nz) & (j < karte.nx)
        h = np.full(np.shape(x), np.nan)
        h[ok] = karte.H[i[ok], j[ok]]
        return h

    def gesperrt(self, p: np.ndarray, barriere: bool = False) -> np.ndarray:
        """Welche Punkte (…, 3) liegen im Weg? ``barriere``: auch an unserer Barriere (für Leitplanken, Zäune …)."""
        x, y, z = p[..., 0], p[..., 1], p[..., 2]
        with np.errstate(invalid="ignore"):
            h = self._an(self.fahrbahn, x, z)
            weg = (y < h + LICHTE_HOEHE_M) & (y > h - 8.0)
            h = self._an(self.box, x, z)
            weg |= (y < h + 14.0) & (y > h - 8.0)
            if barriere:
                h = self._an(self.barriere, x, z)
                weg |= (y < h + 5.0) & (y > h - 8.0)
        return weg


def _ausdehnen(H: np.ndarray, weite_m: float) -> None:
    """Gesetzte Zellen (1 m) um ``weite_m`` nach außen fortsetzen (größte Nachbarhöhe), abwechselnd Raute und Quadrat."""
    for k in range(int(round(weite_m))):
        A = np.pad(np.where(np.isfinite(H), H, -np.inf), 1, constant_values=-np.inf)
        n = np.maximum.reduce([A[:-2, 1:-1], A[2:, 1:-1], A[1:-1, :-2], A[1:-1, 2:]])
        if k % 2:
            n = np.maximum.reduce([n, A[:-2, :-2], A[2:, 2:], A[:-2, 2:], A[2:, :-2]])
        neu = ~np.isfinite(H) & np.isfinite(n)
        H[neu] = n[neu]


def _im_weg(P: np.ndarray, frei: Freihalten, barriere: bool) -> np.ndarray:
    """Welche Dreiecke (n, 3, 3) haben einen Punkt im Weg? Große Dreiecke werden dichter abgetastet."""
    aus = np.zeros(len(P), bool)
    groesse = np.linalg.norm(P[:, :, (0, 2)].max(1) - P[:, :, (0, 2)].min(1), axis=1)
    stufe = np.clip(np.ceil(np.log2(np.maximum(groesse, 1.0))), 1, 7).astype(int)      # 2 … 128 Schritte je Kante
    for s in np.unique(stufe):
        n = 2 ** int(s)
        g = np.array([(i, j, n - i - j) for i in range(n + 1) for j in range(n + 1 - i)], float) / n
        w = np.flatnonzero(stufe == s)
        block = max(1, 2_000_000 // len(g))
        for a in range(0, len(w), block):
            k = w[a:a + block]
            aus[k] = frei.gesperrt(np.einsum("gc,tcd->tgd", g, P[k]), barriere).any(1)
    return aus


# =============================================================================== Bäume
def _baumstandorte(stuecke: np.ndarray) -> np.ndarray:
    """Standorte aus Baumstücken. ``stuecke``: je Zeile x, z (Mitte), unten, oben, Breite, Tiefe, Art (0 Laub, 1 Nadel,
    2 Palme), Richtung x, Richtung z. Rückgabe je Baum: x, z, Fuß, Höhe, Art.

    Ein Baum steht dort, wo ein Stück den Boden berührt: Stämme und gekreuzte Karten beginnen unten, Äste und Blätter
    darüber. Lange Karten (Waldkulissen) ergeben eine Reihe von Bäumen."""
    if not len(stuecke):
        return np.zeros((0, 5))
    s = stuecke
    zelle = 3.0
    schluessel = np.floor(s[:, :2] / zelle).astype(np.int64)
    raster: Dict[Tuple[int, int], List[int]] = {}
    for i, k in enumerate(map(tuple, schluessel)):
        raster.setdefault(k, []).append(i)
    def nachbarn(i, weite=1):
        a, b = schluessel[i]
        return [j for da in range(-weite, weite + 1) for db in range(-weite, weite + 1) for j in raster.get((a + da, b + db), ())]
    # Fuß: niemand in den neun Zellen ringsum beginnt mehr als 0,7 m tiefer (Raster der Unterkanten)
    k = schluessel - schluessel.min(0) + 1
    tief = np.full(tuple(k.max(0) + 2), np.inf)
    np.minimum.at(tief, (k[:, 0], k[:, 1]), s[:, 2])
    ringsum = np.min([tief[k[:, 0] + a, k[:, 1] + b] for a in (-1, 0, 1) for b in (-1, 0, 1)], axis=0)
    fuss = s[:, 2] <= ringsum + 0.7
    aus, vergeben = [], np.zeros(len(s), bool)
    for i in np.argsort(s[:, 2] - s[:, 3], kind="stable"):                # höchste zuerst
        if not fuss[i] or vergeben[i]:
            continue
        x, z, unten, oben, breite, _tiefe, art, rx, rz = s[i]
        hoehe = oben - unten
        if breite > 12.0 and breite > 2.2 * max(hoehe, 1.0):              # Waldkulisse: Reihe entlang der Karte
            n = max(2, int(round(breite / max(5.0, 0.5 * hoehe))))
            for t in (np.arange(n) + 0.5) / n - 0.5:
                aus.append((x + t * breite * rx, z + t * breite * rz, unten, hoehe, art))
            vergeben[i] = True
            continue
        umkreis = min(max(0.25 * breite, 1.0), 3.0)
        for j in nachbarn(i):                                             # zweite Karte, Stamm und Krone gehören dazu
            d = math.hypot(s[j, 0] - x, s[j, 1] - z)
            if d <= umkreis:
                vergeben[j] = True
            if d <= 3.0 and s[j, 2] <= oben + 1.0:
                oben = max(oben, s[j, 3])
                art = max(art, s[j, 6])
        aus.append((x, z, unten, oben - unten, art))
    b = np.array(aus) if aus else np.zeros((0, 5))
    b = b[(b[:, 3] >= BAUM_MIN_M) & (b[:, 3] <= 60.0)] if len(b) else b
    # Mindestabstand 1,5 m (mehrere Stämme eines Baums)
    belegt, gut = set(), []
    for i in np.argsort(-b[:, 3], kind="stable") if len(b) else ():
        k = tuple(np.floor(b[i, :2] / 1.5).astype(int))
        if any((k[0] + da, k[1] + db) in belegt for da in (-1, 0, 1) for db in (-1, 0, 1)):
            continue
        belegt.add(k)
        gut.append(i)
    return b[sorted(gut)] if len(b) else b


def _baumobjekte(b: np.ndarray, katalog: Optional[dict]) -> List[dict]:
    """Katalogbäume passender Art und Größe an den Standorten (Größe, Drehung und Auswahl fest je Ort)."""
    from . import assistent_kulisse as A
    wahl = {0: A.baum_modelle(katalog, "laub", 6), 1: A.baum_modelle(katalog, "nadel", 5), 2: A.baum_modelle(katalog, "kueste", 5)}
    wahl[2] = [m for m in wahl[2] if m.get("kategorie") == "palme"] or wahl[2]
    buesche = [m for m in A._modelle(katalog) if m.get("kategorie") == "busch" and "/core_assets/" in m["modell"]
               and 0.4 <= float((m.get("groesse_m") or [0, 0, 0])[1]) <= 5.0]
    buesche.sort(key=lambda m: m["modell"])
    zufall = np.random.default_rng(12)
    aus = []
    for i, (x, z, _fuss, hoehe, art) in enumerate(b):
        modelle = buesche if hoehe < BAUM_AB_M and buesche else wahl.get(int(art)) or wahl[0]
        if not modelle:
            continue
        h = np.array([float(m["groesse_m"][1]) for m in modelle])
        passend = np.flatnonzero(np.abs(np.log(hoehe / h)) <= np.abs(np.log(hoehe / h)).min() + 0.25)
        m = modelle[int(passend[zufall.integers(len(passend))])]
        skala = float(np.clip(hoehe / float(m["groesse_m"][1]), 0.6, 1.6))
        aus.append({"id": "ac_tree_%d" % (i + 1), "modell": m["modell"], "x": round(float(x), 2), "z": round(float(z), 2),
                    "hoehe_m": 0.0, "drehung_grad": round(float(zufall.uniform(-180.0, 180.0)), 1), "skala": round(skala, 3),
                    "gruppe": GRUPPE_BAEUME})
    return aus


# =============================================================================== Texturen und Materialien
class _Materialien:
    """Materialien der Kacheln: gleiche Textur, Helligkeit und Durchsicht = ein Material; Bilder einmal kodiert."""

    def __init__(self):
        self.liste: List[dict] = []
        self._index: Dict[tuple, int] = {}
        self.bilder: Dict[tuple, Optional[Tuple[bytes, str]]] = {}

    def nummer(self, k: kn5.Kn5, m: Optional[kn5.Material]) -> int:
        shader = (m.shader if m else "").lower()
        bild = m.texturen.get("txDiffuse", "") if m else ""
        t = k.textur(bild) if bild else None
        hell = 1.0
        if m is not None and ("ksDiffuse" in m.werte or "ksAmbient" in m.werte):
            # Assetto Corsa: Umgebungs- und Streulicht zusammen ≈ 0,8 heißt volle Helligkeit der Textur
            hell = min(1.0, max(0.3, (m.wert("ksDiffuse", 0.4) + m.wert("ksAmbient", 0.4)) / 0.8))
        alpha = "OPAQUE"
        if m is not None and (m.alphatest or m.mischart == kn5.ABDECKUNG or "kstree" in shader or "_at" in shader):
            alpha = "MASK"
        elif m is not None and m.mischart == kn5.DURCHSICHTIG:
            alpha = "BLEND"
        wahl = ((k.pfad, t.name.lower()) if t is not None else None, alpha, round(hell, 1),
                "" if t is not None else (m.name if m else ""))
        if wahl not in self._index:
            self._index[wahl] = len(self.liste)
            self.liste.append({"name": "%s_%d" % (re.sub(r"[^A-Za-z0-9_]+", "_", (t.name.rsplit(".", 1)[0] if t is not None else
                                                                                  (m.name if m else "grey")))[:40], len(self.liste)),
                               "textur": wahl[0], "alpha": alpha, "hell": round(hell, 1)})
        nr = self._index[wahl]
        if t is not None and (wahl[0], alpha) not in self.bilder:
            self.bilder[(wahl[0], alpha)] = (k.textur_bytes(t), "")          # roh; kodiert erst, wenn die Kachel es braucht
        return nr

    def kodieren(self, benutzt, groesse: int) -> Dict[str, int]:
        """Rohe Bilder der benutzten Materialien verkleinern und als JPEG (deckend) bzw. PNG (mit Alpha) kodieren."""
        offen = [s for s in dict.fromkeys((self.liste[nr]["textur"], self.liste[nr]["alpha"]) for nr in benutzt)
                 if s[0] is not None and self.bilder.get(s) is not None and not self.bilder[s][1]]

        def eines(s):
            try:
                return _bild_kodieren(self.bilder[s][0], s[1], groesse)
            except Exception:                                  # noqa: BLE001  unbekanntes Bildformat: einfarbig
                return None
        with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as gruppe:        # Pillow gibt dabei die GIL frei
            for s, bild in zip(offen, gruppe.map(eines, offen)):
                self.bilder[s] = bild
        gut = [self.bilder[s] for s in offen if self.bilder[s] is not None]
        return {"texturen": len(gut), "bytes": sum(len(b[0]) for b in gut), "unlesbar": len(offen) - len(gut)}

    def quellmaterial(self, nr: int) -> M.QuellMaterial:
        e = self.liste[nr]
        bild = self.bilder.get((e["textur"], e["alpha"])) if e["textur"] is not None else None
        h = float(e["hell"])
        alpha = e["alpha"] if bild is not None and bild[1] == "image/png" else "OPAQUE"
        farbe = (h, h, h, 1.0) if bild is not None else (0.35 * h, 0.35 * h, 0.35 * h, 1.0)
        return M.QuellMaterial(e["name"], farbe, alpha=alpha, kodiert=bild)


def dds_unkomprimiert(roh: bytes) -> Optional[np.ndarray]:
    """RGBA-Bild einer unkomprimierten DDS (Farbmasken, 8 … 32 Bit) oder None (komprimiert, kein DDS). Pillow rechnet diese
    Art Bildpunkt für Bildpunkt in Python (4 s je Textur)."""
    if roh[:4] != b"DDS " or len(roh) < 128:
        return None
    hoehe, breite = struct.unpack_from("<2I", roh, 12)
    flags, _cc, bits, *masken = struct.unpack_from("<7I", roh, 80)
    if flags & 0x4 or bits not in (8, 16, 24, 32) or not 0 < breite * hoehe <= 16384 * 16384:
        return None
    n = bits // 8
    if len(roh) < 128 + breite * hoehe * n:
        return None
    b = np.frombuffer(roh, np.uint8, breite * hoehe * n, 128).reshape(-1, n).astype(np.uint32)
    wert = sum(b[:, i] << (8 * i) for i in range(n))
    def kanal(maske, standard):
        if not maske:
            return np.full(len(wert), standard, np.uint8)
        schieben = (maske & -maske).bit_length() - 1
        return (((wert & maske) >> schieben) * 255 // (maske >> schieben)).astype(np.uint8)
    rot, gruen, blau, alpha = masken
    if flags & 0x20000:                                        # nur Helligkeit (Pillow schreibt dafür die Maske 0xFF000000)
        gruen = blau = rot = 0xFF if bits == 8 else rot
    k = [kanal(rot, 0), kanal(gruen, 0), kanal(blau, 0), kanal(alpha if flags & 0x3 else 0, 255)]
    return np.stack(k, 1).reshape(hoehe, breite, 4)


def _bild_kodieren(roh: bytes, alpha: str, groesse: int) -> Tuple[bytes, str]:
    from PIL import Image
    fertig = dds_unkomprimiert(roh)
    if fertig is not None:
        bild = Image.fromarray(fertig, "RGBA")
    else:
        with Image.open(io.BytesIO(roh)) as b:
            if b.width * b.height > 16384 * 16384:
                raise ValueError("image too large")
            bild = b.convert("RGBA")
    b, h = M.zielgroesse(bild.width, bild.height, groesse)
    if (b, h) != bild.size:
        bild = bild.resize((b, h), Image.Resampling.LANCZOS)
    puffer = io.BytesIO()
    if alpha != "OPAQUE" and np.asarray(bild)[..., 3].min() < 250:
        bild.save(puffer, "PNG", compress_level=6)
        return puffer.getvalue(), "image/png"
    bild.convert("RGB").save(puffer, "JPEG", quality=88)
    return puffer.getvalue(), "image/jpeg"


# =============================================================================== Kacheln
def _kacheln(mitte: np.ndarray) -> List[np.ndarray]:
    """Dreiecke (Schwerpunkte x, z) in Kacheln bis ``KACHEL_DREIECKE`` und ``KACHEL_M`` teilen: immer die längere Seite,
    an der Mitte bzw. am Median."""
    aus, stapel = [], [np.arange(len(mitte))]
    while stapel:
        i = stapel.pop()
        q = mitte[i]
        lo, hi = q.min(0), q.max(0)
        achse = int(np.argmax(hi - lo))
        if (hi - lo)[achse] <= KACHEL_M and len(i) <= KACHEL_DREIECKE:
            aus.append(i)
            continue
        schnitt = (lo[achse] + hi[achse]) / 2.0 if (hi - lo)[achse] > KACHEL_M else float(np.median(q[:, achse]))
        links = q[:, achse] < schnitt
        if links.all() or not links.any():                                 # alle an derselben Stelle: der Reihe nach teilen
            links = np.arange(len(i)) < len(i) // 2
        stapel += [i[links], i[~links]]
    # kleine Nachbarn zusammenlegen, solange beide Grenzen gelten
    aus.sort(key=len)
    fertig: List[np.ndarray] = []
    while aus:
        i = aus.pop(0)
        q = mitte[i]
        beste = None
        for k, j in enumerate(aus):
            if len(i) + len(j) > KACHEL_DREIECKE:
                break
            lo, hi = np.minimum(q.min(0), mitte[j].min(0)), np.maximum(q.max(0), mitte[j].max(0))
            weite = float((hi - lo).max())
            if weite <= KACHEL_M and (beste is None or weite < beste[0]):
                beste = (weite, k)
        if beste is None or len(i) > KACHEL_DREIECKE // 2:
            fertig.append(i)
        else:
            j = np.r_[i, aus.pop(beste[1])]
            aus.append(j)
            aus.sort(key=len)
    return sorted(fertig, key=lambda i: tuple(np.round(mitte[i].mean(0))))


# =============================================================================== Ablauf
def uebernehmen(st, d: dict, ziel: str, katalog: Optional[dict] = None, gelaende: Optional[dict] = None, baeume: bool = True,
                gebaeude: bool = True, protokoll: Optional[Callable[[str], None]] = None) -> Tuple[dict, dict]:
    """Kulisse passend zu ``d`` (Ergebnis von ``AcStrecke.definition``) übernehmen.

    ``ziel``: Projektordner oder Entwurfsordner; dort entstehen ``modelle/*.glb`` und ``modelle.json``. ``katalog``:
    Umgebungskatalog des Spiels für die Bäume (None = keine Bäume). ``gelaende``: Eintrag ``hoehenkarte`` (Bodenhöhe).
    Rückgabe: (``umgebung.json``-Daten, Info)."""
    from . import umgebung as U
    from .importe import _netz_geometrie
    log = protokoll or (lambda *_: None)
    meta = d["editor_import"]
    f = import_transform(meta)
    massstab = float(meta.get("massstab", 1.0))
    netz = _netz_geometrie(d)
    frei = Freihalten(netz) if netz is not None else None
    boden = hk.dekodieren(gelaende) if gelaende else None
    v = np.array(meta.get("versatz_m") or [0.0, 0.0, 0.0], float)
    x0, z0, kante = U.LOCH
    lo = np.array([max(x0, -1024.0) - v[0], max(z0, -1024.0) - v[2]]) + 5.0
    hi = np.array([min(x0 + kante, 1024.0) - v[0], min(z0 + kante, 1024.0) - v[2]]) - 5.0
    weg: Counter = Counter()
    mats = _Materialien()
    stuecke = []                                                           # Baumstücke
    vp, vn, vu, vt, vm, basis = [], [], [], [], [], 0                      # Vertices und Dreiecke der Kacheln
    tabelle = D.oberflaechen(st.layout.oberflaechen)
    for teil in st.layout.modelle:
        with F.modell_oeffnen(teil) as k:
            for n in k.netze:
                if not n.sichtbar or n.indizes < 3:
                    continue
                m = k.materialien[n.material] if 0 <= n.material < len(k.materialien) else None
                mname, shader = (m.name, m.shader) if m else ("", "")
                text = _text(n.name, mname)
                physik = F.ist_physik(n.name)
                if any(p.upper().startswith("AC_") for p in n.pfad) or n.name.upper().startswith("AC_"):
                    weg["helpers"] += 1
                    continue
                if _FERN.search(text) or (physik and F.klasse_bestimmen(re.sub(r"^\d+[_\-\s]*", "", n.name), mname, tabelle)
                                          in F.BOEDEN):
                    weg["ground_and_sky"] += 1
                    continue
                if n.lod_von >= NAH_M or 0.0 < n.lod_bis < NAH_M:          # Fernmodell doppelt bzw. nur aus der Nähe sichtbar
                    weg["close_up_or_double"] += 1
                    continue
                baum = bool((_BAUM.search(text) or shader.lower().startswith("kstree")) and not _KEIN_BAUM.search(text))
                if baum and not baeume or not baum and not gebaeude:
                    continue
                p, nn, uv, t = F.geometrie(k, n, teil, st.layout.groesse)
                q, grad = f(p[:, (0, 2)])
                p = np.column_stack([q[:, 0], p[:, 1] - st.hoehe_0, q[:, 1]])
                P = p[t]
                drin = ((P[:, :, (0, 2)].min(1) >= lo) & (P[:, :, (0, 2)].max(1) <= hi)).all(1)
                if not drin.any():
                    weg["outside"] += 1
                    continue
                t, P = t[drin], P[drin]
                if not baum and F.ist_gelaende(n.name, mname, shader) and F.liegend(P) > 0.6:
                    weg["ground_and_sky"] += 1
                    continue
                nr = komponenten(t, p)
                unten, oben, zahl, liegt = _je_stueck(nr, P)
                if massstab != 1.0:                                        # verkleinerte Strecke: Objekte im selben Maß
                    mx = (unten + oben) / 2.0
                    b0 = boden.abtasten(mx[:, 0], mx[:, 2]) if boden is not None else unten[:, 1]
                    b0 = np.where(np.isfinite(b0), b0, unten[:, 1])
                    je_vertex = np.zeros(len(p))
                    je_vertex[t.ravel()] = np.repeat(b0[nr], 3)
                    p[:, 1] = je_vertex + (p[:, 1] - je_vertex) * massstab
                    P = p[t]
                    unten, oben, zahl, liegt = _je_stueck(nr, P)
                mitte, gross = (unten + oben) / 2.0, oben - unten
                if baum:
                    laengs = gross[:, 0] >= gross[:, 2]
                    # Richtung langer Karten: Vorzeichen der Kovarianz aus den Vertices
                    kov = np.bincount(nr, ((P[:, :, 0] - mitte[nr, None, 0]) * (P[:, :, 2] - mitte[nr, None, 2])).sum(1), len(zahl))
                    r = np.column_stack([gross[:, 0], np.where(kov < 0, -gross[:, 2], gross[:, 2])])
                    r /= np.maximum(np.linalg.norm(r, axis=1, keepdims=True), 1e-9)
                    art = 2.0 if "PALM" in text else 1.0 if _NADEL.search(text) else 0.0
                    breite = np.hypot(gross[:, 0], gross[:, 2])
                    stuecke.append(np.column_stack([mitte[:, 0], mitte[:, 2], unten[:, 1], oben[:, 1], breite,
                                                    np.where(laengs, gross[:, 2], gross[:, 0]), np.full(len(zahl), art), r]))
                    continue
                grund = boden.abtasten(mitte[:, 0], mitte[:, 2]) if boden is not None else np.full(len(zahl), np.nan)
                grund = np.where(np.isfinite(grund), grund, unten[:, 1])
                # Linien, Schatten, Parkplätze am Boden: liegend und überall dicht über dem Gelände (auch lange am Hang)
                c = P.mean(1)
                ueber = c[:, 1] - (boden.abtasten(c[:, 0], c[:, 2]) if boden is not None else grund[nr])
                ueber = np.where(np.isfinite(ueber), ueber, c[:, 1] - grund[nr])
                hoch = np.full(len(zahl), -np.inf)
                np.maximum.at(hoch, nr, ueber)
                flach = (liegt > 0.9) & (hoch < 1.0) & (np.bincount(nr, ueber, len(zahl)) / zahl < 0.5)
                riesig = gross[:, (0, 2)].max(1) > 1500.0
                winzig = gross.max(1) < 0.08
                behalten = ~(flach | riesig | winzig)
                weg["flat_on_ground"] += int(flach.sum())
                if frei is not None and behalten.any():
                    im_weg = _im_weg(P, frei, False)
                    if _BARRIERE.search(text) or physik:                    # Leitplanken, Zäune … bis 5 m über dem Boden
                        im_weg |= (ueber < 5.0) & _im_weg(P, frei, True)
                    anteil = np.bincount(nr, im_weg, len(zahl)) / zahl
                    klein = gross[:, (0, 2)].max(1) < 15.0
                    behalten &= ~((klein & (anteil > 0)) | (anteil > 0.7))   # kleine Dinge ganz oder gar nicht
                    weg["in_the_way"] += int(((klein & (anteil > 0)) | (anteil > 0.7)).sum())
                    wahl = behalten[nr] & ~im_weg
                else:
                    wahl = behalten[nr]
                if not wahl.any():
                    continue
                t = t[wahl]
                if m is not None and "uvmult" in shader.lower().replace("_", ""):
                    uv = uv * m.wert("diffuseMult", 1.0)
                # Wicklung nach den Normalen ausrichten (einzelne Mods haben gespiegelte Teile)
                e = p[t]
                w = np.einsum("ij,ij->i", np.cross(e[:, 1] - e[:, 0], e[:, 2] - e[:, 0]), nn[t].mean(1)) if not grad else None
                bogen = math.radians(grad)
                nn = np.column_stack([nn[:, 0] * math.cos(bogen) - nn[:, 2] * math.sin(bogen), nn[:, 1],
                                      nn[:, 0] * math.sin(bogen) + nn[:, 2] * math.cos(bogen)])
                if w is None:
                    w = np.einsum("ij,ij->i", np.cross(e[:, 1] - e[:, 0], e[:, 2] - e[:, 0]), nn[t].mean(1))
                t[w < 0] = t[w < 0][:, ::-1]
                genutzt, neu = np.unique(t, return_inverse=True)
                vp.append(p[genutzt].astype(np.float32))
                vn.append(nn[genutzt].astype(np.float32))
                vu.append(uv[genutzt].astype(np.float32))
                vt.append(neu.reshape(-1, 3) + basis)
                vm.append(np.full(len(t), mats.nummer(k, m)))
                basis += len(genutzt)
            log("%s: %d meshes checked" % (k.name, len(k.netze)))
    info: dict = {"ausgelassen": dict(weg), "kacheln": 0, "dreiecke": 0, "texturen": 0, "baeume": 0}
    objekte: List[dict] = []
    linie = np.array([[p["x"], p["z"]] for p in d["mittellinie"]["punkte"]], float)
    if vt:
        objekte += _kacheln_schreiben(np.concatenate(vp), np.concatenate(vn), np.concatenate(vu), np.concatenate(vt),
                                      np.concatenate(vm), mats, st, ziel, info, log, linie)
    if stuecke:
        # Standorte in Originalgröße suchen: Bei 200 % zählten sonst kniehohe Grasbüschel als Bäume und verdrängten den Wald
        g, s = st.layout.groesse, np.concatenate(stuecke)
        s[:, :6] /= g
        b = _baumstandorte(s)
        b[:, :4] *= g
        info["baeume_gefunden"] = len(b)
        if len(b) and frei is not None:
            fuss = np.column_stack([b[:, 0], b[:, 2] + 0.5, b[:, 1]])
            b = b[~(frei.gesperrt(fuss) | frei.gesperrt(fuss, True))]
        if len(b) > BAEUME_MAX:                                            # die streckennächsten sind im Spiel zu sehen
            from .spielimport import _abstand_zur_linie
            b = b[np.sort(np.argsort(_abstand_zur_linie(b[:, :2], linie), kind="stable")[:BAEUME_MAX])]
        if katalog is None:
            info["baeume_ohne_katalog"] = len(b)
        else:
            neu = _baumobjekte(b, katalog)
            info["baeume"] = len(neu)
            objekte += neu
    info["objekte"] = len(objekte)
    return U.normalisieren({"schema": 1, "bodenbewuchs": True, "objekte": objekte}), info


def _kacheln_schreiben(p, nn, uv, t, mat, mats, st, ziel, info, log, linie) -> List[dict]:
    """Dreiecke in Kacheln teilen, als ``.glb`` schreiben, in ``modelle.json`` eintragen; Rückgabe: Objekte."""
    from . import eigene_modelle as E
    if len(t) > DREIECKE_GESAMT:                                           # die Dreiecke behalten, die im Spiel am größten wirken
        e = p[t].astype(float)
        a = np.linalg.norm(np.cross(e[:, 1] - e[:, 0], e[:, 2] - e[:, 0]), axis=1)
        from .spielimport import _abstand_zur_linie
        zelle, i = np.unique(np.floor(e.mean(1)[:, (0, 2)] / 10.0).astype(np.int64), axis=0, return_inverse=True)
        dist = _abstand_zur_linie((zelle + 0.5) * 10.0, linie)[i.ravel()]
        rang = np.argsort(-a / np.maximum(dist, 20.0) ** 2, kind="stable")[:DREIECKE_GESAMT]
        info["dreiecke_ausgelassen"] = int(len(t) - len(rang))
        rang.sort()
        t, mat = t[rang], mat[rang]
    benutzt = np.unique(mat)
    bilder = {mats.liste[i]["textur"] for i in benutzt if mats.liste[i]["textur"] is not None}
    groesse = TEXTUR_MAX if len(bilder) <= TEXTUREN_VIELE else TEXTUR_MAX // 2
    kod = mats.kodieren(benutzt, groesse)
    info.update(dreiecke=int(len(t)), texturen=kod.get("texturen", 0), textur_max=groesse,
                texturen_unlesbar=kod.get("unlesbar", 0))
    kacheln = _kacheln(p[t].mean(1)[:, (0, 2)].astype(float))
    stamm = E.modellname("ac_" + st.layout.name)[:32].rstrip("_")
    os.makedirs(E.ordner(ziel), exist_ok=True)
    eintraege, objekte = [], []
    for nr, wahl in enumerate(kacheln, 1):
        tk, mk = t[wahl], mat[wahl]
        alle = p[np.unique(tk)]
        lo, hi = alle.min(0), alle.max(0)
        x, z = round(float((lo[0] + hi[0]) / 2), 1), round(float((lo[2] + hi[2]) / 2), 1)
        y = math.floor(float(lo[1]) * 100.0) / 100.0                       # Ursprung an der Unterkante der Kachel
        szene = M.Szene(quelle="Assetto Corsa: %s" % st.layout.name)
        for m in np.unique(mk):
            q = mats.quellmaterial(int(m))
            tm = tk[mk == m]
            # UV nahe 0 halten (halbe Genauigkeit im Spiel): Texturen wiederholen sich, also darf jedes Dreieck um ganze
            # Wiederholungen rücken; benachbarte Dreiecke rücken gleich weit und teilen ihre Vertices weiter
            ruecken = np.floor(uv[tm].astype(float).mean(1) / UV_SCHRITT) * UV_SCHRITT
            ecken = np.column_stack([tm.ravel(), np.repeat(ruecken, 3, axis=0).astype(np.int64)])
            genutzt, neu = np.unique(ecken, axis=0, return_inverse=True)
            v = genutzt[:, 0]
            szene.teile.append(M.Teil(q.name, q.name, p[v].astype(float) - (x, y, z), neu.reshape(-1, 3),
                                      normalen=nn[v].astype(float), uv0=uv[v].astype(float) - genutzt[:, 1:]))
            szene.materialien[q.name] = q
        name = "%s_%02d" % (stamm, nr)
        M.glb_schreiben(szene, os.path.join(E.ordner(ziel), name + ".glb"))
        # BC1 wie die meisten Objekttexturen des Spiels: halbe Größe und sechsmal schneller kodiert als BC7
        eintraege.append({"name": name, "datei": name + ".glb", "kategorie": "gebaeude", "textur_max": groesse,
                          "textur_format": "bc1"})
        objekte.append({"id": name, "modell": E.kennung(name), "x": x, "z": z, "hoehe_m": y, "drehung_grad": 0.0, "skala": 1.0,
                        "gruppe": GRUPPE, "boden": "absolut", "ueber_fahrbahn": True})
    log("%d tiles, %d triangles, %d textures" % (len(kacheln), len(t), info["texturen"]))
    E.viele_eintragen(ziel, eintraege)
    info["kacheln"] = len(kacheln)
    return objekte
