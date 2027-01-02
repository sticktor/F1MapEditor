"""Reiter „Umgebung“: Katalog (Suche, Kategorie, Vorschau), Bepflanzen-Einstellungen und Eigenschaften der Auswahl.

Das Widget enthält keine Dokumentlogik: es meldet Wünsche über Signale; das Hauptfenster führt sie über
``Document`` (Undo) aus und füllt das Widget mit Katalog, Vorschaubild und Auswahl.
"""

from __future__ import annotations

import html
import math

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QFormLayout, QFrame, QGridLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QProgressBar, QPushButton, QScrollArea,
                               QTabWidget, QVBoxLayout, QWidget)

from .eingaben import QComboBox, QDoubleSpinBox, QSpinBox
from . import suchwoerter, umgebung
from .i18n import meldung, tr, trn
from .traeger import track_name
from .ux import zahl


#: Filterwert „Own models“ im Katalog (Einträge mit ``quelle == "projekt"``)
EIGENE = "__projekt__"
#: Herkunftsfilter (A2, 8.12.2026): gemeinsame Spielobjekte (``core_assets``) bzw. eine Spielstrecke (Feld ``strecke``)
GEMEINSAM = "__gemeinsam__"


def streckenname(code):
    """Anzeigename einer Spielstrecke aus ihrem Code („spa_francorchamps“ → „Spa-Francorchamps“), wie in der Grundpaketliste."""
    return track_name(code)


def anzeigename(eintrag):
    """Name im Katalog: eigene Modelle ohne das interne ``usr_`` (die Kennung steht im Tooltip, UX U1); Spielmodelle
    lesbar statt als Dateiname (UX T12, 3.12.2026): „core_building_commercial_a“ → „Building commercial A“."""
    name = (eintrag or {}).get("name") or umgebung.kurzname((eintrag or {}).get("modell", ""))
    if (eintrag or {}).get("quelle") == "projekt":
        return name[len("usr_"):] if name.startswith("usr_") else name
    return lesbar(name)


def lesbar(name):
    """Kennung eines Spielmodells als Name: ohne Ordnerpräfix, Buchstaben- und Nummernteile groß bzw. als Zahl."""
    teile = [t for t in str(name).split("_") if t]
    while len(teile) > 1 and teile[0] in ("core", "st", "por", "sil", "env"):
        teile.pop(0)
    woerter = [t.upper() if len(t) == 1 and t.isalpha() else t for t in teile]
    text = " ".join(woerter)
    return text[:1].upper() + text[1:] if text else str(name)


def _kreis(farbe, groesse=12):
    pixmap = QPixmap(groesse, groesse)
    pixmap.fill(Qt.transparent)
    from PySide6.QtGui import QPainter
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor(farbe))
    painter.setPen(Qt.NoPen)
    painter.drawEllipse(1, 1, groesse - 2, groesse - 2)
    painter.end()
    return QIcon(pixmap)


def _spin(minimum, maximum, wert, schritt, nachkomma=1, suffix=""):
    box = QDoubleSpinBox()
    box.setRange(minimum, maximum)
    box.setDecimals(nachkomma)
    box.setSingleStep(schritt)
    box.setValue(wert)
    box.setSuffix(suffix)
    box.setKeyboardTracking(False)
    return box


class LibraryDialog(QDialog):
    """Modellbibliothek (20.11.2026): Einträge auflisten, ins Projekt übernehmen oder löschen."""

    def __init__(self, eintraege, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Model library"))
        self.resize(520, 420)
        self.eintraege = list(eintraege)
        self.aktion = None
        layout = QVBoxLayout(self)
        hinweis = QLabel(tr("Own models saved from any project. Take one into this project: it is imported with its "
                            "settings and appears under Own models."))
        hinweis.setWordWrap(True)
        layout.addWidget(hinweis)
        self.list = QListWidget()
        for e in self.eintraege:
            extra = []
            if e.get("animation"):
                extra.append(tr("animated"))
            if e.get("effekte"):
                extra.append(", ".join(e["effekte"]))
            if (e.get("optionen") or {}).get("kollision") == "quader":
                extra.append(tr("collision"))
            text = tr("{name} · {anzahl} triangles", name=e["name"], anzahl=e.get("dreiecke", 0))
            self.list.addItem(text + (" · " + " · ".join(extra) if extra else ""))
            self.list.item(self.list.count() - 1).setToolTip("usr_" + e["name"])
        if not self.eintraege:
            self.list.addItem(tr("The library is empty. Choose an own model and click “Save to library”."))
            self.list.setEnabled(False)
        layout.addWidget(self.list, 1)
        knoepfe = QHBoxLayout()
        self.take = QPushButton(tr("Take into project"))
        self.delete = QPushButton(tr("Delete from library"))
        schliessen = QPushButton(tr("Close"))
        for b in (self.take, self.delete):
            b.setEnabled(bool(self.eintraege))
        self.take.clicked.connect(lambda: self._fertig("uebernehmen"))
        self.delete.clicked.connect(lambda: self._fertig("loeschen"))
        schliessen.clicked.connect(self.reject)
        knoepfe.addWidget(self.take)
        knoepfe.addWidget(self.delete)
        knoepfe.addStretch(1)
        knoepfe.addWidget(schliessen)
        layout.addLayout(knoepfe)
        if self.eintraege:
            self.list.setCurrentRow(0)

    def gewaehlt(self):
        i = self.list.currentRow()
        return self.eintraege[i] if 0 <= i < len(self.eintraege) else None

    def _fertig(self, aktion):
        if self.gewaehlt() is not None:
            self.aktion = aktion
            self.accept()


class EnvironmentPanel(QScrollArea):
    model_chosen = Signal(object)            # Modell-Kennung zum Platzieren oder None
    preview_requested = Signal(str)          # Silhouette dieses Modells anfordern
    refresh_requested = Signal()             # Katalog neu einlesen
    import_requested = Signal()              # eigenes 3D-Modell (.glb/.gltf/.obj) ins Projekt übernehmen (M4)
    remove_model_requested = Signal(str)     # eigenes Modell (Name ohne usr_) aus dem Projekt entfernen
    collision_changed = Signal(str, bool)    # M5b: Kollisionsquader eines eigenen Modells an/aus (Name ohne usr_)
    animation_changed = Signal(str, bool)    # A4: Animation eines eigenen Modells abspielen an/aus (Name ohne usr_)
    settings_changed = Signal()              # Form/Radius des Bepflanzens geändert
    overlap_changed = Signal(bool)           # Schalter „Allow overlapping models“
    properties_requested = Signal(dict)      # Felder für die gewählten Objekte {feld: wert}
    ground_cover_toggled = Signal(bool)
    select_group_requested = Signal()
    delete_group_requested = Signal()
    delete_requested = Signal()
    face_track_requested = Signal()          # gewählte Objekte mit der Vorderseite zur Strecke drehen
    front_turn_requested = Signal(float)     # Vorderseite der gewählten Modelle um Grad weiterdrehen (vorderseiten)
    front_reset_requested = Signal()         # Korrektur der Vorderseite der gewählten Modelle entfernen
    terrain_armed = Signal(object)           # "huegel"/"berge" zum Setzen per Klick oder None
    terrain_values_changed = Signal(dict)    # Höhe/Radius des gewählten Hügels/Bergs {feld: wert}
    terrain_delete_requested = Signal()
    terrain_brush_changed = Signal(object)   # G3: {"art", "radius_m", "staerke_m"} oder None
    terrain_map_remove_requested = Signal()
    library_requested = Signal()             # Modellbibliothek öffnen (20.11.2026)
    save_to_library_requested = Signal(str)  # eigenes Modell (Name ohne usr_) in die Bibliothek
    plant_now_requested = Signal()           # Band/Innenfeld ohne Zeichnen bepflanzen (20.11.2026)
    row_requested = Signal(dict)             # Reihe entlang der Strecke setzen (20.11.2026)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.index = {}
        self.models = []
        self._loading = False
        self._icons = {}
        # In einer Rollfläche: der Reiter darf das Fenster nicht verbreitern (Reiter-Mindestgröße = größte Seite)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        self.setWidget(inner)
        root = QHBoxLayout(inner)
        root.setContentsMargins(6, 4, 6, 4)
        # UX L11 (2.12.2026): vorher vier Spalten nebeneinander, schon bei 1.920 px lief „Reihe“ über und bei 1.366 px
        # war sie nicht zu sehen. Jetzt: Katalog links (alle drei Wege brauchen die dort gewählten Modelle), rechts
        # Unterreiter; das Werkzeug wählt den passenden (``show_tool_tab``).
        root.addWidget(self._catalog_box(), 3)
        self.tool_tabs = QTabWidget()
        self.tool_tabs.setDocumentMode(True)
        for box, titel, tipp in ((self._detail_box(), tr("Model"),
                                  tr("Preview and details of the model chosen in the catalogue (tool Place, U).")),
                                 (self._scatter_box(), tr("Plant area"),
                                  tr("Plant an area with the models chosen in the catalogue (tool Plant, B).")),
                                 (self._row_box(), tr("Row along the track"),
                                  tr("Place the first chosen model at equal distances along the track."))):
            box.setTitle("")
            box.setFlat(True)
            self.tool_tabs.setTabToolTip(self.tool_tabs.addTab(box, titel), tipp)
        root.addWidget(self.tool_tabs, 2)
        # Die Auswahl (Eigenschaften der gewählten Objekte, Bodenbewuchs) und das Feld „Gelände“ sitzen im Hauptfenster
        # rechts bei den Eigenschaften; das Fenster fügt ``selection_box`` und ``terrain_box`` dort ein (sichtbar in den
        # Umgebungswerkzeugen).
        self.selection_box = self._selection_box()
        self.terrain_box = self._terrain_box()     # ebenfalls rechts im Hauptfenster (Werkzeug „Umgebung“)
        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(150)
        self.preview_timer.timeout.connect(self._request_preview)
        self.show_selection([], {})
        self.show_terrain(None, None)

    # ------------------------------------------------------------------ Aufbau
    def _catalog_box(self):
        box = QGroupBox(tr("Catalogue"))
        layout = QVBoxLayout(box)
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search model …"))
        self.search.setClearButtonEnabled(True)
        self.search.setToolTip(tr("Searches the names of the models, which come from the game files, and common words such as grandstand, "
                                  "tree, sign or lamp in English, German and Korean."))
        self.search.textChanged.connect(self.fill_list)
        self.search.setMinimumWidth(140)          # schrumpfte sonst auf „Se…“ (I8-9)
        self.category = QComboBox()
        self.category.setToolTip(tr('Show only models of this category (or your own imported models).'))
        self.category.addItem(tr("All categories"), None)
        self.category.addItem(tr("Own models"), EIGENE)
        for key in umgebung.KATEGORIEN:              # mit dem Farbpunkt der Liste und der Karte (Befund 37)
            self.category.addItem(self._icon(key), tr(umgebung.KATEGORIE_NAMEN[key]), key)
        self.category.setIconSize(QSize(12, 12))
        self.category.currentIndexChanged.connect(self.fill_list)
        self.source = QComboBox()
        self.source.setToolTip(tr("Show only shared game objects or the objects of one game track (buildings of Baku, "
                                  "Singapore …). They are copied from your own F1 25 when you build."))
        self.source.addItem(tr("All sources"), None)
        self.source.currentIndexChanged.connect(self.fill_list)
        self.reload_button = QPushButton(tr("Reload catalogue"))
        self.reload_button.setToolTip(tr(("Rebuild the catalogue from the game folder (takes a while; the game folder "
                                          "is only read).")))
        self.reload_button.clicked.connect(self.refresh_requested)
        self.import_button = QPushButton(tr("Import model …"))
        self.import_button.setToolTip(tr("Add your own 3D model (glTF .glb from Blender, also .gltf or .obj) to this "
                                         "project. It appears under Own models and is placed like any other model."))
        self.import_button.clicked.connect(self.import_requested)
        row.addWidget(self.search, 1)
        row.addWidget(self.category)
        row.addWidget(self.source)
        self.library_button = QPushButton(tr("Library …"))
        self.library_button.setToolTip(tr("Your model library across all projects: take a saved own model into this "
                                          "project, or delete it from the library."))
        self.library_button.clicked.connect(self.library_requested)
        layout.addLayout(row)
        knoepfe = QHBoxLayout()                  # eigene Zeile: der Katalog bleibt auch auf Notebooks schmal genug
        knoepfe.addWidget(self.import_button)
        knoepfe.addWidget(self.library_button)
        knoepfe.addStretch(1)
        knoepfe.addWidget(self.reload_button)
        layout.addLayout(knoepfe)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setUniformItemSizes(True)
        self.list.setAccessibleName(tr("Catalogue of environment models"))
        self.list.setToolTip(tr("Choose a model and click the map to place it. Choose several (Ctrl/Shift): mix for "
                                "“Plant area”."))
        self.list.itemSelectionChanged.connect(self._list_changed)
        self.list_state = tr("Catalogue not loaded yet")           # Grund einer leeren Liste ohne Katalog
        self._suchtexte = None
        self._load_share = None
        self.list_note = QLabel(self.list_state, self.list.viewport())
        self.list_note.setWordWrap(True)
        self.list_note.setAlignment(Qt.AlignTop | Qt.AlignHCenter)      # oben: in kleinen Fenstern ragt die Liste unten aus dem Bild
        self.list_note.setStyleSheet("color: #C8D2DC; background: transparent;")
        self.list_note.linkActivated.connect(self._alle_modelle)
        self.load_bar = QProgressBar(self.list.viewport())          # Fortschritt beim ersten Einlesen (zweiter Erstnutzer-Test, Befund 12)
        self.load_bar.setRange(0, 100)
        self.load_bar.hide()
        self.list.viewport().installEventFilter(self)
        layout.addWidget(self.list, 1)
        self.status = QLabel(tr("Catalogue not loaded yet"))
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        return box

    def _detail_box(self):
        box = QGroupBox(tr("Model"))
        layout = QVBoxLayout(box)
        self.overlap_box = QCheckBox(tr("Allow overlapping models"))
        self.overlap_box.setToolTip(tr("Off: a new model replaces what it covers – plants standing under it and models it covers by at least "
                                       "half. The map marks them red before you click. On: everything stays and the models overlap. "
                                       "Also applies to “Row along the track”."))
        self.overlap_box.toggled.connect(self.overlap_changed)
        layout.addWidget(self.overlap_box)
        self.preview = QLabel(tr("no preview"))
        self.preview.setFixedSize(150, 150)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setStyleSheet("border: 1px solid #44566A; border-radius: 4px; background: #2F3D49;")
        layout.addWidget(self.preview, 0, Qt.AlignHCenter)
        self.details = QLabel()
        self.details.setWordWrap(True)
        self.details.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.details)
        self.remove_model_button = QPushButton(tr("Remove own model"))
        self.remove_model_button.setToolTip(tr("Delete this own model and its files from the project folder. Placed "
                                               "objects of the model stay and are reported as unknown."))
        self.remove_model_button.clicked.connect(self._remove_clicked)
        self.remove_model_button.hide()
        self.collision_box = QCheckBox(tr("Collision"))
        self.collision_box.setToolTip(tr("Cars hit a box around this model (its footprint, as wall surfaces in the "
                                         "driving physics). Applies to all objects of the model."))
        self.collision_box.toggled.connect(self._collision_toggled)
        self.collision_box.hide()
        layout.addWidget(self.collision_box)
        self.animation_box = QCheckBox(tr("Play animation"))
        self.animation_box.setToolTip(tr("The model moves in the game as animated in Blender and repeats endlessly. "
                                         "Off: it stands still in its rest pose. Applies to all objects of the model."))
        self.animation_box.toggled.connect(self._animation_toggled)
        self.animation_box.hide()
        layout.addWidget(self.animation_box)
        self.library_save_button = QPushButton(tr("Save to library"))
        self.library_save_button.setToolTip(tr("Copy this own model with its settings (collision, animation, moving "
                                               "materials) into your model library, to use it in other projects."))
        self.library_save_button.clicked.connect(self._library_save_clicked)
        self.library_save_button.hide()
        layout.addWidget(self.library_save_button)
        layout.addWidget(self.remove_model_button)
        layout.addStretch(1)
        return box

    def _library_save_clicked(self):
        eintrag = self.index.get(self.armed_model() or "")
        if eintrag and eintrag.get("quelle") == "projekt":
            self.save_to_library_requested.emit(str(eintrag.get("name", ""))[len("usr_"):])

    def _animation_toggled(self, an):
        eintrag = self.index.get(self.armed_model() or "")
        if eintrag and eintrag.get("quelle") == "projekt":
            self.animation_changed.emit(str(eintrag.get("name", ""))[len("usr_"):], bool(an))

    def _collision_toggled(self, an):
        eintrag = self.index.get(self.armed_model() or "")
        if eintrag and eintrag.get("quelle") == "projekt":
            self.collision_changed.emit(str(eintrag.get("name", ""))[len("usr_"):], bool(an))

    def _remove_clicked(self):
        eintrag = self.index.get(self.armed_model() or "")
        if eintrag and eintrag.get("quelle") == "projekt":
            self.remove_model_requested.emit(str(eintrag.get("name", ""))[len("usr_"):])

    def _scatter_box(self):
        box = QGroupBox(tr("Plant area (tool B)"))
        form = QFormLayout(box)
        form.setVerticalSpacing(3)
        self.plant_models = QLabel()                 # welche Modelle gepflanzt werden (Katalog links)
        self.plant_models.setWordWrap(True)
        form.addRow(self.plant_models)
        self.form_choice = QComboBox()
        self.form_choice.setToolTip(tr('Shape of the area to plant: a rectangle or brush strokes on the map, a band along the track or the whole infield.'))
        self.form_choice.addItem(tr("Rectangle"), "rechteck")
        self.form_choice.addItem(tr("Brush"), "pinsel")
        self.form_choice.addItem(tr("Band along the track"), "band")
        self.form_choice.addItem(tr("Infield"), "innen")
        self.form_choice.currentIndexChanged.connect(self._form_changed)
        self.radius = _spin(2, 300, 30, 5, 0, " m")
        self.radius.setToolTip(tr("Brush radius: how wide the stroke is"))
        self.radius.valueChanged.connect(lambda *_: self.settings_changed.emit())
        row = QHBoxLayout()
        row.addWidget(self.form_choice, 1)
        row.addWidget(self.radius)
        form.addRow(tr("Area"), row)
        self.density = _spin(1, 2000, 60, 10, 0, tr(" per ha"))
        self.density.setToolTip(tr("Objects per hectare (100 × 100 m); 400 is roughly one tree every 5 m"))
        form.addRow(tr("Density"), self.density)
        self.track_distance = _spin(0, 300, umgebung.STANDARD_ABSTAND_FAHRBAHN, 1, 0, " m")
        self.track_distance.setToolTip(tr("Minimum distance to the wall or outer edge of the track (road, edge bands, "
                                          "wall, pit lane); default 15 m behind the wall"))
        form.addRow(tr("Distance to track"), self.track_distance)
        self.object_distance = _spin(0, 100, 3, 0.5, 1, " m")
        self.object_distance.setToolTip(tr("Minimum distance between objects (also to existing ones)"))
        form.addRow(tr("Spacing between objects"), self.object_distance)
        row = QHBoxLayout()
        self.scale_min = _spin(umgebung.SKALA_MIN, umgebung.SKALA_MAX, 0.8, 0.1, 2)
        self.scale_max = _spin(umgebung.SKALA_MIN, umgebung.SKALA_MAX, 1.2, 0.1, 2)
        self.scale_min.setToolTip(tr('Smallest size factor of the planted objects (1 = original size).'))
        self.scale_max.setToolTip(tr('Largest size factor of the planted objects (1 = original size).'))
        row.addWidget(self.scale_min)
        row.addWidget(QLabel("–"))
        row.addWidget(self.scale_max)
        form.addRow(tr("Scale from – to"), row)
        row = QHBoxLayout()
        self.random_rotation = QCheckBox(tr("Random rotation"))
        self.random_rotation.setToolTip(tr('Turn every object by a random angle around its vertical axis.'))
        self.random_rotation.setChecked(True)
        self.seed = QSpinBox()
        self.seed.setRange(0, 999999)
        self.seed.setValue(1)
        self.seed.setToolTip(tr("Seed: the same value and settings give the same scatter"))
        self.dice = QPushButton(tr("Roll dice"))
        self.dice.setToolTip(tr("Choose a new seed (different distribution)"))
        self.dice.clicked.connect(self.roll_seed)
        form.addRow(self.random_rotation)
        row.addWidget(self.seed, 1)
        row.addWidget(self.dice)
        form.addRow(tr("Random seed"), row)
        row = QHBoxLayout()
        self.band_from = _spin(0, 30000, 0, 50, 0, " m")
        self.band_to = _spin(0, 30000, 500, 50, 0, " m")
        self.band_side = QComboBox()
        self.band_side.setToolTip(tr('Side of the track, seen in driving direction.'))
        self.band_from.setToolTip(tr('Station in metres after the start/finish line (with an up-to-date preview).'))
        self.band_to.setToolTip(tr('Station in metres after the start/finish line (with an up-to-date preview).'))
        for seite in umgebung.SEITEN:
            self.band_side.addItem(tr(umgebung.SEITEN_NAMEN[seite]), seite)
        row.addWidget(self.band_from)
        row.addWidget(QLabel("–"))
        row.addWidget(self.band_to)
        row.addWidget(self.band_side)
        self.band_row_label = QLabel(tr("Band from – to"))
        self.band_row_label.setToolTip(tr("Stations in metres after the start/finish line (with an up-to-date "
                                          "preview), side seen in driving direction"))
        form.addRow(self.band_row_label, row)
        self.band_width = _spin(5, 500, 80, 5, 0, " m")
        self.band_width.setToolTip(tr("Width of the band, starting at “Distance to track” behind the wall"))
        self.band_width_label = QLabel(tr("Band width"))
        form.addRow(self.band_width_label, self.band_width)
        self.plant_now = QPushButton(tr("Plant now"))
        self.plant_now.setToolTip(tr("Plants the band or the infield with the models chosen in the catalogue "
                                     "(one undo step, one group)"))
        self.plant_now.clicked.connect(self.plant_now_requested)
        form.addRow(self.plant_now)
        self.group_name = QLineEdit()
        self.group_name.setPlaceholderText(tr("Scatter 1, Scatter 2 …"))
        self.group_name.setToolTip(tr("Group name: a scatter can be selected and deleted together"))
        form.addRow(tr("Group"), self.group_name)
        self._form_changed()
        return box

    def _row_box(self):
        """Reihe entlang der Strecke (20.11.2026): Tribünen, Zäune, Fahnen in gleichem Abstand, ausgerichtet."""
        box = QGroupBox(tr("Row along the track"))
        form = QFormLayout(box)
        form.setVerticalSpacing(3)
        self.row_model = QLabel()                    # welches Modell gereiht wird (Katalog links)
        self.row_model.setWordWrap(True)
        form.addRow(self.row_model)
        row = QHBoxLayout()
        self.row_from = _spin(0, 30000, 0, 50, 0, " m")
        self.row_to = _spin(0, 30000, 200, 50, 0, " m")
        self.row_from.setToolTip(tr('Station in metres after the start/finish line (with an up-to-date preview).'))
        self.row_to.setToolTip(tr('Station in metres after the start/finish line (with an up-to-date preview).'))
        row.addWidget(self.row_from)
        row.addWidget(QLabel("–"))
        row.addWidget(self.row_to)
        label = QLabel(tr("From – to"))
        label.setToolTip(tr("Stations in metres after the start/finish line (with an up-to-date preview)"))
        form.addRow(label, row)
        self.row_step = _spin(1, 2000, 50, 5, 1, " m")
        self.row_step.setToolTip(tr("Distance between two objects along the track"))
        self._schritt_auto = self.row_step.value()
        form.addRow(tr("Every"), self.row_step)
        self.row_side = QComboBox()
        self.row_side.setToolTip(tr('Side of the track, seen in driving direction.'))
        for seite in umgebung.SEITEN:
            self.row_side.addItem(tr(umgebung.SEITEN_NAMEN[seite]), seite)
        form.addRow(tr("Side"), self.row_side)
        self.row_distance = _spin(-100, 500, 15, 1, 1, " m")
        self.row_distance.setToolTip(tr("Distance behind the wall (with preview), otherwise from the centreline"))
        form.addRow(tr("Behind the wall"), self.row_distance)
        self.row_orientation = QComboBox()
        self.row_orientation.setToolTip(tr('How the objects of the row face: front towards the track or in driving direction.'))
        for art in umgebung.AUSRICHTUNGEN:
            self.row_orientation.addItem(tr(umgebung.AUSRICHTUNG_NAMEN[art]), art)
        form.addRow(tr("Orientation"), self.row_orientation)
        self.row_button = QPushButton(tr("Place row"))
        self.row_button.setToolTip(tr("Places the first model chosen in the catalogue along the track "
                                      "(one undo step, one group)"))
        self.row_button.clicked.connect(lambda: self.row_requested.emit(self.row_settings()))
        form.addRow(self.row_button)
        return box

    def row_settings(self):
        return {"von_s": self.row_from.value(), "bis_s": self.row_to.value(), "schritt_m": self.row_step.value(),
                "seite": self.row_side.currentData(), "abstand_m": self.row_distance.value(),
                "ausrichtung": self.row_orientation.currentData(), "gruppe": self.group_name.text().strip()}

    def _terrain_box(self):
        box = QGroupBox(tr("Terrain"))
        layout = QVBoxLayout(box)
        row = QHBoxLayout()
        self.hill_button = QPushButton(tr("Place hill"))
        self.hill_button.setCheckable(True)
        self.hill_button.setToolTip(tr("Hill or hollow in the ground surface of the track area: visible and drivable. "
                                       "The build flattens it towards the track (30 m + 40 m transition)."))
        self.mountain_button = QPushButton(tr("Place mountain"))
        self.mountain_button.setCheckable(True)
        self.mountain_button.setToolTip(tr("Mountain in the outer terrain outside the track area: scenery on the "
                                           "horizon only, no driving physics. Zoom out to place it."))
        self.hill_button.toggled.connect(lambda on: self._arm("huegel", on))
        self.mountain_button.toggled.connect(lambda on: self._arm("berge", on))
        row.addWidget(self.hill_button)
        row.addWidget(self.mountain_button)
        layout.addLayout(row)
        self.terrain_fields = QWidget()               # Höhe, Radius, Löschen: nur mit Form oder bereitem Knopf
        felder = QVBoxLayout(self.terrain_fields)
        felder.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        form.setVerticalSpacing(3)
        self.terrain_height = _spin(-60, 2000, 40, 10, 0, " m")
        self.terrain_height.setToolTip(tr("Height at the centre; negative = hollow (hills only)"))
        self.terrain_radius = _spin(30, 5000, 200, 10, 0, " m")
        self.terrain_radius.setToolTip(tr("Radius of the shape; the edge fades out smoothly (cosine bell)"))
        form.addRow(tr("Height"), self.terrain_height)
        form.addRow(tr("Radius"), self.terrain_radius)
        felder.addLayout(form)
        self.terrain_height.valueChanged.connect(lambda v: self._terrain_send("hoehe_m", v))
        self.terrain_radius.valueChanged.connect(lambda v: self._terrain_send("radius_m", v))
        self.terrain_text = QLabel()
        self.terrain_text.setWordWrap(True)
        layout.addWidget(self.terrain_text)
        self.terrain_delete = QPushButton(tr("Delete shape"))
        self.terrain_delete.setToolTip(tr("Remove the selected hill/mountain (Del)"))
        self.terrain_delete.clicked.connect(self.terrain_delete_requested)
        felder.addWidget(self.terrain_delete)
        layout.addWidget(self.terrain_fields)
        # G3: Geländepinsel auf der Höhenkarte
        self.brush_button = QPushButton(tr("Terrain brush"))
        self.brush_button.setCheckable(True)
        self.brush_button.setToolTip(tr("Paint the ground of the track area with the mouse button held: raise, lower, "
                                        "smooth or flatten. Near the track (10 m + 40 m) the build keeps the height of "
                                        "the track. One stroke is one undo step."))
        self.brush_button.toggled.connect(self._brush_toggled)
        layout.insertWidget(1, self.brush_button)       # fester Platz: direkt unter den Knöpfen, vor allem, was ein- und ausblendet
        self.brush_fields = QWidget()
        bform = QFormLayout(self.brush_fields)
        bform.setContentsMargins(0, 0, 0, 0)
        bform.setVerticalSpacing(3)
        self.brush_mode = QComboBox()
        for key, text in (("heben", tr("Raise")), ("senken", tr("Lower")), ("glaetten", tr("Smooth")),
                          ("ebnen", tr("Flatten")), ("loeschen", tr("Erase"))):
            self.brush_mode.addItem(text, key)
        self.brush_mode.setToolTip(tr("Flatten levels to the height where the stroke starts; Erase returns the ground "
                                      "to the generated height."))
        self.brush_radius = _spin(10, 400, 60, 10, 0, " m")
        self.brush_radius.setToolTip(tr("Radius of the brush; the edge fades out smoothly"))
        self.brush_strength = _spin(0.1, 20, 1.0, 0.5, 1, " m")
        self.brush_strength.setToolTip(tr("Height change per dab at the centre (Raise/Lower)"))
        bform.addRow(tr("Brush"), self.brush_mode)
        bform.addRow(tr("Radius"), self.brush_radius)
        bform.addRow(tr("Strength"), self.brush_strength)
        for w in (self.brush_mode,):
            w.currentIndexChanged.connect(self._brush_send)
        for w in (self.brush_radius, self.brush_strength):
            w.valueChanged.connect(self._brush_send)
        self.map_remove_button = QPushButton(tr("Remove height map"))
        self.map_remove_button.setToolTip(tr("Delete all painted or imported terrain heights (Ctrl+Z undoes)"))
        self.map_remove_button.clicked.connect(self.terrain_map_remove_requested)
        bform.addRow("", self.map_remove_button)
        self.brush_fields.setVisible(False)
        layout.addWidget(self.brush_fields)
        layout.addStretch(1)
        self._terrain_form = None
        return box

    def brush_values(self):
        """Werte des Geländepinsels oder None, wenn er nicht aktiv ist."""
        if not self.brush_button.isChecked():
            return None
        return {"art": self.brush_mode.currentData(), "radius_m": self.brush_radius.value(),
                "staerke_m": self.brush_strength.value()}

    def _brush_toggled(self, on):
        self.brush_fields.setVisible(on)
        if on and not self._loading:
            self.disarm_terrain()
            self.disarm_models()
        self._brush_send()

    def _brush_send(self, *_args):
        if not self._loading:
            self.terrain_brush_changed.emit(self.brush_values())

    def disarm_brush(self):
        self._loading = True
        self.brush_button.setChecked(False)
        self.brush_fields.setVisible(False)
        self._loading = False

    def _set_terrain_range(self, art):
        grenzen = umgebung.FORM_GRENZEN[art]
        for box, feld in ((self.terrain_height, "hoehe_m"), (self.terrain_radius, "radius_m")):
            box.blockSignals(True)
            box.setRange(*grenzen[feld])
            box.blockSignals(False)

    def _arm(self, art, on):
        if self._loading:
            return
        andere = self.mountain_button if art == "huegel" else self.hill_button
        if on:
            self.disarm_brush()
            self.terrain_brush_changed.emit(None)
            self._loading = True
            andere.setChecked(False)
            self._set_terrain_range(art)
            for box, feld in ((self.terrain_height, "hoehe_m"), (self.terrain_radius, "radius_m")):
                box.setValue(umgebung.FORM_STANDARD[art][feld])
            self._loading = False
            self.disarm_models()
            self.terrain_armed.emit(art)
        elif not andere.isChecked():
            self.terrain_armed.emit(None)
        self._terrain_felder_zeigen()

    def _terrain_felder_zeigen(self):
        """Höhe/Radius gelten für den gewählten oder den nächsten gesetzten Hügel/Berg: nur dann zeigen (UX L12)."""
        self.terrain_fields.setVisible(self._terrain_form is not None or self.armed_terrain() is not None)

    def armed_terrain(self):
        return "huegel" if self.hill_button.isChecked() else "berge" if self.mountain_button.isChecked() else None

    def disarm_terrain(self):
        self._loading = True
        self.hill_button.setChecked(False)
        self.mountain_button.setChecked(False)
        self._loading = False
        self._terrain_felder_zeigen()

    def terrain_values(self):
        return {"hoehe_m": self.terrain_height.value(), "radius_m": self.terrain_radius.value()}

    def _terrain_send(self, feld, wert):
        if not self._loading and self._terrain_form is not None:
            self.terrain_values_changed.emit({feld: wert})

    def show_terrain(self, art, form, problem=None, editierbar=True):
        """Gewählten Hügel/Berg anzeigen (``form`` None: Werte gelten für den nächsten gesetzten)."""
        self._loading = True
        try:
            self._terrain_form = form["id"] if form else None
            self.terrain_delete.setEnabled(form is not None and editierbar)
            for widget in (self.hill_button, self.mountain_button):
                widget.setEnabled(editierbar)
            self._terrain_felder_zeigen()
            if form is None:
                self.terrain_text.setText(tr("Hills lie inside the track area (visible and drivable), mountains "
                                             "outside (scenery only). Press a button, then click on the map."))
                return
            self._set_terrain_range(art)
            self.terrain_height.setValue(form["hoehe_m"])
            self.terrain_radius.setValue(form["radius_m"])
            text = tr("{name} “{id}” · X {x} · Z {z}", name=tr(umgebung.FORM_NAMEN[art]), id=form["id"],
                      x=zahl(form["x"], 0), z=zahl(form["z"], 0))
            if problem:
                text += "\n⚠ " + tr(problem)
            self.terrain_text.setText(text)
        finally:
            self._loading = False

    def _selection_box(self):
        box = QGroupBox(tr("Environment · selection"))
        layout = QVBoxLayout(box)
        self.selection_text = QLabel()
        self.selection_text.setWordWrap(True)
        layout.addWidget(self.selection_text)
        # Felder und Knöpfe der Auswahl: ohne Auswahl ausgeblendet statt 13 grauer Felder (UX L12, 2.12.2026)
        self.selection_details = QWidget()
        details = QVBoxLayout(self.selection_details)
        details.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        form.setVerticalSpacing(3)
        self.height_box = _spin(umgebung.HOEHE_MIN, umgebung.HOEHE_MAX, 0, 0.5, 2, " m")
        self.height_box.setToolTip(tr(("Distance of the base point above the terrain (the build determines the "
                                       "terrain height itself)")))
        self.rotation_box = _spin(0, 360, 0, 15, 1, "°")
        self.rotation_box.setWrapping(True)
        self.rotation_box.setToolTip(tr(("Rotation about the vertical axis, anticlockwise on the map. The arrow on "
                                         "the map shows the front. Mouse: round handle at the arrow, R/Shift+R or "
                                         "Ctrl+wheel")))
        self.ground_box = QComboBox()
        for modus in umgebung.BODEN_MODI:
            self.ground_box.addItem(tr(umgebung.BODEN_NAMEN[modus]), modus)
        self.ground_box.setToolTip(tr(("How the build puts the object on the ground. Automatic: the footprint stands "
                                       "on the lowest ground point below it (nothing floats on slopes) and models "
                                       "whose geometry starts above their origin, e.g. big screens, are lowered onto "
                                       "the ground. Model origin: the origin of the model stands on the ground (as in older "
                                       "projects).")) + " " + tr(
            "Foundation: the build levels the ground under the object to its highest point (objects on slopes).") + " " + tr(
            "Fixed height: the value under Height is the height itself, measured like the heights of the track; the ground "
            "below does not matter (imported scenery, floating objects)."))
        self.ground_box.activated.connect(lambda _i: self._send("boden", self.ground_box.currentData()))
        self.scale_box = _spin(umgebung.SKALA_MIN, umgebung.SKALA_MAX, 1, 0.1, 2)
        self.scale_box.setToolTip(tr('Size factor of the selected objects (1 = original size).'))
        self.span_box = QCheckBox(tr("Over the track"))
        self.span_box.setToolTip(tr("The object stands over the road on purpose (gate, bridge, banner): the check "
                                    "no longer reports it as standing on the road"))
        self.span_box.toggled.connect(lambda on: self._send("ueber_fahrbahn", bool(on)))
        self.group = QLineEdit()
        self.group.setToolTip(tr("Group (scatter); empty = none"))
        form.addRow(tr("Height above ground"), self.height_box)
        form.addRow(tr("Rotation"), self.rotation_box)
        form.addRow(tr("Ground"), self.ground_box)
        form.addRow(tr("Object scale"), self.scale_box)
        form.addRow("", self.span_box)
        form.addRow(tr("Group"), self.group)
        details.addLayout(form)
        self.front_text = QLabel()
        self.front_text.setWordWrap(True)
        details.addWidget(self.front_text)
        front = QGridLayout()
        self.face_button = QPushButton(tr("Face the track"))
        self.face_button.setToolTip(tr("Turn the selected objects so that their front faces the nearest point of the "
                                       "centreline (T)"))
        self.face_button.clicked.connect(self.face_track_requested)
        self.front_turn = QPushButton(tr("Front +90°"))
        self.front_turn.setToolTip(tr(("The arrow does not point at the front of this model? Turn the front by 90° for "
                                       "this model type (stored in umgebung.json, all objects of the model follow)")))
        self.front_turn.clicked.connect(lambda: self.front_turn_requested.emit(90.0))
        self.front_reset = QPushButton(tr("Reset front"))
        self.front_reset.setToolTip(tr("Use the front from the catalogue again for this model type"))
        self.front_reset.clicked.connect(self.front_reset_requested)
        front.addWidget(self.face_button, 0, 0, 1, 2)
        front.addWidget(self.front_turn, 1, 0)
        front.addWidget(self.front_reset, 1, 1)
        details.addLayout(front)
        self.height_box.editingFinished.connect(lambda: self._send("hoehe_m", self.height_box.value()))
        self.rotation_box.editingFinished.connect(lambda: self._send("drehung_grad", self.rotation_box.value()))
        self.scale_box.editingFinished.connect(lambda: self._send("skala", self.scale_box.value()))
        self.group.editingFinished.connect(lambda: self._send("gruppe", umgebung.gruppe_gespeichert(self.group.text().strip())))
        buttons = QGridLayout()
        self.group_button = QPushButton(tr("Select group"))
        self.group_button.setToolTip(tr('Select all objects of the same group (e.g. one scatter).'))
        self.group_button.clicked.connect(self.select_group_requested)
        self.group_delete = QPushButton(tr("Delete group"))
        self.group_delete.setToolTip(tr('Delete all objects of the same group · Ctrl+Z undoes.'))
        self.group_delete.clicked.connect(self.delete_group_requested)
        self.delete_button = QPushButton(tr("Delete"))
        self.delete_button.setToolTip(tr("Remove the selected objects (Del)"))
        self.delete_button.clicked.connect(self.delete_requested)
        buttons.addWidget(self.group_button, 0, 0)
        buttons.addWidget(self.group_delete, 0, 1)
        buttons.addWidget(self.delete_button, 1, 0, 1, 2)
        details.addLayout(buttons)
        layout.addWidget(self.selection_details)
        self.ground_cover = QCheckBox(tr("Ground cover (grass/weeds)"))
        self.ground_cover.setToolTip(tr("Off: the build clears the ground cover as before. On: grass and weeds of the "
                                        "base package are kept. New environment files start with “on”."))
        self.ground_cover.toggled.connect(lambda on: None if self._loading else self.ground_cover_toggled.emit(on))
        layout.addWidget(self.ground_cover)
        self.count_label = QLabel()
        layout.addWidget(self.count_label)
        layout.addStretch(1)
        return box

    # ------------------------------------------------------------------ Katalog
    def set_catalog(self, katalog, text=None):
        """Katalog setzen (None = nicht geladen); ``text`` ist die Statuszeile darunter."""
        self.models = list((katalog or {}).get("modelle", []))
        self.index = umgebung.katalog_index(katalog)
        self._suchtexte = None
        self.list_state = "" if katalog else text or tr("Catalogue not loaded yet")
        self._quellen_fuellen()
        self.fill_list()
        self.status.setText(text if text is not None else
                            tr("{anzahl} models in the catalogue", anzahl=zahl(len(self.models), 0)) if katalog else
                            tr("Catalogue not loaded yet"))

    def _quellen_fuellen(self):
        """Herkunftsfilter: alle, gemeinsame Spielobjekte, je Spielstrecke mit eigenen Objekten (Auswahl bleibt)."""
        alt = self.source.currentData()
        strecken = sorted({m["strecke"] for m in self.models if m.get("strecke") and not m.get("begleiter_von")},
                          key=streckenname)
        self.source.blockSignals(True)
        self.source.clear()
        self.source.addItem(tr("All sources"), None)
        if strecken:
            self.source.addItem(tr("Shared game objects"), GEMEINSAM)
            for code in strecken:
                self.source.addItem(tr("Track: {track}", track=streckenname(code)), code)
        i = self.source.findData(alt)
        self.source.setCurrentIndex(max(i, 0))
        self.source.setVisible(bool(strecken))
        self.source.blockSignals(False)

    def fill_list(self, *_args):
        key = self.category.currentData()
        herkunft = self.source.currentData()
        passend = None
        if self.search.text().strip():
            passend = {t.modell for t in suchwoerter.treffer(self.search.text(), self._suchtext_liste())}
        keep = {i.data(Qt.UserRole) for i in self.list.selectedItems()}
        self.list.blockSignals(True)
        self.list.clear()
        shown = 0
        for m in sorted(self.models, key=lambda m: m.get("quelle") != "projekt"):    # eigene Modelle oben (UX U1)
            if key == EIGENE:
                if m.get("quelle") != "projekt":
                    continue
            elif key and umgebung.kategorie(m) != key:
                continue
            if m.get("begleiter_von"):           # Fenster/Schilder kommen mit ihrem Gebäude (A2)
                continue
            if herkunft == GEMEINSAM and (m.get("strecke") or m.get("quelle") == "projekt"):
                continue
            if herkunft not in (None, GEMEINSAM) and m.get("strecke") != herkunft:
                continue
            if passend is not None and m["modell"] not in passend:
                continue
            size = m.get("groesse_m") or [0, 0, 0]
            eigen = m.get("quelle") == "projekt"
            item = QListWidgetItem(f"{anzeigename(m)}   ·   " + (tr("own model") + "   ·   " if eigen else "") +
                                   f"{zahl(size[0], 0)} × {zahl(size[2], 0)} × {zahl(size[1], 0)} m")
            item.setData(Qt.UserRole, m["modell"])
            item.setIcon(self._icon(umgebung.kategorie(m)))
            item.setToolTip(f"{m.get('name') if eigen else m['modell']}\n"
                            f"{tr(umgebung.KATEGORIE_NAMEN.get(umgebung.kategorie(m), 'Sonstiges'))}")
            self.list.addItem(item)
            if m["modell"] in keep:
                item.setSelected(True)
            shown += 1
            if shown >= 4000:
                break
        self.list.blockSignals(False)
        self.list.setIconSize(QSize(12, 12))
        self._list_note_zeigen()
        self._auswahl_anzeigen()

    def _suchtext_liste(self):
        """Suchtexte aller Modelle, einmal je Katalog (die Suche läuft bei jedem Tastendruck)."""
        if self._suchtexte is None:
            self._suchtexte = []
            for m in self.models:
                art = umgebung.kategorie(m)
                t = suchwoerter.Suchtext((m.get("name"), m.get("familie"), m.get("modell"), anzeigename(m),
                                          tr(umgebung.KATEGORIE_NAMEN.get(art, "Sonstiges")),
                                          streckenname(m["strecke"]) if m.get("strecke") else "",
                                          str(m.get("strecke") or "").replace("_", " ")),        # auch der englische Name im Spiel
                                         m.get("name") or umgebung.kurzname(m.get("modell", "")), art)
                t.modell = m["modell"]
                self._suchtexte.append(t)
        return self._suchtexte

    def show_loading(self, text):
        """Katalog wird geladen: groß in der Liste statt klein darunter, wo es außerhalb des Bilds lag (Befund 13)."""
        self.status.setText(text)
        self.list_state = text
        self._load_share = None
        self._list_note_zeigen()

    def show_progress(self, share, rest=""):
        """Anteil (0 bis 1) des laufenden Einlesens als Balken unter dem Hinweis; ``rest``: „about 0:20 left“."""
        self._load_share = share
        self.load_bar.setValue(int(round(100 * share)))
        self.load_bar.setFormat("%p %" + (" · " + rest if rest else ""))
        self._list_note_zeigen()

    def _list_note_zeigen(self):
        """Leere Liste erklärt sich: lädt, nicht geladen oder keine Treffer (mit Rückweg)."""
        text = ""
        if not self.list.count():
            text = html.escape(self.list_state).replace("\n", "<br>")
            if self.models:
                suche = self.search.text().strip()
                text = html.escape(tr("No model matches “{suche}”.", suche=suche) if suche else tr("No model in this selection."))
                text += '<br><a href="#alle" style="color:#8FB8E0">%s</a>' % html.escape(tr("Show all models"))
        self.list_note.setText(text)
        self.list_note.setVisible(bool(text))
        feld = self.list.viewport().rect().adjusted(12, 12, -12, -12)
        self.list_note.setGeometry(feld)
        laeuft = bool(text) and not self.models and self._load_share is not None
        if laeuft:
            unten = self.list_note.heightForWidth(feld.width())
            self.load_bar.setGeometry(feld.left(), feld.top() + max(unten, 20) + 8, feld.width(), 20)
        self.load_bar.setVisible(laeuft)

    def _alle_modelle(self, *_):
        """Suche und Filter zurücksetzen."""
        for feld in (self.search, self.category, self.source):
            feld.blockSignals(True)
        self.search.clear()
        self.category.setCurrentIndex(0)
        self.source.setCurrentIndex(0)
        for feld in (self.search, self.category, self.source):
            feld.blockSignals(False)
        self.fill_list()

    def eventFilter(self, obj, event):
        liste = getattr(self, "list", None)                   # Qt ruft den Filter schon beim Aufbau auf
        if liste is not None and event.type() == QEvent.Resize and obj is liste.viewport():
            self._list_note_zeigen()
        return super().eventFilter(obj, event)

    def _auswahl_anzeigen(self):
        """In „Bepflanzen“ und „Reihe“ nennen, welche Modelle aus dem Katalog verwendet werden."""
        namen = [anzeigename(self.index.get(m) or {"modell": m}) for m in self.chosen_models()]
        if not namen:
            self.plant_models.setText(tr("Choose one or more models in the catalogue on the left (Ctrl/Shift: several)."))
            self.row_model.setText(tr("Choose a model in the catalogue on the left."))
            return
        self.plant_models.setText(tr("Plants: {liste}", liste=", ".join(namen[:6]) + (" …" if len(namen) > 6 else "")))
        self.row_model.setText(tr("Places: {name}", name=namen[0]))
        self._reihe_vorschlagen(self.chosen_models()[0])

    def _reihe_vorschlagen(self, modell):
        """Abstand der Reihe mindestens so groß wie das Modell breit ist (plus 1 m): 50 m bei einer 76 m breiten Tribüne ließ die
        Modelle ineinander stecken (Erstnutzer-Test, Befund 10)."""
        eintrag = self.index.get(modell) or {}
        vorne = umgebung.vorderseite(modell, self.index)[0]
        breite = umgebung.reihen_breite(eintrag, vorne, self.row_orientation.currentData() or "strecke")
        if self.row_step.value() == self._schritt_auto:                      # nicht von Hand geändert
            self._schritt_auto = max(50.0, float(math.ceil(breite + 1.0)))
            self.row_step.setValue(self._schritt_auto)

    def show_tool_tab(self, mode):
        """Unterreiter passend zum Werkzeug: Platzieren → Modell, Bepflanzen → Bepflanzen."""
        index = {"umgebung": 0, "streuen": 1}.get(mode)
        if index is not None:
            self.tool_tabs.setCurrentIndex(index)

    def _icon(self, kategorie):
        if kategorie not in self._icons:
            self._icons[kategorie] = _kreis(umgebung.KATEGORIE_FARBEN.get(kategorie, umgebung.UNBEKANNT_FARBE))
        return self._icons[kategorie]

    def chosen_models(self):
        """Gewählte Modelle (Mischung für das Bepflanzen); leer, wenn nichts gewählt ist."""
        return [i.data(Qt.UserRole) for i in self.list.selectedItems()]

    def armed_model(self):
        item = self.list.currentItem()
        return item.data(Qt.UserRole) if item is not None and item.isSelected() else None

    def disarm(self):
        """Auswahl im Katalog, Geländeknöpfe und Geländepinsel aufheben (Esc auf der Karte)."""
        self.disarm_terrain()
        self.disarm_models()
        self.disarm_brush()

    def disarm_models(self):
        self.list.blockSignals(True)
        self.list.clearSelection()
        self.list.setCurrentItem(None)
        self.list.blockSignals(False)
        self._show_details(None)
        self._auswahl_anzeigen()

    def keep_plants(self) -> bool:
        """Beim Wechsel zu „Plant“ nur Pflanzen gewählt lassen: Eine zuletzt platzierte Tribüne wäre sonst flächig gesetzt worden
        (Erstnutzer-Test, Befund 30). Andere Modelle lassen sich danach bewusst wählen. True, wenn nichts mehr gewählt ist."""
        modelle = self.chosen_models()
        pflanzen = [m for m in modelle if (self.index.get(m) or {}).get("kategorie") in ("baum", "busch", "palme")
                    or (self.index.get(m) or {}).get("quelle") == "projekt"]
        if len(pflanzen) < len(modelle):
            self.disarm_models()
            self.model_chosen.emit(None)
            if pflanzen:
                self.select_models(pflanzen)
        return bool(modelle) and not pflanzen

    def select_models(self, modelle):
        """Modelle im Katalog wählen (für Tests und Sprünge); meldet wie eine Bedienung."""
        wanted = set(modelle)
        self.list.clearSelection()
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.data(Qt.UserRole) in wanted:
                self.list.setCurrentItem(item)      # zuerst: die Meldung der Auswahl liest das aktuelle Element
                item.setSelected(True)

    def _list_changed(self):
        modell = self.armed_model()
        if modell and self.armed_terrain():
            self.disarm_terrain()
            self.terrain_armed.emit(None)
        self._show_details(modell)
        self._auswahl_anzeigen()
        self.model_chosen.emit(modell)
        if modell:
            self.preview_timer.start()

    def _show_details(self, modell):
        eintrag = self.index.get(modell) if modell else None
        self.details.setToolTip("")
        self.remove_model_button.setVisible(bool(eintrag) and eintrag.get("quelle") == "projekt")
        self.library_save_button.setVisible(bool(eintrag) and eintrag.get("quelle") == "projekt")
        self.collision_box.setVisible(bool(eintrag) and eintrag.get("quelle") == "projekt" and "kollision" in eintrag)
        self.collision_box.blockSignals(True)
        self.collision_box.setChecked(bool(eintrag) and eintrag.get("kollision") == "quader")
        self.collision_box.blockSignals(False)
        self.animation_box.setVisible(bool(eintrag) and eintrag.get("quelle") == "projekt" and bool(eintrag.get("animiert")))
        self.animation_box.blockSignals(True)
        self.animation_box.setChecked(bool(eintrag) and bool(eintrag.get("animation")))
        self.animation_box.blockSignals(False)
        if not eintrag:
            self.details.setText(tr("No model chosen.") if not modell else
                                 tr("{modell}\nNot in the catalogue.", modell=umgebung.kurzname(modell)))
            self.preview.setPixmap(QPixmap())
            self.preview.setText(tr("no preview"))
            return
        size = eintrag.get("groesse_m") or [0, 0, 0]
        lines = [f"<b>{anzeigename(eintrag)}</b>",
                 tr(umgebung.KATEGORIE_NAMEN.get(umgebung.kategorie(eintrag), "Sonstiges")) + (f" · {eintrag['familie']}" if eintrag.get("familie") else ""),
                 tr("Size {x} × {z} × {y} m (width × depth × height)", x=zahl(size[0], 1), z=zahl(size[2], 1), y=zahl(size[1], 1)),
                 tr("Radius on the map {radius} m", radius=zahl(eintrag.get("radius_m") or 0, 1))]
        if eintrag.get("quelle") == "projekt":
            lines.append(tr("Own model from this project ({datei})", datei=eintrag.get("datei", "")))
            if eintrag.get("dreiecke") is not None:
                lines.append(tr("{anzahl} triangles", anzahl=zahl(eintrag["dreiecke"], 0)))
            effekte = eintrag.get("effekte") or {}
            if effekte:
                namen = {"wasser": tr("water"), "lauftext": tr("scrolling light"), "fahne": tr("waving flag")}
                lines.append(tr("Moving materials: {liste}", liste=", ".join(
                    "%s (%s)" % (m, namen.get(a, a)) for m, a in effekte.items())))
            info = eintrag.get("animation_info") or {}
            if info:
                lines.append(tr("Animation {name}: {laenge} s, {teile} moving parts", name=info.get("name", ""),
                                laenge=zahl(info.get("laenge_s") or 0, 1), teile=info.get("knoten", 0)))
            lines += ["⚠ " + meldung(h) for h in (eintrag.get("hinweise") or [])[:4]]
        else:
            quelle = str(eintrag.get("quelle") or "")
            teile = quelle.replace("\\", "/").split("/")
            if eintrag.get("strecke"):                  # A2: streckeneigenes Objekt
                lines.append(tr("Object of the game track {track}", track=streckenname(eintrag["strecke"])))
                if eintrag.get("begleiter"):
                    lines.append(trn(len(eintrag["begleiter"]), "comes with {n} attached model (windows, signs …)",
                                     "comes with {n} attached models (windows, signs …)"))
            elif len(teile) > 2 and teile[0] == "tracks":  # UX T12: Strecke statt ERP-Pfad, Kennung und Pfad im Tooltip
                lines.append(tr("From the game files ({track})", track=teile[1].replace("_", " ").title()))
            if quelle:
                self.details.setToolTip(umgebung.kurzname(modell) + "\n" + tr("Source: {quelle}", quelle=quelle))
            lines.append(tr("already in the base package") if eintrag.get("im_traeger") else tr(("copied from the game during "
                                                                                          "the build")))
        self.details.setText("<br>".join(lines))
        self.preview.setPixmap(QPixmap())
        self.preview.setText(tr("Creating preview …"))

    def _request_preview(self):
        modell = self.armed_model()
        if modell:
            self.preview_requested.emit(modell)

    def set_preview(self, modell, pfad):
        """Silhouette anzeigen, wenn sie noch zum gewählten Modell gehört (``pfad`` None = nicht verfügbar)."""
        if modell != self.armed_model():
            return
        pixmap = QPixmap(str(pfad)) if pfad else QPixmap()
        if pixmap.isNull():
            self.preview.setPixmap(QPixmap())
            self.preview.setText(tr("no preview"))
        else:
            self.preview.setPixmap(pixmap.scaled(self.preview.size() - QSize(4, 4), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    # ------------------------------------------------------------------ Bepflanzen
    def _form_changed(self, *_args):
        form = self.form_choice.currentData()
        self.radius.setEnabled(form == "pinsel")
        for widget in (self.band_from, self.band_to, self.band_side, self.band_width, self.band_row_label,
                       self.band_width_label):
            widget.setEnabled(form == "band")
        self.plant_now.setEnabled(form in ("band", "innen"))
        self.settings_changed.emit()

    def roll_seed(self):
        import random
        self.seed.setValue(random.randint(0, 999999))

    def scatter_settings(self):
        return {"form": self.form_choice.currentData(), "radius": self.radius.value(), "dichte": self.density.value(),
                "abstand_fahrbahn": self.track_distance.value(), "abstand_objekte": self.object_distance.value(),
                "skala": (self.scale_min.value(), self.scale_max.value()), "drehung_zufall": self.random_rotation.isChecked(),
                "seed": self.seed.value(), "gruppe": self.group_name.text().strip(),
                "band_von": self.band_from.value(), "band_bis": self.band_to.value(),
                "band_seite": self.band_side.currentData(), "band_breite": self.band_width.value()}

    # ------------------------------------------------------------------ Auswahl
    def show_selection(self, objekte, index, anzahl=0, bodenbewuchs=None, editierbar=True, korrekturen=None):
        """Eigenschaften der gewählten Objekte anzeigen (``objekte``: Liste; bei mehreren gelten die Werte des ersten)."""
        self._loading = True
        try:
            first = objekte[0] if objekte else None
            for widget in (self.height_box, self.rotation_box, self.scale_box, self.group, self.delete_button,
                           self.ground_box, self.face_button, self.front_turn, self.span_box):
                widget.setEnabled(first is not None and editierbar)
            korrekturen = korrekturen or {}
            self.front_reset.setEnabled(bool(first and editierbar and first["modell"] in korrekturen))
            if first is None:
                self.front_text.setText("")
            else:
                grad, quelle = umgebung.vorderseite(first["modell"], index, korrekturen)
                welt = umgebung.vorne_welt(first, index, korrekturen)
                self.front_text.setText(tr("Front: {richtung}° on the map ({quelle})", richtung=zahl(welt, 0),
                                           quelle=tr(umgebung.VORNE_QUELLEN[quelle])))
                i = self.ground_box.findData(first.get("boden", "auto"))
                self.ground_box.setCurrentIndex(max(i, 0))
            self.selection_details.setVisible(first is not None)
            if first is None:
                self.selection_text.setText(tr("Nothing selected · click an object with Place (U); if a model is chosen, press Esc first."))
                self.group.setText("")
            else:
                name = umgebung.kurzname(first["modell"])
                self.selection_text.setText(name if len(objekte) == 1 else
                                            tr("{anzahl} objects · values of the first: {name}", anzahl=len(objekte), name=name))
                self.height_box.setValue(first.get("hoehe_m", 0.0))
                self.rotation_box.setValue(first.get("drehung_grad", 0.0))
                self.scale_box.setValue(first.get("skala", 1.0))
                self.span_box.setChecked(bool(first.get("ueber_fahrbahn")))
                self.group.setText(umgebung.gruppe_anzeige(first.get("gruppe", "")))
            has_group = bool(first and first.get("gruppe"))
            self.group_button.setEnabled(has_group)
            self.group_delete.setEnabled(has_group and editierbar)
            self.ground_cover.setChecked(bool(bodenbewuchs))
            self.ground_cover.setEnabled(editierbar)
            self.count_label.setText(tr("{anzahl} objects in the environment", anzahl=zahl(anzahl, 0)))
        finally:
            self._loading = False

    def _send(self, feld, wert):
        if not self._loading:
            self.properties_requested.emit({feld: wert})
