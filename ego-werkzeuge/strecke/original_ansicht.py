"""Draufsicht einer Spielstrecke als Bild: Kartenhintergrund des Mapeditors, solange der Bau das Original behält
(docs/original_1zu1.md). Man sieht beim Verschieben einer Kurve, was im Spiel dort steht.

Boden aus dem sichtbaren Hauptgelände (Asphalt, übrige feste Flächen, Kies, Gras, Wasser), darüber Grundrisse der Objekte. Alles nur
lesend aus der ERP der Spielstrecke; das Bild entsteht auf dem Rechner des Nutzers und bleibt dort.
"""
from __future__ import annotations

import json
import os
from typing import Dict, List, Optional

import numpy as np

from ego import erp, grafik, grafik_terrain as gt, pkg

#: Farben (RGB) der Flächen und Objekte, gedämpft für die dunkle Karte
FARBEN = {"gras": (36, 54, 43), "fest": (54, 60, 68), "strecke": (78, 85, 94), "kies": (98, 86, 64), "wasser": (28, 52, 78)}
OBJEKTE = {"haus": ((82, 94, 120), (132, 144, 170)), "baum": ((33, 88, 54), None), "barriere": ((168, 174, 184), None),
           "sonst": ((104, 100, 112), None)}
#: Ebenen mit Gegenständen → Art
EBENEN = (("barriers", "barriere"), ("buildings", "haus"), ("speedtrees", "baum"), ("trees", "baum"), ("foliage", "baum"),
          ("dressing", None), ("objects_", None), ("floodlights", "sonst"), ("offtrack_vehicles", "sonst"))
#: Größer als das ist ein Modell kein einzelner Gegenstand (Umland, zusammengefasste Netze)
GROESSTER_M = 320.0
#: Ab dieser Größe zählt der echte Umriss statt des Hüllrechtecks (gebogene Tribünen lägen sonst über der Fahrbahn)
UMRISS_AB_M = 18.0


#: Fassung des Bildes; eine neue Zahl macht alte Zwischenspeicher ungültig
FASSUNG = 1


def erp_finden(code: str, spielordner: Optional[str] = None) -> Optional[str]:
    """ERP der Spielstrecke mit Gelände und Objekten, None ohne Spiel."""
    from . import umgebung
    spiel = umgebung.spielordner_finden(spielordner)
    if not spiel or not code.replace("_", "").isalnum():
        return None
    p = os.path.join(spiel, umgebung.TRACKS_REL, code, "wep", "%s_common.erp" % code)
    return p if os.path.isfile(p) else None


def bereitstellen(code: str, ordner: str, spielordner: Optional[str] = None) -> dict:
    """Draufsicht aus dem Zwischenspeicher ``ordner`` oder neu gerechnet (5–15 s): Angaben aus ``draufsicht`` und ``bild`` (Pfad).
    Neu, wenn sich die Spieldatei oder ``FASSUNG`` geändert hat."""
    erp_pfad = erp_finden(code, spielordner)
    if erp_pfad is None:
        raise ValueError("Game track %s not found in the game folder" % code)
    st = os.stat(erp_pfad)
    stand = [FASSUNG, st.st_size, int(st.st_mtime)]
    bild, angaben = os.path.join(ordner, code + ".png"), os.path.join(ordner, code + ".json")
    try:
        with open(angaben, encoding="utf-8") as f:
            alt = json.load(f)
        if alt.get("stand") == stand and os.path.isfile(bild):
            return dict(alt, bild=bild)
    except (OSError, ValueError):
        pass
    os.makedirs(ordner, exist_ok=True)
    neu = dict(draufsicht(erp_pfad, bild + ".teil"), stand=stand)
    os.replace(bild + ".teil", bild)
    with open(angaben + ".teil", "w", encoding="utf-8") as f:
        json.dump(neu, f)
    os.replace(angaben + ".teil", angaben)
    return dict(neu, bild=bild)


def _flaechen(archiv, kennung: str, asphalt: str, randstein: bool = False) -> Dict[str, list]:
    """Dreiecke des Geländes je Flächenart: ``{art: [(Positionen, Dreiecke)]}``; ``randstein``: Randsteine als eigene Art."""
    from .original_gelaende import material_arten
    t = grafik.Terrain.aus_bytes(archiv.find(kennung).data())
    arten, aus = material_arten(archiv, t), {}
    for n in gt.terrain_lesen(archiv, kennung):
        name, art = t.materialien[n.material].rsplit("/", 1)[-1].lower(), arten[n.material]
        if art == "aufkleber" or not len(n.dreiecke):
            continue
        stamm = asphalt.rsplit("_", 1)[0] if asphalt.rsplit("_", 1)[-1].startswith("main") else asphalt.replace(".material", "")
        k = ("randstein" if randstein and ("kerb" in name or "rumble" in name) else "wasser" if "water" in name else "gras" if art == "gras" else "kies" if "gravel" in name else
             "strecke" if name.startswith(stamm) or "_track_a" in name or "ontrack" in name else "fest")
        aus.setdefault(k, []).append((np.asarray(n.positionen, float), n.dreiecke))
    return aus


def _art(modell: str, ebene: str):
    """Art eines Gegenstands aus Ebene und Modellname; None = nicht zeichnen."""
    fest = next((a for anfang, a in EBENEN if ebene.startswith(anfang)), 0)
    if fest == 0:
        return None
    if fest is not None:
        return fest
    name = modell.rsplit("/", 1)[-1].lower()
    if any(w in name for w in ("sponsor", "decal", "flag", "banner", "light", "sign", "text")):
        return None
    if any(w in name for w in ("grandstand", "stand", "building", "house", "tent", "marquee", "garage", "tower", "hotel", "roof", "bridge", "gantry")):
        return "haus"
    if any(w in name for w in ("barrier", "armco", "fence", "wall", "tecpro", "tyre")):
        return "barriere"
    return "sonst"


def _netz(idx, modell) -> np.ndarray:
    """Dreiecke (n, 3, 3) des gröbsten Detailgrads in Modellkoordinaten, leer ohne lesbares Netz."""
    aus = []
    for kennung in modell.mesh_kennungen[-1:]:
        try:
            mesh = grafik.GfxMesh.aus_bytes(idx[kennung].data())
            ib = grafik.GfxPuffer.aus_ressource(idx[mesh.ib_kennungen[0]]).indizes()
            for nr, tn in enumerate(mesh.teilnetze):
                lage = [(vb, el) for vb, el in mesh.layout(nr) if el.name == "POSITION0"]
                n = tn.index_anzahl - tn.index_anzahl % 3
                if not lage or n < 3:
                    continue
                ind = ib[tn.start_index:tn.start_index + n].astype(np.int64) + tn.basis_vertex
                benutzt, lokal = np.unique(ind, return_inverse=True)
                p = grafik.element_lesen(grafik.GfxPuffer.aus_ressource(idx[mesh.vb_kennungen[lage[0][0]]]), lage[0][1], benutzt)[:, :3]
                aus.append(np.asarray(p, float)[lokal.reshape(-1, 3)])
        except (KeyError, ValueError, IndexError):
            continue
    return np.concatenate(aus) if aus else np.zeros((0, 3, 3))


def grundrisse(archiv, code: str) -> List[tuple]:
    """``[(Art, Vierecke oder Dreiecke (n, k, 2), Höhe)]`` aller Gegenstände mit eigener Lage."""
    from .original_welt import _grundriss
    from .spiel_welt import layer_ressourcen
    idx, modelle, netze, aus = grafik._als_index(archiv), {}, {}, []
    for kurz, r in layer_ressourcen(archiv, code).items():
        if not kurz.startswith(tuple(a for a, _b in EBENEN)):
            continue
        for i in pkg.lesen(r.fragments[0].read()).instanzen():
            if not i.modell or i.matrix is None:
                continue
            k = grafik.modell_kennung(grafik.basis_kennung(i.modell))
            art = _art(k.split("?")[0], kurz)
            if art is None:
                continue
            if k not in modelle:
                try:
                    modelle[k] = grafik.GfxModell.aus_bytes(idx[k].data())
                except (KeyError, ValueError):
                    modelle[k] = None
            m = modelle[k]
            if m is None:
                continue
            ecken = _grundriss(m, i.matrix)
            gross = float(np.ptp(ecken, axis=0).max())
            if not 0.3 < gross < GROESSTER_M or not np.isfinite(ecken).all():
                continue
            formen = ecken[None]
            if gross > UMRISS_AB_M and art != "baum":
                if k not in netze:
                    netze[k] = _netz(idx, m)
                T = netze[k]
                if len(T):
                    M = np.asarray(i.matrix, float).reshape(4, 4)
                    formen = (T.reshape(-1, 3) @ M[:3, :3] + M[3, :3])[:, (0, 2)].reshape(-1, 3, 2)
            aus.append((art, formen, float(i.matrix[13]) + float(m.aabb_max[1])))
    return aus


def draufsicht(erp_pfad: str, ziel_png: str, m_je_pixel: float = 1.0) -> dict:
    """Bild schreiben; Rückgabe ``{"x0", "z0", "breite_m", "hoehe_m", "objekte"}`` in Spielkoordinaten (x rechts, z unten)."""
    from PIL import Image, ImageDraw
    from . import traegerprofil
    from .spiel_weltkarten import hoehenraster
    with erp.open_erp(erp_pfad) as a:
        profil = traegerprofil.erkennen(a)
        flaechen = _flaechen(a, profil.terrain, profil.klassen["asphalt"][0])
        objekte = grundrisse(a, profil.code)
    alle = np.concatenate([P[np.unique(t)] for liste in flaechen.values() for P, t in liste])
    lo, hi = alle[:, (0, 2)].min(0), alle[:, (0, 2)].max(0)
    kante = float((hi - lo).max())
    n = max(64, int(np.ceil(kante / m_je_pixel)))
    bild = np.zeros((n, n, 3), np.uint8)
    oben = np.full((n, n), -np.inf)
    for art in ("gras", "wasser", "kies", "fest", "strecke"):
        for P, t in flaechen.get(art, ()):
            h = np.nan_to_num(np.asarray(hoehenraster(P, np.asarray(t, np.int64), float(lo[0]), float(lo[1]), kante, n), float), nan=-np.inf)
            m = np.isfinite(h) & (h > -1e6) & (h >= oben - 0.05)
            bild[m] = FARBEN[art]
            oben[m] = h[m]
    deck = np.where(np.isfinite(oben), 255, 0).astype(np.uint8)              # ohne Gelände durchsichtig
    im = Image.fromarray(np.dstack([bild, deck]))
    z = ImageDraw.Draw(im)
    f = n / kante
    rang = {"baum": 0, "sonst": 1, "haus": 2, "barriere": 3}
    for art, formen, _h in sorted(objekte, key=lambda o: (rang[o[0]], o[2])):
        q = (formen - lo) * f
        fuellung, rand = OBJEKTE[art]
        if art == "baum":
            mitte, r = q.reshape(-1, 2).mean(0), max(1.0, 0.35 * float(np.ptp(q.reshape(-1, 2), axis=0).max()))
            z.ellipse([mitte[0] - r, mitte[1] - r, mitte[0] + r, mitte[1] + r], fill=fuellung + (255,))
        elif np.ptp(q.reshape(-1, 2), axis=0).max() < 1.5:
            z.point([tuple(q.reshape(-1, 2).mean(0))], fill=fuellung + (255,))
        elif q.shape[1] == 4:
            z.polygon([tuple(p) for p in q[0]], fill=fuellung + (255,), outline=(rand or fuellung) + (255,))
        else:                                                # echter Umriss: Dreiecke ohne Rand, sehr kleine entfallen
            e = q[:, 1:] - q[:, :1]
            for d in q[np.abs(e[:, 0, 0] * e[:, 1, 1] - e[:, 0, 1] * e[:, 1, 0]) > 0.15]:
                z.polygon(d.ravel().tolist(), fill=fuellung + (255,))
    im.save(ziel_png, format="PNG")
    return {"x0": float(lo[0]), "z0": float(lo[1]), "breite_m": kante, "hoehe_m": kante, "objekte": len(objekte)}


# ---------------------------------------------------------------------------------------------- 3D-Ansicht
#: Fassung des Netzes für die 3D-Ansicht (bei Änderungen erhöhen)
FASSUNG_3D = 3
#: Ab so vielen Dreiecken wird ein Gegenstand zu seinem Hüllquader; bis ``KLEIN_BIS_M`` schon früher (Barrierenstücke, Autos,
#: Kästen: davon stehen Tausende da, Suzuka hätte sonst 3,7 Millionen Dreiecke)
DREIECKE_MAX, DREIECKE_KLEIN, KLEIN_BIS_M = 6000, 40, 15.0
#: Höchstens so viele Dreiecke für alle Gegenstände: darüber werden die teuersten Modelle zu Quadern (Silverstone)
GEGENSTAENDE_MAX = 700_000
#: Rasterweite der Bodenhöhe im Netz der 3D-Ansicht
HOEHE_RASTER_M = 6.0
#: So viele zugeschnittene Netze je Strecke bleiben im Zwischenspeicher
SCHNITTE_MAX = 3
#: Kleinere Gegenstände entfallen in der 3D-Ansicht
KLEINSTER_3D_M = 0.6


def _baum(hoehe: float, radius: float) -> np.ndarray:
    """Baum als sechsseitiger Kegel über einem dünnen Stamm (Dreiecke (n, 3, 3)); die ersten sechs sind der Stamm."""
    w = np.linspace(0.0, 2 * np.pi, 7)
    ring = lambda r, y: np.c_[r * np.cos(w), np.full(7, y), r * np.sin(w)]                     # noqa: E731
    stamm, krone = ring(max(0.12, 0.06 * radius), 0.0), ring(radius, 0.22 * hoehe)
    fuss, spitze = np.array([0.0, 0.3 * hoehe, 0.0]), np.array([0.0, hoehe, 0.0])
    aus = [np.stack([stamm[:-1], stamm[1:], np.tile(fuss, (6, 1))], axis=1)]
    aus.append(np.stack([krone[:-1], krone[1:], np.tile(spitze, (6, 1))], axis=1))
    return np.concatenate(aus)


def _quader(a, b) -> np.ndarray:
    """Hüllquader (ohne Boden) als Dreiecke (10, 3, 3)."""
    e = np.array([[x, y, z] for y in (a[1], b[1]) for x, z in ((a[0], a[2]), (b[0], a[2]), (b[0], b[2]), (a[0], b[2]))], float)
    v = [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (4, 5, 6, 7)]
    return np.array([e[list(t)] for q in v for t in ((q[0], q[1], q[2]), (q[0], q[2], q[3]))])


def gegenstaende_3d(archiv, code: str) -> Dict[str, np.ndarray]:
    """``{Farbe: Dreiecke (n, 3, 3)}`` aller Gegenstände mit eigener Lage in Spielkoordinaten: gröbster Detailgrad, Bäume als
    Kegel, sehr große Netze als Hüllquader."""
    from .spiel_welt import layer_ressourcen
    idx, modelle, lagen = grafik._als_index(archiv), {}, {}
    for kurz, r in layer_ressourcen(archiv, code).items():
        if not kurz.startswith(tuple(a for a, _b in EBENEN)):
            continue
        for i in pkg.lesen(r.fragments[0].read()).instanzen():
            if not i.modell or i.matrix is None:
                continue
            k = grafik.modell_kennung(grafik.basis_kennung(i.modell))
            art = _art(k.split("?")[0], kurz)
            if art is None:
                continue
            if k not in modelle:
                modelle[k] = _koerper(idx, k, art)
            M = np.asarray(i.matrix, float).reshape(4, 4)
            if len(modelle[k][0]) and np.isfinite(M).all():
                lagen.setdefault((k, art), []).append(M)
    # zu viel: die teuersten Modelle werden Quader
    kosten = sorted(((len(modelle[k][0]) * len(m), k) for (k, art), m in lagen.items() if art != "baum"), reverse=True)
    summe = sum(len(modelle[k][0]) * len(m) for (k, _a), m in lagen.items())
    for n, k in kosten:
        if summe <= GEGENSTAENDE_MAX:
            break
        T, a, b = modelle[k]
        if len(T) > 10:
            modelle[k] = (_quader(a, b), a, b)
            summe -= n * (len(T) - 10) // len(T)
    aus = {}
    for (k, art), matrizen in lagen.items():
        T = modelle[k][0]
        M = np.stack(matrizen)
        W = (np.einsum("ij,njk->nik", T.reshape(-1, 3), M[:, :3, :3]) + M[:, None, 3, :3]).astype(np.float32).reshape(-1, len(T), 3, 3)
        if art == "baum":
            aus.setdefault("stamm", []).append(W[:, :6].reshape(-1, 3, 3))
            aus.setdefault("baum", []).append(W[:, 6:].reshape(-1, 3, 3))
        else:
            aus.setdefault(art, []).append(W.reshape(-1, 3, 3))
    return {k: np.concatenate(v) for k, v in aus.items()}


def _koerper(idx, kennung: str, art: str) -> tuple:
    """(Dreiecke (n, 3, 3), kleinste, größte Ecke) eines Modells für die 3D-Ansicht; leer, wenn es nicht gezeichnet wird."""
    leer = (np.zeros((0, 3, 3)), None, None)
    try:
        m = grafik.GfxModell.aus_bytes(idx[kennung].data())
    except (KeyError, ValueError):
        return leer
    a, b = np.asarray(m.aabb_min, float), np.asarray(m.aabb_max, float)
    gross = float((b - a).max())
    if not np.isfinite(gross) or not KLEINSTER_3D_M < gross < GROESSTER_M:
        return leer
    if art == "baum":
        return _baum(max(b[1], 0.5), 0.35 * float(max(b[0] - a[0], b[2] - a[2]))), a, b
    T = _netz(idx, m)
    if not len(T) or len(T) > (DREIECKE_MAX if gross > KLEIN_BIS_M else DREIECKE_KLEIN):
        T = _quader(a, b)
    return T, a, b


def netz_3d(erp_pfad: str, ziel_npz: str) -> dict:
    """Gelände (``g_pos_<art>``/``g_tri_<art>``, gemeinsame Vertices) und Gegenstände (``o_<art>``, lose Dreiecke) der Spielstrecke in
    Spielkoordinaten, dazu die Bodenhöhe als Raster (``hoehe``, ``hoehe_ort`` = x0, z0, Weite)."""
    from . import traegerprofil
    with erp.open_erp(erp_pfad) as a:
        profil = traegerprofil.erkennen(a)
        flaechen = _flaechen(a, profil.terrain, profil.klassen["asphalt"][0], randstein=True)
        # Umland (Berge, Wasser) als eigene Arten: es zählt nicht zur Bodenhöhe und wird nie ausgeschnitten
        for r in [r.identifier for r in a if r.resource_type == "TerrainRes" and "context=render" in r.identifier
                  and r.identifier != profil.terrain and ("outer" in r.identifier or "mid" in r.identifier)]:
            for art, liste in _flaechen(a, r, profil.klassen["asphalt"][0]).items():
                flaechen.setdefault("umland_wasser" if art == "wasser" else "umland", []).extend(liste)
        dinge = gegenstaende_3d(a, profil.code)
    netz = {}
    for art, liste in flaechen.items():
        P, T, n = [], [], 0
        for p, t in liste:
            ids, lokal = np.unique(t, return_inverse=True)
            P.append(p[ids])
            T.append(lokal.reshape(-1, 3) + n)
            n += len(ids)
        netz["g_pos_" + art] = np.concatenate(P).astype(np.float32)
        netz["g_tri_" + art] = np.concatenate(T).astype(np.uint32)
    netz.update({"o_" + art: T for art, T in dinge.items()})
    netz["hoehe"], netz["hoehe_ort"] = _hoehenfeld(netz)
    _npz_schreiben(ziel_npz, netz)
    return {"dreiecke": int(sum(len(v) for k, v in netz.items() if k.startswith(("g_tri_", "o_")))),
            "gegenstaende": int(sum(len(v) for v in dinge.values()))}


def _npz_schreiben(pfad: str, netz: Dict[str, np.ndarray]) -> None:
    with open(pfad + ".teil", "wb") as f:
        np.savez(f, **netz)
    os.replace(pfad + ".teil", pfad)


def _arten(netz) -> List[str]:
    """Flächenarten des Streckengeländes (ohne Umland)."""
    return [k[6:] for k in netz if k.startswith("g_tri_") and not k.startswith("g_tri_umland")]


def _hoehenfeld(netz) -> tuple:
    """(Höhenraster (z, x), [x0, z0, Weite]) des Geländes; Lücken bekommen den nächsten Wert der Zeile, sonst die mittlere Höhe."""
    from .spiel_weltkarten import hoehenraster
    P = np.concatenate([netz["g_pos_" + a] for a in _arten(netz)]).astype(float)
    x0, z0 = float(P[:, 0].min()), float(P[:, 2].min())
    n = int(np.ceil(max(np.ptp(P[:, 0]), np.ptp(P[:, 2])) / HOEHE_RASTER_M)) + 1
    H = np.full((n, n), np.nan)
    for a in _arten(netz):
        h = np.asarray(hoehenraster(netz["g_pos_" + a].astype(float), netz["g_tri_" + a].astype(np.int64), x0 - HOEHE_RASTER_M / 2,
                                    z0 - HOEHE_RASTER_M / 2, n * HOEHE_RASTER_M, n), float)
        h = np.where(np.isfinite(h) & (h > -1e6), h, np.nan)
        H = np.fmax(H, h)
    mitte = float(np.nanmedian(H))
    for z in H:
        gut = np.flatnonzero(np.isfinite(z))
        z[:] = np.interp(np.arange(n), gut, z[gut]) if len(gut) else mitte
    return H.astype(np.float32), np.array([x0, z0, HOEHE_RASTER_M])


def abschnitte_3d(v, versatz) -> tuple:
    """``(neu, alt, saum)`` der geänderten Abschnitte in Spielkoordinaten. ``neu``: Vierecke, die die neue Strecke füllt (am breiten
    Auslauf bis zum Grünstreifen, dort bleibt der des Originals; sonst bis zur Barriere); ``alt``: ``[(Bodenart, Vierecke)]`` der alten
    Strecke; ``saum``: Kanten ``(n, 2, 3)`` von ``neu`` auf der Höhe der neuen Strecke."""
    from . import original
    from .definition import OBERFLAECHEN
    from .original_gelaende import ALT_WEIT_M, Linie, bereiche
    from .original_rand import OFFEN_AB_M
    dn, ml, qp = original._querschnitte(v.definition)
    _da, ml0, qp0 = original._querschnitte({**v.stand, "name": "x"})
    l, l0 = Linie(ml, qp, versatz), Linie(ml0, qp0, versatz)
    seiten = (("links", 1.0), ("rechts", -1.0))
    neu, saum, alt = [], [], []

    def flaeche(c, nl, a, b):
        pa, pb = (np.c_[c[:, 0] + d * nl[:, 0], c[:, 2] + d * nl[:, 1]] for d in (a, b))
        return np.stack([pa[:-1], pa[1:], pb[1:], pb[:-1]], axis=1)
    for b in bereiche(v, l.L, float(dn.param["geometrie"]["schritt_m"])):
        s = b.stationen
        c, nl, wl, wr, _bl, _br, st = l.an(s)
        prof, _m = qp.an(s, l.L)
        kante = {}
        for name, vz in seiten:
            e, halb = prof[name]["e"], wl if vz > 0 else -wr
            if b.seite not in (None, name):
                kante[name] = vz * halb
                continue
            offen = (e[:, 5] >= OFFEN_AB_M) & ~v.rand_geaendert(name, s) & (b.seite is None)
            kante[name] = vz * (halb + np.where(offen, e[:, 4], e[:, 5] + 0.6))
            p = l.punkt(s, kante[name], st)
            saum.append(np.stack([p[:-1], p[1:]], axis=1))
        if b.seite is not None:                              # nur ab dem Fahrbahnrand nach außen
            kante["rechts" if b.seite == "links" else "links"] = wl if b.seite == "links" else wr
        neu.append(flaeche(c, nl, kante["rechts"], kante["links"]))
    for x in v.verlauf:
        weg = np.mod(x["alt_bis"] - x["alt_von"], l0.L)
        s = np.mod(x["alt_von"] + np.linspace(0.0, weg, max(2, int(np.ceil(weg / 2.0)) + 1)), l0.L)
        c, nl, wl, wr, _bl, _br, _st = l0.an(s)
        prof, _m = qp0.an(s, l0.L)
        for name, vz in seiten:
            e, halb = prof[name]["e"], wl if vz > 0 else -wr
            weit = np.where(e[:, 5] <= ALT_WEIT_M, e[:, 5] + 1.0, e[:, 4] + 4.0)      # mit dem Streifen neben der Fahrbahn
            band = OBERFLAECHEN[int(np.bincount(prof[name]["band"][:, 4]).argmax())]
            art = {"kies": "kies", "auslauf": "fest"}.get(band, "gras") if np.median(e[:, 5]) >= OFFEN_AB_M else "gras"
            alt.append((art, flaeche(c, nl, np.zeros(len(s)), vz * (halb + weit))))
    return neu, alt, saum


def zuschneiden_3d(netz: Dict[str, np.ndarray], neu, alt, saum) -> Dict[str, np.ndarray]:
    """Netz des Originals ohne die Fläche der neuen Strecke; die alte Strecke bekommt den Boden daneben, was darauf stand, entfällt.
    Senkrechte Streifen schließen den Höhenunterschied zwischen neuer Strecke und Gelände."""
    from .original_gelaende import Boden, Gebiet
    ausschnitt = Gebiet(np.concatenate(neu))
    alte = [(art, Gebiet(q)) for art, q in alt]
    P0 = np.concatenate([netz["g_pos_" + a] for a in _arten(netz)]).astype(float)
    versatz, T0 = 0, []
    for a in _arten(netz):
        T0.append(netz["g_tri_" + a].astype(np.int64) + versatz)
        versatz += len(netz["g_pos_" + a])
    T0 = np.concatenate(T0)
    kanten = np.concatenate(saum)
    lo, hi = kanten.min((0, 1)) - 30.0, kanten.max((0, 1)) + 30.0
    m = P0[T0].mean(1)
    boden = Boden(P0, T0[np.all((m[:, (0, 2)] >= lo[[0, 2]]) & (m[:, (0, 2)] <= hi[[0, 2]]), axis=1)])
    stuecke: Dict[str, list] = {}
    for a in _arten(netz):
        P, T, _x, _h = ausschnitt.abziehen(netz["g_pos_" + a].astype(float), netz["g_tri_" + a].astype(np.int64))
        for art, g in alte:                                  # auch ihr Grasstreifen, wenn daneben Kies oder Asphalt liegt
            if a not in ("strecke", "fest", "randstein") and (a != "gras" or art == "gras"):
                continue
            (P, T, _x, _h), innen = g.zerlegen(P, T)
            if len(innen[1]):
                stuecke.setdefault(art, []).append((innen[0], innen[1]))
        stuecke.setdefault(a, []).append((P, T))
    q = kanten.reshape(-1, 3)
    h = boden.hoehe(q[:, (0, 2)], q[:, 1], 12.0)
    unten = q.copy()
    unten[:, 1] = np.where(np.isfinite(h), h, q[:, 1])
    k = 4 * np.arange(len(kanten))[:, None]
    ecken = np.stack([kanten[:, 0], kanten[:, 1], unten.reshape(-1, 2, 3)[:, 1], unten.reshape(-1, 2, 3)[:, 0]], axis=1).reshape(-1, 3)
    stuecke.setdefault("gras", []).append((ecken, np.concatenate([k + (0, 1, 2), k + (0, 2, 3)])))
    aus = {k: w for k, w in netz.items() if k.startswith(("hoehe", "g_pos_umland", "g_tri_umland"))}
    for art, liste in stuecke.items():
        P, T, n = [], [], 0
        for p, t in liste:
            ids, lokal = np.unique(t, return_inverse=True)
            P.append(p[ids])
            T.append(lokal.reshape(-1, 3) + n)
            n += len(ids)
        aus["g_pos_" + art], aus["g_tri_" + art] = np.concatenate(P).astype(np.float32), np.concatenate(T).astype(np.uint32)
    for name, T in netz.items():
        if name.startswith("o_"):
            c = T.mean(axis=1)[:, (0, 2)]
            weg = ausschnitt.enthaelt(c)
            for _art_, g in alte:
                weg |= g.enthaelt(c)
            aus[name] = T[~weg]
    return aus


def bereitstellen_3d(code: str, ordner: str, roh: Optional[dict] = None, spielordner: Optional[str] = None) -> dict:
    """Netz der Spielstrecke für die 3D-Ansicht aus dem Zwischenspeicher oder neu (5–10 s). ``roh``: Definition des Projekts; ihre
    geänderten Abschnitte sind ausgeschnitten. Rückgabe: ``netz`` (npz, Spielkoordinaten), ``versatz`` (Projekt → Spiel) und
    ``vierecke`` (``[[x, z] * 4]`` in Projektkoordinaten), in denen die neue Strecke zu zeigen ist."""
    import hashlib
    from . import original
    erp_pfad = erp_finden(code, spielordner)
    if erp_pfad is None:
        raise ValueError("Game track %s not found in the game folder" % code)
    st = os.stat(erp_pfad)
    stand = [FASSUNG_3D, st.st_size, int(st.st_mtime)]
    basis, angaben = os.path.join(ordner, code + "_3d.npz"), os.path.join(ordner, code + "_3d.json")
    try:
        with open(angaben, encoding="utf-8") as f:
            gut = json.load(f).get("stand") == stand and os.path.isfile(basis)
    except (OSError, ValueError):
        gut = False
    if not gut:
        os.makedirs(ordner, exist_ok=True)
        e = netz_3d(erp_pfad, basis)
        with open(angaben, "w", encoding="utf-8") as f:
            json.dump(dict(e, stand=stand), f)
    versatz = [float(x) for x in original.versatz(roh)] if roh else [0.0, 0.0, 0.0]
    aus = {"netz": basis, "versatz": versatz, "vierecke": []}
    v = original.vergleichen(roh) if roh and original.stand(roh) is not None else None
    if v is None or not v.geometrie:
        return aus
    neu, alt, saum = abschnitte_3d(v, versatz)
    aus["vierecke"] = np.round(np.concatenate(neu) - (versatz[0], versatz[2]), 3).tolist()
    schluessel = hashlib.sha1(json.dumps([stand, aus["vierecke"], [[a, np.round(q, 2).tolist()] for a, q in alt]]).encode()).hexdigest()[:16]
    aus["netz"] = os.path.join(ordner, "%s_3d_%s.npz" % (code, schluessel))
    if not os.path.isfile(aus["netz"]):
        with np.load(basis) as d:
            netz = {k: d[k] for k in d.files}
        _npz_schreiben(aus["netz"], zuschneiden_3d(netz, neu, alt, saum))
        alte = sorted((os.path.join(ordner, x) for x in os.listdir(ordner) if x.startswith(code + "_3d_") and x.endswith(".npz")), key=os.path.getmtime)
        for x in alte[:-SCHNITTE_MAX]:
            try:
                os.remove(x)
            except OSError:                                  # ein anderes Fenster liest es gerade
                pass
    return aus
