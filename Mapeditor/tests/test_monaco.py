"""Monaco (4.12.2026, Nutzer): nicht als Grundpaket ausgeliefert, der Verlauf bleibt als Vorlage („nur Verlauf“) und
wird in Silverstone gebaut (Spieltest ego-werkzeuge/ergebnisse/monaco_verlauf_test.md); Hilfe „Warum nicht Monaco?“."""

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QDialogButtonBox

from mapeditor import traeger
from mapeditor.templates import NewProjectDialog, SuggestionDialog, TemplateDialog
from mapeditor.traeger_ui import BaseChoice
from mapeditor.ux import help_sections

MONACO = traeger.game_key("monaco")
SILVERSTONE = traeger.game_key("silverstone")
SPIELBERG = traeger.game_key("austria")
EINTRAEGE = [{"name": "Monaco", "code": "monaco", "pfad": "m.erp", "bruecke": False},
             {"name": "Österreich – Spielberg", "code": "austria", "pfad": "a.erp", "bruecke": False}]


@pytest.fixture
def mit_spiel(monkeypatch):
    """Grundpakete aus dem Spiel verfügbar (wie mit Werkzeugkasten), unabhängig von dieser Installation."""
    monkeypatch.setattr(traeger, "game_carriers_available", lambda toolkit=None: True)


def test_monaco_nicht_in_der_grundpaket_auswahl(app, mit_spiel):
    for w in (BaseChoice(None, SILVERSTONE), NewProjectDialog(None, toolkit=None, base=SILVERSTONE).base,
              SuggestionDialog(None, toolkit=None, base=SILVERSTONE).base):
        assert w.combo.findData(MONACO) < 0 and w.combo.findData(SPIELBERG) >= 0
    w = BaseChoice(None, SILVERSTONE)
    w.set_key(MONACO)                                            # altes Projekt mit Monaco: Rückfall auf die Vorgabe
    assert w.key() != MONACO
    assert MONACO not in {c["key"] for c in traeger.base_choices(None)}
    einstellungen = QSettings()
    einstellungen.setValue(traeger.BASE_SETTING, MONACO)
    assert traeger.default_base(einstellungen, None) != MONACO


def test_vorlage_monaco_nur_verlauf_in_silverstone(app, mit_spiel):
    d = TemplateDialog(game_tracks=lambda: EINTRAEGE, base=SPIELBERG)
    d._load_game_tracks()
    d.kind.setCurrentIndex(d.kind.findData("spiel"))
    d.track.setCurrentIndex(next(i for i in range(d.track.count()) if (d.track.itemData(i) or {}).get("code") == "monaco"))
    assert "nur Verlauf" in d.track.currentText()
    assert traeger.ERSATZ_GRUNDPAKET["monaco"] == "silverstone" and d.base.key() == SILVERSTONE
    assert d.buttons.button(QDialogButtonBox.Ok).isEnabled()
    text = d.hint.text()
    assert "Hang" in text and "Silverstone" in text and "Baku" not in text and 'href="hilfe:monaco"' in text
    d._hilfe_link("hilfe:monaco")
    assert d._hilfe.current == "monaco"
    d._hilfe.close()
    # eine andere Spielstrecke schlägt sich selbst als Grundpaket vor (UX E8), wie bisher
    d2 = TemplateDialog(game_tracks=lambda: EINTRAEGE, base=SILVERSTONE)
    d2._load_game_tracks()
    d2.kind.setCurrentIndex(d2.kind.findData("spiel"))
    d2.track.setCurrentIndex(next(i for i in range(d2.track.count()) if (d2.track.itemData(i) or {}).get("code") == "austria"))
    assert d2.base.key() == SPIELBERG and "nur Verlauf" not in d2.track.currentText()


def test_hilfe_warum_nicht_monaco(app):
    abschnitt = next(s for s in help_sections() if s["id"] == "monaco")
    assert "Hang" in abschnitt["text"] and "Neu aus Vorlage" in abschnitt["text"] and "Silverstone" in abschnitt["text"]
    assert "nicht in der Liste" in abschnitt["text"]
