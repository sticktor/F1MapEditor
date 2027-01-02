"""Ein- und Ausblenden aller Funktionen: Kartenebenen, Bereiche, Reiter, Automatiken (Menü Ansicht, Dialog).

Jede Funktion hat einen Schlüssel, eine Gruppe, eine Beschriftung, einen Tooltip und einen Standard. Der Zustand wird
in den Benutzereinstellungen gespeichert (``QSettings``: ``ansicht/<schlüssel>``) und beim Start wiederhergestellt.
"""

from PySide6.QtCore import QSettings, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QGridLayout, QGroupBox, QLabel, QPushButton,
                               QVBoxLayout)

from .i18n import N_, SPRACHEN, STANDARD, tr
from .ux import help_key

#: (Schlüssel, Gruppe, Beschriftung, Tooltip, Standard)
FEATURES = [
    ("raster", N_("Map layers"), N_("Grid"), N_("Guide lines; spacing see scale bottom right"), True),
    ("original", N_("Map layers"), N_("Original track"),
     N_("Surfaces, buildings, stands, barriers and trees of the game track in the base package, as long as the build keeps the "
        "original"), True),
    ("raender", N_("Map layers"), N_("Track edges"), N_("Computed kerbs, grass and gravel strips"), True),
    ("richtung", N_("Map layers"), N_("Driving direction"), N_("Arrows in driving direction"), True),
    ("spielbereich", N_("Map layers"), N_("Play area ±1024 m"), N_(("The track must lie completely inside this "
                                                                         "frame")), True),
    ("zonen", N_("Map layers"), N_("DRS / Straight Mode"), N_("Zones on the track"), True),
    ("kameras", N_("Map layers"), N_("Cameras (replays)"),
     N_("Trigger zones across the track and the base package's replay cameras, as the build moves them to this track; "
        "settings under Properties → Cameras"), False),
    ("ideallinie", N_("Map layers"), N_("Racing line · braking points · boards"),
     N_("Racing line from the racing-line run: red braking, yellow coasting, green full throttle; red triangles = "
        "braking point, white squares = distance boards"), True),
    ("rennbetrieb", N_("Map layers"), N_("Pit · grid slots · sectors"),
     N_("Pit lane (orange), pit boxes, starting grid and sector boundaries from the racing-line run"), True),
    ("kurvennummern", N_("Map layers"), N_("Corner numbers"), N_(("T1 … as in the game; click a number to show the "
                                                                   "corner")), True),
    ("umgebung", N_("Map layers"), N_("Environment"),
     N_(("Trees, bushes, buildings … as circles at catalogue size (colour per category); edit with the “Environment” "
         "tool (U)")), True),
    ("assistent", N_("Map layers"), N_("Assistant preview"),
     N_("Changes an assistant suggests, before you apply them; unticked entries grey"), True),
    ("eingabepunkte", N_("Map layers"), N_("Input points"), N_("Control points or segment ends as handles"), True),
    ("hoehenfarben", N_("Map layers"), N_("Height as colour"),
     N_("Track coloured by height (blue = lowest, yellow = highest point of the lap) or by gradient – the height "
        "profile uses the same colours"), False),
    ("beschriftungen", N_("Map layers"), N_("Zone labels"), N_(("Names of the DRS/Straight Mode zones and "
                                                                          "of the pit lane")), True),
    ("massstab", N_("Map layers"), N_("Scale"), N_("Scale bottom right, zoom buttons bottom left"), True),
    ("kartenhinweise", N_("Map layers"), N_("Hint labels"), N_("State and usage hint at the top of the map"), True),
    ("pruefmarken", N_("Map layers"), N_("Check messages"),
     N_("✖ ▲ ⓘ where the check found something; a click selects the message below under “Checks”"), True),
    ("seitenleiste", N_("Areas"), N_("Side panel (display, track)"), N_(("Left panel with layers and object "
                                                                                "list")), True),
    ("eigenschaften", N_("Areas"), N_("Properties"), N_("Right panel with settings"), True),
    ("erweitert", N_("Areas"), N_("Advanced settings"),
     N_("All categories in the properties, also those most tracks do not need. Off: they only appear when the project has own values "
        "there, a check message leads to them or the track crosses itself"), True),
    ("unterer_bereich", N_("Areas"), N_("Profiles and analysis (bottom)"), N_("Tabs below the map"), True),
    ("querneigungsfeld", N_("Areas"), N_("Banking field"), N_("“Banking” field in the properties"), True),
    ("werkzeugleiste", N_("Areas"), N_("Toolbar"), N_("Buttons at the top"), True),
    ("kopfzeile", N_("Areas"), N_("Project info"), N_("Project name, save state and folder in the status bar"), True),
    ("statuszeile", N_("Areas"), N_("Status bar"), N_("State, checksum and tool at the bottom"), True),
    ("reiter_hoehe", N_("Tabs"), N_("Height profile"), "", True),
    ("reiter_neigung", N_("Tabs"), N_("Banking"), "", True),
    ("reiter_querschnitt", N_("Tabs"), N_("Cross-section"), "", True),
    ("reiter_geschwindigkeit", N_("Tabs"), N_("Speed"), "", True),
    ("reiter_pruefung", N_("Tabs"), N_("Checks"), "", True),
    ("reiter_auswertung", N_("Tabs"), N_("Analysis"), "", True),
    ("reiter_umgebung", N_("Tabs"), N_("Environment"), N_(("Catalogue, planting and properties of the environment "
                                                          "objects")), True),
    ("fahrlinie_auto", N_("Automation"), N_("Calculate racing line automatically"),
     N_("After every change the generator calculates racing line, corners, braking points, boards and the check in the "
        "background (10–50 s depending on the track). Off: only with “Check” (Ctrl+Enter)."), True),
    ("autosicherung", N_("Automation"), N_("Autosave"),
     N_("Back up unsaved changes every minute. After a crash or power failure the editor offers them, also for a track that was never saved"), True),
    ("letztes_projekt", N_("Automation"), N_("Open last project on start"), N_("Without an argument the editor "
                                                                                     "starts with the last opened "
                                                                                     "project"), False),
    ("update_pruefen", N_("Automation"), N_("Check for updates on start"),
     N_("At most once a day the editor asks GitHub for a new release (no personal data is sent). Help → Check for "
        "updates … works any time"), True),
    ("naechste_schritte", N_("Automation"), N_("Next steps after closing the lap"),
     N_("Bar over the map with the assistants, the 3D view and the build once the lap is closed; switch it on to see it again"), True),
    ("startbildschirm", N_("Automation"), N_("Start screen for an empty project"), N_(("Choice of "
                                                                                       "Draw/Template/Suggestion")), True),
]
GROUPS = [N_("Map layers"), N_("Areas"), N_("Tabs"), N_("Automation")]
DEFAULTS = {key: default for key, _, _, _, default in FEATURES}
LABELS = {key: label for key, _, label, _, _ in FEATURES}
TIPS = {key: tip for key, _, _, tip, _ in FEATURES}


def settings():
    return QSettings()


def load_state():
    """Gespeicherter Zustand je Funktion (Standard, wenn nichts gespeichert ist)."""
    store = settings()
    state = {}
    for key, default in DEFAULTS.items():
        value = store.value(f"ansicht/{key}", default)
        state[key] = value if isinstance(value, bool) else str(value).lower() in ("true", "1", "ja")
    return state


def save_state(key, value):
    settings().setValue(f"ansicht/{key}", bool(value))


def load_language():
    """Gespeicherte Oberflächensprache (``en``/``de``/``ko``), Standard Englisch (English First, 4.11.2026)."""
    value = str(settings().value("sprache", STANDARD) or STANDARD).lower()
    return value if value in SPRACHEN else STANDARD


def windows_language(bevorzugt=None):
    """Erste Anzeigesprache von Windows, die der Editor kann (``bevorzugt``: Liste wie ``["de-DE", "en-US"]``), sonst
    Englisch."""
    from PySide6.QtCore import QLocale
    for name in QLocale.system().uiLanguages() if bevorzugt is None else bevorzugt:
        code = str(name).replace("_", "-").split("-")[0].lower()
        if code in SPRACHEN:
            return code
    return STANDARD


def first_start() -> bool:
    """Allererster Start (noch keine Einstellung gespeichert)? Dann beginnen die Eigenschaften ohne „Advanced settings“, und das Fenster
    „What's new“ entfällt. Wer den Editor schon benutzt, behält alles wie bisher. Vor ``first_language`` aufrufen, die speichert schon."""
    return not settings().allKeys()


def prepare_first_start(version):
    save_state("erweitert", False)
    settings().setValue("update/gesehen", version)


def first_language():
    """Sprache beim allerersten Start (noch keine einzige Einstellung gespeichert): die von Windows, sofern übersetzt.
    Die Wahl wird gemerkt. None bei jedem späteren Start; wer den Editor schon benutzt, behält seine Sprache auch dann,
    wenn er nie eine gewählt hat (Erstnutzer-Test, Befund 16)."""
    if settings().allKeys():
        return None
    code = windows_language()
    save_language(code)
    return code


def save_language(code):
    if code not in SPRACHEN:
        raise ValueError(code)
    settings().setValue("sprache", code)


def recent_projects():
    value = settings().value("zuletzt", [])
    if isinstance(value, str):
        value = [value]
    return [str(v) for v in (value or []) if v]


def remember_project(path, limit=8):
    if not path:
        return
    path = str(path)
    items = [p for p in recent_projects() if p != path]
    settings().setValue("zuletzt", [path] + items[:limit - 1])


class ViewDialog(QDialog):
    """Alle Funktionen mit Häkchen, nach Gruppen; Änderungen wirken sofort."""
    changed = Signal(str, bool)

    def __init__(self, state, parent=None):
        super().__init__(parent)
        help_key(self, "show")                # F1: Hilfe an dieser Stelle (UX H5, Paket 8)
        self.setWindowTitle(tr("Customise view"))
        layout = QVBoxLayout(self)
        intro = QLabel(tr(("What the editor shows and does automatically. Changes take effect immediately and are "
                           "remembered.")))
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.boxes = {}
        grid = QGridLayout()
        for column, group in enumerate(GROUPS):
            box = QGroupBox(tr(group))
            inner = QVBoxLayout(box)
            for key, g, label, tip, _ in FEATURES:
                if g != group:
                    continue
                check = QCheckBox(tr(label))
                check.setToolTip(tr(tip) if tip else "")
                check.setChecked(state.get(key, True))
                check.toggled.connect(lambda on, key=key: self.changed.emit(key, on))
                inner.addWidget(check)
                self.boxes[key] = check
            inner.addStretch(1)
            grid.addWidget(box, 0, column)
        layout.addLayout(grid)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.Close).setText(tr("Close"))
        reset = QPushButton(tr("Show everything"))
        reset.clicked.connect(self.show_all)
        buttons.addButton(reset, QDialogButtonBox.ResetRole)
        layout.addWidget(buttons)

    def show_all(self):
        for key, check in self.boxes.items():
            check.setChecked(DEFAULTS[key] or key not in ("letztes_projekt",))

    def sync(self, key, on):
        check = self.boxes.get(key)
        if check is not None and check.isChecked() != on:
            check.blockSignals(True)
            check.setChecked(on)
            check.blockSignals(False)
