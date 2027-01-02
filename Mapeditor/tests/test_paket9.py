"""UX-Paket 9 „Der erste Bau gelingt“ (3.12.2026, Bewertung am echten Bildschirm): Bauprüfung im Bezug des
Portimão-Felds (B12), Abbruchgrund in der Oberflächensprache (B13), neue Strecken mit Boxengasse und Knopf bei BO-00
(E11), Projektnamen ohne „Vorlage …“ (E14), Weg zu Swofty (B19), Settings zeigt, was benutzt wird (A12), Link auf die
Regeln des Baus (M12)."""

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from conftest import EXAMPLES, ROOT
from mapeditor import traeger
from mapeditor.project import Project
from mapeditor.window import MainWindow

WERKZEUG = ROOT / "ego-werkzeuge"


@pytest.fixture
def fenster(app):
    w = MainWindow(Project(), auto_preview=False)
    w.resize(1200, 800)
    w.show()
    QApplication.processEvents()
    yield w
    w.document.undo.setClean()
    w.close()


def test_bau_prueft_im_bezug_des_portimao_felds(tmp_path):
    """Mit einem Grundpaket aus dem Spiel (Feldmitte verschoben) meldete UM-03 Objekte als außerhalb, die im Feld lagen."""
    traeger_zip = tmp_path / "austria_aus_spiel.zip"
    with zipfile.ZipFile(traeger_zip, "w") as z:      # nur das Manifest: Ausgleich (−27,9 / −131,1) wie Spielberg
        z.writestr("manifest.json", json.dumps({"track_code": "austriref", "mapeditor": {
            "spieltraeger": "austria", "loch_mitte": [75.932, -115.37], "feld": 2048.0, "hoehe": -22.83}}))
    umgebung = tmp_path / "umgebung.json"
    umgebung.write_text(json.dumps({"schema": 1, "objekte": [
        {"id": "rand", "modell": "eaid://environment_package/core_assets/vegetation/st_spruce_a_01", "x": -905.0,
         "z": 0.0}]}), encoding="utf-8")
    befehl = [sys.executable, str(WERKZEUG / "neue_strecke_tool.py"), "bauen", "--ereignisse-json",
              "--definition", str(EXAMPLES / "teststrecke.json"), "--versatz", "0,0,0", "--umgebung", str(umgebung),
              "--traeger", str(traeger_zip), "--traeger-cache", str(tmp_path / "cache"), "--pruefregeln", "melden",
              "--name", "b12", "--ausgabe", str(tmp_path / "aus"), "--generator-ausgabe", str(tmp_path / "gen"),
              "--paket-ordner", str(tmp_path / "pakete"), "--neu-erzeugen"]
    lauf = subprocess.run(befehl, cwd=WERKZEUG, capture_output=True, text=True, encoding="utf-8", timeout=600,
                          env=dict(os.environ, EGO_PROZESSE="1"))
    ereignisse = [json.loads(z) for z in lauf.stdout.splitlines() if z.startswith("{")]
    ids = {e["meldung"]["id"] for e in ereignisse if e.get("typ") == "meldung"}
    stufen = [e for e in ereignisse if e.get("typ") == "pruefung"]
    assert any(e.get("stufe") == "generator" for e in stufen), lauf.stderr[-2000:]   # Umgebung wurde geprüft
    assert "UMG_AUSSERHALB" not in ids, sorted(ids)                                # x −905 liegt im Feld


def test_abbruch_der_pruefung_in_der_oberflaechensprache(app):
    from mapeditor import build
    text = build.trn(2, "The check found {n} error – the build stopped. Fix it (list below) and build again.",
                     "The check found {n} errors – the build stopped. Fix them (list below) and build again.")
    assert "--pruefregeln" not in text and "2 Fehler" in text
    quelle = (WERKZEUG / "neue_strecke_tool.py").read_text(encoding="utf-8")
    assert "Check (%s): %d error(s), the build stops here" in quelle and "Bau gestoppt" not in quelle
    assert 'stopp = re.match(r"^Check \\((\\w+)\\): (\\d+) error"' in (ROOT / "Mapeditor" / "src" / "mapeditor" /
                                                                    "build.py").read_text(encoding="utf-8")


def test_neue_strecke_mit_boxengasse_und_knopf_bei_bo00(fenster):
    assert Project().raw["boxengasse"]["aktiv"] is True
    fenster.document.project.raw["boxengasse"]["aktiv"] = False
    knoepfe = dict(fenster._issue_actions({"id": "BOX_FEHLT", "kurz": "BO-00", "level": "Fehler", "text": "x"}))
    assert "Boxengasse einschalten" in knoepfe
    knoepfe["Boxengasse einschalten"]()
    assert fenster.document.project.raw["boxengasse"]["aktiv"] is True
    assert fenster.category.currentData() == "boxengasse"
    fenster.document.undo.undo()
    assert fenster.document.project.raw["boxengasse"]["aktiv"] is False
    from mapeditor import meldungen_ui
    assert "Boxengasse einschalten" in meldungen_ui.was_tun({"id": "BOX_FEHLT"})


def test_vorlage_und_vorschlag_mit_namen_und_boxengasse(fenster, monkeypatch):
    def ergebnis(name):
        return {"raw": {"name": name, "mittellinie": {"art": "kontrollpunkte", "punkte": [[0, 0], [100, 0], [100, 100]]}},
                "manifest": {"schema": 1, "definition": "definition.json", "runde_geschlossen": True},
                "info": {"laenge_m": 300}}
    fenster._create_from_tool(lambda fit: ergebnis("Vorlage austria (Spiel)"), "…", False, "Vorlage",
                              name="Spielberg (Vorlage)")
    raw = fenster.document.project.raw
    assert raw["name"] == "Spielberg (Vorlage)" and raw["boxengasse"]["aktiv"] is True
    fenster._create_from_tool(lambda fit: ergebnis("Vorlage Oval (TUM)"), "…", False, "Vorlage")
    assert fenster.document.project.raw["name"] == "Oval (Vorlage)"
    fenster._create_from_tool(lambda fit: ergebnis("Meine Strecke"), "…", False, "Vorlage", name="X (Vorlage)")
    assert fenster.document.project.raw["name"] == "Meine Strecke"           # eigener Name bleibt
    fenster._create_from_tool(lambda fit: ergebnis("Vorschlag 417433"), "…", True, "Vorschlag")
    assert fenster.document.project.raw["name"] == "Vorschlag 417433"         # deutsche Oberfläche: gleicher Text
    from mapeditor.i18n import setze_sprache
    setze_sprache("en")
    try:
        fenster._create_from_tool(lambda fit: ergebnis("Vorschlag 417433"), "…", True, "Suggestion")
        assert fenster.document.project.raw["name"] == "Suggestion 417433"
    finally:
        setze_sprache("de")


def test_swofty_frage_bietet_den_download_an(fenster, monkeypatch):
    fragen = []
    monkeypatch.setattr(fenster, "ask_action", lambda *a: fragen.append(a) or False)
    assert fenster.ask_swofty() is False
    titel, text, knopf, extra = fragen[0]
    assert "Er lädt deine Strecken in F1 25" in text and knopf == "swofty.exe wählen …"
    assert extra[0] == "Swofty Launcher holen …" and callable(extra[1])


def test_settings_zeigt_benutzten_spielordner_und_kein_falsches_portimao(fenster, tmp_path, monkeypatch):
    from mapeditor import spielordner
    from mapeditor.ansicht import settings
    from mapeditor.einstellungen_ui import SettingsDialog
    spiel = tmp_path / "F1 25"
    (spiel / spielordner.ERKENNUNG).mkdir(parents=True)
    monkeypatch.setattr(spielordner, "gefunden", lambda store=None: (str(spiel), True))
    ablage = tmp_path / "traeger"
    ablage.mkdir()
    (ablage / "austria_aus_spiel.zip").write_bytes(b"x")
    monkeypatch.setenv("MAPEDITOR_TRAEGER", str(ablage))
    settings().setValue(traeger.SETTING, str(ablage / "austria_aus_spiel.zip"))
    settings().setValue(traeger.BASE_SETTING, "spiel:austria")
    monkeypatch.setattr(traeger, "portimao_carrier", lambda store=None, toolkit=None: None)
    monkeypatch.setattr("mapeditor.adapter.swofty_programm", lambda gewaehlt=None: None)   # unabhängig vom Rechner
    d = SettingsDialog(fenster)
    assert "(selbst gefunden)" in d.game_folder.text() and str(spiel) in d.game_folder.text()
    assert "Portimão" not in d.base.text()
    assert "Vorgabe für neue Projekte: Spielberg" in d.base.text() and "Aus deinem Spiel extrahiert: Spielberg" in d.base.text()
    assert "f1.swofty.net" in d.swofty.text()
    d.close()


def test_import_mit_erhaltenem_original_schaltet_zuschauer_und_werbung_ein(fenster):
    """Baut der Bau später doch alles neu (Fahrtrichtung, Ziellinie), sollen Tribünen und Banden nicht leer sein (25.12.2026)."""
    from mapeditor.aussehen_ui import look_values

    def ergebnis(original):
        herkunft = {"art": "spielstrecke", "code": "austria"}
        if original:
            herkunft["original"] = {"stand": {}}
        return {"raw": {"name": "Vorlage austria (Spiel)", "editor_import": herkunft,
                        "mittellinie": {"art": "kontrollpunkte", "punkte": [[0, 0], [100, 0], [100, 100]]}},
                "manifest": {"schema": 1, "definition": "definition.json", "runde_geschlossen": True}, "info": {"laenge_m": 300}}
    for original, erwartet in ((True, ("modell", "silverstone")), (False, ("aus", "aus"))):
        fenster._create_from_tool(lambda fit: ergebnis(original), "…", False, "Vorlage")
        look = look_values(fenster.document.project.manifest)
        assert (look["zuschauer"], look["werbung"]) == erwartet
