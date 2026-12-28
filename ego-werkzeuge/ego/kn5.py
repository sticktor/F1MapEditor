"""KN5-Modelle (Assetto Corsa, 2014) lesen: Texturen, Materialien, Knotenbaum mit Netzen (Issue #12, 23.12.2026).

Nur lesend und nur für den Streckenimport (``strecke/ac_import.py``). Das Format ist offen beschrieben (io_import_accsv,
kn5port); geprüft an vier frei ladbaren Strecken (``docs/issue12_ac_import.md``). Aufbau, little endian::

    "sc6969", int32 Version (5 oder 6), ab Version 6 ein weiteres int32
    Texturen:    Anzahl; je int32 aktiv, Name, int32 Größe, Bytes (DDS, PNG oder JPG)
    Materialien: Anzahl; je Name, Shader, u8 Mischart, u8 Alphatest, ab Version 5 int32 Tiefenart,
                 Eigenschaften (Name, float, 9 float), Texturplätze (Name, int32 Platz, Texturname)
    Knotenbaum:  int32 Klasse, Name, Zahl der Kinder, u8 aktiv, dann je Klasse
                 1 Transformation: 4×4 float (Zeilenvektoren: p' = p · M, Verschiebung in Zeile 3)
                 2 Netz: u8 Schatten, u8 sichtbar, u8 durchsichtig, Vertices zu 44 Byte (Position, Normale, UV,
                   Tangente), u16-Indizes, int32 Material, int32 Ebene, float LOD von/bis, Hüllkugel, u8 darstellen
                 3 Netz mit Knochen (Fahrzeuge, Zuschauer): wird übersprungen
    Zeichenketten: int32 Länge + Bytes (UTF-8, alte Werkzeuge schreiben cp1252)

Die Datei wird per ``mmap`` geöffnet: Streckenmodelle sind bis über 1 GB groß, gelesen werden nur die verlangten Teile.
Fremde Dateien sind nicht vertrauenswürdig, deshalb prüft der Leser jede Länge gegen die Dateigröße. Dateien, die ein
Ersteller geschützt hat, werden gemeldet und nicht geöffnet. Meldungen sind englisch (English First).
"""

from __future__ import annotations

import mmap
import os
import struct
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

KENNUNG = b"sc6969"
VERSIONEN = (4, 5, 6)
KNOTEN, NETZ, NETZ_KNOCHEN = 1, 2, 3
VERTEX = np.dtype([("position", "<f4", 3), ("normale", "<f4", 3), ("uv", "<f4", 2), ("tangente", "<f4", 3)])
VERTEX_KNOCHEN_BYTES = 76
#: Mischarten: 0 deckend, 1 durchsichtig, 2 Alpha zu Abdeckung (Kanten wie beim Alphatest)
DECKEND, DURCHSICHTIG, ABDECKUNG = 0, 1, 2
_MAX_NAME, _MAX_ANZAHL, _MAX_TIEFE = 4096, 2_000_000, 200


class Kn5Fehler(ValueError):
    """Datei ist kein lesbares KN5-Modell (Text ist für Nutzer gedacht)."""


@dataclass
class Textur:
    name: str
    offset: int
    groesse: int


@dataclass
class Material:
    name: str
    shader: str
    mischart: int = DECKEND
    alphatest: bool = False
    tiefenart: int = 0
    werte: Dict[str, Tuple[float, ...]] = field(default_factory=dict)      # Name → (float, 2, 3, 4 float)
    texturen: Dict[str, str] = field(default_factory=dict)                 # Platz (txDiffuse …) → Texturname

    def wert(self, name: str, standard: float = 0.0) -> float:
        return float(self.werte[name][0]) if name in self.werte else float(standard)


@dataclass
class Netz:
    """Ein Netz mit Lage im Knotenbaum; Vertices und Indizes erst auf Abruf (``Kn5.vertices``/``dreiecke``)."""

    name: str
    pfad: Tuple[str, ...]                    # Namen der Knoten darüber, oberster zuerst
    matrix: np.ndarray                       # 4×4, Zeilenvektoren
    material: int
    vertices: int
    indizes: int
    offset_vertices: int
    offset_indizes: int
    sichtbar: bool = True                    # Schalter „sichtbar“ und „darstellen“ und alle Knoten aktiv
    durchsichtig: bool = False
    schatten: bool = True
    ebene: int = 0
    lod_von: float = 0.0
    lod_bis: float = 0.0


@dataclass
class Knoten:
    """Transformationsknoten (Hilfspunkte wie ``AC_START_0`` sind solche Knoten ohne Netz)."""

    name: str
    pfad: Tuple[str, ...]
    matrix: np.ndarray
    kinder: int = 0
    aktiv: bool = True

    @property
    def position(self) -> np.ndarray:
        return self.matrix[3, :3]


class Kn5:
    """Geöffnete KN5-Datei: ``texturen``, ``materialien``, ``netze``, ``knoten``; als Kontextmanager verwenden."""

    def __init__(self, pfad):
        self.pfad = os.fspath(pfad)
        self.name = os.path.basename(self.pfad)
        self.version = 0
        self.texturen: List[Textur] = []
        self.materialien: List[Material] = []
        self.netze: List[Netz] = []
        self.knoten: List[Knoten] = []
        self.uebersprungen: Dict[str, int] = {}
        self._mm = None
        try:
            self._f = open(self.pfad, "rb")
        except OSError as e:
            raise Kn5Fehler("%s cannot be opened: %s" % (self.name, e.strerror or e))
        try:
            self._groesse = os.fstat(self._f.fileno()).st_size
            if self._groesse < 16:
                raise Kn5Fehler("%s is not a KN5 model (file too short)." % self.name)
            self._mm = mmap.mmap(self._f.fileno(), 0, access=mmap.ACCESS_READ)
            self._lesen()
        except Kn5Fehler:
            self.schliessen()
            raise
        except (struct.error, ValueError, IndexError, OverflowError) as e:
            self.schliessen()
            raise Kn5Fehler("%s cannot be read, the file is damaged or protected by its author (%s)." % (self.name, e))

    # ------------------------------------------------------------------ Grundbausteine
    def _pruefen(self, laenge: int, was: str) -> int:
        """Prüft, ob ``laenge`` Bytes ab der Leseposition in der Datei liegen; Rückgabe: Leseposition."""
        if laenge < 0 or self._p + laenge > self._groesse:
            raise Kn5Fehler("%s cannot be read, the file is damaged or protected by its author (%s)." % (self.name, was))
        return self._p

    def _i32(self, was="number") -> int:
        p = self._pruefen(4, was)
        self._p += 4
        return struct.unpack_from("<i", self._mm, p)[0]

    def _u8(self, was="flag") -> int:
        p = self._pruefen(1, was)
        self._p += 1
        return self._mm[p]

    def _floats(self, n: int, was="values") -> Tuple[float, ...]:
        p = self._pruefen(4 * n, was)
        self._p += 4 * n
        return struct.unpack_from("<%df" % n, self._mm, p)

    def _anzahl(self, was: str, grenze: int = _MAX_ANZAHL) -> int:
        n = self._i32(was)
        if not 0 <= n <= grenze:
            raise Kn5Fehler("%s cannot be read, the file is damaged or protected by its author (%s)." % (self.name, was))
        return n

    def _text(self, was="name") -> str:
        n = self._anzahl(was, _MAX_NAME)
        p = self._pruefen(n, was)
        self._p += n
        roh = self._mm[p:p + n]
        try:
            return roh.decode("utf-8")
        except UnicodeDecodeError:
            return roh.decode("cp1252", "replace")

    # ------------------------------------------------------------------ Aufbau lesen
    def _lesen(self) -> None:
        self._p = 0
        if self._mm[:6] != KENNUNG:
            raise Kn5Fehler("%s is not a KN5 model of Assetto Corsa." % self.name)
        self._p = 6
        self.version = self._i32("version")
        if self.version not in VERSIONEN:
            raise Kn5Fehler("%s has the unknown KN5 version %d." % (self.name, self.version))
        if self.version > 5:
            self._i32("header")
        for _ in range(self._anzahl("textures")):
            aktiv = self._i32("texture")
            if aktiv == 0:                           # leerer Platz ohne Namen und Daten
                continue
            name = self._text("texture name")
            groesse = self._anzahl("texture size", 2**31 - 1)
            self.texturen.append(Textur(name, self._pruefen(groesse, "texture"), groesse))
            self._p += groesse
        for _ in range(self._anzahl("materials")):
            m = Material(self._text("material name"), self._text("shader"), self._u8("material"), bool(self._u8("material")))
            if self.version > 4:
                m.tiefenart = self._i32("material")
            for _k in range(self._anzahl("material properties", 10000)):
                name = self._text("material property")
                m.werte[name] = self._floats(10, "material property")
            for _k in range(self._anzahl("material textures", 10000)):
                platz = self._text("texture slot")
                self._i32("texture slot")
                m.texturen[platz] = self._text("texture slot")
            self.materialien.append(m)
        self._baum()

    def _baum(self) -> None:
        """Knotenbaum ohne Rekursion: Stapel aus (noch zu lesende Kinder, Matrix, Pfad, aktiv)."""
        einheit = np.eye(4)
        stapel = [[1, einheit, (), True]]
        while stapel:
            oben = stapel[-1]
            if oben[0] <= 0:
                stapel.pop()
                continue
            oben[0] -= 1
            matrix, pfad, aktiv_oben = oben[1], oben[2], oben[3]
            klasse = self._i32("node")
            name = self._text("node name")
            kinder = self._anzahl("child nodes")
            aktiv = bool(self._u8("node")) and aktiv_oben
            if klasse == KNOTEN:
                m = np.array(self._floats(16, "matrix"), float).reshape(4, 4)
                matrix = m @ matrix
                self.knoten.append(Knoten(name, pfad, matrix, kinder, aktiv))
            elif klasse == NETZ:
                self._netz(name, pfad, matrix, aktiv)
            elif klasse == NETZ_KNOCHEN:
                self._netz_knochen(name)
            else:
                raise Kn5Fehler("%s cannot be read, the file is damaged or protected by its author (node class %d)." % (
                    self.name, klasse))
            if kinder:
                if len(stapel) > _MAX_TIEFE:
                    raise Kn5Fehler("%s cannot be read, the file is damaged or protected by its author (node depth)."
                                    % self.name)
                stapel.append([kinder, matrix, pfad + (name,), aktiv])

    def _netz(self, name, pfad, matrix, aktiv) -> None:
        schatten, sichtbar, durchsichtig = self._u8("mesh"), self._u8("mesh"), self._u8("mesh")
        nv = self._anzahl("vertices", 2**31 - 1)
        ov = self._pruefen(nv * VERTEX.itemsize, "vertices")
        self._p += nv * VERTEX.itemsize
        ni = self._anzahl("indices", 2**31 - 1)
        oi = self._pruefen(ni * 2, "indices")
        self._p += ni * 2
        material, ebene = self._i32("mesh"), self._i32("mesh")
        lod_von, lod_bis = self._floats(2, "mesh")
        self._floats(4, "mesh")                      # Hüllkugel
        darstellen = self._u8("mesh")
        self.netze.append(Netz(name, pfad, matrix, material, nv, ni, ov, oi, bool(sichtbar and darstellen and aktiv),
                               bool(durchsichtig), bool(schatten), ebene, lod_von, lod_bis))

    def _netz_knochen(self, name) -> None:
        for _ in range(3):
            self._u8("mesh")
        for _ in range(self._anzahl("bones", 100000)):
            self._text("bone")
            self._floats(16, "bone")
        nv = self._anzahl("vertices", 2**31 - 1)
        self._pruefen(nv * VERTEX_KNOCHEN_BYTES, "vertices")
        self._p += nv * VERTEX_KNOCHEN_BYTES
        ni = self._anzahl("indices", 2**31 - 1)
        self._pruefen(ni * 2, "indices")
        self._p += ni * 2
        self._i32("mesh"), self._i32("mesh"), self._floats(2, "mesh")
        self.uebersprungen["skinned"] = self.uebersprungen.get("skinned", 0) + 1

    # ------------------------------------------------------------------ Daten auf Abruf
    def roh_vertices(self, netz: Netz) -> np.ndarray:
        """Vertices des Netzes im eigenen Raum als strukturiertes Feld ``VERTEX`` (Kopie)."""
        return np.frombuffer(self._mm, VERTEX, netz.vertices, netz.offset_vertices).copy()

    def dreiecke(self, netz: Netz) -> np.ndarray:
        """(M, 3) Vertexnummern; unvollständige und über die Vertexzahl hinausgehende Dreiecke entfallen."""
        n = netz.indizes - netz.indizes % 3
        t = np.frombuffer(self._mm, "<u2", n, netz.offset_indizes).reshape(-1, 3).astype(np.int64)
        return t if not len(t) or t.max() < netz.vertices else t[(t < netz.vertices).all(axis=1)]

    def geometrie(self, netz: Netz, verschiebung=None, drehung=None):
        """(Positionen, Normalen, UV, Dreiecke) in Weltkoordinaten der Strecke: x Ost, y oben, z Süd.

        ``verschiebung`` (3) und ``drehung`` (3×3, Zeilenvektoren): Lage des Modells aus ``models.ini``."""
        v = self.roh_vertices(netz)
        m = netz.matrix
        p = v["position"].astype(float) @ m[:3, :3] + m[3, :3]
        n = v["normale"].astype(float) @ m[:3, :3]
        if drehung is not None:
            p, n = p @ drehung, n @ drehung
        if verschiebung is not None:
            p = p + np.asarray(verschiebung, float)
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        return p, n, v["uv"].astype(float), self.dreiecke(netz)

    def textur_bytes(self, textur: Textur) -> bytes:
        return self._mm[textur.offset:textur.offset + textur.groesse]

    def textur(self, name: str) -> Optional[Textur]:
        """Textur nach Name; Groß-/Kleinschreibung zählt nicht (Windows-Werkzeuge)."""
        klein = name.lower()
        return next((t for t in self.texturen if t.name.lower() == klein), None)

    # ------------------------------------------------------------------ Schließen
    def schliessen(self) -> None:
        if self._mm is not None:
            self._mm.close()
            self._mm = None
        self._f.close()

    def __enter__(self) -> "Kn5":
        return self

    def __exit__(self, *_a) -> None:
        self.schliessen()
