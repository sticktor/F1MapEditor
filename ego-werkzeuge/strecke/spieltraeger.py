"""Spielstrecke als Träger (Stufe 0, 21.11.2026, docs/traeger_andere.md): eine Strecke aus dem eigenen Spielordner
unverändert zu einer Mod-ERP unter neuem Code zusammenführen und als Swofty-Addon schreiben.

Eine Spielstrecke verteilt sich auf ``<code>_common.erp``, ``wep/*.erp`` (Welt je Spielmodus), ``ai/<paket>/<team>/*.erp``,
``bake/*.erp`` und ``probes/*.erp``. Der Mod-Weg (Track Installer, Swofty ``track.add``) erwartet eine ERP mit allem.
Ablauf:

1. alle ERPs der Strecke zu einer ERP vereinen (gleiche Kennung nur einmal),
2. Menübilder und Minimap-Texturen aus dem Portimão-Träger als Platzhalter dazunehmen (``portimao`` → neuer Code),
3. Code ``<alt>`` → neuer Code umbenennen (``streckencode``). **Texturpfade bleiben**: Spielstrecken verweisen auf Mip-Dateien
   im Spielordner (``environment_package/tracks/<alt>/…``, ``core_assets/…``); der Launcher biegt nur Pfade von Dateien um,
   die ein Addon mitbringt, also lädt das Spiel die Texturen weiter aus seinem Ordner. Das Addon enthält keine Texturen.
4. Paket (Manifest wie der Träger, ``copy_from_track`` = Originalstrecke) und Swofty-Addon schreiben.

Recht: Das Ergebnis enthält Originaldaten des Spiels. Nur lokal aus dem eigenen Spielordner bauen, nie weitergeben.
Der Spielordner wird nur gelesen.

Vom 27.11. bis 1.12.2026 im Release zurückgehalten, seitdem freigegeben (Mapeditor: Grundpaket „… aus meinem F1 25“,
``paket_tool.py spieltraeger``). Seit 1.12.2026 taugt jede Strecke des Kalenders als Träger (``traegerprofil.KALENDER``,
Profil aus dem Archiv abgeleitet; ``docs/traeger_andere.md``).
"""

from __future__ import annotations

import glob
import json
import os
import shutil
import tempfile
import time
import zipfile
from typing import Optional

from ego import erp
from . import streckencode as sc

#: Kennungen der Menübilder und Minimap-Texturen im Träger (werden mit ``portimao`` → neuer Code übernommen)
UI_PRAEFIX = "eaid://ui_package/"
#: Minimap-Bilder einer Spielstrecke (im Spielordner, Texturen ganz im ERP)
KARTEN_ERP = ("2025_asset_groups", "ui_package", "textures", "track_maps")
DATENBANK_ERP = ("2025_asset_groups", "ui_package", "databases.erp")
_MINIMAP_TEXTUREN = ("minimap", "minimap_sector_overlay", "full_track_map", "full_track_map_sector_overlay", "monitor")
_MINIMAP_ECKEN = ("bottom_left", "bottom_right", "top_left", "top_right")


class SpieltraegerFehler(ValueError):
    pass


def quellen(spiel: str, code: str) -> list:
    """Alle ERPs einer Spielstrecke in fester Reihenfolge (gemeinsam, Welten, KI, Licht, Sonden)."""
    basis = os.path.join(spiel, "2025_asset_groups", "environment_package", "tracks", code)
    if not os.path.isdir(basis):
        raise SpieltraegerFehler("Track %s not found in the game folder" % code)
    erg = [os.path.join(basis, code + "_common.erp")]
    erg += sorted(glob.glob(os.path.join(basis, "wep", "*.erp")))
    for unter in ("ai", "bake", "probes"):
        erg += sorted(glob.glob(os.path.join(basis, unter, "**", "*.erp"), recursive=True))
    return [p for p in erg if os.path.isfile(p)]


def minimap_spiel(spiel: str, code: str) -> dict:
    """Minimap-Eintrag der Spielstrecke aus ``minimap.uidb`` (Drehung, Rand, Eckpunkte, Texturen) im Format von
    ``ui/minimap.json`` (Texturen mit ``eaid://``, Code noch ``code``)."""
    from ego import pkg, injektion
    with erp.open_erp(os.path.join(spiel, *DATENBANK_ERP)) as a:
        p = pkg.lesen(a.find(injektion.MINIMAP_UIDB).fragments[0].read())
    strecke = injektion._strecke_finden(p, code)
    if strecke is None:
        raise SpieltraegerFehler("Track %s missing in minimap.uidb" % code)

    def wert(block, *namen):
        for n in namen:
            block = injektion._pkg_eintrag(p, block, n)
        return p.wert(p.feld(block, "Value").wert)

    erg = {"dimensions": 1024.0, "schema_version": 1}
    for n in ("padding", "rotation", "zoom_factor"):
        erg[n] = float(wert(strecke, n))
    for gruppe in ("textures", "textures_om_xm"):
        erg[gruppe] = {
            "corners": {e: [round(float(wert(strecke, gruppe, e, a + "_coordinate")), 3) for a in "xy"]
                        for e in _MINIMAP_ECKEN},
            "resources": {t: "eaid://" + wert(strecke, gruppe, t) for t in _MINIMAP_TEXTUREN}}
    return erg


def minimap_ressourcen(spiel: str, code: str, minimap: dict) -> list:
    """Texturen (Sicht + Bild) der Minimap aus ``ui_package/textures/track_maps/<code>.erp`` (nur die im Eintrag
    genannten). Die Daten bleiben geladen, das Archiv wird geschlossen."""
    namen = {k for g in ("textures", "textures_om_xm") for k in minimap[g]["resources"].values()}
    namen |= {k + ".image" for k in namen}
    pfad = os.path.join(spiel, *KARTEN_ERP, code + ".erp")
    if not os.path.isfile(pfad):
        raise SpieltraegerFehler("Minimap of %s not found in the game folder" % code)
    with erp.open_erp(pfad) as a:
        erg = [r for r in a.resources if r.identifier in namen]
        for r in erg:
            for f in r.fragments:
                f._packed = f.read_packed()          # Daten unverändert im Speicher halten
    if len(erg) != len(namen):
        raise SpieltraegerFehler("Minimap of %s incomplete (%d of %d resources)" % (code, len(erg), len(namen)))
    return erg


def _namen(code: str) -> list:
    """Namen, unter denen die Dateien einer Spielstrecke ihre Teile führen. Eine Rückwärtsstrecke (``zandvoort_reverse``) benutzt
    Gelände, Fahrphysik und viele Ebenen der normalen Strecke unter deren Namen mit; beide kommen unter den neuen Code, sonst
    fände der Bau diese Teile nicht (25.12.2026; die Namen überschneiden sich nicht)."""
    from .traegerprofil import RUECKWAERTS
    return [code] + ([code[:-len(RUECKWAERTS)]] if code.endswith(RUECKWAERTS) else [])


def doppelte_namen_entfernen(archiv, regeln, protokoll=print) -> list:
    """Teile einer Rückwärtsstrecke, die es unter beiden Namen gibt: Es gilt ihr eigener. Silverstone bringt für die Welt ``classic`` die
    Sichtbarkeit der normalen Strecke mit; deren Verweise zeigen nach dem Umbenennen auf die der Rückwärtsstrecke."""
    belegt = {r.identifier for r in archiv.resources}
    weg = [r.identifier for r in archiv.resources if regeln.kennung(r.identifier) != r.identifier and regeln.kennung(r.identifier) in belegt]
    if weg:
        archiv.resources[:] = [r for r in archiv.resources if r.identifier not in set(weg)]
        protokoll("Exists under both names, own version kept: %s" % ", ".join(k.rsplit("/", 1)[-1] for k in weg))
    return weg


def zusammenfuehren(spiel: str, code: str, neu: str, traeger_erp: Optional[str], ziel_erp: str, protokoll=print,
                    auswahl=None, zusatz=(), minimap: Optional[dict] = None) -> dict:
    """ERPs der Strecke ``code`` + Menübilder des Trägers zu ``ziel_erp`` unter Code ``neu`` (siehe Moduldoku).

    ``auswahl(rel_pfad, ressource) -> bool`` lässt Ressourcen weg (Eingrenzung des Absturzes, ``varianten``).
    ``zusatz``: weitere ERPs (relativ zu ``2025_asset_groups/environment_package/tracks``), deren Ressourcen hinter der
    Strecke angehängt werden, z. B. ``common_all_tracks.erp`` (Tageszeit, Partikel).
    ``minimap``: Eintrag aus ``minimap_spiel`` – dann kommen die Minimap-Bilder aus dem Spiel statt vom Träger.
    ``traeger_erp`` None (1.12.2026): Menübilder selbst zeichnen (``ui_bilder``), kein Portimão-Mod nötig."""
    t0 = time.time()
    pfade = quellen(spiel, code)
    tracks = os.path.join(spiel, "2025_asset_groups", "environment_package", "tracks")
    pfade += [os.path.join(tracks, z) for z in zusatz]
    archive = [erp.open_erp(p) for p in pfade]
    traeger = erp.open_erp(traeger_erp) if traeger_erp else None
    try:
        ziel = erp.ErpFile()
        gesehen, doppelt, doppelt_anders, weg = {}, 0, [], 0
        for p, a in zip(pfade, archive):
            rel = os.path.relpath(p, spiel).replace("\\", "/")
            for r in a.resources:
                if auswahl is not None and not auswahl(rel, r):
                    weg += 1
                    continue
                alt = gesehen.get(r.identifier)
                if alt is not None:
                    doppelt += 1
                    if alt.hash != r.hash and len(doppelt_anders) < 20:
                        doppelt_anders.append(r.identifier)
                    continue
                gesehen[r.identifier] = r
                ziel.resources.append(r)
        protokoll("%d game files, %d resources (%d duplicates, %d of them with different content, %d left out)" % (
            len(pfade), len(ziel.resources), doppelt, len(doppelt_anders), weg))
        # Menübilder/Minimap des Trägers: in eigenem Archiv portimao → neu, dann anhängen; ohne Träger selbst gezeichnet
        ui = erp.ErpFile()
        if traeger is not None:
            ui.resources = [r for r in traeger.resources if r.identifier.startswith(UI_PRAEFIX)
                            and not (minimap and "_ai_trackspace.tif" in r.identifier)]
            sc.archiv_umbenennen(ui, sc.Umbenennung(sc.STANDARD_ALT, neu))
        else:
            from . import ui_bilder
            from ego import streckenlogik
            if not minimap:
                raise SpieltraegerFehler("Without a base package the minimap must come from the game")
            st = streckenlogik.lade(ziel, code, mit_plaetzen=False)
            haupt = next(sp for sp in st.splines.values() if sp.geschlossen)
            punkte = [(float(v[0]), float(v[2])) for v in haupt.punkte]
            ui_bilder.einsetzen(ui, neu, punkte, protokoll)
        if minimap:
            karten = minimap_ressourcen(spiel, code, minimap)
            ui.resources += karten
            protokoll("Minimap from the game: %d resources" % len(karten))
        for r in ui.resources:
            if r.identifier in gesehen:
                raise SpieltraegerFehler("UI resource collides with the track: %s" % r.identifier)
            ziel.resources.append(r)
        bericht = {"kennungen_summe": 0, "daten_summe": 0}
        for alt in _namen(code):
            regeln = sc.Umbenennung(alt, neu)
            regeln.mip_spiel_behalten = True
            if alt != code:
                doppelte_namen_entfernen(ziel, regeln, protokoll)
            b = sc.archiv_umbenennen(ziel, regeln)
            protokoll("Renamed %s → %s: %d names, %d data parts (%.0f s)" % (
                alt, neu, b["kennungen_summe"], b["daten_summe"], b["sekunden"]))
            bericht = dict(b, **{k: bericht[k] + b[k] for k in ("kennungen_summe", "daten_summe")})
        # Feld des Trägers (Mitte und Kante) fürs Manifest: Editor und Bau rechnen den Versatz, ohne das ERP zu öffnen
        from . import traegerprofil
        try:
            _c, haupt, _p, aussen = traegerprofil._gelaende(ziel)
            feld = traegerprofil.feld_messen(ziel, haupt)
            feld = feld + (traegerprofil.hoehe_messen(ziel, haupt, aussen or "", feld[0], feld[1]),)
            protokoll("Free area: centre %s, edge %.0f m, base height %.1f m" % (feld[0], feld[1], feld[2]))
        except (ValueError, KeyError) as e:
            protokoll("Free area cannot be measured: %s" % e)
            feld = None
        groesse = ziel.write(ziel_erp, overwrite=True)
    finally:
        for a in archive:
            a.close()
        if traeger is not None:
            traeger.close()
    return {"quellen": [os.path.relpath(p, spiel) for p in pfade], "ressourcen": len(ziel.resources), "weggelassen": weg,
            "doppelt": doppelt, "doppelt_anders": doppelt_anders, "ui": len(ui.resources),
            "umbenennung": {k: bericht[k] for k in ("kennungen_summe", "daten_summe", "rest_in_daten", "rest_kennungen")},
            "byte": groesse, "sekunden": round(time.time() - t0, 1),
            "feld": {"loch_mitte": list(feld[0]), "feld": feld[1], "hoehe": feld[2]} if feld else None}


def referenz_bauen(spiel: str, code: str, neu: str, name: str, traeger_zip: Optional[str], ziel_zip: str,
                   swofty_zip: Optional[str] = None, protokoll=print, auswahl=None,
                   vorlage: Optional[str] = "zandvoort", zusatz=("common_all_tracks.erp",),
                   minimap_aus_spiel: bool = True, swofty: Optional[str] = None) -> dict:
    """Stufe 0: Paket (Track-Installer-Format ohne Texturen) und Swofty-Addon einer unveränderten Spielstrecke.

    ``vorlage`` ist die Datenbankzeile, die Swofty klont (``copy_from_track``). Mit der Zeile der Originalstrecke
    (``silverstone``) stürzt F1 25 beim Start ab (30.11.2026, ``docs/traeger_andere.md``), mit ``zandvoort`` nicht.
    ``zusatz``: ``common_all_tracks.erp`` bringt Tageszeit/Wetter/Farbkorrektur mit; ohne sie bleibt das Bild schwarz
    (Mod-Strecken laden sie nicht aus dem Spiel). ``minimap_aus_spiel``: Minimap-Bilder und -Werte (Drehung, Eckpunkte)
    der Originalstrecke statt Portimãos. ``swofty``: Pfad zu ``swofty.exe``; dann bekommt die geklonte Zeile die
    Datenbankwerte der Originalstrecke (``db_overrides``: Länge, KI-Zeiten, Runden, Kraftstoff, Boxen, Reifen, Wetter)."""
    if neu in sc.SPIELSTRECKEN or neu in sc.VERBOTEN:
        raise SpieltraegerFehler("New code %s is a game track" % neu)
    from . import ui_bilder
    with tempfile.TemporaryDirectory(dir=os.path.dirname(os.path.abspath(ziel_zip))) as tmp:
        mm_spiel = minimap_spiel(spiel, code) if minimap_aus_spiel or not traeger_zip else None
        if traeger_zip:                      # Menübilder des Portimão-Mods als Platzhalter (bis 1.12.2026 nötig)
            with zipfile.ZipFile(traeger_zip) as z:
                m_ui = json.loads(z.read("manifest.json"))["ui"]
                alt_erp = json.loads(z.read("manifest.json"))["erp"]
                z.extract(alt_erp, tmp)
                regeln_ui = sc.Umbenennung(sc.STANDARD_ALT, neu)
                images = regeln_ui.json(json.loads(z.read(m_ui["images_file"])))
                minimap = (sc.Umbenennung(code, neu).json(mm_spiel) if mm_spiel
                           else regeln_ui.json(json.loads(z.read(m_ui["minimap_file"]))))
            ui_quelle = os.path.join(tmp, alt_erp)
        else:                                # ohne fremden Träger: Menübilder selbst gezeichnet (ui_bilder)
            m_ui = dict(ui_bilder.UI_MANIFEST)
            images = ui_bilder.images_json(neu)
            minimap = sc.Umbenennung(code, neu).json(mm_spiel)
            ui_quelle = None
        erp_name = neu + ".erp"
        bericht = zusammenfuehren(spiel, code, neu, ui_quelle, os.path.join(tmp, erp_name), protokoll,
                                  auswahl, zusatz, mm_spiel)
        db = (db_overrides(swofty, code, vorlage, protokoll) if swofty and vorlage and vorlage != code
              else {"overrides": [], "track_overrides": []})
        manifest = {"track_code": neu, "track_name": name, "version": "1.0.0", "author_name": "Mapeditor",
                    "erp": erp_name, "ui": m_ui,
                    "activation": {"copy_from_track": vorlage or code, "copy_slot": vorlage or code, **db},
                    "mapeditor": {"spieltraeger": code, "stufe": 0, **(bericht.get("feld") or {})}}
        with zipfile.ZipFile(ziel_zip, "w", zipfile.ZIP_STORED, allowZip64=True) as p:
            p.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            p.writestr(m_ui["images_file"], json.dumps(images, ensure_ascii=False, indent=2))
            p.writestr(m_ui["minimap_file"], json.dumps(minimap, ensure_ascii=False, indent=2))
            p.write(os.path.join(tmp, erp_name), erp_name)
    protokoll("Package %s (%.0f MB)" % (ziel_zip, os.path.getsize(ziel_zip) / 2 ** 20))
    erg = {"paket": ziel_zip, "zusammenfuehren": bericht}
    if swofty_zip:
        erg["swofty"] = sc.swofty_addon_bauen(ziel_zip, swofty_zip, name=name, protokoll=protokoll, vorlage=vorlage or code,
                                              beschreibung="Unchanged %s from your own game folder under a new code "
                                                           "(Mapeditor carrier test, stage 0). Do not share." % code)
    return erg


# --- Datenbankwerte der Originalstrecke (30.11.2026) ---------------------------------------------------------------
# Die Zeile der Originalstrecke kann Swofty nicht klonen (Startabsturz), die von Zandvoort schon. Ohne Korrektur rechnet
# das Spiel dann mit Zandvoorts Länge (4.259 statt 5.891 m), KI-Zeiten, Runden usw.: im Zeitfahren kam beim Anlauf
# „pit_speed“, die Runde wurde ungültig und das Auto stand wieder in der Garage. ``db_overrides`` liest beide Zeilen
# über ``swofty db get`` und legt jeden abweichenden Wert der Originalstrecke als Override auf die geklonte Zeile.

#: Felder, die beim Klon bleiben: Namen setzt ``swofty_addon_bauen``, Bilder und Statistik-Kennungen gehören zur Vorlage
DB_BEHALTEN = ("title", "country_name", "circuit", "city_name", "city_name_short", "gp_long_name",
               "gp_long_name_multiline", "gp_long_name_multiline_previous", "gp_short_name", "acronym_name",
               "league_description", "statId", "stat_id", "nationality", "trophyType", "weekend_year", "weekend_day",
               "weekend_month", "file_name", "fileName", "instanceName", "track", "TrackNameData_0", "TrackTextures_0", "TrackVideo_0",
               "TrackHighlights_0", "CareerHubFirstVisit_0", "CareerHubLastVisit_0",
               # „reverse_track“ bei den drei Rückwärtsstrecken: Das Spiel sucht Teile dann bei der normalen Strecke, unser Paket
               # hat aber alles unter dem eigenen Code (25.12.2026: leere Tribünen in Zandvoort rückwärts)
               "track_resource")


def swofty_finden(gewaehlt: Optional[str] = None) -> Optional[str]:
    """``swofty.exe``: angegebener Pfad, ``SWOFTY_EXE``, Installationsordner des Launchers oder PATH; None, wenn keiner da ist."""
    for p in (gewaehlt, os.environ.get("SWOFTY_EXE"),
              os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "SwoftyLauncher", "bin", "swofty.exe"),
              shutil.which("swofty")):
        if p and os.path.isfile(p):
            return str(p)
    return None


def _db_zeilen(text: str):
    """Ausgabe von ``swofty db get``: (Schlüssel, Wert) je Kindzeile."""
    for z in text.splitlines()[1:]:
        if not z.startswith("  ") or z.startswith("   "):
            continue
        teile = z[2:].split("  ", 1)
        yield teile[0], (teile[1] if len(teile) > 1 else "").strip()


def db_werte(swofty: str, pfad: str, prozesse: int = 8) -> dict:
    """Alle Einzelwerte unter ``pfad`` (Tabellen und Behälter rekursiv) als {relativer Pfad: Text}."""
    import re
    import subprocess
    from concurrent.futures import ThreadPoolExecutor

    def holen(p):
        r = subprocess.run([swofty, "db", "get", p], capture_output=True, text=True, encoding="utf-8", errors="replace")
        return p, r.stdout if r.returncode == 0 and not r.stdout.startswith("swofty:") else None

    erg, offen = {}, [pfad]
    with ThreadPoolExecutor(prozesse) as pool:
        while offen:
            neu = []
            for p, text in pool.map(holen, offen):
                if text is None:
                    continue
                for k, v in _db_zeilen(text):
                    if k.startswith("_") and (k.endswith("_instancecount_") or k == "_metadata_"):
                        continue
                    m = re.fullmatch(r"table, (\d+) rows?", v)
                    if m:
                        neu += ["%s.%s_%d" % (p, k, i) for i in range(int(m.group(1)))]
                    elif v == "":
                        neu.append("%s.%s" % (p, k))       # Behälter oder leerer Wert
                    else:
                        erg[("%s.%s" % (p, k))[len(pfad) + 1:]] = v
            offen = neu
    return erg


def _db_zeile_finden(swofty: str, tabelle: str, name: str) -> list:
    """Pfade der Zeilen von ``name`` (``db search``)."""
    import subprocess
    r = subprocess.run([swofty, "db", "search", name, "--limit", "1000"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    erg = []
    for z in r.stdout.splitlines():
        teile = z.split()
        if len(teile) >= 3 and teile[0] == "Row" and teile[1] == name and teile[2].startswith(tabelle):
            erg.append(teile[2])
    return erg


#: Werte, die an der Runde hängen: Sie stehen auch dann in der Liste, wenn sie der Vorlage gleichen (``original_bau`` rechnet mit ihnen)
RUNDENWERTE = ("number_of_laps", "fuel_burn_per_lap", "TrackFuelSettings_0", "TrackPitData_0", "time", "lb_min_time", "length_metres",
               "numberOfCorners")


def _rundenwert(pfad: str) -> bool:
    return any(t in RUNDENWERTE for t in pfad.split("."))


def _behalten(pfad: str) -> bool:
    return any(t in DB_BEHALTEN for t in pfad.split("."))


def _wert(v: str) -> str:
    return v.replace(", ", ",")


def db_overrides_gemerkt(swofty: str, code: str, vorlage: str, protokoll=print, ordner: Optional[str] = None) -> dict:
    """``db_overrides`` mit Zwischenspeicher: Das Auslesen startet den Launcher einige hundert Mal (1–4 min), die Werte ändern
    sich nur mit einem Update des Spiels (Größe und Datum der ``F1_25.exe``)."""
    spiel = None
    try:
        from . import umgebung
        exe = os.path.join(umgebung.spielordner_finden() or "", "F1_25.exe")
        st = os.stat(exe)
        spiel = [st.st_size, int(st.st_mtime)]
    except OSError:
        pass
    ordner = ordner or os.path.join(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "ego-werkzeuge", "renndaten")
    pfad = os.path.join(ordner, "%s_%s.json" % (code, vorlage))
    try:
        with open(pfad, encoding="utf-8") as f:
            alt = json.load(f)
        if spiel and alt.get("spiel") == spiel and alt.get("fassung") == 1:
            protokoll("Race data of %s from the cache" % code)
            return {k: [e for e in v if not _behalten(e["path"])] for k, v in alt["werte"].items()}
    except (OSError, ValueError, KeyError):
        pass
    protokoll("Reading the race data of %s from the game database (one to four minutes the first time) …" % code)
    werte = db_overrides(swofty, code, vorlage, protokoll)
    if spiel and werte["overrides"]:
        try:
            os.makedirs(ordner, exist_ok=True)
            with open(pfad + ".neu", "w", encoding="utf-8") as f:
                json.dump({"fassung": 1, "spiel": spiel, "werte": werte}, f, ensure_ascii=False, indent=1)
            os.replace(pfad + ".neu", pfad)
        except OSError as fehler:
            protokoll("Race data not stored: %s" % fehler)
    return werte


def db_overrides(swofty: str, code: str, vorlage: str, protokoll=print) -> dict:
    """``activation.overrides`` (TrackData je Datensatz) und ``track_overrides`` (Zeile ``tracks.Track``), mit denen die
    geklonte Zeile ``vorlage`` die Werte der Spielstrecke ``code`` bekommt."""
    import re
    import subprocess
    zeilen = {}
    for name in (code, vorlage):
        liste = subprocess.run([swofty, "db", "get", "tracks.Track"], capture_output=True, text=True, encoding="utf-8",
                               errors="replace").stdout
        tr = ["tracks." + k for k, v in _db_zeilen(liste) if v.split(" ")[0] == name]
        if len(tr) != 1:
            raise SpieltraegerFehler("Track row of %s not found in the game database" % name)
        zeilen[name] = {"track": tr[0], "daten": {}}
        for p in _db_zeile_finden(swofty, "track_data.game_setup.TrackDataSet_", name):
            if re.fullmatch(r"track_data\.game_setup\.TrackDataSet_\d+\.TrackData_\d+", p):
                zeilen[name]["daten"][p.rsplit(".", 1)[0]] = p
    track_ov = []
    a, b = db_werte(swofty, zeilen[code]["track"]), db_werte(swofty, zeilen[vorlage]["track"])
    for k in sorted(a):
        if k in b and (a[k] != b[k] or _rundenwert(k)) and not _behalten(k):
            track_ov.append({"path": k, "value": _wert(a[k])})
    ov = []
    satzname = {}
    import subprocess
    for satz in sorted(set(zeilen[code]["daten"]) & set(zeilen[vorlage]["daten"])):
        kopf = subprocess.run([swofty, "db", "get", satz], capture_output=True, text=True, encoding="utf-8",
                              errors="replace").stdout
        name = dict(_db_zeilen(kopf)).get("_metadata_")
        if not name:
            continue
        satzname[satz] = name
        a, b = db_werte(swofty, zeilen[code]["daten"][satz]), db_werte(swofty, zeilen[vorlage]["daten"][satz])
        for k in sorted(a):
            if k in b and (a[k] != b[k] or _rundenwert(k)) and not _behalten(k):
                ov.append({"datasets": [name], "path": k, "value": _wert(a[k])})
    # gleiche Pfade/Werte über Datensätze zusammenfassen
    zusammen = {}
    for e in ov:
        zusammen.setdefault((e["path"], e["value"]), []).extend(e["datasets"])
    ov = [{"datasets": sorted(set(d)), "path": p, "value": v} for (p, v), d in zusammen.items()]
    protokoll("Database values of %s instead of %s: %d track values, %d values in %d records" % (
        code, vorlage, len(track_ov), len(ov), len(satzname)))
    return {"overrides": ov, "track_overrides": track_ov}


# --- Trägerpaket für eigene Strecken (1.12.2026, docs/traeger_andere.md) -----------------------------------------------
#: Code der Spielstrecke im Trägerpaket (beim Verpacken einer eigenen Strecke ersetzt der Bau ihn durch den eigenen Code)
TRAEGER_CODES = {"silverstone": "silverref"}


def traeger_code(strecke: str) -> str:
    """Code des Trägers einer Spielstrecke: fest (Silverstone ``silverref``), sonst die ersten sechs Buchstaben +
    ``ref`` (``melbouref``, ``abudharef``). Enthält nie den Originalcode (sonst würde das Umbenennen ihn erneut treffen)."""
    if strecke in TRAEGER_CODES:
        return TRAEGER_CODES[strecke]
    import re
    stamm = re.sub("[^a-z]", "", strecke)[:6]
    while stamm and strecke in stamm + "ref":          # suzuka → suzukref
        stamm = stamm[:-1]
    neu = stamm + "ref"
    if not stamm or strecke in neu or neu in sc.SPIELSTRECKEN or neu in sc.VERBOTEN:
        raise SpieltraegerFehler("No base package code for %s" % strecke)
    return neu


def traeger_bauen(spiel: str, strecke: str, ziel_zip: str, ui_traeger_zip: Optional[str] = None, protokoll=print) -> dict:
    """Trägerpaket einer Spielstrecke für ``neue_strecke_tool.py bauen --traeger`` (Track-Installer-Format ohne Texturen):
    Stufe 0 mit allem, was eine fahrbare Strecke braucht (Vorlage ``zandvoort``, ``common_all_tracks.erp``, Minimap aus dem
    Spiel), ohne Datenbankwerte der Originalstrecke (die eigene Strecke bringt ihre eigenen). ``ui_traeger_zip``: optional der
    Portimão-Mod für Menübilder und Flaggen; ohne ihn zeichnet der Bau sie selbst (``ui_bilder``, seit 1.12.2026 Standard,
    kein fremder Träger nötig). Schreibt erst eine Teildatei und benennt sie am Ende um."""
    from . import traegerprofil
    if strecke not in traegerprofil.KALENDER:
        raise SpieltraegerFehler("Track %s cannot be used as a base package (only %s)" % (strecke, ", ".join(traegerprofil.KALENDER)))
    teil = ziel_zip + ".part"
    if os.path.exists(teil):
        os.remove(teil)
    erg = referenz_bauen(spiel, strecke, traeger_code(strecke), "%s (carrier)" % traegerprofil.KALENDER[strecke], ui_traeger_zip, teil,
                         protokoll=protokoll)
    os.replace(teil, ziel_zip)
    erg["paket"] = ziel_zip
    return erg
