"""Prüfmeldungen lesbar und mit Handlung (UX-Paket 6, 2.12.2026, Befunde M1, M3, M7).

* **Liste:** je Meldung eine Zeile – Symbol, verständlicher Titel (Regelkatalog ``i18n/regeln.csv`` in der
  Oberflächensprache), Ort, klein die Regelnummer (``zeile``). Vorher zwei bis drei Zeilen Werkzeugtext mit
  waagerechtem Rollbalken.
* **Detailbereich** (``MeldungsDetails``) für die angeklickte Meldung: **Was** (Titel und vollständiger Text),
  **Folge** (aus der Stufe: Bau bricht ab / läuft weiter / nur Information), **Was tun** (``i18n/regel_hilfe.csv``,
  zuerst für die Regeln, die in echten Projekten und Bauberichten auftreten), Ist und Soll, dazu Knöpfe, die das
  Fenster je Meldung liefert (``aktionen(meldung) → [(Text, Funktion)]``).

Kommandozeilennamen erscheinen nie; die Regelnummer steht klein am Ende.
"""

from __future__ import annotations

import html
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout

from .i18n import HIER, N_, lade_tabelle, lade_regeln, meldung, sprache, tr, trn
from .ux import level_text, zahl

SYMBOLE = {"Fehler": "✖", "Warnung": "▲", "Hinweis": "ⓘ", "Nicht geprüft": "○"}
FARBEN = {"Fehler": "#F07878", "Warnung": "#D6A94A", "Hinweis": "#63BFCF", "Nicht geprüft": "#8D9BA9"}
FOLGE = {"Fehler": N_("The build stops at this point – fix it first."),
         "Warnung": N_("The build goes ahead; check this place in the game."),
         "Hinweis": N_("Information only, nothing breaks."),
         "Nicht geprüft": N_("The build checks this rule.")}
#: Warnung ohne Ort: keine „Stelle“, die man ansehen könnte
FOLGE_OHNE_ORT = N_("The build goes ahead; check the result in the game.")
REGEL_HILFE = HIER / "regel_hilfe.csv"            # HIER = Ordner i18n
#: Kategorie der Eigenschaften, in der sich eine Meldung beheben lässt: Knopf im Detailbereich, und solange die Meldung da ist, steht die
#: Kategorie auch ohne „Advanced settings“ in der Liste
KATEGORIEN = {
    "GRID_IN_KURVE": "startaufstellung", "DRS_ANZAHL": "drs_zonen", "DRS_ZONE_UNGUELTIG": "drs_zonen", "DRS_ZONEN_UEBERLAPPEN": "drs_zonen",
    "XMODE_IN_KURVE": "xmode_zonen", "XMODE_EIGENE_UNGETESTET": "xmode_zonen", "XMODE_ZONE_UNGUELTIG": "xmode_zonen",
    "XMODE_ZONEN_UEBERLAPPEN": "xmode_zonen", "DEF_WARNUNG:klothoide_gekuerzt": "mittellinie", "GEO_KRUEMMUNG_SPRUNG": "mittellinie",
    "GEO_HOEHE_UEBERSCHWINGT": "mittellinie", "BOX_ANZAHL_ANGEHOBEN": "boxengasse", "BOX_BEGRENZT": "boxengasse",
    "BOX_LINIE_KURVE": "boxengasse", "BOX_SPLINE_SPRUNG": "boxengasse", "BRUECKE_ZEITNAHME": "sektoren"}
#: Sammelregeln: eine Regel, verschiedene Meldungen. Je Art (erkannt am englischen Originaltext des Werkzeugkastens)
#: ein eigener Titel und ein eigenes „Was tun“ (Zeile ``ID:art`` in ``regel_hilfe.csv``); M1: statt „Note from the
#: definition loader/centreline“ steht da, was los ist.
UNTERARTEN = {
    "DEF_WARNUNG": (
        (re.compile(r"^Clothoid transition shortened"), "klothoide_gekuerzt",
         N_("Clothoid transitions shortened at short segments")),
        (re.compile(r"^Clothoid transition too short"), "klothoide_fehlt",
         N_("Curvature jump: segments too short for a transition")),
        (re.compile(r"^Total turning"), "drehung", N_("The lap does not close in direction")),
        (re.compile(r"^Direction error when closing"), "richtung", N_("Small kink where the lap closes")),
        (re.compile(r"^Closing error"), "schliessfehler", N_("Small closing gap spread over the lap")),
    ),
    # UX M9 (3.12.2026): zwei verschiedene Fälle unter einem Titel waren in der Liste nicht zu unterscheiden
    "BOX_LINIE_KURVE": (
        (re.compile(r"pit entry line lies in corner"), "einfahrt", N_("White pit entry line starts in a corner")),
        (re.compile(r"pit exit line ends"), "ausfahrt", N_("White pit exit line ends too close before the next corner")),
    ),
    # Zweiter Erstnutzer-Test, Befund 13: viermal dieselbe Zeile „Deviation from FIA Grade 1 values (width, grid width, …)“
    "FIA_KENNWERT": (
        (re.compile(r"^Track width"), "breite", N_("Track only {ist} wide (FIA at least {soll})")),
        (re.compile(r"^Grid only"), "grid", N_("Starting grid only {ist} wide (FIA at least {soll})")),
        (re.compile(r"^Track length"), "laenge", N_("Lap of {ist} (FIA {soll})")),
        (re.compile(r"^Straight of"), "gerade", N_("Straight of {ist} (FIA at most {soll})")),
        (re.compile(r"^Banking"), "neigung", N_("Banking of {ist} (FIA at most {soll})")),
        (re.compile(r"^Gradient at start/finish"), "steigung", N_("Start/finish slopes by {ist} (FIA at most {soll})")),
    ),
}
#: Meldungsarten mit Werten im Titel: Einheit von Ist und Soll
TITEL_EINHEIT = {("FIA_KENNWERT", art): einheit for art, einheit in (
    ("breite", " m"), ("grid", " m"), ("laenge", " m"), ("gerade", " m"), ("neigung", "°"), ("steigung", " %"))}
#: Regeln, deren Ist/Soll ein Verhältnis ohne Einheit ist (UX M10: „1.88 / <= 0.85“ erklärte nichts) oder die es im Text schon sagen
OHNE_IST_SOLL = {"BOX_FALTET", "LAGE_AUSSERHALB_LOCH"}
#: Regeln, deren Ort ein Objekt der Umgebung oder ein eigenes Modell ist
OBJEKTREGELN = ("UMG_", "MOD_")
#: Ab so vielen gleichen Meldungen (Regel, Art, Stufe) zeigt die Liste eine Sammelzeile (UX B15)
GRUPPE_AB = 5
_cache = {}


def _tabelle(name):
    """Regelkatalog bzw. „Was tun“ je Regel als {id: Zeile} (einmal gelesen)."""
    if name not in _cache:
        try:
            zeilen = lade_regeln() if name == "regeln" else lade_tabelle(REGEL_HILFE)
        except OSError:
            zeilen = []
        _cache[name] = {z.get("id"): z for z in zeilen if z.get("id")}
    return _cache[name]


def _sprachwert(zeile):
    return (zeile or {}).get(sprache()) or (zeile or {}).get("en") or ""


def deutsche_zahlen(text):
    """Dezimalpunkt in Zahlen von Werkzeugmeldungen als Komma (nur Deutsch)."""
    if sprache() != "de":
        return str(text)
    return re.sub(r"(?<![\w.])(-?\d+)\.(\d+)(?![\w.])", r"\1,\2", str(text))


def unterart(issue):
    """(Art, Titel) einer Meldung einer Sammelregel oder (None, None)."""
    for muster, art, name in UNTERARTEN.get(issue.get("id"), ()):
        if muster.search(str(issue.get("text", ""))):
            return art, name
    return None, None


def _mit_einheit(wert, einheit) -> str:
    """„11,5 m“, „12 m“, „5,7°“; eine Spanne „3500–7000 m“ bekommt Tausenderzeichen."""
    if isinstance(wert, str):
        zahlen = re.findall(r"\d+(?:\.\d+)?", wert)
        return "–".join(zahl(float(z), 0) for z in zahlen) + einheit if zahlen else wert
    return zahl(wert, 0 if abs(float(wert) - round(float(wert))) < 0.05 else 1) + einheit


def titel(issue) -> str:
    """Verständlicher Titel der Meldung: Titel der Meldungsart einer Sammelregel, sonst Regeltitel in der
    Oberflächensprache, sonst der erste Satz des Texts."""
    art, name = unterart(issue)
    einheit = TITEL_EINHEIT.get((issue.get("id"), art))
    if art and einheit is None:
        return tr(name)
    if art and not issue.get("gruppe") and issue.get("ist") is not None:         # Sammelzeilen behalten den allgemeinen Titel
        return tr(name, ist=_mit_einheit(issue["ist"], einheit), soll=_mit_einheit(issue.get("soll"), einheit))
    eintrag = _sprachwert(_tabelle("regeln").get(issue.get("id")))
    if eintrag:
        return eintrag
    text = deutsche_zahlen(meldung(issue.get("text", "")))
    erster = re.split(r"(?<=[.:!?])\s", text, maxsplit=1)[0] if text else ""
    return erster or str(issue.get("id", ""))


def kategorie(issue):
    """Kategorie der Eigenschaften zu einer Meldung (``KATEGORIEN``) oder None."""
    art = unterart(issue)[0]
    return KATEGORIEN.get(f"{issue.get('id')}:{art}") or KATEGORIEN.get(issue.get("id"))


def was_tun(issue):
    """„Was tun“ für die Meldung in der Oberflächensprache (erst die Meldungsart ``ID:art``, dann die Regel) oder None."""
    art, _name = unterart(issue)
    hilfe = _tabelle("hilfe")
    zeile = hilfe.get(f"{issue.get('id')}:{art}") if art else None
    return _sprachwert(zeile or hilfe.get(issue.get("id"))) or None


def regelnummer(issue) -> str:
    """Kurze Nummer der Regel („BO-01“); ungeprüfte Regeln kommen nur mit ihrer Kennung, die Nummer steht im Katalog
    (vorher stand „BOX_SPLINE_NICHT_VERLAENGERT“ in der Liste; Erstnutzer-Test, Befund 17)."""
    return str(issue.get("kurz") or (_tabelle("regeln").get(issue.get("id")) or {}).get("kurz") or issue.get("id", ""))


def ort(issue) -> str:
    """Ort kurz: „Mittellinie 989 m“, „Boxengasse 120 m“, „Objekt …“ (leer ohne Ort)."""
    location = issue.get("ort") or {}
    station = location.get("station_m", issue.get("s"))
    teile = []
    if station is not None:
        spline = {"mittellinie": tr("Centreline"), "maintrack": tr("Track"), "pitlane": tr("Pit lane")}.get(
            location.get("spline", "mittellinie"), str(location.get("spline", "")))
        teile.append(f"{spline} {zahl(station, 0, 'm')}")
    objekt = location.get("objekt")
    if objekt and str(issue.get("id", "")).startswith(OBJEKTREGELN):
        teile.append(tr("object {kennung}", kennung=objekt))
    elif objekt:                               # Ort der Rennlogik („AI braking line 3“, „pit wall“): übersetzt, kein Objekt
        teile.append(meldung(objekt))
    return " · ".join(teile)


def gruppen_schluessel(issue):
    return (issue.get("id"), unterart(issue)[0], issue.get("level"), bool(issue.get("bau_veraltet")))


def gruppieren(issues, ab=GRUPPE_AB, einzeln=()):
    """Gleiche Meldungen (Regel, Meldungsart, Stufe) ab ``ab`` Stück als eine Sammelzeile ``{"gruppe": [...], …}`` an
    der Stelle der ersten (UX B15, 3.12.2026: 78 Zeilen „Environment object on a slope“ nach einem Bau). ``einzeln``:
    Regel-IDs/-nummern, die einzeln bleiben (Suche nach der Regel, „List each“)."""
    from collections import Counter
    zaehler = Counter(gruppen_schluessel(i) for i in issues)
    aus, gruppen = [], {}
    for issue in issues:
        k = gruppen_schluessel(issue)
        if zaehler[k] >= ab and issue.get("id") not in einzeln and issue.get("kurz") not in einzeln:
            if k not in gruppen:
                gruppen[k] = {"gruppe": [], "id": issue.get("id"), "kurz": issue.get("kurz"), "level": issue.get("level"),
                              "text": issue.get("text"), "bau_veraltet": issue.get("bau_veraltet")}
                aus.append(gruppen[k])
            gruppen[k]["gruppe"].append(issue)
        else:
            aus.append(issue)
    return aus


def zeile(issue) -> str:
    """Eine Listenzeile: Symbol, Titel, Ort (bei Sammelzeilen die Anzahl), Herkunft aus dem Bau, Regelnummer."""
    level = issue.get("level", "Hinweis")
    teile = [f"{SYMBOLE.get(level, '•')}  {titel(issue)}"]
    if issue.get("gruppe"):
        teile.append(trn(len(issue["gruppe"]), "{n} place", "{n} places"))
    else:
        wo = ort(issue)
        if wo:
            teile.append(wo)
    if issue.get("bau_veraltet"):       # UX B14: nach einer Änderung „aus dem letzten Bau“, statt Bau-ID-Hash
        teile.append(tr("from the last build"))
    elif issue.get("bau_id"):
        teile.append(tr("from the build"))
    teile.append(regelnummer(issue))
    return "  ·  ".join(teile)


def detail_html(issue) -> str:
    """Was / Folge / Was tun / Ist und Soll als kleines HTML für den Detailbereich."""
    level = issue.get("level", "Hinweis")
    farbe = FARBEN.get(level, "#8D9BA9")
    zeilen = [f'<span style="color:{farbe}; font-weight:600;">{SYMBOLE.get(level, "•")} '
              f'{html.escape(level_text(level))}</span> &nbsp;<b>{html.escape(titel(issue))}</b>']
    if issue.get("gruppe"):                    # Sammelzeile (UX B15): Anzahl und die ersten Orte
        mitglieder = issue["gruppe"]
        orte = [ort(m) for m in mitglieder if ort(m)]
        zeilen.append(html.escape(trn(len(mitglieder), "{n} place", "{n} places")
                                  + (": " + ", ".join(orte[:8]) + (" …" if len(orte) > 8 else "") if orte else "")))
        issue = dict(mitglieder[0], gruppe=None)
    text = deutsche_zahlen(meldung(issue.get("text", "")))
    if text and text.strip() != titel(issue).strip():
        zeilen.append(html.escape(text))
    wo = ort(issue)
    if wo:
        zeilen.append(f'<span style="color:#8D9BA9;">{html.escape(tr("Where:"))}</span> {html.escape(wo)}')
    folge = FOLGE_OHNE_ORT if level == "Warnung" and not wo else FOLGE.get(level, FOLGE["Hinweis"])
    zeilen.append(f'<span style="color:#8D9BA9;">{html.escape(tr("Consequence:"))}</span> {html.escape(tr(folge))}')
    hilfe = was_tun(issue)
    if hilfe:
        zeilen.append(f'<span style="color:#8D9BA9;">{html.escape(tr("What to do:"))}</span> {html.escape(hilfe)}')
    if (issue.get("ist") is not None or issue.get("soll") is not None) and issue.get("id") not in OHNE_IST_SOLL:
        zeilen.append(f'<span style="color:#8D9BA9;">{html.escape(tr("Actual / target:"))}</span> '
                      f'{html.escape(deutsche_zahlen(meldung(issue.get("ist", "–"))))} / '
                      f'{html.escape(deutsche_zahlen(meldung(issue.get("soll", "–"))))}')
    # Regelnummer klein (für Fehlerberichte und die Suche); die interne Kennung nur, wenn es keine Nummer gibt
    zeilen.append(f'<span style="color:#8D9BA9; font-size:11px;">'
                  f'{html.escape(regelnummer(issue))}</span>')
    return "<br>".join(zeilen)


class MeldungsDetails(QFrame):
    """Detailbereich neben der Liste: zeigt die angeklickte Meldung und die Knöpfe, die ``aktionen`` liefert."""

    def __init__(self, aktionen=None, parent=None):
        super().__init__(parent)
        self.setObjectName("meldungsdetails")
        self.setFrameShape(QFrame.StyledPanel)
        self.aktionen = aktionen or (lambda issue: [])
        self.issue = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.RichText)
        self.text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.rollbereich = QScrollArea()                 # lange Meldungen rollen statt abgeschnitten zu werden
        self.rollbereich.setWidgetResizable(True)
        self.rollbereich.setFrameShape(QFrame.NoFrame)
        self.rollbereich.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.rollbereich.setWidget(self.text)
        layout.addWidget(self.rollbereich, 1)
        self.knoepfe_zeile = QHBoxLayout()
        layout.addLayout(self.knoepfe_zeile)
        self.knoepfe = []
        self.zeigen(None)

    def zeigen(self, issue):
        """Meldung zeigen (None: kurzer Hinweis, was der Bereich tut)."""
        self.issue = issue
        for knopf in self.knoepfe:
            self.knoepfe_zeile.removeWidget(knopf)
            knopf.deleteLater()
        self.knoepfe = []
        if issue is None:
            self.text.setText('<span style="color:#8D9BA9;">%s</span>' % html.escape(
                tr("Click a message: what it means, what follows and what to do appear here.")))
            return
        self.text.setText(detail_html(issue))
        for beschriftung, funktion in list(self.aktionen(issue))[:3]:
            knopf = QPushButton(beschriftung)
            knopf.clicked.connect(lambda _c=False, f=funktion: f())
            self.knoepfe_zeile.addWidget(knopf)
            self.knoepfe.append(knopf)
        if self.knoepfe:
            self.knoepfe_zeile.addStretch(1)
