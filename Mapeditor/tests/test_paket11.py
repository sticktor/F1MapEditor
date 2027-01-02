"""UX-Paket 11 „Meldungen nach dem Bau“ (3.12.2026, Bewertung am echten Bildschirm): Baumeldungen ersetzen die des
vorigen Baus, ohne Doppelte, nach Änderungen als „aus dem letzten Bau“ (B14); gleiche Meldungen gebündelt mit
Sammelaktion (B15); eigene Titel für BO-08 (M9); kein Ist/Soll ohne Einheit (M10); „base package“ statt „carrier“ in
allen Regeln und Meldungen (M11); Knöpfe im Baudialog zeigen ihre Wirkung (B16); Statuskarte (B17); Formular nach dem
Start eingeklappt (B18)."""

import csv
import io

import pytest
from PySide6.QtWidgets import QApplication

from conftest import EXAMPLES
from mapeditor import meldungen_ui
from mapeditor.i18n import HIER, lade_regeln, setze_sprache
from mapeditor.project import Project
from mapeditor.window import MainWindow


@pytest.fixture
def fenster(app, example_preview):
    w = MainWindow(Project.open(EXAMPLES / "teststrecke.json"), auto_preview=False)
    w.install_preview(example_preview)
    w.resize(1300, 850)
    w.show()
    QApplication.processEvents()
    yield w
    w.document.undo.setClean()
    w.close()


def schief(nr):
    return {"id": "UMG_SCHIEF", "kurz": "UM-09", "level": "Warnung", "text": f"Object o{nr} stands on a slope",
            "ort": {"objekt": f"o{nr}"}}


def zeilen(w):
    return [w.issues.item(i).text() for i in range(w.issues.count())]


def test_baumeldungen_ohne_doppelte_und_mit_stand(fenster):
    w = fenster
    w.set_issues([{"id": "BOX_LINIE_KURVE", "kurz": "BO-08", "level": "Warnung", "text": "The white pit exit line ends 0 m"}],
                 {"stufen": ["eingabe"]})
    w.add_build_issue({"id": "BOX_LINIE_KURVE", "kurz": "BO-08", "level": "Warnung",
                       "text": "The white pit exit line ends 0 m"}, "Pre-check")          # gleiche Meldung: einmal
    w.add_build_issue({"id": "UMG_AUSSERHALB", "kurz": "UM-03", "level": "Fehler", "text": "Object a outside"},
                      "3e0cab05bbaa4b77a44")
    w.add_build_issue({"id": "UMG_AUSSERHALB", "kurz": "UM-03", "level": "Fehler", "text": "Object a outside"},
                      "3e0cab05bbaa4b77a44")                                               # doppelt aus dem Bau
    texte = zeilen(w)
    assert len(texte) == 2 and not any("3e0cab05" in t for t in texte)
    assert any("aus dem Bau" in t for t in texte)
    assert w.issue_badge.text().startswith("1 Fehler")
    w.document.edit("Änderung", lambda raw, meta: raw.update(name="Geändert"))           # Projekt geändert
    w.render_issues()
    assert any("aus dem letzten Bau" in t for t in zeilen(w))
    assert "1 Fehler" not in w.issue_badge.text()                                         # nicht mehr mitgezählt
    assert "Meldungen aus dem letzten Bau" in w.issue_summary.text()   # Editor-Prüfung nach der Änderung offen
    w.clear_build_issues()                                                               # neuer Bau beginnt
    assert not any("Bau" in t for t in zeilen(w))


def test_gleiche_meldungen_als_sammelzeile(fenster):
    w = fenster
    objekte = [{"id": f"o{i}", "modell": "eaid://x/tribune_a", "x": 10.0 * i, "z": 0.0} for i in range(8)]
    w.document.project.umgebung = {"schema": 1, "objekte": objekte}
    w.set_issues([schief(i) for i in range(8)], {"stufen": ["eingabe"]})
    texte = zeilen(w)
    assert len(texte) == 1 and "8 Stellen" in texte[0] and "UM-09" in texte[0]
    w.issues.setCurrentRow(0)
    knoepfe = dict(w._issue_actions(w.issues.item(0).data(0x0100)))
    assert "Alle 8 Objekte auf Fundamente stellen" in knoepfe and "Einzeln auflisten" in knoepfe
    knoepfe["Alle 8 Objekte auf Fundamente stellen"]()
    assert all(o.get("boden") == "fundament" for o in w.document.env_objects)
    w.document.undo.undo()                                                                # ein Rückgängig-Schritt
    assert not any(o.get("boden") == "fundament" for o in w.document.env_objects)
    knoepfe["Einzeln auflisten"]()
    assert len(zeilen(w)) == 8                                                            # Suche nach der Regel
    w.issue_search.clear()
    assert len(zeilen(w)) == 1
    marken = w.map.issue_marks
    assert marken and all(m["punkt"] for m in marken)                                   # Punkte statt Schilder


def test_bo08_mit_eigenem_titel_und_bo09_ohne_verhaeltnis():
    ein = {"id": "BOX_LINIE_KURVE", "text": "The open end of the white pit entry line lies in corner 7: shorten"}
    aus = {"id": "BOX_LINIE_KURVE", "text": "The white pit exit line ends 0 m before the next corner"}
    assert meldungen_ui.titel(ein) == "Weiße Einfahrtslinie beginnt in einer Kurve"
    assert meldungen_ui.titel(aus) == "Weiße Ausfahrtslinie endet zu kurz vor der nächsten Kurve"
    faltet = {"id": "BOX_FALTET", "kurz": "BO-09", "level": "Warnung", "text": "x", "ist": 1.88, "soll": "<= 0.85"}
    assert "Ist / Soll" not in meldungen_ui.detail_html(faltet)


def test_kein_carrier_in_regeln_und_meldungen():
    for name in ("regeln.csv", "meldungen.csv"):
        text = (HIER / name).read_text(encoding="utf-8-sig")
        for zeile in csv.DictReader(io.StringIO(text), delimiter=";"):
            assert "carrier" not in zeile["en"].lower().replace("{carrier}", ""), zeile["en"]
            assert "Träger" not in zeile["de"], zeile["de"]
            assert "캐리어" not in (zeile.get("ko") or ""), zeile["ko"]
    titel = {r["id"]: r for r in lade_regeln()}
    assert titel["BOX_FEHLT"]["en"] == "The track has no pit lane"
    assert "play area" in titel["LAGE_AUSSERHALB_AO"]["en"] and "AO" not in titel["LAGE_AUSSERHALB_AO"]["en"]


def test_baudialog_knoepfe_blenden_aus_und_formular_klappt_ein(fenster, monkeypatch, tmp_path):
    from mapeditor.build import BuildDialog
    from test_traeger import make_zip
    w = fenster
    d = BuildDialog(w)
    d.carrier.setText(str(make_zip(tmp_path / "portimao_1.0.2.zip")))      # eigenes Grundpaket: Im öffentlichen Stand liegt keins
    d.show()
    QApplication.processEvents()
    assert d.phase.text() == "„Prüfen und bauen“ startet den Bau. Das Projekt wird vorher gespeichert."
    gerufen = []
    monkeypatch.setattr(w, "_issue_actions", lambda issue: [("Objekt zeigen", lambda: gerufen.append(1))])
    knoepfe = d.issue_details.aktionen({"id": "UMG_AUSSERHALB"})
    knoepfe[0][1]()
    assert gerufen == [1] and not d.isVisible() and d.background_hidden
    assert "Baudialog ist ausgeblendet" in w.status_label.text()
    d.show()
    d._begin_run()
    assert not d.fields.isVisible() and d.settings_toggle.isVisible()
    d.settings_toggle.setChecked(True)
    assert d.fields.isVisible()
    d._end_run()
    d._puls(True)
    assert d.progress.maximum() == 100 and d.state != "checking"
    d._puls(False)
    assert d.progress.maximum() == 1000
    d.close()
