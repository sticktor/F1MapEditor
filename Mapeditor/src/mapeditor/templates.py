"""Dialoge „Neu aus Vorlage“ und „Vorschlag erzeugen“ (Schritt F). Die Berechnung liegt im Werkzeugkasten (adapter)."""

from __future__ import annotations

import html
import random
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout)

from .eingaben import QComboBox, QDoubleSpinBox, QSpinBox
from .i18n import N_, tr
from .ux import zahl
from . import traeger
from .traeger_ui import KEEP_LABEL, KEEP_TIP, BaseChoice

BASE_LABEL = N_("Base package")


def _fit_to_text(dialog):
    """Umbrechende Texte (Grundpaket, Hinweise) ganz zeigen: Höhe nach dem Layout und nach jedem Wechsel anpassen.

    UX L19 (3.12.2026): ``adjustSize()`` allein ließ am echten Bildschirm die letzte Zeile des Grundpakets weg (Qt
    rechnet umbrechende Beschriftungen mit einer geschätzten Breite); danach wächst der Dialog um das, was fehlt.

    28.12.2026: Dabei ist er kurz viel zu hoch, Windows schob ihn deshalb nach oben, bei maximiertem Editor samt Titelleiste
    und Quellenwahl aus dem Bild. Jetzt bleibt er, wo er war, und immer ganz auf dem Bildschirm."""
    from shiboken6 import isValid
    platz = []                                          # Ort vor dem laufenden Wechsel

    def halten():
        frei, rahmen = dialog.screen().availableGeometry(), dialog.frameGeometry()
        ort = platz.pop() if platz else rahmen.topLeft()
        x = max(frei.left(), min(ort.x(), frei.right() + 1 - rahmen.width()))
        y = max(frei.top(), min(ort.y(), frei.bottom() + 1 - rahmen.height()))
        if (x, y) != (rahmen.x(), rahmen.y()):
            dialog.move(x, y)

    def wachsen():
        if not isValid(dialog):
            return
        fehlt = 0
        for label in dialog.findChildren(QLabel):
            if label.wordWrap() and label.isVisible() and label.width() > 0:
                fehlt += max(0, label.heightForWidth(label.width()) - label.height())
        if fehlt:
            dialog.resize(dialog.width(), dialog.height() + fehlt)
        if dialog.isVisible():
            halten()

    def fit():
        if isValid(dialog):
            dialog.adjustSize()
            QTimer.singleShot(0, wachsen)

    def passen():
        if dialog.isVisible() and not platz:
            platz.append(dialog.frameGeometry().topLeft())
        QTimer.singleShot(0, fit)
    dialog._passen = passen
    dialog.base.changed.connect(lambda _key: dialog._passen())
    QTimer.singleShot(0, fit)

KINDS = (
    ("tum", N_("TUM race track (CSV file)"), N_("TUM CSV (*.csv);;All files (*)")),
    ("gpx", N_("GPS track (GPX, circuit)"), N_("GPX (*.gpx);;All files (*)")),
    ("spiel", N_("Game track from F1 25 (read-only)"), N_("ERP or mod package (*.erp *.zip);;All files (*)")),
    ("ac", N_("Assetto Corsa track (folder or archive)"),
     N_("Assetto Corsa track (*.zip *.7z *.rar *.kn5 *.ai);;All files (*)")),
)
#: Beschriftung der Übernahme je Quelle: Spielstrecke, Assetto Corsa (Issue #12)
TAKE_TEXTS = {
    "spiel": (N_("Import pit lane, DRS and Straight Mode zones and starting grid"),
              N_("Import scenery (trees, buildings, tents … as environment objects)"),
              N_("Only models from the environment catalogue, without flags and without objects on the new track. Terrain, "
                 "textures and lighting of the original are not imported."),
              N_("The ground around the track follows the original terrain of the game track (read only from your F1 25; the "
                 "project only stores a grid of heights). Edit it later with the Terrain brush.")),
    "ac": (N_("Import pit lane, DRS zones, sectors and starting grid"),
           N_("Import scenery (buildings and objects as own models, trees as trees of F1 25)"),
           N_("Objects with their textures become own models of the project (folder modelle), in tiles of up to 45,000 "
              "triangles. Kerbs, barriers and pit buildings are left out: the build sets its own."),
           N_("The ground around the track follows the terrain of the model; the project only stores a grid of heights. "
              "Edit it later with the Terrain brush.")),
}


def guess_code(path):
    """``…/monza_common.erp`` → ``monza``; Mod-ERP/ZIP: Dateiname ohne Endung."""
    name = Path(path).stem
    return name[: -len("_common")] if name.endswith("_common") else name


class TemplateDialog(QDialog):
    """Quelle, Datei bzw. Spielstrecke, ggf. Streckencode, Übernahme-Optionen und Einpassen wählen.

    ``game_tracks``: Funktion ohne Argumente, die die Spielstrecken liefert (``[{code, name, datei, bruecke}]``, siehe
    ``adapter.spielstrecken``); sie läuft erst, wenn die Quelle „Spielstrecke“ gewählt wird. ``values()`` liefert die
    Eingaben für den Adapter."""

    def __init__(self, parent=None, game_tracks=None, toolkit=None, base=None, bevorzugt_spiel=False, ac_layouts=None):
        super().__init__(parent)
        self.setWindowTitle(tr("New from template"))
        self.setMinimumWidth(600)
        self._game_tracks_source = game_tracks
        #: Funktion ``pfad -> {"pfad", "layouts"}`` (``adapter.ac_layouts``); liest den Ordner bzw. entpackt das Archiv
        self._ac_source = ac_layouts
        self._ac_path = self._ac_error = self._ac_folder = None
        self._game_tracks = None
        self.game_tracks_error = None
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("The shape of an existing track opens as a new, unsaved draft.\nYour current "
                                   "project stays untouched until you save; source files are only read.")))
        form = QFormLayout()
        self.kind = QComboBox()
        self.kind.setAccessibleName(tr("Template source"))
        for key, title, _ in KINDS:
            title = tr(title)
            self.kind.addItem(title, key)
            if key == "tum":
                self.kind.setItemData(self.kind.count() - 1, tr("Columns: x_m, y_m, w_tr_right_m, w_tr_left_m (TUM "
                                                                "racetrack database)"), Qt.ToolTipRole)
        form.addRow(tr("Source"), self.kind)
        self.track = QComboBox()
        self.track.setAccessibleName(tr("Game track"))
        self.track_label = QLabel(tr("Track"))
        form.addRow(self.track_label, self.track)
        row = QHBoxLayout()
        self.path = QLineEdit()
        self.path.setAccessibleName(tr("Path of the template file"))
        self.browse_button = QPushButton(tr("Browse …"))
        row.addWidget(self.path, 1)
        self.folder_button = QPushButton(tr("Folder …"))
        self.folder_button.setToolTip(tr("Track folder of Assetto Corsa (content/tracks/<name>) or an unpacked download"))
        row.addWidget(self.folder_button)
        row.addWidget(self.browse_button)
        self.path_label = QLabel(tr("File"))
        form.addRow(self.path_label, row)
        self.layout_choice = QComboBox()
        self.layout_choice.setAccessibleName(tr("Layout"))
        self.layout_label = QLabel(tr("Layout"))
        form.addRow(self.layout_label, self.layout_choice)
        self.code = QLineEdit()
        self.code.setAccessibleName(tr("Track code of the game track"))
        self.code.setPlaceholderText(tr("e.g. monza, silverstone, spa_francorchamps"))
        self.code_label = QLabel(tr("Track code"))
        form.addRow(self.code_label, self.code)
        self.spacing = QDoubleSpinBox()
        self.spacing.setRange(0, 200)
        self.spacing.setDecimals(0)
        self.spacing.setSuffix(" m")
        self.spacing.setSpecialValueText(tr("all points"))
        self.spacing.setToolTip(tr("Spacing of the control points. Fewer points are easier to edit; the smoothing "
                                   "approximation (6 m) evens out gaps."))
        self.spacing_label = QLabel(tr("Point spacing"))
        form.addRow(self.spacing_label, self.spacing)
        # Assetto Corsa: viele freie Strecken (Kart, Bergstraßen) sind für Formel-1-Autos zu schmal
        self.size = QDoubleSpinBox()
        self.size.setRange(50, 300)
        self.size.setSingleStep(5)
        self.size.setDecimals(0)
        self.size.setValue(100)
        self.size.setSuffix(" %")
        self.size.setAccessibleName(tr("Size"))
        self.size.setToolTip(tr("Enlarges road, widths, heights, terrain and scenery together. Formula 1 tracks are at least 12 m "
                                "wide; a kart track 9 m wide needs about 135 %."))
        self.size_label = QLabel(tr("Size"))
        form.addRow(self.size_label, self.size)
        # Übernahme aus der Spielstrecke (Ausbaustufen 4–6, docs/mapeditor/spielstrecken_laden.md)
        self.take_logic = QCheckBox(tr("Import pit lane, DRS and Straight Mode zones and starting grid"))
        self.take_logic.setChecked(True)
        self.take_sides = QCheckBox(tr("Import side areas from the driving physics (kerbs, gravel, asphalt, barriers)"))
        self.take_sides.setChecked(True)
        self.take_scenery = QCheckBox(tr("Import scenery (trees, buildings, tents … as environment objects)"))
        self.take_scenery.setChecked(True)
        self.take_scenery.setToolTip(tr("Only models from the environment catalogue, without flags and without objects "
                                        "on the new track. Terrain, textures and lighting of the original are not "
                                        "imported."))
        self.take_terrain = QCheckBox(tr("Import terrain (hills and valleys around the track as a height map)"))
        self.take_terrain.setChecked(True)
        self.take_terrain.setToolTip(tr("The ground around the track follows the original terrain of the game track "
                                        "(read only from your F1 25; the project only stores a grid of heights). "
                                        "Edit it later with the Terrain brush."))
        for box in (self.take_logic, self.take_sides, self.take_scenery, self.take_terrain):
            form.addRow("", box)
        self.fit = QCheckBox(tr("Scale down if the track does not fit into the game world even when rotated"))
        self.fit.setChecked(False)
        form.addRow("", self.fit)
        self.base = BaseChoice(toolkit, base)
        # Spielstrecke als Vorlage: dieselbe Strecke als Grundpaket vorschlagen, bis der Nutzer selbst wählt (UX E8)
        self._base_touched = False
        self._base_from_track = None
        self._base_default = self.base.key()                      # gilt wieder, sobald die Quelle keine Spielstrecke mehr ist
        self.base.changed.connect(self._base_chosen)
        _fit_to_text(self)
        form.addRow(tr(BASE_LABEL), self.base)
        # Grundpaket = dieselbe Spielstrecke: Der Bau behält das Original und ersetzt nur Änderungen (docs/original_1zu1.md)
        self.keep = QCheckBox(tr(KEEP_LABEL))
        self.keep.setChecked(True)
        self.keep.setToolTip(tr(KEEP_TIP))
        self.keep.toggled.connect(self._kind_changed)
        form.addRow("", self.keep)
        layout.addLayout(form)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setTextFormat(Qt.RichText)
        self.hint.linkActivated.connect(self._hilfe_link)
        layout.addWidget(self.hint)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText(tr("Import"))
        self.buttons.button(QDialogButtonBox.Cancel).setText(tr("Cancel"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.browse_button.clicked.connect(self.browse)
        self.folder_button.clicked.connect(self.browse_folder)
        self.layout_choice.currentIndexChanged.connect(self._kind_changed)
        self.path.editingFinished.connect(self._read_ac_layouts)
        self.kind.currentIndexChanged.connect(self._kind_changed)
        self.track.currentIndexChanged.connect(self._kind_changed)
        self.path.textChanged.connect(self._path_changed)
        self._kind_changed()
        if bevorzugt_spiel and game_tracks is not None:
            # UX E10 (3.12.2026): wer F1 25 hat, braucht keine Datei – die Spielstrecke zuerst, wenn das Spiel da ist
            try:
                self._load_game_tracks()
            except Exception:                      # noqa: BLE001  ohne Spiel bleibt die erste Quelle
                pass
            if self._game_tracks:
                self.kind.setCurrentIndex(self.kind.findData("spiel"))

    # ------------------------------------------------------------------ Spielstrecken
    def _load_game_tracks(self):
        """Liste einmal laden (Arbeiterprozess, etwa eine Sekunde); ohne Spielordner bleibt nur „Andere Datei“."""
        if self._game_tracks is not None:
            return
        self._game_tracks = []
        if self._game_tracks_source is not None:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                self._game_tracks = list(self._game_tracks_source())
            except (ValueError, OSError, RuntimeError) as error:
                self.game_tracks_error = str(error)
            finally:
                QApplication.restoreOverrideCursor()
        self.track.blockSignals(True)
        self.track.clear()
        for entry in self._game_tracks:
            name = entry["name"] + (" · " + tr("with bridge") if entry.get("bruecke") else "")
            self.track.addItem(name, entry)
        self.track.addItem(tr("Other file (mod ERP or mod package) …"), None)
        self.track.blockSignals(False)

    def _base_chosen(self, key):
        self._base_touched = True
        self._base_from_track = None
        self._kind_changed()

    def _hilfe_link(self, link):
        """*Learn more* im Hinweis: Hilfe an der Stelle, über dem Dialog."""
        from .ux import HelpDialog
        self._hilfe = HelpDialog(self, str(link).split(":", 1)[-1])
        self._hilfe.show()

    def _match_base(self, entry):
        """Grundpaket = die gewählte Spielstrecke, wenn sie als Grundpaket wählbar ist (Name für die Infozeile). Monaco steht nur
        zur Wahl, solange Monaco selbst gewählt ist; geht das nicht, das erprobte Ersatz-Grundpaket (``ERSATZ_GRUNDPAKET``)."""
        self.base.set_own_track((entry or {}).get("code"))
        if self._base_touched or not entry or not entry.get("code"):
            return
        key = traeger.game_key(entry["code"])
        ersatz = traeger.game_key(traeger.ERSATZ_GRUNDPAKET.get(entry["code"], ""))
        if self.base.can_choose(key):
            self.base.set_key(key)
            self._base_from_track = traeger.track_name(entry["code"])
        elif self.base.can_choose(ersatz):
            self.base.set_key(ersatz)
            self._base_from_track = None

    def _reset_base(self):
        """Andere Quelle als eine Spielstrecke: Das nur von ihr vorgeschlagene Grundpaket gilt nicht mehr (28.12.2026). Sonst baute
        ein Import aus Assetto Corsa in „Abu Dhabi“, der ersten Spielstrecke der Liste, und das wurde auch noch der neue Vorschlag."""
        self.base.set_own_track(None)
        if not self._base_touched and self.base.key() != self._base_default:
            self.base.set_key(self._base_default)
        self._base_from_track = None

    def selected_game_track(self):
        """Gewählter Eintrag der Spielstreckenliste oder None („Andere Datei“ bzw. andere Quelle)."""
        if self.kind.currentData() != "spiel":
            return None
        return self.track.currentData()

    def can_keep(self):
        """Ist das gewählte Grundpaket die gewählte Spielstrecke selbst?"""
        entry = self.selected_game_track()
        return bool(entry and entry.get("code")) and self.base.key() == traeger.game_key(entry["code"])

    def keeps_original(self):
        return self.can_keep() and self.keep.isChecked()

    def _kind_changed(self):
        kind = self.kind.currentData()
        spiel = kind == "spiel"
        if spiel:
            self._load_game_tracks()
        ac = kind == "ac"
        entry = self.selected_game_track()
        own_file = not spiel or entry is None
        if spiel:
            self._match_base(entry)
        else:
            self._reset_base()
        self.keep.setVisible(self.can_keep())
        nur_selbst = traeger.self_only(self.base.key())          # Monaco: ohne Original gibt es dort nichts zu bauen
        self.keep.setEnabled(not nur_selbst)
        if nur_selbst:
            self.keep.setChecked(True)
        keep = self.keeps_original()                 # dann kommt alles aus dem Grundpaket, es gibt nichts zu übernehmen
        self.base.set_kept(keep)
        for widget in (self.track, self.track_label):
            widget.setVisible(spiel)
        for widget in (self.take_logic, self.take_sides, self.take_scenery, self.take_terrain):
            widget.setVisible((spiel or ac) and not keep)
        self.fit.setVisible(not keep)
        if spiel or ac:
            logic, scenery, scenery_tip, terrain_tip = TAKE_TEXTS[kind]
            self.take_logic.setText(tr(logic))
            self.take_scenery.setText(tr(scenery))
            self.take_scenery.setToolTip(tr(scenery_tip))
            self.take_terrain.setToolTip(tr(terrain_tip))
        for widget in (self.folder_button, self.layout_choice, self.layout_label, self.size, self.size_label):
            widget.setVisible(ac)
        self.path_label.setText(tr("Track") if ac else tr("File"))
        for widget in (self.path, self.path_label, self.browse_button):
            widget.setVisible(own_file)
        for widget in (self.code, self.code_label):
            widget.setVisible(spiel and entry is None)
        self.spacing.setVisible(kind != "gpx" and not keep)
        self.spacing_label.setVisible(kind != "gpx" and not keep)
        if keep:
            track = traeger.base_label(self.base.key())
            texte = [tr("Base package: {track} itself. Everything you don't change stays exactly as in the game: terrain, buildings, "
                        "trees, crowds, lighting, race logic and AI.", track=track)]
            if nur_selbst:
                texte.append(tr("The build replaces only what you change. {track} always keeps its original: it has no free area for a "
                                "completely rebuilt track.", track=track))
            else:
                texte.append(tr("The build replaces only what you change. You can also move the start/finish line, change the pit lane or "
                                "reverse the driving direction: buildings, crowds and terrain stay."))
            inhalt = "<br>".join(html.escape(t) for t in texte)
            if nur_selbst:
                inhalt += ' <a href="hilfe:monaco">%s</a>' % html.escape(tr("Learn more"))
            self.hint.setText(inhalt)
        elif kind == "spiel":
            texte = [tr("Imports centre line, heights, banking and widths, optionally also pit lane, zones, starting grid, side "
                        "areas and scenery. If the track does not fit into the game world, it is rotated first.")]
            if self._base_from_track and self.base.key() == traeger.game_key((entry or {}).get("code", "")):
                texte.append(tr("Base package: {track} itself, so track and surroundings come from the same place "
                                "(you can change it).", track=self._base_from_track))
            if entry is not None and entry.get("bruecke"):
                texte.append(tr("This track crosses itself: the higher part is built as a bridge (deck, abutments, "
                                "embankments). The check makes sure it lies high enough above the lower part."))
            monaco = entry is not None and entry.get("code") in traeger.UNSUITABLE_GAME_CARRIERS
            if monaco:                          # Verlauf ja, Welt nein: sagen warum und wohin gebaut wird
                texte.append(tr("Only the layout is taken over and built into {base}; a flat world such as Silverstone suits it best "
                                "(tested in the game). To keep the town, choose Monaco itself as the base package.",
                                base=traeger.base_label(self.base.key())))
            if entry is None:
                texte.append(tr("Game folder "
                                "…/2025_asset_groups/environment_package/tracks/<code>/wep/<code>_common.erp or the "
                                "ERP or package of a mod. Scenery only works with an ERP."))
                if self.game_tracks_error:
                    texte.append(tr("Game tracks not found: {fehler}", fehler=self.game_tracks_error))
            inhalt = "<br>".join(html.escape(t) for t in texte)
            if monaco:
                inhalt += ' <a href="hilfe:monaco">%s</a>' % html.escape(tr("Learn more"))
            self.hint.setText(inhalt)
        elif ac:
            self.hint.setText(self._ac_hint())
        else:
            self.hint.setText(html.escape({
                "tum": tr(("TUM database (LGPL-3.0): centreline and widths, without heights. Axes: z = −y, right/left "
                           "widths are kept.")),
                "gpx": tr("Circuit; the track is resampled at 5 m; width 14 m throughout; heights from <ele>."),
            }[kind]))
        if hasattr(self, "_passen"):
            self._passen()                       # UX L19: neue Texte (Quelle, Grundpaket der Strecke) ganz zeigen

    # ------------------------------------------------------------------ Assetto Corsa (Issue #12)
    def _ac_hint(self):
        """Was der Import liest, was beim gewählten Layout zu beachten ist, und der Hinweis auf die Rechte."""
        texte = [tr("Reads the AI line and the model of a track for Assetto Corsa: layout, heights, real road edges, banking, "
                    "kerbs, run-off, barriers, terrain and scenery. The files are only read.")]
        entry = self.selected_ac_layout()
        if self._ac_error:
            texte.append(self._ac_error)
        elif entry is not None and not entry.get("ki_linie"):
            texte.append(tr("This layout has no AI line (ai/fast_lane.ai): the route is read from the road surface. Please "
                            "check it afterwards."))
        elif entry is not None and not entry.get("modelle"):
            texte.append(tr("This layout has no model (.kn5): only the route, heights and widths of the AI line are imported."))
        texte.append(tr("Tracks belong to their authors; please check whether the author allows converting the track."))
        return "<br>".join(html.escape(t) for t in texte)

    def selected_ac_layout(self):
        """Gewähltes Layout (Eintrag aus ``adapter.ac_layouts``) oder None."""
        return self.layout_choice.currentData() if self.kind.currentData() == "ac" else None

    def _read_ac_layouts(self):
        """Layouts zum eingegebenen Pfad einmal lesen; Archive werden dabei entpackt (Wartefenster im Editor)."""
        path = self.path.text().strip()
        if self.kind.currentData() != "ac" or not path or path == self._ac_path or self._ac_source is None:
            return
        self._ac_path, self._ac_error, self._ac_folder = path, None, None
        layouts = []
        try:
            answer = self._ac_source(path)
            layouts, self._ac_folder = answer["layouts"], answer["pfad"]
        except (ValueError, OSError, RuntimeError) as error:
            self._ac_error = str(error)
            self._ac_path = None                                  # derselbe Pfad darf noch einmal versucht werden
        self.layout_choice.blockSignals(True)
        self.layout_choice.clear()
        for entry in layouts:
            text = entry["name"]
            if entry.get("laenge_m"):
                text += " · " + tr("{km} km", km=zahl(entry["laenge_m"] / 1000.0, 2))
            if not entry.get("ki_linie"):
                text += " · " + tr("no AI line")
            self.layout_choice.addItem(text, entry)
        self.layout_choice.blockSignals(False)
        self.layout_choice.setEnabled(len(layouts) > 1)
        self._kind_changed()

    def browse_folder(self):
        folder = QFileDialog.getExistingDirectory(self, tr("Choose the track folder of Assetto Corsa"), self.path.text().strip())
        if folder:
            self.path.setText(folder)
            self._read_ac_layouts()

    def accept(self):
        """Vor dem Import: Layouts lesen, falls der Pfad nur eingetippt wurde; ohne lesbare Strecke offen bleiben."""
        if self.kind.currentData() == "ac" and self._ac_source is not None:
            self._read_ac_layouts()
            if self.path.text().strip() and self.selected_ac_layout() is None:
                return
        super().accept()

    def _path_changed(self, text):
        if self.kind.currentData() == "spiel" and text and not self.code.text().strip():
            self.code.setText(guess_code(text))

    def browse(self):
        filter_ = tr(next(f for key, _, f in KINDS if key == self.kind.currentData()))
        filename, _ = QFileDialog.getOpenFileName(self, tr("Choose template"), filter=filter_)
        if filename:
            if self.kind.currentData() == "spiel":
                self.code.clear()
            self.path.setText(filename)
            self._read_ac_layouts()

    def values(self):
        entry = self.selected_game_track()
        kind = self.kind.currentData()
        keep = self.keeps_original()
        teile = kind in ("spiel", "ac")
        path = entry["datei"] if entry else self.path.text().strip()
        code = entry["code"] if entry else (self.code.text().strip() or None)
        ordner = None
        if kind == "ac":
            layout = self.selected_ac_layout() or {}
            path, code, ordner = self._ac_folder or path, layout.get("layout"), layout.get("ordner")
        return {"kind": kind, "path": path, "code": code, "ordner": ordner, "fit": self.fit.isChecked() and not keep,
                "groesse": self.size.value() / 100.0 if kind == "ac" else 1.0,
                "spacing": None if keep else self.spacing.value() or None,
                "rennlogik": keep or teile and self.take_logic.isChecked(), "seitenraum": keep or teile and self.take_sides.isChecked(),
                "kulisse": teile and self.take_scenery.isChecked() and not keep,
                "gelaende": teile and self.take_terrain.isChecked() and not keep,
                "original": keep, "grundpaket": self.base.key()}


class SuggestionDialog(QDialog):
    """Seed, Länge, Kurvenzahl und Mindestradius für den Zufallsvorschlag."""

    def __init__(self, parent=None, seed=None, toolkit=None, base=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Generate suggestion"))
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("A random, valid track as a starting point. The same seed and values give the same "
                                   "track; a new seed gives a different one.")))
        form = QFormLayout()
        row = QHBoxLayout()
        self.seed = QSpinBox()
        self.seed.setRange(0, 999999)
        self.seed.setValue(random.randint(1, 999999) if seed is None else seed)
        self.seed.setAccessibleName(tr("Random seed"))
        self.dice = QPushButton(tr("Roll dice"))
        self.dice.clicked.connect(lambda: self.seed.setValue(random.randint(1, 999999)))
        row.addWidget(self.seed, 1)
        row.addWidget(self.dice)
        form.addRow(tr("Random seed"), row)
        self.length = QDoubleSpinBox()
        self.length.setRange(4000, 6000)
        self.length.setSingleStep(100)
        self.length.setDecimals(0)
        self.length.setValue(5000)
        self.length.setSuffix(" m")
        self.length.setAccessibleName(tr("Track length"))
        form.addRow(tr("Length"), self._mit_bereich(self.length, " m"))
        self.curves = QSpinBox()
        self.curves.setRange(6, 30)
        self.curves.setValue(14)
        self.curves.setAccessibleName(tr("Number of corners"))
        self.curves.setToolTip(tr(("Guide value; the actually counted number of corners appears in the status bar "
                                   "after generating.")))
        form.addRow(tr("Number of corners (guide value)"), self._mit_bereich(self.curves))
        self.radius = QDoubleSpinBox()
        self.radius.setRange(10, 100)
        self.radius.setDecimals(0)
        self.radius.setValue(30)
        self.radius.setSuffix(" m")
        self.radius.setAccessibleName(tr("Minimum radius"))
        self.radius.setToolTip(tr("Smallest corner radius of the centreline; original tracks from 7.5 m (Bahrain)."))
        form.addRow(tr("Minimum radius"), self._mit_bereich(self.radius, " m"))
        self.base = BaseChoice(toolkit, base)
        _fit_to_text(self)
        form.addRow(tr(BASE_LABEL), self.base)
        layout.addLayout(form)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText(tr("Generate"))
        self.buttons.button(QDialogButtonBox.Cancel).setText(tr("Cancel"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    @staticmethod
    def _mit_bereich(feld, einheit=""):
        """Feld mit dem erlaubten Bereich daneben: Zahlen außerhalb setzt Qt stumm auf die Grenze (Erstnutzer-Test, Befund 11)."""
        zeile = QHBoxLayout()
        zeile.addWidget(feld, 1)
        bereich = QLabel(tr("{von} to {bis}", von=zahl(feld.minimum(), 0), bis=zahl(feld.maximum(), 0)) + einheit)
        bereich.setObjectName("bereich")
        bereich.setStyleSheet("color: #9BA9B6;")
        zeile.addWidget(bereich)
        return zeile

    def values(self):
        return {"seed": self.seed.value(), "length_m": self.length.value(), "curves": self.curves.value(),
                "min_radius_m": self.radius.value(), "grundpaket": self.base.key()}


class NewProjectDialog(QDialog):
    """„Neu“: leeres Projekt; gewählt wird nur das Grundpaket (änderbar später im Baudialog)."""

    def __init__(self, parent=None, toolkit=None, base=None):
        super().__init__(parent)
        self.setWindowTitle(tr("New project"))
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        intro = QLabel(tr("An empty track. Choose the base package it will be built into; you can change it later in "
                          "the build dialog."))
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        self.base = BaseChoice(toolkit, base)
        _fit_to_text(self)
        form.addRow(tr(BASE_LABEL), self.base)
        layout.addLayout(form)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText(tr("Create"))
        self.buttons.button(QDialogButtonBox.Cancel).setText(tr("Cancel"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def values(self):
        return {"grundpaket": self.base.key()}
