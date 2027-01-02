"""Ungespeicherte Arbeit nach einem Absturz oder Stromausfall zurückholen (2.1.2027, zweiter Erstnutzer-Test, Befunde 2 und 3).

Jede Minute schreibt der Editor ungespeicherte Änderungen in eine Sicherung: bei einem gespeicherten Projekt neben die Definition (``NAME``), bei
einer nie gespeicherten Strecke nach ``%LOCALAPPDATA%\\Mapeditor\\wiederherstellung``. Speichern, Verwerfen und normales Beenden löschen sie. Liegt noch
eine da, endete der Editor unerwartet: Er bietet sie beim nächsten Start und beim Öffnen des Projekts an.

Ein zweiter Editor soll nicht die Arbeit des noch laufenden ersten anbieten. Jede Sitzung hält deshalb eine Sperrdatei, ihr Name steht in der
Sicherung. Windows gibt die Sperre frei, sobald der Prozess endet, wie auch immer.
"""

from __future__ import annotations

import datetime
import json
import os
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QLockFile

NAME = ".mapeditor_wiederherstellung.json"
#: 2 (2.1.2027): Sitzung, Manifest und Entwurfsordner gehören dazu. Ältere Dateien blieben auch nach „Verwerfen“ liegen; beim Start zählen sie nicht.
FASSUNG = 2


def ordner() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "Mapeditor" / "wiederherstellung"


def _sperre(kennung) -> QLockFile:
    sperre = QLockFile(str(ordner() / f"{kennung}.lock"))
    sperre.setStaleLockTime(0)              # nie nach Alter, nur wenn der Prozess nicht mehr läuft
    return sperre


def laeuft(kennung) -> bool:
    """Läuft die Sitzung noch, die diese Sicherung geschrieben hat?"""
    if not kennung or not (ordner() / f"{kennung}.lock").exists():
        return False
    sperre = _sperre(kennung)
    if sperre.tryLock(0):
        sperre.unlock()
        return False
    return True


class Sitzung:
    """Ein laufendes Editorfenster: Name für seine Sicherungen und die Sperre dazu (angelegt mit der ersten Sicherung)."""

    def __init__(self):
        self.kennung = f"{datetime.datetime.now():%Y%m%d_%H%M%S}_{os.getpid()}_{uuid.uuid4().hex[:6]}"
        self._sperre = None
        self._bild = None

    @property
    def entwurf(self) -> Path:
        """Sicherung der nie gespeicherten Strecke dieses Fensters."""
        return ordner() / f"entwurf_{self.kennung}.json"

    def schreiben(self, pfad: Path, project) -> None:
        """Stand des Projekts sichern; die Datei steht auch nach einem Stromausfall vollständig auf der Platte (``atomic_write``)."""
        from .project import atomic_write
        ordner().mkdir(parents=True, exist_ok=True)
        if self._sperre is None:
            self._sperre = _sperre(self.kennung)
            self._sperre.tryLock(0)
        daten = {"fassung": FASSUNG, "sitzung": self.kennung, "zeit": datetime.datetime.now().isoformat(timespec="seconds"),
                 "raw": project.raw, "manifest": project.manifest, "umgebung": project.umgebung}
        if project.folder is None:
            daten["entwurf"] = str(project.entwurf) if project.entwurf else None          # Modelle eines Imports
            daten["quelle"] = str(project.source) if project.source else None
            bild = project.bildvorlage_daten                                               # Bild zum Nachzeichnen
            if bild and bild != self._bild:
                atomic_write(pfad.with_suffix(".png"), bild)
                self._bild = bild
        atomic_write(pfad, (json.dumps(daten, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))

    def beenden(self) -> None:
        if self._sperre is not None:
            self._sperre.unlock()
            self._sperre = None


def lesen(pfad: Path):
    """Inhalt einer Sicherung oder None (fehlt, unlesbar, ohne Strecke)."""
    try:
        daten = json.loads(Path(pfad).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return daten if isinstance(daten, dict) and isinstance(daten.get("raw"), dict) else None


def loeschen(pfad: Path) -> None:
    for datei in (Path(pfad), Path(pfad).with_suffix(".png")) if Path(pfad).name != NAME else (Path(pfad),):
        try:
            datei.unlink(missing_ok=True)
        except OSError:
            pass


def zeit_text(daten) -> str:
    """Zeitpunkt der Sicherung: heute nur die Uhrzeit, sonst mit Datum in der Schreibweise der Sprache."""
    from .i18n import datum
    try:
        zeit = datetime.datetime.fromisoformat(str(daten.get("zeit")))
    except ValueError:
        return "?"
    return zeit.strftime("%H:%M") if zeit.date() == datetime.date.today() else datum(zeit)


@dataclass
class Fund:
    """Sicherung einer beendeten Sitzung; ``projekt``: Ordner, None bei einer nie gespeicherten Strecke."""
    pfad: Path
    daten: dict
    projekt: Path | None = None

    @property
    def name(self) -> str:
        return str(self.daten["raw"].get("name") or (self.projekt.name if self.projekt else ""))


def liegengeblieben(projekte=()) -> list[Fund]:
    """Sicherungen beendeter Sitzungen, neueste zuerst: nie gespeicherte Strecken und Projekte aus ``projekte`` (Ordner)."""
    stellen = [(p, None) for p in ordner().glob("entwurf_*.json")] + [(Path(p) / NAME, Path(p)) for p in projekte]
    funde = []
    for pfad, projekt in stellen:
        daten = lesen(pfad)
        if daten and daten.get("fassung") == FASSUNG and not laeuft(daten.get("sitzung")):
            funde.append(Fund(pfad, daten, projekt))
    return sorted(funde, key=lambda f: str(f.daten.get("zeit")), reverse=True)


def entwurfsordner() -> set:
    """Ordner mit Modellen, die eine Sicherung noch braucht (``project.entwurf_anlegen`` räumt sie dann nicht weg)."""
    return {str(Path(d["entwurf"]).resolve()) for p in ordner().glob("entwurf_*.json") if (d := lesen(p)) and d.get("entwurf")}


def aufraeumen() -> None:
    """Sperrdateien beendeter Sitzungen entfernen."""
    for datei in ordner().glob("*.lock"):
        laeuft(datei.stem)                  # eine verwaiste Sperre verschwindet beim Prüfen
