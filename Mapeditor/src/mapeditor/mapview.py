"""Draufsicht (Karte): Ebenen-Zeichnung, Gesten Ziehen/Rahmen/Drehen/Verschieben.

Leistung: Die Generator-Ebene wird nur bei neuer Vorschau aufgebaut; beim Ziehen werden nur die
Pfade der Eingabe-Ebene ersetzt. Rahmenauswahl rechnet in Szenenkoordinaten und meldet die Auswahl
nur bei Änderung. Entwürfe während einer Geste sind flache Kopien der Mittellinie.
"""

import bisect
import math
from types import SimpleNamespace

import numpy as np
from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QContextMenuEvent, QCursor, QImage, QPainter, QPainterPath, QPen,
                           QPixmap, QPolygonF, QRadialGradient)
from PySide6.QtWidgets import QFrame, QGraphicsScene, QGraphicsView, QHBoxLayout, QToolButton

from . import hoehenfarbe, hoehenkarte, umgebung
from .i18n import N_, dezimal, tr, trn
from .project import point_xyz, shifted_point
from .input_geometry import input_geometry
from .ux import zahl


MATERIALS = {0: "#596675", 1: "#D65B65", 2: "#436A50", 3: "#B49768", 4: "#A8B2BB", 5: "#48596C", 6: "#F5F5F0",
             7: "#6B7684", 8: "#F5F5F0", 9: "#9AA3AD", 10: "#F2C200", 11: "#E8E8E8", 12: "#E8E8E8", 13: "#8E3A40",
             14: "#4FB35A"}
#: Wulstrandsteine (Sausage Kerbs) auf der Karte
SAUSAGE_COLOR = "#F2C200"
MATERIAL_NAMES = {0: N_("Asphalt"), 1: N_("Kerb"), 2: N_("Grass"), 3: N_("Gravel"), 4: N_("Wall"), 5: N_("Pit lane"),
                  6: N_("Edge line"), 7: N_("Asphalt run-off"), 8: N_("Grid box"), 9: N_("Garage"),
                  10: N_("Sausage kerb"), 11: N_("Kerb end piece"), 12: N_("Kerb end piece"), 13: N_("Negative kerb"),
                  14: N_("Artificial grass")}

ROTATE_HANDLE_PX = 30     # Abstand des Drehgriffs über dem Auswahlkasten
MOVE_HANDLE_PX = 34       # Verschiebegriff: so weit links neben dem Drehgriff
MARK_HIT_PX = 9           # Trefferfläche der markierten Linie zum Ziehen (Pixel)
SNAP_DEG = 15.0           # Raster beim Drehen mit Umschalt
ENV_MODES = ("umgebung", "streuen")     # Werkzeuge für die Umgebungsebene (Taste U bzw. B)
#: Farben der Geländeformen auf der Karte
def hoehenlinien_schritt(spanne):
    """Abstand der Höhenlinien (m) für eine Höhenspanne: etwa 10–20 Linien, Schritte 1, 2, 5, 10, 20, 50 …"""
    for schritt in (0.5, 1, 2, 5, 10, 20, 50, 100, 200):
        if spanne / schritt <= 20:
            return float(schritt)
    return 500.0


TERRAIN_FARBEN = {"huegel": "#C08A4A", "senke": "#4F8FD0", "berge": "#9AA3AE"}
ENV_HIT_PX = 7            # Trefferfläche eines Umgebungsobjekts mindestens (Pixel)
ENV_TURN_HANDLE_PX = 16   # Drehgriff: so weit hinter der Spitze des Vorderpfeils (Pixel)
ENV_TURN_STEP = 15.0      # Taste R / Umschalt+R und Einrasten beim Ziehen mit Umschalt (Grad)


def path_for(points, close=False):
    path = QPainterPath()
    if len(points):
        # Ein Polygon statt tausender lineTo-Aufrufe aus Python.
        path.addPolygon(QPolygonF([QPointF(float(p[0]), float(p[1])) for p in points]))
        if close:
            path.closeSubpath()
    return path


#: Ab so vielen Pixeln ist ein Rechtsklick ein Zug (verschieben) statt eines Klicks (Kontextmenü)
RIGHT_DRAG_PX = 4


def _strecke_abstand(p, a, b):
    """Abstand eines Ansichtspunkts ``p`` von der Strecke ``a``–``b`` (Ansichtskoordinaten als Tupel)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((p.x() - a[0]) * dx + (p.y() - a[1]) * dy) / max(1e-9, dx * dx + dy * dy)))
    return math.hypot(p.x() - a[0] - t * dx, p.y() - a[1] - t * dy)


def cosmetic(color, width=1, style=Qt.SolidLine):
    pen = QPen(QColor(color), width, style)
    pen.setCosmetic(True)
    return pen


class MapView(QGraphicsView):
    station_changed = Signal(float)
    mode_changed = Signal(str)
    draft_changed = Signal()
    group_move_blocked = Signal()
    zone_moved = Signal(str, int, str, float)     # Art (drs/xmode), Index, Feld, Station ab Ziel
    zone_clicked = Signal(str, int)
    zone_restore = Signal()                       # Esc während eines Zonenzugs: Overlay aus der Definition
    turn_clicked = Signal(int)                    # Kurvennummer (Spiel) angeklickt
    camera_clicked = Signal(str)                  # Kameragruppe (z. B. „s07a“) angeklickt
    camera_moved = Signal(str, str, float, float)  # Instanzname, Vorlage, Kartenpunkt x, z (Werkzeug Kameras)
    env_place_requested = Signal(float, float)    # Klick mit gewähltem Modell: Definitionskoordinaten x, z
    env_scatter_requested = Signal(dict)          # Fläche bepflanzen: {"form": "rechteck"|"pinsel", …}
    env_disarm_requested = Signal()               # Esc: Modell der Platzierung abwählen
    env_face_track_requested = Signal()           # Taste T: gewählte Objekte mit der Vorderseite zur Strecke drehen
    terrain_place_requested = Signal(str, float, float)   # Klick mit gewählter Geländeform: Art, x, z (Definition)
    terrain_brush_done = Signal(object)            # G3: Pinselstrich fertig, neuer Eintrag ``gelaende.hoehenkarte``
    object_clicked = Signal(int)                  # Punkt oder Segment von Hand angeklickt (nicht bei Auswahl aus dem Programm)
    hover_changed = Signal(object)                # Station unter der Maus auf der Strecke oder None
    issue_clicked = Signal(object)                # Marker einer Prüfmeldung angeklickt (die Meldung, UX M4)

    def __init__(self, document):
        super().__init__()
        self.document = document
        self.setScene(QGraphicsScene(self))
        self.scene().setItemIndexMethod(QGraphicsScene.NoIndex)   # Pfade ändern sich oft: kein BSP-Baum
        self.setSceneRect(-14000, -14000, 28000, 28000)   # Berge im Außenterrain bis 12 km von der Mitte
        self.setRenderHint(QPainter.Antialiasing)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setOptimizationFlags(QGraphicsView.DontSavePainterState | QGraphicsView.DontAdjustForAntialiasing)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(tr("Track map: X right, Z down, metres"))
        # Verschieben mit mittlerer Taste/Leertaste, Mausrad zoomt: Rollbalken sind überflüssig
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.preview = None
        self.dark = True
        self.grid = self.bands = self.direction = self.show_frame = self.show_zones = True
        # Kameras des Trägers (spiel_kameras.plan): Zonen quer über der Strecke, Kameras daneben
        self.show_cameras = False
        self.cameras = []
        self.camera_group = None                  # gewählte Gruppe (hervorgehoben)
        self._camera_hits = []
        self.camera_drag = None                   # {"name", "template", "punkt": QPointF (Ansicht), "start"}
        self.mode = "auswahl"
        self.pan_origin = None
        self.space = False
        # Rechte Taste (UX K1/K3/K7, 2.12.2026): ziehen = verschieben, klicken ohne Ziehen = Kontextmenü. Das Menü
        # baut das Fenster (``context_provider(ziel, ansichtspunkt)`` → QMenu); ``context_menu`` = zuletzt gezeigtes.
        self.right_press = None
        self.right_dragged = False
        self.notice = None             # (Text, Ablaufzeit) eines kurzen Hinweises über der Karte (``show_notice``)
        self.context_provider = None
        self.context_menu = None
        self.drag_index = -1
        self.drag_point = None
        self.drag_handle = "end"
        self.drag_geometry = None
        self.stale = False
        self.input = input_geometry(document)
        self.press_position = None
        self.rubber_origin = None
        self.rubber_end = None
        self.rubber_base = set()
        self.rubber_modifiers = Qt.NoModifier
        self.rubber_last = None
        self.click_single = None
        self.drag_delta = QPointF()
        self.drag_group = False        # Zug an Griff oder markierter Linie: verschiebt immer die ganze Auswahl
        self.drag_click_clears = False  # Klick ohne Zug auf die markierte Linie hebt die Auswahl auf (wie auf leerer Karte)
        self.hover_grip = None         # Griff unter der Maus (Mauszeiger): "drehen", "schieben" oder None
        self.rotate_center = None
        self.rotate_start = 0.0
        self.rotate_angle = 0.0
        self.station = 0.0
        self.kamera_3d = None        # (x, z, Richtung in Grad) der Kamera der 3D-Ansicht: Sichtkegel
        self._preview_items = []
        self._preview_cache = None
        self._preview_obj = None
        self._preview_key = None
        self._input_items = None
        # Zonen-Overlay (vom Fenster gesetzt): [{"art", "index", "a", "b", "det", "auto", "label"}]
        self.zones = []
        self._eingepasst = False       # UX K13: zuletzt eingepasst und seitdem nicht gezoomt/verschoben
        self.zone_selected = None      # (art, index) der Zone mit Griffen
        self.overlap_marks = []        # eingefügtes Stück überschneidet die Strecke: [(x, z)], gilt bis zur nächsten Änderung
        self.overlap_revision = -1
        self.zone_drag = None          # (art, index, feld) während eines Griffzugs
        # Fahrlinienlauf (adapter.analysis_summary): Ideallinie, Bremszonen, Tafeln, Startplätze, Boxen, Sektoren
        self.analysis = None
        self.analysis_stale = False
        self.analysis_note = ""
        self.analysis_share = None     # Anteil (0 bis 1) des laufenden Fahrlinienlaufs: dünner Balken am oberen Rand
        self.show_line = self.show_race = self.show_turns = True
        # weitere Ebenen (Menü Ansicht): Eingabepunkte, Zonenbeschriftungen, Maßstab, Hinweisschilder
        self.show_points = self.show_labels = self.show_scale = self.show_hints = True
        # Prüfmeldungen als Marker (UX M4, Paket 8): [{"x", "z", "level", "issue", "anzahl"}] in Kartenkoordinaten
        self.show_issues = True
        self.issue_marks = []
        # Assistenten (20.12.2026): Vorschau des gerade gezeigten Vorschlags {"aid", "vorschau", "aus": abgewählte Schlüssel}
        self.show_assistant = True
        self.assistant_preview = None
        self._issue_hits = []          # (Mittelpunkt in der Ansicht, Meldung) des letzten Bildes
        self.highlight = None          # „start“ / „grid“ / „sektoren“: gewählter Eigenschaftsbereich
        self.focus_curve = None        # Kurve aus der Auswertung (Infoschild am Scheitel)
        self._line_paths = (None, None)
        self._ziel_schild = None       # Fläche des Zielschilds dieses Bildes
        self.zug_radius = self._zugradius_laden()      # „weiches Ziehen“ auf dichten Linien: Reichweite in m, 0 = aus
        self._placed = []              # Beschriftungen dieses Bildes (keine Überlappung)
        self._turn_hits = []           # (Rechteck, Kurvennummer) der Kurvenschilder
        # Umgebungsebene (Bäume, Gebäude …): Katalogindex für Größe/Farbe, gewähltes Modell, Bepflanzen-Einstellungen
        self.show_env = True
        self.env_index = {}
        self.env_model = None
        self.env_form = "rechteck"
        self.env_radius = 30.0
        self.env_drag = None           # {"press": Ansichtspunkt, "origin": Szenenpunkt, "active": bool}
        self.env_delta = QPointF()     # Verschiebung der gewählten Objekte während des Ziehens (Meter)
        self.env_click_single = None
        self.env_overlap = False       # Schalter „Allow overlapping models“: aus = ein neues Modell ersetzt, was es verdeckt
        self._env_kandidat = (None, None)
        self.env_rubber = None         # {"a": Ansichtspunkt, "b": Ansichtspunkt, "basis": set, "mods": Modifier}
        self.env_area = None           # Bepflanzen-Geste: {"form", "a", "b", "punkte"} in Szenenkoordinaten
        self.env_hover = None
        self.terrain_brush = None                  # G3: {"art", "radius_m", "staerke_m"} oder None
        self._brush_stroke = None                  # laufender Strich: Arbeitskopie der Karte, letzter Punkt, Zielhöhe
        self.env_turn = None           # Drehen am Griff: {"centre": (x, z), "start": Grad, "orig": {id: Grad}, "delta": Grad}
        # Gelände: gewählte Art zum Setzen ("huegel"/"berge"), Radius der Vorschau, Ziehen eines Hügels/Bergs
        self.terrain_armed = None
        self.terrain_radius = 200.0
        self.terrain_drag = None       # {"id", "press": Ansichtspunkt, "origin": Szenenpunkt, "active": bool}
        # Bildvorlage (Werkzeug Nachzeichnen, ``bildvorlage.Nachzeichner``; vom Fenster gesetzt) und ihre Sichtbarkeit
        self.trace = None
        self.show_bild = True
        # Draufsicht der Originalstrecke, solange der Bau sie behält: (Pixmap, Fläche in Projektkoordinaten) oder None
        self.original_bild = None
        self.show_original = True
        self.frame_counts = True     # Spielbereich ±1024 m: gilt nicht, solange das Original mit seiner ganzen Welt bleibt
        self.livemap = None          # Live map in true metres (``livemap.LiveMap``; set by the window)
        self.height_colors = False   # Strecke nach Höhe einfärben (``hoehenfarbe``)
        self.color_mode = "hoehe"     # Farbe nach Höhe oder Steigung (``hoehenfarbe.MODI``)
        self.track_hover = False     # Mausposition auf der Strecke melden (Profil-Reiter)
        self.station_press = None    # Klick ohne Zug auf die Fahrbahn setzt beim Loslassen den Stationszeiger
        self.hover_station = None    # Station, die das Profil unter der Maus hat (Markierung auf der Karte)
        self.setMouseTracking(True)
        self.document.selection_changed.connect(self._selection)
        self.scale(0.5, 0.5)
        self._zoomleiste()

    # ------------------------------------------------------------------ Zoomleiste (UX K5)
    def _zoomleiste(self):
        """Kleine Leiste − / Fit / + unten links in der Karte (folgt der Ebene „Maßstab“)."""
        self.zoom_bar = QFrame(self.viewport())
        self.zoom_bar.setObjectName("zoomleiste")
        self.zoom_bar.setStyleSheet("#zoomleiste { background: rgba(16, 24, 32, 200); border: 1px solid #52677A; "
                                    "border-radius: 6px; } #zoomleiste QToolButton { min-width: 26px; min-height: 22px; "
                                    "padding: 1px 6px; color: #F1F5F9; }")
        leiste = QHBoxLayout(self.zoom_bar)
        leiste.setContentsMargins(3, 2, 3, 2)
        leiste.setSpacing(2)
        self.zoom_buttons = {}
        for key, text, tip, aktion in (("out", "−", tr("Zoom out (mouse wheel, Ctrl+−)"), lambda: self.zoom_step(-1)),
                                       ("fit", tr("Fit"), tr("Show whole track (Home)"), self.fit_track),
                                       ("in", "+", tr("Zoom in (mouse wheel, Ctrl++)"), lambda: self.zoom_step(1))):
            knopf = QToolButton(self.zoom_bar)
            knopf.setText(text)
            knopf.setToolTip(tip)
            knopf.setAutoRaise(True)
            knopf.setFocusPolicy(Qt.NoFocus)
            knopf.clicked.connect(aktion)
            leiste.addWidget(knopf)
            self.zoom_buttons[key] = knopf
        self.zoom_bar.adjustSize()
        self.zoom_bar.setVisible(self._show_scale)
        self._zoomleiste_lage()

    def _zoomleiste_lage(self):
        if hasattr(self, "zoom_bar"):
            self.zoom_bar.move(10, self.viewport().height() - self.zoom_bar.height() - 10)

    @property
    def show_scale(self):
        return self._show_scale

    @show_scale.setter
    def show_scale(self, on):
        """Ebene „Maßstab“: Maßstab unten rechts und Zoomleiste unten links."""
        self._show_scale = bool(on)
        if hasattr(self, "zoom_bar"):
            self.zoom_bar.setVisible(self._show_scale)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._zoomleiste_lage()
        if self._eingepasst and event.oldSize().width() > 0:
            QTimer.singleShot(0, self, self._wieder_einpassen)     # UX K13: Maximieren passt die Strecke neu ein

    def _wieder_einpassen(self):
        if self.document.points or self.input["pos"]:
            self.fit_track()
        else:
            self.fit_play_area()

    def centerOn(self, *args):
        self._eingepasst = False
        super().centerOn(*args)

    def fit_play_area(self):
        """Leeres Projekt (UX E12): die Spielfläche ±1.024 m samt Rahmen zeigen, wo gezeichnet werden darf."""
        shift = self.document.project.manifest.get("versatz", [0, 0, 0])
        rand = 120.0
        self.fitInView(QRectF(-1024 - shift[0] - rand, -1024 - shift[2] - rand, 2048 + 2 * rand, 2048 + 2 * rand),
                       Qt.KeepAspectRatio)
        self._eingepasst = True

    def ausserhalb_spielflaeche(self, x, z):
        shift = self.document.project.manifest.get("versatz", [0, 0, 0])
        return self.frame_counts and not (-1024 <= x + shift[0] <= 1024 and -1024 <= z + shift[2] <= 1024)

    def zeichenlaenge(self) -> str:
        """Länge der offenen Runde beim Zeichnen: bisher und geschlossen (letzter Punkt geradeaus zum ersten), mit der Spanne der
        Formel-1-Strecken. Leer bei geschlossener Runde oder unter zwei Punkten."""
        pos = self.input["pos"]
        if self.document.project.closed or len(pos) < 2:
            return ""
        bisher = self.input["length"]
        if len(self.document.points) < 3 and not self.input["segments"]:
            return tr("Length so far {bisher}", bisher=zahl(bisher, 0, "m"))
        a, b = pos[0], pos[-1]
        rund = bisher + math.hypot(b[0] - a[0], b[2] - a[2])
        return tr("Length so far {bisher} · closed about {rund} (Formula 1: 3.3 to 7.0 km)", bisher=zahl(bisher, 0, "m"),
                  rund=zahl(rund, 0, "m"))

    def show_notice(self, text, ms=8000):
        """Kurzen Hinweis über der Karte zeigen (grün, unter den Hinweisen), verschwindet nach ``ms``."""
        import time
        self.notice = (text, time.monotonic() + ms / 1000.0)
        QTimer.singleShot(ms + 50, self, lambda: self.viewport().update())     # entfällt mit der Karte
        self.viewport().update()

    def zoom_step(self, steps):
        """Um die Kartenmitte zoomen (Zoomleiste, Menü): ein Schritt = Faktor 1,2 wie eine Raste des Mausrads."""
        self._eingepasst = False
        r = self.sceneRect()
        vp = self.viewport()
        minimum = max(0.02, vp.width() / r.width(), vp.height() / r.height())
        scale = self.transform().m11()
        target = min(50.0, max(minimum, scale * 1.2 ** steps))
        if abs(target - scale) > 1e-9:
            mitte = self.mapToScene(vp.rect().center())
            anker = self.transformationAnchor()
            self.setTransformationAnchor(QGraphicsView.NoAnchor)
            self.scale(target / scale, target / scale)
            self.setTransformationAnchor(anker)
            self.centerOn(mitte)

    # ------------------------------------------------------------------ Zeichnen (Ebenen)
    def rebuild(self, preview=None, draft=None):
        """Generator-Ebene nur bei neuer Vorschau/Darstellung neu aufbauen, Eingabe-Ebene immer."""
        self.preview = preview
        self.input = input_geometry(self.document) if draft is None else draft
        key = (self.stale, self.bands, self.height_colors, self.color_mode)
        if preview is not self._preview_obj or key != self._preview_key:
            self._build_preview_layer(preview)
            self._preview_key = key
        self._update_input_layer()
        self.viewport().update()

    def _build_preview_layer(self, preview):
        """Generatorpfade sammeln; gezeichnet werden sie als zwischengespeichertes Bild (drawBackground)."""
        self._preview_items = []
        self._preview_obj = preview
        self._preview_cache = None
        if not preview:
            return
        add = self._preview_items.append
        no_pen = QPen(Qt.NoPen)
        if self.bands:
            # Gleichfarbige Teilstücke gruppieren; Übergänge bleiben Generatorwerte.
            for side in preview["sides"].values():
                for band in range(5):
                    start = 0
                    n = len(side["bands"])
                    while start < n:
                        material = side["bands"][start][band]
                        end = start + 1
                        while end < n and side["bands"][end][band] == material:
                            end += 1
                        ids = list(range(start, end)) + [end % n]
                        polygon = [side["edges"][band][i] for i in ids] + [side["edges"][band + 1][i] for i in reversed(ids)]
                        add((path_for(polygon, True), no_pen, QColor(MATERIALS[material])))
                        start = end
            for outline in preview.get("negative_kerbs") or []:    # abgesenkte Randsteine
                add((path_for(outline, True), no_pen, QColor(MATERIALS[13])))
            for sausage in preview.get("sausages") or []:          # Wulstrandsteine (Sausage Kerbs)
                add((path_for(sausage["outline"], True), cosmetic("#3B2F05", 1), QColor(SAUSAGE_COLOR)))
        road = preview["left"] + list(reversed(preview["right"]))
        spanne = hoehenfarbe.bereich(preview, self.color_mode) if self.height_colors else None
        werte = hoehenfarbe.werte(preview, self.color_mode) if spanne else []
        if spanne and len(preview["left"]) == len(preview["pos"]):
            # Fahrbahn in Stücken gleicher Farbstufe (Höhe bzw. Steigung als Farbe)
            left, right, pos = preview["left"], preview["right"], preview["pos"]
            n = len(pos)
            start = 0
            while start < n:
                stufe = hoehenfarbe.stufe(werte[start], *spanne)
                end = start + 1
                while end < n and hoehenfarbe.stufe(werte[end], *spanne) == stufe:
                    end += 1
                ids = list(range(start, end)) + [end % n]
                polygon = [left[i] for i in ids] + [right[i] for i in reversed(ids)]
                add((path_for(polygon, True), no_pen, hoehenfarbe.stufenfarbe(stufe)))
                start = end
        else:
            add((path_for(road, True), no_pen, QColor("#596675")))
        for edge in (preview["left"], preview["right"]):
            add((path_for(edge, True), cosmetic("#F5F5F0", 1), Qt.NoBrush))
        if spanne:
            # Kräftige Mittellinie in Höhenfarben (5 px bei jedem Zoom; die Fahrbahn allein ist von weitem zu schmal)
            pos = preview["pos"]
            n = len(pos)
            start = 0
            while start < n:
                stufe = hoehenfarbe.stufe(werte[start], *spanne)
                end = start + 1
                while end < n and hoehenfarbe.stufe(werte[end], *spanne) == stufe:
                    end += 1
                stueck = [(pos[i % n][0], pos[i % n][2]) for i in range(start, end + 1)]
                pen = cosmetic(hoehenfarbe.stufenfarbe(stufe).name(), 5)
                pen.setCapStyle(Qt.RoundCap)
                add((path_for(stueck), pen, Qt.NoBrush))
                start = end
        else:
            add((path_for([(p[0], p[2]) for p in preview["pos"]], True), cosmetic("#67D9F5", 1.5), Qt.NoBrush))
        # Brücken (docs/bruecken.md): Platte und oberes Fahrbahnstück über der unteren Strecke
        for bridge in preview.get("bridges") or []:
            if not bridge.get("deck"):                    # zu niedrige Kreuzung: keine Brücke (Liste im Editor)
                continue
            add((path_for(bridge["deck"], True), cosmetic("#2B2B2B", 1.5), QColor("#B9B4A8")))
            add((path_for(bridge["left"] + list(reversed(bridge["right"])), True), no_pen, QColor("#596675")))
            for edge in (bridge["left"], bridge["right"]):
                add((path_for(edge), cosmetic("#F5F5F0", 1), Qt.NoBrush))
            add((path_for(bridge["center"]), cosmetic("#67D9F5", 1.5), Qt.NoBrush))

    def _preview_pixmap(self):
        """Generator-Ebene als Bild; neu gerendert nur bei Zoom/Pan/Größe/Vorschau/Darstellung."""
        if not self._preview_items:
            return None
        t = self.viewportTransform()
        dpr = self.viewport().devicePixelRatioF()
        key = (t.m11(), t.m22(), t.dx(), t.dy(), self.viewport().width(), self.viewport().height(), dpr)
        cache = getattr(self, "_preview_cache", None)
        if cache is not None and cache[0] == key:
            return cache[1]
        pixmap = QPixmap(max(1, int(self.viewport().width() * dpr)), max(1, int(self.viewport().height() * dpr)))
        pixmap.setDevicePixelRatio(dpr)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setTransform(t)
        painter.setOpacity(.25 if self.stale else .9 if self.height_colors else .65)
        for path, pen, brush in self._preview_items:
            painter.setPen(pen)
            painter.setBrush(brush)
            painter.drawPath(path)
        painter.end()
        self._preview_cache = (key, pixmap)
        return pixmap

    def _update_input_layer(self):
        scene = self.scene()
        if self._input_items is None:
            dotted = cosmetic("#67D9F5", 1, Qt.DotLine)
            self._input_items = {
                "left": scene.addPath(QPainterPath(), dotted),
                "right": scene.addPath(QPainterPath(), dotted),
                "center": scene.addPath(QPainterPath(), cosmetic("#67D9F5", 3)),
                # Klothoiden-Übergänge (mittellinie.uebergaenge.aktiv): Linie mit Übergängen über der Eingabe
                "transitions": scene.addPath(QPainterPath(), cosmetic("#FF9F43", 1.5, Qt.DashLine)),
                "selection": scene.addPath(QPainterPath(), cosmetic("#FFD184", 5)),
            }
            for z, item in enumerate(self._input_items.values()):
                item.setZValue(10 + z)
        items = self._input_items
        pts = [(p[0], p[2]) for p in self.input["pos"]]
        closed = self.input["closed"]
        if pts:
            items["left"].setPath(path_for(self.input["left"], closed))
            items["right"].setPath(path_for(self.input["right"], closed))
            items["center"].setPath(path_for(pts, closed))
            items["transitions"].setPath(path_for(self.input.get("transitions") or [], False))
        else:
            for name in ("left", "right", "center", "transitions"):
                items[name].setPath(QPainterPath())
        self._update_selection_layer(pts)

    def _update_selection_layer(self, pts=None):
        if self._input_items is None:
            return
        if pts is None:
            pts = [(p[0], p[2]) for p in self.input["pos"]]
        path = QPainterPath()
        for i in sorted(self.document.selected_indices):
            if 0 <= i < len(self.input["segments"]):
                entry = self.input["segments"][i]
                path.addPath(path_for(pts[entry["first"]:entry["last"] + 1]))
        for run in self.marked_runs():
            path.addPath(path_for([pts[i] for i in run]))
        self._input_items["selection"].setPath(path)

    def marked_runs(self):
        """Zusammenhängend gewählte Kontrollpunkte als Indexfolgen (ab 2 Punkten, bei geschlossener Runde über den
        Rundenschluss hinweg): die gelbe Linie auf der Karte, an der sich die Auswahl ziehen lässt."""
        if self.document.ml.get("art") != "kontrollpunkte":
            return []
        n = len(self.input["pos"])
        runs = []
        for i in sorted(self.document.selected_indices):
            if not 0 <= i < n:
                continue
            if runs and runs[-1][-1] == i - 1:
                runs[-1].append(i)
            else:
                runs.append([i])
        if self.input["closed"] and n > 2 and runs and runs[0][0] == 0 and runs[-1][-1] == n - 1:
            if len(runs) == 1:
                runs[0].append(0)                          # ganze Runde
            else:
                first = runs.pop(0)
                runs[-1].extend(first)
        return [run for run in runs if len(run) > 1]

    def corner_indices(self):
        """Kontrollpunkte mit Eckradius (eckig gezeichnet)."""
        if self.document.ml.get("art") != "kontrollpunkte":
            return set()
        return {i for i, p in enumerate(self.document.points) if isinstance(p, dict) and p.get("ecke_radius_m")}

    def object_positions(self):
        if self.document.ml.get("art") in ("segmente", "kontrollpunkte"):
            if self.input["segments"]:
                return [entry["end"] for entry in self.input["segments"]]
            return self.input["objects"]
        return self.preview["objects"] if self.preview else []

    def track_visible(self) -> bool:
        """Liegt die ganze eingegebene Strecke im sichtbaren Ausschnitt?"""
        bild = self.mapToScene(self.viewport().rect()).boundingRect()
        return bool(self.input["pos"]) and all(bild.contains(QPointF(p[0], p[2])) for p in self.input["pos"])

    def fit_track(self):
        points = self.input["pos"] or self.object_positions()
        if self.preview and not points:
            points = self.preview["pos"]
        if not points:                     # leere Strecke: die Spielfläche (beim Programmstart waren es nur 1.100 m; Befund 38)
            self.fit_play_area()
            return
        xs, zs = [p[0] for p in points], [p[2] for p in points]
        box = QRectF(min(xs), min(zs), max(1, max(xs) - min(xs)), max(1, max(zs) - min(zs)))
        # Rand 70 px je Seite, auf kleinen Kartenflächen (kleine Bildschirme) höchstens 15 %; oben zusätzlich Platz für
        # die Kopfzeilen (Zustand, Hinweis), die sonst über der Strecke lagen (UX K10, 3.12.2026)
        rand = min(70, int(min(self.viewport().width(), self.viewport().height()) * .15))
        oben = rand + (60 if self.show_hints else 30)
        metres_per_pixel = max(box.width() / max(1, self.viewport().width() - 2 * rand),
                               box.height() / max(1, self.viewport().height() - rand - oben))
        margin = max(10, metres_per_pixel * rand)
        margin_oben = max(10, metres_per_pixel * oben)
        self.fitInView(box.adjusted(-margin, -margin_oben, margin, margin), Qt.KeepAspectRatio)
        self._eingepasst = True

    def _selection(self, index):
        data = self.input if self.stale or not self.preview else self.preview
        if 0 <= index < len(data["object_s"]):
            self.station = data["object_s"][index]
            self.station_changed.emit(self.station)
        # Eine Auswahländerung ändert nur die Hervorhebung, nicht die Szene.
        self._update_selection_layer()
        self.viewport().update()

    def focus_selection(self):
        positions = self.object_positions()
        if 0 <= self.document.selected < len(positions):
            point = positions[self.document.selected]
            self.centerOn(point[0], point[2])

    def _to_view(self):
        """Schnelle Abbildung Szene → Ansicht (die Karte wird nie gedreht oder geschert)."""
        t = self.viewportTransform()
        sx, sy, ox, oy = t.m11(), t.m22(), t.dx(), t.dy()
        return lambda x, z: (x * sx + ox, z * sy + oy)

    # ------------------------------------------------------------------ Drehen
    def rotation_frame(self):
        """Szenen-Rechteck (x0, z0, x1, z1) der drehbaren Auswahl oder None."""
        kind = self.document.rotatable()
        if kind is None:
            return None
        pos = self.input["pos"]
        pts = [pos[i] for i in self.document.selected_indices if i < len(pos)] if kind == "punkte" else pos
        if len(pts) < 2:
            return None
        xs, zs = [p[0] for p in pts], [p[2] for p in pts]
        return min(xs), min(zs), max(xs), max(zs)

    def rotation_handle(self):
        """(Griffpunkt, Kasten) in Ansichtskoordinaten oder None."""
        frame = self.rotation_frame()
        if frame is None:
            return None
        to_view = self._to_view()
        box = QRectF(QPointF(*to_view(frame[0], frame[1])), QPointF(*to_view(frame[2], frame[3]))).normalized().adjusted(-8, -8, 8, 8)
        return QPointF(box.center().x(), box.top() - ROTATE_HANDLE_PX), box

    # ------------------------------------------------------------------ Verschieben der Auswahl
    def move_handle(self):
        """Mitte des Verschiebegriffs (links neben dem Drehgriff) in Ansichtskoordinaten oder None."""
        handle = self.rotation_handle()
        return handle[0] - QPointF(MOVE_HANDLE_PX, 0) if handle is not None else None

    def marked_line_at(self, position):
        """Liegt die Ansichtsposition auf der markierten Linie zwischen gewählten Nachbarpunkten?"""
        runs = self.marked_runs() if self.document.rotatable() == "punkte" else []
        if not runs:
            return False
        to_view, pos = self._to_view(), self.input["pos"]
        for run in runs:
            pts = np.array([to_view(pos[i][0], pos[i][2]) for i in run])
            a, d = pts[:-1], np.diff(pts, axis=0)
            rel = np.array([position.x(), position.y()]) - a
            t = np.clip((rel * d).sum(axis=1) / np.maximum((d * d).sum(axis=1), 1e-9), 0.0, 1.0)
            if np.hypot(*(rel - d * t[:, None]).T).min() <= MARK_HIT_PX:
                return True
        return False

    def grip_at(self, position):
        """Was ein Druck mit der linken Taste an der Auswahl greift: "drehen", "schieben" oder None."""
        handle = self.rotation_handle()
        if handle is None:
            return None
        if (self.move_handle() - position).manhattanLength() < 14:
            return "schieben"
        if (handle[0] - position).manhattanLength() < 14:
            return "drehen"
        return None

    def _start_group_drag(self, event, click_clears=False):
        """Zug, der die ganze Auswahl verschiebt (Verschiebegriff, markierte Linie, Linie der ganz gewählten Strecke)."""
        chosen = self.document.selected_indices
        self.drag_index = self.document.selected if self.document.selected in chosen else min(chosen)
        self.press_position = event.position()
        self.drag_geometry = None
        self.drag_group, self.drag_click_clears = True, click_clears
        self.setCursor(Qt.SizeAllCursor)

    def _hover_cursor(self, event):
        """Mauszeiger über Griffen und markierter Linie; sonst der normale."""
        grip = None
        if self.mode == "auswahl" and not self.space:
            grip = self.grip_at(event.position())
            if grip is None and not event.modifiers() and self.marked_line_at(event.position()):
                grip = "schieben"
        if grip is not None:
            self.setCursor(Qt.SizeAllCursor if grip == "schieben" else Qt.CrossCursor)
        elif self.hover_grip is not None:
            self.unsetCursor()
        self.hover_grip = grip

    # ------------------------------------------------------------------ Malen
    def drawBackground(self, painter, rect):
        painter.fillRect(rect, QColor("#101820" if self.dark else "#F3F6F8"))
        if self.livemap is not None:
            self.livemap.paint(painter, rect, self.transform().m11())
        if self.original_bild is not None and self.show_original:
            bild, flaeche = self.original_bild
            painter.save()
            painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
            painter.drawPixmap(flaeche, bild, QRectF(bild.rect()))
            painter.restore()
        if self.grid:
            scale = max(self.transform().m11(), 0.0001)
            step = 10 ** math.ceil(math.log10(45 / scale))
            painter.setPen(cosmetic("#293846" if self.dark else "#CFDAE2"))
            for x in range(math.floor(rect.left() / step), math.ceil(rect.right() / step) + 1):
                painter.drawLine(QPointF(x * step, rect.top()), QPointF(x * step, rect.bottom()))
            for z in range(math.floor(rect.top() / step), math.ceil(rect.bottom() / step) + 1):
                painter.drawLine(QPointF(rect.left(), z * step), QPointF(rect.right(), z * step))
        if self.show_env:                    # G1: Höhenkarte als Farbschicht mit Höhenlinien (unter allem anderen)
            karte, bild = self._hoehenbild()
            if bild is not None:
                painter.save()
                painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
                r = karte.raster
                painter.drawImage(QRectF(karte.x0 - r / 2, karte.z0 - r / 2, karte.nx * r, karte.nz * r), bild)
                painter.restore()
        if self.show_frame and self.frame_counts:
            shift = self.document.project.manifest.get("versatz", [0, 0, 0])
            painter.setPen(cosmetic("#D4AA61", 1.5, Qt.DashLine))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(QRectF(-1024 - shift[0], -1024 - shift[2], 2048, 2048))
        if self.trace is not None and self.show_bild:
            self.trace.zeichne_bild(painter)
        pixmap = self._preview_pixmap()
        if pixmap is not None:
            painter.save()
            painter.resetTransform()
            painter.drawPixmap(0, 0, pixmap)
            painter.restore()

    def _hoehenbild(self):
        """(Karte, QImage) der Höhenkarte: Farbe nach Höhe (Grün → Braun → Hell), dunklere Höhenlinien; zwischengespeichert
        je Kartenstand. (None, None) ohne Karte."""
        if self._brush_stroke is not None:
            karte = self._brush_stroke["karte"]
            if self._brush_stroke.get("bild_stand") != self._brush_stroke["stand"]:
                self._hoehenbild_cache = (None, None)
                self._brush_stroke["bild_stand"] = self._brush_stroke["stand"]
        else:
            karte = hoehenkarte.aus_gelaende((getattr(self.document, "env", None) or {}).get("gelaende"))
        if karte is None:
            return None, None
        if getattr(self, "_hoehenbild_cache", (None,))[0] is karte:
            return karte, self._hoehenbild_cache[1]
        H = karte.H
        ok = np.isfinite(H)
        if not ok.any():
            self._hoehenbild_cache = (karte, None)
            return karte, None
        lo, hi = float(np.nanmin(H)), float(np.nanmax(H))
        t = np.clip((np.nan_to_num(H, nan=lo) - lo) / max(hi - lo, 1e-6), 0, 1)
        stuetzen = np.array([0.0, 0.5, 1.0])
        farben = np.array([[46, 125, 80], [176, 150, 90], [236, 234, 226]], float)
        rgb = np.stack([np.interp(t, stuetzen, farben[:, k]) for k in range(3)], -1)
        alpha = np.where(ok, 110, 0).astype(float)
        schritt = hoehenlinien_schritt(hi - lo)
        stufe = np.floor(np.nan_to_num(H, nan=lo) / schritt)
        linie = np.zeros_like(ok)
        linie[:, 1:] |= stufe[:, 1:] != stufe[:, :-1]
        linie[1:, :] |= stufe[1:, :] != stufe[:-1, :]
        linie &= ok
        rgb[linie] *= 0.55
        alpha[linie] = 190
        rgba = np.ascontiguousarray(np.dstack([rgb, alpha]).astype(np.uint8))
        bild = QImage(rgba.data, karte.nx, karte.nz, karte.nx * 4, QImage.Format_RGBA8888).copy()
        self._hoehenbild_cache = (karte, bild)
        return karte, bild

    def drawForeground(self, painter, rect):
        if self.analysis and self.preview:
            self._draw_analysis_scene(painter, self._to_view())
        self._placed = []
        self._turn_hits = []
        painter.save()
        painter.resetTransform()
        text_color = QColor("#F1F5F9" if self.dark else "#162331")
        to_view = self._to_view()
        width, height = self.viewport().width(), self.viewport().height()
        self._draw_env(painter, to_view, width, height)
        if self.show_assistant and self.assistant_preview:
            self._draw_assistant(painter, to_view)
        if self.kamera_3d is not None:      # Sichtkegel der 3D-Ansicht (wie die Minikarte im Warcraft-3-Editor)
            kx, kz, grad = self.kamera_3d
            spitze = QPointF(*to_view(kx, kz))
            punkte = [spitze]
            for d in (-30.0, 30.0):
                w = math.radians(grad + d)
                punkte.append(QPointF(*to_view(kx + 120.0 * math.cos(w), kz - 120.0 * math.sin(w))))
            painter.setPen(QPen(QColor(255, 140, 20), 2))
            painter.setBrush(QColor(255, 140, 20, 60))
            painter.drawPolygon(QPolygonF(punkte))
        if self.trace is not None and self.mode == "nachzeichnen":
            self.trace.zeichne(painter, to_view)
        selected_set = self.document.selected_indices
        corners = self.corner_indices()
        chosen, plain = [], []
        for i, point in enumerate(self.object_positions()):
            x, y = to_view(point[0], point[2])
            if -10 <= x <= width + 10 and -10 <= y <= height + 10:
                if i in selected_set:
                    chosen.append((i, QPointF(x, y)))
                else:
                    plain.append((i, QPointF(x, y)))
        if not self.show_points:
            plain = []                   # Eingabepunkte ausgeblendet; gewählte bleiben sichtbar
        # Punkte gesammelt zeichnen (ein Aufruf je Farbe statt einer Ellipse je Punkt):
        # dicker Stift = Ring, dünnerer dunkler Stift = Füllung; Eckpunkte eckig.
        many = len(chosen) > 8           # bei größeren Gruppen keine Einzelbeschriftung
        # Höhe als Farbe: Füllung der Punkte in ihrer Höhenfarbe (sonst verdecken dichte Punkte die Farblinie)
        spanne = hoehenfarbe.bereich(self.preview, self.color_mode) if self.height_colors else None
        hoehen = self._object_color_values() if spanne else []
        lagen = self.object_positions()
        draussen = [(i, xy) for i, xy in plain if i < len(lagen)
                    and self.ausserhalb_spielflaeche(lagen[i][0], lagen[i][2])]
        if draussen:                  # UX E12: Punkte außerhalb der Spielfläche rot (die Prüfung meldet es erst später)
            painter.setPen(QPen(QColor("#F07878"), 3))
            painter.setBrush(Qt.NoBrush)
            for _i, xy in draussen:
                painter.drawEllipse(xy, 7, 7)
        for group, outer, inner, colors in ((plain, 8, 5, ("#67D9F5", "#101820")),
                                            (chosen, 10 if many else 14, 6 if many else 10, ("#F1F5F9", "#005C73"))):
            for cap, members in ((Qt.RoundCap, [(i, xy) for i, xy in group if i not in corners]),
                                 (Qt.SquareCap, [(i, xy) for i, xy in group if i in corners])):
                if not members:
                    continue
                polygon = QPolygonF([xy for _, xy in members])
                pen = QPen(QColor(colors[0]), outer)
                pen.setCapStyle(cap)
                painter.setPen(pen)
                painter.drawPoints(polygon)
                if spanne and group is plain:
                    stufen = {}
                    for i, xy in members:
                        stufen.setdefault(hoehenfarbe.stufe(hoehen[i], *spanne) if i < len(hoehen) else 0, []).append(xy)
                    fuellungen = [(hoehenfarbe.stufenfarbe(k), QPolygonF(v)) for k, v in stufen.items()]
                else:
                    fuellungen = [(QColor(colors[1]), polygon)]
                for color, punkte in fuellungen:
                    pen = QPen(color, inner)
                    pen.setCapStyle(cap)
                    painter.setPen(pen)
                    painter.drawPoints(punkte)
        for i, xy in chosen:
            if many:
                break
            painter.setPen(text_color)
            painter.drawText(xy + QPointF(12, -10).toPoint(), f"{i + 1}" + (tr(" · drag end") if self.input["segments"] else ""))
            if i < len(self.input["segments"]) and self.document.ml["segmente"][i]["typ"] == "bogen":
                middle = self.input["segments"][i]["middle"]
                mid = QPointF(*to_view(middle[0], middle[2]))
                painter.setBrush(QColor("#FFD184"))
                painter.drawRect(QRectF(mid.x() - 5, mid.y() - 5, 10, 10))
                painter.drawText(mid + QPointF(10, 18).toPoint(), tr("Drag radius"))
        self._placed += self._grip_boxes(painter.fontMetrics())           # Griffe „move“/„rotate“: Schilder weichen ihnen aus
        # UX K10 (3.12.2026): Prüfmarker unter Beschriftungen und Hinweisen („(i)NISH“ verdeckte das Zielschild)
        self._draw_issue_marks(painter, to_view, width, height)
        if self.preview:
            self._draw_preview_marks(painter, to_view, text_color)
            self._draw_height_overlay(painter, to_view, width)
            if self.analysis:
                self._draw_analysis_marks(painter, to_view, text_color)
            self._draw_zones(painter, to_view)
            self._draw_pit_boundary_handles(painter, to_view)
            self._draw_finish_label(painter)
        self._draw_cameras(painter, to_view)
        if self.drag_point and self.rotate_center is None:
            painter.setPen(QPen(QColor("#FFD184"), 2, Qt.DashLine))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(self.mapFromScene(self.drag_point), 8, 8)
            if self.weiches_ziehen() and self.zug_radius:              # so weit entlang der Linie folgt sie dem Punkt
                radius = self.zug_reichweite() * abs(self.transform().m11())
                painter.setPen(QPen(QColor(255, 209, 132, 150), 1.5, Qt.DashLine))
                painter.drawEllipse(QPointF(self.mapFromScene(self.drag_point - self.drag_delta)), radius, radius)
        self._draw_rotation(painter, to_view, text_color)
        if self.rubber_origin is not None and self.rubber_end is not None:
            painter.setPen(QPen(QColor("#67D9F5"), 1, Qt.DashLine))
            painter.setBrush(QColor(103, 217, 245, 40))
            painter.drawRect(QRectF(self.rubber_origin, self.rubber_end).normalized())
        gesture = self.drag_point is not None or self.rotate_center is not None
        gesture = gesture or self.env_drag is not None and self.env_drag["active"] or self.env_area is not None
        gesture = gesture or self.terrain_drag is not None and self.terrain_drag["active"]
        offen = not self.document.project.closed
        state = (tr("Release applies · Esc cancels") if gesture else
                 tr("no track yet") if not self.document.points and not self.input["segments"] else
                 # offene Runde zuerst: „Preview outdated“ stand sonst während des ganzen Zeichnens da (Erstnutzer-Test, Befund 22)
                 tr("Close the lap for the preview") if offen and (len(self.document.points) >= 4 or self.input["segments"]) else
                 tr("A lap needs at least four points") if offen else
                 tr("Preview outdated – being recalculated") if self.stale else
                 tr("Preview up to date") if self.preview else
                 tr("Preview pending"))
        note = f"  ·  {self.analysis_note}" if self.analysis_note and not gesture else ""
        # Oben links eine Zeile für das Wichtige: Werkzeug und aktuelle Vorschau stehen schon in Leiste und Statuszeile
        top, schilder = 12, []

        def schild(text, farbe=None):
            schilder.append(self._chip(painter, 12, top, text, farbe))
            return top + max(30, int(schilder[-1].height()) + 4)
        if (self.show_hints or gesture) and (note or state != tr("Preview up to date") or self.mode != "auswahl"):
            names = {"punkte": tr("Set points"), "umgebung": tr("Environment"), "streuen": tr("Plant area"),
                     "nachzeichnen": tr("Trace"), "kameras": tr("Cameras")}
            top = schild(f"{names.get(self.mode, tr('Select'))}  ·  {state}{note}",
                         "#D6A94A" if self.stale and not gesture and not offen else None)
        laenge = self.zeichenlaenge()
        if laenge and self.show_hints:
            top = schild(laenge, "#67D9F5")
        count = len(selected_set)
        if self.rotate_center is not None:
            hint = tr("Rotate {winkel:+.1f}° · Shift: {raster:.0f}° steps · Esc: cancel", winkel=math.degrees(self.rotate_angle),
                      raster=SNAP_DEG)
        elif self.drag_point is not None and self.drag_index >= 0 and (self.drag_group or not self.input["segments"]):
            dx, dz = self.drag_delta.x(), self.drag_delta.y()
            hint = tr("Move {weite:.1f} m (x {dx:+.1f} · z {dz:+.1f}) · Esc: cancel", weite=math.hypot(dx, dz), dx=dx, dz=dz)
            if self.weiches_ziehen():
                hint += " · " + (tr("the line follows within {weite} · mouse wheel: change", weite=zahl(self.zug_reichweite(), 0, "m"))
                                 if self.zug_radius else tr("only this point · mouse wheel: take the line along"))
        elif self.mode in ENV_MODES:
            hint = self._env_hint()
        elif self.mode == "nachzeichnen" and self.trace is not None:
            hint = self.trace.hinweis()
        elif self.mode == "kameras":
            hint = tr("Drag a diamond: move the camera · drag a bar: move the trigger zone along the track · "
                      "click: select · V or Esc: back to selection")
        elif self.mode == "punkte":
            hint = (tr("Click sets a point · from 4 points “Close lap” · V or Esc: back to selection")
                    if not self.document.project.closed else
                    tr("Click inserts a point at the nearest place on the track · drag a point: move · V or Esc: back to "
                       "selection"))
        elif self.document.rotatable():
            what = tr("whole track") if self.document.rotatable() == "strecke" else tr("{count} points", count=count)
            hint = tr("{what} selected · drag or square handle: move · round handle: rotate · arrow keys: 0.1 m · Del: delete",
                      what=what)
        elif count == 1:
            hint = (tr("Drag end: length/angle · yellow square: radius · right-click: commands") if self.input["segments"]
                    else tr("Drag point: the line follows within {weite} · Del: delete · right-click: commands",
                            weite=zahl(self.zug_radius, 0, "m")) if self.zug_radius and self.document.dicht(self.document.selected)
                    else tr("Drag point: move · Del: delete · right-click: commands"))
        elif not self.document.points and not self.input["segments"]:
            hint = ""
        else:
            hint = (tr("Click selects · drag a box: select several · double-click on the line: insert a point · "
                       "right-drag: pan · right-click: commands")
                    if not self.input["segments"] else
                    tr("Click selects a segment · Ctrl+A: move/rotate the whole track · right-drag: pan · "
                       "right-click: commands"))
        if hint and (self.show_hints or gesture):
            top = schild(hint)                                # oben: unten lag der Hinweis über der Strecke
        if self.notice is not None:
            import time
            if time.monotonic() < self.notice[1]:
                schild(self.notice[0], "#3DDC84")
            else:
                self.notice = None
        if self.show_frame and self.frame_counts:
            shift = self.document.project.manifest.get("versatz", [0, 0, 0])
            ort = self._rahmenschild(painter, to_view, shift, width, height, schilder)
            if ort is not None:
                painter.setPen(QColor("#D4AA61"))
                painter.drawText(ort, tr("Play area ±1024 m"))
        if self.show_scale:
            self._scale_bar(painter, width, height, text_color)
        if self.livemap is not None:
            self.livemap.chrome(painter, width, height)
        if self.analysis_share is not None:
            painter.fillRect(QRectF(0, 0, width, 3), QColor(103, 217, 245, 60))
            painter.fillRect(QRectF(0, 0, width * min(1.0, self.analysis_share), 3), QColor("#67D9F5"))
        if self.overlap_marks and self.overlap_revision == self.document.revision:
            painter.setPen(QPen(QColor("#E5484D"), 3))
            painter.setBrush(Qt.NoBrush)
            for x, z in self.overlap_marks:
                painter.drawEllipse(QPointF(*to_view(x, z)), 9, 9)
        painter.restore()

    def _rahmenschild(self, painter, to_view, shift, width, height, schilder):
        """Platz für „Play area ±1024 m“ in einer Ecke des Rahmens: die erste, die im Bild liegt und weder unter den Hinweisen oben noch
        auf der Zoomleiste oder dem Maßstab liegt (Erstnutzer-Test, Befund 28); None ohne freie Ecke."""
        metrics = painter.fontMetrics()
        breite, hoehe = metrics.horizontalAdvance(tr("Play area ±1024 m")), metrics.height()
        x0, z0 = to_view(-1024 - shift[0], -1024 - shift[2])
        x1, z1 = to_view(1024 - shift[0], 1024 - shift[2])
        belegt = [r.adjusted(-4, -4, 4, 4) for r in schilder]
        if self.show_scale:
            strich = self._scale_length()[1] + 40.0
            belegt += [QRectF(self.zoom_bar.geometry()).adjusted(-4, -4, 4, 4), QRectF(width - strich, height - 50, strich, 50)]
        for links, oben in ((x0 + 6, z0 + 4), (x1 - 6 - breite, z0 + 4), (x0 + 6, z1 - 6 - hoehe), (x1 - 6 - breite, z1 - 6 - hoehe)):
            feld = QRectF(links, oben, breite, hoehe)
            if QRectF(0, 0, width, height).contains(feld) and not any(feld.intersects(r) for r in belegt):
                return QPointF(links, oben + metrics.ascent())
        return None

    def _draw_assistant(self, painter, to_view):
        """Ebene „Assistant preview“: Bänder, Linien, Grundrisse, Objekte, Marken und Höhenänderungen des Vorschlags;
        abgewählte Einträge grau und blass."""
        v = self.assistant_preview.get("vorschau") or {}
        aus = self.assistant_preview.get("aus") or set()
        scale = abs(self.transform().m11())
        painter.save()

        def farbe(eintrag, alpha):
            c = QColor("#8D9BA9" if eintrag.get("key") in aus else eintrag.get("farbe") or "#FFD166")
            c.setAlpha(alpha if eintrag.get("key") not in aus else max(25, alpha // 3))
            return c

        def polygon(punkte):
            return QPolygonF([QPointF(*to_view(x, z)) for x, z in punkte])

        zellen = v.get("zellen") or {}
        if zellen.get("punkte"):
            seite = max(2.0, float(zellen.get("raster_m", 8.0)) * scale)
            painter.setPen(Qt.NoPen)
            for x, z, d in zellen["punkte"]:
                c = QColor("#E5484D") if d > 0 else QColor("#4C8DFF")
                c.setAlpha(int(min(200, 40 + abs(d) * 18)))
                painter.setBrush(c)
                px, py = to_view(x, z)
                painter.drawRect(QRectF(px - seite / 2, py - seite / 2, seite, seite))
        for p in v.get("sicht") or []:                   # Sicht der Kandidaten (C2): nur die guten deutlich
            wert = float(p[2])
            if wert < 0.25:
                continue
            c = QColor("#FF9F43")
            c.setAlpha(int(25 + 150 * wert * wert))
            painter.setPen(QPen(c, 3))
            painter.drawPoint(QPointF(*to_view(p[0], p[1])))
        for b in v.get("baender") or []:
            painter.setPen(QPen(farbe(b, 230), 1.2))
            painter.setBrush(farbe(b, 95))
            painter.drawPolygon(polygon(list(b["innen"]) + list(b["aussen"])[::-1]))
        for p in v.get("polygone") or []:
            painter.setPen(QPen(farbe(p, 240), 2))
            painter.setBrush(farbe(p, 90))
            painter.drawPolygon(polygon(p["punkte"]))
        for l in v.get("linien") or []:
            pen = QPen(farbe(l, 230), float(l.get("breite_px", 4)))
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawPolyline(polygon(l["punkte"]))
        objekte = v.get("objekte") or []
        if objekte:
            pinsel = {}
            for o in objekte:
                r = max(2.0, float(o.get("r", 3.0)) * scale)
                schluessel = (o.get("farbe"), o.get("key") in aus)
                if schluessel not in pinsel:
                    pinsel[schluessel] = (QPen(farbe(o, 220), 1), farbe(o, 110))
                painter.setPen(pinsel[schluessel][0])
                painter.setBrush(pinsel[schluessel][1])
                painter.drawEllipse(QPointF(*to_view(o["x"], o["z"])), r, r)
        for m in v.get("marken") or []:
            px, py = to_view(m["x"], m["z"])
            self._chip(painter, px + 6, py - 12, str(m.get("text", "")), farbe(m, 255).name())
        painter.restore()

    #: Symbol und Farbe je Stufe (wie die Prüfliste, ``meldungen_ui.FARBEN``)
    ISSUE_SYMBOLS = {"Fehler": ("✖", "#F07878"), "Warnung": ("▲", "#D6A94A"), "Hinweis": ("ⓘ", "#7FB2E5")}
    ISSUE_OFFSET = QPointF(16, -16)            # Schild schräg über der Stelle, damit Punkte darunter greifbar bleiben

    def set_issue_marks(self, marks):
        self.issue_marks = list(marks)
        self.viewport().update()

    def _draw_issue_marks(self, painter, to_view, width, height):
        self._issue_hits = []
        if not self.show_issues or not self.issue_marks:
            return
        painter.save()                       # sonst bleiben danach alle Schilder der Karte fett und größer (so von 3.12.2026 bis 2.1.2027)
        font = painter.font()
        font.setPointSizeF(9.0)
        font.setBold(True)
        painter.setFont(font)
        for mark in self.issue_marks:
            stelle = QPointF(*to_view(mark["x"], mark["z"]))
            if not (-30 < stelle.x() < width + 30 and -30 < stelle.y() < height + 30):
                continue
            symbol, farbe = self.ISSUE_SYMBOLS.get(mark["level"], ("ⓘ", "#8D9BA9"))
            if mark.get("punkt"):        # Teil einer großen Gruppe (UX B15): kleiner Punkt statt Schild, keine Flut
                painter.setPen(QPen(QColor(20, 28, 38), 1))
                painter.setBrush(QColor(farbe))
                painter.drawEllipse(stelle, 4.5, 4.5)
                self._issue_hits.append((stelle, mark["issue"], 7))
                continue
            mitte = stelle + self.ISSUE_OFFSET
            painter.setPen(QPen(QColor(farbe), 1.5))
            painter.drawLine(stelle, mitte)
            painter.setBrush(QColor(20, 28, 38, 230))
            painter.drawEllipse(mitte, 9, 9)
            painter.drawText(QRectF(mitte.x() - 9, mitte.y() - 9, 18, 18), Qt.AlignCenter, symbol)
            if mark.get("anzahl", 1) > 1:
                painter.drawText(QRectF(mitte.x() + 9, mitte.y() - 14, 24, 12), Qt.AlignLeft | Qt.AlignVCenter,
                                 str(mark["anzahl"]))
            self._issue_hits.append((mitte, mark["issue"], 11))
        painter.restore()

    def issue_hit(self, pos):
        """Meldung, deren Marker unter ``pos`` (Ansicht) liegt, oder None."""
        for mitte, issue, radius in reversed(self._issue_hits):
            if (mitte.x() - pos.x()) ** 2 + (mitte.y() - pos.y()) ** 2 <= radius ** 2:
                return issue
        return None

    def set_overlap_marks(self, marks):
        """Rote Ringe an Punkten eines eingefügten Stücks, die die Strecke überschneiden (bis zur nächsten Änderung)."""
        self.overlap_marks, self.overlap_revision = list(marks), self.document.revision
        self.viewport().update()

    # ------------------------------------------------------------------ Umgebung (Zeichnen)
    def env_radius_m(self, objekt):
        """Radius eines Umgebungsobjekts auf der Karte (Katalogradius mal Skala)."""
        return umgebung.objekt_radius(objekt, self.env_index)

    def env_front_corrections(self):
        """``umgebung.json`` → ``vorderseiten`` (Vorderseite je Modell, im Projekt korrigiert)."""
        return self.document.env.get("vorderseiten") or {}

    def env_shape(self, objekt):
        """Grundriss und Vorderpfeil eines Objekts in Szenenkoordinaten: {"ecken": [(x, z)] oder None, "mitte",
        "vorne": (dx, dz), "reichweite": m} (Pflanzen ohne Grundriss und Pfeil: None)."""
        eintrag = self.env_index.get(objekt.get("modell")) or {}
        if eintrag.get("kategorie") in ("baum", "busch", "palme"):
            return None
        ecken = umgebung.grundriss(objekt, self.env_index)
        vorne = umgebung.richtung(umgebung.vorne_welt(objekt, self.env_index, self.env_front_corrections()))
        if ecken:
            mx = sum(e[0] for e in ecken) / 4.0
            mz = sum(e[1] for e in ecken) / 4.0
            reichweite = max((e[0] - mx) * vorne[0] + (e[1] - mz) * vorne[1] for e in ecken)
        else:
            mx, mz = objekt["x"], objekt["z"]
            reichweite = self.env_radius_m(objekt)
        return {"ecken": ecken, "mitte": (mx, mz), "vorne": vorne, "reichweite": max(reichweite, 0.5)}

    def _env_turned(self, objekt):
        """Objekt mit der Drehung des laufenden Griffzugs (Vorschau)."""
        turn = self.env_turn
        if turn is None or objekt["id"] not in turn["orig"]:
            return objekt
        return dict(objekt, drehung_grad=(turn["orig"][objekt["id"]] + turn["delta"]) % 360.0)

    def env_turn_handle(self):
        """(Griffposition in der Ansicht, Mittelpunkt in der Ansicht) des Hauptobjekts der Auswahl oder None."""
        document = self.document
        primary = document.env_object(document.env_primary) if document.env_primary else None
        if primary is None or not self.show_env or self.mode not in ENV_MODES:
            return None
        form = self.env_shape(self._env_turned(primary))
        to_view = self._to_view()
        scale = abs(self.transform().m11())
        if form is None:
            mx, mz = primary["x"], primary["z"]
            vorne = umgebung.richtung(primary.get("drehung_grad", 0.0))
            reichweite = self.env_radius_m(primary)
        else:
            (mx, mz), vorne, reichweite = form["mitte"], form["vorne"], form["reichweite"]
        cx, cy = to_view(mx, mz)
        laenge = reichweite * scale + ENV_TURN_HANDLE_PX + 6
        return QPointF(cx + vorne[0] * laenge, cy + vorne[1] * laenge), QPointF(cx, cy)

    def env_rotate_selection(self, delta):
        """Auswahl um ``delta`` Grad drehen (gegen den Uhrzeigersinn positiv, wie ``drehung_grad``)."""
        document = self.document
        if not document.env_selected or not document.env_editable:
            return False
        return document.env_rotate({o["id"]: o.get("drehung_grad", 0.0) + delta for o in document.env_objects
                                    if o["id"] in document.env_selected})

    def _env_hint(self):
        if not self.document.env_editable:
            return tr("Environment read-only: umgebung.json is unreadable or the project has an unknown version")
        if self.mode == "streuen":
            if self.env_form == "pinsel":
                return tr(("Paint with the mouse button held: planting happens there · radius and density in the "
                           "“Environment” tab · Esc: back"))
            return tr("Drag a rectangle: the area is planted · density in the “Environment” tab · Esc: back")
        if self.terrain_brush:
            return tr("Paint the terrain with the mouse button held · brush, radius and strength in the “Environment” "
                      "tab · Ctrl+Z undoes a stroke · Esc: back")
        if self.terrain_armed:
            return (tr("Click places a hill (inside the track area, negative height = hollow) · Esc: back")
                    if self.terrain_armed == "huegel" else
                    tr("Click places a mountain (outside the track area; zoom out) · Esc: back"))
        form = self.document.terrain_form(self.document.terrain_selected) if self.document.terrain_selected else None
        if form is not None:
            return tr(("“{name}” selected · drag the centre: move · height and radius in the “Environment” tab · Del: "
                       "delete"),
                      name=form["id"])
        if self.env_model:
            name = umgebung.kurzname(self.env_model)
            kandidat = self.env_candidate() if self.env_drag is None else None
            if kandidat and kandidat["ersetzt"]:
                return trn(len(kandidat["ersetzt"]), "Click places “{modell}” and replaces {n} object (red) · Esc: select objects again",
                           "Click places “{modell}” and replaces {n} objects (red) · Esc: select objects again", modell=name)
            return tr("Click places “{modell}” · Esc: select objects again", modell=name)
        if self.env_turn is not None:
            return tr("Rotate {winkel:+.1f}° · Shift: {raster:.0f}° steps · Esc: cancel",
                      winkel=self.env_turn["delta"], raster=ENV_TURN_STEP)
        if self.document.env_selected:
            return trn(len(self.document.env_selected),
                       "{n} object selected · drag: move · round handle, R/Shift+R or Ctrl+wheel: rotate · T: face the track · Del: delete",
                       "{n} objects selected · drag: move · round handle, R/Shift+R or Ctrl+wheel: rotate · T: face the track · Del: delete")
        return tr("Choose a model in the catalogue and click to place · drag a frame to select several · Esc: back")

    def _draw_env(self, painter, to_view, width, height):
        """Umgebungsebene: Kreise in Katalogröße, Farbe je Kategorie; Auswahl hell, Ziehen/Bepflanzen als Entwurf."""
        document = self.document
        active = self.mode in ENV_MODES
        scale = abs(self.transform().m11())
        if self.show_env and document.terrain_forms:
            self._draw_terrain(painter, to_view, width, height, scale, active)
        if self.show_env and document.env_objects:
            painter.save()
            painter.setBrush(Qt.NoBrush)
            selected = document.env_selected
            offset = (self.env_delta.x() * scale, self.env_delta.y() * scale) if self.env_drag and self.env_drag["active"] else (0, 0)
            colors, points, chosen = {}, {}, []

            def view_points(form, dx, dy):
                return QPolygonF([QPointF(*to_view(ex, ez)) + QPointF(dx, dy) for ex, ez in form["ecken"]])

            for o in document.env_objects:
                marked = o["id"] in selected
                if marked:
                    o = self._env_turned(o)
                x, y = to_view(o["x"], o["z"])
                dx, dy = offset if marked else (0, 0)
                x, y = x + dx, y + dy
                radius = self.env_radius_m(o) * scale
                if not (-radius - 4 <= x <= width + radius + 4 and -radius - 4 <= y <= height + radius + 4):
                    continue
                # Grundriss (Modell-AABB, gedreht wie im Bau) und Vorderpfeil ab etwa 3 px Objektgröße
                form = self.env_shape(o) if radius >= 3.0 else None
                if marked:
                    chosen.append((o, x, y, radius, form, dx, dy))
                    continue
                color = umgebung.objekt_farbe(o, self.env_index)
                if form is not None and form["ecken"] and umgebung.ist_kachel(o, radius / scale):
                    # importierte Kulissenkachel: nur ein dünner Umriss, sonst verdeckt sie Strecke und Bäume
                    line = QColor(color)
                    line.setAlpha(150 if active else 70)
                    painter.setBrush(Qt.NoBrush)
                    painter.setPen(QPen(line, 1, Qt.DashLine))
                    painter.drawPolygon(view_points(form, 0, 0))
                    continue
                if radius < 2.0:
                    points.setdefault(color, []).append(QPointF(x, y))
                    continue
                if color not in colors:
                    fill, line = QColor(color), QColor(color)
                    fill.setAlpha(80 if active else 45)
                    line.setAlpha(220 if active else 120)
                    colors[color] = (QBrush(fill), QPen(line, 1), QPen(line, 1.6))
                brush, pen, arrow_pen = colors[color]
                painter.setBrush(brush)
                painter.setPen(pen)
                if form is not None and form["ecken"]:
                    painter.drawPolygon(view_points(form, 0, 0))
                else:
                    painter.drawEllipse(QPointF(x, y), radius, radius)
                if form is not None:
                    self._draw_front_arrow(painter, to_view, form, scale, arrow_pen, 0, 0)
            for color, pts in points.items():
                pen = QPen(QColor(color), 3)
                pen.setCapStyle(Qt.RoundCap)
                painter.setPen(pen)
                painter.drawPoints(QPolygonF(pts))
            for o, x, y, radius, form, dx, dy in chosen:
                painter.setBrush(QColor(255, 255, 255, 45))
                painter.setPen(QPen(QColor("#FFFFFF"), 2.5))
                if form is not None and form["ecken"]:
                    painter.drawPolygon(view_points(form, dx, dy))
                else:
                    painter.drawEllipse(QPointF(x, y), max(radius, 4.0), max(radius, 4.0))
                if form is not None:
                    self._draw_front_arrow(painter, to_view, form, scale, QPen(QColor("#FFD184"), 2.5), dx, dy)
                painter.setPen(QPen(QColor("#FFD184"), 4))
                painter.drawPoint(QPointF(x, y))
            handle = self.env_turn_handle() if active and document.env_editable else None
            if handle is not None and not offset[0] and not offset[1]:
                grip, centre = handle
                painter.setPen(QPen(QColor("#FFD184"), 1.2, Qt.DashLine))
                painter.drawLine(centre, grip)
                painter.setPen(QPen(QColor("#162331"), 1.5))
                painter.setBrush(QColor("#FFD184"))
                painter.drawEllipse(grip, 6, 6)
            painter.restore()
        if not active:
            return
        painter.save()
        painter.setBrush(Qt.NoBrush)
        if self.env_rubber is not None:
            painter.setPen(QPen(QColor("#9CCC65"), 1, Qt.DashLine))
            painter.setBrush(QColor(156, 204, 101, 40))
            painter.drawRect(QRectF(self.env_rubber["a"], self.env_rubber["b"]).normalized())
        area = self.env_area
        if area is not None:
            painter.setPen(QPen(QColor("#9CCC65"), 1.5, Qt.DashLine))
            painter.setBrush(QColor(156, 204, 101, 45))
            if area["form"] == "rechteck":
                a, b = QPointF(*to_view(area["a"].x(), area["a"].y())), QPointF(*to_view(area["b"].x(), area["b"].y()))
                painter.drawRect(QRectF(a, b).normalized())
            else:
                for p in area["punkte"]:
                    c = QPointF(*to_view(p[0], p[1]))
                    painter.drawEllipse(c, self.env_radius * scale, self.env_radius * scale)
        elif self.env_hover is not None and self.viewport().rect().contains(self.env_hover.toPoint()):
            hover = self.env_hover
            if self.mode == "streuen" and self.env_form == "pinsel":
                painter.setPen(QPen(QColor("#9CCC65"), 1.5, Qt.DashLine))
                painter.drawEllipse(hover, self.env_radius * scale, self.env_radius * scale)
            elif self.mode == "umgebung" and self.terrain_brush:
                r = max(self.terrain_brush["radius_m"] * scale, 4.0)
                painter.setPen(QPen(QColor("#E8C27A"), 1.5, Qt.DashLine))
                painter.drawEllipse(hover, r, r)
                painter.drawEllipse(hover, r * 0.5, r * 0.5)
            elif self.mode == "umgebung" and self.terrain_armed:
                painter.setPen(QPen(QColor(TERRAIN_FARBEN[self.terrain_armed]), 1.5, Qt.DashLine))
                painter.drawEllipse(hover, max(self.terrain_radius * scale, 4.0), max(self.terrain_radius * scale, 4.0))
                painter.drawLine(hover + QPointF(-6, 0), hover + QPointF(6, 0))
                painter.drawLine(hover + QPointF(0, -6), hover + QPointF(0, 6))
            elif self.mode == "umgebung" and self.env_model and self.env_drag is None:
                self._draw_env_candidate(painter, to_view, scale)
        painter.restore()

    def _draw_env_candidate(self, painter, to_view, scale):
        """Grundriss des gewählten Modells an der Maus, rot darunter, was ein Klick ersetzt."""
        kandidat = self.env_candidate()
        if kandidat is None:
            return
        ersetzt = kandidat["ersetzt"]
        if ersetzt:
            painter.setPen(QPen(QColor("#FF5A5A"), 2))
            painter.setBrush(QColor(255, 90, 90, 110))
            for o in self.document.env_objects:
                if o["id"] not in ersetzt:
                    continue
                form, radius = self.env_shape(o), self.env_radius_m(o) * scale          # Pflanzen als Kreis, wie sonst auf der Karte
                if form is not None and form["ecken"] and radius >= 5.0:
                    painter.drawPolygon(QPolygonF([QPointF(*to_view(x, z)) for x, z in form["ecken"]]))
                else:
                    painter.drawEllipse(QPointF(*to_view(o["x"], o["z"])), max(radius, 4.0), max(radius, 4.0))
        painter.setPen(QPen(QColor("#FFFFFF"), 1.5, Qt.DashLine))
        painter.setBrush(Qt.NoBrush)
        radius = (self.env_index.get(self.env_model) or {}).get("radius_m") or umgebung.UNBEKANNT_RADIUS_M
        if kandidat["ecken"] and radius * scale >= 4.0:
            painter.drawPolygon(QPolygonF([QPointF(*to_view(x, z)) for x, z in kandidat["ecken"]]))
        else:
            painter.drawEllipse(self.env_hover, max(radius * scale, 4.0), max(radius * scale, 4.0))

    def _draw_front_arrow(self, painter, to_view, form, scale, pen, dx=0.0, dy=0.0):
        """Pfeil vom Mittelpunkt des Grundrisses über die Vorderseite hinaus (mindestens 10 px lang)."""
        (mx, mz), (vx, vz) = form["mitte"], form["vorne"]
        cx, cy = to_view(mx, mz)
        laenge = max(form["reichweite"] * scale + 6.0, 10.0)
        a = QPointF(cx + dx, cy + dy)
        b = QPointF(a.x() + vx * laenge, a.y() + vz * laenge)
        spitze = min(8.0, laenge * 0.45)
        links = QPointF(b.x() - spitze * (vx * 0.87 - vz * 0.5), b.y() - spitze * (vz * 0.87 + vx * 0.5))
        rechts = QPointF(b.x() - spitze * (vx * 0.87 + vz * 0.5), b.y() - spitze * (vz * 0.87 - vx * 0.5))
        painter.save()
        painter.setPen(pen)
        painter.drawLine(a, b)
        painter.setBrush(pen.color())
        painter.drawPolygon(QPolygonF([b, links, rechts]))
        painter.restore()

    def _draw_terrain(self, painter, to_view, width, height, scale, active):
        """Hügel, Senken und Berge: Kreis mit weichem Verlauf zur Mitte, Höhe als Beschriftung; Fehllage rot umrandet."""
        document = self.document
        shift = document.project.manifest.get("versatz", [0, 0, 0])
        drag = self.terrain_drag if self.terrain_drag and self.terrain_drag["active"] else None
        painter.save()
        for art, f in document.terrain_forms:
            x, y = to_view(f["x"], f["z"])
            chosen = f["id"] == document.terrain_selected
            if drag is not None and drag["id"] == f["id"]:
                x, y = x + self.env_delta.x() * scale, y + self.env_delta.y() * scale
            radius = f["radius_m"] * scale
            if not (-radius - 40 <= x <= width + radius + 40 and -radius - 40 <= y <= height + radius + 40):
                continue
            color = QColor(TERRAIN_FARBEN["senke" if art == "huegel" and f["hoehe_m"] < 0 else art])
            gradient = QRadialGradient(QPointF(x, y), max(radius, 1.0))
            inner, outer = QColor(color), QColor(color)
            inner.setAlpha(110 if active else 60)
            outer.setAlpha(0)
            gradient.setColorAt(0.0, inner)
            gradient.setColorAt(1.0, outer)
            painter.setBrush(QBrush(gradient))
            problem = umgebung.form_problem(art, f, shift)
            line = QColor("#FF6B6B") if problem else QColor("#FFFFFF") if chosen else QColor(color)
            painter.setPen(QPen(line, 2.5 if chosen else 1.2, Qt.SolidLine if chosen else Qt.DashLine))
            painter.drawEllipse(QPointF(x, y), max(radius, 5.0), max(radius, 5.0))
            painter.setPen(QPen(line, 2))
            painter.drawLine(QPointF(x - 5, y), QPointF(x + 5, y))
            painter.drawLine(QPointF(x, y - 5), QPointF(x, y + 5))
            if radius > 18 or chosen:
                painter.setPen(QColor("#F1F5F9" if self.dark else "#162331"))
                text = f"{'▲' if art == 'berge' else ''}{f['hoehe_m']:+.0f} m"
                if chosen and problem:
                    text += "  ·  " + tr(problem)
                painter.drawText(QPointF(x + 8, y - 8), text)
        painter.restore()

    def terrain_nearest(self, position):
        """Kennung des Hügels/Bergs, dessen Mitte (Kreuz, 12 px) oder innerer Bereich (ein Drittel des Radius) unter
        der Ansichtsposition liegt, sonst None. Kleinere Formen gewinnen."""
        to_view = self._to_view()
        scale = abs(self.transform().m11())
        best, best_key = None, None
        for _, f in self.document.terrain_forms:
            x, y = to_view(f["x"], f["z"])
            d = math.hypot(position.x() - x, position.y() - y)
            if d <= max(12.0, f["radius_m"] * scale / 3.0):
                key = (d > 12.0, f["radius_m"], d)
                if best_key is None or key < best_key:
                    best, best_key = f["id"], key
        return best

    def _chip(self, painter, x, y, text, accent=None):
        """Halbtransparentes Schild mit Text (oben Zustand, unten Kontext-Hinweis). Passt der Text nicht in die Karte, bricht er um;
        auf schmalen Karten lief er sonst rechts aus dem Bild (Erstnutzer-Test, Befund 27). Rückgabe: Fläche des Schilds."""
        metrics = painter.fontMetrics()
        platz = max(160, self.viewport().width() - int(x) - 32)
        breite, hoehe = metrics.horizontalAdvance(text), metrics.height()
        if breite > platz:
            box = metrics.boundingRect(QRect(0, 0, platz, 2000), int(Qt.TextWordWrap), text)
            breite, hoehe = min(platz, box.width() + 2), box.height()
        rect = QRectF(x, y, breite + 20, hoehe + 10)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(16, 24, 32, 235) if self.dark else QColor(255, 255, 255, 240))     # Schilder darunter nicht durchscheinen
        painter.drawRoundedRect(rect, 5, 5)
        painter.setPen(QColor(accent) if accent else QColor("#F1F5F9" if self.dark else "#162331"))
        painter.drawText(rect.adjusted(10, 0, -9, 0), int(Qt.AlignVCenter | Qt.AlignLeft | Qt.TextWordWrap), text)
        return rect

    def _scale_length(self):
        """Länge des Maßstabs (Meter, Pixel): runde Zahl, 60–160 Pixel."""
        scale = abs(self.transform().m11())
        meters = next((m for m in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000) if m * scale >= 60), 5000)
        return meters, meters * scale

    def _scale_bar(self, painter, width, height, text_color):
        """Maßstab unten rechts."""
        meters, pixels = self._scale_length()
        if pixels <= 0:
            return
        x1, y = width - 24, height - 22
        x0 = x1 - pixels
        painter.setPen(QPen(text_color, 2))
        painter.drawLine(QPointF(x0, y), QPointF(x1, y))
        painter.drawLine(QPointF(x0, y - 5), QPointF(x0, y + 1))
        painter.drawLine(QPointF(x1, y - 5), QPointF(x1, y + 1))
        label = f"{meters // 1000} km" if meters >= 1000 else f"{meters} m"
        painter.drawText(QRectF(x0, y - 22, pixels, 16), Qt.AlignCenter, label)

    def _draw_preview_marks(self, painter, to_view, text_color):
        painter.save()
        if self.stale:
            painter.setOpacity(.3)
        values = self.preview
        a, b = self.mapFromScene(QPointF(*values["left"][0])), self.mapFromScene(QPointF(*values["right"][0]))
        painter.setPen(QPen(QColor("#101820"), 7))
        painter.drawLine(a, b)
        painter.setPen(QPen(QColor("#FFFFFF"), 3, Qt.DashLine))
        painter.drawLine(a, b)
        if self.highlight == "start":
            painter.setPen(QPen(QColor(255, 209, 132, 150), 13))
            painter.drawLine(a, b)
            painter.setPen(QPen(QColor("#FFFFFF"), 3, Qt.DashLine))
            painter.drawLine(a, b)
        painter.setPen(text_color)
        # Platz belegen: spätere Schilder (DRS, Straight Mode) weichen aus. Gezeichnet wird es zuletzt (``_draw_finish_label``),
        # Boxenplätze und Bänder lagen sonst darüber (Erstnutzer-Test, Befund 28)
        self._ziel_schild = self._finish_box(painter.fontMetrics(), QPointF(a), QPointF(b))
        self._placed.append(self._ziel_schild)
        if self.direction:
            stride = max(1, len(values["pos"]) // 12)
            painter.setPen(QPen(QColor("#F1F5F9"), 2))
            for i in range(0, len(values["pos"]) - 1, stride):
                p, q = values["pos"][i], values["pos"][i + 1]
                origin = QPointF(*to_view(p[0], p[2]))
                angle = math.atan2(q[2] - p[2], q[0] - p[0])
                for delta in (-0.55, 0.55):
                    painter.drawLine(origin, QPointF(origin.x() - 10 * math.cos(angle + delta), origin.y() - 10 * math.sin(angle + delta)))
        stations = values["s"]
        if stations:
            index = min(bisect.bisect_left(stations, self.station), len(stations) - 1)
            if index > 0 and abs(stations[index - 1] - self.station) <= abs(stations[index] - self.station):
                index -= 1
            pos = values["pos"][index]
            painter.setPen(QPen(QColor("#FFD184"), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(QPointF(*to_view(pos[0], pos[2])), 9, 9)
        painter.restore()

    def _finish_box(self, metrics, a, b):
        """Fläche des Schilds „FINISH · 0 m“ neben der Ziellinie a–b: auf der Seite mit den wenigsten Griffen und Boxenplätzen."""
        breite, hoehe = metrics.horizontalAdvance(tr("FINISH · 0 m")) + 8, metrics.height() + 3
        to_view = self._to_view()
        stoerer = [p for _feld, p in self.zone_handles()]
        if self.show_race and self.analysis:
            stoerer += [QPointF(*to_view(x, z)) for x, z in (self.analysis.get("startplaetze") or []) + (self.analysis.get("boxenplaetze") or [])]
        mitte, halb = (a + b) / 2, (a - b) / 2
        lang = max(1.0, math.hypot(halb.x(), halb.y()))
        orte = []
        for vz in (1.0, -1.0):                               # beide Enden der Linie, nah und weiter weg
            for weg in (16.0, 34.0, 56.0):
                p = mitte + halb * (vz * (1.0 + weg / lang))
                orte.append(QRectF(p.x() - breite / 2, p.y() - hoehe / 2, breite, hoehe))
        # Griffe der Auswahl zuerst meiden („FINISH · 0 m“ lag unter „move“; zweiter Erstnutzer-Test, Befund 29), dann einzelne Punkte
        return min(enumerate(orte), key=lambda o: (any(o[1].intersects(r) for r in self._placed),
                                                   sum(o[1].adjusted(-6, -6, 6, 6).contains(p) for p in stoerer), o[0]))[1]

    def _draw_finish_label(self, painter):
        """Schild der Ziellinie über Bändern und Punkten, mit dunklem Hintergrund."""
        box, self._ziel_schild = self._ziel_schild, None
        if box is None:
            return
        painter.setOpacity(.5 if self.stale else 1.0)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(16, 24, 32, 205) if self.dark else QColor(255, 255, 255, 225))
        painter.drawRoundedRect(box, 3, 3)
        painter.setPen(QColor("#F1F5F9" if self.dark else "#162331"))
        painter.drawText(box, Qt.AlignCenter, tr("FINISH · 0 m"))
        painter.setOpacity(1.0)

    # ------------------------------------------------------------------ Fahrlinie (Hintergrundlauf)
    LINE_COLORS = {"b": "#F07878", "r": "#D6A94A", "g": "#5BD08A"}     # Bremsen, Rollen/Teillast, Vollgas

    def _line_path_cache(self):
        if self._line_paths[0] is self.analysis:
            return self._line_paths[1]
        line = self.analysis["linie"]
        paths = {key: QPainterPath() for key in self.LINE_COLORS}
        xs, zs, states = line["x"], line["z"], line["zustand"]
        n = len(xs)
        for i in range(n):
            j = (i + 1) % n
            path = paths.get(states[i])
            if path is None:
                continue
            if i == 0 or states[i - 1] != states[i]:
                path.moveTo(xs[i], zs[i])
            path.lineTo(xs[j], zs[j])
        box = self.analysis.get("boxengasse")
        pit = path_for(list(zip(box["x"], box["z"]))) if box else None
        marker = self.analysis.get("pit_marker")
        pit_marker = path_for(list(zip(marker["x"], marker["z"]))) if marker else None
        boundaries = {}
        for name, lines in (self.analysis.get("pit_markings") or {}).items():
            boundaries[name] = [path_for(points) for points in lines if points]
        self._line_paths = (self.analysis, (paths, pit, pit_marker, boundaries))
        return self._line_paths[1]

    def _draw_analysis_scene(self, painter, to_view):
        """Ideallinie (nach Bremsen/Rollen/Gas gefärbt) und Boxengassenlinie in Szenenkoordinaten."""
        paths, pit, pit_marker, boundaries = self._line_path_cache()
        painter.save()
        if self.analysis_stale:
            painter.setOpacity(.35)
        painter.setBrush(Qt.NoBrush)
        if self.show_race and pit_marker is not None:
            painter.setPen(cosmetic("#F0A040", 3.5))
            painter.drawPath(pit_marker)
        if self.show_race and pit is not None:
            painter.setPen(cosmetic("#F0A040", 2, Qt.DashLine))
            painter.drawPath(pit)
        if self.show_race:
            for lines in boundaries.values():
                for boundary in lines:
                    painter.setPen(cosmetic("#101820", 4))
                    painter.drawPath(boundary)
                    painter.setPen(cosmetic("#FFFFFF", 2))
                    painter.drawPath(boundary)
            painter.save()
            painter.resetTransform()
            for ends in (self.analysis.get("pit_boundary_markers") or {}).values():
                for point in ends:
                    p = QPointF(*to_view(*point))
                    painter.setPen(QPen(QColor("#101820"), 1.5))
                    painter.setBrush(QColor("#FFFFFF"))
                    painter.drawRect(QRectF(p.x() - 5, p.y() - 5, 10, 10))
            painter.restore()
        if self.show_line:
            for key, path in paths.items():
                pen = cosmetic(self.LINE_COLORS[key], 2.5)
                pen.setCapStyle(Qt.RoundCap)
                painter.setPen(pen)
                painter.drawPath(path)
        painter.restore()

    def _im_bild(self, box):
        """Schild ganz ins Bild schieben, wenn seine Stelle sichtbar ist („Straight Mode 2 (Automa“ am Rand; Befund 30)."""
        bild = QRectF(self.viewport().rect()).adjusted(3, 3, -3, -3)
        if not bild.intersects(box) or box.width() > bild.width() or box.height() > bild.height():
            return box
        return box.translated(min(0.0, bild.right() - box.right()) + max(0.0, bild.left() - box.left()),
                              min(0.0, bild.bottom() - box.bottom()) + max(0.0, bild.top() - box.top()))

    def _free_box(self, point, width, height, metrics):
        """Platz für eine Beschriftung ohne Überlappung (bis zu fünf Ausweichlagen), sonst None."""
        for dx, dy in ((0, 0), (0, height + 2), (0, -height - 2), (14, 2 * height + 4), (14, -2 * height - 4)):
            box = self._im_bild(QRectF(point.x() + dx, point.y() + dy - metrics.ascent() - 2, width, height))
            if not any(box.intersects(other) for other in self._placed):
                self._placed.append(box)
                return box
        return None

    def _label(self, painter, point, text, color, force=False):
        metrics = painter.fontMetrics()
        width, height = metrics.horizontalAdvance(text) + 8, metrics.height() + 3
        box = self._free_box(point, width, height, metrics)
        if box is None:
            if not force:
                return None
            box = self._im_bild(QRectF(point.x(), point.y() - metrics.ascent() - 2, width, height))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(16, 24, 32, 205) if self.dark else QColor(255, 255, 255, 225))
        painter.drawRoundedRect(box, 3, 3)
        painter.setPen(QColor(color))
        painter.drawText(QPointF(box.left() + 4, box.top() + metrics.ascent() + 2), text)
        return box

    def _draw_analysis_marks(self, painter, to_view, text_color):
        """Kurvennummern, Bremspunkte, Entfernungstafeln, Startplätze, Boxen und Sektorgrenzen."""
        a = self.analysis
        scale = abs(self.transform().m11())            # Pixel je Meter
        painter.save()
        if self.analysis_stale:
            painter.setOpacity(.4)
        if self.show_race:
            painter.setPen(Qt.NoPen)
            grid_size = 5.5 if self.highlight == "grid" else 3.0
            for points, color, size in ((a.get("startplaetze") or [], "#F1F5F9", grid_size),
                                        (a.get("boxenplaetze") or [], "#F0A040", 3.5)):
                painter.setBrush(QColor(color))
                for x, z in points:
                    painter.drawEllipse(QPointF(*to_view(x, z)), size, size)
            if self.preview.get("left") and self.preview.get("right"):
                for sector in a.get("sektoren") or []:
                    if sector["nummer"] == 1:
                        continue                         # Sektor 1 beginnt an der Ziellinie
                    i = self.station_at(sector["s_start"])
                    p = QPointF(*to_view(*self.preview["left"][i]))
                    q = QPointF(*to_view(*self.preview["right"][i]))
                    painter.setPen(QPen(QColor("#E3C341"), 6 if self.highlight == "sektoren" else 3))
                    painter.drawLine(p, q)
                    self._label(painter, p + QPointF(6, -6), "S%d" % sector["nummer"], "#E3C341", force=True)
            exit_marker = a.get("pit_exit_marker")
            if exit_marker:
                p = QPointF(*to_view(*exit_marker))
                painter.setPen(QPen(QColor("#FFFFFF"), 2))
                painter.setBrush(QColor("#F0A040"))
                painter.drawRect(QRectF(p.x() - 8, p.y() - 8, 16, 16))
        if self.show_line:
            for zone in a.get("bremszonen") or []:
                p = QPointF(*to_view(zone["x"], zone["z"]))
                painter.setPen(QPen(QColor("#101820"), 1))
                painter.setBrush(QColor("#F07878"))
                painter.drawPolygon(QPolygonF([p + QPointF(-6, -9), p + QPointF(6, -9), p]))
                if scale >= 1.2:                         # km/h erst beim Hineinzoomen (sonst überladen)
                    self._label(painter, p + QPointF(8, -8), tr("{v_start:.0f}→{v_ende:.0f} km/h", v_start=zone['v_start'], v_ende=zone['v_ende']), "#F07878")
            for bollard in a.get("poller") or []:                # Eckpoller (kurven.einzeln), orange wie im Spiel
                p = QPointF(*to_view(bollard["x"], bollard["z"]))
                painter.setPen(QPen(QColor("#101820"), 1))
                painter.setBrush(QColor("#F59E0B"))
                painter.drawEllipse(p, 3.5, 3.5)
            for board in a.get("tafeln") or []:
                p = QPointF(*to_view(board["x"], board["z"]))
                painter.setPen(QPen(QColor("#101820"), 1))
                painter.setBrush(QColor("#F1F5F9"))
                painter.drawRect(QRectF(p.x() - 3, p.y() - 3, 6, 6))
                if scale >= 1.5:
                    self._label(painter, p + QPointF(6, 4), str(board["meter"]), "#F1F5F9")
        if self.show_turns:
            shown = set()
            for curve in a.get("kurven") or []:
                if curve["spiel"] in shown:
                    continue
                shown.add(curve["spiel"])
                pos = self.preview["pos"][self.station_at(curve["s_scheitel"])]
                box = self._label(painter, QPointF(*to_view(pos[0], pos[2])) + QPointF(10, -10), "T%d" % curve["spiel"],
                                  "#FFD184", force=True)
                self._turn_hits.append((box, curve["spiel"]))
        if self.focus_curve is not None:
            curve = self.focus_curve
            pos = self.preview["pos"][self.station_at(curve["s_scheitel"])]
            p = QPointF(*to_view(pos[0], pos[2]))
            painter.setPen(QPen(QColor("#FFD184"), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(p, 14, 14)
            self._label(painter, p + QPointF(18, 26), curve.get("info", ""), "#FFD184", force=True)
        painter.restore()

    # ------------------------------------------------------------------ DRS / Straight Mode
    ZONE_FARBEN = {"drs": "#3DDC84", "xmode": "#B67CFF", "box": "#F0A040"}
    ZONE_FELDER = {"drs": (("erkennung_m", "det"), ("aktivierung_m", "a"), ("ende_m", "b")),
                   "xmode": (("von_m", "a"), ("bis_m", "b")),
                   "box": (("einfahrt_vor_start_m", "a"), ("ausfahrt_nach_start_m", "b"),
                           ("limiter_release_m", "c"), ("limiter_start_m", "i"), ("anlauf_m", "f"),
                           ("einfahrt_spur_m", "g"),
                           ("pit_entry_boundary_m", "d"),
                           ("pit_exit_boundary_m", "e"),
                           ("ausfahrt_spur_m", "h"))}

    def _length(self):
        stations = self.preview["s"]
        return float(self.preview.get("length") or (stations[-1] if stations else 1.0))

    def station_at(self, s):
        """Index der Vorschau-Station (Meter ab Ziel) am nächsten zu s."""
        stations = self.preview["s"]
        s %= self._length()
        i = min(bisect.bisect_left(stations, s), len(stations) - 1)
        if i > 0 and abs(stations[i - 1] - s) <= abs(stations[i] - s):
            i -= 1
        return i

    def station_from_view(self, point):
        """Station ab Ziel des Mittellinienpunkts, der einer Ansichtsposition am nächsten liegt."""
        to_view = self._to_view()
        px, py = point.x(), point.y()
        pos, stations = self.preview["pos"], self.preview["s"]
        best, best_d = 0, float("inf")
        for i, p in enumerate(pos):
            x, y = to_view(p[0], p[2])
            d = (x - px) ** 2 + (y - py) ** 2
            if d < best_d:
                best, best_d = i, d
        return float(stations[best])

    @staticmethod
    def _offset(piece, px):
        """Polylinie in der Ansicht um px Pixel nach links (Fahrtrichtung) versetzen."""
        if not px or len(piece) < 2:
            return piece
        out = []
        for i, p in enumerate(piece):
            a, b = piece[max(0, i - 1)], piece[min(len(piece) - 1, i + 1)]
            dx, dy = b.x() - a.x(), b.y() - a.y()
            n = max(1e-6, (dx * dx + dy * dy) ** .5)
            out.append(QPointF(p.x() + dy / n * px, p.y() - dx / n * px))
        return out

    def _zone_polyline(self, a, b, to_view):
        stations, pos = self.preview["s"], self.preview["pos"]
        length = self._length()
        span = (b - a) % length
        pieces, current = [], []
        for i, s in enumerate(stations):
            if (s - a) % length <= span:
                current.append(QPointF(*to_view(pos[i][0], pos[i][2])))
            elif current:
                pieces.append(current)
                current = []
        if current:
            if pieces and (stations[0] - a) % length <= span:   # über die Ziellinie: Enden verbinden
                pieces[0] = current + pieces[0]
            else:
                pieces.append(current)
        return pieces

    def zone_at(self, position):
        """(art, index) der Zone, deren Schild unter einer Ansichtsposition liegt, sonst None. Ein gewählter Punkt in Griffweite und jeder
        genau getroffene Punkt gehen vor: Der Rechtsklick auf einen Punkt der Geraden öffnete sonst das Menü der Zone (zweiter
        Erstnutzer-Test, Befund 19)."""
        index, abstand = self.nearest_object(position)
        if abstand < (16 if index in self.document.selected_indices else 8):
            return None
        for zone in self.zones if self.show_zones else ():
            schild, anchor = zone.get("_schild"), zone.get("_anchor")
            if schild is None and anchor is not None and not self.show_labels:          # ohne Schilder die Stelle, an der eins stünde
                schild = QRectF(anchor.x() - 5, anchor.y() + (-30 if zone["art"] == "xmode" else 8), 90, 24)
            if schild is not None and schild.contains(position):
                return zone["art"], zone["index"]
        return None

    def zone_handles(self):
        """[(feld, Ansichtspunkt)] der gewählten eigenen Zone."""
        if not self.preview or not self.preview.get("s") or self.zone_selected is None:
            return []
        zone = next((z for z in self.zones if (z["art"], z["index"]) == self.zone_selected and not z["auto"]), None)
        if zone is None:
            return []
        to_view = self._to_view()
        out = []
        for feld, key in self.ZONE_FELDER[zone["art"]]:
            if zone.get(key) is None:
                continue
            if zone["art"] == "box" and feld in (
                "pit_entry_boundary_m", "pit_exit_boundary_m", "anlauf_m",
                "einfahrt_spur_m", "ausfahrt_spur_m",
            ):
                side_name = "exit" if feld in ("pit_exit_boundary_m", "ausfahrt_spur_m") else "entry"
                if feld in ("einfahrt_spur_m", "ausfahrt_spur_m"):
                    markers = (self.analysis or {}).get("pit_ai_merge_markers") or {}
                    point = markers.get(side_name)
                    if point and self.zone_drag != (zone["art"], zone["index"], feld) and not self.analysis_stale:
                        out.append((feld, QPointF(*to_view(*point))))
                        continue
                else:
                    markers = (self.analysis or {}).get("pit_boundary_markers") or {}
                    ends = markers.get(side_name) or []
                    dragging = self.zone_drag == (zone["art"], zone["index"], feld)
                    if ends and not dragging and not self.analysis_stale:
                        point = ends[0] if feld == "pit_entry_boundary_m" else ends[-1]
                        out.append((feld, QPointF(*to_view(*point))))
                        continue
            i = self.station_at(zone[key])
            p = self.preview["pos"][i]
            x, z = p[0], p[2]
            pit_entry = self.preview.get("pit_entry")
            if zone["art"] == "box" and pit_entry and feld in ("pit_entry_boundary_m", "anlauf_m"):
                left = zone.get("seite") == "links"
                half_width = self.preview["wl" if left else "wr"][i]
                if feld == "pit_entry_boundary_m":
                    offset = max(0.0, half_width - pit_entry["inset_m"])
                else:
                    offset = half_width + pit_entry["gap_m"]
                nx, nz = self.preview["normal"][i]
                sign = 1 if left else -1
                x += sign * offset * nx
                z += sign * offset * nz
            out.append((feld, QPointF(*to_view(x, z))))
        return out

    def _draw_zones(self, painter, to_view):
        if not self.zones or not self.show_zones or not self.preview.get("s"):
            return
        painter.save()
        for zone in self.zones:
            color = QColor(self.ZONE_FARBEN[zone["art"]])
            selected = (zone["art"], zone["index"]) == self.zone_selected
            color.setAlpha(110 if zone["auto"] else 230 if selected else 170)
            pen = QPen(color, {"xmode": 14, "box": 6}.get(zone["art"], 8), Qt.DashLine if zone["auto"] else Qt.SolidLine)
            pen.setCapStyle(Qt.FlatCap)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            # DRS seitlich versetzt, damit es neben einer Straight-Mode-Zone sichtbar bleibt; Boxengasse auf ihrer Seite
            shift = {"drs": 13, "box": 20 if zone.get("seite") == "links" else -20}.get(zone["art"], 0)
            pieces = [self._offset(piece, shift) for piece in self._zone_polyline(zone["a"], zone["b"], to_view)]
            for piece in pieces:
                if len(piece) > 1:
                    painter.drawPolyline(QPolygonF(piece))
            if zone.get("det") is not None:
                p = self.preview["pos"][self.station_at(zone["det"])]
                painter.setPen(QPen(color, 3))
                painter.drawEllipse(QPointF(*to_view(p[0], p[2])), 5, 5)
            zone["_anchor"] = pieces[0][len(pieces[0]) // 2] if pieces and pieces[0] else None
            zone["_schild"] = None
            if selected and zone.get("lim_bereiche"):
                self._draw_limit_ranges(painter, zone, shift, to_view)
        # Beschriftungen nach allen Bändern, mit dunklem Hintergrund (lesbar über Bändern und Linien)
        for zone in self.zones:
            anchor = zone.get("_anchor")
            if anchor is None or not self.show_labels:
                continue
            text = zone["label"] + (tr(" (automatic)") if zone["auto"] else "")
            pos = anchor + (QPointF(10, -14) if zone["art"] == "xmode" else QPointF(10, 24))
            selected = (zone["art"], zone["index"]) == self.zone_selected
            zone["_schild"] = self._label(painter, pos, text, QColor(self.ZONE_FARBEN[zone["art"]]).lighter(130).name(), force=selected)
        if self.zone_selected is not None:
            for field, point in self.zone_handles():
                if field in ("pit_entry_boundary_m", "pit_exit_boundary_m"):
                    painter.setPen(QPen(QColor("#101820"), 1.5))
                    painter.setBrush(QColor("#FFFFFF"))
                    painter.drawRect(QRectF(point.x() - 5, point.y() - 5, 10, 10))
                elif field in ("einfahrt_spur_m", "ausfahrt_spur_m"):
                    painter.setPen(QPen(QColor("#101820"), 1.5))
                    painter.setBrush(QColor("#45D6C5"))
                    painter.drawEllipse(QPointF(point.x(), point.y()), 7, 7)
                else:
                    painter.setPen(QPen(QColor("#F1F5F9"), 2))
                    painter.setBrush(QColor(self.ZONE_FARBEN[self.zone_selected[0]]))
                    painter.drawRect(QRectF(point.x() - 6, point.y() - 6, 12, 12))
        painter.restore()

    LIMIT_FARBEN = {"limiter_start_m": "#FDE68A", "limiter_release_m": "#FCA5A5"}

    def _draw_limit_ranges(self, painter, zone, shift, to_view):
        """Spielraum der beiden Tempolimit-Linien als schmale Linien neben der orangen Gassenlinie, mit Endstrichen:
        Beginn innen (zur Strecke), Ende außen. Weiter lassen sie sich nicht ziehen (sonst verschiebt der Bau sie, BO-10)."""
        aussen = 1.0 if shift > 0 else -1.0
        self.limit_ranges_drawn = {}
        for feld, versatz in (("limiter_start_m", -8.0), ("limiter_release_m", 8.0)):
            s0, s1 = zone["lim_bereiche"][feld]
            farbe = QColor(self.LIMIT_FARBEN[feld])
            for piece in self._zone_polyline(s0, s1, to_view):
                piece = self._offset(piece, shift + aussen * versatz)
                if len(piece) < 2:
                    continue
                painter.setPen(QPen(farbe, 2))
                painter.drawPolyline(QPolygonF(piece))
                for a, b in ((piece[0], piece[1]), (piece[-1], piece[-2])):
                    dx, dy = b.x() - a.x(), b.y() - a.y()
                    n = max(1e-6, (dx * dx + dy * dy) ** .5)
                    q = QPointF(-dy / n * 7, dx / n * 7)
                    painter.setPen(QPen(farbe, 3))
                    painter.drawLine(a - q, a + q)
            self.limit_ranges_drawn[feld] = (s0, s1)          # für Tests: zuletzt gezeichnete Bereiche

    def _draw_pit_boundary_handles(self, painter, to_view):
        """Keep all pit setting controls visible when the zone layer is hidden."""
        if self.zone_selected != ("box", 0) or not self.preview or not self.preview.get("s"):
            return
        painter.save()
        painter.setPen(QPen(QColor("#101820"), 1.5))
        for field, point in self.zone_handles():
            if field in ("pit_entry_boundary_m", "pit_exit_boundary_m"):
                painter.setPen(QPen(QColor("#F0A040"), 2))
                painter.setBrush(QColor("#FFFFFF"))
                painter.drawRect(QRectF(point.x() - 7, point.y() - 7, 14, 14))
            elif field in ("einfahrt_spur_m", "ausfahrt_spur_m"):
                painter.setPen(QPen(QColor("#101820"), 1.5))
                painter.setBrush(QColor("#45D6C5"))
                painter.drawEllipse(QPointF(point.x(), point.y()), 8, 8)
            else:
                painter.setPen(QPen(QColor("#F1F5F9"), 2))
                painter.setBrush(QColor("#F0A040"))
                painter.drawRect(QRectF(point.x() - 6, point.y() - 6, 12, 12))
        painter.restore()

    CAMERA_FARBE = "#C4B5FD"

    def _draw_cameras(self, painter, to_view):
        """Auslösezonen als Balken quer über der Strecke, Kameras als Rauten; gepunktete Linien zeigen, welche Kameras
        eine Zone laut EventGraph schaltet (oft zufällig eine von mehreren)."""
        self._camera_hits = []
        # Nur die Ebene „Kameras“ entscheidet (29.11.2026, Nutzer: Kameras verschwanden beim Abhaken nicht, solange eine
        # Gruppe gewählt oder das Werkzeug Kameras aktiv war). Kategorie und Werkzeug schalten die Ebene beim Öffnen ein.
        if not self.cameras or not self.show_cameras:
            return
        painter.save()
        drag = self.camera_drag if self.camera_drag and self.camera_drag.get("aktiv") else None

        def ansicht(e):
            if drag is not None and e["name"] == drag["name"]:
                if e["template"].startswith("TriggerZone"):
                    return drag.get("ansicht_zone") or to_view(e["position"][0], e["position"][2])
                return drag["punkt"].x(), drag["punkt"].y()
            return to_view(e["position"][0], e["position"][2])
        je_name = {e["name"]: e for e in self.cameras}
        zonen = [e for e in self.cameras if e["template"].startswith("TriggerZone")]
        gewaehlt_namen = set()
        for z in zonen:
            if z["gruppe"] == self.camera_group:
                gewaehlt_namen.add(z["name"])
                gewaehlt_namen.update(z.get("kameras") or [])
        for z in zonen:                                   # Verknüpfungen zuerst (unter den Symbolen)
            for name in z.get("kameras") or []:
                k = je_name.get(name)
                if k is None:
                    continue
                aktiv = z["name"] in gewaehlt_namen
                farbe = QColor("#7C8796" if z["aus"] else ("#F1F5F9" if aktiv else self.CAMERA_FARBE))
                farbe.setAlpha(230 if aktiv else 120)
                painter.setPen(QPen(farbe, 1.5 if aktiv else 1, Qt.DotLine))
                painter.drawLine(QPointF(*ansicht(z)), QPointF(*ansicht(k)))
        for e in self.cameras:
            gewaehlt = e["name"] in gewaehlt_namen
            farbe = QColor("#7C8796" if e["aus"] else ("#F1F5F9" if gewaehlt else self.CAMERA_FARBE))
            x, y = ansicht(e)
            if e["template"].startswith("TriggerZone"):
                q = e.get("quer") or [1.0, 0.0, 0.0]
                skala = to_view(1.0, 0.0)[0] - to_view(0.0, 0.0)[0]
                a = (x - 12 * q[0] * skala, y - 12 * q[2] * skala)
                b = (x + 12 * q[0] * skala, y + 12 * q[2] * skala)
                pen = QPen(farbe, 5 if gewaehlt else 3, Qt.DashLine if e["aus"] else Qt.SolidLine)
                pen.setCapStyle(Qt.FlatCap)
                painter.setPen(pen)
                painter.drawLine(QPointF(*a), QPointF(*b))
            elif e["template"] != "Spline":
                r = 6 if gewaehlt else 4
                painter.setPen(QPen(QColor("#101820"), 1))
                painter.setBrush(farbe)
                painter.drawPolygon(QPolygonF([QPointF(x, y - r), QPointF(x + r, y), QPointF(x, y + r), QPointF(x - r, y)]))
            self._camera_hits.append((QPointF(x, y), e["gruppe"], e["name"], e["template"]))
        if self.camera_group is not None and self.show_labels:
            z = next((z for z in zonen if z["gruppe"] == self.camera_group), None)
            if z is not None:
                self._label(painter, QPointF(*to_view(z["position"][0], z["position"][2])) + QPointF(10, -14),
                            self.camera_group, self.CAMERA_FARBE, force=True)
        painter.restore()

    def camera_at(self, position, radius=9.0):
        """Kameragruppe unter dem Mauszeiger (Zone oder Kamera) oder None."""
        treffer = self.camera_hit(position, radius)
        return treffer[0] if treffer else None

    def camera_hit(self, position, radius=9.0):
        """(Gruppe, Instanzname, Vorlage) unter dem Mauszeiger oder None; Kameras vor Zonen."""
        best, best_d = None, radius
        for point, gruppe, name, template in self._camera_hits:
            d = math.hypot(point.x() - position.x(), point.y() - position.y()) - (2.0 if "Zone" not in template else 0.0)
            if d < best_d:
                best, best_d = (gruppe, name, template), d
        return best

    def _zone_auf_strecke(self, position):
        """Nächster Punkt der Vorschau-Mittellinie zu einem Ansichtspunkt (Ansichtskoordinaten) für das Ziehen einer Zone."""
        if not self.preview or not self.preview.get("pos"):
            return None
        to_view = self._to_view()
        best, best_d = None, float("inf")
        for p in self.preview["pos"]:
            x, y = to_view(p[0], p[2])
            d = (x - position.x()) ** 2 + (y - position.y()) ** 2
            if d < best_d:
                best, best_d = (x, y), d
        return best

    def _grip_boxes(self, metrics):
        """Flächen der beiden Griffe der Auswahl samt Beschriftung, leer ohne sichtbare Griffe."""
        if self.rotate_center is not None or self.drag_point is not None or self.rubber_origin is not None or self.mode != "auswahl":
            return []
        handle = self.rotation_handle()
        if handle is None:
            return []
        dreh, schieb = handle[0], self.move_handle()
        links, rechts = metrics.horizontalAdvance(tr("move")) + 17, metrics.horizontalAdvance(tr("rotate")) + 14
        return [QRectF(schieb.x() - links, schieb.y() - 12, links + 12, 24), QRectF(dreh.x() - 9, dreh.y() - 11, rechts + 9, 22)]

    def _draw_rotation(self, painter, to_view, text_color):
        if self.rotate_center is not None:
            center = QPointF(*to_view(self.rotate_center.x(), self.rotate_center.y()))
            painter.setPen(QPen(QColor("#FFD184"), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawLine(center + QPointF(-8, 0), center + QPointF(8, 0))
            painter.drawLine(center + QPointF(0, -8), center + QPointF(0, 8))
            if self.drag_point is not None:
                painter.setPen(QPen(QColor("#FFD184"), 1, Qt.DashLine))
                painter.drawLine(center, self.mapFromScene(self.drag_point))
            painter.setPen(text_color)
            painter.drawText(center + QPointF(12, -12), dezimal(f"{math.degrees(self.rotate_angle):+.1f}°"))
            return
        if self.drag_point is not None or self.rubber_origin is not None or self.mode != "auswahl":
            return                                         # Griffe wirken nur im Auswahlwerkzeug
        handle = self.rotation_handle()
        if handle is None:
            return
        point, box = handle
        painter.setPen(QPen(QColor("#FFD184"), 1, Qt.DashLine))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(box)
        painter.drawLine(QPointF(box.center().x(), box.top()), point)
        painter.setPen(QPen(QColor("#FFD184"), 2))
        painter.setBrush(QColor("#101820"))
        painter.drawEllipse(point, 7, 7)
        painter.setPen(text_color)
        painter.drawText(point + QPointF(12, 5), tr("rotate"))
        self._draw_move_handle(painter, self.move_handle(), text_color)

    def _draw_move_handle(self, painter, point, text_color):
        """Verschiebegriff: Quadrat mit Kreuzpfeilen, Beschriftung links daneben."""
        painter.setPen(QPen(QColor("#FFD184"), 2))
        painter.setBrush(QColor("#101820"))
        painter.drawRoundedRect(QRectF(point.x() - 10, point.y() - 10, 20, 20), 4, 4)
        painter.setPen(QPen(QColor("#FFD184"), 1.4))
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            tip = point + QPointF(7 * dx, 7 * dy)
            painter.drawLine(point, tip)
            for side in (-1, 1):
                painter.drawLine(tip, point + QPointF(4.5 * dx + 2.5 * side * dy, 4.5 * dy + 2.5 * side * dx))
        painter.setPen(text_color)
        text = tr("move")
        painter.drawText(point + QPointF(-15 - painter.fontMetrics().horizontalAdvance(text), 5), text)

    # ------------------------------------------------------------------ Eingaben
    def wheelEvent(self, event):
        if self.drag_point is not None and self.weiches_ziehen():
            schritte = event.angleDelta().y() * (-1 if event.inverted() else 1)
            if schritte:
                self._zug_stufe(schritte)
            event.accept()
            return
        self._eingepasst = False
        if (event.modifiers() & Qt.ControlModifier and self.mode in ENV_MODES and self.document.env_selected
                and self.document.env_editable):
            # Strg+Rad dreht die gewählten Umgebungsobjekte: 5° je Raste, mit Umschalt 1°
            point = event.angleDelta()
            delta = point.y() if abs(point.y()) >= abs(point.x()) else point.x()
            if event.inverted():
                delta = -delta
            if delta:
                schritt = 1.0 if event.modifiers() & Qt.ShiftModifier else 5.0
                self.env_rotate_selection(schritt * delta / 120.0)
            event.accept()
            return
        if (event.modifiers() & Qt.AltModifier and event.modifiers() & Qt.ShiftModifier
                and self.livemap is not None):
            # Windows meldet Umschalt+Rad als waagerechtes Rad: angleDelta.x ist gesetzt, y bleibt 0.
            point = event.angleDelta()
            if point.x() == 0 and point.y() == 0:
                point = event.pixelDelta()
            delta = point.y() if abs(point.y()) >= abs(point.x()) else point.x()
            if event.inverted():
                delta = -delta
            scene = self.mapToScene(event.position().toPoint())
            if self.livemap.wheel(delta, scene.x(), scene.y()):
                event.accept()
                return
        # Stufenlos nach Raddrehung (120 = eine Raste = Faktor 1,2): Touchpads und feine Räder melden viele kleine
        # Schritte, die früher je 1,2 zoomten (eine Raste ≈ Faktor 4). Untergrenze: Szene füllt das Fenster, sonst
        # zentriert Qt sie und der Punkt unter der Maus springt weg.
        delta = event.angleDelta().y() or event.pixelDelta().y()
        if delta:
            r = self.sceneRect()
            vp = self.viewport()
            minimum = max(0.02, vp.width() / r.width(), vp.height() / r.height())
            scale = self.transform().m11()
            target = min(50.0, max(minimum, scale * 1.2 ** (delta / 120.0)))
            if abs(target - scale) > 1e-9:
                # Anker selbst setzen: AnchorUnderMouse nimmt die letzte Mausbewegung, nicht die Radposition
                pos = event.position().toPoint()
                vorher = self.mapToScene(pos)
                anker = self.transformationAnchor()
                self.setTransformationAnchor(QGraphicsView.NoAnchor)
                self.scale(target / scale, target / scale)
                self.setTransformationAnchor(anker)
                nachher = self.mapToScene(pos)
                mitte = self.mapToScene(self.viewport().rect().center())
                self.centerOn(mitte + (vorher - nachher))
        event.accept()

    def nearest_object(self, point):
        positions = self.object_positions()
        if not positions:
            return -1, float("inf")
        to_view = self._to_view()
        px, py = point.x(), point.y()
        best, best_d = -1, float("inf")
        for i, p in enumerate(positions):
            x, y = to_view(p[0], p[2])
            d = abs(x - px) + abs(y - py)
            if d < best_d:
                best, best_d = i, d
        return best, best_d

    def mousePressEvent(self, event):
        self.setFocus()
        if (self.livemap is not None and event.button() == Qt.LeftButton
                and event.modifiers() & Qt.AltModifier):
            scene = self.mapToScene(event.position().toPoint())
            if self.livemap.begin_drag(scene.x(), scene.y()):
                event.accept()
                return
        if event.button() == Qt.MiddleButton or (event.button() == Qt.LeftButton and self.space):
            self.pan_origin = event.position()
            self.setCursor(Qt.ClosedHandCursor)
            return
        if event.button() == Qt.RightButton:
            if event.buttons() & (Qt.LeftButton | Qt.MiddleButton):
                event.accept()                             # während eines anderen Zugs: weder Menü noch Verschieben
                return
            # erst beim Loslassen entscheiden: gezogen = verschoben, sonst Kontextmenü (UX K1/K3)
            self.right_press = QPointF(event.position())
            self.right_dragged = False
            event.accept()
            return
        if event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
            return
        if self.show_issues and self._issue_hits and not event.modifiers():
            issue = self.issue_hit(event.position())
            if issue is not None and self.nearest_object(event.position())[1] < 10:
                issue = None                    # Punkt unter der Maus hat Vorrang vor dem Marker daneben
            if issue is not None:
                self.issue_clicked.emit(issue)
                event.accept()
                return
        scene_point = self.mapToScene(event.position().toPoint())
        if self.mode in ENV_MODES:
            self._env_press(event, scene_point)
            return
        if self.mode == "kameras":
            treffer = self.camera_hit(event.position())
            if treffer is not None:
                gruppe, name, template = treffer
                self.camera_clicked.emit(gruppe)
                if not self.document.project.readonly:
                    self.camera_drag = {"name": name, "template": template, "punkt": event.position(),
                                        "start": event.position(), "aktiv": False}
            return
        if self.mode == "nachzeichnen":
            if self.trace is not None and not self.document.project.readonly:
                self.trace.druecken(scene_point.x(), scene_point.y(), event.position(), self._to_view())
            return
        if self.mode == "punkte" and self.document.ml.get("art") == "kontrollpunkte":
            if not self.document.project.closed:
                self.document.insert(scene_point.x(), scene_point.y())
                return
            # Geschlossene Runde: an der nächsten Stelle einfügen wie der Doppelklick (bis 28.12.2026 hinter dem gewählten Punkt,
            # die Strecke schoss quer übers Gelände); auf einem Punkt wählen und ziehen
            if self.nearest_object(event.position())[1] >= 16:
                self.insert_at(scene_point)
                return
        for box, number in self._turn_hits:
            if box is not None and box.adjusted(-3, -3, 3, 3).contains(event.position()):
                self.turn_clicked.emit(number)
                return
        gruppe = self.camera_at(event.position()) if self.show_cameras else None
        if gruppe is not None:
            self.camera_clicked.emit(gruppe)
            return
        for feld, point in self.zone_handles():
            if (point - event.position()).manhattanLength() < 14:
                self.zone_drag = (self.zone_selected[0], self.zone_selected[1], feld)
                self.press_position = event.position()
                self.setCursor(Qt.SizeAllCursor)
                return
        grip = self.grip_at(event.position())
        zone = self.zone_at(event.position()) if grip is None else None
        if zone is not None:
            self.zone_clicked.emit(*zone)
            return
        if grip == "schieben":
            self.click_single = None
            self._start_group_drag(event)
            return
        if grip == "drehen":
            frame = self.rotation_frame()
            self.rotate_center = QPointF((frame[0] + frame[2]) / 2, (frame[1] + frame[3]) / 2)
            self.rotate_start = math.atan2(scene_point.y() - self.rotate_center.y(), scene_point.x() - self.rotate_center.x())
            self.rotate_angle = 0.0
            self.press_position = event.position()
            self.drag_point = scene_point
            self.setCursor(Qt.CrossCursor)
            self.viewport().update()
            return
        index, distance = self.nearest_object(event.position())
        self.drag_handle = "end"
        selected = self.document.selected
        if 0 <= selected < len(self.input["segments"]) and self.document.ml["segmente"][selected]["typ"] == "bogen":
            middle = self.input["segments"][selected]["middle"]
            mid = self.mapFromScene(QPointF(middle[0], middle[2]))
            if (mid - event.position().toPoint()).manhattanLength() < 14:
                index, distance, self.drag_handle = selected, 0, "middle"
        if distance < 16:
            self._click_select(index, event.modifiers())
            if index in self.document.selected_indices and self.document.ml.get("art") in ("segmente", "kontrollpunkte") and not self.document.project.readonly:
                self.drag_index = index
                self.press_position = event.position()
                self.drag_geometry = self.input if self.document.ml.get("art") == "segmente" else None
                self.drag_group = self.drag_click_clears = False
        elif not event.modifiers() and self.marked_line_at(event.position()):
            self.click_single = None
            self.station_press = QPointF(event.position())
            self._start_group_drag(event, click_clears=True)
        elif self.input["segments"]:
            click = event.position()
            to_view = self._to_view()
            best, best_distance = -1, 12.
            for i, entry in enumerate(self.input["segments"]):
                pts = [to_view(p[0], p[2]) for p in self.input["pos"][entry["first"]:entry["last"] + 1]]
                for a, b in zip(pts, pts[1:]):
                    dx, dy = b[0] - a[0], b[1] - a[1]
                    t = max(0, min(1, ((click.x() - a[0]) * dx + (click.y() - a[1]) * dy) / max(1, dx * dx + dy * dy)))
                    d = math.hypot(click.x() - a[0] - t * dx, click.y() - a[1] - t * dy)
                    if d < best_distance:
                        best, best_distance = i, d
            if best >= 0:
                self._click_select(best, event.modifiers())
                if not event.modifiers():
                    self.station_press = QPointF(event.position())
                if not event.modifiers() and self.document.rotatable() == "strecke" and len(self.document.selected_indices) > 1:
                    self._start_group_drag(event)          # ganze Strecke gewählt: an jeder Stelle der Linie ziehen
            else:
                self._start_rubber(event)
        else:
            self._start_rubber(event)

    def _click_select(self, index, modifiers):
        self.click_single = None
        selected = self.document.selected_indices
        if modifiers & Qt.ControlModifier:
            self.document.select_many(selected ^ {index}, index)
        elif modifiers & Qt.ShiftModifier:
            self.document.select_many(selected | {index}, index)
        elif index in selected:
            # Erst beim Loslassen auf Einzelauswahl reduzieren, damit ein Zug
            # an einem bereits ausgewählten Punkt die ganze Gruppe erhält.
            self.click_single = index
        else:
            self.document.select(index)

    def _start_rubber(self, event):
        self.rubber_origin = QPointF(event.position())
        self.rubber_end = QPointF(event.position())
        self.rubber_base = set(self.document.selected_indices)
        self.rubber_modifiers = event.modifiers()
        self.rubber_last = None
        if not event.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier):
            self.document.select_many(set())
            self.station_press = QPointF(event.position())

    #: Stufen der Reichweite beim Ziehen eines Punkts auf dichten Linien (Mausrad), 0 = nur dieser Punkt
    ZUG_STUFEN = (0, 20, 40, 60, 100, 150, 250, 400)
    ZUG_STANDARD = 60

    def _zugradius_laden(self):
        from PySide6.QtCore import QSettings
        try:
            wert = int(QSettings().value("karte/zugradius", self.ZUG_STANDARD))
        except (TypeError, ValueError):
            wert = self.ZUG_STANDARD
        return wert if wert in self.ZUG_STUFEN else self.ZUG_STANDARD

    def weiches_ziehen(self) -> bool:
        """Zieht die Maus gerade einen einzelnen Punkt einer dichten Linie (Spielstrecke, Import)? Dann folgen die Nachbarn."""
        return (self.drag_index >= 0 and not self.drag_group and self.document.ml.get("art") == "kontrollpunkte"
                and self.document.selected_indices == {self.drag_index} and self.document.dicht(self.drag_index))

    def zug_reichweite(self) -> float:
        """Reichweite des laufenden Zugs: die eingestellte, bei weiten Zügen so viel mehr, dass keine enge Kurve entsteht."""
        if not self.zug_radius:
            return 0.0
        return max(float(self.zug_radius), 17.0 * math.sqrt(math.hypot(self.drag_delta.x(), self.drag_delta.y())))

    def _zug_anteile(self) -> dict:
        reichweite = self.zug_reichweite() if self.weiches_ziehen() else 0.0
        return self.document.weich(self.drag_index, reichweite) if reichweite else {i: 1.0 for i in self.document.selected_indices}

    def _zug_stufe(self, schritte):
        """Mausrad während des Zugs: nächste Stufe der Reichweite, gemerkt für das nächste Mal."""
        from PySide6.QtCore import QSettings
        i = self.ZUG_STUFEN.index(self.zug_radius) + (1 if schritte > 0 else -1)
        self.zug_radius = self.ZUG_STUFEN[max(0, min(len(self.ZUG_STUFEN) - 1, i))]
        QSettings().setValue("karte/zugradius", self.zug_radius)
        self._zug_zeigen()

    def _zug_zeigen(self):
        """Entwurf des laufenden Punktzugs neu zeichnen."""
        ml = dict(self.document.ml)
        points = list(ml["punkte"])
        dx, dz = self.drag_delta.x(), self.drag_delta.y()
        for i, anteil in self._zug_anteile().items():
            x, _, z = point_xyz(points[i])
            points[i] = shifted_point(points[i], x + dx * anteil, z + dz * anteil)
        ml["punkte"] = points
        self.rebuild(self.preview, self._draft(ml))
        self.draft_changed.emit()

    def _update_rubber(self, position):
        self.rubber_end = QPointF(position)
        indices = set()
        if (self.rubber_end - self.rubber_origin).manhattanLength() > 3:
            # Kasten einmal in Szenenkoordinaten umrechnen, danach reine Zahlenvergleiche.
            a = self.mapToScene(self.rubber_origin.toPoint())
            b = self.mapToScene(self.rubber_end.toPoint())
            x0, x1 = sorted((a.x(), b.x()))
            z0, z1 = sorted((a.y(), b.y()))

            def inside(p):
                return x0 <= p[0] <= x1 and z0 <= p[2] <= z1
            segments, pos = self.input["segments"], self.input["pos"]
            for i, point in enumerate(self.object_positions()):
                if inside(point):
                    indices.add(i)
                elif i < len(segments):
                    entry = segments[i]
                    if inside(entry["middle"]) or any(inside(p) for p in pos[entry["first"]:entry["last"] + 1]):
                        indices.add(i)
        if self.rubber_modifiers & Qt.ControlModifier:
            indices ^= self.rubber_base
        elif self.rubber_modifiers & Qt.ShiftModifier:
            indices |= self.rubber_base
        if indices != self.rubber_last:     # Liste/Eigenschaften nur bei geänderter Auswahl aktualisieren
            self.rubber_last = set(indices)
            self.document.select_many(indices)
        self.viewport().update()

    def _draft(self, ml):
        points = ml.get("punkte", []) if ml.get("art") == "kontrollpunkte" else []
        return input_geometry(SimpleNamespace(ml=ml, points=points, project=self.document.project))

    # ------------------------------------------------------------------ Umgebung (Eingaben)
    def env_nearest(self, position):
        """Kennung des Umgebungsobjekts unter einer Ansichtsposition (am nächsten zur Mitte) oder None."""
        if not self.show_env:
            return None
        to_view = self._to_view()
        scale = abs(self.transform().m11())
        px, py = position.x(), position.y()
        best, best_d = None, float("inf")
        for o in self.document.env_objects:
            x, y = to_view(o["x"], o["z"])
            d = math.hypot(x - px, y - py)
            if d <= max(self.env_radius_m(o) * scale, ENV_HIT_PX) and d < best_d:
                best, best_d = o["id"], d
        return best

    def env_selected_at(self, position):
        """Kennung eines gewählten Objekts unter einer Ansichtsposition (Grundriss, ohne Grundriss der Kreis) oder None."""
        if not self.show_env:
            return None
        to_view, scale = self._to_view(), abs(self.transform().m11())
        point = self.mapToScene(QPointF(position).toPoint())
        for o in self.document.env_objects:
            if o["id"] not in self.document.env_selected:
                continue
            ecken = umgebung.grundriss(o, self.env_index)
            x, y = to_view(o["x"], o["z"])
            nah = math.hypot(x - position.x(), y - position.y())
            if nah <= ENV_HIT_PX or (umgebung.im_grundriss(ecken, point.x(), point.y()) if ecken
                                     else nah <= self.env_radius_m(o) * scale):
                return o["id"]
        return None

    def env_candidate(self):
        """Was ein Klick an der Mausstelle täte: ``{"objekt", "ecken", "ersetzt"}`` oder None (kein Modell gewählt, Maus nicht auf der Karte)."""
        if not self.env_model or self.env_hover is None or self.mode != "umgebung" or not self.document.env_editable:
            return None
        point = self.mapToScene(self.env_hover.toPoint())
        key = (self.env_model, point.x(), point.y(), self.env_overlap, self.document.env_revision, id(self.env_index))
        if self._env_kandidat[0] != key:
            objekt = {"id": "", "modell": self.env_model, "x": point.x(), "z": point.y(), "drehung_grad": 0.0, "skala": 1.0}
            ersetzt = set() if self.env_overlap else umgebung.verdeckt([objekt], self.document.env_objects, self.env_index)
            self._env_kandidat = (key, {"objekt": objekt, "ecken": umgebung.grundriss(objekt, self.env_index), "ersetzt": ersetzt})
        return self._env_kandidat[1]

    def _env_press(self, event, scene_point):
        document, position = self.document, event.position()
        if self.mode == "streuen":
            if document.env_editable and self.env_form in ("rechteck", "pinsel"):   # Band/Innenfeld: Knopf im Reiter
                self.env_area = {"form": self.env_form, "a": scene_point, "b": scene_point,
                                 "punkte": [(scene_point.x(), scene_point.y())]}
                self.viewport().update()
            return
        if self.terrain_brush and document.env_editable and event.button() == Qt.LeftButton:
            self._brush_start(scene_point.x(), scene_point.y())
            return
        if self.terrain_armed and document.env_editable:
            self.terrain_place_requested.emit(self.terrain_armed, scene_point.x(), scene_point.y())
            return
        handle = self.env_turn_handle() if document.env_editable and document.env_selected else None
        if handle is not None and math.hypot(position.x() - handle[0].x(), position.y() - handle[0].y()) <= 9:
            centre = self.mapToScene(handle[1].toPoint())
            self.env_turn = {"centre": (centre.x(), centre.y()), "delta": 0.0,
                             "start": umgebung.winkel(scene_point.x() - centre.x(), scene_point.y() - centre.y()),
                             "orig": {o["id"]: o.get("drehung_grad", 0.0) for o in document.env_objects
                                      if o["id"] in document.env_selected}}
            self.viewport().update()
            return
        selected, modifiers = document.env_selected, event.modifiers()
        # Mit gewähltem Modell setzt jeder Klick (zweiter Erstnutzer-Test, Befund 11): vorher wählte er zwischen Bäumen den nächsten Baum.
        # Auf dem einen gewählten Objekt (meist dem gerade gesetzten) erst beim Loslassen, ziehen lässt es sich dort weiterhin. Eine gewählte
        # Gruppe nicht: Nach dem Bepflanzen ist der ganze Wald gewählt, ein verrutschter Klick hätte ihn verschoben.
        setzen = bool(self.env_model) and document.env_editable and not modifiers & (Qt.ControlModifier | Qt.ShiftModifier)
        hit = (self.env_selected_at(position) if len(selected) == 1 else None) if setzen else self.env_nearest(position)
        self.env_click_single = None
        if setzen and hit is None:
            self.env_place_requested.emit(scene_point.x(), scene_point.y())
            return
        if hit is not None:
            if modifiers & Qt.ControlModifier:
                document.env_select(selected ^ {hit}, hit)
            elif modifiers & Qt.ShiftModifier:
                document.env_select(selected | {hit}, hit)
            elif hit in selected:
                self.env_click_single = hit        # erst beim Loslassen auf Einzelauswahl: ein Zug erhält die Gruppe
            else:
                document.env_select({hit}, hit)
            if hit in document.env_selected and document.env_editable:
                self.env_drag = {"press": QPointF(position), "origin": scene_point, "active": False, "setzen": setzen}
                self.env_delta = QPointF()
            return
        terrain = self.terrain_nearest(position)
        if terrain is not None:
            document.terrain_select(terrain)
            if document.env_editable:
                self.terrain_drag = {"id": terrain, "press": QPointF(position), "origin": scene_point, "active": False}
                self.env_delta = QPointF()
            return
        if not modifiers & (Qt.ShiftModifier | Qt.ControlModifier):
            document.terrain_select(None)
        self.env_rubber = {"a": QPointF(position), "b": QPointF(position), "basis": set(selected), "mods": modifiers}
        if not modifiers & (Qt.ShiftModifier | Qt.ControlModifier):
            document.env_select(set())

    def _env_move(self, event):
        position = event.position()
        self.env_hover = QPointF(position)
        if self._brush_stroke is not None:
            if event.buttons() & Qt.LeftButton:
                point = self.mapToScene(position.toPoint())
                self._brush_weiter(point.x(), point.y())
            return
        if self.terrain_brush:
            self.viewport().update()
            return
        if self.env_turn is not None:
            point = self.mapToScene(position.toPoint())
            cx, cz = self.env_turn["centre"]
            delta = (umgebung.winkel(point.x() - cx, point.y() - cz) - self.env_turn["start"] + 180.0) % 360.0 - 180.0
            if event.modifiers() & Qt.ShiftModifier:
                delta = round(delta / ENV_TURN_STEP) * ENV_TURN_STEP
            self.env_turn["delta"] = delta
            self.viewport().update()
        elif self.env_area is not None:
            point = self.mapToScene(position.toPoint())
            self.env_area["b"] = point
            if self.env_area["form"] == "pinsel":
                last = self.env_area["punkte"][-1]
                if math.dist(last, (point.x(), point.y())) >= max(self.env_radius / 4, 0.5):
                    self.env_area["punkte"].append((point.x(), point.y()))
            self.viewport().update()
        elif self.terrain_drag is not None:
            if not self.terrain_drag["active"] and (position - self.terrain_drag["press"]).manhattanLength() > 3:
                self.terrain_drag["active"] = True
            if self.terrain_drag["active"]:
                self.env_delta = self.mapToScene(position.toPoint()) - self.terrain_drag["origin"]
            self.viewport().update()
        elif self.env_drag is not None:
            if not self.env_drag["active"] and (position - self.env_drag["press"]).manhattanLength() > 3:
                self.env_drag["active"] = True
                self.env_click_single = None
            if self.env_drag["active"]:
                self.env_delta = self.mapToScene(position.toPoint()) - self.env_drag["origin"]
            self.viewport().update()
        elif self.env_rubber is not None:
            self.env_rubber["b"] = QPointF(position)
            a, b = self.mapToScene(self.env_rubber["a"].toPoint()), self.mapToScene(position.toPoint())
            x0, x1 = sorted((a.x(), b.x()))
            z0, z1 = sorted((a.y(), b.y()))
            inside = ({o["id"] for o in self.document.env_objects if x0 <= o["x"] <= x1 and z0 <= o["z"] <= z1}
                      if (self.env_rubber["b"] - self.env_rubber["a"]).manhattanLength() > 3 else set())
            if self.env_rubber["mods"] & Qt.ControlModifier:
                inside ^= self.env_rubber["basis"]
            elif self.env_rubber["mods"] & Qt.ShiftModifier:
                inside |= self.env_rubber["basis"]
            self.document.env_select(inside)
            self.viewport().update()
        else:
            self.viewport().update()

    # ------------------------------------------------------------------ Geländepinsel (G3)
    def _brush_basis(self):
        """Ausgangshöhe für Punkte ohne Sollhöhe: Median der Streckenhöhen (so liegt die erzeugte Grundfläche fern der
        Strecke)."""
        pos = (self.preview or {}).get("pos") or []
        return float(np.median([p[1] for p in pos])) if pos else 0.0

    def _brush_start(self, x, z):
        gelaende = (self.document.env or {}).get("gelaende")
        karte = hoehenkarte.aus_gelaende(gelaende)
        karte = karte.kopie() if karte is not None else hoehenkarte.feld_karte(
            self.document.project.manifest.get("versatz", [0, 0, 0]))
        b = self.terrain_brush
        basis = self._brush_basis()
        ziel = None
        if b["art"] == "ebnen":
            h = karte.abtasten(np.array([x]), np.array([z]))[0]
            ziel = float(h) if np.isfinite(h) else basis
        self._brush_stroke = {"karte": karte, "letzter": (x, z), "basis": basis, "ziel": ziel, "stand": 0,
                              "geaendert": False}
        self._brush_stroke["geaendert"] |= hoehenkarte.pinsel(karte, b["art"], x, z, b["radius_m"], b["staerke_m"],
                                                             basis, ziel)
        self._brush_stroke["stand"] += 1
        self.viewport().update()

    def _brush_weiter(self, x, z):
        s, b = self._brush_stroke, self.terrain_brush
        if s is None or b is None:
            return
        if math.hypot(x - s["letzter"][0], z - s["letzter"][1]) < max(b["radius_m"] / 3.0, 1.0):
            self.viewport().update()
            return
        s["geaendert"] |= hoehenkarte.strich(s["karte"], b["art"], s["letzter"], (x, z), b["radius_m"], b["staerke_m"],
                                             s["basis"], s["ziel"])
        s["letzter"] = (x, z)
        s["stand"] += 1
        self.viewport().update()

    def _brush_ende(self):
        s, self._brush_stroke = self._brush_stroke, None
        self._hoehenbild_cache = (None, None)
        if s is not None and s["geaendert"]:
            karte = s["karte"]
            self.terrain_brush_done.emit(hoehenkarte.kodieren(karte) if np.isfinite(karte.H).any() else None)
        self.viewport().update()

    def _env_release(self, event):
        if self._brush_stroke is not None and event.button() == Qt.LeftButton:
            self._brush_ende()
            return
        document = self.document
        if self.env_turn is not None:
            turn, self.env_turn = self.env_turn, None
            if abs(turn["delta"]) > 1e-6:
                document.env_rotate({k: w + turn["delta"] for k, w in turn["orig"].items()})
            self.viewport().update()
        elif self.env_area is not None:
            area, self.env_area = self.env_area, None
            a, b = area["a"], area["b"]
            if area["form"] == "rechteck":
                if abs(a.x() - b.x()) >= 1.0 and abs(a.y() - b.y()) >= 1.0:
                    self.env_scatter_requested.emit({"form": "rechteck", "rechteck": [a.x(), a.y(), b.x(), b.y()]})
            else:
                self.env_scatter_requested.emit({"form": "pinsel", "punkte": [list(p) for p in area["punkte"]],
                                                 "radius": self.env_radius})
            self.viewport().update()
        elif self.terrain_drag is not None:
            drag, self.terrain_drag = self.terrain_drag, None
            delta, self.env_delta = self.env_delta, QPointF()
            if drag["active"]:
                document.terrain_move(drag["id"], delta.x(), delta.y())
            self.viewport().update()
        elif self.env_drag is not None:
            drag, self.env_drag = self.env_drag, None
            delta, self.env_delta = self.env_delta, QPointF()
            if drag["active"]:
                document.env_move(document.env_selected, delta.x(), delta.y())
            elif drag.get("setzen"):
                self.env_place_requested.emit(drag["origin"].x(), drag["origin"].y())
            elif self.env_click_single is not None:
                document.env_select({self.env_click_single}, self.env_click_single)
            self.viewport().update()
        elif self.env_rubber is not None:
            self.env_rubber = None
            self.viewport().update()
        self.env_click_single = None

    def _env_cancel(self):
        """Laufende Umgebungsgeste verwerfen; True, wenn eine lief."""
        running = (self.env_area is not None or self.env_drag is not None or self.env_rubber is not None
                   or self.terrain_drag is not None or self.env_turn is not None)
        self.terrain_drag = self.env_turn = None
        if self.env_rubber is not None:
            document_selection = self.env_rubber["basis"]
            self.document.env_select(document_selection)
        self.env_area = self.env_drag = self.env_rubber = self.env_click_single = None
        self.env_delta = QPointF()
        self.viewport().update()
        return running

    def _env_key(self, event):
        """Tasten der Umgebungswerkzeuge; True, wenn die Taste verbraucht wurde."""
        key, document = event.key(), self.document
        if key == Qt.Key_Escape:
            if self._env_cancel():
                return True
            if self.env_model or self.terrain_armed or self.terrain_brush:
                self.env_model = self.terrain_armed = self.terrain_brush = None
                self.env_disarm_requested.emit()
                self.viewport().update()
                return True
            return False
        if key == Qt.Key_Delete:
            if document.env_selected:
                document.env_delete()
            elif document.terrain_selected:
                document.terrain_delete()
            return True
        if key == Qt.Key_A and event.modifiers() & Qt.ControlModifier:
            document.env_select({o["id"] for o in document.env_objects})
            return True
        if key == Qt.Key_R and document.env_selected and not event.modifiers() & Qt.ControlModifier:
            self.env_rotate_selection(-ENV_TURN_STEP if event.modifiers() & Qt.ShiftModifier else ENV_TURN_STEP)
            return True
        if key == Qt.Key_T and document.env_selected and not event.modifiers() & Qt.ControlModifier:
            self.env_face_track_requested.emit()
            return True
        if key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down) and document.env_selected:
            step = 1 if event.modifiers() & Qt.ShiftModifier else 0.1
            document.env_move(document.env_selected, step * ((key == Qt.Key_Right) - (key == Qt.Key_Left)),
                              step * ((key == Qt.Key_Down) - (key == Qt.Key_Up)))
            return True
        return False

    # ------------------------------------------------------------------ Höhe als Farbe, geteilte Ansicht
    def _draw_height_overlay(self, painter, to_view, width):
        """Legende der Höhenfarben und Markierung der Stelle, über der die Maus im Profil steht."""
        spanne = hoehenfarbe.bereich(self.preview, self.color_mode)
        if self.height_colors and spanne:
            hoehenfarbe.legende(painter, width - 104, 64, spanne[0], spanne[1],
                                tr("Gradient") if self.color_mode == "steigung" else tr("Height"), hell=not self.dark,
                                hoehe=120, modus=self.color_mode)
        if self.hover_station is not None and self.preview.get("s"):
            i = self.station_at(self.hover_station)
            p = self.preview["pos"][i]
            steigung = hoehenfarbe.steigungen(self.preview)[i]
            wert = abs(steigung) if self.color_mode == "steigung" else p[1]
            c = QPointF(*to_view(p[0], p[2]))
            painter.setPen(QPen(QColor("#FFFFFF"), 2.5))
            painter.setBrush(hoehenfarbe.farbe(wert, *spanne) if self.height_colors and spanne else QColor("#FF5050"))
            painter.drawEllipse(c, 8, 8)
            painter.setPen(QColor("#F1F5F9" if self.dark else "#162331"))
            painter.drawText(c + QPointF(12, -10),
                             dezimal("%.0f m · %+.1f m · %+.1f %%" % (self.preview["s"][i], p[1], steigung)))

    def _object_color_values(self):
        """Farbwert je Eingabepunkt: Höhe des Punkts oder Steigung der Vorschau an seiner Station."""
        objects = self.object_positions()
        if self.color_mode != "steigung":
            return [p[1] for p in objects]
        stations = (self.preview or {}).get("object_s") or []
        steig = hoehenfarbe.steigungen(self.preview) if self.preview else []
        if not steig or len(stations) != len(objects):
            return [0.0] * len(objects)
        return [abs(steig[self.station_at(s)]) for s in stations]

    def _track_hover(self, pos):
        """Station der nächsten Streckenstelle bis 30 px Abstand melden (Mauskopplung mit dem Profil)."""
        if not self.preview or not self.preview.get("s") or self.preview.get("input"):
            return
        self.hover_changed.emit(self._station_nahe(pos, 30.0 / max(self.transform().m11(), 1e-9)))

    def _station_klick(self, pos):
        """Klick auf die Fahrbahn: Stationszeiger dorthin (bis 28.12.2026 ging das nur in den Profilen, obwohl die Ziellinie
        und der Querschnitt es versprachen)."""
        if not self.preview or not self.preview.get("s") or self.preview.get("input"):
            return
        station = self._station_nahe(pos, max(12.0 / max(self.transform().m11(), 1e-9), 8.0))
        if station is not None:
            self.station = station
            self.station_changed.emit(station)
            self.viewport().update()

    def _station_nahe(self, pos, grenze):
        """Station der Mittellinie, die der Ansichtsposition am nächsten liegt, höchstens ``grenze`` Meter entfernt, sonst None."""
        scene = self.mapToScene(pos.toPoint())
        punkte = self.preview["pos"]
        schritt = max(1, len(punkte) // 1500)
        best, dist = None, grenze * grenze
        for i in range(0, len(punkte), schritt):
            dx, dz = punkte[i][0] - scene.x(), punkte[i][2] - scene.y()
            d = dx * dx + dz * dz
            if d < dist:
                best, dist = i, d
        return float(self.preview["s"][best]) if best is not None else None

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.NoButton:
            if self.track_hover:
                self._track_hover(event.position())
            self._hover_cursor(event)
        if self.right_press is not None and event.buttons() & Qt.RightButton and not self.right_dragged:
            if (event.position() - self.right_press).manhattanLength() > RIGHT_DRAG_PX:
                self.right_dragged = True                  # ab hier verschieben (rechts ziehen wie mittlere Taste)
                self.pan_origin = event.position()
                self.setCursor(Qt.ClosedHandCursor)
        if self.livemap is not None and self.livemap.drag is not None:
            scene = self.mapToScene(event.position().toPoint())
            self.livemap.update_drag(scene.x(), scene.y())
            self.viewport().update()
            return
        if self.mode == "kameras" and self.camera_drag is not None and self.pan_origin is None:
            d = self.camera_drag
            if not d["aktiv"] and (event.position() - d["start"]).manhattanLength() > 4:
                d["aktiv"] = True
                self.setCursor(Qt.SizeAllCursor)
            if d["aktiv"]:
                d["punkt"] = event.position()
                if d["template"].startswith("TriggerZone"):
                    d["ansicht_zone"] = self._zone_auf_strecke(event.position())
                self.viewport().update()
            return
        if self.mode in ENV_MODES and self.pan_origin is None:
            self._env_move(event)
            return
        if self.mode == "nachzeichnen" and self.pan_origin is None:
            if self.trace is not None:
                point = self.mapToScene(event.position().toPoint())
                self.trace.bewegen(point.x(), point.y(), event.position())
            return
        if self.pan_origin is not None:
            self._eingepasst = False
            delta = event.position() - self.pan_origin
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(delta.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(delta.y()))
            self.pan_origin = event.position()
        elif self.zone_drag is not None:
            art, index, feld = self.zone_drag
            s = self.station_from_view(event.position())
            key = dict(self.ZONE_FELDER[art])[feld]
            for zone in self.zones:
                if (zone["art"], zone["index"]) == (art, index):
                    zone[key] = s
            if feld not in ("pit_entry_boundary_m", "anlauf_m"):
                self.station = s
            self.viewport().update()
        elif self.rotate_center is not None:
            self.drag_point = self.mapToScene(event.position().toPoint())
            angle = math.atan2(self.drag_point.y() - self.rotate_center.y(), self.drag_point.x() - self.rotate_center.x()) - self.rotate_start
            angle = (angle + math.pi) % (2 * math.pi) - math.pi
            if event.modifiers() & Qt.ShiftModifier:
                angle = math.radians(round(math.degrees(angle) / SNAP_DEG) * SNAP_DEG)
            self.rotate_angle = angle
            self.rebuild(self.preview, self._draft(self.document.rotated_ml(angle, self.rotate_center.x(), self.rotate_center.y())))
            self.draft_changed.emit()
        elif self.rubber_origin is not None:
            self._update_rubber(event.position())
        elif self.drag_index >= 0 and (self.drag_point is not None or (event.position() - self.press_position).manhattanLength() > 3):
            self.click_single = None
            whole_track = self.document.rotatable() == "strecke"
            if self.document.ml.get("art") == "segmente" and len(self.document.selected_indices) > 1 and not whole_track:
                self.group_move_blocked.emit()
                return
            self.drag_point = self.mapToScene(event.position().toPoint())
            self.drag_delta = self.drag_point - self.mapToScene(self.press_position.toPoint())
            ml = dict(self.document.ml)          # flache Kopie: nur geänderte Einträge werden ersetzt
            if whole_track and (self.drag_group or len(self.document.selected_indices) > 1):
                ml = self.document.moved_track_ml(self.drag_delta.x(), self.drag_delta.y())
            elif ml.get("art") == "segmente":
                segments = list(ml["segmente"])
                segment = dict(segments[self.drag_index])
                segment.update(self.document.segment_drag_changes(self.drag_index, self.drag_point, self.drag_handle, self.drag_geometry))
                segments[self.drag_index] = segment
                ml["segmente"] = segments
            else:
                self._zug_zeigen()
                return
            self.rebuild(self.preview, self._draft(ml))
            self.draft_changed.emit()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        klick, self.station_press = self.station_press, None
        angeklickt = self.drag_index if self.drag_point is None and event.button() == Qt.LeftButton else -1
        self._release(event)
        if angeklickt >= 0 and angeklickt == self.document.selected and len(self.document.selected_indices) == 1:
            self.object_clicked.emit(angeklickt)
        if (klick is not None and event.button() == Qt.LeftButton and self.mode == "auswahl"
                and (event.position() - klick).manhattanLength() <= 3):
            self._station_klick(event.position())

    def _release(self, event):
        if event.button() == Qt.RightButton and self.right_press is not None:
            press, dragged = self.right_press, self.right_dragged
            self.right_press, self.right_dragged = None, False
            if dragged:
                self.pan_origin = None
                self.unsetCursor()
            else:
                self.open_context_menu(press)
            event.accept()
            return
        if self.livemap is not None and self.livemap.finish_drag():
            self.viewport().update()
            return
        if self.pan_origin is not None:
            self.pan_origin = None
            self.unsetCursor()
        elif self.mode == "kameras" and self.camera_drag is not None:
            d, self.camera_drag = self.camera_drag, None
            self.unsetCursor()
            if d["aktiv"]:
                punkt = self.mapToScene(event.position().toPoint())
                if d["template"].startswith("TriggerZone") and d.get("ansicht_zone"):
                    punkt = self.mapToScene(QPointF(*d["ansicht_zone"]).toPoint())
                self.camera_moved.emit(d["name"], d["template"], punkt.x(), punkt.y())
            self.viewport().update()
        elif self.mode in ENV_MODES:
            self._env_release(event)
        elif self.mode == "nachzeichnen":
            if self.trace is not None:
                point = self.mapToScene(event.position().toPoint())
                self.trace.loslassen(point.x(), point.y(), event.position())
        elif self.zone_drag is not None:
            art, index, feld = self.zone_drag
            self.zone_drag = None
            self.unsetCursor()
            if (event.position() - self.press_position).manhattanLength() > 2:
                self.zone_moved.emit(art, index, feld, round(self.station_from_view(event.position()), 1))
            self.viewport().update()
        elif self.rotate_center is not None:
            if (event.position() - self.press_position).manhattanLength() > 3:
                self.mouseMoveEvent(event)
            angle, center = self.rotate_angle, self.rotate_center
            self.rotate_center, self.drag_point, self.rotate_angle = None, None, 0.0
            self.unsetCursor()
            if abs(angle) > 1e-9:
                self.document.rotate_selection(angle, center.x(), center.y())
            else:
                self.rebuild(self.preview)
            self.viewport().update()
        elif self.rubber_origin is not None:
            self._update_rubber(event.position())
            self.rubber_origin = self.rubber_end = self.rubber_last = None
            self.viewport().update()
        elif self.drag_index >= 0:
            if self.drag_point is not None or (event.position() - self.press_position).manhattanLength() > 3:
                self.mouseMoveEvent(event)
            index, point = self.drag_index, self.drag_point
            anteile = self._zug_anteile() if point is not None and self.weiches_ziehen() else {}
            self.drag_index, self.drag_point = -1, None
            geometry, self.drag_geometry = self.drag_geometry, None
            group, self.drag_group = self.drag_group, False
            clears, self.drag_click_clears = self.drag_click_clears, False
            if group:
                self.unsetCursor()
            if point is not None:
                if self.document.rotatable() == "strecke" and (group or len(self.document.selected_indices) > 1):
                    self.document.move_track(self.drag_delta.x(), self.drag_delta.y())
                elif self.document.ml.get("art") == "segmente":
                    self.document.drag_segment(index, point, self.drag_handle, geometry)
                elif len(anteile) > 1:
                    self.document.move_soft(anteile, self.drag_delta.x(), self.drag_delta.y())
                else:
                    self.document.move_selection(self.drag_delta.x(), self.drag_delta.y())
            elif self.click_single is not None:
                self.document.select(self.click_single)
            elif clears:
                self.document.select_many(set())
            self.click_single = None
            self.viewport().update()
        else:
            if self.click_single is not None:
                self.document.select(self.click_single)
                self.click_single = None
            super().mouseReleaseEvent(event)

    def leaveEvent(self, event):
        if self.trace is not None and self.mode == "nachzeichnen":
            self.trace.verlassen()
        if self.track_hover:
            self.hover_changed.emit(None)
        if self.env_hover is not None:          # kein Grundriss und keine rote Markierung an der letzten Stelle
            self.env_hover = None
            self.viewport().update()
        super().leaveEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self.mode in ("nachzeichnen", "punkte"):          # Punkte: der erste Klick hat den Punkt schon gesetzt
            return
        if self.mode in ENV_MODES:
            if self.env_model and self.mode == "umgebung":        # der erste Klick hat gesetzt, der zweite setzt nicht noch einmal
                return
            hit = self.env_nearest(event.position()) if self.mode == "umgebung" else None
            gruppe = (self.document.env_object(hit) or {}).get("gruppe") if hit else None
            if gruppe:
                self.document.env_select(self.document.env_group(gruppe), hit)     # ganze Gruppe wählen
            return
        if self.mode == "auswahl" and self.grip_at(event.position()):
            return                                         # Doppelklick auf einen Griff setzt keinen Punkt
        if event.button() == Qt.LeftButton and self.document.ml.get("art") == "kontrollpunkte" and not self.document.project.readonly:
            self.insert_at(self.mapToScene(event.position().toPoint()))

    def insert_at(self, point):
        """Kontrollpunkt an einem Kartenpunkt einfügen, nach der nächstgelegenen Eingabekante (Doppelklick, Menü)."""
        if self.document.ml.get("art") != "kontrollpunkte" or self.document.project.readonly:
            return
        # Einfügen nach der nächstgelegenen Eingabekante, auch am Rundenschluss.
        pts = [point_xyz(p) for p in self.document.points]
        best, distance = -1, float("inf")
        count = len(pts) if self.document.project.closed else max(0, len(pts) - 1)
        for i in range(count):
            a, b = pts[i], pts[(i + 1) % len(pts)]
            dx, dz = b[0] - a[0], b[2] - a[2]
            t = max(0, min(1, ((point.x() - a[0]) * dx + (point.y() - a[2]) * dz) / max(dx * dx + dz * dz, 1e-12)))
            d = (point.x() - a[0] - t * dx) ** 2 + (point.y() - a[2] - t * dz) ** 2
            if d < distance:
                best, distance = i, d
        self.document.select(best)
        self.document.insert(point.x(), point.y())

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key_Escape and self.livemap is not None and self.livemap.cancel_drag():
            return
        if self.mode in ENV_MODES and key != Qt.Key_Space and self._env_key(event):
            return
        if self.mode == "nachzeichnen" and key != Qt.Key_Space and self.trace is not None and self.trace.taste(key):
            return
        if key == Qt.Key_Space:
            self.space = True
        elif key == Qt.Key_Escape:
            if self.zone_drag is not None:
                self.zone_drag = None
                self.zone_restore.emit()
            self.drag_index, self.drag_point, self.pan_origin = -1, None, None
            self.right_press, self.right_dragged = None, False
            self.drag_geometry = None
            self.rotate_center, self.rotate_angle = None, 0.0
            self.drag_group = self.drag_click_clears = False
            self.click_single = None
            if self.rubber_origin is not None:
                self.document.select_many(self.rubber_base)
            self.rubber_origin = self.rubber_end = self.rubber_last = None
            self.unsetCursor()
            self.rebuild(self.preview)
            self.draft_changed.emit()
            self.mode_changed.emit("auswahl")
            self.viewport().update()
        elif key == Qt.Key_Delete:
            self.document.delete()
        elif key == Qt.Key_Insert:
            self.document.insert()
        elif key == Qt.Key_Home:
            self.fit_track()
        elif key == Qt.Key_F:
            self.focus_selection()
        elif key == Qt.Key_R and self.document.rotatable() and not event.modifiers() & Qt.ControlModifier:
            frame = self.rotation_frame()
            if frame is not None:
                step = -1.0 if event.modifiers() & Qt.ShiftModifier else 1.0
                self.document.rotate_selection(math.radians(step), (frame[0] + frame[2]) / 2, (frame[1] + frame[3]) / 2)
        elif key in (Qt.Key_V, Qt.Key_P, Qt.Key_U, Qt.Key_B, Qt.Key_N, Qt.Key_K):
            self.mode_changed.emit({Qt.Key_P: "punkte", Qt.Key_U: "umgebung", Qt.Key_B: "streuen",
                                    Qt.Key_N: "nachzeichnen", Qt.Key_K: "kameras"}.get(key, "auswahl"))
        elif key == Qt.Key_A and event.modifiers() & Qt.ControlModifier:
            self.document.select_many(range(self.document.object_count))
        elif key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down) and self.document.selected_indices:
            step = 1 if event.modifiers() & Qt.ShiftModifier else 0.1
            if self.document.ml.get("art") == "segmente":
                if self.document.rotatable() == "strecke" and len(self.document.selected_indices) > 1:
                    self.document.move_track(step * ((key == Qt.Key_Right) - (key == Qt.Key_Left)), step * ((key == Qt.Key_Down) - (key == Qt.Key_Up)))
                else:
                    self.group_move_blocked.emit()
                return
            self.document.move_selection(dx=step * ((key == Qt.Key_Right) - (key == Qt.Key_Left)), dz=step * ((key == Qt.Key_Down) - (key == Qt.Key_Up)))
        else:
            super().keyPressEvent(event)

    # ------------------------------------------------------------------ Kontextmenü (UX K1)
    def target_at(self, position):
        """Was liegt unter einer Ansichtsposition? ``{"art": …}`` mit ``kamera`` (gruppe), ``zone`` (zone),
        ``kurve`` (nummer), ``umgebung`` (kennung), ``punkt`` (index), ``segment`` (index), ``linie`` oder ``leer``;
        immer mit ``punkt_szene`` (QPointF in Metern)."""
        position = QPointF(position)
        ziel = {"punkt_szene": self.mapToScene(position.toPoint())}
        if self.mode in ENV_MODES:
            hit = self.env_nearest(position)
            if hit is not None:
                return dict(ziel, art="umgebung", kennung=hit)
        gruppe = self.camera_at(position) if self.show_cameras else None
        if gruppe is not None:
            return dict(ziel, art="kamera", gruppe=gruppe)
        gewaehlt, distance = self.nearest_object(position)
        if distance < 16 and gewaehlt in self.document.selected_indices:       # gewählter Punkt vor Kurvenschild und Zone
            return dict(ziel, art="punkt", index=gewaehlt)
        for box, number in self._turn_hits:
            if box is not None and box.adjusted(-3, -3, 3, 3).contains(position):
                return dict(ziel, art="kurve", nummer=number)
        zone = self.zone_at(position)
        if zone is not None:
            return dict(ziel, art="zone", zone=zone)
        index, distance = self.nearest_object(position)
        if distance < 16:
            return dict(ziel, art="punkt", index=index)
        to_view = self._to_view()
        if self.input["segments"]:
            for i, entry in enumerate(self.input["segments"]):
                pts = [to_view(p[0], p[2]) for p in self.input["pos"][entry["first"]:entry["last"] + 1]]
                if any(_strecke_abstand(position, a, b) < 12 for a, b in zip(pts, pts[1:])):
                    return dict(ziel, art="segment", index=i)
        elif self.document.ml.get("art") == "kontrollpunkte" and len(self.input["pos"]) > 1:
            pts = [to_view(p[0], p[2]) for p in self.input["pos"]]
            if any(_strecke_abstand(position, a, b) < 12 for a, b in zip(pts, pts[1:])):
                return dict(ziel, art="linie")
        if self.show_env and self.mode not in ENV_MODES:     # UX K14: Löschen/Ausrichten auch im Bereich Track
            hit = self.env_nearest(position)
            if hit is not None:
                return dict(ziel, art="umgebung", kennung=hit)
        return dict(ziel, art="leer")

    def open_context_menu(self, position):
        """Kontextmenü an einer Ansichtsposition (Rechtsklick, Menütaste); gibt das Menü zurück (Tests)."""
        if self.context_provider is None:
            return None
        menu = self.context_provider(self.target_at(position), QPointF(position))
        self.context_menu = menu
        if menu is not None and not menu.isEmpty():
            menu.popup(self.viewport().mapToGlobal(QPointF(position).toPoint()))
        return menu

    def contextMenuEvent(self, event):
        """Maus: Menü kommt schon beim Loslassen (rechts ziehen verschiebt). Tastatur: an der Maus, wenn sie in der
        Karte steht, sonst an der Auswahl bzw. in der Mitte."""
        if event.reason() == QContextMenuEvent.Keyboard:
            pos = QPointF(self.viewport().mapFromGlobal(QCursor.pos()))
            if not self.viewport().rect().contains(pos.toPoint()):
                positions = self.object_positions()
                if 0 <= self.document.selected < len(positions):
                    p = positions[self.document.selected]
                    pos = QPointF(*self._to_view()(p[0], p[2]))
                else:
                    pos = QPointF(self.viewport().rect().center())
            self.open_context_menu(pos)
        event.accept()

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key_Space:
            self.space = False
        else:
            super().keyReleaseEvent(event)
