"""Hilfen für Neulinge (Erstnutzer-Test 28.12.2026, Befunde 13, 14 und 22, Swofty im Baudialog; 29.12.2026)."""
import re

import pytest
from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QApplication, QLabel, QSplitter, QWidget

from mapeditor import assistenten, build, suchwoerter, umgebung
from mapeditor.build import BuildDialog
from mapeditor.i18n import setze_sprache, tr
from mapeditor.project import Project
from mapeditor.umgebung_ui import EnvironmentPanel
from mapeditor.window import MainWindow

from conftest import EXAMPLES

PUNKTE = [[0, 0], [500, 40], [800, -120], [950, -420], [700, -700], [300, -560], [-150, -650], [-420, -300]]


def _modell(name, kategorie, **mehr):
    return dict({"modell": "eaid://x/%s.gfxmodel" % name, "name": name, "familie": "", "kategorie": kategorie, "groesse": [10, 5, 8]}, **mehr)


KATALOG = {"modelle": [
    _modell("core_kit_grandstand_b_a", "gebaeude"), _modell("grandstand_small_a", "sonstiges"), _modell("tent_grandstand_a", "zelt"),
    _modell("st_oak_a_01", "baum"), _modell("st_palm_a_01", "palme"), _modell("core_dressing_floodlight_a", "licht"),
    _modell("mad_building_historic_a", "gebaeude"), _modell("core_dressing_adboard_a", "sonstiges")]}


@pytest.fixture
def fenster(app):
    w = MainWindow(Project(), auto_preview=False)
    w.resize(1600, 900)
    w.show()
    w.set_workspace("strecke")
    yield w
    w.document.undo.setClean()
    w.close()


def _punkte(w, anzahl):
    w.document.edit("Punkte", lambda raw, _m: raw.__setitem__("mittellinie", {"art": "kontrollpunkte", "punkte": PUNKTE[:anzahl]}))


def _geschlossen(w, anzahl=8):
    _punkte(w, anzahl)
    w.toggle_closed()
    QApplication.processEvents()


# ------------------------------------------------------------------ 13: Katalog
def _finde(eingabe):
    modelle = []
    for m in KATALOG["modelle"]:
        t = suchwoerter.Suchtext((m["name"], m["modell"]), m["name"], umgebung.kategorie(m))
        t.modell = m["name"]
        modelle.append(t)
    return [t.modell for t in suchwoerter.treffer(eingabe, modelle)]


TRIBUENEN = ["core_kit_grandstand_b_a", "grandstand_small_a", "tent_grandstand_a"]


@pytest.mark.parametrize("eingabe, namen", [
    *((wort, TRIBUENEN) for wort in ("Tribüne", "TRIBÜNEN", "tribune", "tribuene", "Trib", "관중석", "grandstand")),
    ("Baum", ["st_oak_a_01", "st_palm_a_01"]), ("Bäume", ["st_oak_a_01", "st_palm_a_01"]), ("kleine Tribüne", ["grandstand_small_a"]),
    ("Kirche", ["mad_building_historic_a"]), ("oak", ["st_oak_a_01"]), ("xyzxyz", []), ("", [m["name"] for m in KATALOG["modelle"]])])
def test_suche_versteht_gaengige_woerter(eingabe, namen):
    assert _finde(eingabe) == namen


def test_tribuenen_haben_eine_eigene_kategorie(app):
    panel = EnvironmentPanel()
    panel.set_catalog(KATALOG)
    assert [panel.category.itemText(i) for i in range(3)] == ["Alle Kategorien", "Eigene Modelle", "Tribünen"]
    zaehlen = lambda key: panel.category.setCurrentIndex(panel.category.findData(key)) or panel.list.count()        # noqa: E731
    assert (zaehlen("tribuene"), zaehlen("gebaeude"), zaehlen("zelt")) == (2, 1, 1)
    assert KATALOG["modelle"][0]["kategorie"] == "gebaeude"           # der Katalog selbst bleibt, wie der Bau ihn kennt


def test_leere_liste_erklaert_sich(app):
    panel = EnvironmentPanel()
    assert not panel.list_note.isHidden() and panel.list_note.text() == "Katalog noch nicht geladen"
    panel.show_loading("Katalog wird geladen …\nDas dauert etwas.")
    assert "wird geladen" in panel.list_note.text() and "<br>" in panel.list_note.text()
    panel.set_catalog(None, "Katalog nicht verfügbar: <Ordner>")
    assert panel.list_note.text() == "Katalog nicht verfügbar: &lt;Ordner&gt;"
    panel.set_catalog(KATALOG)
    assert panel.list_note.isHidden() and panel.list.count() == 8
    panel.search.setText("xyzxyz")
    panel.fill_list()
    assert panel.list.count() == 0 and "„xyzxyz“" in panel.list_note.text() and not panel.list_note.isHidden()
    panel.category.setCurrentIndex(2)
    panel.list_note.linkActivated.emit("#alle")
    assert panel.list.count() == 8 and panel.search.text() == "" and panel.category.currentIndex() == 0 and panel.list_note.isHidden()


def test_ladehinweis_liegt_auch_im_kleinen_fenster_im_bild(fenster):
    """Der Hinweis stand unter der Liste, beim Agenten außerhalb des sichtbaren Bereichs."""
    fenster.resize(1280, 720)
    _geschlossen(fenster)                                              # ein leeres Projekt blendet den unteren Bereich aus
    fenster.set_workspace("umgebung")
    panel = fenster.env_panel
    panel.set_catalog(None, "")
    panel.show_loading("Katalog wird geladen …")
    for _ in range(5):
        QApplication.processEvents()
    note = panel.list_note
    zeile = QRect(note.mapTo(panel.viewport(), QPoint(0, 0)), QSize(note.width(), note.fontMetrics().height()))
    assert note.isVisible() and note.alignment() & Qt.AlignTop and panel.viewport().rect().contains(zeile)


# ------------------------------------------------------------------ 14: nächste Schritte
def test_leiste_erscheint_nach_dem_schliessen(fenster):
    _punkte(fenster, 8)
    fenster.map.fit_track()
    QApplication.processEvents()
    assert fenster.next_steps.isHidden() and fenster.map.track_visible()
    fenster.toggle_closed()
    for _ in range(5):
        QApplication.processEvents()
    assert fenster.next_steps.isVisible() and "Nächste Schritte" in fenster.next_steps.title.text()
    assert "lang" in fenster.next_steps.title.text() and "Formel 1" not in fenster.next_steps.title.text()
    # verdeckt nichts: eigene Zeile unter der Karte, die Strecke bleibt ganz im Bild
    assert fenster.next_steps.geometry().top() >= fenster.map.geometry().bottom() and fenster.map.track_visible()
    fenster.next_steps.close_button.click()
    assert fenster.next_steps.isHidden()
    fenster.document.undo.undo()                                       # wieder offen, wieder geschlossen: bleibt weg
    fenster.document.undo.redo()
    QApplication.processEvents()
    assert fenster.next_steps.isHidden()
    fenster.apply_feature("naechste_schritte", False)
    fenster.apply_feature("naechste_schritte", True)                   # Ansicht → Automatik holt sie zurück
    assert fenster.next_steps.isVisible()


def test_leiste_nennt_unpassende_laenge(fenster, monkeypatch):
    _geschlossen(fenster, 4)
    text = fenster.next_steps.title.text()
    assert "Formel 1: 3,3 bis 7,0 km" in text and "skalieren" in text
    gerufen = []
    monkeypatch.setattr(fenster, "scale_track", lambda: gerufen.append(1))
    fenster.next_steps.title.linkActivated.emit("skalieren")
    assert gerufen == [1]


def test_leiste_nicht_bei_geoeffneten_projekten_und_je_projekt_neu(fenster):
    fenster.replace_project(Project.open(EXAMPLES / "teststrecke.json"))
    QApplication.processEvents()
    assert fenster.document.project.closed and fenster.next_steps.isHidden()
    fenster.document.undo.setClean()
    fenster.replace_project(Project())
    _geschlossen(fenster)
    assert fenster.next_steps.isVisible()


def test_haken_kommen_aus_dem_projekt(fenster, monkeypatch):
    _geschlossen(fenster)
    fertig = set()
    monkeypatch.setattr(assistenten, "zustand", lambda _m, _e, aid: {"x": 1} if aid in fertig else None)
    knopf = fenster.next_steps.buttons
    fenster._update_next_steps()
    assert knopf["auslauf"].text() == "Auslauf und Randsteine"
    fertig.add("auslauf")
    fenster._update_next_steps()
    assert knopf["auslauf"].text() == "Jetzt die Randsteine"
    fertig.add("randstein")
    fenster.document.project.playtests.append({"id": "1", "bau_status": sorted(build.GOOD_BUILDS)[0]})
    fenster._update_next_steps()
    assert knopf["auslauf"].text() == "✓ Auslauf und Randsteine" and knopf["bauen"].text() == "✓ Für das Spiel bauen"
    assert knopf["3d"].text() == "In 3D ansehen"


def test_schritt_oeffnet_den_assistenten_und_wartet_auf_die_vorschau(fenster, monkeypatch):
    """Der Neuling klickt sofort nach dem Schließen; bisher kam „Close the lap and wait for the preview first“."""
    _geschlossen(fenster)
    fenster.preview_timer.start(60_000)                                # Vorschau steht noch aus
    fenster.next_steps.buttons["auslauf"].click()
    assert fenster.category.currentData() == "assistenten" and fenster._assistant_wartend == "auslauf"
    karte = fenster.assistant_panel.karte("auslauf")
    assert not karte.preview_button.isEnabled()
    fenster._assistant_ohne_vorschau()                                 # Strecke nicht berechenbar: nicht endlos warten
    assert karte.preview_button.isEnabled() and fenster._assistant_wartend is None
    fenster.preview_timer.stop()
    gerechnet = []
    monkeypatch.setattr(fenster, "_assistant_preview", gerechnet.append)
    fenster.next_steps.buttons["kulisse"].click()
    assert fenster.arbeitsbereich == "umgebung" and gerechnet == ["kulisse"]


@pytest.mark.parametrize("code", ["de", "en", "ko"])
@pytest.mark.parametrize("breite, form", [(1200, "eine Zeile"), (760, "Text darüber"), (560, "zwei Knopfreihen"), (360, "kurze Namen")])
def test_leiste_passt_in_jede_breite(app, code, breite, form):
    from mapeditor.appearance import ensure_fonts
    from mapeditor.ux import NextStepsBar
    setze_sprache(code)
    ensure_fonts(app)                                                  # dieselbe Schrift wie im Fenster, sonst misst der Test eine andere
    rahmen = QSplitter()                                               # wie im Fenster: Karte neben der 3D-Ansicht
    leiste = NextStepsBar()
    rahmen.addWidget(leiste)
    rahmen.addWidget(QWidget())
    leiste.update_state(2611, {})
    leiste.show()
    rahmen.resize(1800, 200)
    rahmen.show()
    rahmen.setSizes([1300, 500])
    QApplication.processEvents()
    rahmen.setSizes([breite, 1800 - breite])
    QApplication.processEvents()
    # erst breit, dann schmal gezogen: Die breite Anordnung darf die Karte nicht auf ihrer Breite festhalten
    knopfreihen = len({k.geometry().center().y() for k in leiste.buttons.values()})
    darueber = leiste.title.geometry().bottom() < leiste.buttons["auslauf"].geometry().top()
    kurz = leiste.buttons["auslauf"].text() == leiste._texte["auslauf"][1]
    assert knopfreihen <= 2
    if code == "de":                                                   # die längsten Texte; andere Sprachen brauchen oft weniger Platz
        assert kurz == (form == "kurze Namen") and darueber == (form != "eine Zeile")
        assert knopfreihen == (2 if form in ("zwei Knopfreihen", "kurze Namen") else 1)
    assert leiste.minimumSizeHint().width() <= 360
    for knopf in leiste.buttons.values():
        assert knopf.width() >= knopf.minimumSizeHint().width() - 1 and knopf.toolTip()


# ------------------------------------------------------------------ 22: Länge beim Zeichnen
def test_laenge_waehrend_des_zeichnens(fenster):
    fenster._welcome_choice("zeichnen")
    assert "ersten Punkt" in fenster.status_label.text()               # vorher weiter „oben wählen, wie es losgeht“
    _punkte(fenster, 1)
    assert fenster.map.zeichenlaenge() == ""
    _punkte(fenster, 2)
    assert fenster.map.zeichenlaenge() == "Länge bisher 502 m"
    _punkte(fenster, 6)
    text = fenster.map.zeichenlaenge()
    bisher, rund = (float(z.replace(".", "")) for z in re.findall(r"([\d.]+) m", text)[:2])
    assert bisher < rund and "3,3 bis 7,0 km" in text
    assert "veraltet" not in fenster.status_label.text() and "Runde" in fenster.status_label.text()
    _geschlossen(fenster)
    assert fenster.map.zeichenlaenge() == ""


# ------------------------------------------------------------------ Swofty im Baudialog
def test_baudialog_erklaert_swofty(fenster, monkeypatch):
    fenster.replace_project(Project.open(EXAMPLES / "teststrecke.json"))
    d = BuildDialog(fenster)
    d.target.setCurrentIndex(d.target.findData("swofty"))
    assert "offline und ohne EA AntiCheat" in d.code_info.text() and "originalen Spieldateien" in d.code_info.text()
    assert "f1.swofty.net" not in d.code_info.text()                   # gefunden: kein Link
    monkeypatch.setattr(BuildDialog, "_swofty_da", lambda _s: False)
    d._update_code_info()
    assert 'href="https://f1.swofty.net/"' in d.code_info.text() and d.code_info.openExternalLinks()


def test_assistenten_heissen_ueberall_gleich(fenster):
    assert fenster.assist_action.text() == tr("Assistants") == "Assistenten"
    assert not [w for w in fenster.findChildren(QLabel) if re.search(r"\bAssist\b", w.text())]
