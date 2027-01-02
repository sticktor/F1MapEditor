"""Erlaubte Bereiche der Eigenschaftsfelder (Erstnutzer-Test, Befund 11).

Der Werkzeugkasten nimmt fast jede Zahl an: Eine Boxengasse von 200 m Breite wurde ohne ein Wort übernommen. Die Bereiche hier sind
weit gefasst (alles, was eine Strecke sinnvoll haben kann); sie fangen Tippfehler ab, keine ungewöhnlichen Entwürfe. Feinere Grenzen
und Vergleiche mit den Spielstrecken melden die Prüfregeln.
"""

from __future__ import annotations

from .i18n import tr
from .ux import zahl

#: „Kategorie.Feld“ oder „Feld“ → (kleinster, größter Wert, Einheit)
GRENZEN = {
    "breite": (4.0, 60.0, "m"), "breite_links": (2.0, 40.0, "m"), "breite_rechts": (2.0, 40.0, "m"),
    "querneigung_grad": (-40.0, 40.0, "°"), "fahrbahn.randlinie_breite": (0.0, 2.0, "m"), "fahrbahn.uebergang_m": (0.0, 500.0, "m"),
    "mittellinie.abtastung_m": (0.25, 10.0, "m"), "mittellinie.glaettung_m": (0.0, 300.0, "m"),
    "mittellinie.approximation_m": (0.0, 60.0, "m"), "mittellinie.hoehen_glaettung_m": (0.0, 500.0, "m"),
    "start_ziel.linienbreite": (0.1, 10.0, "m"),
    "randstein.breite": (0.0, 8.0, "m"), "randstein.profil_hoehe_m": (0.0, 0.4, "m"), "randstein.tief_breite_m": (0.0, 5.0, "m"),
    "randstein.tief_m": (0.0, 0.3, "m"), "gruenstreifen.breite": (0.0, 100.0, "m"),
    "barriere.abstand": (0.0, 200.0, "m"), "barriere.hoehe": (0.1, 10.0, "m"), "barriere.dicke": (0.05, 5.0, "m"),
    "barriere.mindestabstand": (0.0, 100.0, "m"),
    "bremsmarker.min_abbau_kmh": (0.0, 300.0, "km/h"), "bremsmarker.rand_m": (0.0, 60.0, "m"),
    "boxengasse.breite": (6.0, 40.0, "m"), "boxengasse.abstand_fahrbahn": (0.0, 200.0, "m"),
    "boxengasse.einfahrt_vor_start_m": (0.0, 5000.0, "m"), "boxengasse.ausfahrt_nach_start_m": (0.0, 5000.0, "m"),
    "boxengasse.boxen": (1, 24, ""), "boxengasse.box_abstand_m": (6.0, 50.0, "m"), "boxengasse.tempolimit_kmh": (20.0, 350.0, "km/h"),
    "boxengasse.hinter_box_m": (0.0, 50.0, "m"), "boxengasse.uebergang_m": (10.0, 1000.0, "m"),
    "boxengasse.mauer_hoehe": (0.1, 10.0, "m"), "boxengasse.gebaeude_tiefe_m": (3.0, 100.0, "m"),
    "boxengasse.gebaeude_hoehe_m": (2.0, 60.0, "m"),
    "startaufstellung.anzahl": (1, 30, ""), "startaufstellung.abstand_m": (2.0, 50.0, "m"),
    "startaufstellung.abstand_pole_m": (0.0, 1000.0, "m"),
    "drs.anzahl": (0, 8, ""), "drs.mindestlaenge_m": (50.0, 5000.0, "m"),
    "kurven.mindestwinkel_grad": (1.0, 180.0, "°"),
    "ideallinie.sicherheitsabstand_m": (0.0, 8.0, "m"), "ideallinie.randstein_nutzen": (0.0, 1.0, ""),
    "bruecke.dicke_m": (0.2, 15.0, "m"), "bruecke.lichte_hoehe_m": (2.0, 60.0, "m"), "bruecke.schulter_m": (0.0, 30.0, "m"),
}


def bereich(key, category=None):
    """(von, bis, Einheit) des Felds oder None."""
    return GRENZEN.get(f"{category}.{key}") or (GRENZEN.get(key) if "." not in key else None)


def bereich_text(key, category=None) -> str:
    """Zeile für den Erklärtext am Feld („Allowed: 6 to 40 m“), leer ohne Grenzen."""
    b = bereich(key, category)
    return tr("Allowed: {von} to {bis}", von=_wert(b[0]), bis=_wert(b[1], b[2])) if b else ""


def pruefen(key, category, wert):
    """``ValueError`` mit dem erlaubten Bereich, wenn eine Zahl außerhalb liegt."""
    b = bereich(key, category)
    if b is None or isinstance(wert, bool) or not isinstance(wert, (int, float)) or b[0] <= wert <= b[1]:
        return
    raise ValueError(tr("{wert} is not possible here. Allowed: {von} to {bis}.", wert=_wert(wert), von=_wert(b[0]), bis=_wert(b[1], b[2])))


def _wert(wert, einheit=""):
    text = zahl(wert, 3)
    trenner = "," if "," in text[-4:] else "."                  # Nachkommastellen ohne überflüssige Nullen
    if trenner in text[-4:]:
        text = text.rstrip("0").rstrip(trenner)
    return f"{text} {einheit}".strip()
