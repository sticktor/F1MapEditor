"""Streckencodes im Baudialog (alle, die die Spieldatenbank kennt) mit Zustand im Spiel; Sprachwechsel mit offenem
Baudialog übernimmt die Eingaben."""

import json
from pathlib import Path
import sys

import pytest

from mapeditor.adapter import BUILD_CODES, TRACK_CODES, build_command, parse_game_status
from mapeditor.build import BuildDialog, code_label, code_status
from mapeditor.i18n import setze_sprache
from mapeditor.window import MainWindow
from conftest import ROOT
from test_adapter import wait_until
from test_bauen_komfort import make_project

ZUSTAND = {"zustand": "ohne_abbild", "aktiv": [], "gemerkt": ["sochi", "portimao"], "spiel_laeuft": False,
           "installiert": {"sochi": {"slot": "invitational_image_10", "name": "Teststrecke", "paket": "bau_7.zip"},
                           "bahrain24": {"slot": "invitational_image_9", "name": "Sepang", "paket": "sepang.zip"}}}


def test_alle_codes_der_spieldatenbank():
    root = ROOT / "ego-werkzeuge"
    sys.path.insert(0, str(root))
    try:
        from strecke import streckencode
    finally:
        sys.path.remove(str(root))
    assert set(BUILD_CODES) == set(streckencode.DB_ALTSTRECKEN)
    assert BUILD_CODES[0] == "sochi" and len(BUILD_CODES) == len(set(BUILD_CODES))
    for code in BUILD_CODES:
        assert streckencode.code_bewerten(code)[0], code
        assert build_command(root, root, root / "b", root / "p", "x", options={"streckencode": code})[-2:] == [
            "--streckencode", code]


def test_ziel_swofty_ohne_spielcode():
    root = ROOT / "ego-werkzeuge"
    befehl = build_command(root, root, root / "b", root / "p", "x", options={"ziel": "swofty", "streckencode": "sochi"})
    assert befehl[befehl.index("--ziel") + 1] == "swofty" and "--streckencode" not in befehl
    assert "--ziel" not in build_command(root, root, root / "b", root / "p", "x", options={"ziel": "ego"})
    with pytest.raises(ValueError):
        build_command(root, root, root / "b", root / "p", "x", options={"ziel": "unbekannt"})


def test_launcher_befehle(tmp_path):
    import zipfile
    from mapeditor.adapter import swofty_auswerten, swofty_installieren, swofty_programm, swofty_starten
    addon = tmp_path / "a.zip"
    with zipfile.ZipFile(addon, "w") as z:
        z.writestr("swofty.json", json.dumps({"id": "mapeditor.longer"}))
    programm = tmp_path / "swofty.exe"
    programm.write_bytes(b"")
    assert swofty_programm(programm) == programm
    assert swofty_installieren(programm, addon) == [[str(programm), "addons", "install", str(addon)],
                                                    [str(programm), "addons", "enable", "mapeditor.longer"]]
    assert swofty_starten(programm) == [[str(programm), "run", "--apply"]]
    traeger = tmp_path / "t.zip"
    with zipfile.ZipFile(traeger, "w") as z:
        z.writestr("swofty.json", json.dumps({"id": "mapeditor.traeger_1234abcd"}))
    schritte = swofty_installieren(programm, addon, traeger, set())
    assert schritte[0] == [str(programm), "addons", "install", str(traeger)] and len(schritte) == 4
    schritte = swofty_installieren(programm, addon, traeger, {"mapeditor.traeger_1234abcd"})
    assert schritte[0] == [str(programm), "addons", "enable", "mapeditor.traeger_1234abcd"] and len(schritte) == 3
    assert swofty_auswerten(programm) == [str(programm), "logs"]


def test_optionen_renndaten_und_raster():
    root = ROOT / "ego-werkzeuge"
    befehl = build_command(root, root, root / "b", root / "p", "x", options={"renndaten": False, "raster": 26})
    assert "--no-renndaten" in befehl and befehl[befehl.index("--raster") + 1] == "26"
    assert "--traeger-teilen" not in befehl
    assert "--traeger-teilen" in build_command(root, root, root / "b", root / "p", "x", options={"ziel": "swofty", "traeger_teilen": True})
    assert "--raster" not in build_command(root, root, root / "b", root / "p", "x", options={"renndaten": True, "raster": 0})
    with pytest.raises(ValueError):
        build_command(root, root, root / "b", root / "p", "x", options={"raster": 30})


def test_zustandstexte():
    assert code_label("sochi", "empfohlen", ZUSTAND) == "sochi  ·  empfohlen  ·  im Spiel"
    assert code_label("hanoi", "gut", ZUSTAND) == "hanoi  ·  gut"
    text = code_status("sochi", ZUSTAND)
    assert "invitational_image_10" in text and "bau_7.zip" in text and "gemerkte Aktivierung" in text
    assert "Activate mod" in code_status("bahrain24", ZUSTAND)                  # installiert, nicht gemerkt
    assert "noch nicht im Spiel" in code_status("hanoi", ZUSTAND)
    aktiv = dict(ZUSTAND, zustand="aktiv", aktiv=["sochi"], spiel_laeuft=True)
    assert "ersetzt die Strecke direkt" in code_status("sochi", aktiv) and "Spiel läuft" in code_status("sochi", aktiv)
    assert "nicht eingeschaltet" in code_status("bahrain24", aktiv)
    assert "unbekannt" in code_status("sochi", None)
    assert parse_game_status("Hinweis\n" + json.dumps(ZUSTAND)) == ZUSTAND and parse_game_status("kaputt") is None


@pytest.fixture
def window(app, tmp_path, example_preview):
    w = MainWindow(make_project(tmp_path), auto_preview=False)
    w.resize(1400, 900)
    w.show()
    w.install_preview(example_preview)
    yield w
    if w.build_dialog:
        w.build_dialog.close()
    w.document.undo.setClean()
    w.close()
    setze_sprache("de")


def fake_status(tmp_path, state=ZUSTAND):
    path = tmp_path / "zustand.json"
    path.write_text(json.dumps(state), encoding="utf-8")
    return lambda root: [sys.executable, "-c", f"print(open({str(path)!r}, encoding='utf-8').read())"]


def test_dialog_zeigt_alle_codes_mit_zustand(window, tmp_path):
    window.open_build()
    d = window.build_dialog
    d.target.setCurrentIndex(d.target.findData("ego"))
    assert [d.code.itemData(i) for i in range(d.code.count())] == list(BUILD_CODES)
    assert d.code.currentData() == "sochi" and d.status_job is None          # Tests lesen das Spiel nicht
    d.read_game, d.status_command = True, fake_status(tmp_path)
    d.refresh_game_status()
    assert "wird gelesen" in d.code_info.text()
    wait_until(lambda: d.status_job is None)
    assert d.code.itemText(0).endswith("im Spiel") and "im Spiel" not in d.code.itemText(1)
    assert "invitational_image_10" in d.code_info.text()
    d.code.setCurrentIndex(d.code.findData("hanoi"))
    assert "noch nicht im Spiel" in d.code_info.text() and d.options()["streckencode"] == "hanoi"
    assert "hanoi" in d.profile_hint.text()
    tips = {d.code.itemData(i): d.code.itemData(i, 0x03) for i in range(d.code.count())}   # Qt.ToolTipRole
    assert all(tips[c] for c, _, _ in TRACK_CODES)


def test_dialog_ziel_swofty(window, tmp_path):
    from mapeditor.build import BuildDialog
    dialog = BuildDialog(window)
    dialog.target.setCurrentIndex(dialog.target.findData("swofty"))
    assert dialog.options()["ziel"] == "swofty" and dialog.code.isHidden() and "Addon" in dialog.code_info.text()
    assert not dialog.shared_carrier.isHidden() and dialog.options()["traeger_teilen"]
    assert "Installieren und starten" in dialog.code_info.text()       # UX B7: Anleitung passt zu den Knöpfen
    more = dialog.more_actions                                          # UX B3: Nebenaktionen im Menü „Mehr“
    assert not more["install"].isVisible() and more["diagnosis"].isVisible()   # noch kein Addon gebaut
    dialog.inject_record = {"paket": "x.zip"}
    dialog.set_inject_target({"paket": "x.zip", "optionen": {"ziel": "swofty"}})
    assert dialog.inject_record is None and not dialog.inject_button.isEnabled()
    assert dialog.install_button.isEnabled() and dialog.play_button.isEnabled()
    # vor dem Bau ist „Prüfen und bauen“ der Hauptknopf; Installieren steht unter „Mehr“
    assert not dialog.start_button.isHidden() and dialog.start_button.property("primary")
    assert dialog.play_button.isHidden() and more["play"].isVisible() and more["install"].isVisible()
    assert dialog.inject_button.isHidden() and not more["inject"].isVisible()
    assert dialog.cancel_button.isHidden() and not more["explorer"].isVisible() and not more["report"].isVisible()
    assert dialog.explorer_button.isHidden() and dialog.install_button.isHidden()      # nur über das Menü
    dialog._launcher_report("[loader] [crash] armed\n[info] game exited with code -1 after 49.0s (crash)\n[crash] reason       unhandled ACCESS_VIOLATION")
    assert "Absturz in" in dialog.phase.text() and "crash" in dialog.result_text.toPlainText()
    dialog._launcher_report("[loader] [crash] armed\n[info] game exited with code 0 after 113.1s (quit)\n[crash] reason       TerminateProcess(0 = 0x0)")
    assert "kein Absturz" in dialog.phase.text()
    dialog.target.setCurrentIndex(dialog.target.findData("ego"))
    assert not dialog.code.isHidden()
    assert not more["install"].isVisible() and not more["diagnosis"].isVisible() and dialog.shared_carrier.isHidden()
    dialog.close()


def test_sprachwechsel_mit_offenem_baudialog(window, tmp_path):
    window.open_build()
    d = window.build_dialog
    d.target.setCurrentIndex(d.target.findData("ego"))
    d.read_game, d.status_command = True, fake_status(tmp_path)
    d.refresh_game_status()
    wait_until(lambda: d.status_job is None)
    d.name.setText("testedit9_kurven")
    d.note.setText("Turn 4 enger")
    d.code.setCurrentIndex(d.code.findData("paul_ricard"))
    window.change_language("en")
    neu = window.build_dialog
    assert neu is not d and neu.windowTitle() == "Build / package"
    assert neu.name.text() == "testedit9_kurven" and neu.note.text() == "Turn 4 enger"
    assert neu.code.currentData() == "paul_ricard" and neu.code.itemText(0).endswith("in game")
    assert "is not in the game yet" in neu.code_info.text()
    window.change_language("de")
    assert window.build_dialog.code.currentData() == "paul_ricard"


def test_swofty_programm_programmweit_gemerkt(window, tmp_path, monkeypatch):
    """Gewählte swofty.exe gilt für alle Projekte (QSettings), nicht nur für das Projekt, in dem sie gewählt wurde."""
    from PySide6.QtWidgets import QFileDialog
    from mapeditor.build import BuildDialog
    programm = tmp_path / "swofty.exe"
    programm.write_bytes(b"")
    monkeypatch.setattr("mapeditor.build.swofty_programm",
                        lambda p=None: __import__("pathlib").Path(p) if p and __import__("pathlib").Path(p).is_file() else None)
    gefragt = []
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (gefragt.append(1), (str(programm), ""))[1])
    assert BuildDialog(window).launcher_program() == programm and len(gefragt) == 1
    window.document.project.manifest.pop("bauen", None)      # anderes Projekt ohne gemerkten Pfad
    assert BuildDialog(window).launcher_program() == programm and len(gefragt) == 1


def test_traeger_aus_requires(tmp_path):
    """Träger ohne Baubericht: aus „requires“ des Strecken-Addons, neben dem Paket gesucht; schon im Launcher → nur
    einschalten; weder Datei noch installiert → klare Meldung."""
    import zipfile
    import pytest
    from mapeditor.adapter import swofty_traeger_plan
    paket = tmp_path / "strecke.zip"
    with zipfile.ZipFile(paket, "w") as z:
        z.writestr("swofty.json", json.dumps({"id": "mapeditor.strecke",
                                              "requires": [{"id": "mapeditor.traeger_1234abcd"}]}))
    with pytest.raises(ValueError):
        swofty_traeger_plan(paket)
    assert swofty_traeger_plan(paket, None, {"mapeditor.traeger_1234abcd"}) == (None, ["mapeditor.traeger_1234abcd"])
    traeger = tmp_path / "mapeditor_traeger_1234abcd.zip"
    with zipfile.ZipFile(traeger, "w") as z:
        z.writestr("swofty.json", json.dumps({"id": "mapeditor.traeger_1234abcd"}))
    assert swofty_traeger_plan(paket) == (traeger, [])


def test_flagge_option_und_dialog(window, tmp_path):
    """Flagge im Menü (docs/flagge.md): Bild wählen, Vorschau, Schalter --flagge, Entfernen."""
    from PySide6.QtGui import QImage
    from mapeditor.build import BuildDialog
    root = Path(__file__).resolve().parents[2] / "ego-werkzeuge"
    bild = tmp_path / "flagge.png"
    image = QImage(60, 40, QImage.Format_RGB32)
    image.fill(0xDD0000)
    assert image.save(str(bild))
    befehl = build_command(root, root, tmp_path / "b", tmp_path / "p", "f1", options={"flagge": str(bild)})
    assert befehl[befehl.index("--flagge") + 1] == str(bild.resolve())
    assert "--flagge" not in build_command(root, root, tmp_path / "b", tmp_path / "p", "f2", options={"flagge": ""})
    for falsch in (tmp_path / "fehlt.png", Path(__file__)):
        with pytest.raises(ValueError):
            build_command(root, root, tmp_path / "b", tmp_path / "p", "f3", options={"flagge": str(falsch)})
    dialog = BuildDialog(window)
    look = window.look_panel                   # Flagge seit 2.12.2026 in „Aussehen und Name“ (UX A7)
    look.load()
    assert dialog.options()["flagge"] == "" and not look.flag_clear.isEnabled()
    assert look.flag_preview.pixmap().isNull() and "eigene Flagge" not in dialog.look_summary.text()
    look.set_flag(str(bild), store=True)
    assert dialog.options()["flagge"] == str(bild) and look.flag_clear.isEnabled()
    assert not look.flag_preview.pixmap().isNull() and "flagge.png" in look.flag_text.text()
    assert "eigene Flagge" in dialog.look_summary.text()                  # Zusammenfassung folgt dem Projekt
    look.set_flag(str(tmp_path / "fehlt.png"))
    assert look.flag_preview.pixmap().isNull() and "fehlt.png" in look.flag_text.text()
    look.flag_clear.click()
    assert dialog.options()["flagge"] == "" and look.flag_file() is None
    dialog.close()



def test_launcher_ablauf_im_hintergrund(window, tmp_path, monkeypatch):
    """27.11.2026: „addons list“ läuft als Hintergrundschritt (fror das Fenster ein), der Dialog ist währenddessen
    beschäftigt (kein zweiter Bau, Abbrechen bei der Installation), das Spiel zeigt einen verständlichen Text."""
    import zipfile
    from mapeditor import build as build_modul
    from mapeditor.build import BuildDialog
    addon = tmp_path / "mapeditor_longer.zip"
    with zipfile.ZipFile(addon, "w") as z:
        z.writestr("swofty.json", json.dumps({"id": "mapeditor.longer",
                                              "requires": [{"id": "mapeditor.traeger_1234abcd"}]}))
    programm = tmp_path / "swofty.exe"
    programm.write_bytes(b"")
    gestartet = []

    class Signal:
        def __init__(self):
            self.ziele = []

        def connect(self, f):
            self.ziele.append(f)

        def emit(self, *a):
            for f in self.ziele:
                f(*a)

    class FakeJob:
        def __init__(self, parent=None):
            self.output, self.done = Signal(), Signal()

        def start(self, befehl):
            gestartet.append(befehl)

        def cancel(self):
            self.done.emit(-2, "")

        def deleteLater(self):
            pass

    monkeypatch.setattr(build_modul, "ProcessJob", FakeJob)
    dialog = BuildDialog(window)
    dialog.target.setCurrentIndex(dialog.target.findData("swofty"))
    monkeypatch.setattr(dialog, "launcher_program", lambda: programm)
    dialog.set_inject_target({"paket": str(addon), "optionen": {"ziel": "swofty"}})
    dialog.launcher_start(True)
    assert gestartet[-1] == [str(programm), "addons", "list"]           # nicht blockierend, eigener Schritt
    assert "add-ons" in dialog.phase.text() or "Addons" in dialog.phase.text()
    assert not dialog.start_button.isEnabled() and not dialog.play_button.isEnabled()
    # Liste zurück: Träger schon installiert → einschalten, Strecke installieren
    dialog.launcher_output.append("mapeditor.traeger_1234abcd 1.0 enabled\n")
    dialog.launcher_job.output.emit("")
    dialog.launcher_job.done.emit(0, "")
    assert gestartet[-1] == [str(programm), "addons", "enable", "mapeditor.traeger_1234abcd"]
    assert dialog.cancel_button.isEnabled() and not dialog.cancel_button.isHidden()
    for _ in range(2):                                                    # install + enable der Strecke
        dialog.launcher_job.done.emit(0, "")
    assert gestartet[-1][1:] == ["addons", "enable", "mapeditor.longer"]
    dialog.launcher_job.done.emit(0, "")
    assert gestartet[-1][1:] == ["run", "--apply"] and not dialog.cancel_button.isEnabled()
    assert "quit the game" in dialog.phase.text() or "Beenden" in dialog.phase.text()
    assert not dialog.start_button.isEnabled()
    dialog.launcher_job.done.emit(0, "")
    assert gestartet[-1][1:] == ["logs"]
    dialog.launcher_output.append("[info] game exited with code 0 after 10.0s (quit)\n")
    dialog.launcher_job.done.emit(0, "")
    assert dialog.launcher_job is None and dialog.start_button.isEnabled() and dialog.play_button.isEnabled()
    # Abbrechen während der Installation
    dialog.launcher_start(False)
    dialog.launcher_job.done.emit(0, "")                                  # Liste leer → Träger fehlt als Datei
    assert dialog.launcher_job is None and "mapeditor_traeger_1234abcd" in dialog.phase.text()
    (tmp_path / "mapeditor_traeger_1234abcd.zip").write_bytes(b"")
    with zipfile.ZipFile(tmp_path / "mapeditor_traeger_1234abcd.zip", "w") as z:
        z.writestr("swofty.json", json.dumps({"id": "mapeditor.traeger_1234abcd"}))
    dialog.launcher_start(False)
    dialog.launcher_job.done.emit(0, "")
    assert gestartet[-1][1:3] == ["addons", "install"]
    dialog.cancel_build()
    assert dialog.launcher_job is None and dialog.launcher_steps == [] and dialog.start_button.isEnabled()
    dialog.close()
