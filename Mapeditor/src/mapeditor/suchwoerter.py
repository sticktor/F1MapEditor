"""Katalogsuche mit Wörtern der eigenen Sprache (Erstnutzer-Test 28.12.2026, Befund 13).

Die Modelle heißen wie in den Spieldateien („cat_grandstand_tribuna_e“). Wer „Tribüne“, „Baum“ oder „관중석“ eintippt, fand
deshalb nichts. ``i18n/suchwoerter.csv`` ordnet solche Wörter den Namensteilen der Modelle zu: Spalte ``modell`` Namensteile
(mit Leerzeichen getrennt, ``kategorie:baum`` für eine ganze Kategorie), Spalte ``woerter`` Suchwörter aller Sprachen (mit
Komma getrennt). Alle Sprachen gelten immer, egal welche die Oberfläche hat. Reine Logik ohne Qt.
"""

from __future__ import annotations

import re
import unicodedata

from .i18n import HIER, lade_tabelle

TABELLE = HIER / "suchwoerter.csv"
#: Ab so vielen Buchstaben genügt der Anfang eines Suchworts („Trib“ findet Tribünen)
ANFANG_AB = 3
_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})
_woerter = None


def einfach(text) -> str:
    """Kleinschreibung ohne Akzente: „Tribüne“ → „tribune“."""
    zerlegt = unicodedata.normalize("NFKD", str(text).casefold())
    return "".join(z for z in zerlegt if not unicodedata.combining(z))


def _formen(wort) -> set:
    """Schreibweisen eines Suchworts: mit und ohne Umlaut, auch „Tribuene“."""
    klein = str(wort).strip().casefold()
    return {einfach(klein), einfach(klein.translate(_UMLAUTE))}


def tabelle() -> list:
    """[(Namensteile, Kategorien, Suchwörter)], einmal gelesen."""
    global _woerter
    if _woerter is None:
        _woerter = []
        for zeile in lade_tabelle(TABELLE):
            teile = zeile["modell"].split()
            kategorien = {t.split(":", 1)[1] for t in teile if t.startswith("kategorie:")}
            woerter = set().union(*(_formen(w) for w in zeile["woerter"].split(",")))
            _woerter.append(({t for t in teile if ":" not in t}, kategorien, woerter))
    return _woerter


class Suchtext:
    """Was ein Modell für die Suche hergibt: Text (Name, Familie, Kennung, angezeigte Namen) und seine Namensteile."""

    def __init__(self, texte, name, kategorie=None):
        self.text = " ".join(einfach(t) for t in texte if t)
        self.teile = [t for t in re.split(r"[\W_\d]+", einfach(name)) if t]
        self.kategorie = kategorie

    def _hat(self, teil) -> bool:
        """Namensteil vorhanden; kurze („cam“, „oak“) nur ganz, sonst genügt der Anfang („light“ in „lightpole“)."""
        return any(t == teil or len(teil) > 3 and t.startswith(teil) for t in self.teile)


def _gemeint(wort) -> tuple:
    """(Namensteile, Kategorien), die ein eingetipptes Wort laut Tabelle meint: ganzes Suchwort, sein Anfang („Trib“) oder seine
    Mehrzahl („Tribünen“)."""
    alle_teile, alle_kategorien = set(), set()
    for teile, kategorien, woerter in tabelle():
        if any(w == wort or len(wort) >= ANFANG_AB and w.startswith(wort) or len(w) > 3 and wort.startswith(w) and len(wort) - len(w) <= 2
               for w in woerter):
            alle_teile |= teile
            alle_kategorien |= kategorien
    return alle_teile, alle_kategorien


def treffer(eingabe, modelle) -> list:
    """Modelle (``Suchtext``), auf die alle Wörter der Eingabe passen; bei leerer Eingabe alle."""
    aus = list(modelle)
    for wort in einfach(eingabe).split():
        teile, kategorien = _gemeint(wort)
        aus = [m for m in aus if wort in m.text or m.kategorie in kategorien or any(m._hat(t) for t in teile)]
    return aus
