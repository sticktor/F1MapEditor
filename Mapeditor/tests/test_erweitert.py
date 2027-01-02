"""Schalter „Advanced settings“ in der Spalte der Eigenschaften (Nutzer 30.12.2026)."""
import re

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from mapeditor import __version__, ansicht, arbeitsbereiche, meldungen_ui, uebersicht_ui
from mapeditor.aktualisierung_ui import notizen_nach_update
from mapeditor.i18n import HIER, lade_regeln, lade_tabelle, tr
from mapeditor.project import Project
from mapeditor.window import MainWindow

GRUND = ["aussehen", "fahrbahn", "sections", "start_ziel", "randstein", "kiesbett", "barriere", "boxengasse", "drs_zonen"]
ALLE = [k for _u, eintraege in uebersicht_ui.GRUPPEN for k, _t, _s in eintraege]
RUNDE = [[0, 0], [500, 40], [800, -120], [950, -420], [700, -700], [300, -560], [-150, -650], [-420, -300]]


@pytest.fixture
def fenster(app):
    offen = []

    def oeffnen(projekt=None, an=False):
        w = MainWindow(projekt or _projekt(), auto_preview=False)
        w.apply_feature("erweitert", an, save=False)
        w.resize(1366, 728)
        w.show()
        QApplication.processEvents()
        offen.append(w)
        return w
    yield oeffnen
    for w in offen:
        w.document.undo.setClean()
        w.close()
    QSettings().clear()


def _projekt(**mehr):
    p = Project()
    p.raw["mittellinie"]["punkte"] = [list(q) for q in RUNDE]
    p.manifest["runde_geschlossen"] = True
    p.raw.update(mehr)
    return p


def liste(w):
    """Kategorien der Klappliste ohne „Selected object“, „Assistants“ und Trenner."""
    QApplication.processEvents()
    return [k for k in (w.category.itemData(i) for i in range(w.category.count())) if k][2:]


def test_ohne_schalter_nur_die_grundkategorien(fenster):
    w = fenster()
    assert liste(w) == GRUND and not w.advanced_box.isChecked()
    assert set(GRUND) | set(uebersicht_ui.ERWEITERT) == set(ALLE) and len(ALLE) == 23
    assert w.category.itemData(w.category.count() - 1) is not None and w.category.itemData(2) is None       # kein Trenner am Ende
    # 14 sind ausgeblendet; „Segment start“ gibt es bei Kontrollpunkten nicht und zählt nicht mit
    assert "13 weitere zeigen" in w.advanced_more.text() and "Sektoren" in w.advanced_box.toolTip()
    text = w.overview.text()
    assert "Boxengasse" in text and "13 weitere zeigen" in text and "Kurvenerkennung" not in text
    w.overview.linkActivated.emit(uebersicht_ui.MEHR)                       # Link am Ende der Übersicht schaltet ein
    assert liste(w) == ALLE and w.advanced_box.isChecked() and w.advanced_more.text() == ""
    assert "Kurvenerkennung" in w.overview.text() and "weitere zeigen" not in w.overview.text()
    assert "Segmentstart" not in w.overview.text()


def test_eigene_werte_verschwinden_nie(fenster):
    w = fenster(_projekt(sektoren={"grenzen_m": [1000, 2000]}))
    assert "sektoren" in liste(w) and len(liste(w)) == len(GRUND) + 1
    w.document.edit("x", lambda raw, _m: raw.setdefault("ideallinie", {}).__setitem__("randstein_nutzen", 0.2))
    assert "ideallinie" in liste(w) and "Ideallinie" in w.overview.text()
    w.document.undo.undo()
    assert "ideallinie" not in liste(w)


def test_ausgeblendete_kategorie_oeffnet_sich_ueberall(fenster):
    w = fenster()
    for key in uebersicht_ui.ERWEITERT:
        w.open_category(key)
        assert w.category.currentData() == key and key in liste(w), key
    w.open_category("object")
    assert set(liste(w)) == set(ALLE)                                       # einmal benutzt: bleibt in diesem Projekt
    w.replace_project(_projekt())
    assert liste(w) == GRUND
    w.set_mode("kameras")                                                   # das Werkzeug öffnet seine Kategorie
    assert w.category.currentData() == "kameras" and "kameras" in liste(w)


def test_schalter_laesst_die_offene_kategorie_stehen(fenster):
    w = fenster(an=True)
    w.open_category("sektoren")
    w.advanced_box.setChecked(False)
    assert w.category.currentData() == "sektoren" and "sektoren" in liste(w) and "drs" not in liste(w)
    w.open_category("fahrbahn")
    assert w.category.currentData() == "fahrbahn" and liste(w) == GRUND


def test_pruefmeldung_bringt_ihre_kategorie_mit(fenster):
    w = fenster()
    meldung = {"id": "GRID_IN_KURVE", "kurz": "SA-01", "level": "Hinweis", "text": "x"}
    w.set_issues([meldung], {"stufen": ["eingabe"]})
    assert "startaufstellung" in liste(w)
    knopf = next(f for text, f in w._issue_actions(meldung) if text == "Startaufstellung")
    w.set_issues([], {})
    assert "startaufstellung" not in liste(w)
    knopf()                                                                 # auch danach führt der Knopf noch dorthin
    assert w.category.currentData() == "startaufstellung"


def test_ratschlaege_nennen_nur_erreichbare_kategorien():
    """Steht im „Was tun“ „Properties → Kategorie“, bringt die Meldung eine ausgeblendete Kategorie selbst mit."""
    titel = {t: k for _u, eintraege in uebersicht_ui.GRUPPEN for k, t, _s in eintraege}
    gefunden = 0
    for zeile in lade_tabelle(HIER / "regel_hilfe.csv"):
        for ziel in re.findall(r"Properties → ([^)“”,.;]+)", zeile["en"]):
            keys = [k for t, k in titel.items() if t.startswith(ziel.strip()) or ziel.strip().startswith(t)]
            assert keys, (zeile["id"], ziel)
            gefunden += 1
            if not set(keys) & set(GRUND):
                assert meldungen_ui.KATEGORIEN.get(zeile["id"]) in keys, (zeile["id"], ziel)
    assert gefunden >= 8
    regeln = {z["id"] for z in lade_regeln()}
    assert all(r.partition(":")[0] in regeln and k in ALLE for r, k in meldungen_ui.KATEGORIEN.items())


def test_bruecken_erscheinen_mit_der_kreuzung(fenster):
    w = fenster()
    assert "bruecke" not in liste(w)
    w.preview = {"bridges": [{"s_lower": 100.0}]}
    w._fill_categories()
    assert {"bruecke", "bruecken_einzeln"} <= set(liste(w))
    w.preview = None


def test_schalter_gilt_ueberall_und_wird_gemerkt(fenster):
    w = fenster()
    w.advanced_box.setChecked(True)
    assert ansicht.load_state()["erweitert"] and w.feature_actions["erweitert"].isChecked()
    w.feature_actions["erweitert"].setChecked(False)                        # Menü View → Areas
    assert not w.advanced_box.isChecked() and liste(w) == GRUND and not ansicht.load_state()["erweitert"]
    assert "erweitert" not in arbeitsbereiche.SCHALTER
    w.set_workspace("umgebung")
    w.set_workspace("strecke")
    assert not w.advanced_box.isChecked()
    w.change_language("en")                                                 # neu aufgebaut
    assert w.advanced_box.text() == "Advanced settings" and not w.advanced_box.isChecked() and liste(w) == GRUND


def test_neue_nutzer_starten_ohne_bisherige_mit(app):
    QSettings().clear()
    assert ansicht.first_start()
    ansicht.first_language()
    ansicht.prepare_first_start(__version__)
    assert not ansicht.load_state()["erweitert"] and not ansicht.first_start()
    assert notizen_nach_update() is None                                    # „What's new“ sagt einem neuen Nutzer nichts
    QSettings().clear()
    ansicht.save_language("de")                                             # benutzt den Editor schon
    assert not ansicht.first_start() and ansicht.load_state()["erweitert"]
    QSettings().clear()


def test_schalter_passt_in_die_schmale_spalte(fenster):
    w = fenster()
    for sprache in ("de", "ko", "en"):
        w.change_language(sprache)
        QApplication.processEvents()
        breite = w.advanced_box.sizeHint().width() + w.advanced_more.sizeHint().width()
        assert breite <= 300 - 18, (sprache, breite)
    assert tr("Advanced settings") == "Advanced settings"
