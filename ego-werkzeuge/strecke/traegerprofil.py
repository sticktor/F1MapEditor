"""Trägerprofile (30.11.2026, docs/traeger_andere.md, Stufe 2): was der Bau je Träger anders braucht.

Bis November 2026 kannte der Bau nur den Portimão-Mod; seine Kennungen und Materialien stehen als Konstanten in
``spiel_geometrie``. Ein Profil fasst sie zusammen, damit eine Spielstrecke aus dem eigenen Spielordner
(``spieltraeger.referenz_bauen``, z. B. Silverstone als ``silverref``) als Träger dienen kann:

* ``code``: Streckencode im Träger-ERP (Pfade ``tracks/<code>/…``, Ebenen ``<code>-<name>.layer``),
* ``terrain``/``physik``: sichtbares Innengelände (TerrainRes) und Fahrphysik (TRN~), die der Bau ersetzt,
* ``aussen``: Anschlussgelände mit dem Loch, in das die Strecke kommt (Portimão ``outer_terrain``, Silverstone
  ``mid_terrain``, beide 2.048 m),
* ``klassen``/``grund``/``kunstrasen``: Material des Innengeländes je Generatorklasse und Oberflächencode der Physik.
  Silverstones Terrainmaterialien haben dieselben Shader und Vertexformate wie Portimãos (``ts_ribbon``, ``ts_rumble``,
  ``ts_painted_line``, ``terrain_4way_blend_grass``; Strides 12/8/8/4), daher gilt dieselbe UV-Rechnung.

Erkannt wird das Profil am Inhalt des Archivs (``erkennen``). Für Portimão bleibt alles wie vorher (bitgleiche Bauten).
"""

from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple


@dataclass(frozen=True)
class Profil:
    name: str
    code: str
    terrain: str
    aussen: str
    physik: str
    klassen: Dict[str, Tuple[str, str]] = field(default_factory=dict)
    grund: Tuple[str, str] = ("", "")
    kunstrasen: str = ""
    #: Ebenenregeln, die zusätzlich zu ``spiel_welt.LAYER_REGELN`` gelten (Kurzname → (Regel, Begründung))
    ebenen: Dict[str, Tuple[str, str]] = field(default_factory=dict)
    #: Mitte des Lochs im Anschlussgelände (x, z), gemessen mit ``spiel_geometrie.loch_lesen``
    loch_mitte: Tuple[float, float] = (0.0, 0.0)
    #: Texturmaße der Materialien (``spiel_geometrie``: PERIODE_RANDSTEIN, RANDSTEIN_V, PERIODE_WULST, WULST_V,
    #: PERIODE_LINIE); leer = Portimão-Werte. Gemessen am Original der Spielstrecke (m je UV-Einheit, belegter v-Bereich).
    uv: Dict[str, object] = field(default_factory=dict)
    #: Sponsorenebenen je Spielmodus (Startampel, Poller, Entfernungstafeln); leer = nur ``objects_sponsors`` (Portimão)
    sponsorenebenen: Tuple[str, ...] = ("objects_sponsors",)
    #: Muster der Startbrücke (Kurzname), die die Startampel trägt; Ebene ``dressing`` oder eine Sponsorenebene
    startbruecke: str = r"^por_dressing_gantry_a_"
    #: Randsteinfarbe (``randstein_farbe``): welche Texel die gewählte Farbe bekommen – ``rot`` (Portimão: rote Streifen)
    #: oder ``dunkel`` (Silverstone: schwarze Blöcke von ``triangle_h_01``)
    randstein_farbmodus: str = "rot"
    #: Kürzel der Strecke in Material- und Texturnamen (``<k>_terrain_a_01_bm``, ``<k>_trackinfo_a_01_inf``)
    kuerzel: str = "por"
    #: Kantenlänge des Lochs (m)
    feld: float = 2048.0
    #: Modelle außerhalb des Lochs in geleerten Ebenen behalten (Umland der Spielstrecke: Parkplätze, Bäume …)
    aussen_behalten: bool = False

    @property
    def loch(self) -> Tuple[float, float, float]:
        """(x0, z0, Kante) des Lochs; Portimão mit dem gerundeten Wert aus ``umgebung.LOCH`` (bitgleiche Bauten)."""
        if self.name == "portimao":
            return (-920.13, -1008.23, 2048.0)
        h = self.feld / 2.0
        return (self.loch_mitte[0] - h, self.loch_mitte[1] - h, self.feld)

    def im_feld(self, position, rand: float = 2.0) -> bool:
        """Liegt ``position`` (x, y, z) im Loch oder weniger als ``rand`` außerhalb?"""
        h = self.feld / 2.0 + rand
        return abs(position[0] - self.loch_mitte[0]) < h and abs(position[2] - self.loch_mitte[1]) < h

    @property
    def basis(self) -> str:
        return "eaid://environment_package/tracks/%s/terrain/idf/" % self.code


def _kennungen(code: str, aussen: str) -> dict:
    b = "eaid://environment_package/tracks/%s/terrain/idf/" % code
    return dict(terrain=b + "%s_terrain.idf?context=render" % code,
                aussen=b + "%s_%s.idf?context=render" % (code, aussen),
                physik=b + "%s_terrain.idf?context=physics_terrain" % code)


_POR_KUNSTRASEN = "por_offtrack_a.material"
PORTIMAO = Profil(
    name="portimao", code="portimao", **_kennungen("portimao", "outer_terrain"),
    klassen={
        'asphalt': ('por_track_a.material', 'SDT+'),
        'boxengasse': ('por_track_pit_01.material', 'SDT+'),
        'randstein': ('por_rumble_triangle_b_02.material', 'RMBL'),
        'linie': ('por_line_a.material', 'MKNG'),
        'gras': ('por_grass_infield_a_01.material', 'GRS+'),
        'kies': ('por_gravel_a.material', 'HDG+'),
        'mauer': ('por_concrete_a_01.material', 'SCON'),
        'auslauf': ('por_track_pit_01.material', 'SDT+'),
        'startbox': ('por_line_a.material', 'MKNG'),
        'gebaeude': ('por_concrete_a_01.material', 'SCON'),
        'wulst': ('por_rumble_sausagekerb_a_02.material', 'BUMP'),
        'randstein_anfang': ('por_rumble_triangle_b_01.material', 'RMBL'),
        'randstein_ende': ('por_rumble_triangle_b_03.material', 'RMBL'),
        'randstein_tief': ('por_rumble_triangle_b_02.material', 'RMBO'),
        'kunstrasen': (_POR_KUNSTRASEN, 'ASTR'),
    },
    grund=('por_grass_infield_a_01.material', 'GRS+'),
    kunstrasen=_POR_KUNSTRASEN,
    loch_mitte=(-920.129638671875 + 1024.0, -1008.2256469726562 + 1024.0),   # x −920…1128, z −1008…1040
)

#: Silverstone (aus dem eigenen Spielordner, ``spieltraeger``): Rollen nach Shader und Nutzung im Original.
#: Silverstone hat kein Betonmaterial im Terrain: Mauern und Gebäude bekommen den weiß getönten Auslauf-Asphalt
#: ``outfield_white_01`` (ts_ribbon wie die Fahrbahn, hell wie Beton; das Pflaster ``sil_pavement_a_01`` ist dunkel und hat
#: einen anderen Shader). Randstein: ``triangle_h_01``, der häufigste Randstein Silverstones (112.000 Vertices), aufgebaut
#: wie Portimãos Atlas (Muster längs alle 3,25 m, v 0,654…0,993); ``triangle_c`` ist nur eine weiße Kachel (bis 1.12.2026).
_SIL_KUNSTRASEN = "sil_track_off_green_01.material"
SILVERSTONE_KLASSEN = {
    'asphalt': ('sil_track_01_main.material', 'SDT+'),
    'boxengasse': ('sil_track_pit_grey_01.material', 'SDT+'),
    'randstein': ('sil_rumble_triangle_h_01.material', 'RMBL'),
    'linie': ('decal_line_white_01_main.material', 'MKNG'),
    'gras': ('sil_grass_infield_01.material', 'GRS+'),
    'kies': ('sil_gravel_to_grass_main_01.material', 'HDG+'),
    'mauer': ('sil_track_outfield_white_01.material', 'SCON'),
    'auslauf': ('sil_track_off_grey_01.material', 'SDT+'),
    'startbox': ('decal_line_white_01_main.material', 'MKNG'),
    'gebaeude': ('sil_track_outfield_white_01.material', 'SCON'),
    'wulst': ('sil_rumble_sausagekerb_d_02.material', 'BUMP'),
    'randstein_anfang': ('sil_rumble_triangle_h_01.material', 'RMBL'),
    'randstein_ende': ('sil_rumble_triangle_h_01.material', 'RMBL'),
    'randstein_tief': ('sil_rumble_triangle_h_01.material', 'RMBO'),
    'kunstrasen': (_SIL_KUNSTRASEN, 'ASTR'),
}

#: Texturmaße Silverstone (gemessen 1.12.2026 am Original-Terrain: Median m je UV-Einheit, 5.–95. Perzentil von v)
SILVERSTONE_UV = {"PERIODE_RANDSTEIN": 3.25, "RANDSTEIN_V": (0.654, 0.993), "PERIODE_WULST": 3.0,
                  "WULST_V": (0.762, 0.989), "PERIODE_LINIE": 1.66}

#: Ebenen der Spielstrecke, die der Portimão-Mod nicht hat (Messung 30.11.2026, ``silverref``)
SPIEL_EBENEN = {
    "animations": ("behalten", "Intro-Flagge und Zwischensequenz-Plätze; EventGraph verweist darauf (wie animations-objects)"),
    "artcameras": ("behalten", "statische Kameras (Menü/Präsentation), keine Geometrie"),
    "objects_decals_sponsors_f1": ("leeren", "Werbe-Decals auf der alten Fahrbahn"),
    "objects_sponsors_drs": ("leeren", "DRS-Schilder mit Kollision (PhysicsEntity) der alten Zonen"),
    "objects_sponsors_next": ("leeren", "Werbung/Startampel (Variante next) mit Kollision"),
    "objects_sponsors_prev": ("leeren", "Werbung/Startampel (Variante prev) mit Kollision"),
    "objects_sponsors_xmode": ("leeren", "Straight-Mode-Schilder mit Kollision"),
    "terrain_sponsors_previous": ("leeren", "Werbeflächen auf dem alten Gelände"),
    "scenery": ("behalten", "Kulisse außerhalb des Felds"),
    "sm": ("behalten", "Fernmodelle außerhalb des Felds"),
    "speedtrees-distant": ("behalten", "Baumgruppen außerhalb des Felds (Umland der Spielstrecke)"),
}


def spielstrecke(code: str, klassen: dict, grund: Tuple[str, str], kunstrasen: str, name: str,
                 loch_mitte=(0.0, 0.0), uv=None, kuerzel: str = "", startbruecke: str = "") -> Profil:
    return Profil(name=name, code=code, **_kennungen(code, "mid_terrain"), klassen=dict(klassen), grund=grund,
                  kunstrasen=kunstrasen, ebenen=dict(SPIEL_EBENEN), loch_mitte=tuple(loch_mitte), aussen_behalten=True,
                  uv=dict(uv or {}), kuerzel=kuerzel, startbruecke=startbruecke,
                  sponsorenebenen=("objects_sponsors", "objects_sponsors_next", "objects_sponsors_prev"),
                  randstein_farbmodus="dunkel")


#: Spielstrecken, die als Träger taugen (Feld 2.048 m wie Portimão, Materialprofil bekannt): Name → Loch-Mitte
SPIELTRAEGER = {"silverstone": (0.0, 0.0)}


def name_aus_manifest(manifest: dict) -> str:
    """Profilname eines Trägerpakets ohne das ERP zu öffnen: ``mapeditor.spieltraeger`` (``spieltraeger.referenz_bauen``),
    sonst Portimão."""
    return str(((manifest or {}).get("mapeditor") or {}).get("spieltraeger") or PORTIMAO.name)


def feld_aus_manifest(manifest: dict):
    """(Loch-Mitte, Kante) eines Spielträgers aus seinem Manifest (``mapeditor.loch_mitte``/``feld``, seit 1.12.2026),
    ältere Silverstone-Träger aus ``SPIELTRAEGER``; None, wenn unbekannt."""
    m = (manifest or {}).get("mapeditor") or {}
    if m.get("loch_mitte") is not None:
        return tuple(float(v) for v in m["loch_mitte"][:2]), float(m.get("feld") or 2048.0)
    name = name_aus_manifest(manifest)
    if name in SPIELTRAEGER:
        return SPIELTRAEGER[name], 2048.0
    return None


def versatz_ausgleich(manifest: dict) -> Tuple[float, float, float]:
    """Zusatzversatz, mit dem ein Projekt für das Portimão-Feld im Feld des Trägers an derselben Stelle relativ zur
    Lochmitte liegt: Loch-Mitte des Trägers − Loch-Mitte Portimão. Für Portimão (0, 0, 0)."""
    name = name_aus_manifest(manifest)
    if name == PORTIMAO.name:
        return (0.0, 0.0, 0.0)
    feld = feld_aus_manifest(manifest)
    if feld is None:
        raise ValueError("Base package %s: field of the game track unknown (rebuild the base package)" % name)
    (mx, mz), _kante = feld
    hoehe = float(((manifest or {}).get("mapeditor") or {}).get("hoehe") or 0.0)
    return (mx - PORTIMAO.loch_mitte[0], hoehe, mz - PORTIMAO.loch_mitte[1])


def ausgleich_messen(archiv) -> Tuple[float, float, float]:
    """``versatz_ausgleich`` aus einer Spiel-ERP statt aus dem Manifest des fertigen Grundpakets (dieselbe Messung)."""
    _code, haupt, _physik, aussen = _gelaende(archiv)
    (mx, mz), kante = feld_messen(archiv, haupt)
    return (mx - PORTIMAO.loch_mitte[0], hoehe_messen(archiv, haupt, aussen or "", (mx, mz), kante), mz - PORTIMAO.loch_mitte[1])


def _silverstone(code: str) -> Profil:
    return spielstrecke(code, SILVERSTONE_KLASSEN, ("sil_grass_outfield_01.material", "GRS+"), _SIL_KUNSTRASEN,
                        "silverstone", SPIELTRAEGER["silverstone"], SILVERSTONE_UV, "sil", r"^sil_dressing_gantry_b_")


def erkennen(archiv) -> Profil:
    """Profil zum geöffneten Träger: Portimão-Mod, Silverstone (Handprofil, im Spiel erprobt) oder jede andere
    Spielstrecke (``aus_spielarchiv``). Das Ergebnis hängt am Archiv: Der Bau ersetzt später das Gelände, und spätere
    Aufrufe dürfen nicht das neue Gelände vermessen."""
    fertig = getattr(archiv, "_traegerprofil", None)
    if fertig is not None:
        return fertig
    if archiv.find(PORTIMAO.terrain) is not None or any(
            r.resource_type == "TerrainRes" and "/tracks/portimao/" in r.identifier for r in archiv.resources):
        p = PORTIMAO
    else:
        code, haupt, _physik, _aussen = _gelaende(archiv)
        if haupt.endswith("/silverstone_terrain.idf?context=render") and any(
                r.identifier.endswith("/" + SILVERSTONE_KLASSEN["asphalt"][0]) for r in archiv.resources):
            p = _silverstone(code)
        else:
            p = aus_spielarchiv(archiv)
    try:
        archiv._traegerprofil = p
    except AttributeError:
        pass
    return p


#: Code im Trägerpaket einer Spielstrecke, falls das Manifest keinen nennt
TRAEGER_CODE_STANDARD = "silverref"


def aus_manifest(manifest: dict) -> Profil:
    """Profil eines Trägerpakets ohne das ERP zu öffnen (Code aus ``track_code``); für Vorschau/3D-Ansicht. Andere
    Spielstrecken als Silverstone: nur Code, Feld und Texturmaße (Materialien erst mit dem Archiv, ``erkennen``)."""
    name = name_aus_manifest(manifest)
    if name == PORTIMAO.name:
        return PORTIMAO
    code = str((manifest or {}).get("track_code") or TRAEGER_CODE_STANDARD)
    if name == "silverstone":
        return _silverstone(code)
    feld = feld_aus_manifest(manifest)
    if feld is None:
        raise ValueError("Base package %s: field of the game track unknown (rebuild the base package)" % name)
    (mx, mz), kante = feld
    b = "eaid://environment_package/tracks/%s/terrain/idf/" % code
    return Profil(name=name, code=code, terrain=b, aussen="", physik="", loch_mitte=(mx, mz), feld=kante,
                  aussen_behalten=True, ebenen=dict(SPIEL_EBENEN), randstein_farbmodus="dunkel",
                  sponsorenebenen=("objects_sponsors", "objects_sponsors_next", "objects_sponsors_prev"))


# ---------------------------------------------------------------------------- Jede Spielstrecke als Träger (1.12.2026)
# Nutzer 1.12.2026: „alle Strecken von Australien bis Abu Dhabi“ als Grundpaket. Statt eines Handprofils je Strecke leitet
# ``aus_spielarchiv`` das Profil aus dem zusammengeführten Archiv ab (Messung aller Strecken: docs/traeger_andere.md):
#
# * Hauptgelände = die TerrainRes mit Fahrphysik (``…?context=physics_terrain``), meist ``<code>_terrain``, Texas
#   ``tex_terrain``. Anschlussgelände = ``*_mid_terrain`` vor ``*_outer_terrain`` vor einem anderen Gelände
#   (Singapur ``sin_land_terrain``); ohne (Abu Dhabi, Baku, Catalunya, Mexiko) ist das Hauptgelände die ganze Welt.
# * Feld: Mitte des Hauptgeländes; Kante 2.048 m, bei größeren quadratischen Feldern (Spa, Suzuka 2.560 m) deren Kante.
# * Materialien je Generatorklasse nach Name und Shader unter den Render-Materialien des Hauptgeländes (eindeutig
#   im Gelände, wie ``spiel_geometrie._mat_index`` es verlangt), bei mehreren nach Dreieckszahl im Original.
#   Alle Layouts der Spielstrecken kennt ``grafik_terrain`` (Messung 1.12.2026); Texturmaße (``uv``) bleiben bei
#   Strecken ohne Messung die Portimão-Werte (Aussehen der Randsteine noch nicht abgestimmt).

#: Grundpakete nur für die Strecke selbst (Nutzer 25.12.2026): Monaco hat keine freie Fläche, die Stadt steigt bis an die Leitplanken
#: den Hang hinauf. Mit erhaltenem Original (``original.py``) bleibt sie, wie sie ist; ein vollständiger Neubau ließe Häuser schweben.
NUR_ORIGINAL = ("monaco",)
#: Endung der Rückwärtsstrecken im Spielordner
RUECKWAERTS = "_reverse"
#: Strecken des Kalenders (Australien bis Abu Dhabi) plus Madrid; Codes wie im Spielordner. Name für Menüs.
KALENDER = {
    "melbourne": "Melbourne", "shanghai": "Shanghai", "suzuka": "Suzuka", "bahrain": "Bahrain", "jeddah": "Jeddah",
    "miami": "Miami", "imola": "Imola", "monaco": "Monaco", "catalunya": "Barcelona-Catalunya", "montreal": "Montréal",
    "austria": "Spielberg", "silverstone": "Silverstone", "spa_francorchamps": "Spa-Francorchamps",
    "hungaroring": "Hungaroring", "zandvoort": "Zandvoort", "monza": "Monza", "madrid": "Madrid", "baku": "Baku",
    "singapore": "Singapur", "texas": "Austin", "mexico": "Mexiko-Stadt", "brazil": "Interlagos",
    "las_vegas": "Las Vegas", "losail": "Losail", "abu_dhabi": "Abu Dhabi",
    # Rückwärtsstrecken des Spiels (25.12.2026): eigene, vollständige Strecken im Spielordner. Als Grundpaket ihrer selbst bleibt
    # auch in Gegenrichtung das Original (docs/original_1zu1.md)
    "austria_reverse": "Spielberg (reverse)", "silverstone_reverse": "Silverstone (reverse)",
    "zandvoort_reverse": "Zandvoort (reverse)",
}

_RIBBON = ("ts_ribbon", "lt_ribbon")
_GRAS = ("terrain_4way_blend_grass",)
#: Bodenshader ohne Wiesenmischung: Las Vegas hat sein Gras als ``las_grass_a_01`` mit ``terrain_blended`` (Erde und Gras gemischt)
_BODEN = ("terrain_blended", "terrain_single")
#: Kachel (m) für ein solches Gras: Größe derselben Textur (``core_grass_a_02``) auf den übrigen Spielstrecken
KACHEL_GRAS_M = 10.4
#: Texturmaß je Wiederholung (m), das vom Original übernommen wird. Größere Werte stehen für Texturkoordinaten, die einmal über das ganze
#: Gelände laufen (nur Lagen mit Weltprojektion benutzen das Material, das Maß ist dann ohne Bedeutung)
TEXTURMASS_M = (1.5, 250.0)


def _hat(name: str, *woerter) -> bool:
    return any(w in name for w in woerter)


def _materialtabelle(archiv, terrain_id: str):
    """[(Dateiname, Shader, Dreiecke, Kieslagen)] der eindeutigen Render-Materialien des Hauptgeländes."""
    from ego import grafik as g
    from .spiel_weltkarten import kieslagen
    t = g.Terrain.aus_bytes(archiv.find(terrain_id).data())
    zaehler = {}
    for z in t.zeichnungen:
        zaehler[z.material] = zaehler.get(z.material, 0) + z.index_anzahl // 3
    namen = [m.rsplit("/", 1)[-1] for m in t.materialien]
    erg = []
    for i, (kennung, name) in enumerate(zip(t.materialien, namen)):
        if namen.count(name) != 1 or i >= len(t.material_puffer) or t.material_puffer[i][0] < 0:
            continue
        r = archiv.find(kennung)
        shader, kies = "", ()
        if r is not None:
            try:
                m = g.Material.aus_bytes(r.data())
                shader, kies = m.shader.rsplit("/", 1)[-1].split(".")[0], tuple(kieslagen(m))
            except Exception:  # noqa: BLE001 – unlesbares Material: nur nach Name zuordnen
                shader = ""
        erg.append((name, shader, zaehler.get(i, 0), kies))
    return erg


def _waehlen(tabelle, passt, rueckfall=None):
    kandidaten = [e for e in tabelle if passt(e[0], e[1])]
    if not kandidaten:
        return rueckfall
    return max(kandidaten, key=lambda e: e[2])[0]


def klassen_ableiten(tabelle) -> Tuple[dict, Tuple[str, str], str]:
    """Material je Generatorklasse (Name, Physikcode wie Portimão), Grund und Kunstrasenmaterial aus der Tabelle.

    Materialien mit Alpha-Shader (``terrain_4way_blend_bridge_alpha``, ``terrain_4way_blend_alpha``) sind Übergänge,
    die im Original über einem anderen Boden liegen; allein gelegt zeigen sie den Himmel (Forest Ridge auf Spa,
    6.12.2026: ``spa_gravel_bridge_a`` als Kies, die Kiesbetten waren durchsichtig). Sie scheiden aus."""
    tabelle = [e for e in tabelle if "alpha" not in e[1]] or list(tabelle)
    ribbon = lambda n, s: s.startswith(_RIBBON)                                     # noqa: E731
    asphalt = (_waehlen(tabelle, lambda n, s: ribbon(n, s) and _hat(n, "track") and not _hat(
        n, "pit", "off", "outfield", "kerb", "rumble", "drain", "line", "sponsor", "skid"))
        or _waehlen(tabelle, ribbon) or max(tabelle, key=lambda e: e[2])[0])
    boxengasse = _waehlen(tabelle, lambda n, s: ribbon(n, s) and _hat(n, "pit"), asphalt)
    randstein = (_waehlen(tabelle, lambda n, s: s.startswith("ts_rumble") and not _hat(n, "sausage"))
                 or _waehlen(tabelle, lambda n, s: (ribbon(n, s) or s.startswith("ts_rumble"))
                             and _hat(n, "kerb", "rumble") and not _hat(n, "sausage", "negative", "flat"))
                 or _waehlen(tabelle, lambda n, s: _hat(n, "kerb", "rumble") and not _hat(n, "sausage", "painted"))
                 or asphalt)
    wulst = _waehlen(tabelle, lambda n, s: _hat(n, "sausage"), randstein)
    linie = (_waehlen(tabelle, lambda n, s: s.startswith("ts_painted_line") and _hat(n, "white"))
             or _waehlen(tabelle, lambda n, s: s.startswith("ts_painted_line"))
             or _waehlen(tabelle, lambda n, s: _hat(n, "line") and _hat(n, "white"))
             or asphalt)
    gras = (_waehlen(tabelle, lambda n, s: s.startswith(_GRAS) and _hat(n, "grass") and _hat(n, "infield", "inner"))
            or _waehlen(tabelle, lambda n, s: s.startswith(_GRAS) and _hat(n, "grass"))
            or _waehlen(tabelle, lambda n, s: s.startswith(_GRAS))
            # Ohne Wiesenmaterial das größte Gras mit einfachem Bodenshader; bis 25.12.2026 lag in Las Vegas Asphalt neben der Strecke
            or _waehlen(tabelle, lambda n, s: s.startswith(_BODEN) and _hat(n, "grass", "turf", "lawn") and not _hat(n, "decal"))
            or asphalt)
    grund = (_waehlen(tabelle, lambda n, s: s.startswith(_GRAS) and _hat(n, "grass") and _hat(n, "outfield", "outer"))
             or gras)
    # Zandvoort nennt sein Kiesmaterial ``zan_bm_track_b``: ohne „gravel“ im Namen entscheidet die Kieslage (25.12.2026, vorher Gras)
    mit_kies = [e for e in tabelle if len(e) > 3 and e[3] and e[1].startswith(_GRAS)]
    kies = _waehlen(tabelle, lambda n, s: _hat(n, "gravel")) or _waehlen(mit_kies, lambda n, s: True, gras)
    auslauf = (_waehlen(tabelle, lambda n, s: ribbon(n, s) and _hat(n, "off", "outfield", "runoff", "tarmac")
                        and _hat(n, "grey", "gray", "tarmac") and not _hat(n, "pit"))
               or _waehlen(tabelle, lambda n, s: ribbon(n, s) and _hat(n, "off", "outfield", "runoff") and not _hat(
                   n, "green", "red", "yellow", "blue", "astro", "turf", "pit"))
               or asphalt)
    mauer = (_waehlen(tabelle, lambda n, s: ribbon(n, s) and _hat(n, "white") and not _hat(n, "line", "kerb", "rumble"))
             or _waehlen(tabelle, lambda n, s: _hat(n, "concrete")) or auslauf)
    kunst = (_waehlen(tabelle, lambda n, s: ribbon(n, s) and _hat(n, "astro", "green") and not _hat(n, "line"))
             or auslauf)
    klassen = {
        'asphalt': (asphalt, 'SDT+'), 'boxengasse': (boxengasse, 'SDT+'), 'randstein': (randstein, 'RMBL'),
        'linie': (linie, 'MKNG'), 'gras': (gras, 'GRS+'), 'kies': (kies, 'HDG+'), 'mauer': (mauer, 'SCON'),
        'auslauf': (auslauf, 'SDT+'), 'startbox': (linie, 'MKNG'), 'gebaeude': (mauer, 'SCON'), 'wulst': (wulst, 'BUMP'),
        'randstein_anfang': (randstein, 'RMBL'), 'randstein_ende': (randstein, 'RMBL'), 'randstein_tief': (randstein, 'RMBO'),
        'kunstrasen': (kunst, 'ASTR'),
    }
    return klassen, (grund, 'GRS+'), kunst


def texturmass(archiv, terrain_id: str, material: str) -> Optional[Tuple[float, float]]:
    """Meter je Wiederholung (u, v) der Textur von ``material`` im Original, flächengewichteter Median; ``None`` = nicht messbar oder
    außerhalb ``TEXTURMASS_M``.

    Der Kies der Spielstrecken ist unterschiedlich gekachelt (Austin 2,7 × 4,1 m, Silverstone 34 × 32 m). Mit festen 32 m war er auf
    Austin, Monza, dem Hungaroring, Spielberg, Montréal und in Las Vegas bis zum Zwölffachen gestreckt und unscharf (25.12.2026)."""
    import numpy as np
    from ego import grafik as g
    from ego import grafik_terrain as gt
    t = g.Terrain.aus_bytes(archiv.find(terrain_id).data())
    nummern = {i for i, m in enumerate(t.materialien) if m.rsplit("/", 1)[-1] == material}
    werte, flaechen = [], []
    for n in gt.terrain_lesen(archiv, terrain_id, nur=nummern):
        p, u = np.asarray(n.positionen, float)[n.dreiecke], np.asarray(n.uvs, float)[n.dreiecke]
        e1, e2, f1, f2 = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0], u[:, 1] - u[:, 0], u[:, 2] - u[:, 0]
        a, b, c = (np.einsum("ij,ij->i", x, y) for x, y in ((e1, e1), (e1, e2), (e2, e2)))
        det = a * c - b * b
        ok = det > 1e-6
        e1, e2, f1, f2, a, b, c, det = (x[ok] for x in (e1, e2, f1, f2, a, b, c, det))
        g1, g2 = (c[:, None] * e1 - b[:, None] * e2) / det[:, None], (a[:, None] * e2 - b[:, None] * e1) / det[:, None]
        werte.append(np.linalg.norm(f1[:, :, None] * g1[:, None] + f2[:, :, None] * g2[:, None], axis=2))
        flaechen.append(np.sqrt(det) / 2.0)
    if not werte or not sum(len(w) for w in werte):
        return None
    werte, flaechen = np.concatenate(werte), np.concatenate(flaechen)
    mass = []
    for achse in (0, 1):
        o = np.argsort(werte[:, achse])
        dichte = float(werte[o, achse][np.searchsorted(np.cumsum(flaechen[o]), flaechen.sum() / 2.0)])
        mass.append(1.0 / dichte if dichte > 1e-9 else float("inf"))
    return (round(mass[0], 2), round(mass[1], 2)) if all(TEXTURMASS_M[0] <= m <= TEXTURMASS_M[1] for m in mass) else None


def _gelaende(archiv):
    """(Code, Hauptgelände, Physik, Anschlussgelände oder None) einer Spielstrecke im Archiv."""
    render = [r.identifier for r in archiv.resources if r.resource_type == "TerrainRes"
              and r.identifier.endswith("?context=render") and "/tracks/" in r.identifier]
    haupt = [k for k in render if archiv.find(k.replace("?context=render", "?context=physics_terrain")) is not None]
    if len(haupt) != 1:
        raise ValueError("Base package: no unique main terrain with driving physics (%d found)" % len(haupt))
    haupt = haupt[0]
    code = haupt.split("/tracks/", 1)[1].split("/", 1)[0]
    andere = [k for k in render if k != haupt and k.split("/tracks/", 1)[1].split("/", 1)[0] == code]
    aussen = (next((k for k in andere if k.endswith("_mid_terrain.idf?context=render")), None)
              or next((k for k in andere if k.endswith("_outer_terrain.idf?context=render")), None)
              or next((k for k in andere if not _hat(k, "decals", "walls", "rumbles", "vista", "reverse")), None))
    return code, haupt, haupt.replace("?context=render", "?context=physics_terrain"), aussen


def feld_messen(archiv, terrain_id: str) -> Tuple[Tuple[float, float], float]:
    """(Mitte x/z, Kante) des Felds: Mitte des Hauptgeländes, Kante 2.048 m oder die eines größeren quadratischen
    Hauptgeländes bis 2.600 m (Spa, Suzuka)."""
    import numpy as np
    from ego import grafik_terrain as gt
    pos = np.concatenate([n.positionen for n in gt.terrain_lesen(archiv, terrain_id)]).astype(np.float64)
    x0, x1, z0, z1 = pos[:, 0].min(), pos[:, 0].max(), pos[:, 2].min(), pos[:, 2].max()
    mitte = (round(float(x0 + x1) / 2.0, 3), round(float(z0 + z1) / 2.0, 3))
    b, h = x1 - x0, z1 - z0
    kante = 2048.0
    if 2048.0 < min(b, h) <= 2600.0 and abs(b - h) < 64.0:
        kante = round(float(min(b, h)), 3)
    return mitte, kante


def hoehe_messen(archiv, terrain_id: str, aussen: str = "", mitte=(0.0, 0.0), kante: float = 2048.0) -> float:
    """Grundhöhe des Felds (1.12.2026): Median der Höhen des Originalgeländes im Feld. Projekte liegen auf Höhe 0; ohne
    Ausgleich lag die Strecke in Imola rund 40 m unter dem Umland (schwebende Bäume, Stufe am Feldrand). Der Median der
    Lochrandhöhen taugt nicht: Suzukas Anschlussgelände hat Ränder bis 2,5 km in tiefen Tälern (−29 m statt −7 m, die
    Bäume am Feldrand schwebten). ``aussen`` bleibt für spätere Verfeinerungen in der Signatur."""
    import numpy as np
    from ego import grafik_terrain as gt
    pos = np.concatenate([n.positionen for n in gt.terrain_lesen(archiv, terrain_id)]).astype(np.float64)
    h = kante / 2.0
    im = (np.abs(pos[:, 0] - mitte[0]) < h) & (np.abs(pos[:, 2] - mitte[1]) < h)
    return round(float(np.median(pos[im, 1] if im.any() else pos[:, 1])), 2)


def _kuerzel(tabelle) -> str:
    from collections import Counter
    c = Counter(e[0].split("_", 1)[0] for e in tabelle if "_" in e[0] and not e[0].startswith("decal"))
    return c.most_common(1)[0][0] if c else ""


def _kuerzel_aus_karten(archiv) -> str:
    """Präfix der Bodenkarten (``<k>_terrain_a_01_bm``), die ``spiel_weltkarten`` ersetzt; leer, wenn es keine gibt."""
    import re
    muster = re.compile(r"/([a-z0-9]+)_terrain_a_01_bm\.tif")
    for r in archiv.resources:
        m = muster.search(r.identifier)
        if m:
            return m.group(1)
    return ""


#: Kein Treffer (Spielstrecke ohne eigene Startbrücke: die Ampel hängt am Boxengebäude, Hungaroring, Shanghai)
KEINE_BRUECKE = r"(?!)"
#: Kandidaten der Startbrücke: Name und Ebenen, größter Abstand zur Startampel (Monza: 26 m)
_BRUECKE_NAME = r"gantry|bridge|startlight"
_BRUECKE_EBENEN = ("dressing", "buildings", "objects_sponsors", "objects_sponsors_next", "objects_sponsors_prev")
_BRUECKE_ABSTAND_M = 30.0


def startbruecke_finden(archiv, code: str) -> str:
    """Muster (genauer Kurzname) der Startbrücke einer Spielstrecke (2.12.2026): das Objekt mit „gantry“, „bridge“
    oder „startlight“ im Namen, das der Startampel (``core_lights_start_*``) am nächsten steht, höchstens 30 m. Die
    Namen sind je Strecke verschieden (``tex_startlights_gantry_a``, ``abu_bridge_startlights_a``,
    ``mel_gantry_overhang_g_001`` in einer Sponsorenebene …); ein Namensmuster traf in Imola, Spa oder Zandvoort alle
    Werbebrücken und in Texas, Brasilien, Abu Dhabi keine (die Ampel schwebte). ``KEINE_BRUECKE`` ohne Treffer."""
    import re
    import numpy as np
    from ego import pkg
    from . import spiel_welt
    ebenen = spiel_welt.layer_ressourcen(archiv, code)
    ampel, kandidaten = None, []
    for e in _BRUECKE_EBENEN:
        r = ebenen.get(e)
        if r is None:
            continue
        try:
            p = pkg.lesen(r.fragments[0].read())
        except Exception:
            continue
        for i in p.instanzen():
            if i.matrix is None:
                continue
            kurz = str(i.name).split("$")[-1]
            pos = np.asarray(i.matrix, float)[12:15]
            if re.match(r"core_lights_start_", kurz, re.I):
                ampel = pos if ampel is None else ampel
            elif re.search(_BRUECKE_NAME, kurz, re.I):
                kandidaten.append((kurz, pos))
    if ampel is None or not kandidaten:
        return KEINE_BRUECKE
    d, kurz = min((float(np.linalg.norm(pos - ampel)), kurz) for kurz, pos in kandidaten)
    return "^%s$" % re.escape(kurz) if d <= _BRUECKE_ABSTAND_M else KEINE_BRUECKE


def aus_spielarchiv(archiv, name: str = "", loch_mitte=None, feld=None) -> Profil:
    """Profil einer beliebigen Spielstrecke aus dem zusammengeführten Trägerarchiv (siehe oben)."""
    code, haupt, physik, aussen = _gelaende(archiv)
    tabelle = _materialtabelle(archiv, haupt)
    klassen, grund, kunst = klassen_ableiten(tabelle)
    if loch_mitte is None or feld is None:
        loch_mitte, feld = feld_messen(archiv, haupt)
    ebenen_da = {r.identifier.rsplit("/", 1)[-1] for r in archiv.resources if r.identifier.endswith(".layer")}
    sponsoren = tuple(e for e in ("objects_sponsors", "objects_sponsors_next", "objects_sponsors_prev")
                      if "%s-%s.layer" % (code, e) in ebenen_da) or ("objects_sponsors",)
    k = _kuerzel_aus_karten(archiv) or _kuerzel(tabelle)
    uv = {}
    kies = texturmass(archiv, haupt, klassen["kies"][0]) if klassen["kies"][0] != klassen["asphalt"][0] else None
    if kies:
        uv["PERIODE_KIES"] = kies
    if next(e[1] for e in tabelle if e[0] == klassen["gras"][0]).startswith(_BODEN):
        uv["PERIODE_GRAS"] = KACHEL_GRAS_M
    return Profil(name=name or code, code=code, terrain=haupt, aussen=aussen or "", physik=physik, klassen=klassen,
                  grund=grund, kunstrasen=kunst, ebenen=dict(SPIEL_EBENEN), loch_mitte=tuple(loch_mitte),
                  aussen_behalten=True, uv=uv, kuerzel=k, feld=float(feld),
                  startbruecke=startbruecke_finden(archiv, code),
                  sponsorenebenen=sponsoren, randstein_farbmodus="dunkel")
