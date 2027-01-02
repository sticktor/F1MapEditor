"""Trägerpaket (Portimão-Mod) einrichten: prüfen, ablegen, im Downloads-Ordner finden. Keine Oberfläche.

Der Mod liegt hinter einem Login (Overtake); der Editor lädt ihn nie selbst und fragt nie nach Zugangsdaten. Er hilft
nur beim Weg danach: die heruntergeladene ZIP erkennen, prüfen und an einen festen Ort pro Nutzer legen.
"""

import json
import os
from pathlib import Path
import shutil
import zipfile

from .i18n import N_, meldung, tr

#: Download-Seite des Mods (öffnet im Standardbrowser des Nutzers)
CARRIER_URL = "https://www.overtake.gg/downloads/algarve-international-circuit-portimao-for-f1-25.87333/"
CARRIER_CODE = "portimao"
#: Mod-Versionen, mit denen der Bau getestet ist (1.0.2 empfohlen: behebt den AMD-Absturz)
SUPPORTED = ("1.0.0", "1.0.2")
RECOMMENDED = "1.0.2"
#: Der Mod ist rund 2,9 GB groß; kleinere ZIPs kommen als Träger nicht in Frage
MIN_SIZE = 300_000_000
SETTING = "traeger/pfad"


def carrier_folder():
    """Feste Ablage pro Nutzer (``%LOCALAPPDATA%\\Mapeditor\\traeger``); ``MAPEDITOR_TRAEGER`` überschreibt sie."""
    override = os.environ.get("MAPEDITOR_TRAEGER")
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".local" / "share") / "Mapeditor" / "traeger"


def carrier_target(version=RECOMMENDED):
    """Dateiname in der Ablage: ``portimao_<Version>.zip``."""
    return carrier_folder() / f"{CARRIER_CODE}_{version}.zip"


#: Spielstrecken, die der Editor als Träger aus dem eigenen Spiel bauen kann (``paket_tool.py spieltraeger``); Name im Menü.
#: Nur Strecken, die im Basistest (1.12.2026, ego-werkzeuge/ergebnisse/basistest_traeger.md) im Grand Prix bis in die
#: Garage geladen haben und deren Welt dabei stimmig aussah; Reihenfolge wie im Kalender.
#: Im Spiel getestete Grundpakete (Basistest 1./2.12.2026: alle Kalenderstrecken außer Monaco laden, Welt geprüft)
GAME_CARRIERS = {"melbourne": "Melbourne", "shanghai": "Shanghai", "suzuka": "Suzuka", "bahrain": "Bahrain",
                 "jeddah": N_("Jeddah"), "miami": "Miami", "imola": "Imola", "catalunya": "Barcelona",
                 "montreal": "Montreal", "austria": "Spielberg", "silverstone": "Silverstone",
                 "spa_francorchamps": "Spa-Francorchamps", "hungaroring": "Hungaroring", "zandvoort": "Zandvoort",
                 "monza": "Monza", "madrid": "Madrid", "baku": "Baku", "singapore": N_("Singapore"), "texas": "Austin",
                 "mexico": N_("Mexico City"), "brazil": "Interlagos", "las_vegas": "Las Vegas", "losail": "Lusail",
                 "abu_dhabi": "Abu Dhabi", "austria_reverse": "Spielberg (reverse)",
                 "silverstone_reverse": "Silverstone (reverse)", "zandvoort_reverse": "Zandvoort (reverse)"}


def game_carrier_target(track):
    """Ablage eines Trägers aus dem eigenen Spiel: ``<Strecke>_aus_spiel.zip`` (enthält Spieldaten, nie weitergeben)."""
    return carrier_folder() / f"{track}_aus_spiel.zip"


def game_carriers_available(toolkit):
    """Kann der Werkzeugkasten Träger aus dem Spiel bauen? (Im öffentlichen Programm vorerst zurückgehalten.)"""
    return bool(toolkit) and (Path(toolkit) / "strecke" / "spieltraeger.py").is_file()


def portimao_carrier(settings=None, toolkit=None):
    """Ein eingerichteter Portimão-Mod (Menübilder und Flaggen für Träger aus dem Spiel) oder None."""
    candidates = [saved_carrier(settings) if settings is not None else None]
    candidates += [carrier_target(v) for v in reversed(SUPPORTED)]
    if toolkit:
        candidates.append(Path(toolkit) / "testausgabe" / "pakete" / "portimao_original_wiederhergestellt.zip")
    for path in candidates:
        if path and Path(path).is_file():
            info = inspect_carrier(path)
            if info["ok"] and not info.get("spiel"):
                return Path(path)
    return None


def downloads_folder():
    from PySide6.QtCore import QStandardPaths
    path = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
    return Path(path) if path else Path.home() / "Downloads"


def inspect_carrier(path):
    """ZIP prüfen, ohne sie zu entpacken (nur Inhaltsverzeichnis und ``manifest.json``).

    Rückgabe: ``{"ok", "problem", "version", "autor", "groesse", "unterstuetzt"}``; ``problem`` nennt den Grund."""
    path = Path(path)
    result = {"ok": False, "problem": "", "version": "", "autor": "", "groesse": 0, "unterstuetzt": False}
    try:
        result["groesse"] = path.stat().st_size
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            if "manifest.json" not in names:
                result["problem"] = tr("This ZIP has no manifest.json, so it is not a track mod.")
                return result
            manifest = json.loads(archive.read("manifest.json").decode("utf-8-sig"))
    except (OSError, zipfile.BadZipFile, ValueError, KeyError):
        result["problem"] = tr("This file is not a readable ZIP (still downloading, or damaged).")
        return result
    code = str(manifest.get("track_code", ""))
    result["version"] = str(manifest.get("version", ""))
    result["autor"] = str(manifest.get("author_name", ""))
    erp = manifest.get("erp")
    spiel = str((manifest.get("mapeditor") or {}).get("spieltraeger") or "")
    if spiel:                                         # Trägerpaket aus dem eigenen Spiel (game_carrier_target)
        result["spiel"] = spiel
        result["version"] = track_name(spiel)
        if spiel not in GAME_CARRIERS and spiel not in UNSUITABLE_GAME_CARRIERS:
            result["problem"] = tr("The base package was made from the game track “{code}”, which is not supported.", code=spiel)
        elif not erp or erp not in names:
            result["problem"] = tr("The mod is incomplete: the track file {erp} is missing.", erp=erp)
        else:
            result["ok"] = result["unterstuetzt"] = True
        return result
    if code != CARRIER_CODE:
        result["problem"] = tr("This mod contains the track “{code}”, but the Portimão mod is needed.", code=code or "?")
    elif not erp or erp not in names:
        result["problem"] = tr("The mod is incomplete: the track file {erp} is missing.", erp=erp or "?")
    elif result["groesse"] < MIN_SIZE:
        result["problem"] = tr("The file is much smaller than the Portimão mod (about 2.9 GB): the download is probably "
                               "not complete.")
    else:
        result["unterstuetzt"] = result["version"] in SUPPORTED
        if not result["unterstuetzt"]:
            result["problem"] = tr("Mod version {version} is not supported. Supported: {liste}.",
                                   version=result["version"] or "?", liste=", ".join(SUPPORTED))
        else:
            result["ok"] = True
    return result


def saved_carrier(settings):
    """Zuletzt eingerichteter Träger (App-Einstellung) oder None, wenn die Datei fehlt."""
    value = str(settings.value(SETTING, "") or "")
    return Path(value) if value and Path(value).is_file() else None


def remember_carrier(settings, path):
    settings.setValue(SETTING, str(path))


def find_candidates(folder, limit=8):
    """Fertig heruntergeladene Träger-ZIPs im Ordner, neueste zuerst: ``[(Pfad, Prüfergebnis)]``.

    Nur große ZIP-Dateien, nicht die mit begleitender ``.crdownload``/``.part``; nur ``inspect_carrier`` liest hinein."""
    folder = Path(folder)
    found = []
    try:
        entries = [p for p in folder.glob("*.zip") if p.is_file() and p.stat().st_size >= MIN_SIZE]
    except OSError:
        return []
    for path in sorted(entries, key=lambda p: p.stat().st_mtime, reverse=True)[:limit]:
        if any((path.parent / (path.name + suffix)).exists() for suffix in (".crdownload", ".part", ".tmp")):
            continue
        info = inspect_carrier(path)
        if info["version"] or info["ok"]:
            if str(path.name).lower().startswith("portimao") or info["ok"]:
                found.append((path, info))
    return found


def space_problem(target_folder, size):
    """Meldung, wenn im Zielordner nicht genug Platz für die Kopie ist, sonst None."""
    probe = Path(target_folder)
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    try:
        free = shutil.disk_usage(probe).free
    except OSError:
        return None
    required = int(size * 1.02) + 200_000_000
    if free < required:
        return tr("Not enough free space on {anchor}: {free:.1f} GB free, {required:.1f} GB needed.",
                  anchor=probe.anchor, free=free / 1e9, required=required / 1e9)
    return None


def copy_carrier(source, target, progress=None, cancelled=None, chunk=8 * 1024 * 1024):
    """Kopie über eine ``.part``-Datei; fertig erst nach vollständigem Schreiben. Die Quelle bleibt unberührt.

    ``progress(bytes)`` meldet den Stand, ``cancelled()`` bricht ab (dann bleibt nichts liegen). Rückgabe: True, wenn kopiert."""
    source, target = Path(source), Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    done = 0
    try:
        with open(source, "rb") as reader, open(part, "wb") as writer:
            while True:
                block = reader.read(chunk)
                if not block:
                    break
                if cancelled and cancelled():
                    raise InterruptedError
                writer.write(block)
                done += len(block)
                if progress:
                    progress(done)
        os.replace(part, target)
        return True
    except InterruptedError:
        part.unlink(missing_ok=True)
        return False
    except OSError:
        part.unlink(missing_ok=True)
        raise


# ---------------------------------------------------------------------------- Grundpaket wählen (1.12.2026)
# Das Grundpaket (der Träger) bestimmt Welt, Oberflächen, Licht, Garagen, Umland und KI-Fahrdaten einer Strecke
# (docs/traeger_andere.md, „Was der Träger noch bestimmt“). Gewählt wird es beim Anlegen eines Projekts und im
# Baudialog; gespeichert als ``bauen.grundpaket`` im Projekt: ``portimao`` (Mod), ``spiel:<strecke>`` (aus dem
# eigenen Spiel) oder ``datei`` (eine andere, von Hand gewählte ZIP).

PORTIMAO_KEY = "portimao"
FILE_KEY = "datei"
GAME_PREFIX = "spiel:"
BASE_SETTING = "traeger/grundpaket"

#: Vorschlag ohne eingerichteten Träger: am besten erprobt (Spieltests des Nutzers 30.11./1.12.2026)
DEFAULT_GAME_CARRIER = "silverstone"
#: Kalenderstrecken, die der Werkzeugkasten als Träger extrahieren kann, die aber noch nicht im Spiel getestet sind:
#: in der Auswahl sichtbar, nicht wählbar
PLANNED_GAME_CARRIERS = {}
#: Nur für die Strecke selbst (Monaco: keine freie Fläche): Ist nur wählbar, wenn das Projekt genau diese Strecke importiert
#: hat und der Bau das Original behält (Nutzer 25.12.2026). Für jede andere Strecke ungeeignet (4.12.2026); ihr Verlauf lässt sich
#: auch in ein anderes Grundpaket bauen (``ERSATZ_GRUNDPAKET``)
UNSUITABLE_GAME_CARRIERS = {"monaco": "Monaco"}
#: Grundpaket, das der Vorlagen-Dialog für den Verlauf einer ungeeigneten Strecke vorbelegt. Spieltest 4.12.2026
#: (ego-werkzeuge/ergebnisse/monaco_verlauf_test.md): in Silverstone sauber, in Baku Wasser über dem Hafenteil, in
#: Singapur Schlucht und Reste der eigenen Strecke
ERSATZ_GRUNDPAKET = {"monaco": "silverstone"}


#: Rückwärtsstrecken des Spiels heißen wie die normale Strecke mit dieser Endung
REVERSE = "_reverse"


def game_key(track):
    return GAME_PREFIX + track


def game_track(key):
    """``spiel:silverstone`` → ``silverstone``; sonst None."""
    key = str(key or "")
    return key[len(GAME_PREFIX):] if key.startswith(GAME_PREFIX) else None


def self_only(key):
    """Spielstrecke, deren Grundpaket nur für sie selbst taugt (``spiel:monaco`` → ``monaco``), sonst None."""
    track = game_track(key)
    return track if track in UNSUITABLE_GAME_CARRIERS else None


# --- Original behalten (24.12.2026, docs/original_1zu1.md) -------------------------------------------------------------
def original_state(raw, base):
    """Kann der Bau das Original behalten? Import und Grundpaket müssen dieselbe Spielstrecke sein: ``(Strecke, "")``;
    ``(None, Grund)``, wenn nur ein neuer Import fehlt; sonst ``(None, "")``."""
    info = (raw or {}).get("editor_import") or {}
    track = game_track(base)
    if info.get("art") != "spielstrecke" or not track or info.get("code") != track:
        return None, ""
    if not (info.get("original") or {}).get("stand") or info.get("drehung_grad") or float(info.get("massstab") or 1.0) != 1.0:
        return None, tr("To keep the original {track}, import the track again (Project → New from template).", track=base_label(base))
    return track, ""


def kept_original(raw, manifest, base=None):
    """Spielstrecke, deren Original der Bau behält (``bauen.original``, Standard an), sonst None."""
    settings = (manifest or {}).get("bauen") or {}
    if settings.get("original") is False:
        return None
    return original_state(raw, base or settings.get("grundpaket"))[0]


def other_direction(code):
    """Dieselbe Spielstrecke in Gegenrichtung (``zandvoort`` ↔ ``zandvoort_reverse``), wenn das Spiel sie hat und sie als
    Grundpaket taugt (dann bleibt auch dort das Original), sonst None."""
    if not code:
        return None
    other = code[:-len(REVERSE)] if code.endswith(REVERSE) else code + REVERSE
    return other if other in GAME_CARRIERS else None


def original_summary(status):
    """Ein Satz zum Vergleich mit dem Original (Antwortfeld ``original`` der Vorschau, ``adapter.kept_report``)."""
    from .ux import zahl                                  # erst hier: diese Datei bleibt sonst ohne Qt
    if not status:
        return tr("Everything you don't change stays exactly as in the game.")
    if not status.get("behalten"):
        return tr("The original can't be kept, the whole track is rebuilt: {reason} Buildings, trees and terrain come from the game "
                  "again.", reason=meldung(status.get("grund", "")))
    parts = []
    if status.get("gegenrichtung"):
        parts.append(tr("driving direction with racing line, AI and starting grid"))
    if status.get("start_verlegt"):
        parts.append(tr("start/finish line and starting grid"))
    if status.get("box_neu"):
        parts.append(tr("pit lane"))
    for key, name in (("verlauf", tr("track")), ("links", tr("left side")), ("rechts", tr("right side"))):
        spans = ["%s–%s" % (zahl(x["von"], 0), zahl(x["bis"], 0)) for x in status.get(key) or []]
        if spans:
            parts.append("%s %s m" % (name, ", ".join(spans[:4]) + (" …" if len(spans) > 4 else "")))
    if any(not x.startswith(("start_ziel", "boxengasse") if status.get("box_neu") else "start_ziel") for x in status.get("angaben") or []):
        parts.append(tr("race settings"))
    if not parts:
        return tr("Nothing changed so far: the build delivers the original track.")
    return tr("Rebuilt: {parts}. Everything else stays original.", parts=" · ".join(parts))


def track_name(track):
    """Name einer Spielstrecke in der Sprache der Oberfläche, überall derselbe (zweiter Erstnutzer-Test, Befund 23: „Singapore“ neben
    „Singapur“); Rückwärtsstrecken mit Zusatz (25.12.2026). Unbekannte Codes lesbar geschrieben."""
    track = str(track or "")
    if track.endswith(REVERSE):
        return tr("{track} (reverse)", track=track_name(track[:-len(REVERSE)]))
    name = GAME_CARRIERS.get(track) or PLANNED_GAME_CARRIERS.get(track) or UNSUITABLE_GAME_CARRIERS.get(track)
    return tr(name) if name else track.replace("_", " ").title()


def base_label(key):
    track = game_track(key)
    if track:
        return track_name(track)          # nur der Streckenname (Nutzer 2.12.2026)
    if key == PORTIMAO_KEY:
        return tr("Portimão mod (download)")
    return tr("Other base package file")


def base_tip(key):
    """Erklärtext (Tooltip und Infozeile) eines Grundpakets."""
    track = game_track(key)
    if track in PLANNED_GAME_CARRIERS:
        return tr("{track} can be extracted from the game, but has not been tested in the game as a base package yet. "
                  "Planned.", track=track_name(track))
    if track in UNSUITABLE_GAME_CARRIERS:
        return tr("Extracted from your own F1 25 game folder (read only). {track} has no free area for another track, so this base "
                  "package only works for {track} itself: whatever you don't change stays exactly as in the game.",
                  track=track_name(track))
    if track:
        return tr("Extracted from your own F1 25 game folder (read only): world, surfaces, kerbs, garages, lighting, "
                  "surroundings and AI driving data of {track}. Your track replaces the original layout inside its "
                  "free area of 2 × 2 km. No download, about 620 MB, takes about a minute once.",
                  track=track_name(track))
    if key == PORTIMAO_KEY:
        return tr("The Portimão mod for F1 25 (about 2.9 GB, free download with an Overtake account). Your track lies "
                  "in Portimão's world with its surfaces, red and white kerbs, garages and surroundings. The tested "
                  "standard; kerb colours, distance boards and the shared base package work fully here.")
    return tr("A base package ZIP chosen by hand (Folders → Base package).")


#: Grundpakete mit Wüste oder Sandboden ringsum (Basistest 1.12.2026, docs/welt_texturen.md); Las Vegas und Abu Dhabi sind Stadt und Küste
DESERT_BASES = ("bahrain", "losail", "jeddah")


def landscape_note(key, biome):
    """Hinweis, wenn die gewählte Landschaft nicht zum Umland des Grundpakets passt, sonst ``""`` (Nutzer 2.1.2027, zweiter
    Erstnutzer-Test, Befund 32: Wüste als Platte in grünen Feldern). Außerhalb des Baufelds liegt auch im Spiel das Land des Grundpakets."""
    track = game_track(key)
    if not key or key == FILE_KEY or biome not in ("standard", "wueste") or (biome == "wueste") == (track in DESERT_BASES):
        return ""
    name = track_name(track) if track else "Portimão"
    if biome == "wueste":
        return tr("Only your own 2 × 2 km area turns into desert. The land around it comes from the base package and stays as in {track}, in "
                  "the game too. For desert all around, choose {other} as the base package (Build → Build settings).",
                  track=name, other=track_name("bahrain"))
    return tr("Only your own 2 × 2 km area is green. The land around it comes from the base package and stays desert as in {track}, in the "
              "game too. For green all around, choose {other} as the base package (Build → Build settings).",
              track=name, other=track_name("silverstone"))


def base_differences(key):
    """Was bei einem Grundpaket aus dem Spiel anders ist als beim Portimão-Mod, als Punkte für die Infozeile (UX E9,
    2.12.2026); bisher stand es nur im Tooltip des Baudialogs. Leer für Portimão und eigene Dateien."""
    track = game_track(key)
    if not track or track not in GAME_CARRIERS:
        return ""
    return "\n".join([tr("Unlike the Portimão mod:"),
                      "• " + tr("kerbs and distance boards come from {track} (kerb colour may not apply)",
                                track=track_name(track)),
                      "• " + tr("no shared base package: every track add-on is about 0.5 to 0.9 GB")])


def base_choices(toolkit, own_track=None):
    """Auswahl für Projekt und Baudialog: ``[{key, label, enabled, tip}]`` (geplante Spielstrecken nicht wählbar). ``own_track``:
    importierte Spielstrecke, deren Grundpaket nur für sie selbst taugt (Monaco); nur dann ist es wählbar, sonst steht es mit dem
    Grund ausgegraut da (zweiter Erstnutzer-Test, Befund 24: Es fehlte ohne ein Wort)."""
    game = game_carriers_available(toolkit)
    out = [{"key": PORTIMAO_KEY, "label": base_label(PORTIMAO_KEY), "enabled": True, "tip": base_tip(PORTIMAO_KEY)}]
    for track in list(GAME_CARRIERS) + list(UNSUITABLE_GAME_CARRIERS):
        key = game_key(track)
        only = track in UNSUITABLE_GAME_CARRIERS and track != own_track
        out.append({"key": key, "label": base_label(key) + (" · " + tr("only if you import {track} itself", track=track_name(track)) if only else ""),
                    "enabled": game and not only,
                    "tip": base_tip(key) if game else tr("This program version cannot extract base packages from the game.")})
    for track in PLANNED_GAME_CARRIERS:
        key = game_key(track)
        out.append({"key": key, "label": base_label(key) + " · " + tr("not tested yet"), "enabled": False,
                    "tip": base_tip(key)})
    return out


def key_for_carrier(path):
    """Grundpaket einer vorhandenen Träger-ZIP (``portimao``, ``spiel:<strecke>``) oder ``datei``."""
    if not path or not Path(path).is_file():
        return FILE_KEY
    info = inspect_carrier(path)
    if not info["ok"]:
        return FILE_KEY
    return game_key(info["spiel"]) if info.get("spiel") else PORTIMAO_KEY


def carrier_for_key(key, settings=None, toolkit=None):
    """Pfad des Trägers zum Grundpaket: vorhanden oder (Spielstrecke) dort, wo ihn das Extrahieren ablegt. Portimão
    ohne eingerichteten Mod: None (der Einrichtungsdialog hilft)."""
    track = game_track(key)
    if track:
        return game_carrier_target(track)
    if key == PORTIMAO_KEY:
        return portimao_carrier(settings, toolkit)
    return None


def needs_extraction(key, path):
    """Muss der Träger vor dem Bau erst aus dem Spiel extrahiert werden?"""
    return bool(game_track(key)) and not (path and Path(path).is_file() and inspect_carrier(path)["ok"])


def is_ready(key, settings=None, toolkit=None):
    """Liegt das Grundpaket schon bereit (weder Download noch Extrahieren nötig)?"""
    track = game_track(key)
    if track:
        return not needs_extraction(key, game_carrier_target(track))
    return key == PORTIMAO_KEY and portimao_carrier(settings, toolkit) is not None


def default_base(settings=None, toolkit=None):
    """Vorschlag für neue Projekte: zuletzt gewählt, wenn es bereitliegt, sonst ein anderes fertiges Grundpaket, sonst das zuletzt gewählte,
    sonst aus dem Spiel (ohne Download). Zweiter Erstnutzer-Test, Befund 34: Vorgewählt war Monza, das erst extrahiert werden musste, obwohl
    Silverstone fertig dalag."""
    choices = [c["key"] for c in base_choices(toolkit) if c["enabled"]]
    last = str(settings.value(BASE_SETTING, "") or "") if settings is not None else ""
    last = last if last in choices else ""
    if last and is_ready(last, settings, toolkit):
        return last
    if settings is not None:
        saved = saved_carrier(settings)
        if saved:
            key = key_for_carrier(saved)
            if key != FILE_KEY:
                return key
    if portimao_carrier(settings, toolkit):
        return PORTIMAO_KEY
    ready = [key for key in choices if game_track(key) and is_ready(key)]
    if ready:
        return game_key(DEFAULT_GAME_CARRIER) if game_key(DEFAULT_GAME_CARRIER) in ready else ready[0]
    if last:
        return last
    if game_carriers_available(toolkit):
        return game_key(DEFAULT_GAME_CARRIER)
    return PORTIMAO_KEY


def remember_base(settings, key):
    if settings is not None and key and key != FILE_KEY and not self_only(key):
        settings.setValue(BASE_SETTING, key)
