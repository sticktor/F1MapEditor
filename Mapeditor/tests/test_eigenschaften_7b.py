"""UX-Paket 7b (2.12.2026): Grundwerte vor Feinabstimmung (A10), Eingaben ohne Datenformat (P5)."""

import pytest
from PySide6.QtWidgets import QApplication

from mapeditor.i18n import setze_sprache
from mapeditor.project import Project
from mapeditor.window import BASIC_FIELDS, MainWindow, split_basic, transition_fields, transition_value
from conftest import EXAMPLES


@pytest.fixture
def beispiel(app, tmp_path, example_preview):
    project = Project.open(EXAMPLES / "teststrecke.json")
    project.manifest["versatz"] = [-591, 0, -473]
    project.save(tmp_path / "projekt")
    w = MainWindow(project, auto_preview=False)
    w.install_preview(example_preview)
    w.resize(1366, 728)
    w.show()
    QApplication.processEvents()
    yield w
    w.document.undo.setClean()
    w.close()


def kategorie(w, key):
    w.category.setCurrentIndex(w.category.findData(key))
    QApplication.processEvents()
    return [e[0] for e in w.properties.entries]


def versteckt(w):
    return [w.properties.entries[r][0] for r in range(w.properties.rowCount()) if w.properties.isRowHidden(r)]


def test_boxengasse_grundwerte_oben_feinabstimmung_eingeklappt(beispiel):
    w = beispiel
    keys = kategorie(w, "boxengasse")
    grund = [k for k in BASIC_FIELDS["boxengasse"] if k in keys]
    assert keys[:len(grund)] == grund and len(grund) == 10
    assert "verlauf" not in keys                                   # Verlauf nur im Diagramm (P5)
    fein = keys[len(grund):]
    assert set(versteckt(w)) == set(fein) and len(fein) == 20
    assert w.fine_toggle.isVisible() and w.fine_toggle.text() == "▸ Feinabstimmung · 20 weitere Felder"
    w.fine_toggle.click()
    assert versteckt(w) == [] and w.fine_toggle.text() == "▾ Feinabstimmung ausblenden"
    # der Zustand gilt je Kategorie in dieser Sitzung
    kategorie(w, "fahrbahn")
    assert not w.fine_toggle.isVisible() and versteckt(w) == []
    kategorie(w, "boxengasse")
    assert versteckt(w) == []
    w.fine_toggle.click()
    assert set(versteckt(w)) == set(fein)


def test_eigene_werte_in_der_feinabstimmung_werden_genannt(beispiel):
    w = beispiel
    w.document.edit("Mauer", lambda raw, meta: raw.setdefault("boxengasse", {}).update(mauer_hoehe=1.5))
    kategorie(w, "boxengasse")
    assert w.fine_toggle.text().endswith("· 1 mit eigenem Wert")


def test_meldung_bo08_oeffnet_die_feinabstimmung(beispiel):
    w = beispiel
    kategorie(w, "fahrbahn")
    (text, aktion), *_ = [a for a in w._issue_actions({"id": "BOX_LINIE_KURVE", "level": "Warnung", "text": "x"})]
    aktion()
    assert w.category.currentData() == "boxengasse" and versteckt(w) == []
    assert "pit_exit_boundary_m" in [e[0] for e in w.properties.entries]


def test_ideallinie_mittellinie_randstein_mit_grundwerten(beispiel):
    w = beispiel
    for key in ("ideallinie", "mittellinie", "randstein"):
        keys = kategorie(w, key)
        grund = [k for k in BASIC_FIELDS[key] if k in keys]
        assert keys[:len(grund)] == grund and versteckt(w) == keys[len(grund):], key
    assert kategorie(w, "ideallinie")[:3] == ["sicherheitsabstand_m", "randstein_nutzen", "mindestzeit"]
    # kleine Kategorien bleiben, wie sie sind
    for key in ("fahrbahn", "barriere", "drs", "kurven", "startaufstellung"):
        kategorie(w, key)
        assert not w.fine_toggle.isVisible() and versteckt(w) == [], key


def test_split_basic_ohne_aufteilung():
    eintraege = [("a", None, 1, "A"), ("b", None, 2, "B")]
    assert split_basic("fahrbahn", eintraege) == (eintraege, [])
    assert split_basic("ideallinie", [("schritt_m", None, 3, "")]) == ([("schritt_m", None, 3, "")], [])   # nur Fein


def test_ziellinie_am_stationscursor_statt_koordinaten(beispiel):
    w = beispiel
    keys = kategorie(w, "start_ziel")
    assert "punkt" not in keys and "s" in keys                     # „Start/finish at point [X,Z]“ ist weg (P5)
    assert w.finish_cursor_button.isVisible() and w.finish_cursor_button.isEnabled()
    assert not w.finish_clear_button.isVisible()
    w.set_station(500.0)
    vorschau = w.preview
    i = min(range(len(vorschau["s"])), key=lambda i: abs(vorschau["s"][i] - 500.0))
    w.finish_cursor_button.click()
    punkt = w.document.project.raw["start_ziel"]["punkt"]
    assert punkt == [round(vorschau["pos"][i][0], 1), round(vorschau["pos"][i][2], 1)]
    kategorie(w, "start_ziel")
    assert w.finish_clear_button.isVisible() and "Ziellinie fest bei X" in w.scope_hint.text()
    w.finish_clear_button.click()
    assert "punkt" not in w.document.project.raw["start_ziel"]
    w.document.undo.undo()
    w.document.undo.undo()
    assert "punkt" not in (w.document.project.raw.get("start_ziel") or {})


def test_ziellinie_braucht_aktuelle_vorschau(beispiel):
    w = beispiel
    w.document.edit("Name", lambda raw, meta: raw.update(name="Anders"))     # Vorschau jetzt veraltet
    vorher = dict(w.document.project.raw.get("start_ziel") or {})
    w.finish_at_cursor()
    assert (w.document.project.raw.get("start_ziel") or {}) == vorher
    assert "aktuelle Vorschau" in w.status_label.text()


def test_schlussluecke_und_garagenmodell_lesbar(beispiel):
    w = beispiel
    kategorie(w, "mittellinie")
    zeilen = {e[0]: r for r, e in enumerate(w.properties.entries)}
    assert w.properties.item(zeilen["schliessen"], 0).text() == "Schlusslücke"
    w.fine_toggle.click()
    kategorie(w, "boxengasse")
    zeilen = {e[0]: r for r, e in enumerate(w.properties.entries)}
    assert w.properties.item(zeilen["gebaeude_modell"], 0).text() == "Garagenmodell"
    setze_sprache("en")
    from mapeditor.ux import choice_text
    assert [choice_text(v) for v in ("verteilen", "fehler")] == ["spread over the lap", "stop with an error"]


def test_uebergang_hin_und_zurueck():
    for wert in (None, True, False, 35.5, {"anfang": 20, "ende": False}):
        assert transition_value(*transition_fields(wert)) == wert
    assert transition_value("aus", 30.0) is False and transition_value(None, 30.0) == 30.0
