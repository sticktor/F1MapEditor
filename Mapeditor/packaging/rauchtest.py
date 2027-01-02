"""Rauchtest der gebauten Distribution (offscreen, ohne Bedienung).

1. Worker: Mapeditor.exe --vorschau-arbeiter mit teststrecke.json aus dem gebÃ¼ndelten Werkzeugkasten.
2. Editor: Mapeditor.exe mit MAPEDITOR_RAUCHTEST=1 Ã¶ffnet die Teststrecke, wartet auf die
   Generatorvorschau (lÃ¤uft Ã¼ber QProcess -> Worker-Prozess der EXE) und beendet sich selbst.
3. PrÃ¼ft, dass kein Zugriff auÃŸerhalb der Distribution auf ego-werkzeuge nÃ¶tig war
   (Umgebung ohne PYTHONPATH, MAPEDITOR_WERKZEUGKASTEN gelÃ¶scht).
"""
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ZIEL = Path(__file__).resolve().parents[1] / "dist" / "Mapeditor"
EXE = ZIEL / "Mapeditor.exe"


def umgebung():
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    for k in ("PYTHONPATH", "MAPEDITOR_WERKZEUGKASTEN", "PYTHONHOME", "VIRTUAL_ENV"):
        env.pop(k, None)
    return env


def arbeiter(anfrage, timeout=300):
    """Anfrage an den Arbeiterprozess der EXE, wie der Editor sie stellt; Antwort als dict."""
    r = subprocess.run([str(EXE), "--vorschau-arbeiter"], capture_output=True, env=umgebung(), timeout=timeout,
                       input=json.dumps(dict(anfrage, toolkit=str(ZIEL / "werkzeugkasten"))).encode("utf-8"))
    antwort = json.loads(r.stdout.decode("utf-8"))
    assert r.returncode == 0 and "error" not in antwort, (r.returncode, antwort.get("error"), r.stderr[-800:])
    return antwort


def ac_import(work):
    """Künstliche Assetto-Corsa-Strecke als ZIP über alle drei Stufen einlesen (Issue #12, 23.12.2026): deckt die Module ab,
    die PyInstaller nicht von selbst findet (mmap, heapq, Bildformate für die Texturen der Kulisse)."""
    sys.path.insert(0, str(ZIEL.parents[1] / "tests"))
    import ac_strecke
    ordner = work / "ac"
    shutil.rmtree(ordner, ignore_errors=True)
    strecke = Path(ac_strecke.schreiben(ordner / "quelle" / "testring"))
    archiv = shutil.make_archive(str(ordner / "testring"), "zip", strecke.parent, strecke.name)
    liste = arbeiter({"task": "ac_layouts", "path": archiv, "arbeitsordner": str(ordner / "entpackt")})
    layout = liste["layouts"][0]
    d = arbeiter({"task": "import", "kind": "ac", "path": liste["pfad"], "code": layout["layout"], "fit": False, "spacing": None,
                  "rennlogik": True, "seitenraum": True, "kulisse": True, "gelaende": True, "ordner": None,
                  "modellziel": str(ordner / "projekt"), "groesse": 1.0})
    umgebung_neu = d["umgebung"]
    kacheln = [o for o in umgebung_neu["objekte"] if o.get("boden") == "absolut"]
    assert d["raw"]["seitenraum"]["abschnitte"] and kacheln and umgebung_neu["gelaende"]["hoehenkarte"], sorted(d["raw"])
    assert (ordner / "projekt" / "modelle" / "modelle.json").is_file(), "eigene Modelle fehlen"
    ergebnis = "%s, %d Seitenabschnitte, %d Objekte, davon %d Kacheln" % (
        layout["name"], len(d["raw"]["seitenraum"]["abschnitte"]), len(umgebung_neu["objekte"]), len(kacheln))
    shutil.rmtree(ordner, ignore_errors=True)
    return ergebnis


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    assert EXE.is_file(), f"Nicht gebaut: {EXE}"
    probe = ZIEL / "werkzeugkasten" / "strecke" / "beispiele" / "teststrecke.json"
    raw = json.loads(probe.read_text(encoding="utf-8"))
    anfrage = {"raw": raw, "basis": str(probe.parent), "toolkit": str(ZIEL / "werkzeugkasten"),
               "closed": True, "shift": [0, 0, 0]}
    t = time.perf_counter()
    r = subprocess.run([str(EXE), "--vorschau-arbeiter"], input=json.dumps(anfrage).encode("utf-8"),
                       capture_output=True, env=umgebung(), timeout=300)
    dt = time.perf_counter() - t
    antwort = json.loads(r.stdout.decode("utf-8"))
    assert r.returncode == 0 and "error" not in antwort, antwort
    print(f"[1] Arbeiter ok: {dt:.1f} s, SchlÃ¼ssel: {sorted(antwort)[:6]}...")
    t = time.perf_counter()
    r = subprocess.run([str(EXE)], capture_output=True, timeout=300,
                       env=dict(umgebung(), MAPEDITOR_RAUCHTEST="1"))
    dt = time.perf_counter() - t
    out = r.stdout.decode("utf-8", "replace").strip().splitlines()
    print(f"[2] Editor Exitcode {r.returncode}, Gesamt {dt:.1f} s")
    print("    " + (out[-1] if out else "(keine Ausgabe)"), r.stderr.decode("utf-8", "replace")[:500])
    assert r.returncode == 0, "Editor-Rauchtest fehlgeschlagen"
    assert str(ZIEL).lower() in json.loads(out[-1])["werkzeugkasten"].lower(), "Werkzeugkasten nicht aus Distribution"
    r = subprocess.run([str(EXE)], capture_output=True, timeout=300,
                       env=dict(umgebung(), MAPEDITOR_IMPORTTEST="1"))
    zeile = r.stdout.decode("utf-8", "replace").strip().splitlines()
    print("[3] Werkzeugkasten-Importe:", zeile[-1] if zeile else r.stderr.decode("utf-8", "replace")[:500])
    assert r.returncode == 0, "Importtest fehlgeschlagen (fehlende Abhaengigkeit?)"
    for command, schema in (("regeln", "ego-regelkatalog/1"), ("profile", "ego-bauprofile/1")):
        r = subprocess.run([str(EXE), "--werkzeug-cli", "neue_strecke_tool.py", command],
                           capture_output=True, env=umgebung(), timeout=30)
        data = json.loads(r.stdout.decode("utf-8"))
        assert r.returncode == 0 and data["schema"] == schema, (r.returncode, r.stderr)
        print(f"[4] CLI-Shim {command}: ok")
    r = subprocess.run([str(EXE), "--werkzeug-cli", "neue_strecke_tool.py", "pruefen", "--definition", str(probe),
                        "--mit-generator", "--versatz=-591,0,-473", "--streckencode", "sochi", "--pvs-variante", "strecke"],
                       capture_output=True, env=umgebung(), timeout=60)
    data = json.loads(r.stdout.decode("utf-8"))
    assert r.returncode == 0 and data["zusammenfassung"]["ok"], (r.returncode, data, r.stderr)
    print("[5] CLI-Shim pruefen mit Generator: ok")
    # Derselbe Aufruf, den der Werkzeugkasten für die tiefe Paketprüfung verwendet.
    r = subprocess.run([str(EXE), str(ZIEL / "werkzeugkasten" / "paket_tool.py"), "--help"],
                       capture_output=True, env=umgebung(), timeout=30)
    assert r.returncode == 0 and b"installiert" in r.stdout, (r.returncode, r.stderr)
    print("[6] Paket-Kindprozess ohne python.exe: ok")
    work = ZIEL.parents[1] / "build" / "rauchtest_cli"
    work.mkdir(parents=True, exist_ok=True)
    probe_zip = work / "attrappe.zip"
    manifest = dict(track_code="sochi", track_name="Prüfung", author_name="Rauchtest", version="1",
                    erp="prüfung.erp", ui={}, copy_directories=[])
    with zipfile.ZipFile(probe_zip, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
    r = subprocess.run([str(EXE), str(ZIEL / "werkzeugkasten" / "paket_tool.py"), "pruefen", "--tief", str(probe_zip)],
                       capture_output=True, env=dict(umgebung(), MAPEDITOR_WERKZEUG_ARBEIT=str(work)), timeout=30)
    out = r.stdout.decode("utf-8")  # Absichtlich strikt: Regression der Frozen-CP1252-Ausgabe (Umlaut im Dateinamen, die Texte sind englisch)
    assert r.returncode == 1 and "File prüfung.erp" in out and " checks, " in out, (r.returncode, out, r.stderr)
    assert (work / "werkzeug-pruefung" / "testausgabe" / "pakete" / "_pruefen").is_dir()
    assert not (ZIEL / "werkzeugkasten" / "testausgabe").exists(), "Prüfer schreibt in die Installation"
    print("[7] Echte Paket-CLI mit kleiner Fehlerattrappe: UTF-8 und isolierter Prüfordner ok")
    r = subprocess.run([str(EXE)], capture_output=True, timeout=120, env=dict(umgebung(), MAPEDITOR_PARALLELTEST="1"))
    zeile = r.stdout.decode("utf-8", "replace").strip().splitlines()
    assert r.returncode == 0 and zeile and json.loads(zeile[-1])["ok"], (r.returncode, zeile, r.stderr[-800:])
    print("[8] Arbeitsprozesse des Werkzeugkastens aus der EXE:", zeile[-1])
    # 9. 3D-Ansicht (26.11.2026): Qt Quick 3D in der EXE, mit echter Grafik (offscreen zeichnet Qt Quick 3D nicht);
    # öffnet kurz ein Fenster. Fehlte 0.5.1-Spec-bedingt ganz (QtQuick ausgeschlossen, Qt6Quick*.dll beschnitten).
    env3d = umgebung()
    env3d.pop("QT_QPA_PLATFORM", None)
    env3d["MAPEDITOR_RAUCHTEST"] = "3d"
    r = subprocess.run([str(EXE)], capture_output=True, env=env3d, timeout=600)
    zeile = r.stdout.decode("utf-8", "replace").strip().splitlines()
    ergebnis = json.loads(zeile[-1]) if zeile else {}
    assert r.returncode == 0 and ergebnis.get("ok"), (r.returncode, ergebnis, r.stderr.decode("utf-8", "replace")[-800:])
    print("[9] 3D-Ansicht in der EXE:", json.dumps({k: ergebnis.get(k) for k in ("netz_s", "farben", "szene", "ortswechsel")}))
    print("[10] Assetto-Corsa-Import in der EXE:", ac_import(work))
    print("Rauchtest bestanden")


if __name__ == "__main__":
    sys.exit(main())
