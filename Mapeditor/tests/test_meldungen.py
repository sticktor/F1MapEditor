"""UX-Paket 6 (2.12.2026): Meldungen mit Handlung – eine Zeile je Meldung (M3), Detailbereich mit Was / Folge /
Was tun (M1), Zusammenfassung ohne „nicht geprüft“ als Mangel (M2), Reitername und Zählweise wie die Statuszeile (M5),
Knöpfe je Meldung, jeder mit Rückgängig (M7)."""

import html
import re

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from mapeditor import meldungen_ui
from mapeditor.i18n import HIER, lade_regeln, lade_tabelle, setze_sprache, tr
from mapeditor.window import MainWindow

TRIBUENE = "eaid://environment_package/core_assets/buildings/tribune_a"


@pytest.fixture
def fenster(app, point_project):
    w = MainWindow(point_project, auto_preview=False)
    w.resize(1200, 800)
    w.show()
    w.results.setCurrentWidget(w.issue_panel)
    QApplication.processEvents()
    yield w
    w.document.undo.setClean()
    w.close()


def knoepfe(w):
    return {k.text(): k for k in w.issue_details.knoepfe}


def waehlen(w, regel):
    for i in range(w.issues.count()):
        if w.issues.item(i).data(Qt.UserRole)["id"] == regel:
            w.issues.setCurrentRow(i)
            return w.issues.item(i)
    raise AssertionError(f"{regel} nicht in der Liste")


def test_eine_zeile_je_meldung_und_detailbereich(fenster):
    w = fenster
    meldung = {"id": "GRID_IN_KURVE", "kurz": "SA-01", "level": "Warnung", "stufe": "eingabe",
               "text": "Starting grid reaches 12.5 m into the corner", "ist": 12.5, "soll": 0,
               "ort": {"spline": "mittellinie", "station_m": 250.0}}
    w.set_issues([meldung], {"stufen": ["eingabe"]})
    text = w.issues.item(0).text()
    assert text == "▲  Startaufstellung länger als die Gerade: Startplätze liegen in einer Kurve oder auf Querneigung" \
                   "  ·  Mittellinie 250 m  ·  SA-01"
    # passt der Satz nicht in die Liste, bricht er um, statt mit „…“ zu enden (zweiter Erstnutzer-Test, Befund 30)
    assert w.issues.wordWrap() and w.issues.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff
    # ohne Auswahl: kurzer Hinweis, keine Knöpfe
    assert "Meldung anklicken" in w.issue_details.text.text() and w.issue_details.knoepfe == []
    w.issues.setCurrentRow(0)
    details = w.issue_details.text.text()
    for teil in ("Warnung", "Wo:", "Mittellinie 250 m", "Folge:", "Der Bau läuft weiter", "Was tun:",
                 html.escape(meldungen_ui.was_tun(meldung)), "Ist / Soll:", "12,5 / 0", "SA-01"):
        assert teil in details, teil
    assert "GRID_IN_KURVE" not in details                            # interne Kennung nicht (nur die Regelnummer)
    assert list(knoepfe(w)) == ["Startaufstellung"]
    # Auswahl bleibt beim Neuzeichnen der Liste (z. B. neue Bau- oder Umgebungsmeldung)
    w.render_issues()
    assert w.issues.currentItem() is not None and w.issues.currentItem().data(Qt.UserRole)["id"] == "GRID_IN_KURVE"
    assert "Was tun:" in w.issue_details.text.text()


def test_folge_je_stufe_und_titel_ohne_regelkatalog(fenster):
    w = fenster
    w.set_issues([{"id": "UNBEKANNT_1", "kurz": "XX-01", "level": "Fehler", "text": "Erster Satz 1.5 m. Zweiter Satz."},
                  {"id": "UNBEKANNT_2", "level": "Hinweis", "text": "nur Info"}], {"stufen": ["eingabe"]})
    zeilen = [w.issues.item(i).text() for i in range(w.issues.count())]
    assert zeilen == ["✖  Erster Satz 1,5 m.  ·  XX-01", "ⓘ  nur Info  ·  UNBEKANNT_2"]
    waehlen(w, "UNBEKANNT_1")
    assert "Der Bau bricht hier ab" in w.issue_details.text.text()
    assert "Was tun:" not in w.issue_details.text.text()            # keine Hilfe hinterlegt: Zeile entfällt
    waehlen(w, "UNBEKANNT_2")
    assert "Nur zur Information" in w.issue_details.text.text()


def test_zusammenfassung_und_reiter_zaehlen_wie_die_statuszeile(fenster):
    w = fenster
    assert w.issue_summary.text() == "Noch nicht geprüft" and w.results.tabText(w.issue_tab) == "Prüfung"
    w.set_issues([{"id": "A", "level": "Fehler", "text": "a"}, {"id": "B", "level": "Hinweis", "text": "b"},
                  {"id": "C", "level": "Hinweis", "text": "c"}],
                 {"stufen": ["eingabe"], "nicht_geprueft": ["BOX_FEHLT", "BOX_IN_HAUPT_TS", "ZONE_ZEITFAHR_TRIGGER_AUSSERHALB"]})
    assert re.sub(r"<[^>]+>", "", w.issue_summary.text()) == ("1 Fehler · 0 Warnungen · 2 Hinweise · 3 Regeln prüft "
                                                               "erst der Bau")
    w.issue_summary.linkActivated.emit("#nicht_geprueft")          # UX M12: Klick zeigt die Regeln des Baus
    assert w.issue_filter.currentData() == "Nicht geprüft"
    w.issue_filter.setCurrentIndex(0)
    assert w.issue_summary.toolTip().startswith("Geprüfte Stufen:")
    assert w.issue_badge.text() == "1 Fehler · 0 Warnungen · 2 Hinweise"
    assert w.results.tabText(w.issue_tab) == "Prüfung · ✖ 1 ⓘ 2"
    w.issue_filter.setCurrentText("Nicht geprüft")
    assert w.issues.count() == 3 and w.issues.item(0).text().startswith("○  ")
    w.issue_filter.setCurrentText("Alle")
    w.set_issues([], {"stufen": ["eingabe"]})
    assert w.issue_summary.text() == "0 Fehler · 0 Warnungen · 0 Hinweise"
    assert w.results.tabText(w.issue_tab) == "Prüfung · ok"


def test_suche_findet_auch_den_vollen_text(fenster):
    w = fenster
    w.set_issues([{"id": "GRID_IN_KURVE", "kurz": "SA-01", "level": "Warnung", "text": "Slot 7 liegt in Kurve T3"},
                  {"id": "DRS_ANZAHL", "kurz": "DR-01", "level": "Hinweis", "text": "nur 1 Zone"}], {"stufen": ["eingabe"]})
    w.issue_search.setText("kurve t3")
    assert w.issues.count() == 1 and w.issues.item(0).data(Qt.UserRole)["id"] == "GRID_IN_KURVE"
    w.issue_search.setText("DR-01")
    assert w.issues.count() == 1 and w.issues.item(0).data(Qt.UserRole)["id"] == "DRS_ANZAHL"
    w.issue_search.setText("")


def test_knopf_zentrieren_mit_rueckgaengig(fenster):
    w = fenster
    vorher = list(w.document.project.manifest.get("versatz", [0, 0, 0]))
    w.set_issues([{"id": "LAGE_AUSSERHALB_LOCH", "kurz": "KO-02", "level": "Fehler", "text": "outside",
                   "versatz_vorschlag": [12.0, 0.0, -34.0]}], {"stufen": ["eingabe"]})
    waehlen(w, "LAGE_AUSSERHALB_LOCH")
    assert list(knoepfe(w)) == ["Strecke im Spielbereich zentrieren"]
    knoepfe(w)["Strecke im Spielbereich zentrieren"].click()
    assert w.document.project.manifest["versatz"] == [12.0, 0.0, -34.0]
    w.document.undo.undo()
    assert list(w.document.project.manifest.get("versatz", [0, 0, 0])) == vorher


def test_knopf_elf_boxen_und_boxengasse(fenster):
    w = fenster
    w.document.edit("Boxen", lambda raw, meta: raw.setdefault("boxengasse", {}).__setitem__("boxen", 6))
    meldung = {"id": "BOX_ANZAHL_ANGEHOBEN", "kurz": "BO-07", "level": "Warnung", "text": "6 pit boxes"}
    w.set_issues([meldung], {"stufen": ["eingabe"]})
    waehlen(w, "BOX_ANZAHL_ANGEHOBEN")
    assert list(knoepfe(w)) == ["11 Boxen einstellen", "Boxengasse"]
    knoepfe(w)["11 Boxen einstellen"].click()
    assert w.document.project.raw["boxengasse"]["boxen"] == 11
    w.document.undo.undo()
    assert w.document.project.raw["boxengasse"]["boxen"] == 6
    w.set_issues([meldung], {"stufen": ["eingabe"]})            # eine Änderung verwirft das alte Prüfergebnis
    waehlen(w, "BOX_ANZAHL_ANGEHOBEN")
    knoepfe(w)["Boxengasse"].click()
    assert w.category.currentData() == "boxengasse"


def test_knoepfe_oeffnen_die_passende_kategorie(fenster):
    w = fenster
    faelle = {"DRS_ANZAHL": ("DR-01", "drs_zonen"), "XMODE_IN_KURVE": ("XM-03", "xmode_zonen"),
              "GRID_IN_KURVE": ("SA-01", "startaufstellung"), "BOX_LINIE_KURVE": ("BO-08", "boxengasse")}
    w.set_issues([{"id": rid, "kurz": kurz, "level": "Warnung", "text": rid} for rid, (kurz, _k) in faelle.items()]
                 + [{"id": "DEF_WARNUNG", "kurz": "IN-02", "level": "Warnung",
                     "text": "Clothoid transition shortened after segment 3, 4: the neighbouring segment is too short for "
                             "the full length"}],
                 {"stufen": ["eingabe"]})
    for rid, (_kurz, kategorie) in faelle.items():
        w.category.setCurrentIndex(w.category.findData("fahrbahn"))
        waehlen(w, rid)
        (knopf,) = w.issue_details.knoepfe
        knopf.click()
        assert w.category.currentData() == kategorie, rid
    waehlen(w, "DEF_WARNUNG")
    (knopf,) = w.issue_details.knoepfe
    knopf.click()
    assert w.category.currentData() == "mittellinie"


def test_knopf_fundament_und_objekt_zeigen(fenster):
    w = fenster
    objekt = w.document.env_place(TRIBUENE, 150.0, 150.0)
    meldung = {"id": "UMG_SCHIEF", "kurz": "UM-09", "level": "Warnung", "stufe": "bau",
               "text": "Object %s stands on a slope" % objekt["id"], "ort": {"objekt": objekt["id"]}}
    w.set_issues([meldung], {"stufen": ["eingabe"]})
    waehlen(w, "UMG_SCHIEF")
    assert list(knoepfe(w)) == ["Auf ein Fundament stellen", "Objekt zeigen"]
    knoepfe(w)["Auf ein Fundament stellen"].click()
    assert w.document.env_object(objekt["id"])["boden"] == "fundament"
    assert w.document.env_selected == {objekt["id"]}
    w.document.undo.undo()
    assert "boden" not in w.document.env_object(objekt["id"])
    # Meldung zu einem gelöschten Objekt: keine Knöpfe, die ins Leere greifen
    w.document.env_delete({objekt["id"]})
    w.set_issues([meldung], {"stufen": ["eingabe"]})
    waehlen(w, "UMG_SCHIEF")
    assert w.issue_details.knoepfe == []


def test_hoechstens_drei_knoepfe(fenster):
    w = fenster
    objekt = w.document.env_place(TRIBUENE, 10.0, 10.0)
    meldung = {"id": "UMG_SCHIEF", "kurz": "UM-09", "level": "Warnung", "text": "x", "ort": {"objekt": objekt["id"]},
               "versatz_vorschlag": [1.0, 0.0, 1.0]}
    assert len(w._issue_actions(meldung)) == 3
    w.issue_details.zeigen(dict(meldung, id="LAGE_AUSSERHALB_AO"))
    assert len(w.issue_details.knoepfe) == 3


def test_englisch_zeile_und_details(fenster):
    w = fenster
    setze_sprache("en")
    meldung = {"id": "BOX_LINIE_KURVE", "kurz": "BO-08", "level": "Warnung", "text": "Pit exit line ends 40.5 m before T1",
               "ort": {"spline": "pitlane", "station_m": 120.0}}
    zeile = meldungen_ui.zeile(meldung)
    assert zeile.startswith("▲  ") and "Pit lane 120 m" in zeile and zeile.endswith("BO-08")
    details = meldungen_ui.detail_html(meldung)
    assert "40.5 m" in details and "What to do:" in details and "Consequence:" in details


def test_regelhilfe_vollstaendig_und_knopfnamen_passen():
    regeln = {z["id"]: z for z in lade_regeln()}
    hilfe = lade_tabelle(HIER / "regel_hilfe.csv")
    assert len(hilfe) >= 15
    texte = {z["en"]: z for z in lade_tabelle()}
    for zeile in hilfe:
        regel, _, art = zeile["id"].partition(":")          # „ID:art“ = Meldungsart einer Sammelregel
        assert regel in regeln and zeile["kurz"] == regeln[regel]["kurz"], zeile["id"]
        assert not art or art in {a for _m, a, _t in meldungen_ui.UNTERARTEN[regel]}, zeile["id"]
        for spalte in ("en", "de", "ko"):
            assert zeile[spalte].strip(), (zeile["id"], spalte)
        # Knöpfe in Anführungszeichen und Menüwege in Klammern heißen in jeder Sprache wie in der Oberfläche
        namen = re.findall(r"“([^”]+)”", zeile["en"])
        for weg in re.findall(r"\(([^()]*→[^()]*)\)", zeile["en"]) + re.findall(r"\((Show properties)\)", zeile["en"]):
            namen += [teil.strip() for teil in weg.split("→")]
        for name in namen:
            eintrag = texte[{"Edit": "&Edit", "Tools": "&Tools"}.get(name, name)]
            for spalte in ("de", "ko"):
                assert eintrag[spalte].replace("&", "") in zeile[spalte], (zeile["id"], spalte, name)


def test_regeln_aus_echten_projekten_haben_was_tun():
    """Die Regeln, die Editor-Prüfung und Bauberichte in echten Projekten melden (Erhebung 2.12.2026)."""
    haeufig = ["FIA_KENNWERT", "XMODE_IN_KURVE", "XMODE_EIGENE_UNGETESTET", "PVS_ZELLEN_VIELE", "DEF_WARNUNG",
               "LAENGE_UEBER_ORIGINALEN", "GRID_IN_KURVE", "KI_GATES_VIELE", "KI_KURVEN_ZUSAMMENGELEGT", "BOX_BEGRENZT",
               "BOX_LINIE_KURVE", "DRS_ANZAHL", "LOGIK_HOEHE_KONVENTION", "TRN_HOEHE_ABWEICHEND", "UMG_SCHIEF",
               "ERP_MD5_TRAEGER_ALTLAST", "BOX_SPLINE_SPRUNG", "BOX_TS_ABDECKUNG", "BOX_IN_HAUPT_TS",
               "ZONE_ZEITFAHR_TRIGGER_AUSSERHALB", "LAGE_AUSSERHALB_LOCH", "LAGE_AUSSERHALB_AO"]
    for sprache in ("en", "de", "ko"):
        setze_sprache(sprache)
        for rid in haeufig:
            assert meldungen_ui.was_tun({"id": rid}), (sprache, rid)


def test_sammelregel_in02_bekommt_titel_und_hilfe_je_meldungsart(fenster):
    """M1: statt „Hinweis des Definitionsladers/der Mittellinie“ steht da, was los ist; kein Feldname im Text."""
    w = fenster
    klothoide = {"id": "DEF_WARNUNG", "kurz": "IN-02", "level": "Warnung",
                 "text": "Clothoid transition shortened after segment 3, 4: the neighbouring segment is too short for "
                         "the full length"}
    luecke = {"id": "DEF_WARNUNG", "kurz": "IN-02", "level": "Hinweis",
              "text": "Closing error 3.34 m (x -3.29, z -0.54) was spread over 5487 m"}
    w.set_issues([klothoide, luecke], {"stufen": ["eingabe"]})
    zeilen = [w.issues.item(i).text() for i in range(w.issues.count())]
    assert zeilen == ["▲  Klothoiden-Übergänge an kurzen Segmenten gekürzt  ·  IN-02",
                      "ⓘ  Kleine Schlusslücke über die Runde verteilt  ·  IN-02"]
    w.issues.setCurrentRow(0)
    details = w.issue_details.text.text()
    assert "Der Bau läuft weiter; das Ergebnis im Spiel ansehen." in details          # ohne Ort keine „Stelle“
    assert "Klothoiden-Übergang nach Segment 3, 4 gekürzt: das Nachbarsegment ist für die volle Länge zu kurz" in details
    assert "max_anteil" not in details and "Kurze Segmente lassen keinen Platz" in details
    assert list(knoepfe(w)) == ["Mittellinie: Glättung, Übergänge"]
    w.issues.setCurrentRow(1)
    assert "Nichts zu tun: Der Editor schließt die Runde selbst" in w.issue_details.text.text()
    assert w.issue_details.knoepfe == []
    # unbekannte Meldung der Sammelregel: Regeltitel und allgemeines „Was tun“
    andere = {"id": "DEF_WARNUNG", "kurz": "IN-02", "level": "Warnung", "text": "Something else"}
    assert meldungen_ui.unterart(andere) == (None, None)
    assert meldungen_ui.was_tun(andere).startswith("Hinweis beim Laden der Mittellinie")
