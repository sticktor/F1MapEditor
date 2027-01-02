#!/usr/bin/env python3
"""Weltkarten: Boden, Ideallinie und Außenterrain der neuen Strecke statt Portimãos Luftbildern (docs/welt_texturen.md).

Erprobt in den Spieltests W1–W9 (29./30.10.2026, ``ego-werkzeuge/ergebnisse/welt_texturen_testpakete.md``).

    innenkarten          Blend-, Makro- und Grashöhenkarte aus den Oberflächenklassen des Generatornetzes
    trackinfo_bild       TrackInfo-Karte aus der Ideallinie (sonst liegt Portimãos Linie auf der Fahrbahn)
    aussenkarten         beide Karten des Außenterrains aus Höhe, Neigung und Rauschen
    biom_wueste          Schichttexturen der Grasmaterialien gegen Bahrains Wüste (Bodenbewuchs aus)
    farbton_setzen       Farbton der Grasschichten
    weltkarten_einsetzen alles zusammen für ``neue_strecke_tool.py bauen --weltkarten`` (braucht ``--welt-uv echt``)
"""

import os
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from ego import erp, grafik, grafik_terrain, grafik_textur_schreiben as gts
from . import platzierung, spiel_geometrie, umgebung

X0, Z0, KANTE = umgebung.LOCH
N = 1024
GRAS_SHADER = "terrain_4way_blend_grass.nefx2"
BIOMES = "eaid://environment_package/core_assets/shared_textures/terrain/textures/biomes/"
#: Schicht → Bahrain-Textur (Basisname ohne _dh/_n/_s), Spieltest W5
BIOM_WUESTE = {1: "core_desert_rock_a_01", 2: "core_desert_sand_a_02", 3: "core_desert_sand_a_02",
               4: "core_desert_conrete_a_02"}
BIOME = ("standard", "wueste")
#: Bahrains Sandmaterial: Von hier kommen die Werte, die zu den Wüstentexturen gehören. Ohne sie blieben die Grastönungen
#: des Grundpakets stehen (Silverstone 0,93–1,29 statt 0,68): Der Sand war im Spiel blass-giftgrün (22.12.2026).
WUESTE_MATERIAL = "bah_infield_sand_01.material"
WUESTE_KONSTANTEN = ("tint", "macro_weight", "uscale", "vscale")
#: Faktoren auf ``me_layerN_tint`` und die Außenfarben (Mechanik Spieltest W4)
FARBTOENE = {"standard": (1.0, 1.0, 1.0), "trocken": (1.15, 1.05, 0.75), "saftig": (0.85, 1.1, 0.85),
             "herbst": (1.25, 0.85, 0.55)}

# ------------------------------------------------------------------ Außenterrain
#: Außenterrain-Netze: Material → (Karte, Alpha wie im Original). Beide Karten liegen senkrecht von oben auf dem Netz
#: (uv = Lage im Netzquadrat), Zeile = v · Höhe wie die Innenkarten.
AUSSEN_NETZE = {"por_terrain_b.material": ("por_terrain_a_02_m", 23), "por_terrain_c.material": ("por_terrain_a_03_m", 255)}
AUSSEN_N = 2048
#: Farben der Karte. W8 lag beim Mittel der Originalkarten (≈ 82/88/62) und wirkte im Spiel viel dunkler als das Gras
#: der Strecke, weil Luftbilder ihre Helligkeit aus dem Kontrast ziehen; deshalb heller und grüner.
AUSSEN_GRAS = np.array([126.0, 142.0, 70.0])
AUSSEN_TROCKEN = np.array([142.0, 142.0, 84.0])
AUSSEN_WALD = np.array([92.0, 114.0, 58.0])
AUSSEN_FELS = np.array([136.0, 126.0, 104.0])
#: (Gras, Trocken, Wald, Fels) je Biom
AUSSEN_FARBEN = {"standard": (AUSSEN_GRAS, AUSSEN_TROCKEN, AUSSEN_WALD, AUSSEN_FELS),
                 "wueste": (np.array([176.0, 150.0, 106.0]), np.array([188.0, 162.0, 118.0]),
                            np.array([150.0, 124.0, 88.0]), np.array([138.0, 112.0, 88.0]))}
#: Mischkarte unter Kies (RGBA 0–255). Das Kiesmaterial (``…_gravel_to_grass…``, ``por_gravel_a``) ist ein 4-Wege-Mischer:
#: Kies ist die Grundlage, R, B und A legen Gras bzw. Geröll darüber. In allen Originalen (Silverstone, Spa, Suzuka, Bahrain,
#: Barcelona, Melbourne, Portimão …) steht unter Kies fast nur G (105–183). Bisher R 255 und B gestreut (I8-8, aus der
#: Reihenfolge der Lagen geschlossen): auf Silverstone sah das Kiesbett aus wie Rasen. Im Spiel verglichen 22.12.2026
#: (``ergebnisse/assistenten_themen_test.md``).
KIES_BLEND = (0, 160, 0, 0)
#: Kanal der Mischkarte je Lage (1–4) eines Bodenmaterials. Lage 1 ist die Grundlage und liegt dort, wo R, G und B klein sind; A ist kein
#: Anteil (0 und 255 zeigen dasselbe). Im Spiel gemessen am 25.12.2026 (``ergebnisse/bodenlagen.md``, je 285 m genau ein Kanal). Vorher galt
#: R = Lage 1 … A = Lage 4 (Spieltest W2 falsch gedeutet): Wiesen bekamen große Flecken trockenes Gras, in Zandvoort das Luftbild der
#: Umgebung samt Seen, in Madrid und Miami Asphalt.
KANAL_DER_LAGE = {2: 0, 3: 1, 4: 2}
#: Mittlere Mischung im Gras (RGBA) für Grundpakete ohne lesbare Mischkarte: Mitte der 25 Spielstrecken
GRAS_BLEND = (160.0, 45.0, 70.0, 185.0)
#: Grenzen, in denen die gemessene Mischung des Grundpakets gilt (die Karten enthalten auch Wald, Orte und Seen)
GRAS_GRENZEN = ((110.0, 200.0), (0.0, 75.0), (0.0, 115.0), (0.0, 255.0))
#: Lagen, die auf einer Wiese nichts zu suchen haben: Luft- und Satellitenbilder (Zandvoort, Miami), Asphalt (Madrid, Miami), Fels (Spa) …
KEINE_WIESE = re.compile(r"macro|_sat_|asphalt|concrete|conrete|brick|paint|track_tint|glass|lattice|rock|gavel|gravel|bridge")
NEUTRALE_NORMALE = "eaid://environment_package/core_assets/shared_textures/default/textures/blank_normal_a_01_n.tif"


def textur_kennung(a, name):
    """Kennung der ``….tif.image``-Ressource, deren Dateiname ``name`` ist (Pfad nach Umbenennung egal)."""
    treffer = [r.identifier for r in a if r.resource_type == "GfxSurfaceRes" and r.identifier.endswith("/" + name + ".tif.image")]
    if len(treffer) > 1:
        # Mod 1.0.2 legt für die Sponsorenfläche Kopien unter stageN/<hash>/ an; die Bodenkarte liegt in terrain/textures/
        treffer = [k for k in treffer if "/terrain/textures/" in k] or treffer
    if len(treffer) != 1:
        raise KeyError("Texture %s: %d matches" % (name, len(treffer)))
    return treffer[0]


def material_textur_kennung(a, material, slot="me_macroMap"):
    """Kennung der ``….tif.image``-Ressource, die das Material ``material`` (Dateiname) im ``slot`` nutzt. Mod 1.0.2 nennt die
    Außenterrain-Karten ``stage24_<hash>.tif`` statt ``por_terrain_a_02_m.tif``; das Material kennt den echten Namen."""
    treffer = [x for x in a if x.resource_type == "GfxMaterialRes" and x.identifier.endswith("/" + material)]
    if len(treffer) != 1:
        raise KeyError("Material %s: %d matches" % (material, len(treffer)))
    textur = grafik.Material.aus_bytes(treffer[0].data()).texturen().get(slot)
    if not textur or a.find(textur + ".image") is None:
        raise KeyError("Material %s: texture in slot %s is missing (%s)" % (material, slot, textur))
    return textur + ".image"


def textur_kopien(a, kennung):
    """Weitere ``….tif.image``-Ressourcen mit denselben Pixeldaten wie ``kennung``. Mod 1.0.2 (neues Konvertierungsskript) legt
    Kopien mit Hash-Namen an (``stage24_<hash>.tif``), die 28 Materialien (Asphalt, Beton, Linien, Gitter …) statt der
    Standardkarte benutzen; die Beschreibungsblöcke unterscheiden sich, die Pixel nicht."""
    res = a.find(kennung)
    if res is None or len(res.fragments) < 2:
        return []
    groesse, pixel = res.fragments[1].size, None
    kopien = []
    for x in a:
        if (x.resource_type != "GfxSurfaceRes" or x.identifier == kennung or len(x.fragments) < 2
                or x.fragments[1].size != groesse):
            continue
        if pixel is None:
            pixel = res.fragments[1].read()
        if x.fragments[1].read() == pixel:
            kopien.append(x.identifier)
    return kopien


def karte_schreiben(a, name, rgba, arbeit, tag, kennung=None):
    if arbeit:
        Image.fromarray(rgba, "RGBA").save(os.path.join(arbeit, "%s_%s.png" % (tag, name)))
    k = kennung or textur_kennung(a, name)
    kopien = textur_kopien(a, k)               # vor dem Ersetzen: danach gleichen die Pixel nicht mehr
    erg = {"textur": k, **{kk: v for kk, v in gts.textur_ersetzen(a, k, rgba, format=69, mips="voll").items()
                           if isinstance(v, (int, float, str))}}
    for kopie in kopien:
        gts.textur_ersetzen(a, kopie, rgba, format=69, mips="voll")
    if kopien:
        erg["kopien"] = len(kopien)
    return erg


#: Bodenkarten je Rolle: üblicher Name (``<k>_terrain_a_01_bm`` …) und Platz im Material
KARTEN = {"blend": ("_terrain_a_01_bm", "me_blendMap"), "makro": ("_terrain_a_01_m", "me_macroMap"),
          "grashoehe": ("_terrain_a_01_g", "me_grassHeightTex")}
#: Graue und leere Karten, die sich viele Materialien teilen: keine Bodenkarten einer Strecke
ALLGEMEINE_KARTE = re.compile(r"^(blank|default|flat|core)_")


def bodenkarte_schreiben(a, profil, rolle, rgba, arbeit, tag):
    """Karte ``rolle`` (``KARTEN``) des Bodens ersetzen; None, wenn das Grundpaket keine hat.

    Bei den meisten Grundpaketen heißt sie ``<k>_terrain_a_01_…``. Fünf fielen durch dieses Raster (25.12.2026, Spieltest Zandvoort:
    grüne Fahrbahn, bei 2.433 m das Luftbild eines Sees): Zandvoort und Shanghai nennen sie ``<k>_macro_a_01_…``, Baku die Farbkarte
    ``baku_terrain_m``, Singapur und Las Vegas haben nur eine Farbkarte (``<k>_macro_a_01_m``). Dort bekommen die Materialien, aus denen
    der Bau die Strecke macht, eine eigene Karte; die des Spiels bleibt, weil sie auch das Umland färbt."""
    ende, slot = KARTEN[rolle]
    name = (profil.kuerzel if profil is not None else "por") + ende
    if a is None or profil is None:
        return karte_schreiben(a, name, rgba, arbeit, tag)
    try:
        return karte_schreiben(a, name, rgba, arbeit, tag, textur_kennung(a, name))
    except KeyError:
        pass
    from ego import modell_import
    namen = {m for m, _code in profil.klassen.values()}
    treffer = []
    for r in a:
        if r.resource_type == "GfxMaterialRes" and r.identifier.rsplit("/", 1)[-1] in namen:
            m = grafik.Material.aus_bytes(r.data())
            alt = m.texturen().get(slot)
            if alt and not ALLGEMEINE_KARTE.match(alt.rsplit("/", 1)[-1]) and (rolle == "makro" or m.shader.endswith(GRAS_SHADER)):
                treffer.append((r, alt))       # Mischkarten anderer Shader (Randstein) sind keine Bodenkarten
    if not treffer:
        return None
    neu = "eaid://environment_package/tracks/%s/terrain/textures/mapeditor_%s.tif" % (profil.code, rolle)
    if arbeit:
        Image.fromarray(rgba, "RGBA").save(os.path.join(arbeit, "%s_mapeditor_%s.png" % (tag, rolle)))
    for x in modell_import.textur_ressourcen(neu, rgba, 69):
        a.add_resource(x.kennung, x.typ, [(n, d) for n, d, _flags, _k in x.fragmente], unknown=x.unknown,
                       flags=modell_import.FRAGMENT_FLAGS)
    for r, alt in treffer:
        r.set_fragment_data(0, grafik.material_aendern(r.data(), texturen={alt: neu}))
    return {"textur": neu, "statt": sorted({alt.rsplit("/", 1)[-1] for _r, alt in treffer}), "materialien": len(treffer)}


def grasmaterialien(a):
    erg = []
    for r in a:
        if r.resource_type == "GfxMaterialRes" and "/terrain/" in r.identifier:
            m = grafik.Material.aus_bytes(r.data())
            if m.shader.endswith(GRAS_SHADER):
                erg.append((r, m))
    return erg


def kieslagen(m):
    """Nummern der Lagen (1–4) eines Bodenmaterials, deren Albedo Kies zeigt (``core_gavel_a_02``, ``core_gravel_c_01``)."""
    t = m.texturen()
    return [i for i in range(1, 5) if any(w in t.get("me_layer%d_albedoMap" % i, "").rsplit("/", 1)[-1].lower()
                                          for w in ("gavel", "gravel"))]


def wiesenlagen(m):
    """Nummern der Lagen 2–4 eines Bodenmaterials, die der Bau als Wiese ausstreuen darf (``KEINE_WIESE``)."""
    t = m.texturen()
    namen = {i: t.get("me_layer%d_albedoMap" % i, "").rsplit("/", 1)[-1].lower() for i in KANAL_DER_LAGE}
    return [i for i, n in namen.items() if n and not KEINE_WIESE.search(n)]


def kies_blend(m):
    """Mischung unter Kies: wie in den Originalen Grundlage und Lage 3; ist nur Lage 2 oder 4 Kies (Zandvoort), dann deren Kanal."""
    lagen = kieslagen(m) if m is not None else []
    if not lagen or 1 in lagen or 3 in lagen:
        return KIES_BLEND
    farbe = [0, 0, 0, 0]
    farbe[KANAL_DER_LAGE[lagen[-1]]] = 255
    return tuple(farbe)


def gras_mischung(a, m):
    """Mittlere Mischung (RGBA) der Wiesen in der Mischkarte des Grundpakets, solange sie noch im Archiv liegt; Vorlage für die Karte des
    Baus, damit die Wiese aussieht wie an der Spielstrecke. ``GRAS_BLEND`` ohne lesbare Karte."""
    from ego import grafik_textur
    karte = m.texturen().get("me_blendMap", "") if m is not None else ""
    if a is None or not karte or ALLGEMEINE_KARTE.match(karte.rsplit("/", 1)[-1]):
        return GRAS_BLEND
    try:                                                     # die größte Stufe im Archiv genügt, die feinen liegen daneben
        bild = grafik_textur.textur_bild(grafik.Textur.aus_ressource(a.find(karte + ".image")))
        w = np.asarray(bild.convert("RGBA").resize((512, 512), Image.BOX), float).reshape(-1, 4)
    except (AttributeError, KeyError, ValueError, OSError, grafik_textur.TexturFehler):
        return GRAS_BLEND
    r, g, b = w[:, 0], w[:, 1], w[:, 2]
    wiese = (r + g + b > 60) & ~((g > 90) & (r < 40) & (b < 40))     # ohne leere Flächen und Kies
    if wiese.mean() < 0.02:
        return GRAS_BLEND
    return tuple(float(np.clip(x, lo, hi)) for x, (lo, hi) in zip(w[wiese].mean(0), GRAS_GRENZEN))


def gras_blend(mischung, lagen, d_hart):
    """Mischkarte (N, N, 4), Werte 0–255, einer Wiese: ``mischung`` im Mittel, großflächig wechselnd zwischen den Grasarten, trockenes
    Gras in Flecken und am Rand harter Flächen. Lagen außerhalb von ``lagen`` bleiben aus, ihr Anteil geht an die erste erlaubte."""
    n2, n3, n4 = _rauschen(2, 24, 1.8), _rauschen(3, 12, 1.8), _rauschen(4, 96, 1.4)
    r, g, b, a = mischung
    rand = np.clip(1.0 - (d_hart - 1.0) / 3.0, 0, 1) * (d_hart > 0)
    anteil = {2: r * (0.7 + 0.4 * n2 + 0.2 * n4), 3: g * 2.6 * n3 ** 2 + 25.0 * rand * n4, 4: b * (0.3 + 1.4 * (1.0 - n2))}
    erlaubt = [i for i in anteil if i in lagen]
    bild = np.zeros((N, N, 4))
    for i, w in anteil.items():
        if erlaubt:
            bild[..., KANAL_DER_LAGE[i if i in lagen else erlaubt[0]]] += w
    bild[..., 3] = a
    return np.clip(bild, 0, 255)


def _rauschen(saat, zellen, staerke=1.0):
    """Glattes Rauschen 0…1 in N×N (Wertrauschen, bikubisch hochskaliert)."""
    rng = np.random.default_rng(saat)
    klein = (rng.random((zellen, zellen)) * 255).astype(np.uint8)
    gross = np.asarray(Image.fromarray(klein, "L").resize((N, N), Image.BICUBIC), np.float64) / 255.0
    return np.clip(0.5 + (gross - 0.5) * staerke, 0, 1)


def _abstand(maske, schritte):
    """Abstand in Texeln zur Maske (Schachbrett-Näherung), begrenzt auf ``schritte``."""
    d = np.full(maske.shape, float(schritte), np.float64)
    aktuell = maske.copy()
    d[aktuell] = 0
    for k in range(1, schritte + 1):
        n = aktuell.copy()
        n[1:] |= aktuell[:-1]; n[:-1] |= aktuell[1:]; n[:, 1:] |= aktuell[:, :-1]; n[:, :-1] |= aktuell[:, 1:]
        d[n & ~aktuell] = k
        aktuell = n
    return d


def welt_bereich(npz, loch=None):
    """Quadrat der echten Welt-UV wie im Bau (``spiel_geometrie.welt_uv_bereich``: Loch ∪ Strecke + 50 m). ``loch``:
    (x0, z0, Kante) des Trägers (``traegerprofil.Profil.loch``), Standard Portimão."""
    x0, z0, kante = loch or (X0, Z0, KANTE)
    pos = platzierung.punkte(np.load(npz)["vertices"])
    return spiel_geometrie.welt_uv_bereich({"x0": x0, "z0": z0, "kante": kante}, pos)


def klassenraster(npz, bereich):
    """Texelraster der Generatorklassen (Namen → bool-Maske) im Quadrat ``bereich`` (x0, z0, Kante)."""
    d = np.load(npz)
    namen = [str(x) for x in d["oberflaechen_namen"]]
    pos = platzierung.punkte(d["vertices"])
    bx, bz, bk = bereich
    u = (pos[:, 0] - bx) / bk * N
    v = (pos[:, 2] - bz) / bk * N
    tri, o = d["dreiecke"].astype(np.int64), d["oberflaeche"].astype(np.int64)
    masken = {}
    for k, name in enumerate(namen):
        bild = Image.new("1", (N, N), 0)
        zeichner = ImageDraw.Draw(bild)
        for t in tri[o == k]:
            zeichner.polygon([(u[i], v[i]) for i in t], fill=1, outline=1)
        masken[name] = np.asarray(bild, bool)
    return masken


def innenkarten(a, arbeit, npz, tag="bau", flecken_bis_m=None, bewuchs=True, profil=None, bereich=None, wueste=False):
    """``flecken_bis_m``: Erdflecken nur bis zu diesem Abstand von harten Flächen (Spielbild W6: auf Hügeln hart begrenzt
    und mit sichtbar kachelnder Erdtextur); None = überall. ``bewuchs=False``: Grashöhe 0, kein Bodenbewuchs (Wüste).
    ``arbeit``: Ordner für PNG-Kopien der Karten oder None. ``profil``: Trägerprofil (Loch, Kartennamen), Standard Portimão.
    ``bereich``: Quadrat (x0, z0, Kante) der echten Welt-UV, wie die Geometrie es gesetzt hat (``geometrie_einsetzen`` →
    ``welt_uv_bereich``). Ohne Angabe aus dem Profil-Loch berechnet; das weicht ab, wenn der Bau ein anderes Loch misst
    (Suzuka als Grundpaket: Profil 2.560 m, gemessen 3.761 m; die Grashöhenkarte lag verschoben, Gras auf der Fahrbahn,
    4.12.2026). ``wueste``: Die Lagen werden danach gegen Sand und Fels getauscht, dafür gilt die erprobte Mischung."""
    if bereich is None:
        bereich = welt_bereich(npz, profil.loch if profil is not None else None)
    bereich = tuple(float(v) for v in bereich)
    m_je_texel = bereich[2] / N
    masken = klassenraster(npz, bereich)
    fahrbahn = np.zeros((N, N), bool)
    for k in ("asphalt", "randstein", "boxengasse", "linie", "auslauf", "startbox", "gebaeude"):
        fahrbahn |= masken.get(k, False)
    kies = masken.get("kies", np.zeros((N, N), bool))
    mauer = masken.get("mauer", np.zeros((N, N), bool))
    hart = fahrbahn | kies | mauer
    d_hart = _abstand(hart, int(330 / m_je_texel) + 1) * m_je_texel     # Meter, bis ≈ 330 m
    # Streifen 2–8 m neben harten Flächen, ausgefranst, dazu Flecken: kahler Boden für Farb- und Staubkarte (und die Wüste)
    n1, n2, n3, n4 = _rauschen(1, 48, 1.6), _rauschen(2, 24, 1.8), _rauschen(3, 12, 1.8), _rauschen(4, 96, 1.4)
    erde = np.clip(1.0 - (d_hart - 2.0) / (6.0 + 6.0 * n4), 0, 1) * (d_hart > 0)
    flecken = np.clip((n1 - 0.72) * 5, 0, 1)
    if flecken_bis_m is not None:
        flecken = flecken * np.clip((flecken_bis_m - d_hart) / (flecken_bis_m / 2.0), 0, 1)
    # Flecken nie auf harten Flächen (Tutorial-Video 4.11.2026: braun-grüne Wolken auf dem Asphalt der Speedway-Strecke)
    flecken = flecken * ~hart
    erde = np.maximum(erde, flecken)
    # Mischkarte: Lagen 2–4 über der Grundlage (KANAL_DER_LAGE)
    material = {}
    if a is not None and profil is not None:
        gesucht = {profil.klassen["gras"][0], profil.grund[0], profil.klassen["kies"][0]}
        material = {r.identifier.rsplit("/", 1)[-1]: m for r, m in grasmaterialien(a) if r.identifier.rsplit("/", 1)[-1] in gesucht}
    mischung = {}
    if wueste:
        blend = np.stack([erde, n2 * (1 - erde), (1.0 - n2) * (1 - erde), n3 * (1 - erde)], axis=2) * 255.0
    else:
        blend = None
        for klasse, name in (("grund", profil.grund[0] if profil else ""), ("gras", profil.klassen["gras"][0] if profil else "")):
            m = material.get(name)
            mitte, lagen = gras_mischung(a, m), wiesenlagen(m) if m is not None else list(KANAL_DER_LAGE)
            mischung[klasse] = {"material": name, "lagen": lagen, "mitte": [round(x) for x in mitte]}
            bild = gras_blend(mitte, lagen, d_hart)
            if blend is None:
                blend = bild
            elif "gras" in masken:                           # Wiese an der Strecke: eigenes Material, andere Lagen möglich (Miami)
                blend[masken["gras"]] = bild[masken["gras"]]
    blend[kies] = kies_blend(material.get(profil.klassen["kies"][0]) if profil is not None else None)
    blend = np.clip(blend, 0, 255).astype(np.uint8)
    # Makrokarte: Overlay um Grau 128 (W1: färbt auch den Asphalt). Werte wie der bisherige Bau mit konstanter Welt-UV
    # (bericht.json → geometrie.vorlagen.uv_welt_makrofarbe): Fahrbahn 128/128/127, Kies 141, Mauer 132, Gras 128/128/98;
    # nur das Gras wird großflächig variiert (±12 %), Erdstreifen leicht bräunlich.
    gras_rgb = np.array([128.0, 128.0, 98.0])
    makro = gras_rgb[None, None, :] * (0.88 + 0.24 * _rauschen(5, 16, 1.5))[..., None]
    makro = makro * (1.0 - 0.2 * erde[..., None]) + np.array([140.0, 124.0, 100.0]) * 0.2 * erde[..., None]
    # 20.11.2026 (Bild des Nutzers, Feature GP): Fahrbahnränder olivgrün-grau. Die Karte hat ≈ 2 m je Texel, der Asphalt
    # filtert am Rand (in der Ferne über Mip-Stufen noch breiter) die Grasfarbe mit B 98 ein. Deshalb neben harten Flächen
    # erst neutral (wie der Asphalt), Gras ab 6 m über weitere 6 m einblenden.
    saum = np.clip((d_hart - 6.0) / 6.0, 0, 1)[..., None]
    makro = np.array([128.0, 128.0, 127.0]) * (1.0 - saum) + makro * saum
    makro[fahrbahn] = (128, 128, 127)
    makro[kies] = (141, 141, 141)
    makro[mauer] = (132, 131, 131)
    # Alpha = Maske „kahler/trockener Boden“ (Portimão: Median 1 unter Asphalt, 4 im Gras; hell nur auf kahlen Flächen).
    # 255 überall machte im Spieltest W6 die ganze Fahrbahn staubig-braun. Hier: 0 auf harten Flächen, im Gras nur in
    # den Erdstreifen leicht erhöht.
    alpha = np.clip(erde * 90.0, 0, 255)
    alpha[hart] = 0
    makro_rgba = np.dstack([np.clip(makro, 0, 255).astype(np.uint8), alpha.astype(np.uint8)])
    # Grashöhe: 0 auf harten Flächen, weicher Übergang 3 m, im Gras 120–230; bis 320 m um die Strecke, außen 0
    # Gras erst ab anderthalb Texeln neben harten Flächen: die Karte wird zwischen Texeln interpoliert, bei groben
    # Karten (Suzuka 3,7 m je Texel) reichte das Gras sonst auf den Asphalt (Nutzertest 5.12.2026)
    gras_ab = max(1.0, 1.5 * m_je_texel)
    hoehe = np.clip((d_hart - gras_ab) / 3.0, 0, 1) * (120 + 110 * _rauschen(6, 64, 1.5))
    hoehe *= np.clip((320.0 - d_hart) / 60.0, 0, 1)
    gras = np.zeros((N, N, 4), np.uint8)
    if not bewuchs:
        hoehe = np.zeros_like(hoehe)
    gras[..., 0] = gras[..., 1] = np.clip(hoehe, 0, 255).astype(np.uint8)
    gras[..., 3] = 255
    karten = {rolle: bodenkarte_schreiben(a, profil, rolle, bild, arbeit, tag)
              for rolle, bild in (("blend", blend), ("makro", makro_rgba), ("grashoehe", gras))}
    if a is not None and karten["makro"] is None:
        raise KeyError("no colour map in the ground materials")
    return {**karten, **({"mischung": mischung} if mischung else {}), "texel_fahrbahn": int(fahrbahn.sum()), "texel_kies": int(kies.sum()),
            "welt_uv_bereich": [round(v, 3) for v in bereich], "m_je_texel": round(m_je_texel, 3)}


def ideallinie_stationen(a, ideal, asphalt="por_track_a.material"):
    """Je Querschnitt der Fahrbahn: Zusatz-UV (Rundenfortschritt z, Querlage w) der Ideallinie und Fahrbahnbreite.

    Liest die Asphaltnetze aus dem gebauten Archiv, damit Fortschritt und Querlage genau die Werte sind, die der Shader
    bekommt. Rückgabe: Arrays (z, w, breite_m), nach z sortiert."""
    pos, zus = [], []
    for r in a:
        if r.resource_type != "TerrainRes":
            continue
        t = grafik.Terrain.aus_bytes(r.data())
        for n in grafik_terrain.terrain_lesen(a, r.identifier):
            if t.materialien[n.material].endswith("/" + asphalt):
                pos.append(n.positionen)
                zus.append(n.uv_zusatz)
    if not pos:
        raise KeyError("no asphalt mesh %s" % asphalt)
    pos, zus = np.concatenate(pos), np.concatenate(zus)
    pz = np.asarray(ideal["position"], float)[:, (0, 2)]
    pr = np.asarray(ideal["progress"], float)
    z_all = np.round(zus[:, 2].astype(np.float64), 6)
    erg = []
    for z in np.unique(z_all):
        g = np.flatnonzero(z_all == z)
        if len(g) < 2:
            continue
        i0, i1 = g[np.argmin(zus[g, 3])], g[np.argmax(zus[g, 3])]
        p0, p1 = pos[i0][[0, 2]], pos[i1][[0, 2]]
        w0, w1 = float(zus[i0, 3]), float(zus[i1, 3])
        e = p1 - p0
        l2 = float(e @ e)
        if l2 < 1.0 or w1 - w0 < 0.5:
            continue
        nah = np.abs((pr - z + 0.5) % 1.0 - 0.5) < 0.03
        q = pz[nah] - p0
        f = np.clip(q @ e / l2, 0, 1)
        k = int(np.argmin(np.linalg.norm(q - f[:, None] * e, axis=1)))
        erg.append((z, w0 + float(f[k]) * (w1 - w0), np.sqrt(l2) / (w1 - w0)))
    return tuple(np.array(erg).T)


def trackinfo_bild(z, w, breite_m, hoehe=64, spalten=16384):
    """TrackInfo-Karte: Spalte = Rundenfortschritt, Zeile = Querlage (v · Höhe, am Portimão-Original nachgemessen).

    R/A = Ideallinie wie im Original: Trapez, 2,2 m voll, 6 m gesamt (Portimão bei ≈ 13,5 m Fahrbahn: 10 bzw. 28 von
    64 Zeilen). G fast konstant, B null. Portimãos zwei dunkle Querstriche in G entfallen."""
    c = (np.arange(spalten) + 0.5) / spalten
    wi = np.interp(c, z, w, period=1.0)
    bi = np.interp(c, z, breite_m, period=1.0)
    zeilen = ((np.arange(hoehe) + 0.5) / hoehe)[:, None]
    abstand = np.abs(zeilen - wi[None, :]) * bi[None, :]
    linie = np.clip((3.0 - abstand) / (3.0 - 1.1), 0, 1)
    bild = np.zeros((hoehe, spalten, 4), np.uint8)
    bild[..., 0] = np.round(linie * 255).astype(np.uint8)
    bild[..., 1] = 241
    bild[0, :, 1], bild[-1, :, 1] = 230, 233
    bild[..., 3] = np.round(105 + 150 * linie).astype(np.uint8)
    return bild


def trackinfo_schreiben(a, profil, bild, arbeit):
    """TrackInfo-Karte (Gummispur, Ideallinie) unter ihrem üblichen Namen, sonst die Karte, die der Asphalt benutzt."""
    name = profil.kuerzel + "_trackinfo_a_01_inf"
    try:
        kennung = textur_kennung(a, name)
    except KeyError:
        kennung = material_textur_kennung(a, profil.klassen["asphalt"][0], "me_trackInfoMap")
    return karte_schreiben(a, name, bild, arbeit, "bau", kennung)


def hoehenraster(pos, tri, x0, z0, kante, n, block=20000):
    """Höhe je Texel (n×n) aus einem Dreiecksnetz, Texelmitte, ohne Netz NaN.

    Vektorisiert (26.11.2026, Mapeditor/docs/3d_ladeperformance.md): Dreiecke nach Größe ihres Texelrechtecks
    gebündelt, dieselbe Rechnung wie ``_hoehenraster_schleife``; liegen Texel in mehreren Dreiecken (Kanten), gilt wie
    dort das spätere Dreieck. Ergebnis bitgleich zur Schleife, rund 20-mal schneller."""
    h = np.full((n, n), np.nan)
    pos = np.asarray(pos)                 # Datentyp wie die Schleife (float32-Netze rechnen in float32)
    tri = np.asarray(tri).reshape(-1, 3)
    px = (pos[:, 0] - x0) / kante * n - 0.5
    pz = (pos[:, 2] - z0) / kante * n - 0.5
    xs, zs, ys = px[tri], pz[tri], pos[tri, 1]
    i0 = np.maximum(np.floor(xs.min(1)).astype(np.int64), 0)
    i1 = np.minimum(np.ceil(xs.max(1)).astype(np.int64), n - 1)
    j0 = np.maximum(np.floor(zs.min(1)).astype(np.int64), 0)
    j1 = np.minimum(np.ceil(zs.max(1)).astype(np.int64), n - 1)
    d = (zs[:, 1] - zs[:, 2]) * (xs[:, 0] - xs[:, 2]) + (xs[:, 2] - xs[:, 1]) * (zs[:, 0] - zs[:, 2])
    gueltig = (i1 >= i0) & (j1 >= j0) & (np.abs(d) >= 1e-12)
    sx = np.zeros(len(tri), np.int64)
    sz = np.zeros(len(tri), np.int64)
    sx[gueltig] = np.ceil(np.log2(i1[gueltig] - i0[gueltig] + 1)).astype(np.int64)
    sz[gueltig] = np.ceil(np.log2(j1[gueltig] - j0[gueltig] + 1)).astype(np.int64)
    stufe = sx * 64 + sz
    flach, welche, werte = [], [], []
    for s in np.unique(stufe[gueltig]):
        kx, kz = 1 << int(s // 64), 1 << int(s % 64)
        oz, ox = np.mgrid[0:kz, 0:kx]
        auswahl = np.flatnonzero(gueltig & (stufe == s))
        je = max(1, block // (kx * kz))
        for a in range(0, len(auswahl), je):
            t = auswahl[a:a + je]
            xx = i0[t, None, None] + ox
            zz = j0[t, None, None] + oz
            innen = (xx <= i1[t, None, None]) & (zz <= j1[t, None, None])
            X, Z, Y, D = xs[t][:, :, None, None], zs[t][:, :, None, None], ys[t][:, :, None, None], d[t, None, None]
            l0 = ((Z[:, 1] - Z[:, 2]) * (xx - X[:, 2]) + (X[:, 2] - X[:, 1]) * (zz - Z[:, 2])) / D
            l1 = ((Z[:, 2] - Z[:, 0]) * (xx - X[:, 2]) + (X[:, 0] - X[:, 2]) * (zz - Z[:, 2])) / D
            l2 = 1.0 - l0 - l1
            m = innen & (l0 >= -1e-9) & (l1 >= -1e-9) & (l2 >= -1e-9)
            if not m.any():
                continue
            wert = l0 * Y[:, 0] + l1 * Y[:, 1] + l2 * Y[:, 2]
            flach.append((zz * n + xx)[m])
            welche.append(np.broadcast_to(t[:, None, None], m.shape)[m])
            werte.append(wert[m])
    if flach:
        flach, welche, werte = np.concatenate(flach), np.concatenate(welche), np.concatenate(werte)
        folge = np.argsort(welche, kind="stable")              # Reihenfolge der Dreiecke wie in der Schleife
        flach, werte = flach[folge][::-1], werte[folge][::-1]
        _, letzte = np.unique(flach, return_index=True)        # erstes Vorkommen rückwärts = letztes Dreieck
        h.ravel()[flach[letzte]] = werte[letzte]
    return h


def _hoehenraster_schleife(pos, tri, x0, z0, kante, n):
    """Ursprüngliche Fassung (Schleife je Dreieck), Referenz für den Test."""
    h = np.full((n, n), np.nan)
    px = (pos[:, 0] - x0) / kante * n - 0.5
    pz = (pos[:, 2] - z0) / kante * n - 0.5
    for t in tri:
        xs, zs, ys = px[t], pz[t], pos[t, 1]
        i0, i1 = max(int(np.floor(xs.min())), 0), min(int(np.ceil(xs.max())), n - 1)
        j0, j1 = max(int(np.floor(zs.min())), 0), min(int(np.ceil(zs.max())), n - 1)
        d = (zs[1] - zs[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (zs[0] - zs[2])
        if i1 < i0 or j1 < j0 or abs(d) < 1e-12:
            continue
        zz, xx = np.mgrid[j0:j1 + 1, i0:i1 + 1]
        l0 = ((zs[1] - zs[2]) * (xx - xs[2]) + (xs[2] - xs[1]) * (zz - zs[2])) / d
        l1 = ((zs[2] - zs[0]) * (xx - xs[2]) + (xs[0] - xs[2]) * (zz - zs[2])) / d
        l2 = 1.0 - l0 - l1
        m = (l0 >= -1e-9) & (l1 >= -1e-9) & (l2 >= -1e-9)
        h[zz[m], xx[m]] = (l0 * ys[0] + l1 * ys[1] + l2 * ys[2])[m]
    return h


def _glatt01(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def _welt_fraktal(saat, ausschnitt, n, zellen=(48, 96, 192, 384, 768, 1536, 3072)):
    """Fraktales Rauschen ≈ 0…1 aus einem festen Feld: ``ausschnitt`` (fx, fz, fk) in Anteilen des 24,6-km-Quadrats.
    Beide Karten lesen dasselbe Feld, am Übergang der Netze passen die Muster deshalb zusammen."""
    fx, fz, fk = ausschnitt
    rng = np.random.default_rng(saat)
    summe, norm = np.zeros((n, n)), 0.0
    for k, z in enumerate(zellen):
        klein = rng.random((z, z), np.float32)
        box = (fx * z, fz * z, (fx + fk) * z, (fz + fk) * z)
        o = np.asarray(Image.fromarray(klein, "F").resize((n, n), Image.BICUBIC, box=box), np.float64)
        w = 0.6 ** k
        summe += w * (o - 0.5) / 0.2
        norm += w * w
    return np.clip(0.5 + 0.25 * summe / np.sqrt(norm), 0, 1)


def _mischen(farbe, ziel, anteil):
    return farbe + (ziel - farbe) * anteil[..., None]


def aussen_farben(h, m_je_texel, ausschnitt, farben=None):
    """RGB-Karte des Außenterrains aus Höhe (ohne Netz NaN) und Rauschen: Gras, trockene Flächen und Wald nach Rauschen,
    Fels an steilen Hängen und in großer Höhe, am Lochrand reines Gras. Weiche, breite Übergänge: Schmale Schwellen
    ergaben im Vorschaubild ein Tarnmuster. Die Muster sind richtungslos und werden an Hängen deshalb nicht sichtbar
    gezogen."""
    gras_f, trocken_f, wald_f, fels_f = AUSSEN_FARBEN["standard"] if farben is None else farben
    n = h.shape[0]
    rand = np.isnan(h)
    roh = np.where(rand, np.nanmean(h), h)
    gz, gx = np.gradient(roh, m_je_texel)
    neigung = np.hypot(gx, gz)
    neigung[rand] = 0
    f1 = _welt_fraktal(101, ausschnitt, n)
    f2 = _welt_fraktal(102, ausschnitt, n)
    f3 = _welt_fraktal(103, ausschnitt, n)
    f4 = _welt_fraktal(104, ausschnitt, n)
    fein = _welt_fraktal(105, ausschnitt, n, zellen=(768, 1536, 3072))
    hoch = _glatt01((roh - 150.0) / 550.0)
    fels = 0.85 * _glatt01((neigung - 0.75) / 0.7) * _glatt01((f3 - 0.15) / 0.6)
    fels = np.maximum(fels, 0.6 * _glatt01((roh - 600.0) / 500.0) * _glatt01((f3 - 0.2) / 0.5))
    trocken = np.clip(0.6 * _glatt01((f2 - 0.38) / 0.42) + 0.3 * hoch, 0, 0.8)
    wald = 0.6 * _glatt01((f1 - 0.36) / 0.4) * (1.0 - 0.75 * hoch)
    farbe = np.ones((n, n, 3)) * gras_f
    farbe = _mischen(farbe, trocken_f, trocken)
    farbe = _mischen(farbe, wald_f, wald)
    farbe = _mischen(farbe, fels_f, fels)
    farbe = farbe * (0.9 + 0.2 * f4)[..., None] * (0.92 + 0.16 * fein)[..., None]
    if rand.any():
        schleier = Image.fromarray((rand * 255).astype(np.uint8), "L").filter(
            ImageFilter.GaussianBlur(max(3.0, 150.0 / m_je_texel)))
        am_rand = np.clip(np.asarray(schleier, np.float64) / 255.0 * 2.0, 0, 1)
        farbe = _mischen(farbe, gras_f * (0.94 + 0.12 * f4)[..., None], am_rand)
    return np.clip(farbe, 0, 255).astype(np.uint8)


def aussen_netze(a) -> dict:
    """{Materialname: TerrainNetz} des Außenterrains (Spielkoordinaten)."""
    r = next(x for x in a if x.resource_type == "TerrainRes" and "outer_terrain" in x.identifier)
    t = grafik.Terrain.aus_bytes(r.data())
    return {t.materialien[n.material].rsplit("/", 1)[-1]: n for n in grafik_terrain.terrain_lesen(a, r.identifier)}


def aussen_bilder(netze, farben=None, groesse=AUSSEN_N) -> dict:
    """{Material: (RGB, Loch, Höhe, Netzquadrat in m)} der Außenterrain-Karten (Bau und 3D-Ansicht des Mapeditors)."""
    voll = netze["por_terrain_c.material"].positionen
    vx0, vz0 = float(voll[:, 0].min()), float(voll[:, 2].min())
    vk = float(voll[:, 0].max()) - vx0
    erg = {}
    for material in AUSSEN_NETZE:
        n = netze[material]
        x0, z0 = float(n.positionen[:, 0].min()), float(n.positionen[:, 2].min())
        k = float(n.positionen[:, 0].max()) - x0
        h = hoehenraster(n.positionen, n.dreiecke, x0, z0, k, 1024)
        fein = np.asarray(Image.fromarray(np.nan_to_num(h, nan=float(np.nanmean(h))).astype(np.float32), "F")
                          .resize((groesse, groesse), Image.BICUBIC), np.float64).copy()
        loch = np.asarray(Image.fromarray(np.isnan(h).astype(np.uint8) * 255, "L")
                          .resize((groesse, groesse), Image.NEAREST)) > 0
        fein[loch] = np.nan
        rgb = aussen_farben(fein, k / groesse, ((x0 - vx0) / vk, (z0 - vz0) / vk, k / vk), farben)
        erg[material] = (rgb, loch, fein, k)
    return erg


def aussenkarten(a, arbeit, tag, farben=None):
    """Ersetzt beide Karten des Außenterrains, tauscht die Normalenkarte von ``por_terrain_c`` gegen die neutrale."""
    erg = {}
    for material, (rgb, loch, fein, k) in aussen_bilder(aussen_netze(a), farben).items():
        karte, alpha = AUSSEN_NETZE[material]
        bild = np.dstack([rgb, np.full((AUSSEN_N, AUSSEN_N), alpha, np.uint8)])
        e = karte_schreiben(a, karte, bild, arbeit, tag, kennung=material_textur_kennung(a, material))
        e.update(netz_quadrat_m=round(k, 1), mittel_rgb=[round(float(v), 1) for v in rgb[~loch].mean(0)],
                 hoehe_m=[round(float(np.nanmin(fein)), 1), round(float(np.nanmax(fein)), 1)])
        erg[karte] = e
    m_res = next(x for x in a if x.resource_type == "GfxMaterialRes" and x.identifier.endswith("/por_terrain_c.material"))
    d = m_res.data()
    alt = grafik.Material.aus_bytes(d).texturen()["me_normalMap"]
    if a.find(NEUTRALE_NORMALE) is None:
        raise KeyError(NEUTRALE_NORMALE)
    m_res.set_fragment_data(0, grafik.material_aendern(d, texturen={alt: NEUTRALE_NORMALE}))
    erg["normale"] = {"alt": alt, "neu": NEUTRALE_NORMALE}
    return erg


def wueste_konstanten(q):
    """{Textur-Basisname: {Konstante: Wert}} der Wüstenlagen aus Bahrains Sandmaterial im Archiv ``q``."""
    r = next(x for x in q if x.resource_type == "GfxMaterialRes" and x.identifier.endswith("/" + WUESTE_MATERIAL))
    m = grafik.Material.aus_bytes(r.data())
    t, k, erg = m.texturen(), m.konstanten(), {}
    for i in range(1, 5):
        basis = t.get("me_layer%d_albedoMap" % i, "").rsplit("/", 1)[-1].replace("_dh.tif", "")
        erg[basis] = {n: k["me_layer%d_%s" % (i, n)] for n in WUESTE_KONSTANTEN if "me_layer%d_%s" % (i, n) in k}
    fehlt = sorted(set(BIOM_WUESTE.values()) - set(erg))
    if fehlt:
        raise RuntimeError("Desert biome: layers missing in Bahrain's sand material: %s" % fehlt)
    return erg


def biom_wueste(a, code, spielordner=None):
    """Schichttexturen der Grasmaterialien gegen Bahrains Wüste (Spieltest W5), dazu Tönung, Makrogewicht und Maßstab der
    Lagen aus Bahrains Sandmaterial. Kieslagen bleiben Kies. Rückgabe: (Bericht, Mip-Dateien)."""
    spiel = umgebung.spielordner_finden(spielordner)
    if spiel is None:
        raise umgebung.UmgebungFehler("The desert landscape needs the F1 25 game folder (read only)")
    quelle = os.path.join(spiel, "2025_asset_groups", "environment_package", "tracks", "bahrain", "wep", "bahrain_common.erp")
    start, tausch, geaendert = [], {}, []
    for i, basis in BIOM_WUESTE.items():
        for endung in ("dh", "n", "s"):
            start.append(BIOMES + "%s_%s.tif" % (basis, endung))
    with erp.open_erp(quelle) as q:
        idx = grafik.RessourcenIndex()
        idx.hinzufuegen(q)
        neu, mips, fehlt = umgebung.ressourcen_kopieren(a, idx, start, code, spiel, praefix="wt_")
        werte = wueste_konstanten(q)
    for r, m in grasmaterialien(a):
        t = m.texturen()
        paare, konstanten = {}, {}
        kies = kieslagen(m)
        vorhanden = m.konstanten()
        for i, basis in BIOM_WUESTE.items():
            if i in kies:
                continue
            konstanten.update({"me_layer%d_%s" % (i, n): w for n, w in werte[basis].items()
                               if "me_layer%d_%s" % (i, n) in vorhanden})
            for art, endung in (("albedoMap", "dh"), ("normalMap", "n"), ("surfaceMap", "s")):
                alt = t.get("me_layer%d_%s" % (i, art))
                if alt:
                    paare[alt] = BIOMES + "%s_%s.tif" % (basis, endung)
        r.set_fragment_data(0, grafik.material_aendern(r.data(), texturen=paare, konstanten=konstanten))
        tausch.update(paare)
        geaendert.append(r.identifier.rsplit("/", 1)[-1])
    fehlend = [k for k in set(tausch.values()) if a.find(k) is None]
    if fehlend:
        raise RuntimeError("Desert biome: textures are missing after copying: %s" % fehlend)
    return {"grasmaterialien": len(geaendert), "ressourcen_neu": len(neu), "mipmaps": len(mips), "offen": fehlt}, list(mips)


def farbton_wirksam(biom, farbton):
    """„saftig“ gilt dem Gras: Auf der Wüste färbte es den Sand grün (Thema Desert im Editor, Spieltest 22.12.2026)."""
    return "standard" if biom == "wueste" and farbton == "saftig" else farbton


def farbton_setzen(a, farbton):
    """Multipliziert ``me_layerN_tint`` aller Grasmaterialien mit dem Faktor des Farbtons; Kieslagen bleiben neutral."""
    f = np.array(FARBTOENE[farbton])
    n = 0
    for r, m in grasmaterialien(a):
        k = {}
        kies = {"me_layer%d_tint" % i for i in kieslagen(m)}
        for name, wert in m.konstanten().items():
            if name.startswith("me_layer") and name.endswith("_tint") and name not in kies:
                k[name] = tuple(float(v) for v in np.array(wert) * f)
        r.set_fragment_data(0, grafik.material_aendern(r.data(), konstanten=k))
        n += 1
    return {"grasmaterialien": n, "faktor": [float(v) for v in f]}


def weltkarten_einsetzen(a, code, npz, ideallinie, biom="standard", farbton="standard", spielordner=None, arbeit=None,
                         welt_uv_bereich=None):
    """Alle Weltkarten in das Archiv ``a``: Boden, TrackInfo, Außenterrain, optional Biom und Farbton.

    Muss nach Geometrie und Bergen laufen; die Strecke braucht echte Welt-UV. Rückgabe: (Bericht, Mip-Dateien fürs Paket)."""
    if biom not in BIOME:
        raise ValueError("Biome %r unknown" % biom)
    if farbton not in FARBTOENE:
        raise ValueError("Colour tone %r unknown" % farbton)
    from . import traegerprofil
    profil = traegerprofil.erkennen(a)
    farbton = farbton_wirksam(biom, farbton)
    bericht = {"biom": biom, "farbton": farbton, "traeger": profil.name}
    try:
        bericht["innen"] = innenkarten(a, arbeit, npz, flecken_bis_m=40.0, bewuchs=biom != "wueste", profil=profil,
                                       bereich=welt_uv_bereich, wueste=biom == "wueste")
        z, w, breite = ideallinie_stationen(a, ideallinie, profil.klassen["asphalt"][0])
        bericht["trackinfo"] = trackinfo_schreiben(a, profil, trackinfo_bild(z, w, breite), arbeit)
    except KeyError as e:
        if profil.name == traegerprofil.PORTIMAO.name:
            raise
        # Spielstrecke ohne Boden-/TrackInfo-Karten nach Portimão-Art (Monaco …): Karten des Trägers bleiben
        bericht["warnung"] = "World maps of the game track not found, the carrier's maps are kept (%s)" % e
    faktor = np.array(FARBTOENE[farbton])
    farben = tuple(np.clip(c * faktor, 0, 255) for c in AUSSEN_FARBEN[biom])
    if profil.name == traegerprofil.PORTIMAO.name:
        bericht["aussen"] = aussenkarten(a, arbeit, "bau", farben)
    else:   # Spielstrecke: ihr Umland (Felder, Straßen, Orte) bleibt; Portimãos Luftbild musste weg (alte Straßen)
        bericht["aussen"] = "Umland des Trägers unverändert"
    mips = []
    if biom == "wueste":
        bericht["biom_daten"], mips = biom_wueste(a, code, spielordner)
    if farbton != "standard":
        bericht["farbton_daten"] = farbton_setzen(a, farbton)
    return bericht, mips
