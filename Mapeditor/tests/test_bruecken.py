"""Brücken (B5, 4.12.2026, docs/bruecken.md): Karte zeichnet die Brücke über der unteren Strecke, BR-01 bietet
„Raise the upper part“ an, der Arbeitsauftrag hebt den oberen Teil an."""

import math

from mapeditor.adapter import calculate_bridge_raise, calculate_preview


def acht(hoehe):
    """Lemniskate aus Kontrollpunkten: Mittellinien an der Kreuzung 2·hoehe übereinander."""
    punkte = []
    for i in range(96):
        t = 2 * math.pi * i / 96 + 0.9
        punkte.append([round(420 * math.sin(t), 2), round(420 * math.sin(t) * math.cos(t) * 1.3, 2),
                       round(hoehe * math.cos(t), 2)])
    return {"name": "Acht", "mittellinie": {"art": "kontrollpunkte", "hoehe_monoton": True, "punkte": punkte},
            "boxengasse": {"aktiv": False}}


def test_vorschau_liefert_bruecke_fuer_die_karte():
    v = calculate_preview({"raw": acht(4.0), "closed": True})
    assert len(v["bridges"]) == 1
    b = v["bridges"][0]
    assert len(b["deck"]) > 20 and len(b["left"]) == len(b["right"]) == len(b["center"])
    assert b["gap"] > 7.5 and not any(i["id"] == "BRUECKE_ZU_NIEDRIG" for i in v["issues"])


def test_zu_niedrig_meldet_br01_und_anheben_behebt_es():
    raw = acht(2.0)
    v = calculate_preview({"raw": raw, "closed": True, "check_only": True})
    assert any(i["id"] == "BRUECKE_ZU_NIEDRIG" for i in v["issues"])
    erg = calculate_bridge_raise({"raw": raw})
    assert erg["bericht"]["ok"] and erg["bericht"]["punkte"] > 0
    v2 = calculate_preview({"raw": erg["raw"], "closed": True, "check_only": True})
    assert not any(i["id"] == "BRUECKE_ZU_NIEDRIG" for i in v2["issues"])
    # nur der obere Teil steigt, die anderen Punkte bleiben
    alt, neu = raw["mittellinie"]["punkte"], erg["raw"]["mittellinie"]["punkte"]
    gestiegen = [i for i, (a, b) in enumerate(zip(alt, neu)) if b[2] > a[2] + 1e-6]
    assert gestiegen and all(neu[i][2] >= alt[i][2] for i in range(len(alt)))
    assert len(gestiegen) < len(alt) // 4


def test_br01_aktion_im_fenster(app):
    from mapeditor.project import Project
    from mapeditor.window import MainWindow
    p = Project()
    p.raw.clear()
    p.raw.update(acht(2.0))
    w = MainWindow(p, auto_preview=False)
    try:
        namen = [a[0] for a in w._issue_actions({"id": "BRUECKE_ZU_NIEDRIG", "level": "Fehler", "text": "x"})]
        assert "Oberen Teil anheben" in namen or "Raise the upper part" in namen
        p.raw["mittellinie"]["art"] = "segmente"          # nur für Kontrollpunkte angeboten
        namen = [a[0] for a in w._issue_actions({"id": "BRUECKE_ZU_NIEDRIG", "level": "Fehler", "text": "x"})]
        assert "Oberen Teil anheben" not in namen and "Raise the upper part" not in namen
    finally:
        w.document.undo.setClean()
        w.close()
