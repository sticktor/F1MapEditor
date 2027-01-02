"""Bausteine der Bedienoberfläche: Zahlenformat, Symbole, Auswahl-Editoren, Startbildschirm, Hilfe."""

from __future__ import annotations

import math

import html as html_lib
import re

from PySide6.QtCore import QLocale, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontDatabase, QIcon, QKeySequence, QPainter, QPixmap, QShortcut, QTextCursor
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QSizePolicy, QSplitter, QStyle, QStyledItemDelegate, QStyleOptionButton, QTextBrowser, QToolButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .eingaben import QComboBox
from .i18n import N_, html, qlocale, sprache, tr, trn

GERMAN = QLocale(QLocale.German, QLocale.Germany)


# ------------------------------------------------------------------ Zahlen
def zahl(value, decimals=1, unit=""):
    """Anzeigezahl im Format der Oberflächensprache: deutsch ``4.903,1 m`` (Tausenderpunkt, Dezimalkomma),
    englisch ``4,903.1 m`` (Tausenderkomma, Dezimalpunkt)."""
    try:
        text = qlocale().toString(float(value), "f", decimals)
    except (TypeError, ValueError):
        return str(value)
    return f"{text} {unit}".strip()


def edit_text(value):
    """Wert für ein Eingabefeld: Dezimalzahl der Oberflächensprache ohne Tausendertrennung, höchstens
    3 Nachkommastellen, ja/nein (englisch yes/no)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return tr("yes") if value else tr("no")
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return str(value)
        text = f"{value:.3f}".rstrip("0").rstrip(".")
        if text in ("-0",):
            return "0"
        return text.replace(".", ",") if sprache() == "de" else text
    return None


BOOL_WORDS = {"ja": True, "nein": False, "true": True, "false": False, "an": True, "aus": False,
              "yes": True, "no": False, "on": True, "off": False}

#: Feste Auswahlwerte für Eigenschaften (Editor als Klappliste statt Freitext)
CHOICES = {
    "typ": ["gerade", "bogen", "klothoide"],     # Werte der Definition; angezeigt wird tr(wert)
    "richtung": ["links", "rechts"],
    "seite": ["links", "rechts"],
    "pole_seite": ["links", "rechts"],
    "schliessen": ["verteilen", "fehler"],
    # Klothoiden-Übergang eines Segments (UX P5, 2.12.2026): statt Mischfeld „ja/nein/Länge“ Auswahl + Länge
    "uebergang.art": ["auto", "an", "aus"],
    # Randsteinfarbe (I8-13): Streifen des Randsteins; eigene Farbe als #rrggbb in der Definition
    "farbe": ["rot", "blau", "gruen", "gelb", "orange", "schwarz"],
    # Boxengasse: nur die Tempolimits der Spielstrecken (TrackPitData, docs/hooks_untersuchung.md)
    "tempolimit_kmh": [60.0, 80.0],
    # Einstellungen je Kurve (kurven.einzeln, 30.11.2026)
    "randstein": ["auto", "aus", "beide", "innen", "aussen"],     # „aus“ vor „aussen“: Eintippen trifft genau
    "kiesbett": ["auto", "an", "aus"],
    "bremsmarker": ["auto", "an", "aus"],
    "poller_seite": ["innen", "aussen"],
    "gebaeude_modell": ["traeger", "generiert"],
    "mindestzeit_fahrzeug": ["f1_25_ki_portimao", "f1_2025_openf1"],      # strecke/fahrzeuge/
}


#: Anzeigetexte der Auswahlwerte (Übersetzung; gespeichert wird immer der deutsche Wert der Definition)
CHOICE_WORDS = [N_("gerade"), N_("bogen"), N_("klothoide"), N_("links"), N_("rechts"), N_("verteilen"), N_("fehler"),
                N_("orange"),
                N_("auto"), N_("beide"), N_("innen"), N_("aussen"), N_("an"), N_("aus")]


#: Auswahlwerte, deren gespeicherter Wert kein lesbares Wort ist oder auf Englisch deutsch blieb („rot“, „traeger“;
#: Erstnutzer-Test, Befund 17): Wert → Anzeigetext
CHOICE_LABELS = {"rot": N_("red"), "blau": N_("blue"), "gruen": N_("green"), "gelb": N_("yellow"),
                 "schwarz": N_("black"), "traeger": N_("from the base package"), "generiert": N_("plain concrete"),
                 "f1_25_ki_portimao": N_("F1 25 AI car"), "f1_2025_openf1": N_("real F1 car of 2025")}


def choice_text(value):
    """Auswahlwert der Definition in der Oberflächensprache (``links`` → ``left``, Zahlen als Text)."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return edit_text(float(value))
    if isinstance(value, str) and value in CHOICE_LABELS:
        return tr(CHOICE_LABELS[value])
    return tr(value) if isinstance(value, str) and value in CHOICE_WORDS else value


def choice_value(key, text):
    """Eingetippten oder gewählten Anzeigetext zurück in den Wert der Definition (``left`` → ``links``)."""
    for value in CHOICES.get(key, []):
        if text.strip().lower() in (value, choice_text(value).lower()):
            return value
    if any(isinstance(v, float) for v in CHOICES.get(key, [])):
        raise ValueError(tr("Please choose one of {werte}.", werte=", ".join(choice_text(v) for v in CHOICES[key])))
    return text


def help_html():
    """Bedienungshilfe (F1) in der Oberflächensprache: ``i18n/hilfe_<sprache>.html``."""
    return html("hilfe")


#: Projektseite des Swofty Launchers (UX B19: Weg zum Download, wenn swofty.exe fehlt)
SWOFTY_URL = "https://f1.swofty.net/"

#: Akzentfarbe der Hauptaktion im ganzen Programm: grün wie „Build“ im Hauptfenster (UX B3, 2.12.2026; Baudialog und
#: Grundpaket-Dialog waren blau)
PRIMARY_COLOUR, PRIMARY_HOVER = "#0A7D4B", "#0E9A5D"
PRIMARY_BUTTON_STYLE = ('QPushButton[primary="true"] {background: %s; color: white; font-weight: 600; padding: 5px 16px; '
                        'border-radius: 4px;} QPushButton[primary="true"]:hover {background: %s;} '
                        'QPushButton[primary="true"]:disabled {background: #55657a; color: #cfd6de;}'
                        % (PRIMARY_COLOUR, PRIMARY_HOVER))


#: Stufen der Prüfmeldungen: deutscher Datenwert (Werkzeugkasten, Prüfliste) → englischer Anzeigetext. Nicht über die
#: Rückübersetzung deutscher Werte: „Alle“ steht in der Tabelle zweimal („All“ und „Every“ der Umgebungsreihen), der
#: Filter hieß dadurch „Every“ bzw. „간격“ (UX T8, 2.12.2026).
LEVEL_NAMES = {"Alle": N_("All"), "Fehler": N_("Error"), "Warnung": N_("Warning"), "Hinweis": N_("Hint"),
               "Nicht geprüft": N_("Not checked")}


def level_text(level):
    """Angezeigter Name einer Meldungsstufe (``Fehler`` → „Error“) in der Oberflächensprache."""
    return tr(LEVEL_NAMES.get(level, level))


def fit_height(window):
    """Fenster so hoch machen, dass umbrechende Beschriftungen ganz Platz haben (UX L13, 2.12.2026): Qt rechnet die
    Mindesthöhe eines Fensters ohne Zeilenumbruch, nach ``resize`` blieben Texte und Knöpfe gequetscht. Wird nur
    größer, nie kleiner; gibt die nötige Höhe zurück."""
    layout = window.layout()
    if layout is None:
        return window.height()
    layout.activate()
    need = max(layout.totalMinimumSize().height(),
               layout.totalHeightForWidth(window.width()) if layout.hasHeightForWidth() else 0)
    if need > window.height():
        window.resize(window.width(), need)
    return need


# ------------------------------------------------------------------ Symbole
_ICON_FONT = None


def _icon_font():
    global _ICON_FONT
    if _ICON_FONT is None:
        families = set(QFontDatabase.families())
        _ICON_FONT = next((f for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if f in families), "")
    return _ICON_FONT


#: Glyphen aus Segoe MDL2 Assets / Segoe Fluent Icons (Windows 10/11)
GLYPHS = {
    "auswahl": "", "punkte": "", "undo": "", "redo": "", "einpassen": "",
    "zoom_in": "", "zoom_out": "", "runde": "", "pruefen": "", "bauen": "",
    "spieltest": "", "abbrechen": "", "neu": "", "oeffnen": "", "vorlage": "",
    "vorschlag": "", "hilfe": "", "speichern": "",
    "umgebung": "", "streuen": "", "bild": "", "kamera": "", "hoehe": "", "assist": "\uE82F",
}


def has_icons():
    return bool(_icon_font())


def icon(name, color="#F1F5F9", size=20):
    """Symbol aus der Windows-Symbolschrift; ohne Schrift ein leeres Symbol (Text bleibt sichtbar)."""
    family = _icon_font()
    if not family or name not in GLYPHS:
        return QIcon()
    result = QIcon()
    for mode, tone in ((QIcon.Normal, color), (QIcon.Disabled, "#6B7C8C")):
        pixmap = QPixmap(QSize(size, size) * 2)
        pixmap.setDevicePixelRatio(2)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.TextAntialiasing)
        font = QFont(family)
        font.setPixelSize(int(size * 0.8))
        painter.setFont(font)
        painter.setPen(QColor(tone))
        painter.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, GLYPHS[name])
        painter.end()
        result.addPixmap(pixmap, mode)
    return result


# ------------------------------------------------------------------ Eigenschaften: Klapplisten
class Section(QWidget):
    """Einklappbarer Bereich: Kopfzeile mit Titel und Kurzinfo, darunter ``body``. Zustand merkt sich der Aufrufer."""

    toggled = Signal(bool)

    def __init__(self, title, expanded=True, parent=None):
        super().__init__(parent)
        self.title = title
        self.head = QToolButton()
        self.head.setObjectName("heading")
        self.head.setToolTip(tr('Show or hide this section.'))
        self.head.setCheckable(True)
        self.head.setAutoRaise(True)
        self.head.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.head.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.body = QWidget()
        self.layout_body = QVBoxLayout(self.body)
        self.layout_body.setContentsMargins(0, 0, 0, 0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.head)
        layout.addWidget(self.body, 1)
        self.summary = ""
        self.head.setChecked(expanded)
        self.head.toggled.connect(self._toggled)
        self._show(expanded)

    def _show(self, on):
        self.body.setVisible(on)
        self.head.setArrowType(Qt.DownArrow if on else Qt.RightArrow)
        self._label()

    def _label(self):
        self.head.setText(f"{self.title}  ·  {self.summary}" if self.summary else self.title)

    def _toggled(self, on):
        self._show(on)
        self.toggled.emit(on)

    def expanded(self):
        return self.head.isChecked()

    def set_expanded(self, on):
        self.head.setChecked(on)

    def set_summary(self, text):
        self.summary = text
        self._label()


class ChoiceDelegate(QStyledItemDelegate):
    """Klappliste für ja/nein und feste Werte; alle anderen Felder bleiben Textfelder."""

    def __init__(self, table):
        super().__init__(table)
        self.table = table

    def options(self, row):
        if not 0 <= row < len(self.table.entries):
            return None
        key, actual, fallback, _ = self.table.entries[row]
        template = actual if actual is not None else fallback
        if key in CHOICES:
            return [choice_text(v) for v in CHOICES[key]], False
        if isinstance(template, bool) or key.endswith(".aktiv") or key in ("aktiv", "umkehren", "partial"):
            return [tr("yes"), tr("no")], False
        if key == "uebergang":
            return [tr("yes"), tr("no")], True          # oder Länge in m eintippen
        return None

    def createEditor(self, parent, option, index):
        choice = self.options(index.row()) if index.column() == 1 else None
        if choice is None:
            return super().createEditor(parent, option, index)
        values, editable = choice
        box = QComboBox(parent)
        box.setEditable(editable)
        box.addItems(values)
        box.activated.connect(lambda *_: self.commitData.emit(box))
        return box

    def setEditorData(self, editor, index):
        if isinstance(editor, QComboBox):
            text = index.data() or ""
            i = editor.findText(text)
            if i >= 0:
                editor.setCurrentIndex(i)
            elif editor.isEditable():
                editor.setEditText(text)
            else:
                editor.setCurrentIndex(-1)
            return
        super().setEditorData(editor, index)

    def setModelData(self, editor, model, index):
        if isinstance(editor, QComboBox):
            if editor.currentText() != (index.data() or ""):
                model.setData(index, editor.currentText())
            return
        super().setModelData(editor, model, index)


# ------------------------------------------------------------------ Startbildschirm
class WelcomePanel(QFrame):
    """Einstieg bei leerem Projekt: Zeichnen, Vorlage, Vorschlag, Bild, Öffnen, Beispiel."""

    chosen = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("welcome")
        self.setFrameShape(QFrame.StyledPanel)
        self.setAutoFillBackground(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(10)
        title = QLabel(tr("New track"))
        title.setStyleSheet("font-size: 20px; font-weight: 700;")
        layout.addWidget(title)
        intro = QLabel(tr("How would you like to start?"))
        layout.addWidget(intro)
        grid = QGridLayout()
        grid.setSpacing(8)
        self.buttons = {}
        for row, (key, glyph, text, info) in enumerate((
                ("zeichnen", "punkte", tr("Draw track"), tr("Click points into the map, then “Close lap”")),
                ("vorlage", "vorlage", tr("From template …"), tr("Real track (TUM CSV), GPX track, game track or Assetto Corsa track")),
                ("vorschlag", "vorschlag", tr("Generate suggestion …"), tr(("Random, valid track with length and "
                                                                           "number of corners"))),
                ("bild", "bild", tr("Trace from image …"),
                 tr("Map screenshot as reference, trace the track with clicks")),
                ("oeffnen", "oeffnen", tr("Open project …"), tr("Load an existing project folder")),
                ("beispiel", "auswahl", tr("View example"), tr("Test track from the toolkit (drivable in game)")))):
            button = QPushButton(icon(glyph), "  " + text)
            button.setToolTip(info)
            button.setMinimumWidth(210)
            button.setStyleSheet("text-align: left; padding-left: 10px;")
            button.clicked.connect(lambda checked=False, key=key: self.chosen.emit(key))
            label = QLabel(info)
            label.setWordWrap(True)
            grid.addWidget(button, row, 0)
            grid.addWidget(label, row, 1)
            self.buttons[key] = button
        layout.addLayout(grid)
        self.recent_title = QLabel(tr("Recently opened"))
        self.recent_title.setObjectName("heading")
        layout.addWidget(self.recent_title)
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(4)
        layout.addLayout(self.recent_box)
        self.recent_buttons = []
        self.set_recent([])
        foot = QLabel(tr("Tip: F1 shows the instructions at any time."))
        foot.setEnabled(False)
        layout.addWidget(foot)
        self.setMaximumWidth(640)

    def set_recent(self, paths):
        """Bis zu drei zuletzt geöffnete Projekte als Knöpfe (Signal ``chosen("zuletzt:<Pfad>")``)."""
        from pathlib import Path
        for button in self.recent_buttons:
            button.deleteLater()
        self.recent_buttons = []
        for path in paths[:3]:
            p = Path(path)
            name = p.parent.name if p.name in ("projekt.json", "definition.json") else p.stem if p.suffix else p.name
            button = QPushButton(icon("oeffnen"), f"  {name}")
            button.setToolTip(str(path))
            button.setStyleSheet("text-align: left; padding-left: 10px;")
            button.clicked.connect(lambda checked=False, path=path: self.chosen.emit("zuletzt:" + str(path)))
            self.recent_box.addWidget(button)
            self.recent_buttons.append(button)
        self.recent_title.setVisible(bool(self.recent_buttons))


#: Länge der Formel-1-Strecken in Metern: Monaco 3.337 bis Spa 7.007 (für die Einordnung beim Zeichnen)
F1_LAENGE_M = (3300.0, 7050.0)


class ElidedLabel(QLabel):
    """Einzeiler, der kürzt, statt das Layout zu verbreitern oder am Rand abzureißen (voller Text als Tooltip)."""

    def __init__(self, parent=None, mode=Qt.ElideMiddle, blass=True):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.full, self.mode, self.blass = "", mode, blass

    def set_full(self, text):
        self.full = text
        self.setToolTip(text)
        self.update()

    def setText(self, text):
        self.set_full(text)

    def text(self):
        return self.full

    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.full) + 4, super().sizeHint().height())

    def minimumSizeHint(self):
        return super().minimumSizeHint().boundedTo(self.fontMetrics().boundingRect("x").size() * 4)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(self.palette().placeholderText().color() if self.blass else self.palette().windowText().color())
        painter.drawText(self.rect(), Qt.AlignVCenter | Qt.AlignLeft, self.fontMetrics().elidedText(self.full, self.mode, self.width()))


class NextStepsBar(QFrame):
    """Zeile unter der Karte nach „Close lap“ (Erstnutzer-Test, Befund 14: Die Assistenten blieben unentdeckt). Nennt die Länge und
    die nächsten Schritte zum fertigen Paket; erledigte bekommen ein Häkchen. Eigene Zeile statt Fenster über der Karte, damit sie
    nichts von der Strecke verdeckt. Meldet nur, was gewählt wurde."""

    chosen = Signal(str)
    closed = Signal()
    #: (Schlüssel, Beschriftung, Erklärung) in der Reihenfolge des Wegs
    SCHRITTE = (("auslauf", N_("Run-off and kerbs"), N_("Assistant: suggests gravel, asphalt, barriers and then kerbs from the speed in each corner. You see "
                                                        "it on the map first and decide.")),
                ("box", N_("Pit lane and DRS"), N_("Assistant: suggests places for the pit lane and then DRS zones on the straights where overtaking "
                                                   "is possible. You see them on the map first and decide.")),
                ("kulisse", N_("Dress the track"), N_("Assistant: suggests grandstands, buildings, trees and signs along the whole lap.")),
                ("3d", N_("Look at it in 3D"), N_("Shows the track in 3D; Camera → Onboard and Play drive a lap.")),
                ("bauen", N_("Build for the game"), N_("Checks the track and packs it as an add-on for F1 25.")))

    #: Schritte aus zwei Assistenten: Beschriftung, wenn der erste schon gelaufen ist
    HALB = {"auslauf": N_("Now the kerbs"), "box": N_("Now the DRS zones")}
    #: Beschriftung in schmalen Karten (neben der 3D-Ansicht), sonst nähme die Zeile vier Reihen ein
    KURZ = {"auslauf": N_("Run-off"), "box": N_("Pit/DRS"), "kulisse": N_("Dress"), "3d": N_("3D"), "bauen": N_("Build")}
    HALB_KURZ = {"auslauf": N_("Kerbs"), "box": N_("DRS")}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("nextsteps")
        self.setStyleSheet("QFrame#nextsteps { background: #16202A; border-top: 1px solid #52677A; }")
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(12, 6, 6, 6)
        self.grid.setSpacing(6)
        self.title = QLabel()
        self.title.setTextFormat(Qt.RichText)
        self.title.setWordWrap(True)
        self.title.linkActivated.connect(self.chosen.emit)
        self.buttons = {}
        self._texte = {key: (tr(text), tr(self.KURZ[key])) for key, text, _tip in self.SCHRITTE}       # (ausführlich, kurz)
        for key, text, tip in self.SCHRITTE:
            button = QPushButton(tr(text))
            button.setToolTip(tr(tip))
            button.clicked.connect(lambda _c=False, key=key: self.chosen.emit(key))
            self.buttons[key] = button
        self.close_button = QToolButton()
        self.close_button.setText("✕")
        self.close_button.setToolTip(tr("Hide the next steps · back under View → Automation"))
        self.close_button.clicked.connect(self.closed.emit)
        self._form = None
        self._anordnen()
        self.hide()

    def update_state(self, laenge, done):
        """``laenge`` in Metern (None: unbekannt), ``done``: {Schritt: erledigt}; „halb“ bei Schritten aus zwei Assistenten (``HALB``): der
        erste ist gelaufen, der zweite fehlt."""
        text = f"<b>{tr('Next steps')}</b>"
        if laenge:
            text += " · " + tr("your lap is {laenge} long", laenge=zahl(laenge, 0, "m"))
            if not F1_LAENGE_M[0] <= laenge <= F1_LAENGE_M[1]:
                text += " (%s, <a href=\"skalieren\" style=\"color:#8FB8E0\">%s</a>)" % (
                    tr("Formula 1: 3.3 to 7.0 km"), tr("change the length"))
        self.title.setText(text)
        for key, name, tip in self.SCHRITTE:
            stand = done.get(key)
            haken = "✓ " if stand is True else ""
            self._texte[key] = ((tr(self.HALB[key]), tr(self.HALB_KURZ[key])) if stand == "halb" else
                                (haken + tr(name), haken + tr(self.KURZ[key])))
            self.buttons[key].setStyleSheet("color: #5BD08A;" if stand is True else "")
            self.buttons[key].setToolTip(f"{tr(name)}\n{tr(tip)}")
        self._form = None                                       # neue Texte, neue Breiten
        self._anordnen()

    def _breite(self, spalten, kurz=False):
        """Breite der Knöpfe in ``spalten`` Spalten (jede so breit wie ihr breitester Knopf), mit ausführlichen oder kurzen Texten."""
        breiten = [self._knopfbreite(knopf, self._texte[key][kurz]) for key, knopf in self.buttons.items()]
        return sum(max(breiten[n::spalten]) + 6 for n in range(spalten)) + 24

    @staticmethod
    def _knopfbreite(knopf, text):
        """Breite, die ``knopf`` mit ``text`` hätte, ohne ihn zu ändern (Stil und Schrift geben Mindestbreiten vor)."""
        option = QStyleOptionButton()
        knopf.initStyleOption(option)
        option.text = text
        inhalt = knopf.fontMetrics().size(Qt.TextShowMnemonic, text)
        return knopf.style().sizeFromContents(QStyle.ContentsType.CT_PushButton, option, inhalt, knopf).width()

    def _anordnen(self):
        """Alles in einer Zeile, wenn es passt, sonst der Text darüber und die Knöpfe in möglichst wenigen Reihen. Passen nicht einmal drei
        nebeneinander, bekommen sie ihre kurzen Namen."""
        knoepfe = [self.buttons[k] for k, *_ in self.SCHRITTE]
        alle, breite = len(knoepfe), self.width()
        spalten, kurz = next(((n, k) for n, k in ((alle, False), (3, False), (alle, True), (3, True)) if self._breite(n, k) <= breite),
                             (2, True))
        einzeilig = self._breite(alle) + 290 <= breite
        form = (einzeilig, spalten, kurz)
        if form == self._form:
            return
        self._form = form
        for key, knopf in self.buttons.items():
            knopf.setText(self._texte[key][kurz])
        for n in range(self.grid.columnCount()):
            self.grid.setColumnStretch(n, 0)
        if einzeilig:
            self.grid.addWidget(self.title, 0, 0)
            for n, knopf in enumerate(knoepfe):
                self.grid.addWidget(knopf, 0, 1 + n)
            self.grid.addWidget(self.close_button, 0, 1 + alle)
            self.grid.setColumnStretch(0, 1)
        else:
            self.grid.addWidget(self.title, 0, 0, 1, spalten)
            self.grid.addWidget(self.close_button, 0, spalten, Qt.AlignTop)
            for n, knopf in enumerate(knoepfe):
                self.grid.addWidget(knopf, 1 + n // spalten, n % spalten)
                self.grid.setColumnStretch(n % spalten, 1)

    def minimumSizeHint(self):
        """Breite der schmalsten Anordnung: Sonst hielte die gerade gewählte die Karte auf ihrer Breite fest."""
        return QSize(self._breite(2, True) + self.close_button.sizeHint().width(), super().minimumSizeHint().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._anordnen()


# ------------------------------------------------------------------ Hilfe
#: Platzhalter der Tastentabelle in ``hilfe_<sprache>.html`` (Abschnitt ``keys``), gefüllt aus den echten Menükürzeln
TASTEN_MARKE = "<!--TASTEN-->"

_KAPITEL = re.compile(r'<h2><a name="(kap_[^"]+)"></a>(.*?)</h2>', re.S)
_ABSCHNITT = re.compile(r'<h([23])><a name="([^"]+)"></a>(.*?)</h\1>', re.S)


def _klartext(roh):
    return html_lib.unescape(re.sub(r"<[^>]+>", " ", roh))


def help_sections(text=None):
    """Gliederung der Hilfe (UX H1/H4, Paket 8): ``[{id, titel, kapitel, text}]`` in Reihenfolge; ``kapitel`` ist die
    Kennung des Kapitels (``kap_…``) bzw. bei Kapiteln selbst None. ``text`` ist der Klartext bis zur nächsten
    Überschrift (für die Suche)."""
    text = help_html() if text is None else text
    treffer = list(_ABSCHNITT.finditer(text))
    aus, kapitel = [], None
    for n, m in enumerate(treffer):
        ende = treffer[n + 1].start() if n + 1 < len(treffer) else len(text)
        ist_kapitel = m.group(1) == "2"
        if ist_kapitel:
            kapitel = m.group(2)
        aus.append({"id": m.group(2), "titel": _klartext(m.group(3)).strip(), "kapitel": None if ist_kapitel else kapitel,
                    "text": _klartext(text[m.end():ende])})
    return aus


def menu_shortcuts(fenster):
    """Alle Kürzel der Menüleiste: ``[(Taste, Menüpfad)]`` (UX H2: Tabelle aus den echten Kürzeln, veraltet nicht).
    Auch Werkzeugtasten, die nur im Menütext nach einem Tabulator stehen („Points\tP“)."""
    aus = []

    def sauber(t):
        return t.replace("&&", "\0").replace("&", "").replace("\0", "&")

    def gehen(menu, pfad):
        for a in menu.actions():
            if a.isSeparator():
                continue
            name, _, taste = a.text().partition("\t")
            if a.menu() is not None:
                gehen(a.menu(), pfad + [sauber(name)])
                continue
            tasten = [k.toString(QKeySequence.NativeText) for k in a.shortcuts() if not k.isEmpty()]
            if not tasten and taste:
                tasten = [taste]
            if tasten:
                aus.append((" / ".join(tasten), " → ".join(pfad + [sauber(name)])))
    for a in fenster.menuBar().actions():
        if a.menu() is not None:
            gehen(a.menu(), [sauber(a.text())])
    return aus


def shortcuts_html(eintraege):
    if not eintraege:
        return ""
    ersatz = {"de": (("Ctrl+", "Strg+"), ("Shift+", "Umschalt+"))}.get(sprache(), ()) + (("Return", "Enter"),)
    zeilen = []
    for taste, pfad in eintraege:
        for a, b in ersatz:
            taste = taste.replace(a, b)
        zeilen.append(f"<tr><td><b>{html_lib.escape(taste)}</b></td><td>{html_lib.escape(pfad)}</td></tr>")
    return '<table cellspacing="4">\n' + "\n".join(zeilen) + "\n</table>"


class HelpDialog(QDialog):
    """Bedienungshilfe (F1) mit Inhaltsverzeichnis, Suche und Sprungzielen (UX H1/H5, Paket 8, 3.12.2026).

    ``anchor`` ist die Kennung eines Abschnitts (``<a name>`` in der Hilfe), ``window`` das Hauptfenster für die
    Tastentabelle aus den Menükürzeln. Vorher: 30 Abschnitte am Stück ohne Verzeichnis, F1 öffnete immer den Anfang."""

    def __init__(self, parent=None, anchor=None, window=None):
        super().__init__(parent)
        self.setWindowTitle(tr("How to use"))
        self.resize(980, 680)
        text = help_html()
        if window is not None:
            text = text.replace(TASTEN_MARKE, shortcuts_html(menu_shortcuts(window)))
        self.sections = help_sections(text)
        self._html, self._leer = text, False
        layout = QVBoxLayout(self)
        oben = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search the help …"))
        self.search.setClearButtonEnabled(True)
        self.search.setToolTip(tr("Shows only the sections containing the words; Enter jumps to the next hit."))
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self.next_hit)
        oben.addWidget(self.search, 1)
        self.hits = QLabel()
        oben.addWidget(self.hits)
        layout.addLayout(oben)
        split = QSplitter(Qt.Horizontal)
        self.toc = QTreeWidget()
        self.toc.setHeaderHidden(True)
        self.toc.setMinimumWidth(260)
        self.toc.setTextElideMode(Qt.ElideNone)
        self.toc.header().setStretchLastSection(False)
        self.toc.header().setSectionResizeMode(0, self.toc.header().ResizeMode.ResizeToContents)
        self.toc_items = {}
        kapitel_item = None
        for s in self.sections:
            if s["kapitel"] is None:
                kapitel_item = QTreeWidgetItem(self.toc, [s["titel"]])
                font = kapitel_item.font(0)
                font.setBold(True)
                kapitel_item.setFont(0, font)
                item = kapitel_item
            else:
                item = QTreeWidgetItem(kapitel_item if kapitel_item is not None else self.toc, [s["titel"]])
            item.setData(0, Qt.UserRole, s["id"])
            item.setToolTip(0, s["titel"])
            self.toc_items[s["id"]] = item
        self.toc.expandAll()
        self.toc.itemClicked.connect(lambda item, _c: self.jump(item.data(0, Qt.UserRole)))
        split.addWidget(self.toc)
        self.browser = QTextBrowser()
        self.browser.setHtml(text)
        self.browser.setOpenLinks(False)                   # Sprungziele im Text und „Show the whole help“
        self.browser.anchorClicked.connect(self._link)
        split.addWidget(self.browser)
        split.setStretchFactor(1, 1)
        split.setSizes([300, 680])
        layout.addWidget(split, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.Close).setText(tr("Close"))
        layout.addWidget(buttons)
        if anchor:
            self.jump(anchor)

    def ids(self):
        return [s["id"] for s in self.sections]

    def jump(self, anchor):
        """Zum Abschnitt springen und ihn im Verzeichnis markieren; unbekannte Kennungen lassen die Stelle."""
        if anchor not in self.toc_items:
            return False
        self.current = anchor
        self.browser.scrollToAnchor(anchor)
        self.toc.setCurrentItem(self.toc_items[anchor])
        return True

    def _filter(self, text):
        woerter = [w for w in text.lower().split() if w]
        sichtbar = 0
        for s in self.sections:
            item = self.toc_items[s["id"]]
            passt = not woerter or all(w in (s["titel"] + " " + s["text"]).lower() for w in woerter)
            if s["kapitel"] is not None:
                item.setHidden(not passt)
                sichtbar += passt
        for s in self.sections:                         # Kapitel bleiben, solange ein Abschnitt darin passt
            if s["kapitel"] is None:
                item = self.toc_items[s["id"]]
                item.setHidden(bool(woerter) and all(item.child(i).isHidden() for i in range(item.childCount()))
                               and woerter[0] not in s["titel"].lower())
        leer = bool(woerter) and all(item.isHidden() for item in self.toc_items.values())
        self.hits.setText(tr("nothing found") if leer else trn(sichtbar, "{n} section", "{n} sections") if woerter else "")
        self.hits.setStyleSheet("color: #D6A94A;" if leer else "")
        self._nichts_gefunden(text.strip() if leer else None)
        if woerter and not leer:
            self.browser.moveCursor(QTextCursor.MoveOperation.Start)
            self.next_hit()

    def _nichts_gefunden(self, suche):
        """Ohne Treffer sagt es auch der Textbereich; bisher blieb dort der Anfang der Hilfe stehen (zweiter Erstnutzer-Test, Befund 39)."""
        if suche is not None:
            self.browser.setHtml("<h2>%s</h2><p>%s</p><p><a href=\"#alles\" style=\"color:#8FB8E0\">%s</a></p>" % (
                html_lib.escape(tr("Nothing found for “{suche}”", suche=suche)),
                html_lib.escape(tr("Try a shorter or different word. All words have to occur in the same section.")),
                html_lib.escape(tr("Show the whole help"))))
        elif self._leer:
            self.browser.setHtml(self._html)
        self._leer = suche is not None

    def _link(self, url):
        """Verweis im Text: zurück zur ganzen Hilfe, ein Abschnitt oder eine Internetseite."""
        ziel = url.fragment()
        if ziel == "alles":
            self.search.clear()
        elif ziel and not url.scheme():
            if not self.jump(ziel):
                self.browser.scrollToAnchor(ziel)
        elif url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)

    def next_hit(self):
        """Nächste Fundstelle des ersten Suchworts markieren (am Ende wieder von vorn)."""
        wort = (self.search.text().split() or [""])[0]
        if not wort:
            return False
        if self.browser.find(wort):
            return True
        self.browser.moveCursor(QTextCursor.MoveOperation.Start)
        return self.browser.find(wort)


def help_key(dialog, anchor):
    """F1 in einem Dialog öffnet die Hilfe an ``anchor`` (UX H5): das Hauptfenster-Kürzel wirkt in Dialogen nicht."""
    def oeffnen():
        hilfe = HelpDialog(dialog, anchor)
        dialog._help_dialog = hilfe
        hilfe.show()
    kuerzel = QShortcut(QKeySequence(QKeySequence.HelpContents), dialog)
    kuerzel.activated.connect(oeffnen)
    return kuerzel
