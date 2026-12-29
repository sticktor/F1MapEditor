"""Import aus Assetto Corsa im Editor (Issue #12): Dialog, Arbeitsprozess, Entwurf mit Modellen, Speichern, feste Höhe.

Die Strecke ist künstlich (``ac_strecke.py``); fremde Dateien und Spieldaten werden nicht gebraucht. Ohne F1 25 fehlen nur
die Bäume, weil sie aus dem Katalog des Spiels kommen.
"""

import json
from pathlib import Path
import threading
import zipfile

import pytest
from PySide6.QtWidgets import QFileDialog, QMessageBox

import ac_strecke
from mapeditor import adapter, project, umgebung, warten
from mapeditor.project import Project
from mapeditor.templates import TemplateDialog
from mapeditor.window import MainWindow
from test_templates import drive, editor, menu_action, no_real_dialogs, ok, settle  # noqa: F401


@pytest.fixture(scope="module")
def ring(tmp_path_factory):
    """Streckenordner mit zwei Layouts (eines ohne KI-Linie)."""
    ordner = tmp_path_factory.mktemp("ac") / "content" / "tracks" / "testring"
    ac_strecke.schreiben(ordner, layout="gp", name="Testring GP")
    ac_strecke.schreiben(ordner, layout="club", name="Testring Club", ki=False)
    return ordner


@pytest.fixture(autouse=True)
def eigene_entwuerfe(monkeypatch, tmp_path):
    """Entwurfsordner nie im echten Benutzerprofil."""
    monkeypatch.setattr(project, "entwurf_wurzel", lambda: tmp_path / "entwuerfe")
    return tmp_path / "entwuerfe"


# ----------------------------------------------------------------------------- Adapter
def test_layouts_aus_ordner_und_archiv(ring, tmp_path):
    antwort = adapter.ac_layouts(ring, tmp_path / "a")
    assert antwort["pfad"] == str(ring) and [a["layout"] for a in antwort["layouts"]] == ["gp", "club"]
    assert antwort["layouts"][0]["ki_linie"] and not antwort["layouts"][1]["ki_linie"]
    archiv = tmp_path / "testring.zip"
    with zipfile.ZipFile(archiv, "w") as z:
        for p in sorted(ring.rglob("*")):
            if p.is_file():
                z.write(p, "testring/" + p.relative_to(ring).as_posix())
    arbeit = tmp_path / "b"
    antwort = adapter.ac_layouts(archiv, arbeit)
    assert antwort["pfad"] == str(arbeit) and len(antwort["layouts"]) == 2 and list(arbeit.rglob("*.kn5"))


def test_adapter_import_und_fehler(ring, tmp_path):
    ziel = tmp_path / "ziel"
    erg = adapter.import_template("ac", ring, "gp", modellziel=ziel, kulisse=True, gelaende=True)
    info = erg["info"]
    assert info["art"] == "ac" and info["autor"] == "Test Author" and abs(info["laenge_m"] - ac_strecke.UMFANG) < 4
    assert erg["raw"]["name"] == "Testring GP" and erg["raw"]["boxengasse"]["seite"] == "rechts"
    assert erg["umgebung"]["gelaende"]["hoehenkarte"]["nx"] > 100
    assert (ziel / "modelle" / "modelle.json").is_file() and len(list((ziel / "modelle").glob("*.glb"))) == 1
    ohne = adapter.import_template("ac", ring, "gp", rennlogik=False, seitenraum=False)
    assert "drs" not in ohne["raw"] and "seitenraum" not in ohne["raw"] and "umgebung" not in ohne
    with pytest.raises(ValueError, match="Assetto"):
        adapter.ac_layouts(tmp_path, tmp_path / "c")


def test_abbruch_beendet_den_arbeiter(ring):
    abbruch = threading.Event()
    threading.Timer(0.6, abbruch.set).start()
    with pytest.raises(adapter.Abgebrochen):
        adapter.import_template("ac", ring, "gp", abbruch=abbruch)


def test_wartefenster_reicht_ergebnis_und_fehler_durch(app):
    assert warten.ausfuehren(None, "Titel", "Text", lambda abbruch: 41 + (not abbruch.is_set())) == 42

    def scheitern(_abbruch):
        raise ValueError("kaputt")
    with pytest.raises(ValueError, match="kaputt"):
        warten.ausfuehren(None, "Titel", "Text", scheitern)


# ----------------------------------------------------------------------------- Nutzerreise
def test_import_ueber_menue_speichern_nimmt_modelle_mit(editor, ring, tmp_path, monkeypatch, eigene_entwuerfe):
    w = editor()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(ring))
    gesehen = {}

    def handler(dialog):
        assert isinstance(dialog, TemplateDialog)
        dialog.kind.setCurrentIndex(dialog.kind.findData("ac"))
        assert dialog.folder_button.isVisibleTo(dialog) and dialog.layout_choice.isVisibleTo(dialog)
        assert not dialog.track.isVisibleTo(dialog) and not dialog.code.isVisibleTo(dialog)
        assert dialog.size.isVisibleTo(dialog) and dialog.values()["groesse"] == 1.0
        dialog.folder_button.click()                              # Ordner wählen liest die Layouts
        assert dialog.layout_choice.count() == 2 and dialog.selected_ac_layout()["layout"] == "gp"
        gesehen["mit"] = dialog.hint.text()
        dialog.layout_choice.setCurrentIndex(1)
        gesehen["ohne"] = dialog.hint.text()
        dialog.layout_choice.setCurrentIndex(0)
        ok(dialog)
    errors = drive(handler)
    menu_action(w, "Neu aus Vorlage …").trigger()
    assert not errors, errors
    assert "gehören ihren Erstellern" in gesehen["mit"] and "weitergeben" not in gesehen["mit"] and "keine KI-Linie" in gesehen["ohne"] and "keine KI-Linie" not in gesehen["mit"]
    p = w.document.project
    assert p.raw["name"] == "Testring GP" and p.folder is None and not w.document.undo.isClean()
    kacheln = [o for o in p.umgebung["objekte"] if o.get("boden") == "absolut"]
    assert len(kacheln) == 1 and p.umgebung["gelaende"]["hoehenkarte"]
    # Modelle liegen bis zum Speichern im Entwurfsordner; Katalog und 3D-Ansicht finden sie dort
    entwurf = p.entwurf
    assert entwurf.parent == eigene_entwuerfe and (entwurf / "modelle" / "modelle.json").is_file()
    assert p.basis == entwurf and w._model_project() == str(entwurf)
    settle(w)
    assert abs(w.preview["length"] - ac_strecke.UMFANG) < 8
    ziel = tmp_path / "gespeichert"
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(ziel))
    ziel.mkdir()
    assert w.save_project()
    assert sorted(x.name for x in ziel.iterdir()) >= ["definition.json", "modelle", "projekt.json", "umgebung.json"]
    assert (ziel / "modelle" / "modelle.json").is_file() and not entwurf.exists() and p.entwurf is None
    offen = Project.open(ziel)
    assert len(offen.umgebung["objekte"]) == len(p.umgebung["objekte"])


def test_abgelehnter_import_raeumt_auf(editor, tmp_path, monkeypatch, eigene_entwuerfe):
    """Eine Bergstrecke (kein Rundkurs) lässt das alte Projekt stehen und keinen Entwurfsordner zurück."""
    berg = ac_strecke.schreiben(tmp_path / "berg", kulisse=False, name="Bergstrecke")
    import numpy as np
    (berg / "ai" / "fast_lane.ai").write_bytes(ac_strecke.ki_bytes(ac_strecke.punkt(np.arange(0, 900, 2.0))))
    w = editor()
    vorher = w.document.project
    texte = []
    monkeypatch.setattr(w, "error", texte.append)

    def handler(dialog):
        dialog.kind.setCurrentIndex(dialog.kind.findData("ac"))
        dialog.path.setText(str(berg))
        ok(dialog)                                                # nur getippter Pfad: Layouts werden beim Bestätigen gelesen
    errors = drive(handler)
    menu_action(w, "Neu aus Vorlage …").trigger()
    assert not errors, errors
    assert w.document.project is vorher and "kein Rundkurs" in texte[0]
    assert not eigene_entwuerfe.exists() or not list(eigene_entwuerfe.iterdir())


def test_groesse_kommt_an(ring):
    erg = adapter.import_template("ac", ring, "gp", groesse=1.35, kulisse=False)
    assert abs(erg["info"]["laenge_m"] - 1.35 * ac_strecke.UMFANG) < 6 and abs(erg["info"]["ac"]["breite_m"] - 16.2) < 0.3


def test_dialog_ohne_strecke_bleibt_offen(app, tmp_path):
    def lesen(_pfad):
        raise ValueError("No Assetto Corsa track found in leer.")
    dialog = TemplateDialog(ac_layouts=lesen)
    dialog.kind.setCurrentIndex(dialog.kind.findData("ac"))
    dialog.path.setText(str(tmp_path))
    dialog.accept()
    assert dialog.result() == 0 and "No Assetto Corsa track found" in dialog.hint.text()
    dialog.close()


# ----------------------------------------------------------------------------- Projekt und Umgebung
def test_grundpaket_der_spielstrecke_bleibt_nicht_haengen(app):
    """Quelle Spielstrecke schlägt ihr eigenes Grundpaket vor; für Assetto Corsa gilt wieder der alte Vorschlag, eine eigene
    Wahl bleibt (28.12.2026)."""
    from mapeditor import traeger
    spa = {"code": "abu_dhabi", "name": "Abu Dhabi – Yas Marina", "datei": "x.erp", "bruecke": False}
    vorschlag = traeger.game_key("silverstone")
    dialog = TemplateDialog(game_tracks=lambda: [spa], toolkit=adapter.toolkit_path(), base=vorschlag, bevorzugt_spiel=True)
    assert dialog.kind.currentData() == "spiel" and dialog.base.key() == traeger.game_key("abu_dhabi")
    dialog.kind.setCurrentIndex(dialog.kind.findData("ac"))
    assert dialog.base.key() == vorschlag and dialog.values()["grundpaket"] == vorschlag
    dialog.kind.setCurrentIndex(dialog.kind.findData("spiel"))
    assert dialog.base.key() == traeger.game_key("abu_dhabi")
    eigene = traeger.game_key("monza")
    dialog.base.combo.setCurrentIndex(dialog.base.combo.findData(eigene))
    dialog.kind.setCurrentIndex(dialog.kind.findData("ac"))
    assert dialog.base.key() == eigene


def test_dialog_bleibt_beim_wechsel_der_quelle_im_bild(app):
    """Windows schob den kurz zu hohen Dialog nach oben aus dem Bild (28.12.2026): Ort bleibt, notfalls bis an den Rand."""
    from PySide6.QtTest import QTest
    dialog = TemplateDialog(toolkit=adapter.toolkit_path())
    dialog.show()
    QTest.qWait(120)
    frei = dialog.screen().availableGeometry()
    for ziel in (frei.topLeft() + (frei.center() - frei.topLeft()) / 8, frei.bottomRight()):
        dialog.kind.setCurrentIndex(dialog.kind.findData("gpx"))
        QTest.qWait(80)
        dialog.move(ziel)
        QTest.qWait(40)
        ort = dialog.frameGeometry().topLeft()
        dialog.kind.setCurrentIndex(dialog.kind.findData("ac"))
        dialog.move(ort.x(), ort.y() - 400)                       # das tat Windows zwischendurch
        QTest.qWait(150)
        rahmen = dialog.frameGeometry()
        assert rahmen.top() >= frei.top() and rahmen.left() >= frei.left()
        assert rahmen.height() > frei.height() or rahmen.bottom() <= frei.bottom()
        if ziel != frei.bottomRight() and ort.y() + rahmen.height() <= frei.bottom():
            assert rahmen.topLeft() == ort
    dialog.close()


def test_importhinweise_bleiben_lesbar(editor):
    """Die Statuszeile wird nach Sekunden überschrieben: Hinweise stehen in einem Fenster, das den Editor nicht sperrt."""
    w = editor()
    w._show_import_notes("Honjo", ["erster Hinweis"])
    assert getattr(w, "_import_notes", None) is None              # ohne Oberfläche (Tests, Skripte) kein Fenster
    w.interactive = True
    try:
        w._show_import_notes("Honjo", ["erster Hinweis", "zweiter Hinweis"])
        box = w._import_notes
        assert box.isVisible() and not box.isModal() and "Honjo" in box.text()
        assert "erster Hinweis" in box.informativeText() and "zweiter Hinweis" in box.informativeText()
        box.close()
    finally:
        w.interactive = False


def test_speichern_unter_nimmt_beilagen_mit(tmp_path):
    """Eigene Modelle, Flagge und Ladebilder gehören zum Projekt (bis 22.12.2026 blieben sie im alten Ordner)."""
    alt = tmp_path / "alt"
    p = Project()
    p.save(alt)
    (alt / "modelle").mkdir()
    (alt / "modelle" / "modelle.json").write_text('{"schema": 1, "modelle": []}', encoding="utf-8")
    (alt / "modelle" / "haus.glb").write_bytes(b"glTF")
    (alt / "flagge.png").write_bytes(b"png")
    (alt / "loading_images" / "custom").mkdir(parents=True)
    (alt / "loading_images" / "custom" / "a.png").write_bytes(b"bild")
    (alt / "fremd.txt").write_text("bleibt", encoding="utf-8")
    p = Project.open(alt)
    p.manifest["bauen"] = {"flagge": "flagge.png"}
    p.manifest["loading_images"] = {"background": "loading_images/custom/a.png", "weg": "../ausserhalb.png"}
    p.save(tmp_path / "neu")
    neu = tmp_path / "neu"
    assert (neu / "modelle" / "haus.glb").read_bytes() == b"glTF" and (neu / "flagge.png").is_file()
    assert (neu / "loading_images" / "custom" / "a.png").is_file() and not (neu / "fremd.txt").exists()
    (neu / "modelle" / "haus.glb").write_bytes(b"neuer")
    p.save()                                                      # am selben Ort: nichts wird überschrieben
    assert (neu / "modelle" / "haus.glb").read_bytes() == b"neuer"


def test_entwurf_nur_unter_eigener_wurzel(tmp_path, eigene_entwuerfe):
    ordner = project.entwurf_anlegen()
    fremd = tmp_path / "fremd"
    fremd.mkdir()
    project.entwurf_loeschen(fremd)
    assert fremd.exists() and ordner.parent == eigene_entwuerfe
    project.entwurf_loeschen(ordner)
    assert not ordner.exists()


def test_feste_hoehe_in_3d_und_karte():
    boden = lambda x, z: 7.0  # noqa: E731
    o = {"x": 1.0, "z": 2.0, "hoehe_m": 2.5}
    assert umgebung.objekt_hoehe(o, boden) == 9.5 and umgebung.objekt_hoehe(dict(o, boden="absolut"), boden) == 2.5
    assert umgebung.ist_kachel(dict(o, boden="absolut", ueber_fahrbahn=True), 90.0)
    assert not umgebung.ist_kachel(dict(o, boden="absolut", ueber_fahrbahn=True), 5.0) and not umgebung.ist_kachel(o, 90.0)
    daten = umgebung.normalisieren({"schema": 1, "bodenbewuchs": True, "objekte": [dict(
        o, id="a", modell="eaid://environment_package/tracks/portimao/objects/idf/usr_haus", boden="absolut", ueber_fahrbahn=True)]})
    assert daten["objekte"][0]["boden"] == "absolut" and json.dumps(daten)
