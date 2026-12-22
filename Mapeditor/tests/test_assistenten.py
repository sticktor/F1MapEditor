"""Assistenten B/C (20.12.2026, docs/mapeditor/assistenten_plan.md): Herkunft, Ersetzen, Übernehmen, Seite im Fenster."""
import copy
import json
import math

from mapeditor import assistenten
from mapeditor.adapter import calculate_assistant, calculate_preview
from mapeditor.project import Project
from mapeditor.window import MainWindow

from conftest import EXAMPLES


def _abschnitt(von, bis, **felder):
    return {"daten": {"abschnitte": [dict({"von_s": von, "bis_s": bis, "seite": "links"}, **felder)]}}


def _ergebnis(aid, eintraege):
    return {"assistent": aid, "eintraege": [dict(e, key=e.get("key", "k%d" % i), aktiv=True, status="neu", werte={})
                                            for i, e in enumerate(eintraege)], "vorschau": {}, "kennwerte": {}}


def test_uebernehmen_setzt_vor_eigene_abschnitte_und_merkt_stand():
    raw = {"mittellinie": {"art": "kontrollpunkte", "punkte": [[0, 0], [100, 0], [100, 100]]},
           "seitenraum": {"abschnitte": [{"von_s": 10, "bis_s": 20, "seite": "links", "auslauf": "gras"}]}}
    manifest, env = {}, None
    erg = _ergebnis("auslauf", [_abschnitt(100, 200, auslauf="kies"), _abschnitt(300, 400, auslauf="asphalt")])
    zahl = assistenten.uebernehmen(raw, manifest, env, "auslauf", erg, ["k0", "k1"], {"stil": "modern"})
    liste = raw["seitenraum"]["abschnitte"]
    assert zahl["abschnitte"] == 2
    assert [a.get("quelle") for a in liste] == ["assistent:auslauf", "assistent:auslauf", None]   # eigene zuletzt
    z = manifest["assistenten"]["auslauf"]
    assert len(z["abdruecke"]) == 2 and z["einstellungen"] == {"stil": "modern"}
    assert assistenten.veraltet(raw, manifest, env, "auslauf") is False
    raw["mittellinie"]["punkte"].append([0, 100])
    assert assistenten.veraltet(raw, manifest, env, "auslauf") is True


def test_neuer_lauf_ersetzt_nur_unveraenderte():
    raw = {"seitenraum": {"abschnitte": []}}
    manifest = {}
    erg = _ergebnis("auslauf", [_abschnitt(100, 200, auslauf="kies"), _abschnitt(300, 400, auslauf="asphalt")])
    assistenten.uebernehmen(raw, manifest, None, "auslauf", erg, ["k0", "k1"], {})
    raw["seitenraum"]["abschnitte"][1]["barriere_abstand"] = 9.0          # von Hand geändert
    assert assistenten.eigene(raw, manifest, None, "auslauf") == {"unveraendert": 1, "geaendert": 1}
    basis, _env = assistenten.ohne_eigene(raw, manifest, None, "auslauf")
    assert len(basis["seitenraum"]["abschnitte"]) == 1 and "quelle" not in basis["seitenraum"]["abschnitte"][0]
    erg2 = _ergebnis("auslauf", [_abschnitt(500, 600, auslauf="kies")])
    assistenten.uebernehmen(raw, manifest, None, "auslauf", erg2, ["k0"], {})
    liste = raw["seitenraum"]["abschnitte"]
    assert [(a["von_s"], a.get("quelle")) for a in liste] == [(500, "assistent:auslauf"), (300, None)]
    assert assistenten.entfernen(raw, manifest, None, "auslauf") == 1
    assert raw["seitenraum"]["abschnitte"] == [liste[-1]] and "assistenten" not in manifest


def test_objekte_bekommen_kennungen_und_zustand_in_der_umgebung():
    env = {"schema": 1, "bodenbewuchs": True, "objekte": [{"id": "o7", "modell": "m/a", "x": 0, "z": 0}]}
    manifest = {}
    objekte = [{"modell": "m/b", "x": 10.0, "z": 5.0, "hoehe_m": 0.0, "drehung_grad": 90.0, "skala": 1.0,
                "gruppe": "Assistant: Grandstands"}]
    erg = _ergebnis("tribuenen", [{"daten": {"objekte": objekte}}, {"key": "look", "daten": {"look": {"zuschauer": "modell"}}}])
    assistenten.uebernehmen({}, manifest, env, "tribuenen", erg, ["k0", "look"], {})
    neu = env["objekte"][-1]
    assert neu["id"] == "o8" and neu["quelle"] == "assistent:tribuenen"
    assert manifest["bauen"]["zuschauer"] == "modell" and "assistenten" not in manifest
    assert env["assistenten"]["tribuenen"]["abdruecke"] == [assistenten.fingerabdruck(neu)]
    neu["x"] = 20.0                                                         # verschoben: gehört jetzt dem Nutzer
    assistenten.uebernehmen({}, manifest, env, "tribuenen", _ergebnis("tribuenen", []), [], {})
    assert [o["id"] for o in env["objekte"]] == ["o7", "o8"] and "quelle" not in env["objekte"][1]


def test_boxengasse_und_ziel():
    raw = {"start_ziel": {"s": 0.0, "punkt": [1, 2]}}
    erg = _ergebnis("boxengasse", [{"daten": {"boxengasse": {"aktiv": True, "seite": "rechts"}, "start_ziel_s": 812.5}}])
    assistenten.uebernehmen(raw, {}, None, "boxengasse", erg, ["k0"], {})
    assert raw["boxengasse"] == {"aktiv": True, "seite": "rechts"}
    assert raw["start_ziel"] == {"s": 812.5}


def test_texte_aller_assistenten():
    for aid in assistenten.ALLE:
        assert assistenten.KARTEN[aid]["titel"] and assistenten.vorgaben(aid)
        assert isinstance(assistenten.zusammenfassung(aid, {"kennwerte": {}}), str)
    e = {"key": "T3", "status": "neu", "werte": {"kurve": "T3", "v_min": 120, "stufe": "mittel", "auslauf": "kies",
                                                  "breite_m": 18.0, "vorbarriere": "tecpro"}, "daten": {"x": 1}}
    assert "T3" in assistenten.eintrag_text("auslauf", e)
    assert "T3" in assistenten.eintrag_text("auslauf", dict(e, status="eigen"))


def test_gelaende_im_arbeitsprozess_ohne_hoehenkarte():
    raw = Project.open(EXAMPLES / "teststrecke.json").raw
    r = calculate_assistant({"assistent": "gelaende", "raw": raw, "einstellungen": {}, "basis": str(EXAMPLES)})
    assert r["eintraege"] == [] and r["warnungen"]


def test_seite_im_fenster_vorschau_uebernehmen_rueckgaengig(app):
    w = MainWindow(Project.open(EXAMPLES / "teststrecke.json"), auto_preview=False)
    try:
        w.install_preview(calculate_preview({"raw": w.document.project.raw, "basis": str(w.document.project.basis)}),
                          w.document.revision)
        w.open_assistants()
        assert w.category.currentData() == "assistenten" and not w.assistant_panel.isHidden()
        assert not w.properties.isVisible()
        erg = _ergebnis("auslauf", [dict(_abschnitt(100, 200, auslauf="kies"), key="T1"),
                                    dict(_abschnitt(900, 1000, auslauf="asphalt"), key="T2")])
        erg["vorschau"] = {"baender": [{"key": "T1", "innen": [[0, 0], [10, 0]], "aussen": [[10, 5], [0, 5]],
                                        "farbe": "#E5484D"}], "marken": [{"key": "T1", "x": 0, "z": 0, "text": "T1"}]}
        w._assistant_done("auslauf", w._assistant_key(), 0, json.dumps(erg))
        card = w.assistant_panel.karte("auslauf")
        assert card.liste.count() == 2 and card.gewaehlt() == ["T1", "T2"]
        assert w.map.assistant_preview["aid"] == "auslauf"
        card.liste.item(1).setCheckState(card.liste.item(1).checkState().__class__.Unchecked)
        assert w.map.assistant_preview["aus"] == {"T2"}
        assert not w.map.grab().isNull()                                   # Vorschauebene zeichnet
        w._assistant_apply("auslauf")
        liste = w.document.project.raw["seitenraum"]["abschnitte"]
        assert [a["von_s"] for a in liste] == [100] and liste[0]["quelle"] == "assistent:auslauf"
        assert w.map.assistant_preview is None and "auslauf" in w.document.project.manifest["assistenten"]
        assert card.stand.text() and not card.remove_button.isHidden()
        w.document.undo.undo()
        assert not (w.document.project.raw.get("seitenraum") or {}).get("abschnitte")
        assert "assistenten" not in w.document.project.manifest
        w.set_workspace("umgebung")
        assert w.assistant_panel.sichtbare() == assistenten.KULISSE
    finally:
        w.document.undo.setClean()
        w.close()


def test_veraltete_vorschau_wird_nicht_uebernommen(app):
    w = MainWindow(Project.open(EXAMPLES / "teststrecke.json"), auto_preview=False)
    try:
        w.install_preview(calculate_preview({"raw": w.document.project.raw, "basis": str(w.document.project.basis)}),
                          w.document.revision)
        w.open_assistants()
        erg = _ergebnis("drs", [{"key": "T1", "daten": {"zone": {"erkennung_m": 10, "aktivierung_m": 50,
                                                                 "ende_m": 600}}}])
        w._assistant_done("drs", w._assistant_key(), 0, json.dumps(erg))
        w.document.edit("Breite", lambda raw, meta: raw.setdefault("fahrbahn", {}).__setitem__("breite", 14.0))
        vorher = copy.deepcopy(w.document.project.raw)
        w._assistant_apply("drs")
        assert w.document.project.raw == vorher
        assert not w.assistant_panel.karte("drs").apply_button.isEnabled()
    finally:
        w.document.undo.setClean()
        w.close()


def test_ersetzende_vorschlaege_liegen_oben_und_geben_alte_werte_zurueck():
    alt = [{"von_s": 0, "bis_s": 900, "seite": "links", "auslauf": "gras", "barriere_abstand": 6.0}]
    raw, manifest = {"seitenraum": {"abschnitte": copy.deepcopy(alt)}}, {}
    e = _abschnitt(100, 200, auslauf="kies")
    e["daten"]["ersetzt"] = True
    assistenten.uebernehmen(raw, manifest, None, "auslauf", _ergebnis("auslauf", [e]), ["k0"], {})
    liste = raw["seitenraum"]["abschnitte"]
    assert [a["von_s"] for a in liste] == [0, 100]                          # der spätere Abschnitt gewinnt
    assert assistenten.eigene(raw, manifest, None, "auslauf")["unveraendert"] == 1
    assistenten.entfernen(raw, manifest, None, "auslauf")
    assert raw["seitenraum"]["abschnitte"] == alt


def test_von_hand_geaenderter_import_verliert_die_herkunft():
    from mapeditor import querschnitt
    raw = {"seitenraum": {"abschnitte": [{"von_s": 0.0, "bis_s": 50.0, "seite": "links", "auslauf": "gras",
                                          "quelle": "import"}]}}
    querschnitt.apply_section(raw, 0.0, 50.0, "links", {"auslauf": "kies"}, merge=True)
    assert raw["seitenraum"]["abschnitte"] == [{"von_s": 0.0, "bis_s": 50.0, "seite": "links", "auslauf": "kies"}]


def _mit_zielmetern():
    return {"start_ziel": {"s": 100.0}, "sektoren": {"grenzen_m": [300.0, 700.0]},
            "drs": {"zonen": [{"erkennung_m": 950.0, "aktivierung_m": 20.0, "ende_m": 400.0, "quelle": "assistent:drs"}]},
            "x_mode": {"zonen": [{"von_m": 500.0, "bis_m": 800.0, "partial_versatz_m": 60.0}]},
            "kurven": {"einzeln": [{"von_m": 410.0, "bis_m": 480.0, "name": "Kehre"}]}}


def test_ziel_verlegen_haelt_werte_an_ihrem_ort():
    raw = _mit_zielmetern()
    manifest = {"assistenten": {"drs": {"abdruecke": [assistenten.fingerabdruck(raw["drs"]["zonen"][0])]}}}
    assert assistenten.ziel_verlegen(raw, manifest, 450.0, 1000.0) == 4
    z = raw["drs"]["zonen"][0]
    assert (z["erkennung_m"], z["aktivierung_m"], z["ende_m"]) == (500.0, 570.0, 950.0)
    assert raw["x_mode"]["zonen"][0] == {"von_m": 50.0, "bis_m": 350.0, "partial_versatz_m": 60.0}
    assert (raw["kurven"]["einzeln"][0]["von_m"], raw["kurven"]["einzeln"][0]["bis_m"]) == (960.0, 30.0)
    assert raw["sektoren"]["grenzen_m"] == [250.0, 850.0]
    assert assistenten.eigene(raw, manifest, None, "drs") == {"unveraendert": 1, "geaendert": 0}   # Herkunft bleibt
    vorher = copy.deepcopy(raw)
    assistenten.ziel_verlegen(raw, manifest, -450.0, 1000.0)
    assistenten.ziel_verlegen(raw, manifest, 450.0, 1000.0)
    assert raw == vorher and assistenten.ziel_verlegen(raw, manifest, 1000.0, 1000.0) == 0         # ganze Runde = nichts


def test_boxengasse_nimmt_zonen_mit():
    raw = _mit_zielmetern()
    erg = _ergebnis("boxengasse", [{"daten": {"boxengasse": {"aktiv": True, "seite": "links"}, "start_ziel_s": 550.0,
                                              "ziel_versatz_m": 450.0, "laenge_m": 1000.0}}])
    assistenten.uebernehmen(raw, {}, None, "boxengasse", erg, ["k0"], {})
    assert raw["start_ziel"]["s"] == 550.0 and raw["drs"]["zonen"][0]["aktivierung_m"] == 570.0


def _ort(raw, meter):
    """Lage (x, z) einer Station ab Ziel, unabhängig vom Editor gerechnet."""
    from strecke import definition, mittellinie
    p = mittellinie.Mittellinie(definition.aus_dict(raw)).stationen([meter]).pos[0]
    return p[0], p[2]


def test_ziellinie_im_fenster_laesst_zonen_liegen(app):
    w = MainWindow(Project.open(EXAMPLES / "teststrecke.json"), auto_preview=False)
    try:
        def vorschau():
            w.install_preview(calculate_preview({"raw": w.document.project.raw, "basis": str(w.document.project.basis)}),
                              w.document.revision)
        w.document.edit("Zone", lambda raw, meta: raw.setdefault("drs", {}).__setitem__(
            "zonen", [{"erkennung_m": 4100.0, "aktivierung_m": 4200.0, "ende_m": 4700.0}]))
        vorschau()
        raw = lambda: w.document.project.raw
        soll = _ort(raw(), 4200.0)
        nah = lambda: math.dist(_ort(raw(), raw()["drs"]["zonen"][0]["aktivierung_m"]), soll) < 3.0
        w.map.station = 1500.0
        w.finish_at_cursor()
        assert raw()["start_ziel"]["punkt"] and raw()["drs"]["zonen"][0]["aktivierung_m"] != 4200.0 and nah()
        vorschau()
        w.finish_clear()                                                    # zurück auf start_ziel.s
        assert "punkt" not in raw()["start_ziel"] and nah()
        vorschau()
        w.category.setCurrentIndex(w.category.findData("start_ziel"))
        zeile = next(i for i, e in enumerate(w.properties.entries) if e[0] == "s")
        w.properties.item(zeile, 1).setText("250")                          # Eigenschaft von Hand
        assert raw()["start_ziel"]["s"] == 250 and nah()
        w.document.undo.undo()
        assert nah()
    finally:
        w.document.undo.setClean()
        w.close()


def test_eigene_kurven_sind_waehlbar_mit_hinweis(app):
    from mapeditor.assistenten_ui import AssistantCard
    card = AssistantCard("auslauf")
    e = dict(_abschnitt(100, 200, auslauf="kies"), key="T1", aktiv=False, status="eigen",
             werte={"kurve": "T1", "v_min": 90, "stufe": "niedrig", "auslauf": "kies", "breite_m": 10.0, "ersetzt": "eigen"})
    erg = {"eintraege": [e, {"key": "T2", "aktiv": False, "status": "boxengasse", "werte": {"kurve": "T2"}, "daten": {}}],
           "kennwerte": {"eigen": 1}}
    card.zeige_ergebnis(erg, assistenten.hinweise("auslauf", erg))
    assert card.gewaehlt() == [] and "eigene" in card.status.text() and "ersetzt deine Werte" in card.liste.item(0).text()
    from PySide6.QtCore import Qt
    card.liste.item(0).setCheckState(Qt.Checked)
    assert card.gewaehlt() == ["T1"] and card.apply_button.isEnabled()
    assert not card.liste.item(1).flags() & Qt.ItemIsUserCheckable
