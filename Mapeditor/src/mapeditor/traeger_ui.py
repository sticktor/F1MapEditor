"""Dialog „Trägerpaket einrichten“: Datei suchen, Download öffnen und im Downloads-Ordner erkennen, prüfen, ablegen."""

from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton,
                               QVBoxLayout, QWidget)

from .eingaben import QComboBox
from . import traeger
from .i18n import N_, tr
from . import ux
from .ux import fit_height, help_key, zahl


#: Import und Grundpaket sind dieselbe Spielstrecke (Vorlagen- und Baudialog)
KEEP_LABEL = N_("Keep the original track and rebuild only what I change")
KEEP_TIP = N_("The base package already contains this track exactly as in the game: terrain, buildings, trees, crowds, lighting, race "
              "logic and AI driving data. The build leaves all of that as it is and replaces only the sections you change. Scenery and "
              "terrain are therefore not copied into the project.")


class BaseChoice(QWidget):
    """Auswahl des Grundpakets (Trägers) mit Infozeile darunter; für „Neu“, Vorlage, Vorschlag und Baudialog.

    ``key()`` liefert ``portimao``, ``spiel:<strecke>`` oder ``datei``; ``changed`` meldet eine Änderung durch den Nutzer.
    Jeder Eintrag hat einen eigenen Tooltip; geplante Spielstrecken stehen ausgegraut in der Liste."""
    changed = Signal(str)

    def __init__(self, toolkit=None, key=None, parent=None, with_file=False, own_track=None):
        super().__init__(parent)
        self.toolkit = toolkit
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.combo = QComboBox()
        self.combo.setAccessibleName(tr("Base package"))
        self.combo.setMaxVisibleItems(30)
        # Gruppen mit nicht wählbaren Überschriften, eigenes Spiel zuerst (UX E7, 2.12.2026): seit dem Wegfall von
        # „from my F1 25“ sagte nur noch die Infozeile, woher die Strecken kommen; extrahierte tragen „ready“
        entries = traeger.base_choices(toolkit)
        game = [entry for entry in entries if traeger.game_track(entry["key"])]
        self._heading(tr("From your F1 25 · no download"),
                      tr("Built once from your own game folder (read only). Entries marked “ready” are already "
                         "extracted."))
        for entry in game:
            self._add(entry)
        self._heading(tr("Download"), tr("Needs a download from the internet."))
        for entry in entries:
            if entry not in game:
                self._add(entry)
        if with_file:
            self._heading(tr("Other"), tr("A base package ZIP of your own."))
            self._add({"key": traeger.FILE_KEY, "label": traeger.base_label(traeger.FILE_KEY), "enabled": True,
                       "tip": traeger.base_tip(traeger.FILE_KEY)})
        self.info = QLabel()
        self.info.setWordWrap(True)
        layout.addWidget(self.combo)
        layout.addWidget(self.info)
        self.set_own_track(own_track)
        self.set_key(key or traeger.default_base(None, toolkit))
        self.combo.currentIndexChanged.connect(self._changed)

    def _heading(self, text, tip):
        """Nicht wählbare Zwischenüberschrift der Liste (fett, ohne Schlüssel)."""
        self.combo.addItem(text, None)
        item = self.combo.model().item(self.combo.count() - 1)
        item.setFlags(Qt.NoItemFlags)
        font = item.font()
        font.setBold(True)
        item.setFont(font)
        item.setToolTip(tip)

    def _add(self, entry):
        label, tip = entry["label"], entry["tip"]
        track = traeger.game_track(entry["key"])
        if track and entry["enabled"] and traeger.game_carrier_target(track).is_file():
            label += " · " + tr("ready")
            tip = tr("Already extracted, the build starts right away.") + "\n\n" + tip
        self.combo.addItem(label, entry["key"])
        index = self.combo.count() - 1
        self.combo.setItemData(index, tip, Qt.ToolTipRole)
        if not entry["enabled"]:
            self.combo.model().item(index).setEnabled(False)

    def set_own_track(self, track):
        """Importierte Spielstrecke: Ein Grundpaket, das nur für sie selbst taugt (Monaco), ist nur dann wählbar."""
        chosen = self.combo.currentData()
        self.combo.blockSignals(True)
        for index in reversed(range(self.combo.count())):
            if traeger.self_only(self.combo.itemData(index)):
                self.combo.removeItem(index)
        for entry in traeger.base_choices(self.toolkit, track):
            if traeger.self_only(entry["key"]):
                self._add(entry)                              # ans Ende, dann hinter die übrigen Spielstrecken
                last = self.combo.count() - 1
                item = self.combo.model().takeRow(last)
                self.combo.model().insertRow(1 + len(traeger.GAME_CARRIERS), item)
        self.combo.blockSignals(False)
        if chosen is not None:
            self.set_key(chosen)

    def key(self):
        return self.combo.currentData() or traeger.PORTIMAO_KEY

    def can_choose(self, key):
        """Steht ``key`` wählbar in der Liste?"""
        index = self.combo.findData(key) if key else -1
        return index >= 0 and self.combo.model().item(index).isEnabled()

    def set_key(self, key):
        index = self.combo.findData(key) if key else -1
        if index < 0 or not self.combo.model().item(index).isEnabled():
            index = self.combo.findData(traeger.PORTIMAO_KEY)
        self.combo.blockSignals(True)
        self.combo.setCurrentIndex(index)
        self.combo.blockSignals(False)
        self._show_info()

    def set_note(self, text):
        """Zusatz unter dem Erklärtext (z. B. „wird beim Bauen extrahiert“)."""
        self._note = text or ""
        self._show_info()

    def set_kept(self, kept):
        """Das Original des Grundpakets bleibt erhalten: Der Erklärtext nennt dann nur, woher es kommt (kein „Your track replaces …“)."""
        if bool(kept) != getattr(self, "_kept", False):
            self._kept = bool(kept)
            self._show_info()

    def _show_info(self):
        tip = traeger.base_tip(self.key())
        self.combo.setToolTip(tr("Base package of the track: the world your track is built into. It decides surfaces, "
                                 "kerbs, garages, lighting, surroundings and AI driving data; the track itself, pit "
                                 "lane, logic and your objects are always your own.") + "\n\n" + tip)
        note = getattr(self, "_note", "")
        unterschiede = traeger.base_differences(self.key())       # UX E9: Folgen schon beim Anlegen sichtbar
        if getattr(self, "_kept", False):
            tip = tr("Extracted once from your own F1 25 game folder (read only). No download, about 620 MB, takes about a minute.")
            unterschiede = ""
        self.info.setText(tip + ("\n" + unterschiede if unterschiede else "") + ("\n" + note if note else ""))

    def _changed(self):
        self._show_info()
        self.changed.emit(self.key())


class CopyJob(QThread):
    """Kopie der großen ZIP im Hintergrund (``traeger.copy_carrier``)."""
    progress = Signal(object)
    failed = Signal(str)
    copied = Signal(bool)

    def __init__(self, source, target, parent=None):
        super().__init__(parent)
        self.source, self.target, self.stop = Path(source), Path(target), False

    def run(self):
        try:
            self.copied.emit(traeger.copy_carrier(self.source, self.target, self.progress.emit, lambda: self.stop))
        except OSError as error:
            self.failed.emit(str(error))


#: Akzent für den Hauptweg eines Dialogs (Knopf und Rahmen)
PRIMARY_COLOUR = ux.PRIMARY_COLOUR                 # grün wie im ganzen Programm (UX B3)
PRIMARY_STYLE = ("QPushButton {background: %s; color: white; font-weight: 600; padding: 5px 16px; border-radius: 4px;}"
                 " QPushButton:hover {background: %s;} QPushButton:disabled {background: #44546A; color: #AEB8C4;}"
                 % (PRIMARY_COLOUR, ux.PRIMARY_HOVER))


class CarrierDialog(QDialog):
    """Ergebnis: ``result_path`` (eingerichteter Träger) nach ``accept``; sonst bleibt es None."""

    def __init__(self, parent, missing=None, settings=None, toolkit=None):
        super().__init__(parent)
        help_key(self, "build")                # F1: Hilfe an dieser Stelle (UX H5, Paket 8)
        self.settings = settings
        self.toolkit = toolkit
        self.game_job = None
        self.result_path = None
        self.offer_path, self.offer_info = None, None
        self.watching = False
        self.sizes = {}
        self.job = None
        game_available = traeger.game_carriers_available(toolkit)
        self.setWindowTitle(tr("Set up base package"))
        self.setAcceptDrops(True)
        self.resize(640, 10)
        layout = QVBoxLayout(self)
        intro = QLabel(tr("Your track is built into the world of an existing track and uses its surfaces, garages and "
                          "surroundings. This base package is set up once and serves all projects."))
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.question = QLabel()
        self.question.setWordWrap(True)
        self.question.setStyleSheet("font-weight: 600;")
        self.question.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.question)
        if missing:
            self.question.setText(tr("The base package was not found at {path}.", path=missing) + "\n" +
                                  tr("Did you save it somewhere else, or have you not downloaded it yet?"))
        else:
            current = settings and traeger.saved_carrier(settings)
            self.question.setText(tr("Current base package: {path}", path=current) if current else
                                  tr("No base package set up yet."))
        # Hauptweg (Nutzer 2.12.2026): Grundpaket aus dem eigenen Spiel, ohne Download (1.12.2026,
        # docs/traeger_andere.md); nur, wenn der Werkzeugkasten es kann – sonst bleibt der Portimão-Mod allein
        self.game_card = QFrame()
        self.game_card.setObjectName("hauptweg")
        self.game_card.setFrameShape(QFrame.StyledPanel)
        self.game_card.setStyleSheet("QFrame#hauptweg {border: 1px solid %s; border-radius: 6px;}" % PRIMARY_COLOUR)
        game = QVBoxLayout(self.game_card)
        game_title = QLabel(tr("From your own F1 25 – no download (recommended)"))
        game_title.setStyleSheet("font-weight: 600;")
        game.addWidget(game_title)
        game_text = QLabel(tr("Pick a track from your game: the editor builds the base package from it once (game "
                              "folder read only, about 620 MB, about a minute). It contains original game data: never "
                              "share it."))
        game_text.setWordWrap(True)
        game.addWidget(game_text)
        game_row = QHBoxLayout()
        self.game_track = QComboBox()
        self.game_track.setAccessibleName(tr("Game track"))
        for track in traeger.GAME_CARRIERS:
            self.game_track.addItem(traeger.track_name(track), track)
            self.game_track.setItemData(self.game_track.count() - 1, traeger.base_tip(traeger.game_key(track)),
                                        Qt.ToolTipRole)
        self.game_track.setCurrentIndex(max(0, self.game_track.findData(traeger.DEFAULT_GAME_CARRIER)))
        self.game_track.setToolTip(tr("Game track whose world becomes the base package (tested tracks only)."))
        button = QPushButton(tr("Build from my game"))
        button.setToolTip(tr("Menu pictures are drawn from the track outline; the flag is a chequered flag until "
                             "you choose your own."))
        button.setStyleSheet(PRIMARY_STYLE)
        button.clicked.connect(lambda: self.build_game_carrier(self.game_track.currentData()))
        game_row.addWidget(self.game_track)
        game_row.addWidget(button)
        game_row.addStretch(1)
        self.game_buttons = [button]
        game.addLayout(game_row)
        self.game_progress = QProgressBar()
        self.game_progress.setRange(0, 0)
        self.game_progress.hide()
        game.addWidget(self.game_progress)
        layout.addWidget(self.game_card)
        self.game_card.setVisible(game_available)
        # zweiter Weg: Portimão-Mod (Download)
        self.mod_title = QLabel(tr("Or: the Portimão mod (download)") if game_available else
                                tr("Portimão mod (download)"))
        self.mod_title.setStyleSheet("font-weight: 600;")
        layout.addWidget(self.mod_title)
        mod_text = QLabel(tr("The Portimão mod for F1 25 (about 2.9 GB, version {recommended} recommended) is free, but "
                             "the download needs an Overtake account. The editor never asks for your login and never "
                             "downloads the mod itself.", recommended=traeger.RECOMMENDED))
        mod_text.setWordWrap(True)
        layout.addWidget(mod_text)
        row = QHBoxLayout()
        self.choose_button = QPushButton(tr("I have it – choose file …"))
        self.choose_button.clicked.connect(self.choose_file)
        self.download_button = QPushButton(tr("Download from Overtake …"))
        self.download_button.setToolTip(tr("Opens the download page in your browser. If you are logged in there, one "
                                           "click is enough."))
        self.download_button.clicked.connect(self.start_download)
        row.addWidget(self.choose_button)
        row.addWidget(self.download_button)
        row.addStretch(1)
        layout.addLayout(row)
        self.wait_label = QLabel()
        self.wait_label.setWordWrap(True)
        self.wait_label.hide()
        layout.addWidget(self.wait_label)
        self.offer_card = QFrame()
        self.offer_card.setFrameShape(QFrame.StyledPanel)
        card = QVBoxLayout(self.offer_card)
        self.offer_label = QLabel()
        self.offer_label.setWordWrap(True)
        self.offer_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        card.addWidget(self.offer_label)
        self.offer_note = QLabel()
        self.offer_note.setWordWrap(True)
        card.addWidget(self.offer_note)
        buttons = QHBoxLayout()
        self.copy_button = QPushButton(tr("Copy to the base package folder and use"))
        self.copy_button.setStyleSheet(PRIMARY_STYLE)
        self.copy_button.clicked.connect(self.copy_and_use)
        self.place_button = QPushButton(tr("Use where it is"))
        self.place_button.clicked.connect(self.use_in_place)
        buttons.addWidget(self.copy_button)
        buttons.addWidget(self.place_button)
        buttons.addStretch(1)
        card.addLayout(buttons)
        self.progress = QProgressBar()
        self.progress.hide()
        card.addWidget(self.progress)
        self.offer_card.hide()
        layout.addWidget(self.offer_card)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.hide()
        layout.addWidget(self.message)
        footer = QHBoxLayout()
        footer.addStretch(1)
        self.cancel_button = QPushButton(tr("Cancel"))
        self.cancel_button.clicked.connect(self.reject)
        footer.addWidget(self.cancel_button)
        layout.addLayout(footer)
        self.timer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.poll)

    def showEvent(self, event):
        super().showEvent(event)
        fit_height(self)

    def event(self, event):
        # Karten und Hinweise erscheinen erst später (Angebot, Warten, Fortschritt): Höhe mitwachsen lassen
        if event.type() == QEvent.LayoutRequest and self.isVisible():
            QTimer.singleShot(0, self, lambda: fit_height(self))
        return super().event(event)

    # ------------------------------------------------------------------ Aufruf
    @staticmethod
    def ask(parent, missing=None, settings=None, toolkit=None):
        """Modal ausführen; Pfad des eingerichteten Trägers oder None (abgebrochen)."""
        dialog = CarrierDialog(parent, missing, settings, toolkit)
        return dialog.result_path if dialog.exec() == QDialog.Accepted else None

    # ------------------------------------------------------------------ Quellen
    def choose_file(self):
        start = str(traeger.downloads_folder())
        value, _ = QFileDialog.getOpenFileName(self, tr("Choose base package"), start, tr("ZIP (*.zip)"))
        if value:
            self.offer(Path(value))

    def start_download(self):
        QDesktopServices.openUrl(QUrl(traeger.CARRIER_URL))
        folder = traeger.downloads_folder()
        self.wait_label.setText(tr("Waiting for the download … the editor watches your Downloads folder ({folder}) "
                                   "read-only and offers the file as soon as it is complete. You can also drag the ZIP "
                                   "onto this window.", folder=folder))
        self.wait_label.show()
        self.watching = True
        self.poll()
        self.timer.start()

    def poll(self):
        """Fertige Träger im Downloads-Ordner: erst anbieten, wenn die Größe zwischen zwei Prüfungen gleich blieb."""
        if self.job is not None or self.offer_path is not None:
            return
        try:
            candidates = traeger.find_candidates(traeger.downloads_folder())
        except OSError:
            return
        for path, info in candidates:
            if not info["ok"]:
                continue
            size = info["groesse"]
            if self.sizes.get(path) == size:
                self.offer(path)
                return
            self.sizes[path] = size

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(u.toLocalFile().lower().endswith(".zip") for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            if url.toLocalFile().lower().endswith(".zip"):
                self.offer(Path(url.toLocalFile()))
                return

    # ------------------------------------------------------------------ Angebot prüfen und übernehmen
    def offer(self, path):
        info = traeger.inspect_carrier(path)
        self.message.hide()
        if not info["ok"]:
            self.offer_path = None
            self.offer_card.hide()
            self.show_message(info["problem"] or tr("This file cannot be used as base package."), error=True)
            return
        self.offer_path, self.offer_info = Path(path), info
        self.timer.stop()
        self.wait_label.hide()
        author = tr("Mod by {author}", author=info["autor"]) if info["autor"] else ""
        self.offer_label.setText(tr("Found: {name} · version {version} · {groesse}", name=Path(path).name,
                                    version=info["version"], groesse=zahl(info["groesse"] / 1e9, 1, "GB")) +
                                 (" · " + author if author else ""))
        target = traeger.carrier_target(info["version"])
        self.offer_note.setText(tr("Copying keeps the base package for all projects at {target}; the original stays "
                                   "untouched. “Use where it is” needs no extra space.", target=target))
        if info["version"] != traeger.RECOMMENDED:
            self.offer_note.setText(self.offer_note.text() + "\n" +
                                    tr("Version {recommended} is recommended (it fixes the AMD crash).",
                                       recommended=traeger.RECOMMENDED))
        self.offer_card.show()
        self.progress.hide()
        self.set_busy(False)

    def set_busy(self, busy):
        for button in (self.copy_button, self.place_button, self.choose_button, self.download_button, *self.game_buttons,
                       self.game_track):
            button.setEnabled(not busy)

    # ------------------------------------------------------------------ Träger aus dem eigenen Spiel
    def build_game_carrier(self, track):
        """``paket_tool.py spieltraeger`` im Hintergrund; danach ist das Paket der Träger (schon vorhanden: sofort)."""
        target = traeger.game_carrier_target(track)
        if target.is_file() and traeger.inspect_carrier(target)["ok"]:
            self.finish(target)
            return
        problem = traeger.space_problem(target.parent, 700_000_000)
        if problem:
            self.show_message(problem, error=True)
            return
        from .adapter import ProcessJob, tool_command
        target.parent.mkdir(parents=True, exist_ok=True)
        self.message.hide()
        self.set_busy(True)
        self.game_progress.show()
        self.cancel_button.setText(tr("Cancel"))
        self.game_target = target
        self.game_job = ProcessJob(self)
        self.game_job.done.connect(self.game_carrier_done)
        self.game_job.start(tool_command(self.toolkit, "paket_tool.py", ["spieltraeger", track, str(target)]))

    def game_carrier_done(self, code, text):
        job, self.game_job = self.game_job, None
        if job:
            job.deleteLater()
        self.game_progress.hide()
        self.set_busy(False)
        if code == 0 and self.game_target.is_file() and traeger.inspect_carrier(self.game_target)["ok"]:
            self.finish(self.game_target)
        elif code == -2:
            self.show_message(tr("Cancelled · nothing changed."))
        else:
            last = " · ".join(line for line in (text or "").strip().splitlines()[-3:])
            self.show_message(tr("The base package could not be built from your game: {error}", error=last or code), error=True)

    def finish(self, path):
        if self.settings is not None:
            traeger.remember_carrier(self.settings, path)
        self.result_path = Path(path)
        self.accept()

    def use_in_place(self):
        if self.offer_path:
            self.finish(self.offer_path)

    def copy_and_use(self):
        if not self.offer_path:
            return
        target = traeger.carrier_target(self.offer_info["version"])
        try:
            if target.is_file() and target.stat().st_size == self.offer_info["groesse"] and traeger.inspect_carrier(target)["ok"]:
                self.finish(target)                    # schon eingerichtet: nichts kopieren
                return
        except OSError:
            pass
        problem = traeger.space_problem(target.parent, self.offer_info["groesse"])
        if problem:
            self.show_message(problem, error=True)
            return
        self.message.hide()
        self.set_busy(True)
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.setFormat(tr("Copying … %p %"))
        self.progress.show()
        self.cancel_button.setText(tr("Cancel copy"))
        self.job = CopyJob(self.offer_path, target, self)
        self.job.progress.connect(self.on_progress)
        self.job.copied.connect(self.on_copied)
        self.job.failed.connect(self.on_failed)
        self.job.start()

    def on_progress(self, done):
        total = max(1, self.offer_info["groesse"])
        self.progress.setValue(min(1000, int(done * 1000 / total)))

    def _end_job(self):
        job, self.job = self.job, None
        if job:
            job.wait(3000)
            job.deleteLater()
        self.cancel_button.setText(tr("Cancel"))
        self.set_busy(False)

    def on_copied(self, ok):
        target = self.job.target if self.job else None
        self._end_job()
        if ok and target:
            self.finish(target)
        else:
            self.progress.hide()
            self.show_message(tr("Copy cancelled · nothing changed."))

    def on_failed(self, text):
        self._end_job()
        self.progress.hide()
        self.show_message(tr("Copy failed: {error}", error=text), error=True)

    def show_message(self, text, error=False):
        self.message.setText(text)
        self.message.setStyleSheet("color: #F07878;" if error else "")
        self.message.show()

    def reject(self):
        if self.job is not None:                      # läuft eine Kopie, bricht „Abbrechen“ nur diese ab
            self.job.stop = True
            return
        if self.game_job is not None:                 # Träger aus dem Spiel: Prozess beenden, Teildatei bleibt nicht
            self.game_job.cancel()
            return
        self.timer.stop()
        super().reject()
