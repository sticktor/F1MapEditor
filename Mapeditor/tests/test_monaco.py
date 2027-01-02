"""Monaco als Grundpaket nur für Monaco selbst (Nutzer 25.12.2026): Es steht nur zur Wahl, wenn die Vorlage oder das Projekt Monaco ist,
das Original bleibt dann immer erhalten. Der Verlauf allein lässt sich weiter in Silverstone bauen (Spieltest
ego-werkzeuge/ergebnisse/monaco_verlauf_test.md)."""

import copy

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QDialogButtonBox

from mapeditor import traeger
from mapeditor.build import BuildDialog
from mapeditor.templates import NewProjectDialog, SuggestionDialog, TemplateDialog
from mapeditor.traeger_ui import BaseChoice
from mapeditor.ux import help_sections
from test_build import builder   # noqa: F401  (Fixture: Fenster und Baudialog mit Bauattrappe)

MONACO = traeger.game_key("monaco")
SILVERSTONE = traeger.game_key("silverstone")
SPIELBERG = traeger.game_key("austria")
EINTRAEGE = [{"name": "Monaco", "code": "monaco", "pfad": "m.erp", "bruecke": False},
             {"name": "Österreich – Spielberg", "code": "austria", "pfad": "a.erp", "bruecke": False}]
IMPORT = {"art": "spielstrecke", "code": "monaco", "massstab": 1.0, "drehung_grad": 0.0, "original": {"stand": {"name": "x"}}}


@pytest.fixture
def mit_spiel(monkeypatch):
    """Grundpakete aus dem Spiel verfügbar (wie mit Werkzeugkasten), unabhängig von dieser Installation."""
    monkeypatch.setattr(traeger, "game_carriers_available", lambda toolkit=None: True)


def waehle(dialog, code):
    dialog.track.setCurrentIndex(next(i for i in range(dialog.track.count()) if (dialog.track.itemData(i) or {}).get("code") == code))


def test_monaco_nicht_fuer_andere_strecken(app, mit_spiel):
    for w in (BaseChoice(None, SILVERSTONE), NewProjectDialog(None, toolkit=None, base=SILVERSTONE).base,
              SuggestionDialog(None, toolkit=None, base=SILVERSTONE).base):
        assert w.can_choose(SPIELBERG) and not w.can_choose(MONACO)
        assert "nur beim Import von Monaco selbst" in w.combo.itemText(w.combo.findData(MONACO))      # ausgegraut mit Grund (2.1.2027)
    w = BaseChoice(None, SILVERSTONE)
    w.set_key(MONACO)                                            # altes Projekt mit Monaco: Rückfall auf die Vorgabe
    assert w.key() != MONACO
    assert MONACO not in {c["key"] for c in traeger.base_choices(None) if c["enabled"]}
    assert traeger.self_only(MONACO) == "monaco" and traeger.self_only(SPIELBERG) is None and traeger.self_only(None) is None


def test_monaco_wird_nicht_als_vorschlag_gemerkt(tmp_path):
    einstellungen = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    traeger.remember_base(einstellungen, SPIELBERG)
    traeger.remember_base(einstellungen, MONACO)
    assert einstellungen.value(traeger.BASE_SETTING) == SPIELBERG


def test_auswahl_zeigt_monaco_nur_fuer_sich_selbst(app, mit_spiel):
    w = BaseChoice(None, SPIELBERG, own_track="monaco")
    n = w.combo.findData(MONACO)
    assert w.key() == SPIELBERG and w.can_choose(MONACO) and w.combo.itemText(n).startswith("Monaco")
    assert w.combo.findData(traeger.game_key("zandvoort_reverse")) == n - 1               # bei den Spielstrecken, nicht unter „Download“
    w.set_key(MONACO)
    assert w.key() == MONACO and "2 × 2" not in w.info.text() and "Monaco" in w.info.text()
    w.set_own_track("monaco")                                    # noch einmal: kein zweiter Eintrag, Wahl bleibt
    assert w.key() == MONACO and sum(w.combo.itemData(i) == MONACO for i in range(w.combo.count())) == 1
    w.set_own_track("austria")
    assert not w.can_choose(MONACO) and w.key() != MONACO
    assert sum(w.combo.itemData(i) == MONACO for i in range(w.combo.count())) == 1


def test_vorlage_monaco_behaelt_das_original(app, mit_spiel):
    d = TemplateDialog(game_tracks=lambda: EINTRAEGE, base=SPIELBERG)
    d.show()
    d._load_game_tracks()
    d.kind.setCurrentIndex(d.kind.findData("spiel"))
    waehle(d, "monaco")
    assert d.track.currentText() == "Monaco" and d.base.key() == MONACO
    assert d.keep.isVisible() and d.keep.isChecked() and not d.keep.isEnabled() and d.keeps_original()
    assert "keine freie Fläche" in d.hint.text() and 'href="hilfe:monaco"' in d.hint.text()
    d._hilfe_link("hilfe:monaco")
    assert d._hilfe.current == "monaco"
    d._hilfe.close()
    # anderes Grundpaket: nur der Verlauf
    d.base.combo.setCurrentIndex(d.base.combo.findData(SILVERSTONE))
    assert d.base.key() == SILVERSTONE and not d.keep.isVisible() and not d.keeps_original()
    assert "Verlauf" in d.hint.text() and "Silverstone" in d.hint.text() and 'href="hilfe:monaco"' in d.hint.text()
    assert d.buttons.button(QDialogButtonBox.Ok).isEnabled()
    d.close()
    # eine andere Spielstrecke schlägt sich selbst vor, Monaco ist nicht mehr wählbar, die Wahl ist wieder frei
    d2 = TemplateDialog(game_tracks=lambda: EINTRAEGE, base=SILVERSTONE)
    d2._load_game_tracks()
    d2.kind.setCurrentIndex(d2.kind.findData("spiel"))
    waehle(d2, "monaco")
    waehle(d2, "austria")
    assert d2.base.key() == SPIELBERG and not d2.base.can_choose(MONACO) and d2.keep.isEnabled()


def test_vorlage_monaco_ohne_eigenes_grundpaket_in_silverstone(app, monkeypatch):
    """Lässt sich Monaco nicht wählen, bleibt der Verlauf im Ersatz-Grundpaket."""
    echt = traeger.base_choices
    monkeypatch.setattr(traeger, "base_choices", lambda toolkit, own_track=None: echt(toolkit))
    monkeypatch.setattr(traeger, "game_carriers_available", lambda toolkit=None: True)
    d = TemplateDialog(game_tracks=lambda: EINTRAEGE, base=SPIELBERG)
    d._load_game_tracks()
    d.kind.setCurrentIndex(d.kind.findData("spiel"))
    waehle(d, "monaco")
    assert traeger.ERSATZ_GRUNDPAKET["monaco"] == "silverstone" and d.base.key() == SILVERSTONE


def test_baudialog_sperrt_neubau_auf_monaco(builder, monkeypatch):  # noqa: F811
    """Monaco nur mit Monaco-Import; kann das Original nicht bleiben, ist der Bau gesperrt und sagt warum."""
    w, erster, _ = builder
    assert not erster.base.can_choose(MONACO)
    monkeypatch.setattr(traeger, "game_carriers_available", lambda toolkit=None: True)
    raw, manifest = w.document.project.raw, w.document.project.manifest
    raw["editor_import"] = copy.deepcopy(IMPORT)
    manifest.setdefault("bauen", {})["grundpaket"] = MONACO
    stand = {"original": {"behalten": True}}
    monkeypatch.setattr(BuildDialog, "_original_status", lambda self: stand["original"])
    d = BuildDialog(w)
    try:
        assert d.base.key() == MONACO and d.keep_original.isChecked() and not d.keep_original.isEnabled() and d.keeps_original()
        assert not d.self_only_problem() and "Monaco" not in d.field_error.text()
        stand["original"] = {"behalten": False, "grund": "The changed section at 100–200 m touches another part of the track at 900 m."}
        d._update_keep()
        assert not d.valid and "Monaco" in d.field_error.text() and "Streckenteil bei 900 m" in d.field_error.text()
        stand["original"] = {"behalten": True}
        d._update_keep()
        assert "Monaco" not in d.field_error.text()
    finally:
        d.close()


def test_hilfe_monaco(app):
    abschnitt = next(s for s in help_sections() if s["id"] == "monaco")
    assert "Hang" in abschnitt["text"] and "Neu aus Vorlage" in abschnitt["text"] and "Silverstone" in abschnitt["text"]
    assert "Nur der Verlauf" in abschnitt["text"]
