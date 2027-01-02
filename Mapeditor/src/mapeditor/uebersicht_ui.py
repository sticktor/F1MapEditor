"""Übersicht der Eigenschaften (UX-Paket 7a, 2.12.2026, Befunde A9 und P1).

Ohne Auswahl zeigte die rechte Spalte nur „Nothing selected – click an object in the map or list.“; dass in der
Klappliste darüber 21 Streckenkategorien warten, sah man nicht, und nichts zeigte, wo eigene Werte stehen. Jetzt:

* **Übersicht** (``Uebersicht``) im Leerzustand der Kategorie „Selected object“: Gruppen Aussehen, Strecke,
  Seitenraum, Rennbetrieb, Fahrlinie; je Kategorie Titel (Link), ein Satz und ein Punkt ●, wenn das Projekt dort eigene
  Werte hat. Ein Klick öffnet die Kategorie; eine Auswahl in der Karte ersetzt die Übersicht wie bisher.
* **Klappliste** aus denselben Gruppen (``GRUPPEN``), mit demselben Punkt als Symbol (``eigene_werte``).
"""

from __future__ import annotations

import html

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QLabel

from .i18n import N_, tr, trn
from .project import NEUE_STRECKE

#: Gruppen der Eigenschaften: (Überschrift, [(Schlüssel, Titel, ein Satz)]). „Selected object“ steht davor.
GRUPPEN = (
    (N_("LOOK"), (
        ("aussehen", N_("Look and identity"),
         N_("Name in the game menus, flag, road surface, tyre marks, ground and surroundings.")),)),
    (N_("TRACK"), (
        ("fahrbahn", N_("Road (whole track)"), N_("Width and edge lines of the whole track; scale the track.")),
        ("sections", N_("Sections: width / banking"), N_("Different width or banking on parts of the lap.")),
        ("mittellinie", N_("Centreline: smoothing, transitions"),
         N_("How the line through your points is smoothed and closed; clothoid transitions.")),
        ("start", N_("Segment start"), N_("Start point and direction of the first segment.")),
        ("start_ziel", N_("Start / finish"), N_("Where the finish line lies and how wide it is.")),
        ("bruecke", N_("Bridges"),
         N_("Where the track crosses itself: deck, clearance, barriers on the bridge and abutments.")),
        ("bruecken_einzeln", N_("Bridges (each)"), N_("Own values for a single bridge.")))),
    (N_("TRACKSIDE"), (
        ("randstein", N_("Kerb"), N_("Kerbs on the corners: when, how wide, which colour.")),
        ("gruenstreifen", N_("Grass strip"), N_("Grass between kerb and run-off.")),
        ("kiesbett", N_("Gravel bed"), N_("Gravel traps on the outside of corners.")),
        ("barriere", N_("Barrier"), N_("Walls along the track: distance, height and gaps.")),
        ("bremsmarker", N_("Distance boards (braking points)"),
         N_("Boards 50 to 250 m before corners with heavy braking.")))),
    (N_("RACE"), (
        ("boxengasse", N_("Pit lane"), N_("Side, entry and exit, pit boxes, speed limit and pit wall.")),
        ("startaufstellung", N_("Starting grid"), N_("Grid slots behind the finish line: count, spacing, pole side.")),
        ("sektoren", N_("Sectors (automatic)"), N_("Three timing sectors, placed by the editor.")),
        ("drs", N_("DRS (automatic)"), N_("DRS zones on the longest straights, placed by the editor.")),
        ("drs_zonen", N_("DRS: own zones"), N_("Your own DRS zones instead of the automatic ones.")),
        ("xmode_zonen", N_("Straight Mode: zones"),
         N_("Your own Straight Mode zones (2026 aero) instead of the base package's.")),
        ("kameras", N_("Cameras (replays)"), N_("Replay and TV cameras of the base package, moved to your track.")))),
    (N_("RACING LINE"), (
        ("kurven", N_("Corner detection"), N_("When a bend counts as a corner and gets a number (T1, T2 …).")),
        ("kurven_einzeln", N_("Corners (each)"),
         N_("Name, kerbs, gravel, boards, bollards and AI speed for each corner.")),
        ("ideallinie", N_("Racing line"), N_("How the racing line, braking points and AI pace are calculated.")))),
)
#: Felder der Kategorie „Centreline“ (wie ``MainWindow._refresh_properties``)
MITTELLINIE_FELDER = ("abtastung_m", "approximation_m", "glaettung_m", "hoehen_glaettung_m", "hoehe_monoton",
                      "schliessen", "max_schliessfehler_m", "uebergaenge")
#: Kategorien, die erst mit „Advanced settings“ immer in der Liste stehen (Nutzer 30.12.2026): Die 23 Kategorien der rechten Spalte
#: schreckten im Erstnutzer-Test ab. Ohne den Schalter erscheinen sie nur, wenn sie gebraucht werden (``sichtbare``)
ERWEITERT = ("mittellinie", "start", "bruecke", "bruecken_einzeln", "gruenstreifen", "bremsmarker", "startaufstellung", "sektoren",
             "drs", "xmode_zonen", "kameras", "kurven", "kurven_einzeln", "ideallinie")
#: Link der Übersicht, der den Schalter einschaltet
MEHR = "#erweitert"
PUNKT = "#5BD08A"                 # Farbe des Punkts „eigene Werte“
LINK = "#63BFCF"


def _gefuellt(wert):
    return wert not in (None, "", [], {})


def titel(key) -> str:
    """Titel einer Kategorie (englisch, für ``tr``)."""
    return next((t for _u, eintraege in GRUPPEN for k, t, _s in eintraege if k == key), key)


def sichtbare(erweitert, eigene=(), gebraucht=()) -> tuple:
    """Schlüssel der Kategorien in der Klappliste: alle mit ``erweitert``, sonst die Grundkategorien, dazu jede mit eigenen Werten des
    Projekts und jede in ``gebraucht`` (gerade offen, von einer Prüfmeldung genannt, Brücken bei einer Kreuzung …)."""
    noetig = set(eigene) | set(gebraucht)
    return tuple(k for _u, eintraege in GRUPPEN for k, _t, _s in eintraege if erweitert or k not in ERWEITERT or k in noetig)


def _ohne_vorgaben(raw) -> dict:
    """Definition ohne die Werte, die der Editor jeder neuen Strecke mitgibt."""
    raw = dict(raw or {})
    for key, vorgaben in NEUE_STRECKE.items():
        if isinstance(raw.get(key), dict):
            raw[key] = {k: v for k, v in raw[key].items() if k not in vorgaben or v != vorgaben[k]}
    return raw


def eigene_werte(raw, manifest=None) -> set:
    """Schlüssel der Kategorien, in denen das Projekt eigene Werte setzt (Punkt ●)."""
    raw = _ohne_vorgaben(raw)
    eigene = set()
    for key in ("start_ziel", "randstein", "gruenstreifen", "kiesbett", "barriere", "bremsmarker", "boxengasse",
                "startaufstellung", "sektoren", "kameras", "ideallinie"):
        if isinstance(raw.get(key), dict) and any(_gefuellt(v) or v is False for v in raw[key].values()):
            eigene.add(key)
    for key, liste, unter in (("fahrbahn", "sections", "abschnitte"), ("drs", "drs_zonen", "zonen"),
                              ("kurven", "kurven_einzeln", "einzeln"), ("bruecke", "bruecken_einzeln", "einzeln")):
        werte = raw.get(key) if isinstance(raw.get(key), dict) else {}
        if any(k != unter and (_gefuellt(v) or v is False) for k, v in werte.items()):
            eigene.add(key)
        if _gefuellt(werte.get(unter)):
            eigene.add(liste)
    if _gefuellt(((raw.get("x_mode") or {}) if isinstance(raw.get("x_mode"), dict) else {}).get("zonen")):
        eigene.add("xmode_zonen")
    ml = raw.get("mittellinie") if isinstance(raw.get("mittellinie"), dict) else {}
    if any(k in ml for k in MITTELLINIE_FELDER):
        eigene.add("mittellinie")
    if manifest is not None:
        from .aussehen_ui import LOOK_DEFAULTS, look_values
        if look_values(manifest) != LOOK_DEFAULTS:
            eigene.add("aussehen")
    return eigene


def punkt_symbol(an: bool, groesse: int = 12) -> QIcon:
    """Symbol der Klappliste: grüner Punkt für eigene Werte, sonst leer (gleiche Breite, Texte bleiben bündig)."""
    pixmap = QPixmap(QSize(groesse, groesse) * 2)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.transparent)
    if an:
        maler = QPainter(pixmap)
        maler.setRenderHint(QPainter.Antialiasing)
        maler.setPen(Qt.NoPen)
        maler.setBrush(QColor(PUNKT))
        d = groesse * 0.5
        maler.drawEllipse(QRectF((groesse - d) / 2, (groesse - d) / 2, d, d))
        maler.end()
    return QIcon(pixmap)


def mehr_text(anzahl) -> str:
    return trn(anzahl, "Show {n} more", "Show {n} more")


def uebersicht_html(eigene=(), ohne=(), weitere=0) -> str:
    """Übersicht als HTML: Gruppen, je Kategorie Link, Punkt bei eigenen Werten und ein Satz; ``weitere``: Zahl der ausgeblendeten."""
    teile = []
    for ueberschrift, eintraege in GRUPPEN:
        zeilen = []
        for key, titel, satz in eintraege:
            if key in ohne:
                continue
            punkt = f' <span style="color:{PUNKT};">●</span>' if key in eigene else ""
            zeilen.append(f'<a href="{key}" style="color:{LINK}; text-decoration:none; font-weight:600;">'
                          f'{html.escape(tr(titel))}</a>{punkt}<br>'
                          f'<span style="color:#AEB9C4;">{html.escape(tr(satz))}</span>')
        if zeilen:
            teile.append(f'<p style="margin:12px 0 3px 0; color:#8D9BA9; font-size:11px;">{html.escape(tr(ueberschrift))}'
                         f'</p><p style="margin:0;">' + '<br><span style="font-size:4px;">&nbsp;</span><br>'.join(zeilen)
                         + '</p>')
    if weitere:
        teile.append(f'<p style="margin:14px 0 0 0;"><a href="{MEHR}" style="color:{LINK}; text-decoration:none; font-weight:600;">▸ '
                     f'{html.escape(mehr_text(weitere))}</a></p>')
    teile.append(f'<p style="margin:12px 0 0 0; color:#8D9BA9;"><span style="color:{PUNKT};">●</span> '
                 f'{html.escape(tr("own values in this project"))}</p>')
    return "".join(teile)


class Uebersicht(QLabel):
    """Klickbare Übersicht der Eigenschaften (Leerzustand der rechten Spalte); ``linkActivated`` liefert den
    Schlüssel der Kategorie."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("eigenschaften_uebersicht")
        self.setTextFormat(Qt.RichText)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.setTextInteractionFlags(Qt.LinksAccessibleByMouse | Qt.LinksAccessibleByKeyboard)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(tr("Overview of all settings"))
        self._stand = None

    def zeigen(self, eigene=(), ohne=(), weitere=0):
        stand = (tuple(sorted(eigene)), tuple(sorted(ohne)), weitere)
        if stand != self._stand:                 # nur neu setzen, wenn sich etwas ändert (Fokus bleibt)
            self._stand = stand
            self.setText(uebersicht_html(eigene, ohne, weitere))
