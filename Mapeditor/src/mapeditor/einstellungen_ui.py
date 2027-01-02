"""Dialog „Settings“ (UX A8, Paket 8, 3.12.2026): alles, was einmal eingerichtet wird und für alle Projekte gilt.

Vorher lagen Spielordner, Grundpaket und die Update-Suche als einzelne Befehle in *Tools* bzw. *View*, der Pfad zum
Swofty Launcher nur im Baudialog. Der Dialog zeigt den aktuellen Stand jeder Einstellung und ändert ihn über die
bestehenden Befehle des Hauptfensters; eine neue Sprache gilt sofort: Das Hauptfenster baut sich neu auf, der Dialog
öffnet sich in der neuen Sprache wieder (vorher erst nach „Close“, ohne Hinweis; Erstnutzer-Test, Befund 16).
Projekteinstellungen (Werkzeugkasten, Spielweltversatz) bleiben unter *Tools → Advanced*."""
from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QGridLayout, QGroupBox, QHBoxLayout,
                               QLabel, QPushButton, QVBoxLayout)
from PySide6.QtCore import Qt

from .eingaben import QComboBox
from . import spielordner, traeger
from .i18n import SPRACHEN, sprache, tr
from .ux import help_key


def _pfad_label():
    label = QLabel()
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    label.setMinimumWidth(360)
    return label


class SettingsDialog(QDialog):
    """Programmweite Einstellungen. ``fenster`` ist das Hauptfenster (für Spielordner, Grundpaket, Update-Suche)."""

    def __init__(self, fenster):
        super().__init__(fenster)
        help_key(self, "care")                # F1: Hilfe an dieser Stelle (UX H5, Paket 8)
        self.fenster = fenster
        self.setWindowTitle(tr("Settings"))
        layout = QVBoxLayout(self)
        intro = QLabel(tr("These settings apply to all projects and are kept on this computer."))
        intro.setWordWrap(True)
        layout.addWidget(intro)

        allgemein = QGroupBox(tr("General"))
        g = QGridLayout(allgemein)
        g.addWidget(QLabel(tr("Language:")), 0, 0)
        self.language = QComboBox()
        for code, titel in SPRACHEN.items():
            self.language.addItem(titel, code)
        self.language.setCurrentIndex(max(0, self.language.findData(sprache())))
        self.language.setToolTip(tr("Changes all texts of the editor at once; nothing is lost."))
        self.sprache_gewechselt = False
        self.language.activated.connect(self._sprache_wechseln)
        g.addWidget(self.language, 0, 1, 1, 2)
        self.updates = QCheckBox(tr("Check for updates on start (once a day)"))
        self.updates.setChecked(bool(fenster.view_state.get("update_pruefen", True)))
        self.updates.toggled.connect(self._updates_umschalten)
        g.addWidget(self.updates, 1, 0, 1, 2)
        jetzt = QPushButton(tr("Check now …"))
        jetzt.clicked.connect(fenster.check_for_updates)
        g.addWidget(jetzt, 1, 2)
        g.setColumnStretch(1, 1)
        layout.addWidget(allgemein)

        spiel = QGroupBox(tr("Game and launcher"))
        s = QGridLayout(spiel)
        self.game_folder = _pfad_label()
        self.game_button = QPushButton(tr("Change …"))
        self.game_button.clicked.connect(self._spielordner)
        self._zeile(s, 0, tr("F1 25 game folder:"), self.game_folder, self.game_button,
                    tr("Read only. Needed for game tracks, base packages from your own game and the game look of the "
                       "3D view."))
        self.swofty = _pfad_label()
        self.swofty.setOpenExternalLinks(True)
        self.swofty.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.swofty_button = QPushButton(tr("Change …"))
        self.swofty_button.clicked.connect(self._swofty)
        self._zeile(s, 1, tr("Swofty Launcher:"), self.swofty, self.swofty_button,
                    tr("swofty.exe in the bin folder of the launcher. Builds are installed there."))
        self.base = _pfad_label()
        self.base_button = QPushButton(tr("Set up …"))
        self.base_button.clicked.connect(self._grundpaket)
        self._zeile(s, 2, tr("Base package:"), self.base, self.base_button,
                    tr("The game world your tracks are built into. Each project can choose its own in the build "
                       "dialog."))
        s.setColumnStretch(1, 1)
        layout.addWidget(spiel)

        knoepfe = QDialogButtonBox(QDialogButtonBox.Close)
        knoepfe.button(QDialogButtonBox.Close).setText(tr("Close"))
        knoepfe.rejected.connect(self.accept)
        knoepfe.accepted.connect(self.accept)
        layout.addWidget(knoepfe)
        self.aktualisieren()

    @staticmethod
    def _zeile(grid, r, text, label, knopf, tip):
        titel = QLabel(text)
        for w in (titel, label, knopf):
            w.setToolTip(tip)
        grid.addWidget(titel, r, 0, Qt.AlignVCenter)
        grid.addWidget(label, r, 1, Qt.AlignVCenter)
        grid.addWidget(knopf, r, 2, Qt.AlignVCenter)

    def aktualisieren(self):
        from .ansicht import settings
        from .adapter import swofty_programm
        from .ux import SWOFTY_URL
        from .adapter import toolkit_path
        store = settings()
        ordner, selbst = spielordner.gefunden(store)
        # UX A12 (3.12.2026): den Ordner zeigen, den die Werkzeuge benutzen, auch wenn er selbst gefunden wurde
        if ordner:
            self.game_folder.setText(tr("{path} (found automatically)", path=ordner) if selbst else ordner)
        else:
            self.game_folder.setText(tr("not found (choose it to use game tracks)"))
        programm = swofty_programm(store.value("swofty/programm") or None)
        if programm:
            self.swofty.setTextFormat(Qt.PlainText)
            self.swofty.setText(str(programm))
        else:                                   # UX B19: Weg zum Launcher
            self.swofty.setTextFormat(Qt.RichText)
            self.swofty.setText(tr('not found yet – <a href="{url}">get Swofty Launcher</a>', url=SWOFTY_URL))
        grund = str(store.value(traeger.BASE_SETTING, "") or "")
        try:
            werkzeug = toolkit_path(None)
        except ValueError:
            werkzeug = None
        zeilen = []
        if grund:
            zeilen.append(tr("Default for new projects: {name}", name=traeger.base_label(grund)))
        portimao = traeger.portimao_carrier(store, werkzeug)   # UX A12: nur ein echter Portimão-Mod heißt so
        if portimao:
            zeilen.append(tr("Portimão mod: {path}", path=portimao))
        aus_spiel = sorted(traeger.base_label(traeger.game_key(p.name[:-len("_aus_spiel.zip")]))
                           for p in traeger.carrier_folder().glob("*_aus_spiel.zip")) \
            if traeger.carrier_folder().is_dir() else []
        if aus_spiel:
            zeilen.append(tr("Extracted from your game: {tracks}", tracks=", ".join(aus_spiel)))
        self.base.setText("\n".join(zeilen) or tr("not set up yet"))

    def _updates_umschalten(self, an):
        action = self.fenster.feature_actions.get("update_pruefen")
        if action is not None:
            action.setChecked(bool(an))           # speichert wie der Menüschalter
        else:
            self.fenster.apply_feature("update_pruefen", bool(an))

    def _spielordner(self):
        self.fenster.choose_game_folder()
        self.aktualisieren()

    def _swofty(self):
        from .ansicht import settings
        from .adapter import swofty_programm
        wert, _ = QFileDialog.getOpenFileName(self, tr("Choose swofty.exe (the launcher's bin folder)"), "",
                                              "swofty.exe")
        programm = swofty_programm(wert) if wert else None
        if programm is not None:
            settings().setValue("swofty/programm", str(programm))
        self.aktualisieren()

    def _grundpaket(self):
        self.fenster.setup_carrier()
        self.aktualisieren()

    def _sprache_wechseln(self, *_):
        """Auswahl durch den Nutzer: Dialog schließen, ``zeigen`` wechselt die Sprache und öffnet ihn wieder."""
        if self.language.currentData() != sprache():
            self.sprache_gewechselt = True
            self.accept()

    def gewaehlte_sprache(self):
        return self.language.currentData()

    @classmethod
    def zeigen(cls, fenster):
        dialog = cls(fenster)
        fenster.settings_dialog = dialog
        dialog.exec()
        code = dialog.gewaehlte_sprache()
        fenster.settings_dialog = None
        if code and code != sprache():
            fenster.change_language(code)
            if dialog.sprache_gewechselt:
                return cls.zeigen(fenster)
        return dialog
