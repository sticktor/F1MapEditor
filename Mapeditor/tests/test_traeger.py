"""Trägerpaket einrichten: prüfen, ablegen, im Downloads-Ordner finden, Dialog und Aufruf beim Bauen."""

import json
from pathlib import Path
import zipfile

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

from mapeditor import traeger, traeger_ui
from mapeditor.i18n import tr
from test_build import builder, wait_until   # noqa: F401  (Fixture builder: Fenster mit Bauattrappe)


def make_zip(path, version="1.0.2", code="portimao", erp="portimao.erp", with_erp=True, author="Pajko"):
    manifest = {"author_name": author, "erp": erp, "track_code": code, "version": version}
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        if with_erp:
            archive.writestr(erp, b"x" * 2000)
    return Path(path)


@pytest.fixture(autouse=True)
def small_carrier(monkeypatch, tmp_path):
    monkeypatch.setattr(traeger, "MIN_SIZE", 0)       # Attrappen statt 2,9 GB
    monkeypatch.setenv("MAPEDITOR_TRAEGER", str(tmp_path / "ablage"))


def test_inspect_accepts_supported_versions_and_names_every_problem(tmp_path):
    good = traeger.inspect_carrier(make_zip(tmp_path / "a.zip"))
    assert good["ok"] and good["version"] == "1.0.2" and good["autor"] == "Pajko"
    assert traeger.inspect_carrier(make_zip(tmp_path / "b.zip", "1.0.0"))["ok"]
    old = traeger.inspect_carrier(make_zip(tmp_path / "c.zip", "0.9"))
    assert not old["ok"] and "0.9" in old["problem"] and "1.0.2" in old["problem"]
    other = traeger.inspect_carrier(make_zip(tmp_path / "d.zip", code="monza"))
    assert not other["ok"] and "monza" in other["problem"]
    assert not traeger.inspect_carrier(make_zip(tmp_path / "e.zip", with_erp=False))["ok"]
    (tmp_path / "f.zip").write_bytes(b"kein zip")
    assert not traeger.inspect_carrier(tmp_path / "f.zip")["ok"]
    with zipfile.ZipFile(tmp_path / "g.zip", "w") as archive:
        archive.writestr("x.txt", "x")
    assert not traeger.inspect_carrier(tmp_path / "g.zip")["ok"]


def test_too_small_download_is_not_taken_for_the_mod(tmp_path, monkeypatch):
    monkeypatch.setattr(traeger, "MIN_SIZE", 10_000_000)
    info = traeger.inspect_carrier(make_zip(tmp_path / "klein.zip"))
    assert not info["ok"] and info["problem"]


def test_candidates_skip_unfinished_downloads(tmp_path):
    folder = tmp_path / "downloads"
    folder.mkdir()
    make_zip(folder / "portimao.zip")
    make_zip(folder / "portimao_neu.zip")
    (folder / "portimao_neu.zip.crdownload").write_bytes(b"")
    make_zip(folder / "fremd.zip", code="monza")
    found = traeger.find_candidates(folder)
    assert [p.name for p, _ in found] == ["portimao.zip"]


def test_copy_keeps_source_and_leaves_no_part_file(tmp_path):
    source = make_zip(tmp_path / "quelle.zip")
    target = traeger.carrier_target("1.0.2")
    seen = []
    assert traeger.copy_carrier(source, target, seen.append, chunk=512)
    assert target.read_bytes() == source.read_bytes() and source.is_file() and seen[-1] == source.stat().st_size
    assert target.name == "portimao_1.0.2.zip" and not list(target.parent.glob("*.part"))
    other = tmp_path / "ablage" / "zwei.zip"
    assert not traeger.copy_carrier(source, other, cancelled=lambda: True, chunk=512)
    assert not other.exists() and not list(other.parent.glob("*.part"))


def test_space_problem_reported_before_copy(tmp_path, monkeypatch):
    class Usage:
        free = 1000
    monkeypatch.setattr(traeger.shutil, "disk_usage", lambda p: Usage)
    assert "free" in traeger.space_problem(tmp_path, 3_000_000_000).lower() or traeger.space_problem(tmp_path, 3_000_000_000)


def test_default_carrier_prefers_the_one_set_up_by_the_user(tmp_path):
    from mapeditor.adapter import default_carrier
    settings = QSettings()
    settings.remove(traeger.SETTING)
    assert default_carrier(tmp_path) == traeger.carrier_target()     # nichts eingerichtet: Soll-Ort der Nutzerablage
    mine = make_zip(tmp_path / "mein.zip")
    traeger.remember_carrier(settings, mine)
    assert default_carrier(tmp_path) == mine
    settings.remove(traeger.SETTING)


def test_dialog_copies_to_the_carrier_folder_and_remembers_it(app, tmp_path):
    settings = QSettings()
    settings.remove(traeger.SETTING)
    source = make_zip(tmp_path / "heruntergeladen.zip")
    dialog = traeger_ui.CarrierDialog(None, missing=tmp_path / "fehlt.zip", settings=settings)
    assert "fehlt.zip" in dialog.question.text()
    dialog.offer(source)
    assert not dialog.offer_card.isHidden() and "1.0.2" in dialog.offer_label.text() and "Pajko" in dialog.offer_label.text()
    dialog.copy_and_use()
    wait_until(lambda: dialog.result_path is not None, limit=8000)
    assert dialog.result_path == traeger.carrier_target("1.0.2") and dialog.result_path.is_file()
    assert traeger.saved_carrier(settings) == dialog.result_path and source.is_file()
    settings.remove(traeger.SETTING)


def test_dialog_use_in_place_and_rejects_wrong_mod(app, tmp_path):
    dialog = traeger_ui.CarrierDialog(None)
    dialog.offer(make_zip(tmp_path / "monza.zip", code="monza"))
    assert dialog.offer_card.isHidden() and "monza" in dialog.message.text() and dialog.offer_path is None
    good = make_zip(tmp_path / "ok.zip", "1.0.0")
    dialog.offer(good)
    assert "1.0.2" in dialog.offer_note.text()                       # ältere Version: Hinweis auf die empfohlene
    dialog.use_in_place()
    assert dialog.result_path == good


def test_download_button_opens_page_and_offers_a_stable_download(app, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(traeger_ui.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True)
    folder = tmp_path / "downloads"
    folder.mkdir()
    monkeypatch.setattr(traeger, "downloads_folder", lambda: folder)
    dialog = traeger_ui.CarrierDialog(None)
    dialog.start_download()
    assert opened == [traeger.CARRIER_URL] and not dialog.wait_label.isHidden()
    assert dialog.offer_path is None
    make_zip(folder / "portimao.zip")
    dialog.poll()                       # erste Sichtung: Größe merken
    assert dialog.offer_path is None
    dialog.poll()                       # Größe unverändert: fertig, anbieten
    assert dialog.offer_path == folder / "portimao.zip" and not dialog.timer.isActive()


def test_build_without_carrier_asks_and_uses_the_answer(builder, tmp_path, monkeypatch):
    w, d, mode = builder
    d.carrier.setText(str(tmp_path / "fehlt.zip"))
    assert not d.carrier_banner.isHidden()
    # Skripte und Tests fragen nie: der Bau meldet den fehlenden Träger und öffnet den Ordnerbereich
    w.interactive = False
    QTest.mouseClick(d.start_button, Qt.LeftButton)
    assert d.job is None and "fehlt.zip" in d.phase.text() and not d.paths_box.isHidden()
    # im echten Editor kommt die Abfrage; Antwort „Abbrechen“ bricht ab, ein Pfad setzt das Feld
    w.interactive = True
    asked = []
    monkeypatch.setattr(traeger_ui.CarrierDialog, "ask", staticmethod(lambda parent, missing, settings, toolkit=None: asked.append(missing) or None))
    QTest.mouseClick(d.start_button, Qt.LeftButton)
    assert asked and "fehlt.zip" in str(asked[0]) and d.job is None
    good = make_zip(tmp_path / "traeger_neu.zip")
    monkeypatch.setattr(traeger_ui.CarrierDialog, "ask", staticmethod(lambda parent, missing, settings, toolkit=None: good))
    QTest.mouseClick(d.start_button, Qt.LeftButton)
    assert d.carrier.text() == str(good) and d.carrier_banner.isHidden()


def make_game_zip(path, track="silverstone", with_erp=True):
    """Trägerpaket aus dem eigenen Spiel (``paket_tool.py spieltraeger``), wie ``spieltraeger.referenz_bauen`` es schreibt."""
    manifest = {"author_name": "Mapeditor", "erp": "silverref.erp", "track_code": "silverref", "version": "1.0.0",
                "mapeditor": {"spieltraeger": track, "stufe": 0}}
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        if with_erp:
            archive.writestr("silverref.erp", b"x" * 2000)
    return Path(path)


def test_inspect_accepts_a_carrier_from_the_own_game(tmp_path):
    info = traeger.inspect_carrier(make_game_zip(tmp_path / "s.zip"))
    assert info["ok"] and info["spiel"] == "silverstone" and info["version"] == "Silverstone"
    monaco = traeger.inspect_carrier(make_game_zip(tmp_path / "m.zip", track="monaco"))      # nur für Monaco selbst (test_monaco)
    assert monaco["ok"] and monaco["version"] == "Monaco"
    other = traeger.inspect_carrier(make_game_zip(tmp_path / "x.zip", track="ai_test_track"))
    assert not other["ok"] and "ai_test_track" in other["problem"]
    assert not traeger.inspect_carrier(make_game_zip(tmp_path / "e.zip", with_erp=False))["ok"]


def test_portimao_carrier_skips_game_carriers(tmp_path):
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    traeger.remember_carrier(settings, make_game_zip(tmp_path / "spiel.zip"))
    assert traeger.portimao_carrier(settings) is None          # gespeichert ist nur der Spielträger
    traeger.carrier_folder().mkdir(parents=True, exist_ok=True)
    mod = make_zip(traeger.carrier_target("1.0.2"))
    assert traeger.portimao_carrier(settings) == mod


def test_dialog_game_carrier_button_only_with_capable_toolkit_and_uses_existing_package(app, tmp_path):
    toolkit = tmp_path / "werkzeugkasten"
    (toolkit / "strecke").mkdir(parents=True)
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    ohne = traeger_ui.CarrierDialog(None, None, settings, toolkit)
    assert ohne.game_card.isHidden()                           # Werkzeugkasten ohne spieltraeger.py (öffentliches Programm)
    (toolkit / "strecke" / "spieltraeger.py").write_text("# Attrappe\n")
    dialog = traeger_ui.CarrierDialog(None, None, settings, toolkit)
    assert not dialog.game_card.isHidden() and dialog.game_track.count() == len(traeger.GAME_CARRIERS)
    dialog.game_track.setCurrentIndex(dialog.game_track.findData("silverstone"))
    traeger.carrier_folder().mkdir(parents=True, exist_ok=True)
    vorhanden = make_game_zip(traeger.game_carrier_target("silverstone"))
    dialog.build_game_carrier("silverstone")                   # schon gebaut: sofort übernehmen und merken
    assert dialog.result_path == vorhanden and traeger.saved_carrier(settings) == vorhanden


def test_dialog_game_carrier_needs_no_portimao_mod(app, tmp_path, monkeypatch):
    """Seit 1.12.2026 zeichnet der Bau die Menübilder selbst: der Knopf startet ohne Portimão-Mod den Werkzeugaufruf."""
    toolkit = tmp_path / "werkzeugkasten"
    (toolkit / "strecke").mkdir(parents=True)
    (toolkit / "strecke" / "spieltraeger.py").write_text("# Attrappe")
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    gestartet = []
    from mapeditor import adapter
    monkeypatch.setattr(adapter.ProcessJob, "start", lambda self, command, payload=None: gestartet.append(list(command)))
    dialog = traeger_ui.CarrierDialog(None, None, settings, toolkit)
    dialog.build_game_carrier("silverstone")
    assert gestartet and "spieltraeger" in gestartet[0] and "--ui-traeger" not in gestartet[0]
    assert str(traeger.game_carrier_target("silverstone")) in gestartet[0]


# ---------------------------------------------------------------------------- Grundpaket wählen (1.12.2026)
def test_base_choices_explain_every_entry_and_grey_out_planned_tracks(tmp_path):
    toolkit = tmp_path / "werkzeugkasten"
    (toolkit / "strecke").mkdir(parents=True)
    ohne = {c["key"]: c for c in traeger.base_choices(toolkit)}
    assert ohne["portimao"]["enabled"] and not ohne["spiel:silverstone"]["enabled"]   # öffentliches Programm ohne Datei
    (toolkit / "strecke" / "spieltraeger.py").write_text("# Attrappe")
    mit = {c["key"]: c for c in traeger.base_choices(toolkit)}
    assert mit["spiel:silverstone"]["enabled"] and "620 MB" in mit["spiel:silverstone"]["tip"]
    for track in traeger.PLANNED_GAME_CARRIERS:
        assert not mit["spiel:" + track]["enabled"] and mit["spiel:" + track]["tip"]
    # ungeeignete (Monaco) ausgegraut mit dem Grund (zweiter Erstnutzer-Test, Befund 24); wählbar nur für den eigenen Import
    for track in traeger.UNSUITABLE_GAME_CARRIERS:
        eintrag = mit["spiel:" + track]
        assert not eintrag["enabled"] and eintrag["label"] == "Monaco · nur beim Import von Monaco selbst" and "Monaco" in eintrag["tip"]
        eigen = {c["key"]: c for c in traeger.base_choices(toolkit, track)}["spiel:" + track]
        assert eigen["enabled"] and eigen["label"] == "Monaco"
    assert mit["spiel:bahrain"]["enabled"]
    # Basistest 2.12.2026: alle Kalenderstrecken außer Monaco wählbar, seit 25.12.2026 auch die drei Rückwärtsstrecken
    assert mit["spiel:abu_dhabi"]["enabled"] and mit["spiel:austria"]["enabled"] and len(traeger.GAME_CARRIERS) == 27
    assert mit["spiel:zandvoort_reverse"]["enabled"] and mit["spiel:zandvoort_reverse"]["label"] == tr("{track} (reverse)", track="Zandvoort")
    assert traeger.track_name("austria_reverse") == tr("{track} (reverse)", track="Spielberg") and traeger.track_name("neue_strecke") == "Neue Strecke"
    assert not set(traeger.GAME_CARRIERS) & (set(traeger.PLANNED_GAME_CARRIERS) | set(traeger.UNSUITABLE_GAME_CARRIERS))
    assert all(c["tip"].strip() and c["label"].strip() for c in mit.values())
    assert traeger.game_track("spiel:silverstone") == "silverstone" and traeger.game_track("portimao") is None


def test_key_for_carrier_and_extraction_need(tmp_path):
    traeger.carrier_folder().mkdir(parents=True, exist_ok=True)
    assert traeger.key_for_carrier(make_zip(tmp_path / "p.zip")) == "portimao"
    assert traeger.key_for_carrier(make_game_zip(tmp_path / "s.zip")) == "spiel:silverstone"
    assert traeger.key_for_carrier(tmp_path / "fehlt.zip") == traeger.FILE_KEY
    ziel = traeger.carrier_for_key("spiel:silverstone")
    assert ziel == traeger.game_carrier_target("silverstone") and traeger.needs_extraction("spiel:silverstone", ziel)
    make_game_zip(ziel)
    assert not traeger.needs_extraction("spiel:silverstone", ziel) and not traeger.needs_extraction("portimao", None)


def test_default_base_prefers_last_choice_then_set_up_carrier(tmp_path):
    toolkit = tmp_path / "werkzeugkasten"
    (toolkit / "strecke").mkdir(parents=True)
    (toolkit / "strecke" / "spieltraeger.py").write_text("# Attrappe")
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    assert traeger.default_base(settings, toolkit) == "spiel:silverstone"      # nichts eingerichtet: ohne Download
    traeger.carrier_folder().mkdir(parents=True, exist_ok=True)
    make_zip(traeger.carrier_target("1.0.2"))
    assert traeger.default_base(settings, toolkit) == "portimao"
    # zuletzt gewählt, aber noch nicht extrahiert: lieber das fertige (zweiter Erstnutzer-Test, Befund 34: Monza statt Silverstone)
    traeger.remember_base(settings, "spiel:monza")
    assert traeger.default_base(settings, toolkit) == "portimao"
    traeger.carrier_target("1.0.2").unlink()
    assert traeger.default_base(settings, toolkit) == "spiel:monza"            # nichts ist fertig: die letzte Wahl
    make_game_zip(traeger.game_carrier_target("silverstone"))
    assert traeger.default_base(settings, toolkit) == "spiel:silverstone"
    make_game_zip(traeger.game_carrier_target("monza"), "monza")
    assert traeger.default_base(settings, toolkit) == "spiel:monza"            # extrahiert: wieder die letzte Wahl
    make_zip(traeger.carrier_target("1.0.2"))
    traeger.remember_base(settings, "spiel:monaco")                            # nur für Monaco selbst: wird nicht gemerkt
    assert traeger.default_base(settings, toolkit) == "spiel:monza"
    settings.setValue(traeger.BASE_SETTING, "spiel:monaco")                    # auch ein alter Eintrag ist kein Vorschlag
    assert traeger.default_base(settings, toolkit) == "portimao"


def test_base_choice_widget_has_tooltips_and_skips_planned_entries(app, tmp_path):
    toolkit = tmp_path / "werkzeugkasten"
    (toolkit / "strecke").mkdir(parents=True)
    (toolkit / "strecke" / "spieltraeger.py").write_text("# Attrappe")
    w = traeger_ui.BaseChoice(toolkit, "spiel:silverstone")
    assert w.key() == "spiel:silverstone" and "Silverstone" in w.info.text() and w.combo.toolTip()
    for i in range(w.combo.count()):
        assert w.combo.itemData(i, Qt.ToolTipRole)
    w.set_key("spiel:monaco")
    assert w.key() == "portimao"
    seen = []
    w.changed.connect(seen.append)
    w.combo.setCurrentIndex(w.combo.findData("spiel:silverstone"))
    assert seen == ["spiel:silverstone"]
    w.set_note("Hinweis")
    assert w.info.text().endswith("Hinweis")


def test_new_dialogs_offer_the_base_package(app, tmp_path):
    from mapeditor.templates import NewProjectDialog, SuggestionDialog, TemplateDialog
    toolkit = tmp_path / "werkzeugkasten"
    (toolkit / "strecke").mkdir(parents=True)
    (toolkit / "strecke" / "spieltraeger.py").write_text("# Attrappe")
    assert NewProjectDialog(None, toolkit, "spiel:silverstone").values() == {"grundpaket": "spiel:silverstone"}
    assert SuggestionDialog(None, 1, toolkit, "portimao").values()["grundpaket"] == "portimao"
    assert TemplateDialog(None, None, toolkit, "spiel:silverstone").values()["grundpaket"] == "spiel:silverstone"


def test_project_base_package_reaches_build_dialog_and_3d_carrier(app, tmp_path):
    from mapeditor.adapter import carrier_path
    from mapeditor.build import BuildDialog
    from mapeditor.project import Project
    from mapeditor.window import MainWindow
    from conftest import EXAMPLES
    project = Project.open(EXAMPLES / "teststrecke.json")
    project.manifest["bauen"] = {"grundpaket": "spiel:silverstone"}
    w = MainWindow(project, auto_preview=False)
    try:
        d = BuildDialog(w)
        if traeger.game_carriers_available(d.toolkit_root):
            assert d.base.key() == "spiel:silverstone"
            assert d.carrier.text() == str(traeger.game_carrier_target("silverstone"))
            assert "Carrier" not in d.field_error.text() and d.carrier_banner.isHidden()
            assert "extracts" in d.base.info.text() or "extrahiert" in d.base.info.text()
            # geteilter Träger: bei Spielträgern ohne Wirkung, daher aus und erklärt
            assert not d.shared_carrier.isEnabled() and d.options()["traeger_teilen"] is False
            d.base.combo.setCurrentIndex(d.base.combo.findData("portimao"))
            assert d.carrier.text() != str(traeger.game_carrier_target("silverstone"))
            assert d.shared_carrier.isEnabled()
        d.close()
        traeger.carrier_folder().mkdir(parents=True, exist_ok=True)
        ziel = make_game_zip(traeger.game_carrier_target("silverstone"))
        assert carrier_path({"bauen": {"grundpaket": "spiel:silverstone"}}) == ziel
    finally:
        w.document.undo.setClean()
        w.close()


def test_build_extracts_the_game_base_package_first(builder, tmp_path, monkeypatch):
    w, d, mode = builder
    if not traeger.game_carriers_available(d.toolkit_root):
        pytest.skip("Werkzeugkasten ohne spieltraeger.py")
    from mapeditor import adapter
    gestartet = []
    original = adapter.ProcessJob.start
    def start(self, command, payload=None):
        if "spieltraeger" in command:
            gestartet.append(list(command))
            return
        return original(self, command, payload)
    monkeypatch.setattr(adapter.ProcessJob, "start", start)
    d.base.combo.setCurrentIndex(d.base.combo.findData("spiel:silverstone"))
    ziel = traeger.game_carrier_target("silverstone")
    assert d.carrier.text() == str(ziel) and d.carrier_banner.isHidden()
    QTest.mouseClick(d.start_button, Qt.LeftButton)
    assert gestartet and gestartet[0][-2:] == ["silverstone", str(ziel)] and d.job is not None
    extraktion = d.job
    make_game_zip(ziel)                                    # „Extraktion“ fertig: danach läuft der Bau von selbst weiter
    extraktion.done.emit(0, "")
    assert d.job is not None and d.job is not extraktion                      # Vorprüfung des Baus läuft
    assert d.base.key() == "spiel:silverstone" and Path(d.carrier.text()) == ziel
    assert w.document.project.manifest["bauen"]["grundpaket"] == "spiel:silverstone"
    wait_until(lambda: d.state in ("ok", "error", "cancelled", "mit_traegerabweichung") or d.job is None, limit=20000)


def test_dialog_tall_enough_for_wrapped_text(app, tmp_path):
    """UX L13 (2.12.2026): Nach resize(640, 10) blieb der Dialog 219 px hoch, Einleitung, Karte „ohne Download“ und
    Knöpfe waren gequetscht. Jetzt wächst er beim Zeigen und wenn später Karten erscheinen."""
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QAbstractButton, QLabel
    toolkit = tmp_path / "werkzeugkasten"
    (toolkit / "strecke").mkdir(parents=True)
    (toolkit / "strecke" / "spieltraeger.py").write_text("# Attrappe")
    dialog = traeger_ui.CarrierDialog(None, None, QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat), toolkit)

    def gequetscht():
        befund = []
        for label in dialog.findChildren(QLabel):
            if label.isVisible() and label.text().strip() and label.wordWrap() and \
                    label.heightForWidth(label.width()) > label.height() + 2:
                befund.append(label.text()[:40])
        for button in dialog.findChildren(QAbstractButton):
            if button.isVisible() and (button.height() + 2 < button.minimumSizeHint().height() or
                                       button.mapTo(dialog, QPoint(0, button.height())).y() > dialog.height() + 1):
                befund.append(button.text())
        return befund

    try:
        dialog.show()
        wait_until(lambda: not gequetscht(), limit=3000)
        assert dialog.height() > 250 and not gequetscht()
        dialog.offer(make_zip(tmp_path / "ok.zip"))                  # Angebotskarte erscheint später
        wait_until(lambda: not dialog.offer_card.isHidden() and not gequetscht(), limit=3000)
        assert not gequetscht()
    finally:
        dialog.close()


def test_dialog_offers_the_own_game_first(app, tmp_path):
    """Nutzer 2.12.2026: „Build from my game“ ist die Hauptoption – Karte oben, Akzentknopf, Silverstone vorgewählt;
    der Portimão-Mod folgt als „Oder: …“. Ohne spieltraeger.py bleibt der Mod allein (ohne „Oder“)."""
    toolkit = tmp_path / "werkzeugkasten"
    (toolkit / "strecke").mkdir(parents=True)
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    ohne = traeger_ui.CarrierDialog(None, None, settings, toolkit)
    assert ohne.game_card.isHidden() and not ohne.mod_title.text().startswith("Oder")
    (toolkit / "strecke" / "spieltraeger.py").write_text("# Attrappe")
    dialog = traeger_ui.CarrierDialog(None, None, settings, toolkit)
    try:
        dialog.show()
        wait_until(lambda: dialog.game_card.height() > 0, limit=2000)
        oben = lambda w: w.mapTo(dialog, w.rect().topLeft()).y()
        assert oben(dialog.game_card) < oben(dialog.mod_title) < oben(dialog.choose_button)
        assert dialog.mod_title.text().startswith("Oder")
        assert dialog.game_track.currentData() == traeger.DEFAULT_GAME_CARRIER
        assert dialog.game_buttons[0].styleSheet() == traeger_ui.PRIMARY_STYLE
        assert dialog.choose_button.styleSheet() == "" and dialog.windowTitle() == "Grundpaket einrichten"
    finally:
        dialog.close()


def test_base_list_groups_own_game_first_and_marks_ready_tracks(app, tmp_path):
    """UX E7/E9 (2.12.2026): Überschriften (nicht wählbar), eigenes Spiel zuerst, extrahierte mit „bereit“; die
    Infozeile nennt die Unterschiede zum Portimão-Mod."""
    toolkit = tmp_path / "werkzeugkasten"
    (toolkit / "strecke").mkdir(parents=True)
    (toolkit / "strecke" / "spieltraeger.py").write_text("# Attrappe")
    traeger.carrier_folder().mkdir(parents=True, exist_ok=True)
    make_game_zip(traeger.game_carrier_target("silverstone"))
    w = traeger_ui.BaseChoice(toolkit, "spiel:silverstone", with_file=True)
    texte = [w.combo.itemText(i) for i in range(w.combo.count())]
    kopf = [i for i in range(w.combo.count()) if w.combo.itemData(i) is None]
    assert [texte[i] for i in kopf] == ["Aus deinem F1 25 · ohne Download", "Download", "Sonstiges"]
    assert all(not (w.combo.model().item(i).flags() & Qt.ItemIsSelectable) for i in kopf)
    assert kopf[0] == 0 and w.combo.findData("spiel:melbourne") == 1
    assert w.combo.findData("portimao") > kopf[1] > w.combo.findData("spiel:abu_dhabi")
    assert texte[w.combo.findData("spiel:silverstone")] == "Silverstone · bereit" and texte[w.combo.findData("spiel:monza")] == "Monza"
    assert "Anders als beim Portimão-Mod" in w.info.text() and "0,5 bis 0,9 GB" in w.info.text()
    w.set_key("portimao")
    assert "Anders als" not in w.info.text()
    w.set_key(None)
    assert w.key() == "portimao"


def test_template_with_game_track_suggests_the_same_base_package(app, tmp_path):
    """UX E8: Vorlage Spielstrecke → dieselbe Strecke als Grundpaket, bis der Nutzer selbst wählt."""
    from mapeditor.templates import TemplateDialog
    toolkit = tmp_path / "werkzeugkasten"
    (toolkit / "strecke").mkdir(parents=True)
    (toolkit / "strecke" / "spieltraeger.py").write_text("# Attrappe")
    strecken = [{"code": "monza", "name": "Monza", "datei": "monza.erp", "bruecke": False},
                {"code": "portimao", "name": "Portimão", "datei": "portimao.erp", "bruecke": False}]
    d = TemplateDialog(None, lambda: strecken, toolkit, "portimao")
    d.kind.setCurrentIndex(d.kind.findData("spiel"))
    d.track.setCurrentIndex(0)
    assert d.values()["grundpaket"] == "spiel:monza" and "Monza selbst" in d.hint.text()
    d.track.setCurrentIndex(1)                                  # kein Grundpaket aus dem Spiel: bleibt Monza
    assert d.values()["grundpaket"] == "spiel:monza"
    d.base.combo.setCurrentIndex(d.base.combo.findData("portimao"))   # Nutzer wählt selbst
    d.track.setCurrentIndex(0)
    assert d.values()["grundpaket"] == "portimao"
