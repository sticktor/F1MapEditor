"""Randsteinfarbe (Issue #8, I8-13, 28.11.2026): die roten Streifen des Randsteins in einer anderen Farbe.

Der Randstein des Trägers (``por_rumble_triangle_b_02``) ist rot-weiß (37 % rote Texel der Albedo-Textur); Anfangs- und
Endstück (``_b_01``/``_b_03``) sind weiß, der Wulstrandstein ist gelb und bleibt. Der Bau liest die Albedo-Textur aus dem
Trägerpaket (nur lesend), färbt rote Texel in die gewählte Farbe um (Helligkeit und Struktur bleiben, Weiß bleibt weiß)
und ersetzt die Textur im Paket vollständig intern (``grafik_textur_schreiben.textur_ersetzen``). Ohne Farbe (``None``
oder ``rot``) ändert sich nichts.

Definition: ``randstein.farbe`` = Name aus ``FARBEN`` oder ``#rrggbb``.

Spielstrecke als Träger (1.12.2026, ``traegerprofil``): Material ist das Randsteinmaterial des Profils, die Textur kommt
aus dem Spielordner (nur lesend). Silverstones Randstein ``sil_rumble_triangle_h_01`` ist schwarz-weiß: dort bekommen
die **schwarzen Blöcke** die Farbe (``einfaerben_dunkel``, Modus ``dunkel`` des Profils), nur im v-Bereich, den der Bau für
Randsteine nutzt; Weiß bleibt weiß.
"""
from __future__ import annotations

import colorsys
import re
import tempfile
from typing import Optional, Tuple

import numpy as np

#: Farbnamen → RGB (Werte der Streifenmitte; die Helligkeit folgt der Textur)
FARBEN = {
    "rot": None,                      # Träger unverändert
    "blau": (30, 75, 190),
    "gruen": (35, 140, 60),
    "gelb": (235, 195, 30),
    "orange": (240, 120, 25),
    "schwarz": (40, 40, 42),
}
#: Randsteinmaterial mit den farbigen Streifen
MATERIAL = "por_rumble_triangle_b_02.material"


class RandsteinFarbeFehler(ValueError):
    pass


def farbe_rgb(farbe) -> Optional[Tuple[int, int, int]]:
    """Farbname oder ``#rrggbb`` → RGB; None = unverändert (rot)."""
    if farbe in (None, "", "rot"):
        return None
    if isinstance(farbe, str) and farbe in FARBEN:
        return FARBEN[farbe]
    if isinstance(farbe, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", farbe):
        return tuple(int(farbe[i:i + 2], 16) for i in (1, 3, 5))
    raise RandsteinFarbeFehler("Unknown kerb colour %r (names: %s or #rrggbb)" % (farbe, ", ".join(sorted(FARBEN))))


def _umfaerben(a: np.ndarray, gewicht: np.ndarray, ziel, grund: float = 0.0) -> np.ndarray:
    """Texel mit ``gewicht`` (0…1) in ``ziel`` umfärben; Helligkeit relativ zur gewichteten mittleren Helligkeit.
    ``grund``: Anteil der Zielhelligkeit, der unabhängig vom Texel bleibt (dunkle Vorlagen: sonst bliebe Schwarz schwarz)."""
    f = a[..., :3].astype(np.float64) / 255.0
    mx = f.max(2)
    v_ref = float(np.average(mx, weights=gewicht))
    zh, zs, zv = colorsys.rgb_to_hsv(*(np.asarray(ziel, float) / 255.0))
    v = np.clip((grund + (1.0 - grund) * mx / max(v_ref, 1e-6)) * zv, 0, 1)
    neu = np.stack(np.vectorize(colorsys.hsv_to_rgb)(np.full_like(v, zh), np.full_like(v, zs), v), axis=-1)
    f = f * (1 - gewicht[..., None]) + neu * gewicht[..., None]
    out = a.copy()
    out[..., :3] = np.clip(f * 255.0 + 0.5, 0, 255).astype(np.uint8)
    return out


def einfaerben_dunkel(rgba: np.ndarray, ziel, v_bereich: Optional[Tuple[float, float]] = None) -> Tuple[np.ndarray, float]:
    """Dunkle, ungesättigte Texel (Helligkeit < 0,35, Sättigung < 0,4: schwarze Blöcke) in ``ziel`` umfärben, auf Wunsch
    nur in den Bildzeilen des v-Bereichs (v = Zeile/Höhe, wie der Bau die Randstein-UV setzt). Rückgabe (Bild, Anteil)."""
    a = np.asarray(rgba, np.uint8).copy()
    f = a[..., :3].astype(np.float64) / 255.0
    mx, mn = f.max(2), f.min(2)
    sat = np.where(mx > 1e-6, (mx - mn) / np.maximum(mx, 1e-6), 0.0)
    gewicht = np.clip((0.35 - mx) / 0.1, 0, 1) * np.clip((0.4 - sat) / 0.15, 0, 1)
    if v_bereich is not None:
        h = a.shape[0]
        zeile = (np.arange(h) + 0.5) / h
        gewicht = gewicht * ((zeile >= v_bereich[0] - 0.01) & (zeile <= v_bereich[1] + 0.01))[:, None]
    if not gewicht.any():
        return a, 0.0
    return _umfaerben(a, gewicht, ziel, grund=0.5), float((gewicht > 0.5).mean())


def einfaerben(rgba: np.ndarray, ziel, toleranz: float = 25.0) -> Tuple[np.ndarray, float]:
    """Rote Texel (Farbton ±``toleranz``, Sättigung > 0,25) in ``ziel`` umfärben; Rückgabe (Bild, Anteil umgefärbter Texel)."""
    a = np.asarray(rgba, np.uint8).copy()
    f = a[..., :3].astype(np.float64) / 255.0
    mx, mn = f.max(2), f.min(2)
    sat = np.where(mx > 1e-6, (mx - mn) / np.maximum(mx, 1e-6), 0.0)
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    hue = (np.degrees(np.arctan2(np.sqrt(3) * (g - b), 2 * r - g - b)) + 360.0) % 360.0
    abstand = np.minimum(hue, 360.0 - hue)                       # Abstand zu Rot (0°)
    gewicht = np.clip((sat - 0.25) / 0.2, 0, 1) * np.clip((toleranz - abstand) / 10.0, 0, 1)
    if not gewicht.any():
        return a, 0.0
    v_ref = float(np.average(mx, weights=gewicht))
    zh, zs, zv = colorsys.rgb_to_hsv(*(np.asarray(ziel, float) / 255.0))
    # Ziel mit der Helligkeit des Texels: gleicher Farbton/Sättigung, Wert relativ zur mittleren Streifenhelligkeit
    v = np.clip(mx / max(v_ref, 1e-6) * zv, 0, 1)
    neu = np.stack(np.vectorize(colorsys.hsv_to_rgb)(np.full_like(v, zh), np.full_like(v, zs), v), axis=-1)
    f = f * (1 - gewicht[..., None]) + neu * gewicht[..., None]
    a[..., :3] = np.clip(f * 255.0 + 0.5, 0, 255).astype(np.uint8)
    return a, float((gewicht > 0.5).mean())


#: Kleinster umgefärbter Anteil der Textur, ab dem es Streifen sind; darunter trifft es nur Fugen und Schmutz (gemessen über alle
#: Spielstrecken: Streifen 14–59 %, Schmutz höchstens 5 %)
MIN_ANTEIL = 0.10
#: Farbton-Toleranz für Rot bei Spielstrecken: Las Vegas und Miami haben orange Blöcke (17°)
TOLERANZ_SPIEL = 32.0


def _spielstrecke_einfaerben(rgba: np.ndarray, ziel, v_bereich) -> Tuple[np.ndarray, float, str]:
    """Randstein einer Spielstrecke: schwarze Blöcke (Silverstone), sonst rote; ohne Streifen Anteil 0 (23.12.2026: Bahrain,
    Suzuka, Madrid, Spa … sind rot, „dunkel“ färbte dort nur Fugen)."""
    neu, anteil = einfaerben_dunkel(rgba, ziel, v_bereich)
    if anteil >= MIN_ANTEIL:
        return neu, anteil, "dunkel"
    neu, anteil = einfaerben(rgba, ziel, TOLERANZ_SPIEL)
    return (neu, anteil, "rot") if anteil >= MIN_ANTEIL else (rgba, 0.0, "ohne")


def einsetzen(archiv, traeger_zip: str, farbe, *, max_px: int = 2048, profil=None) -> dict:
    """Albedo-Textur des Randsteins im Archiv durch die umgefärbte ersetzen. ``traeger_zip``: Trägerpaket (nur lesend,
    für die externen Mip-Stufen; bei Spielträgern liest ``ansicht_assets.Traeger`` sie aus dem Spielordner).
    ``profil``: Trägerprofil (Material, Farbmodus, v-Bereich), Standard Portimão. Rückgabe Bericht."""
    ziel = farbe_rgb(farbe)
    if ziel is None:
        return {"farbe": "rot", "geaendert": False}
    from ego import grafik, grafik_textur_schreiben as gts
    from . import ansicht_assets
    material = profil.klassen["randstein"][0] if profil is not None else MATERIAL
    modus = getattr(profil, "randstein_farbmodus", "rot") if profil is not None else "rot"
    mat = next((r for r in archiv.resources if r.identifier.endswith("/terrain/materials/" + material)), None)
    if mat is None:
        raise RandsteinFarbeFehler("%s missing in the base package" % material)
    texturen = grafik.Material.aus_bytes(mat.data()).texturen()
    kennung = texturen.get("me_albedoMap") or texturen.get("me_baseAlbedoMap")          # lt_ribbon nennt sie anders
    if not kennung:
        raise RandsteinFarbeFehler("%s has no albedo map" % material)
    if profil is not None and material == profil.klassen["asphalt"][0]:       # Montreal: Randsteine tragen das Asphaltmaterial
        raise RandsteinFarbeFehler("the kerbs of this base package use the texture of the track surface")
    t = ansicht_assets.Traeger(traeger_zip, tempfile.mkdtemp(prefix="randstein_"))
    try:
        bild = t.bild(kennung, max_px)
    finally:
        t.schliessen()
    if bild is None:
        raise RandsteinFarbeFehler("Kerb texture not readable: %s" % kennung)
    if modus == "dunkel":
        v_bereich = tuple((getattr(profil, "uv", None) or {}).get("RANDSTEIN_V") or (0.0, 1.0))
        rgba, anteil, modus = _spielstrecke_einfaerben(np.asarray(bild.convert("RGBA")), ziel, v_bereich)
    else:
        rgba, anteil = einfaerben(np.asarray(bild.convert("RGBA")), ziel)
    if anteil <= 0:
        raise RandsteinFarbeFehler("the kerb texture %s has no red or black blocks" % kennung.split("?")[0].rsplit("/", 1)[-1])
    gts.textur_ersetzen(archiv, kennung, rgba, mips="voll")
    return {"farbe": farbe, "rgb": list(ziel), "geaendert": True, "textur": kennung, "anteil": round(anteil, 3),
            "groesse": list(bild.size), "modus": modus, "material": material}
