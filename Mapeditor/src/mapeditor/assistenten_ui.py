"""Seite „Assistants“ der rechten Spalte (20.12.2026, Plan ``docs/mapeditor/assistenten_plan.md`` §2/§3).

Je Assistent eine Karte: Einstellungen → *Preview* → Liste mit Häkchen → *Apply* (ein Rückgängig-Schritt) oder
*Discard*; darunter „Last applied … · up to date / outdated“. Die Karten des aktiven Arbeitsbereichs stehen in einem
eigenen Akkordeon (Track: B1–B4, Environment: C1–C4, All: alle). Die Rechnung und das Schreiben erledigt das Hauptfenster
(``MainWindow._assistant_*``), Logik ohne Qt in ``assistenten.py``.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QProgressBar, QPushButton, QVBoxLayout, QWidget)

from .eingaben import QComboBox, QDoubleSpinBox, QSlider
from . import assistenten
from .i18n import tr
from .umgebung_ui import _kreis

HINWEIS_FARBE = "#D6A94A"
FEHLER_FARBE = "#F07878"


class AssistantCard(QFrame):
    """Eine Assistenten-Karte (Einstellen → Vorschau → Übernehmen)."""
    preview_requested = Signal(str)
    apply_requested = Signal(str)
    discard_requested = Signal(str)
    remove_requested = Signal(str)
    selection_changed = Signal(str)

    def __init__(self, aid, parent=None):
        super().__init__(parent)
        self.aid = aid
        self.einzeln = False                 # nur ein Eintrag wählbar (Boxengasse)
        spec = assistenten.KARTEN[aid]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 8)
        text = QLabel(tr(spec["text"]))
        text.setWordWrap(True)
        layout.addWidget(text)
        form = QFormLayout()
        form.setContentsMargins(0, 4, 0, 4)
        self.widgets = {}
        for key, art, label, vorgabe, wahl, tip in spec["felder"]:
            if art == "auswahl":
                w = QComboBox()
                for wert, name in wahl:
                    w.addItem(tr(name), wert)
                w.setCurrentIndex(max(0, w.findData(vorgabe)))
            elif art == "zahl":
                lo, hi, schritt, einheit = wahl
                w = QDoubleSpinBox()
                w.setRange(lo, hi)
                w.setSingleStep(schritt)
                w.setDecimals(0 if schritt >= 1 else 1)
                if einheit:
                    w.setSuffix(" " + einheit)
                w.setValue(float(vorgabe))
            elif art == "regler":
                w = QSlider(Qt.Horizontal)
                w.setRange(*wahl)
                w.setValue(int(vorgabe))
            else:
                w = QCheckBox(tr(label))
                w.setChecked(bool(vorgabe))
            w.setToolTip(tr(tip))
            self.widgets[key] = (art, w)
            if art == "haken":
                form.addRow(w)
            else:
                form.addRow(tr(label), w)
        layout.addLayout(form)
        self.preview_button = QPushButton(tr("Preview"))
        self.preview_button.setToolTip(tr("Calculate the suggestion and show it in the map (layer Assistant preview). "
                                          "Nothing changes until you apply it."))
        self.preview_button.clicked.connect(lambda: self.preview_requested.emit(self.aid))
        layout.addWidget(self.preview_button)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.hide()
        layout.addWidget(self.status)
        self.wait_bar = QProgressBar()                     # Wartezeit auf die Ideallinie (zweiter Erstnutzer-Test, Befund 12)
        self.wait_bar.setRange(0, 100)
        self.wait_bar.setTextVisible(False)
        self.wait_bar.setFixedHeight(6)
        self.wait_bar.hide()
        layout.addWidget(self.wait_bar)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.hide()
        layout.addWidget(self.summary)
        self.liste = QListWidget()
        self.liste.setWordWrap(True)                       # lange Zeilen umbrechen statt waagerecht rollen
        self.liste.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.liste.setMinimumHeight(90)
        self.liste.setMaximumHeight(220)
        self.liste.setToolTip(tr("Untick what should stay as it is."))
        self.liste.itemChanged.connect(self._item_changed)
        self.liste.hide()
        layout.addWidget(self.liste)
        knoepfe = QHBoxLayout()
        self.apply_button = QPushButton(tr("Apply"))
        self.apply_button.setToolTip(tr("Write the ticked changes into the project as one step (Ctrl+Z undoes it)."))
        self.apply_button.clicked.connect(lambda: self.apply_requested.emit(self.aid))
        self.discard_button = QPushButton(tr("Discard"))
        self.discard_button.setToolTip(tr("Forget the suggestion; the project stays unchanged."))
        self.discard_button.clicked.connect(lambda: self.discard_requested.emit(self.aid))
        knoepfe.addWidget(self.apply_button)
        knoepfe.addWidget(self.discard_button)
        layout.addLayout(knoepfe)
        self.stand = QLabel()
        self.stand.setWordWrap(True)
        self.stand.hide()
        layout.addWidget(self.stand)
        self.remove_button = QPushButton(tr("Remove what this assistant wrote"))
        self.remove_button.setToolTip(tr("Deletes the entries this assistant wrote and you did not change (Ctrl+Z "
                                         "undoes it)."))
        self.remove_button.clicked.connect(lambda: self.remove_requested.emit(self.aid))
        self.remove_button.hide()
        layout.addWidget(self.remove_button)
        self._ergebnis_zeigen(False)

    # ------------------------------------------------------------------ Einstellungen
    def einstellungen(self) -> dict:
        werte = {}
        for key, (art, w) in self.widgets.items():
            if art == "auswahl":
                werte[key] = w.currentData()
            elif art == "zahl":
                werte[key] = float(w.value())
            elif art == "regler":
                werte[key] = int(w.value())
            else:
                werte[key] = bool(w.isChecked())
        return werte

    def setze_einstellungen(self, werte):
        for key, wert in (werte or {}).items():
            if key not in self.widgets or wert is None:
                continue
            art, w = self.widgets[key]
            try:
                if art == "auswahl":
                    i = w.findData(wert)
                    if i >= 0:
                        w.setCurrentIndex(i)
                elif art == "zahl":
                    w.setValue(float(wert))
                elif art == "regler":
                    w.setValue(int(wert))
                else:
                    w.setChecked(bool(wert))
            except (TypeError, ValueError):
                continue

    # ------------------------------------------------------------------ Zustände
    def _ergebnis_zeigen(self, an):
        for w in (self.summary, self.liste, self.apply_button, self.discard_button):
            w.setVisible(an)

    def _status(self, text, farbe=None):
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {farbe};" if farbe else "")
        self.status.setVisible(bool(text))
        self.wait_bar.hide()

    def zeige_rechnen(self, text, anteil=None):
        """Läuft oder wartet; ``anteil`` (0 bis 1) zeigt zusätzlich den Balken."""
        self.preview_button.setEnabled(False)
        self._status(text)
        self.wait_bar.setVisible(anteil is not None)
        if anteil is not None:
            self.wait_bar.setValue(int(round(100 * anteil)))

    def zeige_fehler(self, text):
        self.preview_button.setEnabled(True)
        self._ergebnis_zeigen(False)
        self._status(text, FEHLER_FARBE)

    def leeren(self):
        self.preview_button.setEnabled(True)
        self._ergebnis_zeigen(False)
        self.liste.clear()
        self._status("")

    def zeige_ergebnis(self, ergebnis, warnungen=()):
        self.preview_button.setEnabled(True)
        self.einzeln = bool((ergebnis.get("kennwerte") or {}).get("einzeln"))
        self.liste.blockSignals(True)
        self.liste.clear()
        farben = self._farben(ergebnis)
        for e in ergebnis.get("eintraege") or []:
            item = QListWidgetItem(assistenten.eintrag_text(self.aid, e))
            if e["key"] in farben:                                 # dieselbe Farbe wie auf der Karte
                item.setIcon(_kreis(farben[e["key"]]))
            item.setData(Qt.UserRole, e["key"])
            waehlbar = bool(e.get("daten"))
            item.setFlags((item.flags() | Qt.ItemIsUserCheckable) if waehlbar else
                          (item.flags() & ~Qt.ItemIsUserCheckable & ~Qt.ItemIsEnabled))
            if waehlbar:
                item.setCheckState(Qt.Checked if e.get("aktiv") else Qt.Unchecked)
            self.liste.addItem(item)
        self.liste.blockSignals(False)
        self.summary.setText(assistenten.zusammenfassung(self.aid, ergebnis))
        leer = not (ergebnis.get("eintraege") or [])
        self._ergebnis_zeigen(not leer)
        self.summary.setVisible(True)
        self._status("  ".join(warnungen), HINWEIS_FARBE if warnungen else None)
        self._knopf()

    @staticmethod
    def _farben(ergebnis) -> dict:
        """Farbe je Eintrag auf der Karte (Schlüssel → Farbe), nur wenn der Vorschlag mehrere Farben benutzt."""
        vorschau = ergebnis.get("vorschau") or {}
        farben = {}
        for art in ("baender", "polygone", "linien", "marken"):
            for teil in vorschau.get(art) or []:
                if teil.get("key") is not None and teil.get("farbe"):
                    farben.setdefault(teil["key"], teil["farbe"])
        return farben if len(set(farben.values())) > 1 else {}

    def zeige_veraltet(self):
        if not self.liste.isHidden():
            self.apply_button.setEnabled(False)
            self._status(tr("Preview outdated – the track changed. Preview again."), HINWEIS_FARBE)

    def gewaehlt(self) -> list:
        return [self.liste.item(i).data(Qt.UserRole) for i in range(self.liste.count())
                if self.liste.item(i).flags() & Qt.ItemIsUserCheckable and self.liste.item(i).checkState() == Qt.Checked]

    def abgewaehlt(self) -> set:
        return {self.liste.item(i).data(Qt.UserRole) for i in range(self.liste.count())} - set(self.gewaehlt())

    def _item_changed(self, item):
        if self.einzeln and item.checkState() == Qt.Checked:
            self.liste.blockSignals(True)
            for i in range(self.liste.count()):
                anderes = self.liste.item(i)
                if anderes is not item and anderes.flags() & Qt.ItemIsUserCheckable:
                    anderes.setCheckState(Qt.Unchecked)
            self.liste.blockSignals(False)
        self._knopf()
        self.selection_changed.emit(self.aid)

    def _knopf(self):
        n = len(self.gewaehlt())
        self.apply_button.setEnabled(n > 0)
        self.apply_button.setText(tr("Apply ({n})", n=n) if n else tr("Apply"))

    def setze_stand(self, text, veraltet=False, eigene=0):
        self.stand.setText(text)
        self.stand.setStyleSheet(f"color: {HINWEIS_FARBE};" if veraltet else "color: #8FA3B5;")
        self.stand.setVisible(bool(text))
        self.remove_button.setVisible(eigene > 0)


class AssistantsPanel(QWidget):
    """Akkordeon der Assistenten des aktiven Arbeitsbereichs: je Assistent eine Kopfzeile, eine Karte offen.

    Eigene Kopfzeilen statt ``QToolBox``: dessen innere Rollbereiche liefen mit acht Karten in der rollenden rechten
    Spalte in einen Layout-Stapelüberlauf (20.12.2026)."""
    preview_requested = Signal(str)
    apply_requested = Signal(str)
    discard_requested = Signal(str)
    remove_requested = Signal(str)
    selection_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.intro = QLabel(tr("Assistants suggest, you decide: Preview shows the changes in the map, Apply writes them "
                               "as one step. Running an assistant again replaces only what it wrote and you did not "
                               "change."))
        self.intro.setWordWrap(True)
        layout.addWidget(self.intro)
        self.cards, self.koepfe = {}, {}
        for aid in assistenten.ALLE:
            kopf = QPushButton()
            kopf.setFlat(True)
            kopf.setCursor(Qt.PointingHandCursor)
            kopf.setStyleSheet("QPushButton { text-align: left; padding: 5px 2px; font-weight: bold; }")
            kopf.setToolTip(tr(assistenten.KARTEN[aid]["text"]))
            kopf.clicked.connect(lambda _c=False, aid=aid: self.oeffnen(aid, umschalten=True))
            card = AssistantCard(aid)
            for name in ("preview_requested", "apply_requested", "discard_requested", "remove_requested",
                         "selection_changed"):
                getattr(card, name).connect(getattr(self, name).emit)
            layout.addWidget(kopf)
            layout.addWidget(card)
            self.cards[aid], self.koepfe[aid] = card, kopf
        self._bereich = None
        self._offen = None
        self.bereich("strecke")

    def bereich(self, name):
        """Karten des Arbeitsbereichs zeigen (``strecke``, ``umgebung``, sonst alle)."""
        ids = assistenten.STRECKE if name == "strecke" else assistenten.KULISSE if name == "umgebung" else assistenten.ALLE
        if ids == self._bereich:
            return
        self._bereich = ids
        for aid in assistenten.ALLE:
            self.koepfe[aid].setVisible(aid in ids)
        self.oeffnen(self._offen if self._offen in ids else ids[0])

    def oeffnen(self, aid, umschalten=False):
        """Karte ``aid`` aufklappen (die anderen zu); ``umschalten``: eine offene Karte schließt sich wieder."""
        if umschalten and aid == self._offen and not self.cards[aid].isHidden():
            aid = None
        self._offen = aid if aid is not None else self._offen
        for a in assistenten.ALLE:
            offen = a == aid and a in (self._bereich or ())
            self.cards[a].setVisible(offen)
            # Zeichen statt Standardsymbol: Das ist schwarz und auf dem dunklen Grund nicht zu sehen (zweiter Erstnutzer-Test, Befund 28)
            self.koepfe[a].setText(("▾  " if offen else "▸  ") + tr(assistenten.KARTEN[a]["titel"]))

    def karte(self, aid) -> AssistantCard:
        return self.cards[aid]

    def sichtbare(self) -> tuple:
        return self._bereich or ()
