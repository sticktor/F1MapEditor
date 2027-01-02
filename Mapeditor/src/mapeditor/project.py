"""Verlustfreie Rohdefinition und versionierter Projektordner."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
from .i18n import tr
from .paths import writable_path


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def atomic_write(path: Path, data: bytes):
    """Ersetzt eine Datei erst nach vollständigem Schreiben auf demselben Datenträger."""
    path = writable_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".mapeditor-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def encoded(data):
    return (json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")


#: Merkstelle im Manifest: Startplätze folgen dem Raster (24/26). Alte Projekte speicherten „anzahl: 22“ aus der
#: Beispielvorlage; sie werden beim ersten Öffnen einmal umgestellt (Nutzer 3.12.2026). Eine danach bewusst gesetzte
#: Zahl bleibt, weil die Merkstelle dann im Manifest steht.
GRID_MARK = "startplaetze_nach_raster"
OLD_GRID_COUNT = 22
#: Anteil der Randsteinbreite, den Ideallinie und KI neuer Projekte nutzen (Issue #8, I8-6: die Spielstrecken lassen
#: die KI auf den Randstein, mit 0,5 im Spiel getestet 29.11.2026; 1,0 wurde rechnerisch wieder langsamer).
#: Ältere Projekte ohne Wert behalten 0 (Werkzeugkasten-Vorgabe, Bauten bitgleich).
KI_RANDSTEIN_NEU = 0.5


#: Entwurfsordner (Modelle eines Imports vor dem ersten Speichern) werden nach so vielen Tagen aufgeräumt
ENTWURF_TAGE = 3


def entwurf_wurzel():
    return Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "Mapeditor" / "entwuerfe"


def entwurf_anlegen():
    """Neuer Ordner für die Dateien eines ungespeicherten Entwurfs; räumt dabei vergessene Entwürfe weg."""
    from .wiederherstellung import entwurfsordner
    wurzel = entwurf_wurzel()
    wurzel.mkdir(parents=True, exist_ok=True)
    gebraucht = entwurfsordner()
    for alt in wurzel.iterdir():
        try:
            if alt.is_dir() and time.time() - alt.stat().st_mtime > ENTWURF_TAGE * 86400 and str(alt.resolve()) not in gebraucht:
                shutil.rmtree(alt, ignore_errors=True)
        except OSError:
            pass
    return Path(tempfile.mkdtemp(prefix="entwurf_", dir=wurzel))


def entwurf_loeschen(ordner):
    """Entwurfsordner entfernen (nur unterhalb von ``entwurf_wurzel``)."""
    if ordner and entwurf_wurzel().resolve() in Path(ordner).resolve().parents:
        shutil.rmtree(ordner, ignore_errors=True)


#: Werte, die der Editor jeder neuen Strecke mitgibt. Sie zählen nicht als eigene Werte (``uebersicht_ui.eigene_werte``)
NEUE_STRECKE = {"mittellinie": {"hoehe_monoton": True},   # formtreue Höhe (I8-7)
                "boxengasse": {"aktiv": True},            # UX E11: jedes Grundpaket braucht eine Boxengasse (sonst BO-00)
                "ideallinie": {"randstein_nutzen": KI_RANDSTEIN_NEU}}


class Project:
    def __init__(self, raw=None, manifest=None, folder=None, source=None, entwurf=None):
        self.raw = copy.deepcopy(raw if raw is not None else {
            "name": tr("New track"), **NEUE_STRECKE,
            "mittellinie": {"art": "kontrollpunkte", "punkte": [], **NEUE_STRECKE["mittellinie"]}})
        self.manifest = copy.deepcopy(manifest if manifest is not None else {
            "schema": 1, "definition": "definition.json", "runde_geschlossen": False,
            "thema": "dunkel", "versatz": [0, 0, 0]})
        self.folder = Path(folder) if folder else None
        self.source = Path(source) if source else None
        #: Ordner eines ungespeicherten Entwurfs mit schon vorhandenen Dateien (``modelle/`` eines Imports); Speichern
        #: übernimmt sie ins Projekt
        self.entwurf = Path(entwurf) if entwurf else None
        self.readonly = self.manifest.get("schema", 1) != 1
        self.playtests = []
        if self.folder and (self.folder / "spieltests.json").exists():
            data = read_json(self.folder / "spieltests.json")
            if not isinstance(data, list) or any(not isinstance(entry, dict) for entry in data):
                raise ValueError(tr("Invalid playtest log."))
            self.playtests = data
        # Umgebung (Bäume, Gebäude …): ``umgebung.json`` neben der Definition; None = keine Datei. Eine nicht lesbare
        # Datei bleibt unberührt (``umgebung_fehler``): der Editor öffnet das Projekt, bearbeitet sie aber nicht.
        self.umgebung = None
        self.umgebung_fehler = None
        self._umgebung_geschrieben = set()
        self._load_umgebung()
        # Bildvorlage (Nachzeichnen): Bilddaten (PNG-Bytes) neben der Definition; Lage, Maßstab und Stützpunkte stehen
        # im Manifest unter ``bildvorlage`` (Teil des Rückgängig-Verlaufs), die Bytes nicht.
        self.bildvorlage_daten = None
        self._load_bildvorlage()
        self.grid_migrated = self._migrate_grid()

    def _migrate_grid(self):
        """Gespeichertes Projekt ohne Merkstelle mit ``startaufstellung.anzahl`` 22: Zahl entfernen, die Plätze folgen
        dann dem Raster des Baus. Neue Entwürfe und einzeln geöffnete Definitionen (Beispiele) bleiben, wie sie sind,
        und bekommen nur die Merkstelle. Gibt True zurück, wenn umgestellt wurde (Projekt dann ungespeichert)."""
        if self.readonly or GRID_MARK in self.manifest:
            return False
        umgestellt = False
        aufstellung = self.raw.get("startaufstellung")
        if (self.folder is not None and isinstance(aufstellung, dict)
                and aufstellung.get("anzahl") == OLD_GRID_COUNT and not isinstance(aufstellung.get("anzahl"), bool)):
            del aufstellung["anzahl"]
            umgestellt = True
        self.manifest[GRID_MARK] = True
        return umgestellt

    def bildvorlage_path(self, folder=None):
        """Pfad des Bilds der Bildvorlage im Projektordner oder None (keine Vorlage oder ungültiger Name)."""
        vorlage = self.manifest.get("bildvorlage")
        if not isinstance(vorlage, dict):
            return None
        folder = Path(folder or self.folder or "")
        relative = Path(str(vorlage.get("datei") or "bildvorlage.png"))
        target = (folder / relative).resolve()
        if relative.is_absolute() or folder.resolve() not in target.parents or target.suffix.lower() != ".png":
            return None
        return target

    def _load_bildvorlage(self):
        path = self.bildvorlage_path() if self.folder else None
        if path is not None and path.is_file():
            self.bildvorlage_daten = path.read_bytes()

    def umgebung_path(self, folder=None):
        """Pfad der Umgebungsdatei (``projekt.json`` → ``umgebung``, sonst ``umgebung.json``) im Projektordner."""
        folder = Path(folder or self.folder or "")
        name = self.manifest.get("umgebung")
        relative = Path(name if isinstance(name, str) and name else "umgebung.json")
        target = (folder / relative).resolve()
        if relative.is_absolute() or folder.resolve() not in target.parents or target.name in (
                "projekt.json", "spieltests.json", self.manifest.get("definition", "definition.json")):
            return folder / "umgebung.json"
        return target

    def _load_umgebung(self):
        if not self.folder:
            return
        path = self.umgebung_path()
        if not path.is_file():
            return
        from .adapter import umgebung_laden
        try:
            self.umgebung = umgebung_laden(path)
        except ValueError as error:
            self.umgebung_fehler = str(error)

    @property
    def basis(self):
        return self.folder or self.entwurf or (self.source.parent if self.source else Path.cwd())

    @property
    def modellbasis(self):
        """Ordner, in dem ``modelle/`` der eigenen 3D-Modelle liegt (Projekt- oder Entwurfsordner), sonst None."""
        return self.folder or self.entwurf

    def beilagen(self):
        """Dateien neben der Definition, die zum Projekt gehören (relativ zu ``basis``): eigene Modelle, Flagge, Ladebilder.
        „Speichern unter“ nimmt sie mit (bis 22.12.2026 blieben sie im alten Ordner)."""
        basis = Path(self.basis)
        if not (self.folder or self.entwurf or self.source):
            return []
        modelle = basis / "modelle"
        namen = [p.relative_to(basis) for p in sorted(modelle.glob("*")) if p.is_file()] if (
            modelle / "modelle.json").is_file() else []
        bauen = self.manifest.get("bauen") if isinstance(self.manifest.get("bauen"), dict) else {}
        bilder = self.manifest.get("loading_images") if isinstance(self.manifest.get("loading_images"), dict) else {}
        for wert in [bauen.get("flagge"), *bilder.values()]:
            rel = Path(str(wert)) if wert else None
            if rel is not None and not rel.is_absolute() and ".." not in rel.parts and (basis / rel).is_file():
                namen.append(rel)
        return list(dict.fromkeys(namen))

    def _beilagen_uebernehmen(self, ziel):
        basis = Path(self.basis).resolve()
        if basis == Path(ziel).resolve():
            return
        geschuetzt = {"projekt.json", "definition.json", "spieltests.json", "umgebung.json"}
        for rel in self.beilagen():
            if len(rel.parts) == 1 and rel.name.lower() in geschuetzt:
                continue
            neu = writable_path(Path(ziel) / rel)
            neu.parent.mkdir(parents=True, exist_ok=True)
            tmp = neu.with_name(neu.name + ".tmp")
            shutil.copyfile(basis / rel, tmp)
            os.replace(tmp, neu)

    @property
    def closed(self):
        return self.manifest.get("runde_geschlossen", True)

    @classmethod
    def open(cls, path):
        path = Path(path).resolve()
        if path.is_dir():
            path = path / "projekt.json"
        data = read_json(path)
        if path.name == "projekt.json" or ("schema" in data and "definition" in data):
            definition = cls.definition_path(path.parent, data)
            return cls(read_json(definition), data, path.parent, definition)
        if not isinstance(data, dict) or not isinstance(data.get("mittellinie"), dict):
            raise ValueError(tr("No track definition: mittellinie is missing."))
        return cls(data, {"schema": 1, "definition": "definition.json",
                          "runde_geschlossen": True, "thema": "dunkel", "versatz": [0, 0, 0]}, source=path)

    @staticmethod
    def definition_path(folder, manifest):
        relative = Path(manifest.get("definition", "definition.json"))
        target = (folder / relative).resolve()
        if relative.is_absolute() or folder.resolve() not in target.parents or target.name == "projekt.json":
            raise ValueError(tr("Definition path must be inside the project folder."))
        return target

    def save(self, folder=None):
        if self.readonly:
            raise ValueError(tr("Unknown project version: opened read-only."))
        target = writable_path(folder or self.folder or "")
        if folder is None and self.folder is None:
            raise ValueError(tr("Please choose a project folder."))
        definition = self.definition_path(target, self.manifest)
        writable_path(definition)
        writable_path(target / "projekt.json")
        writable_path(target / "spieltests.json")
        if definition.name == "spieltests.json":
            raise ValueError(tr("Definition path collides with the playtest log."))
        new_definition, new_manifest = encoded(self.raw), encoded(self.manifest)
        # Externe CSV-Quellen bleiben unverändert; relative Beilagen werden mitgenommen.
        ml = self.raw.get("mittellinie", {})
        if ml.get("art") == "csv":
            rel = Path(ml["datei"])
            if rel.is_absolute() or ".." in rel.parts:
                raise ValueError(tr("First place the CSV as a relative attachment in the source folder."))
            original = (self.basis / rel).resolve()
            destination = (target / rel).resolve()
            if target not in destination.parents:
                raise ValueError(tr("CSV target must be inside the project folder."))
            if destination in (definition, target / "projekt.json", target / "spieltests.json"):
                raise ValueError(tr("CSV attachment collides with a project file."))
            if original != destination:
                atomic_write(destination, original.read_bytes())
        manifest_path = target / "projekt.json"
        umgebung_datei = self.umgebung_path(target)
        write_umgebung = self.umgebung is not None and not self.umgebung_fehler
        # Eine selbst geschriebene Umgebungsdatei, die inzwischen rückgängig gemacht wurde, nicht stehen lassen.
        remove_umgebung = self.umgebung is None and umgebung_datei in self._umgebung_geschrieben
        bild_datei = self.bildvorlage_path(target) if self.bildvorlage_daten else None
        if bild_datei in (definition, manifest_path, target / "spieltests.json", umgebung_datei):
            bild_datei = None
        old = {p: p.read_bytes() if p.exists() else None
               for p in (definition, manifest_path, target / "spieltests.json", umgebung_datei, bild_datei) if p}
        self._beilagen_uebernehmen(target)
        try:
            if bild_datei is not None and old.get(bild_datei) != self.bildvorlage_daten:
                atomic_write(bild_datei, self.bildvorlage_daten)
            atomic_write(definition, new_definition)
            atomic_write(manifest_path, new_manifest)
            if self.playtests or (target / "spieltests.json").exists():
                atomic_write(target / "spieltests.json", encoded(self.playtests))
            if write_umgebung:
                from .adapter import umgebung_speichern
                umgebung_speichern(self.umgebung, umgebung_datei)
                self._umgebung_geschrieben.add(umgebung_datei)
            elif remove_umgebung:
                umgebung_datei.unlink(missing_ok=True)
                self._umgebung_geschrieben.discard(umgebung_datei)
        except OSError:
            for path, content in old.items():
                if content is None:
                    path.unlink(missing_ok=True)
                else:
                    atomic_write(path, content)
            raise
        self.folder, self.source = target, definition
        if self.entwurf is not None:
            entwurf_loeschen(self.entwurf)
            self.entwurf = None

    def save_playtests(self):
        if self.readonly or not self.folder:
            raise ValueError(tr("Playtests need a saved, writable project."))
        atomic_write(self.folder / "spieltests.json", encoded(self.playtests))


def point_xyz(point):
    if isinstance(point, dict):
        return float(point["x"]), float(point.get("y", point.get("hoehe", 0))), float(point["z"])
    return float(point[0]), float(point[2]) if len(point) > 2 else 0.0, float(point[1])


def set_point(point, x=None, y=None, z=None):
    """Behält Listenform, Höhenalias und unbekannte Punktattribute bei."""
    result = copy.deepcopy(point)
    if isinstance(result, dict):
        for key, value in (("x", x), ("z", z), ("y" if "y" in result or "hoehe" not in result else "hoehe", y)):
            if value is not None:
                result[key] = value
    else:
        if x is not None:
            result[0] = x
        if z is not None:
            result[1] = z
        if y is not None:
            if len(result) == 2:
                result.append(y)
            else:
                result[2] = y
    return result


def shifted_point(point, x, z):
    """Schnelle Entwurfskopie mit neuem x/z (flach; nur für Gesten-Vorschau, nicht zum Speichern)."""
    if isinstance(point, dict):
        result = dict(point)
        result["x"], result["z"] = x, z
        return result
    result = list(point)
    result[0], result[1] = x, z
    return result
