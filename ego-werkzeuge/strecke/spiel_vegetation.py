"""Billboard-Bäume des Grundpakets an den neuen Boden anpassen (4.12.2026, Befund der Brücken-Spieltests).

Spielstrecken als Grundpaket behalten die Ebene ``speedtrees-distant`` (``traegerprofil.SPIEL_EBENEN``): Baumgruppen
als Billboard-Modelle, deren Bäume in Weltkoordinaten im Modell stehen (Instanz ohne Matrix). Innerhalb des Felds
ersetzt der Bau den Boden; bei hügeligen oder gedrehten Strecken (Suzuka-Import: bis 40 m) schweben die Bäume dann
oder stecken im Boden, manche stünden auf der neuen Strecke.

``billboards_anpassen`` liest den gebauten Boden aus der Fahrphysik (``TRN~``) und nimmt jedes Baum-Dreieck heraus,
dessen Fuß mehr als ``toleranz_m`` über oder unter dem neuen Boden steht oder in dessen Umkreis (``abstand_m``) etwas
anderes als Gras liegt (Fahrbahn, Randstein, Kies, Mauer …). Außerhalb des eigenen Bodens (keine Fahrphysik unter
dem Baum) gilt das gerenderte Außengelände (``TerrainRes`` „outer_terrain“) als Boden: Ein Baum, der dort mehr als
``UMLAND_TOLERANZ_M`` (10 m, grobes Netz) daneben steht oder über gar keinem Gelände, fällt ebenfalls heraus (Suzuka als Grundpaket: vom
Außengelände bleiben im Feld nur wenige Dreiecke, ferne Baumgruppen hingen über dem Nichts). Herausnehmen heißt: Das
Dreieck wird im Indexpuffer entartet (alle drei Indizes gleich). Puffergrößen, Teilnetze und Hüllkörper bleiben.
"""
import re
from typing import Callable, Dict, Optional

import numpy as np

from ego import grafik, pkg, trn

#: Ebenen mit Billboard-Baumgruppen (Spielstrecken, Portimão-Mod 1.0.0/1.0.2)
EBENEN = re.compile(r"[-_](speedtrees[-_]distan(?:t|ce)|trees_distant)\.layer$", re.I)      # Losail „los_…“, Bahrain „…_distance“
TOLERANZ_M = 1.5
#: Toleranz gegen das grobe Außengelände (Suzuka: 99 % der Umland-Bäume liegen im Original innerhalb ±8,6 m)
UMLAND_TOLERANZ_M = 10.0
ABSTAND_M = 6.0
#: Bodenklassen, auf denen ein Baum stehen darf
BODEN_CODES = ("GRS+",)


class Boden:
    """Höchste Fläche der Fahrphysik je Punkt (x, z) und ihr Oberflächencode; NaN/None ohne Fläche."""

    def __init__(self, V, T, codes, zelle: float = 16.0):
        self.tri = np.asarray(V, np.float64)[np.asarray(T, np.int64)]
        self.codes = np.asarray([c.decode("ascii", "replace") if isinstance(c, bytes) else str(c) for c in codes])
        self.zelle = zelle
        lo = np.floor(self.tri[:, :, (0, 2)].min(1) / zelle).astype(np.int64)
        hi = np.floor(self.tri[:, :, (0, 2)].max(1) / zelle).astype(np.int64)
        flach = ((hi - lo) <= 64).all(1)          # größere Dreiecke: Zelle zu klein gewählt (Aufrufer: ``zelle``)
        zellen, ids = [], []
        span = hi - lo
        for di in range(int(span[flach, 0].max(initial=0)) + 1):
            for dj in range(int(span[flach, 1].max(initial=0)) + 1):
                m = np.flatnonzero(flach & (di <= span[:, 0]) & (dj <= span[:, 1]))
                zellen.append((lo[m, 0] + di) * 1000003 + lo[m, 1] + dj)
                ids.append(m)
        zellen, ids = np.concatenate(zellen), np.concatenate(ids)
        o = np.argsort(zellen, kind="stable")
        self._z, self._t = zellen[o], ids[o]

    @classmethod
    def netz(cls, archiv, kennung: str) -> Optional["Boden"]:
        """Ein Geländenetz (TerrainRes ``kennung``, z. B. der neue Boden ``spiel_geometrie.TERRAIN``) mit Code Gras."""
        if archiv.find(kennung) is None:
            return None
        V, T, n0 = [], [], 0
        for netz in grafik.terrain_netze(archiv, kennung):
            V.append(np.asarray(netz.positionen, np.float64))
            T.append(np.asarray(netz.dreiecke, np.int64) + n0)
            n0 += len(netz.positionen)
        if not V:
            return None
        T = np.vstack(T)
        return cls(np.vstack(V), T, ["GRS+"] * len(T))

    @classmethod
    def umland(cls, archiv) -> Optional["Boden"]:
        """Gerendertes Außengelände (TerrainRes mit „outer_terrain“) als Boden mit Code Gras; None ohne Gelände.
        Nur das Außengelände: Bei Silverstone liegen weitere Geländenetze darüber, deren höchste Fläche nicht der Boden
        ist (mit allen Netzen fielen dort 138.138 von 138.872 Umland-Bäumen weg, mit dem Außengelände keiner)."""
        V, T = [], []
        n0 = 0
        for r in archiv:
            if r.resource_type == "TerrainRes" and "outer_terrain" in r.identifier:
                for netz in grafik.terrain_netze(archiv, r.identifier):
                    V.append(np.asarray(netz.positionen, np.float64))
                    T.append(np.asarray(netz.dreiecke, np.int64) + n0)
                    n0 += len(netz.positionen)
        if not V:
            return None
        T = np.vstack(T)
        return cls(np.vstack(V), T, ["GRS+"] * len(T), zelle=128.0)

    @classmethod
    def aus_archiv(cls, archiv) -> "Boden":
        r = next(x for x in archiv if x.resource_type == "TRN~")
        V, T, S = trn.mesh(trn.open_trn(r.fragments[0].read()).geometry())
        return cls(V, T, S)

    def abfragen(self, P):
        """(Höhe, Code) der höchsten Fläche über jedem Punkt P (n, 2)."""
        P = np.asarray(P, np.float64)
        h = np.full(len(P), np.nan)
        code = np.full(len(P), "", dtype=object)
        schluessel = np.floor(P[:, 0] / self.zelle).astype(np.int64) * 1000003 + np.floor(P[:, 1] / self.zelle).astype(np.int64)
        for k in np.unique(schluessel):
            a, b = np.searchsorted(self._z, k, "left"), np.searchsorted(self._z, k, "right")
            if a == b:
                continue
            t = self.tri[self._t[a:b]]
            pi = np.flatnonzero(schluessel == k)
            p = P[pi]
            A, B, C = t[:, 0], t[:, 1], t[:, 2]
            v0, v1 = B[:, (0, 2)] - A[:, (0, 2)], C[:, (0, 2)] - A[:, (0, 2)]
            den = v0[:, 0] * v1[:, 1] - v1[:, 0] * v0[:, 1]
            ok = np.abs(den) > 1e-9
            den = np.where(ok, den, 1.0)
            v2 = p[:, None, :] - A[None, :, (0, 2)]
            u = (v2[..., 0] * v1[None, :, 1] - v1[None, :, 0] * v2[..., 1]) / den
            w = (v0[None, :, 0] * v2[..., 1] - v2[..., 0] * v0[None, :, 1]) / den
            innen = ok[None, :] & (u >= -1e-6) & (w >= -1e-6) & (u + w <= 1 + 1e-6)
            y = A[None, :, 1] + u * (B[None, :, 1] - A[None, :, 1]) + w * (C[None, :, 1] - A[None, :, 1])
            y = np.where(innen, y, -np.inf)
            j = y.argmax(1)
            treffer = np.isfinite(y[np.arange(len(pi)), j])
            h[pi[treffer]] = y[np.arange(len(pi)), j][treffer]
            code[pi[treffer]] = self.codes[self._t[a:b][j[treffer]]]
        return h, code


def _entfernen(boden: Boden, basis, toleranz_m, abstand_m, boden_codes, umland: Optional[Boden] = None,
               gelaende: Optional[Boden] = None, feld=None):
    """Maske je Baum-Dreieck (Fußpunkte basis (n, 3)): herausnehmen? Dazu „im eigenen Boden“. ``gelaende``: der neue
    Boden als Grafiknetz; er gilt im ``feld`` (x0, z0, Kante), wo die Fahrphysik eine Lücke hat (Silverstones Netz
    reicht weit über das Feld hinaus und ist dort Gelände des Grundpakets). Mit ``umland`` werden auch Bäume außerhalb des
    eigenen Bodens gegen das Außengelände geprüft (darüber nichts → heraus)."""
    h, code = boden.abfragen(basis[:, (0, 2)])
    if gelaende is not None:
        luecke = ~np.isfinite(h)
        if feld is not None:
            x0, z0, k = feld
            luecke &= (basis[:, 0] >= x0) & (basis[:, 0] <= x0 + k) & (basis[:, 2] >= z0) & (basis[:, 2] <= z0 + k)
        luecke = np.flatnonzero(luecke)
        if len(luecke):
            hg, cg = gelaende.abfragen(basis[luecke][:, (0, 2)])
            h[luecke], code[luecke] = hg, np.where(np.isfinite(hg), cg, code[luecke])
    eigen = np.isfinite(h)
    weg = eigen & ((np.abs(basis[:, 1] - h) > toleranz_m) | ~np.isin(code.astype(str), boden_codes))
    for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        _h2, c2 = boden.abfragen(basis[:, (0, 2)] + np.array([dx, dz]) * abstand_m)
        weg |= eigen & (c2.astype(str) != "") & ~np.isin(c2.astype(str), boden_codes)
    if umland is not None and (~eigen).any():
        rest = np.flatnonzero(~eigen)
        hu, _cu = umland.abfragen(basis[rest][:, (0, 2)])
        with np.errstate(invalid="ignore"):
            weg[rest] = ~np.isfinite(hu) | (np.abs(basis[rest, 1] - hu) > UMLAND_TOLERANZ_M)
    return weg, eigen


def billboards_anpassen(archiv, toleranz_m: float = TOLERANZ_M, abstand_m: float = ABSTAND_M,
                        boden_codes=BODEN_CODES, boden: Optional[Boden] = None, umland_pruefen: bool = True,
                        gelaende_kennung: Optional[str] = None, feld=None,
                        protokoll: Optional[Callable[[str], None]] = None) -> Dict[str, object]:
    """Baum-Dreiecke der Billboard-Ebenen herausnehmen, die nicht zum neuen Boden passen (siehe Modulkopf).

    Rückgabe {modelle, baeume (Dreiecke), im_eigenen_boden, entfernt, uebersprungen}."""
    erg = {"modelle": 0, "dreiecke": 0, "im_eigenen_boden": 0, "entfernt": 0, "entfernt_umland": 0, "uebersprungen": []}
    nutzung: Dict[str, list] = {}
    for r in archiv:
        if r.resource_type != "WOInstances" or not EBENEN.search(r.identifier):
            continue
        for i in pkg.lesen(r.fragments[0].read()).instanzen():
            if getattr(i, "modell", None):
                nutzung.setdefault(grafik.modell_kennung(grafik.basis_kennung(i.modell)), []).append(i.matrix)
    if not nutzung:                                  # Portimão: Ebene schon geleert
        return erg
    boden = boden or Boden.aus_archiv(archiv)
    umland = Boden.umland(archiv) if umland_pruefen else None
    gelaende = Boden.netz(archiv, gelaende_kennung) if gelaende_kennung else None
    idx = grafik._als_index(archiv)
    for mk, matrizen in sorted(nutzung.items()):
        if len(matrizen) != 1 or matrizen[0] is not None and not np.allclose(
                np.asarray(matrizen[0], float).reshape(4, 4), np.eye(4), atol=1e-5):
            erg["uebersprungen"].append(mk)          # mehrfach oder verschoben platziert: Weltlage unbekannt
            continue
        try:
            modell = grafik.GfxModell.aus_bytes(idx[mk].data())
        except KeyError:
            erg["uebersprungen"].append(mk)
            continue
        ib_neu: Dict[str, np.ndarray] = {}
        for mesh_k in modell.mesh_kennungen:
            mesh = grafik.GfxMesh.aus_bytes(idx[mesh_k].data())
            ib_k = mesh.ib_kennungen[0]
            if ib_k not in ib_neu:
                ib_neu[ib_k] = grafik.GfxPuffer.aus_ressource(idx[ib_k]).indizes().copy()
            alle = ib_neu[ib_k]
            for tn_i, tn in enumerate(mesh.teilnetze):
                pos_el = [(vb, el) for vb, el in mesh.layout(tn_i) if el.name == "POSITION0"]
                if not pos_el or tn.index_anzahl < 3:
                    continue
                vb, el = pos_el[0]
                ind = alle[tn.start_index:tn.start_index + tn.index_anzahl].astype(np.int64).reshape(-1, 3)
                ziel = ind + tn.basis_vertex
                benutzt, lokal = np.unique(ziel, return_inverse=True)
                pos = grafik.element_lesen(grafik.GfxPuffer.aus_ressource(idx[mesh.vb_kennungen[vb]]), el, benutzt)[:, :3]
                p = pos[lokal.reshape(-1, 3)]                                # (n, 3 Ecken, xyz)
                fuss = np.argmin(p[:, :, 1], axis=1)
                basis = np.c_[p[:, :, 0].mean(1), p[np.arange(len(p)), fuss, 1], p[:, :, 2].mean(1)]
                weg, eigen = _entfernen(boden, basis, toleranz_m, abstand_m, boden_codes, umland, gelaende, feld)
                erg["dreiecke"] += len(p)
                erg["im_eigenen_boden"] += int(eigen.sum())
                erg["entfernt"] += int((weg & eigen).sum())
                erg["entfernt_umland"] += int((weg & ~eigen).sum())
                if weg.any():
                    ind[weg] = ind[weg][:, :1]                               # entartet: drei gleiche Indizes
                    alle[tn.start_index:tn.start_index + tn.index_anzahl] = ind.ravel().astype(alle.dtype)
        for ib_k, werte in ib_neu.items():
            res = archiv.find(ib_k)
            res.set_fragment_data(1, werte.astype(werte.dtype.newbyteorder("<")).tobytes())
        erg["modelle"] += 1
    if protokoll:
        protokoll("Billboard-Bäume des Grundpakets: %d von %d Baum-Dreiecken im eigenen Boden herausgenommen "
                  "(schwebend, im Boden oder an der Strecke), %d von %d im Umland (nicht auf dem Außengelände), "
                  "%d Modelle" % (erg["entfernt"], erg["im_eigenen_boden"], erg["entfernt_umland"],
                                  erg["dreiecke"] - erg["im_eigenen_boden"], erg["modelle"]))
    return erg


#: Freier Raum um eine Landmarke, größter Höhenunterschied des Bodens darunter und Eintauchtiefe (Originale: 0,0–0,6 m), Meter
LANDMARKE_RAND_M, LANDMARKE_GEFAELLE_M, LANDMARKE_TIEFE_M = 5.0, 6.0, 0.3


def landmarken_anpassen(archiv, code: str, im_feld, evgt_uids=(), boden: Optional[Boden] = None, gelaende_kennung: Optional[str] = None,
                        protokoll: Optional[Callable[[str], None]] = None) -> Dict[str, object]:
    """Animierte Landmarken des Grundpakets im Baufeld (Riesenrad in Silverstone, Bahrain, Suzuka und Zandvoort; 25.12.2026).

    Sie stehen in Ebenen, die der Bau behalten muss (Intro-Flagge). Ist ringsum nur Gras, kommt die Landmarke auf den neuen Boden,
    sonst entfällt sie; ebenso Teile, deren Unterbau der Bau entfernt hat (Zandvoort: sich drehende Turmspitze in 43 m Höhe).
    Rückgabe {behalten: [(Name, neue Höhe)], entfernt: [Name]}."""
    from . import spiel_welt
    erg: Dict[str, list] = {"behalten": [], "entfernt": []}
    idx = gelaende = None
    for kurz, r in spiel_welt.layer_ressourcen(archiv, code).items():
        if "animation" not in kurz:                          # animations, animations-objects, env-objects-animations
            continue
        paket = pkg.lesen(r.fragments[0].read())
        treffer = [i for i in paket.instanzen() if spiel_welt.ist_landmarke(i) and i.position is not None and im_feld(i.position)
                   and i.uniqueid not in evgt_uids]
        if not treffer:
            continue
        if idx is None:
            idx = grafik._als_index(archiv)
            boden = boden or Boden.aus_archiv(archiv)
            gelaende = Boden.netz(archiv, gelaende_kennung) if gelaende_kennung else None
        weg = set()
        for i in treffer:
            name = str(i.modell).split("?")[0].rsplit("/", 1)[-1]
            hoehe = None
            res = next((x for x in archiv if x.resource_type == "GfxModelRes" and x.identifier.split("?")[0] == grafik.basis_kennung(str(i.modell))), None)
            if res is not None:
                m = grafik.GfxModell.aus_bytes(res.data())
                breite = max(abs(v) for v in (m.aabb_min[0], m.aabb_max[0], m.aabb_min[2], m.aabb_max[2]))
                hoehe = _standhoehe(boden, gelaende, i.position, breite) if m.aabb_min[1] < 5.0 else None
            if hoehe is None:
                weg.add(i.uniqueid)
                erg["entfernt"].append(name)
                continue
            matrix = [float(v) for v in i.matrix]
            matrix[13] = hoehe - float(m.aabb_min[1]) - LANDMARKE_TIEFE_M
            pkg.instanz_matrix_setzen(paket, i, matrix)
            erg["behalten"].append((name, round(matrix[13], 2)))
        if weg:
            spiel_welt.instanzen_filtern(paket, lambda i: i.uniqueid not in weg)
        paket.pruefen()
        r.set_fragment_data(0, pkg.schreiben(paket))
    if protokoll and (erg["behalten"] or erg["entfernt"]):
        protokoll("Landmarken des Grundpakets: %d auf den neuen Boden gestellt, %d entfernt (an der Strecke oder ohne Unterbau)" % (
            len(erg["behalten"]), len(erg["entfernt"])))
    return erg


def _standhoehe(boden: Boden, gelaende: Optional[Boden], ort, breite: float) -> Optional[float]:
    """Tiefster Boden unter einer Landmarke; None, wenn sie auf oder an der Strecke stünde, am Hang oder über dem Nichts."""
    w = np.arange(24) / 24.0 * 2 * np.pi
    radien = np.arange(0.0, breite + LANDMARKE_RAND_M + 0.1, 3.0)
    p = np.array([(ort[0] + r * np.cos(x), ort[2] + r * np.sin(x)) for r in radien for x in w])
    r = np.repeat(radien, len(w))
    h, code = boden.abfragen(p)
    if gelaende is not None:
        luecke = np.flatnonzero(~np.isfinite(h))
        if len(luecke):
            h[luecke], code[luecke] = gelaende.abfragen(p[luecke])
    if np.any((code.astype(str) != "") & ~np.isin(code.astype(str), BODEN_CODES)):
        return None
    unten = h[r <= 0.6 * breite]
    if not np.isfinite(unten).all() or unten.max() - unten.min() > LANDMARKE_GEFAELLE_M:
        return None
    return float(unten.min())
