"""C1 Strecke ausstatten, C2 Tribünen an die besten Plätze, C4 Waldgürtel (``docs/mapeditor/assistenten_plan.md`` §5).

Alle drei setzen Umgebungsobjekte aus dem Katalog (``strecke.umgebung.katalog``) mit festem Zufallswert:

* **C2 Tribünen** (``tribuenen``): Kandidaten 8 m hinter der Barriere alle 20 m auf beiden Seiten; Sicht = gewichtete
  Streckenlänge im Umkreis von 300 m (Start/Ziel ×3, Bremszonen ×2, Scheitel ×1,5, näher und frontal besser), verdeckt
  durch die Höhenkarte (``sicht.sichtbar``). Die besten mit mindestens 150 m Abstand bekommen die größte Tribüne der
  gewählten Familie, die ohne Berührung der Strecke passt, mit der Vorderseite zum gesehenen Abschnitt.
* **C4 Waldgürtel** (``wald``): Bäume zwischen ``von_m`` und ``bis_m`` hinter der Barriere (jitterndes Raster nach
  Dichte), nicht in der Boxenanlage, nicht neben vorhandenen Objekten; *Keep sightlines free* hält die Innenseite enger
  Kurven und einen Kegel vor jeder Tribüne frei.
* **C1 Ausstatten** (``ausstatten``): Thema (Street circuit, Parkland, Desert, Coast) bestimmt Tribünenfamilie,
  Gebäude, Baumarten und Look; je Element eine Dichte. Tribünen (C2) → Gebäude in Reihen hinter der Barriere → Zelte
  hinter den Garagen → Bäume (C4), jedes Element meidet die vorherigen.

Objekte tragen ``gruppe`` „Assistant: …“ und ``quelle`` ``assistent:<id>``; Kennungen vergibt der Editor.
"""

from __future__ import annotations

import math
import random

import numpy as np

from .assistenten import quelle

WELT_X, WELT_Z = (-920.0, 1128.0), (-1008.0, 1040.0)
#: Geschätzte Paketgröße je Modell aus einer Spielstrecke (UM-12, ``umgebung.STRECKEN_MB_JE_MODELL``)
MB_JE_MODELL = 8.0
MAX_BAEUME = 3000
FARBEN = {"tribuenen": "#B983FF", "gebaeude": "#C8B08A", "zelte": "#EF6F6C", "baeume": "#4CAF50", "sicht": "#FF9F43"}

#: Tribünenfamilien (Spielstrecken mit Zuschauerdaten; Modelle mit „grandstand“ im Namen)
FAMILIEN = ("silverstone", "austria", "monza", "spa_francorchamps", "zandvoort", "melbourne", "abu_dhabi")
#: Baumarten je Art (Katalogfamilien der core_assets bzw. Kategorie)
BAUMARTEN = {
    "laub": ("spt_broadleaf", "st_oak", "spt_oak", "spt_maple", "st_sycamore", "spt_birch", "spt_poplar"),
    "nadel": ("spt_spruce", "st_spruce", "spt_cypress", "st_aleppo_pine", "spt_umbrella_pine"),
    "allee": ("st_london_plane", "st_sycamore", "st_maple"),
    "wueste": ("st_acacia", "spt_mesquite", "spt_olive", "@palme"),
    "kueste": ("@palme", "spt_umbrella_pine", "st_umbrella_pine", "spt_cypress"),
    "gemischt": ("spt_broadleaf", "st_oak", "spt_spruce", "spt_birch", "spt_poplar", "spt_cypress"),
}
#: Thema → Werte (C1)
THEMEN = {
    "strasse": {"familie": "melbourne", "gebaeude": ("baku", "singapore", "monaco", "miami", "melbourne"),
                "baeume": "allee", "abstand": (12.0, 35.0), "werbung": "monaco", "biom": None},
    "park": {"familie": "silverstone", "gebaeude": ("silverstone", "zandvoort"), "baeume": "laub",
             "abstand": (40.0, 150.0), "werbung": "silverstone", "biom": None},
    "wueste": {"familie": "abu_dhabi", "gebaeude": ("bahrain", "abu_dhabi", "losail"), "baeume": "wueste",
               "abstand": (30.0, 90.0), "werbung": "silverstone", "biom": "wueste"},
    "kueste": {"familie": "zandvoort", "gebaeude": ("miami", "monaco", "jeddah", "zandvoort"), "baeume": "kueste",
               "abstand": (30.0, 110.0), "werbung": "monaco", "biom": None},
}
GEBAEUDE_NICHT = ("bridge", "walkway", "_win", "window", "emissive", "grandstand", "stand", "pit", "garage", "tunnel",
                  "barrier", "fence", "sign", "roof", "truck", "gantry", "podium", "gate", "arch", "track", "kerb")


# ------------------------------------------------------------------ Grundlagen
def _modelle(katalog) -> list:
    return [m for m in (katalog or {}).get("modelle", []) if m.get("modell")]


def _herkunft(eintrag) -> str:
    strecken = eintrag.get("strecken") or []
    return strecken[0] if strecken else ""


def _aus_strecke(eintrag) -> bool:
    return "/tracks/" in str(eintrag.get("modell", ""))


def _vorne(eintrag) -> float:
    if eintrag.get("vorne_grad") is not None:
        return float(eintrag["vorne_grad"]) % 360.0
    lo, hi = eintrag.get("aabb_min"), eintrag.get("aabb_max")
    if lo and hi:
        return 270.0 if hi[0] - lo[0] >= hi[2] - lo[2] else 0.0
    return 270.0


def _masse(eintrag):
    """(Breite quer zur Vorderseite, Tiefe, lokale Mitte x, z) aus der AABB."""
    lo, hi = eintrag.get("aabb_min") or [-1, 0, -1], eintrag.get("aabb_max") or [1, 1, 1]
    dx, dz = hi[0] - lo[0], hi[2] - lo[2]
    vorne = _vorne(eintrag)
    quer_x = abs(math.sin(math.radians(vorne))) > 0.5          # Vorderseite ±z → Breite entlang x
    breite, tiefe = (dx, dz) if quer_x else (dz, dx)
    return breite, tiefe, (lo[0] + hi[0]) / 2.0, (lo[2] + hi[2]) / 2.0


def _handlich(eintrag, spiel_m=5.0) -> bool:
    """Liegt der Modellursprung im Grundriss (±``spiel_m``)? Bei 144 Katalogmodellen liegt er bis über 100 m daneben: Der
    Anfasspunkt im Editor stünde dann woanders als das Gebäude, womöglich auf der Strecke (UM-04)."""
    lo, hi = eintrag.get("aabb_min"), eintrag.get("aabb_max")
    return not lo or not hi or all(lo[i] <= spiel_m and hi[i] >= -spiel_m for i in (0, 2))


def _winkel(dx, dz) -> float:
    return math.degrees(math.atan2(-float(dz), float(dx))) % 360.0


def _drehen(lx, lz, grad):
    """Lokale Koordinaten mit ``drehung_grad`` in die Karte drehen (wie ``umgebung.grundriss``)."""
    w = math.radians(grad)
    c, s = math.cos(w), math.sin(w)
    return lx * c + lz * s, -lx * s + lz * c


def _grundriss(eintrag, x, z, grad, skala=1.0):
    lo, hi = eintrag.get("aabb_min") or [-1, 0, -1], eintrag.get("aabb_max") or [1, 1, 1]
    ecken = []
    for lx, lz in ((lo[0], lo[2]), (hi[0], lo[2]), (hi[0], hi[2]), (lo[0], hi[2])):
        dx, dz = _drehen(lx * skala, lz * skala, grad)
        ecken.append([round(x + dx, 2), round(z + dz, 2)])
    return ecken


def _im_loch(P, versatz, rand=5.0) -> np.ndarray:
    P = np.asarray(P, float).reshape(-1, 2)
    wx, wz = P[:, 0] + float(versatz[0]), P[:, 1] + float(versatz[2])
    return (wx >= WELT_X[0] + rand) & (wx <= WELT_X[1] - rand) & (wz >= WELT_Z[0] + rand) & (wz <= WELT_Z[1] - rand)


class Strecke:
    """Abstand von Punkten zur äußeren Barriere (Mauer, inkl. Boxenanlage) aus Mittellinie und Querprofil."""

    def __init__(self, lage, schritt_m=3.0):
        st = lage.st
        k = max(1, int(round(schritt_m / lage.ds)))
        self.idx = np.arange(0, len(st.s), k)
        self.s = st.s[self.idx]
        self.pos = st.pos[self.idx][:, [0, 2]]
        self.y = st.pos[self.idx][:, 1]
        self.nl = st.nl[self.idx]
        self.links = st.wl[self.idx] + lage.qp.seiten["links"]["e"][self.idx, 5]
        self.rechts = st.wr[self.idx] + lage.qp.seiten["rechts"]["e"][self.idx, 5]

    def abstand(self, P):
        """(Abstand hinter der Barriere (< 0 = davor/auf der Strecke), nächste Station, Seite +1 links/−1 rechts).

        Der Abstand ist der kleinere aus dem Seitenabstand an der nächsten Station und dem Abstand zur ganzen Anlage
        (Strahlen von der Mittellinie bis zur Barriere): Eine weit ausschwenkende Boxengasse gehört sonst zu einer anderen
        Station als der Punkt (KurvenBox: Gebäude auf dem Gassenasphalt, UM-04)."""
        P = np.asarray(P, float).reshape(-1, 2)
        d = np.empty(len(P))
        nah = np.empty(len(P), int)
        seite = np.empty(len(P))
        for a in range(0, len(P), 1024):
            teil = P[a:a + 1024]
            v = teil[:, None, :] - self.pos[None, :, :]
            d2 = (v ** 2).sum(-1)
            i = d2.argmin(1)
            laengs = v[..., 0] * self.nl[None, :, 0] + v[..., 1] * self.nl[None, :, 1]       # quer zur Strecke, > 0 links
            strahl = np.clip(laengs, -self.rechts[None, :], self.links[None, :])
            anlage = np.sqrt(np.maximum(d2 - laengs ** 2 + (laengs - strahl) ** 2, 0.0).min(1))
            quer = laengs[np.arange(len(teil)), i]
            aussen = np.where(quer >= 0, self.links[i], self.rechts[i])
            d[a:a + 1024] = np.minimum(np.abs(quer) - aussen, anlage)
            nah[a:a + 1024] = i
            seite[a:a + 1024] = np.where(quer >= 0, 1.0, -1.0)
        return d, nah, seite


class Belegung:
    """Belegte Flächen (vorhandene Objekte, schon gesetzte Vorschläge) als Kreise in einem Raster."""

    def __init__(self, zelle=20.0):
        self.zelle = zelle
        self.raster = {}

    def add(self, x, z, r):
        self.raster.setdefault((int(x // self.zelle), int(z // self.zelle)), []).append((x, z, r))

    def frei(self, x, z, r) -> bool:
        i, j = int(x // self.zelle), int(z // self.zelle)
        reichweite = int(math.ceil((r + 60.0) / self.zelle))
        for di in range(-reichweite, reichweite + 1):
            for dj in range(-reichweite, reichweite + 1):
                for ox, oz, orr in self.raster.get((i + di, j + dj), ()):
                    if (ox - x) ** 2 + (oz - z) ** 2 < (orr + r) ** 2:
                        return False
        return True


def _belegung_aus(umgebung, index) -> Belegung:
    b = Belegung()
    for o in (umgebung or {}).get("objekte") or []:
        r = float((index.get(o.get("modell")) or {}).get("radius_m") or 3.0) * float(o.get("skala", 1.0))
        b.add(float(o["x"]), float(o["z"]), r)
    return b


def _objekt(eintrag, x, z, grad, gruppe, aid, skala=1.0, fundament=False) -> dict:
    """Objekt-Eintrag für ``umgebung.json``; ``fundament``: der Bau ebnet das Gelände unter dem Grundriss (Tribünen und
    Gebäude am Hang, sonst Regel UM-09). Zelte stehen ab 10 m neben der Anlage, dort ebnet der Bau noch nicht voll ein
    (``fundamente_anwenden``: ab 18 m); sie bleiben auf dem tiefsten Punkt, sonst schwebte die Vorderseite."""
    o = {"modell": eintrag["modell"], "x": round(float(x), 2), "z": round(float(z), 2), "hoehe_m": 0.0,
         "drehung_grad": round(float(grad) % 360.0, 1), "skala": round(float(skala), 2), "gruppe": gruppe,
         "quelle": quelle(aid)}
    if fundament:
        o["boden"] = "fundament"
    return o


def _vorschau_objekt(o, eintrag, key, farbe) -> dict:
    return {"key": key, "x": o["x"], "z": o["z"],
            "r": round(float(eintrag.get("radius_m") or 3.0) * float(o.get("skala", 1.0)), 1), "farbe": farbe}


def paket_mb(objekte, index) -> float:
    modelle = {o["modell"] for o in objekte if _aus_strecke(index.get(o["modell"]) or {"modell": o["modell"]})}
    return len(modelle) * MB_JE_MODELL


# ------------------------------------------------------------------ C2 Tribünen
def tribuenen_modelle(katalog, familie) -> list:
    aus = []
    for m in _modelle(katalog):
        name = str(m.get("name") or m["modell"].rsplit("/", 1)[-1]).lower()
        if "grandstand" not in name or _herkunft(m) != familie:
            continue
        if any(t in name for t in ("roof", "commbox", "_end", "_start", "_mid", "emissive", "small_a", "canvas")):
            continue
        breite, tiefe, _mx, _mz = _masse(m)
        if 15.0 <= breite <= 140.0 and 5.0 <= tiefe <= 60.0 and _handlich(m):
            aus.append(m)
    return sorted(aus, key=lambda m: -_masse(m)[0])


def _gewichte(lage, strecke):
    """Gewicht je Streckenpunkt: Start/Ziel ×3, Bremszonen ×2, Scheitel ×1,5, sonst 1; dazu der Grund je Punkt."""
    s = strecke.s
    L = lage.L
    w = np.ones(len(s))
    grund = np.array([""] * len(s), dtype=object)
    for kv in lage.kurven():
        if kv["v_vor"] - kv["v_min"] >= 40.0:
            m = ((s - kv["s_bremse"]) % L) <= ((kv["s_scheitel"] - kv["s_bremse"]) % L)
            w = np.where(m & (w < 2.0), 2.0, w)
            grund = np.where(m & (grund == ""), "bremse:" + kv["name"], grund)
        m = np.abs(((s - kv["s_scheitel"] + L / 2) % L) - L / 2) <= 30.0
        w = np.where(m & (w < 1.5), 1.5, w)
        grund = np.where(m & (grund == ""), "scheitel:" + kv["name"], grund)
    m = np.abs(((s + L / 2) % L) - L / 2) <= 150.0
    w = np.where(m, 3.0, w)
    grund = np.where(m, "start", grund)
    return w, grund


def tribuenen(lage, einstellungen, umgebung, katalog, versatz, *, belegung=None, gruppe="Assistant: Grandstands",
              aid="tribuenen", key_praefix="G"):
    from . import sicht
    anzahl = int(np.clip(int(einstellungen.get("anzahl", 3)), 0, 8))
    familie = einstellungen.get("familie", "silverstone")
    index = {m["modell"]: m for m in _modelle(katalog)}
    modelle = tribuenen_modelle(katalog, familie)
    warnungen = []
    if not modelle:
        warnungen.append("No grandstand models of this family in the catalogue")
        return [], {}, {"tribuenen": 0}, warnungen
    strecke = Strecke(lage)
    belegung = belegung or _belegung_aus(umgebung, index)
    karte = None
    eintrag_karte = ((umgebung or {}).get("gelaende") or {}).get("hoehenkarte")
    if eintrag_karte:
        from .hoehenkarte import dekodieren
        karte = dekodieren(eintrag_karte)
    # Kandidaten: 8 m hinter der Barriere, alle 20 m, beide Seiten
    k = max(1, int(round(20.0 / 3.0)))
    kand_i = np.arange(0, len(strecke.s), k)
    punkte, normalen, basis_y = [], [], []
    for vz, aussen in ((1.0, strecke.links), (-1.0, strecke.rechts)):
        off = vz * (aussen[kand_i] + 8.0)
        p = strecke.pos[kand_i] + strecke.nl[kand_i] * off[:, None]
        punkte.append(p)
        normalen.append(strecke.nl[kand_i] * vz)
        basis_y.append(strecke.y[kand_i])
    P = np.concatenate(punkte)
    N = np.concatenate(normalen)
    Y = np.concatenate(basis_y)
    d, _nah, _seite = strecke.abstand(P)
    ok = (d >= 7.0) & _im_loch(P, versatz, 40.0)
    gewicht, grund = _gewichte(lage, strecke)
    T = strecke.pos
    TY = strecke.y + 1.0
    werte = np.zeros(len(P))
    ziele = np.zeros((len(P), 2))
    gruende = [""] * len(P)
    for i in np.nonzero(ok)[0]:
        v = T - P[i]
        dist = np.hypot(v[:, 0], v[:, 1])
        nah = (dist < 300.0) & (dist > 1.0)
        if not nah.any():
            continue
        frontal = (v[nah] * N[i]).sum(1) / dist[nah]          # N zeigt von der Strecke weg
        vorne = frontal < -0.2
        if not vorne.any():
            continue
        jj = np.nonzero(nah)[0][vorne]
        sicht_ok = sicht.sichtbar(P[i], Y[i] + 8.0, T[jj], TY[jj], karte)
        jj = jj[sicht_ok]
        if not len(jj):
            continue
        g = gewicht[jj] * (1.0 / (1.0 + dist[jj] / 100.0)) * (-(v[jj] * N[i]).sum(1) / dist[jj])
        werte[i] = float(g.sum())
        ziele[i] = (T[jj] * g[:, None]).sum(0) / max(float(g.sum()), 1e-9)
        bester = grund[jj][int(np.argmax(g))] if len(jj) else ""
        gruende[i] = bester or "strecke"
    oben = float(werte.max()) if len(werte) and werte.max() > 0 else 1.0
    sichtpunkte = [[round(float(P[i, 0]), 1), round(float(P[i, 1]), 1), round(float(werte[i] / oben), 2)]
                   for i in np.nonzero(werte > 0)[0]]
    eintraege, polygone, marken, objekte = [], [], [], []
    gewaehlt = []
    for i in np.argsort(-werte):
        if len(gewaehlt) >= anzahl or werte[i] <= 0:
            break
        if any(np.hypot(*(P[i] - P[j])) < 150.0 for j in gewaehlt):
            continue
        ziel = ziele[i]
        for m in modelle:
            breite, tiefe, mx, mz = _masse(m)
            grad = (_winkel(*(ziel - P[i])) - _vorne(m)) % 360.0
            mitte = P[i] + N[i] * (tiefe / 2.0)
            ox, oz = _drehen(mx, mz, grad)
            x, z = float(mitte[0] - ox), float(mitte[1] - oz)
            ecken = np.asarray(_grundriss(m, x, z, grad), float)
            pruef = np.vstack([ecken, ecken.mean(0)[None, :], (ecken + np.roll(ecken, -1, 0)) / 2.0])
            if (strecke.abstand(pruef)[0] < 3.0).any() or not _im_loch(pruef, versatz).all():
                continue
            r = float(m.get("radius_m") or max(breite, tiefe) / 2.0)
            if not belegung.frei(float(ecken.mean(0)[0]), float(ecken.mean(0)[1]), r * 0.8):
                continue
            nr = len(gewaehlt) + 1
            key = "%s%d" % (key_praefix, nr)
            o = _objekt(m, x, z, grad, gruppe, aid, fundament=True)
            objekte.append(o)
            belegung.add(float(ecken.mean(0)[0]), float(ecken.mean(0)[1]), r)
            gewaehlt.append(i)
            polygone.append({"key": key, "punkte": ecken.round(2).tolist(), "farbe": FARBEN["tribuenen"]})
            marken.append({"key": key, "x": round(float(ecken.mean(0)[0]), 1), "z": round(float(ecken.mean(0)[1]), 1),
                           "text": str(nr), "farbe": FARBEN["tribuenen"]})
            art, _, kurve = gruende[i].partition(":")
            eintraege.append({"key": key, "aktiv": True, "status": "neu",
                              "werte": {"nummer": nr, "modell": m["modell"].rsplit("/", 1)[-1],
                                        "breite_m": round(breite), "sicht": round(100.0 * werte[i] / oben),
                                        "grund": art, "kurve": kurve},
                              "daten": {"objekte": [o]}})
            break
    if einstellungen.get("zuschauer") and eintraege:
        eintraege.append({"key": "look", "aktiv": True, "status": "neu", "werte": {"zuschauer": "modell"},
                          "daten": {"look": {"zuschauer": "modell"}}})
    vorschau = {"polygone": polygone, "marken": marken, "sicht": sichtpunkte}
    kennwerte = {"tribuenen": len(objekte), "kandidaten": int(ok.sum()), "paket_mb": paket_mb(objekte, index)}
    if len(objekte) < anzahl:
        warnungen.append("Only %d of %d grandstands found a free spot" % (len(objekte), anzahl))
    return eintraege, vorschau, kennwerte, warnungen


# ------------------------------------------------------------------ C4 Waldgürtel
def baum_modelle(katalog, art, anzahl=4) -> list:
    familien = BAUMARTEN.get(art) or BAUMARTEN["gemischt"]
    aus = []
    for m in _modelle(katalog):
        if "/core_assets/" not in m["modell"] or m.get("kategorie") not in ("baum", "palme"):
            continue
        if m.get("familie") in familien or ("@palme" in familien and m.get("kategorie") == "palme"):
            if 3.0 <= float((m.get("groesse_m") or [0, 0, 0])[1]) <= 40.0:
                aus.append(m)
    aus.sort(key=lambda m: m["modell"])
    if len(aus) > anzahl:
        aus = [aus[int(round(i * (len(aus) - 1) / (anzahl - 1)))] for i in range(anzahl)] if anzahl > 1 else aus[:1]
    return aus


def _freihalten(lage, strecke, P, tribuenen_liste, index):
    """Maske der Punkte in Freihaltezonen: Innenseite enger Kurven, Kegel vor Tribünen."""
    weg = np.zeros(len(P), bool)
    for kv in lage.kurven():
        if kv["r_min"] >= 120.0:
            continue
        innen = 1.0 if kv["richtung"] == "links" else -1.0
        sub = lage.ml.stationen([kv["s_scheitel"]])
        w = sub.wl[0] if innen > 0 else sub.wr[0]
        mitte = sub.pos[0, [0, 2]] + sub.nl[0] * innen * (w + 35.0)
        weg |= np.hypot(P[:, 0] - mitte[0], P[:, 1] - mitte[1]) < 60.0
    for o in tribuenen_liste:
        e = index.get(o["modell"]) or {}
        vorne = math.radians((_vorne(e) + float(o.get("drehung_grad", 0.0))) % 360.0)
        richtung = np.array([math.cos(vorne), -math.sin(vorne)])
        v = P - np.array([o["x"], o["z"]])
        dist = np.hypot(v[:, 0], v[:, 1])
        weg |= (dist < 250.0) & ((v @ richtung) > dist * math.cos(math.radians(55.0)))
    return weg


def wald(lage, einstellungen, umgebung, katalog, versatz, *, belegung=None, tribuenen_liste=None,
         gruppe="Assistant: Tree belt", aid="wald", key="wald"):
    von = float(einstellungen.get("von_m", 40.0))
    bis = float(einstellungen.get("bis_m", 120.0))
    if bis <= von:
        raise ValueError("Tree belt: 'to' must be larger than 'from'")
    dichte = float(einstellungen.get("dichte_ha", 40.0))
    art = einstellungen.get("art", "laub")
    index = {m["modell"]: m for m in _modelle(katalog)}
    modelle = baum_modelle(katalog, art)
    warnungen = []
    if not modelle:
        warnungen.append("No tree models of this kind in the catalogue")
        return [], {}, {"baeume": 0}, warnungen
    if dichte <= 0:
        return [], {}, {"baeume": 0}, warnungen
    strecke = Strecke(lage)
    belegung = belegung or _belegung_aus(umgebung, index)
    abstand = math.sqrt(10000.0 / dichte)
    rand = bis + float(max(strecke.links.max(), strecke.rechts.max()))
    lo, hi = strecke.pos.min(0) - rand, strecke.pos.max(0) + rand
    zufall = np.random.default_rng(int(einstellungen.get("seed", 1)))
    gx = np.arange(lo[0], hi[0], abstand)
    gz = np.arange(lo[1], hi[1], abstand)
    X, Z = np.meshgrid(gx, gz)
    P = np.column_stack([X.ravel(), Z.ravel()]) + zufall.uniform(-0.45, 0.45, (X.size, 2)) * abstand
    P = P[_im_loch(P, versatz)]
    d, _nah, _seite = strecke.abstand(P)
    P = P[(d >= von) & (d <= bis)]
    if einstellungen.get("sicht_frei", True):
        vorhandene = [o for o in (umgebung or {}).get("objekte") or []
                      if "grandstand" in str(o.get("modell", "")).lower()]
        P = P[~_freihalten(lage, strecke, P, vorhandene + list(tribuenen_liste or []), index)]
    P = P[zufall.permutation(len(P))]                      # bei der Obergrenze dünnt der Gürtel überall gleich aus
    wahl = random.Random(int(einstellungen.get("seed", 1)))
    objekte, vorschau = [], []
    for x, z in P:
        if len(objekte) >= MAX_BAEUME:
            warnungen.append("Tree belt limited to %d trees" % MAX_BAEUME)
            break
        m = modelle[wahl.randrange(len(modelle))]
        r = float(m.get("radius_m") or 3.0)
        if not belegung.frei(float(x), float(z), max(r * 0.5, 2.0)):
            continue
        o = _objekt(m, x, z, wahl.uniform(0.0, 360.0), gruppe, aid, skala=wahl.uniform(0.85, 1.15))
        belegung.add(float(x), float(z), max(r * 0.5, 2.0))
        objekte.append(o)
        vorschau.append(_vorschau_objekt(o, m, key, FARBEN["baeume"]))
    eintraege = []
    if objekte:
        eintraege.append({"key": key, "aktiv": True, "status": "neu",
                          "werte": {"baeume": len(objekte), "arten": len(modelle), "von_m": von, "bis_m": bis},
                          "daten": {"objekte": objekte}})
    return eintraege, {"objekte": vorschau}, {"baeume": len(objekte), "paket_mb": paket_mb(objekte, index)}, warnungen


# ------------------------------------------------------------------ C1 Ausstatten
def gebaeude_modelle(katalog, strecken, anzahl=6) -> list:
    aus = []
    for m in _modelle(katalog):
        name = str(m.get("name") or m["modell"].rsplit("/", 1)[-1]).lower()
        if m.get("kategorie") != "gebaeude" or _herkunft(m) not in strecken or not _aus_strecke(m):
            continue
        if any(t in name for t in GEBAEUDE_NICHT):
            continue
        g = m.get("groesse_m") or [0, 0, 0]
        if 10.0 <= max(g[0], g[2]) <= 60.0 and min(g[0], g[2]) >= 6.0 and 4.0 <= g[1] <= 80.0 and _handlich(m):
            aus.append(m)
    aus.sort(key=lambda m: m["modell"])
    if len(aus) > anzahl:
        aus = [aus[int(round(i * (len(aus) - 1) / (anzahl - 1)))] for i in range(anzahl)]
    return aus


def zelt_modelle(katalog, anzahl=3) -> list:
    aus = [m for m in _modelle(katalog) if m.get("kategorie") == "zelt" and "/core_assets/" in m["modell"]
           and 4.0 <= max((m.get("groesse_m") or [0, 0, 0])[0], (m.get("groesse_m") or [0, 0, 0])[2]) <= 30.0
           and "distant" not in m["modell"]]
    aus.sort(key=lambda m: m["modell"])
    if len(aus) > anzahl:
        aus = [aus[int(round(i * (len(aus) - 1) / (anzahl - 1)))] for i in range(anzahl)]
    return aus


def _reihe(lage, strecke, modelle, anteil, von_m, schritt_m, seiten, belegung, versatz, gruppe, aid, key, farbe,
           zufall, nur_maske=None):
    """Objekte in Reihen hinter der Barriere (Vorderseite zur Strecke); ``anteil`` der Plätze wird belegt."""
    objekte, vorschau = [], []
    if not modelle or anteil <= 0:
        return objekte, vorschau
    k = max(1, int(round(schritt_m / 3.0)))
    for vz, aussen in seiten:
        for i in range(0, len(strecke.s), k):
            if nur_maske is not None and not nur_maske[strecke.idx[i]]:
                continue
            if zufall.random() > anteil:
                continue
            m = modelle[zufall.randrange(len(modelle))]
            breite, tiefe, mx, mz = _masse(m)
            n = strecke.nl[i] * vz
            vorn = strecke.pos[i] + n * (aussen[i] + von_m)
            mitte = vorn + n * (tiefe / 2.0)
            grad = (_winkel(-n[0], -n[1]) - _vorne(m)) % 360.0
            ox, oz = _drehen(mx, mz, grad)
            x, z = float(mitte[0] - ox), float(mitte[1] - oz)
            ecken = np.asarray(_grundriss(m, x, z, grad), float)
            pruef = np.vstack([ecken, ecken.mean(0)[None, :]])
            if (strecke.abstand(pruef)[0] < von_m * 0.6).any() or not _im_loch(pruef, versatz).all():
                continue
            r = float(m.get("radius_m") or max(breite, tiefe) / 2.0)
            c = ecken.mean(0)
            if not belegung.frei(float(c[0]), float(c[1]), r * 0.9):
                continue
            o = _objekt(m, x, z, grad, gruppe, aid, fundament=m.get("kategorie") == "gebaeude")
            belegung.add(float(c[0]), float(c[1]), r)
            objekte.append(o)
            vorschau.append(_vorschau_objekt(o, m, key, farbe))
    return objekte, vorschau


def ausstatten(lage, einstellungen, umgebung, katalog, versatz):
    thema = einstellungen.get("thema", "park")
    if thema not in THEMEN:
        raise ValueError("Unknown theme: %s" % thema)
    t = THEMEN[thema]
    gruppe = {"strasse": "Assistant: Street circuit", "park": "Assistant: Parkland", "wueste": "Assistant: Desert",
              "kueste": "Assistant: Coast"}[thema]
    index = {m["modell"]: m for m in _modelle(katalog)}
    belegung = _belegung_aus(umgebung, index)
    strecke = Strecke(lage)
    zufall = random.Random(int(einstellungen.get("seed", 1)))
    eintraege, vorschau, warnungen = [], {"polygone": [], "marken": [], "objekte": []}, []
    alle = []
    # Tribünen (C2)
    anzahl_tribuenen = int(round(float(einstellungen.get("tribuenen", 50)) / 100.0 * 6))
    tribuenen_liste = []
    if anzahl_tribuenen > 0:
        e, v, _k, w = tribuenen(lage, {"anzahl": anzahl_tribuenen, "familie": t["familie"]}, umgebung, katalog,
                                versatz, belegung=belegung, gruppe=gruppe, aid="kulisse", key_praefix="G")
        tribuenen_liste = [o for x in e for o in x["daten"].get("objekte", [])]
        if tribuenen_liste:
            eintraege.append({"key": "tribuenen", "aktiv": True, "status": "neu",
                              "werte": {"element": "tribuenen", "anzahl": len(tribuenen_liste)},
                              "daten": {"objekte": tribuenen_liste}})
            for p in v.get("polygone", []):
                vorschau["polygone"].append(dict(p, key="tribuenen"))
            for p in v.get("marken", []):
                vorschau["marken"].append(dict(p, key="tribuenen"))
        warnungen += w
        alle += tribuenen_liste
    # Gebäude in Reihen hinter der Barriere
    anteil = float(einstellungen.get("gebaeude", 40)) / 100.0
    gebaeude = gebaeude_modelle(katalog, t["gebaeude"])
    if anteil > 0 and gebaeude:
        objekte, v = _reihe(lage, strecke, gebaeude, anteil * 0.6, 20.0 if thema == "strasse" else 35.0, 45.0,
                            ((1.0, strecke.links), (-1.0, strecke.rechts)), belegung, versatz, gruppe, "kulisse",
                            "gebaeude", FARBEN["gebaeude"], zufall)
        if objekte:
            eintraege.append({"key": "gebaeude", "aktiv": True, "status": "neu",
                              "werte": {"element": "gebaeude", "anzahl": len(objekte),
                                        "modelle": len({o["modell"] for o in objekte})},
                              "daten": {"objekte": objekte}})
            vorschau["objekte"] += v
            alle += objekte
    # Zelte hinter den Garagen der Boxengasse
    anteil = float(einstellungen.get("zelte", 50)) / 100.0
    box = lage.qp.box
    if anteil > 0 and box:
        vz = 1.0 if box["seite"] == "links" else -1.0
        aussen = strecke.links if vz > 0 else strecke.rechts
        objekte, v = _reihe(lage, strecke, zelt_modelle(katalog), anteil, 10.0, 18.0, ((vz, aussen),), belegung,
                            versatz, gruppe, "kulisse", "zelte", FARBEN["zelte"], zufall,
                            nur_maske=lage.boxen_maske(box["seite"]))
        if objekte:
            eintraege.append({"key": "zelte", "aktiv": True, "status": "neu",
                              "werte": {"element": "zelte", "anzahl": len(objekte)}, "daten": {"objekte": objekte}})
            vorschau["objekte"] += v
            alle += objekte
    # Bäume (C4)
    dichte = float(einstellungen.get("baeume", 50)) / 100.0 * (60.0 if thema in ("park", "kueste") else 30.0)
    if dichte > 0:
        von, bis = t["abstand"]
        e, v, _k, w = wald(lage, {"von_m": von, "bis_m": bis, "dichte_ha": dichte, "art": t["baeume"],
                                  "sicht_frei": True, "seed": einstellungen.get("seed", 1)},
                           umgebung, katalog, versatz, belegung=belegung, tribuenen_liste=tribuenen_liste,
                           gruppe=gruppe, aid="kulisse", key="baeume")
        for x in e:
            x["werte"] = {"element": "baeume", "anzahl": x["werte"]["baeume"]}
            eintraege.append(x)
            alle += x["daten"]["objekte"]
        vorschau["objekte"] += v.get("objekte", [])
        warnungen += w
    if einstellungen.get("look"):
        look = {"werbung": t["werbung"]}
        if tribuenen_liste:
            look["zuschauer"] = "modell"
        if t["biom"]:
            look["biom"] = t["biom"]
        eintraege.append({"key": "look", "aktiv": True, "status": "neu", "werte": {"element": "look", **look},
                          "daten": {"look": look}})
    kennwerte = {"objekte": len(alle), "paket_mb": paket_mb(alle, index),
                 "modelle_strecke": len({o["modell"] for o in alle if _aus_strecke(index.get(o["modell"]) or {})}),
                 "tribuenen": len(tribuenen_liste)}
    return eintraege, vorschau, kennwerte, warnungen
