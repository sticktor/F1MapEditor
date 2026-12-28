"""Streckenordner von Assetto Corsa lesen (Issue #12, 23.12.2026): Ordner oder Archiv, Layouts, INI-Dateien, KI-Linien.

Rechnet nichts um; das macht ``strecke/ac_import.py``. Modelle liest ``ego/kn5.py``. Alles nur lesend.

Aufbau eines Streckenordners (``content/tracks/<name>``)::

    <name>.kn5 bzw. models.ini / models_<layout>.ini   Modelle (je Layout eine Liste)
    ai/fast_lane.ai, ai/pit_lane.ai                    KI-Linie und Boxenlinie (Layout: <layout>/ai/…)
    data/surfaces.ini, data/drs_zones.ini              Oberflächen, DRS-Zonen (Layout: <layout>/data/…)
    ui/ui_track.json, ui/<layout>/ui_track.json        Name, Länge, Fahrtrichtung

Der Nutzer darf jeden Ordner darüber oder darunter wählen, auch ein ``.kn5``, ein ``.ai`` oder das heruntergeladene Archiv.
``.zip`` packt Python aus, ``.7z`` und ``.rar`` das ``tar`` von Windows (libarchive). Fremde Archive sind nicht
vertrauenswürdig: Es werden nur Dateien der benötigten Arten entpackt, nie außerhalb des Zielordners.

KI-Linie (``fast_lane.ai``, Version 7, little endian; geprüft an 29 echten Dateien)::

    int32 Version, Punktzahl, Rundenzeit, Stützstellen
    je Punkt 20 Byte: float x, y, z, Weg; int32 Nummer
    int32 Punktzahl, je Punkt 18 float: Tempo, Gas, Bremse, –, Radius, Abstand links, Abstand rechts, Neigung,
        Richtung, Normale (3), Länge, Vorwärts (3), Marke, Steigung
    danach auf Wunsch ein Suchgitter (wird nicht gelesen)
"""

from __future__ import annotations

import io
import json
import math
import os
import re
import shutil
import struct
import subprocess
import zipfile
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

ARCHIVE = (".zip", ".7z", ".rar")
#: Nur diese Dateiarten werden aus Archiven entpackt
NUTZDATEIEN = (".kn5", ".ai", ".aip", ".ini", ".json")
#: Grenzen gegen Archivbomben: Dateizahl und entpackte Größe
MAX_DATEIEN, MAX_BYTES = 20000, 12 * 10**9
#: Ordner eines Streckenordners, die nie ein Layout sind
_KEIN_LAYOUT = {"ai", "data", "ui", "extension", "skins", "sfx", "texture", "textures", "content", "animations", "csp",
                "docs", "source", "server", "backup"}
_MAX_TIEFE = 7


class AcFehler(ValueError):
    """Kein brauchbarer Assetto-Corsa-Streckenordner (Text ist für Nutzer gedacht)."""


@dataclass
class KiLinie:
    punkte: np.ndarray                       # (N, 3) x, y, z
    links: Optional[np.ndarray] = None       # Abstand zum linken Rand (m), None = nicht gespeichert
    rechts: Optional[np.ndarray] = None
    datei: str = ""

    @property
    def luecke(self) -> float:
        return float(np.linalg.norm(self.punkte[-1, [0, 2]] - self.punkte[0, [0, 2]]))


@dataclass
class Modellteil:
    datei: str                               # absoluter Pfad
    position: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    drehung: Tuple[float, float, float] = (0.0, 0.0, 0.0)


@dataclass
class Layout:
    """Ein fahrbares Layout: Dateien, Anzeigename und Angaben des Erstellers."""

    ordner: str                              # Streckenordner
    kennung: str                             # Unterordner des Layouts, "" = Hauptlayout
    name: str = ""
    laenge_m: Optional[float] = None         # Angabe des Erstellers
    autor: str = ""
    land: str = ""
    boxen: Optional[int] = None
    ki_linie: Optional[str] = None
    boxenlinie: Optional[str] = None
    drs: Optional[str] = None
    oberflaechen: Optional[str] = None
    modelle: List[Modellteil] = field(default_factory=list)
    #: Größe beim Import (1 = Original): vergrößert alles gemeinsam, auch Breiten, Höhen und Kulisse. Viele freie Strecken
    #: (Kart, Bergstraßen) sind für Formel-1-Autos zu schmal
    groesse: float = 1.0

    def als_dict(self) -> dict:
        """Für die Auswahlliste im Editor (JSON-fähig)."""
        return {"ordner": self.ordner, "layout": self.kennung, "name": self.name, "laenge_m": self.laenge_m,
                "autor": self.autor, "land": self.land, "ki_linie": bool(self.ki_linie),
                "boxenlinie": bool(self.boxenlinie), "modelle": len(self.modelle),
                "groesse_mb": round(sum(os.path.getsize(m.datei) for m in self.modelle) / 1e6, 1)}


# =============================================================================== Text, INI, JSON
def _text_lesen(pfad: str) -> str:
    with open(pfad, "rb") as f:
        roh = f.read(8 * 1024 * 1024)
    for kodierung in ("utf-8-sig", "cp1252"):
        try:
            return roh.decode(kodierung)
        except UnicodeDecodeError:
            continue
    return roh.decode("latin1")


def ini_lesen(pfad: str) -> List[Tuple[str, Dict[str, str]]]:
    """Abschnitte einer INI-Datei in Dateireihenfolge: [(Name, {SCHLÜSSEL: Wert})]. Kommentare mit ``;`` oder ``//``."""
    aus: List[Tuple[str, Dict[str, str]]] = []
    for zeile in _text_lesen(pfad).splitlines():
        zeile = re.split(r";|//", zeile, maxsplit=1)[0].strip()
        if not zeile:
            continue
        if zeile.startswith("[") and "]" in zeile:
            aus.append((zeile[1:zeile.index("]")].strip().upper(), {}))
        elif "=" in zeile and aus:
            k, w = zeile.split("=", 1)
            aus[-1][1][k.strip().upper()] = w.strip().strip('"')
    return aus


def _zahl(text, standard=0.0) -> float:
    try:
        w = float(str(text).strip().replace(",", "."))
        return w if math.isfinite(w) else standard
    except (TypeError, ValueError):
        return standard


def _ui_lesen(pfad: str) -> dict:
    """``ui_track.json``: viele Dateien sind kein gültiges JSON (Zeilenumbrüche in Texten, Komma am Ende)."""
    text = _text_lesen(pfad)
    try:
        d = json.loads(text, strict=False)
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {k: w for k, w in re.findall(r'"(\w+)"\s*:\s*"((?:[^"\\\n]|\\.)*)"', text)}


def _laenge(text) -> Optional[float]:
    """Längenangabe eines Erstellers in Metern: ``5607``, ``5,607 m``, ``5.6 km`` …"""
    m = re.search(r"\d[\d.,\s]*", str(text or ""))
    if not m:
        return None
    roh = re.sub(r"\s", "", m.group(0)).rstrip(".,")
    km = "km" in str(text).lower()
    if not km and re.fullmatch(r"\d{1,3}([.,]\d{3})+", roh):      # Tausendertrennzeichen
        roh = re.sub(r"[.,]", "", roh)
    wert = _zahl(roh, 0.0)
    if km or 0 < wert < 40:                                        # „5.607“ ohne Einheit sind Kilometer
        wert *= 1000.0
    return wert if 100.0 <= wert <= 100000.0 else None


# =============================================================================== Archive
def _sicherer_name(name: str) -> Optional[str]:
    """Pfad eines Archiveintrags innerhalb des Zielordners oder None (absolut, Laufwerk, ``..``, falsche Dateiart)."""
    n = name.replace("\\", "/")
    teile = [t for t in n.split("/") if t not in ("", ".")]
    if n.startswith("/") or ".." in teile or any(":" in t for t in teile) or not teile:
        return None
    if os.path.splitext(teile[-1])[1].lower() not in NUTZDATEIEN:
        return None
    return "/".join(teile)


def _tar_programm() -> Optional[str]:
    """``tar`` von Windows (libarchive, liest auch 7z und rar); ein anderes ``tar`` im Pfad kann das nicht."""
    pfad = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "tar.exe")
    return pfad if os.path.isfile(pfad) else shutil.which("bsdtar")


def entpacken(archiv: str, ziel: str) -> str:
    """Archiv in den leeren Ordner ``ziel`` entpacken (nur ``NUTZDATEIEN``); Rückgabe: ``ziel``."""
    archiv, ziel = os.path.abspath(archiv), os.path.abspath(ziel)
    name, endung = os.path.basename(archiv), os.path.splitext(archiv)[1].lower()
    os.makedirs(ziel, exist_ok=True)
    if endung == ".zip":
        try:
            with zipfile.ZipFile(archiv) as z:
                eintraege = [(i, _sicherer_name(i.filename)) for i in z.infolist() if not i.is_dir()]
                eintraege = [(i, n) for i, n in eintraege if n]
                if len(eintraege) > MAX_DATEIEN or sum(i.file_size for i, _n in eintraege) > MAX_BYTES:
                    raise AcFehler("%s is too large to unpack." % name)
                for i, n in eintraege:
                    pfad = os.path.join(ziel, *n.split("/"))
                    os.makedirs(os.path.dirname(pfad), exist_ok=True)
                    with z.open(i) as von, open(pfad, "wb") as nach:
                        shutil.copyfileobj(von, nach, 1 << 20)
        except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError) as e:
            raise AcFehler("%s cannot be unpacked: %s" % (name, e))
        return ziel
    tar = _tar_programm()
    if tar is None:
        raise AcFehler("%s cannot be unpacked on this computer. Unpack it yourself and choose the track folder." % name)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    muster = ["*.%s" % "".join("[%s%s]" % (c, c.upper()) if c.isalpha() else c for c in e[1:]) for e in NUTZDATEIEN]
    befehl = [tar, "-xf", archiv, "-C", ziel] + [x for m in muster for x in ("--include", m)]
    try:
        r = subprocess.run(befehl, capture_output=True, timeout=1800, creationflags=flags)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise AcFehler("%s cannot be unpacked: %s" % (name, e))
    gefunden = any(os.path.splitext(f)[1].lower() in NUTZDATEIEN for _o, _u, dateien in os.walk(ziel) for f in dateien)
    if not gefunden:
        grund = r.stderr.decode("utf-8", "replace").strip().splitlines()
        raise AcFehler("%s cannot be unpacked on this computer%s. Unpack it yourself and choose the track folder." % (
            name, " (%s)" % grund[-1][:160] if grund else ""))
    return ziel


# =============================================================================== Ordner und Layouts
def _dateien(ordner: str) -> List[str]:
    try:
        return sorted(os.listdir(ordner))
    except OSError:
        return []


def _datei(ordner: str, *teile) -> Optional[str]:
    """Pfad einer vorhandenen Datei (Groß-/Kleinschreibung egal) oder None."""
    for t in teile:
        treffer = next((n for n in _dateien(ordner) if n.lower() == t.lower()), None)
        if treffer is None:
            return None
        ordner = os.path.join(ordner, treffer)
    return ordner if os.path.isfile(ordner) else None


def _kn5(ordner: str) -> List[str]:
    return [n for n in _dateien(ordner) if n.lower().endswith(".kn5") and os.path.isfile(os.path.join(ordner, n))]


def _eigene_strecke(ordner: str) -> bool:
    """Der Ordner enthält selbst Modelle, eine Modellliste oder Anzeigedaten."""
    return (any(re.fullmatch(r"models(_.+)?\.ini", n.lower()) for n in _dateien(ordner)) or bool(_kn5(ordner))
            or _datei(ordner, "ui", "ui_track.json") is not None)


def _ist_strecke(ordner: str) -> bool:
    if (_eigene_strecke(ordner) or _datei(ordner, "ai", "fast_lane.ai") is not None
            or _datei(ordner, "data", "surfaces.ini") is not None):
        return True
    # Sammlungen nur mit KI-Linien (<strecke>/<layout>/ai). Enthält der Unterordner selbst Modelle, ist er die Strecke und
    # dieser Ordner nur ihre Ablage: So liegen Downloads meistens im Archiv.
    return any(_datei(ordner, n, "ai", "fast_lane.ai") and not _eigene_strecke(os.path.join(ordner, n))
               for n in _dateien(ordner) if n.lower() not in _KEIN_LAYOUT and os.path.isdir(os.path.join(ordner, n)))


def _streckenordner(wurzel: str) -> List[str]:
    """Streckenordner unter ``wurzel`` (sie selbst zuerst); Autoordner und Layout-Unterordner zählen nicht."""
    aus, stapel = [], [(os.path.abspath(wurzel), 0)]
    while stapel:
        ordner, tiefe = stapel.pop(0)
        if _ist_strecke(ordner):
            aus.append(ordner)
            continue
        if tiefe < _MAX_TIEFE:
            stapel += [(os.path.join(ordner, n), tiefe + 1) for n in _dateien(ordner)
                       if n.lower() not in ("cars", "driver", "showroom", "objects3d", ".git", "__macosx")
                       and os.path.isdir(os.path.join(ordner, n))]
    return aus


def _layoutnamen(strecke: str) -> List[str]:
    namen = {}
    for n in _dateien(strecke):
        m = re.fullmatch(r"models_(.+)\.ini", n, re.IGNORECASE)
        if m:
            namen[m.group(1).lower()] = m.group(1)
    for n in _dateien(strecke):
        p = os.path.join(strecke, n)
        if n.lower() in _KEIN_LAYOUT or not os.path.isdir(p):
            continue
        if os.path.isdir(os.path.join(p, "ai")) or os.path.isdir(os.path.join(p, "data")):
            namen.setdefault(n.lower(), n)
    for ober in ("ui", "ai"):
        for n in _dateien(os.path.join(strecke, ober)):
            if _datei(strecke, ober, n, "ui_track.json" if ober == "ui" else "fast_lane.ai"):
                namen.setdefault(n.lower(), n)
    eigen = [namen[k] for k in sorted(namen)]
    haupt = _datei(strecke, "models.ini") or _datei(strecke, "ai", "fast_lane.ai") or _datei(strecke, "ui", "ui_track.json")
    return ([""] if haupt or not eigen else []) + eigen


def _modelle(strecke: str, layout: str) -> List[Modellteil]:
    ini = _datei(strecke, "models_%s.ini" % layout) if layout else None
    ini = ini or _datei(strecke, "models.ini")
    aus = []
    if ini:
        for name, werte in ini_lesen(ini):
            pfad = _datei(strecke, os.path.basename(werte.get("FILE", ""))) if name.startswith("MODEL") else None
            if pfad:
                def drei(k):
                    z = [_zahl(t) for t in re.split(r"[,;\s]+", werte.get(k, "").strip()) if t]
                    return tuple((z + [0.0, 0.0, 0.0])[:3])
                aus.append(Modellteil(pfad, drei("POSITION"), drei("ROTATION")))
    if aus:
        return aus
    eigen = _datei(strecke, "%s.kn5" % os.path.basename(strecke))
    namen = [os.path.basename(eigen)] if eigen else _kn5(strecke)
    return [Modellteil(os.path.join(strecke, n)) for n in namen]


def _layout(strecke: str, kennung: str, einziges: bool) -> Layout:
    def finden(ordner, datei):
        wege = [(kennung, ordner, datei), (ordner, kennung, datei)] if kennung else [(ordner, datei)]
        if kennung and (einziges or ordner == "data"):         # gemeinsame Dateien der Strecke
            wege.append((ordner, datei))
        return next((p for p in (_datei(strecke, *w) for w in wege) if p), None)
    ui = (_datei(strecke, "ui", kennung, "ui_track.json") if kennung else None) or (
        _datei(strecke, "ui", "ui_track.json") if not kennung or einziges else None)
    u = _ui_lesen(ui) if ui else {}
    modelle = _modelle(strecke, kennung)
    name = str(u.get("name") or "").strip()
    if not name:
        ordnername = os.path.basename(strecke)
        if ordnername.lower() in ("kn", "kn5", "track", "tracks", "src", "source") and modelle:
            ordnername = os.path.splitext(os.path.basename(modelle[0].datei))[0]
        name = (ordnername + (" " + kennung if kennung else "")).replace("_", " ").strip().title()
    boxen = int(_zahl(u.get("pitboxes"), 0))
    return Layout(strecke, kennung, name, _laenge(u.get("length")), str(u.get("author") or "").strip(),
                  str(u.get("country") or "").strip(), boxen or None,
                  finden("ai", "fast_lane.ai") or finden("ai", "fast_lane.aip"), finden("ai", "pit_lane.ai"),
                  finden("data", "drs_zones.ini"), finden("data", "surfaces.ini"), modelle)


def layouts(pfad: str) -> List[Layout]:
    """Alle Layouts unter einem Ordner (oder zu einer ``.kn5``-/``.ai``-Datei), das passendste zuerst.

    Wählt der Nutzer den Unterordner eines Layouts, steht dieses Layout vorn."""
    pfad = os.path.abspath(pfad)
    if not os.path.exists(pfad):
        raise AcFehler("Not found: %s" % pfad)
    vorn, nur_modell = None, None
    ordner = pfad
    if os.path.isfile(pfad):
        if pfad.lower().endswith(".kn5"):
            nur_modell = pfad
        ordner = os.path.dirname(pfad)
    # Unterordner eines Layouts (…/<layout>/ai, …/<layout>/data, …/<layout>): zum Streckenordner hochgehen
    if os.path.basename(ordner).lower() in ("ai", "data"):
        ordner = os.path.dirname(ordner)
    ober = os.path.dirname(ordner)
    if not _kn5(ordner) and _datei(ober, "models_%s.ini" % os.path.basename(ordner)):
        vorn, ordner = os.path.basename(ordner).lower(), ober
    aus = []
    for strecke in _streckenordner(ordner):
        namen = _layoutnamen(strecke)
        aus += [_layout(strecke, n, len(namen) == 1) for n in namen]
    aus = [a for a in aus if a.ki_linie or a.modelle]
    if not aus:
        raise AcFehler("No Assetto Corsa track found in %s. Choose the track folder (content/tracks/<name>), the "
                       "downloaded archive or the .kn5 file." % (os.path.basename(pfad) or pfad))
    if nur_modell and not any(m.datei.lower() == nur_modell.lower() for a in aus for m in a.modelle):
        aus[0].modelle = [Modellteil(nur_modell)]
    aus.sort(key=lambda a: (a.kennung.lower() != vorn if vorn else False, a.ki_linie is None))
    return aus


def layout_waehlen(pfad: str, kennung: Optional[str] = None, ordner: Optional[str] = None) -> Layout:
    """Layout nach Kennung (und Streckenordner bei mehreren Strecken); ohne Angabe das erste."""
    alle = layouts(pfad)
    for a in alle:
        if (kennung is None or a.kennung.lower() == kennung.lower()) and (
                ordner is None or os.path.normcase(a.ordner) == os.path.normcase(os.path.abspath(ordner))):
            return a
    raise AcFehler("Layout %s not found (available: %s)." % (kennung, ", ".join(a.kennung or "main" for a in alle)))


# =============================================================================== KI-Linie, DRS, Oberflächen
def _ki_bytes(pfad: str) -> bytes:
    if pfad.lower().endswith(".aip"):                 # Paket mehrerer Linien: die erste fast_lane
        try:
            with zipfile.ZipFile(pfad) as z:
                namen = sorted(n for n in z.namelist() if n.lower().endswith(".ai"))
                namen.sort(key=lambda n: os.path.basename(n).lower() != "fast_lane.ai")
                if not namen or z.getinfo(namen[0]).file_size > 512 * 1024 * 1024:
                    raise AcFehler("%s contains no AI line." % os.path.basename(pfad))
                return z.read(namen[0])
        except (zipfile.BadZipFile, OSError) as e:
            raise AcFehler("%s cannot be read: %s" % (os.path.basename(pfad), e))
    try:
        with open(pfad, "rb") as f:
            return f.read()
    except OSError as e:
        raise AcFehler("%s cannot be read: %s" % (os.path.basename(pfad), e))


def ki_linie(pfad: str) -> KiLinie:
    """``fast_lane.ai``/``pit_lane.ai`` lesen (Version 7; Version −1 alter Mods ohne Randabstände)."""
    b, name = _ki_bytes(pfad), os.path.basename(pfad)
    try:
        version, n = struct.unpack_from("<2i", b, 0)
        if not 4 <= n <= 5_000_000:
            raise AcFehler("%s contains no usable line (%d points)." % (name, n))
        if version == -1:                             # Punkt, Radius, Neigung
            p = np.frombuffer(b, "<f4", 5 * n, 8).reshape(n, 5)[:, :3].astype(float)
            return _ki_bereinigt(p, None, None, pfad)
        if version != 7:
            raise AcFehler("%s has the unknown version %d." % (name, version))
        art = np.dtype([("p", "<f4", 3), ("weg", "<f4"), ("nummer", "<i4")])
        p = np.frombuffer(b, art, n, 16)["p"].astype(float)
        o = 16 + 20 * n
        m = struct.unpack_from("<i", b, o)[0] if len(b) >= o + 4 else 0
        if m != n or len(b) < o + 4 + 72 * m:
            return _ki_bereinigt(p, None, None, pfad)
        zusatz = np.frombuffer(b, "<f4", 18 * m, o + 4).reshape(m, 18)
        return _ki_bereinigt(p, zusatz[:, 5].astype(float), zusatz[:, 6].astype(float), pfad)
    except (struct.error, ValueError) as e:
        if isinstance(e, AcFehler):
            raise
        raise AcFehler("%s cannot be read, the file is damaged." % name)


def _ki_bereinigt(p, links, rechts, pfad) -> KiLinie:
    ok = np.isfinite(p).all(axis=1) & (np.abs(p) < 1e6).all(axis=1)
    if ok.sum() < 4:
        raise AcFehler("%s contains no usable line (%d points)." % (os.path.basename(pfad), int(ok.sum())))
    if links is not None:
        links, rechts = np.nan_to_num(links[ok]), np.nan_to_num(rechts[ok])
        if np.median(links + rechts) < 2.0:           # nicht gespeichert (Boxenlinie der Nordschleife: überall 0)
            links = rechts = None
    return KiLinie(p[ok], links, rechts, pfad)


def drs_zonen(pfad: str) -> List[Tuple[float, float, float]]:
    """(Erkennung, Beginn, Ende) je Zone als Anteil der Runde ab der Ziellinie."""
    aus = []
    for name, w in ini_lesen(pfad):
        if name.startswith("ZONE") and "START" in w and "END" in w:
            a, e = _zahl(w["START"], -1.0), _zahl(w["END"], -1.0)
            if 0.0 <= a <= 1.0 and 0.0 <= e <= 1.0 and a != e:
                aus.append((_zahl(w.get("DETECTION"), a) % 1.0, a % 1.0, e % 1.0))
    return aus


@dataclass(frozen=True)
class Oberflaeche:
    schluessel: str
    gueltig: bool = True                     # zählt zur Strecke (IS_VALID_TRACK)
    box: bool = False                        # Boxengasse (IS_PITLANE)
    reibung: float = 1.0
    klang: str = ""


#: Oberflächen, die Assetto Corsa selbst mitbringt (gelten, wenn ``surfaces.ini`` der Strecke sie nicht nennt)
EINGEBAUT = (Oberflaeche("ROAD"), Oberflaeche("KERB", True, False, 0.92, "kerb.wav"),
             Oberflaeche("GRASS", False, False, 0.6, "grass.wav"), Oberflaeche("SAND", False, False, 0.55, "sand.wav"),
             Oberflaeche("PIT", True, True), Oberflaeche("WALL", False))


def oberflaechen(pfad: Optional[str]) -> List[Oberflaeche]:
    """Oberflächen aus ``surfaces.ini`` plus die eingebauten, längste Schlüssel zuerst (Suche nach dem Namensanfang)."""
    aus: Dict[str, Oberflaeche] = {}
    if pfad:
        for name, w in ini_lesen(pfad):
            if name.startswith("SURFACE") and w.get("KEY"):
                k = w["KEY"].upper()
                aus.setdefault(k, Oberflaeche(k, _zahl(w.get("IS_VALID_TRACK"), 1.0) > 0, _zahl(w.get("IS_PITLANE")) > 0,
                                              _zahl(w.get("FRICTION"), 1.0), w.get("WAV", "").lower()))
    for o in EINGEBAUT:
        aus.setdefault(o.schluessel, o)
    return sorted(aus.values(), key=lambda o: (-len(o.schluessel), o.schluessel))
