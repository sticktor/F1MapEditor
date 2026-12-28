"""Übergänge der Querneigung so lang wie nötig (27.12.2026, ``ergebnisse/ki_schnelle_kurven.md``, Vermutung des Nutzers).

Bis dahin kippte die Fahrbahn an jeder Grenze eines geneigten Abschnitts auf festen 40 m, linear und mit einem Knick an beiden Enden. Auf einem Oval mit
12 Grad hoben bei 300 km/h in jeder Kurveneinfahrt Räder ab, in 8 von 21 alle vier zugleich (gemessene Radlasten, ``TEspakete/umkehren/radlast.py``), und die KI
flog ab.

``sanft`` ersetzt Übergänge, die ein Auto am Fahrbahnrand stärker stoßen als jede Spielstrecke (``GRENZE``), durch eine S-Kurve ausreichender Länge
(``ZIEL``). Die volle Neigung liegt weiter dort an, wo sie vorher anlag; der Übergang beginnt früher und endet später, auf den Geraden. Alle anderen
Übergänge bleiben Bit für Bit gleich."""

import numpy as np

#: Senkrechte Beschleunigung am Fahrbahnrand (m/s²), ab der ein Übergang ersetzt wird. Spielstrecken (12 geprüft, gleiche Glättung): höchstens 3–8
GRENZE = 8.0
#: Senkrechte Beschleunigung, für die der neue Übergang ausgelegt ist; die großen Übergänge der Spielstrecken liegen bei höchstens 3–4
ZIEL = 4.0
#: Glättung (Standardabweichung, m) beim Beurteilen: so grob liegen die KI-Tore, an denen die Spielstrecken gemessen sind
GLAETTUNG_M = 5.0
#: Tempo aus der Krümmung: Querkraft A0 + A1·v² (m/s²), Bremsen, Beschleunigen (m/s²), Höchsttempo (m/s)
A0, A1, BREMSEN, GAS, V_MAX = 18.4, 0.00564, 35.0, 9.0, 92.0
#: Kleinere Änderungen (Grad) zählen nicht als Übergang
MIN_GRAD = 1.0


def tempo(kappa, ds) -> np.ndarray:
    """Geschätztes Tempo (m/s) je Station einer geschlossenen Strecke mit der Krümmung ``kappa`` (1/m) im Abstand ``ds``."""
    k = np.abs(np.asarray(kappa, float))
    v2 = np.minimum(np.where(k > A1 + 1e-6, A0 / np.maximum(k - A1, 1e-6), V_MAX ** 2), V_MAX ** 2).tolist()
    n, b, g = len(v2), 2.0 * BREMSEN * ds, 2.0 * GAS * ds
    for _ in range(2):
        for i in range(n - 1, -1, -1):
            v2[i] = min(v2[i], v2[(i + 1) % n] + b)
        for i in range(n):
            v2[i] = min(v2[i], v2[i - 1] + g)
    return np.sqrt(np.array(v2))


def wirkung(bank, v, halbe_breite, ds) -> np.ndarray:
    """Senkrechte Beschleunigung (m/s²) je Station, die ein Auto am Fahrbahnrand durch den Wechsel der Querneigung erfährt.

    Die Breite geht erst nach dem Ableiten ein: Eine Fahrbahn, die nur breiter wird, hebt kein Auto an."""
    h = np.tan(np.asarray(bank, float))
    r = max(int(round(4 * GLAETTUNG_M / ds)), 1)
    g = np.exp(-0.5 * (np.arange(-r, r + 1) * ds / GLAETTUNG_M) ** 2)
    n = len(h)
    h = np.convolve(h[np.arange(-r, n + r) % n], g / g.sum(), "valid")
    return np.asarray(v, float) ** 2 * halbe_breite * (np.roll(h, -1) - 2.0 * h + np.roll(h, 1)) / ds ** 2


def _uebergaenge(bank):
    """[(Anfang, Länge, Änderung)] aller Strecken, auf denen die Neigung gleichsinnig wächst oder fällt (Stationen, ringförmig)."""
    n = len(bank)
    d = np.roll(bank, -1) - bank
    z = np.where(np.abs(d) > 1e-9, np.sign(d), 0.0)
    if not z.any() or (z == z[0]).all():
        return []
    start = int(np.flatnonzero(z != np.roll(z, 1))[0])
    grenzen = np.flatnonzero(np.roll(z, -start) != np.roll(np.roll(z, -start), 1))
    aus = []
    for i, e in zip(grenzen, np.r_[grenzen[1:], n]):
        a = int(start + i) % n
        if z[a]:
            aus.append((a, int(e - i), float(d[np.arange(a, a + e - i) % n].sum())))
    return aus


def sanft(bank, kappa, halbe_breite, ds, grenze: float = GRENZE, ziel: float = ZIEL):
    """Neue Querneigung (rad) und Bericht [{von_s, bis_s, laenge_alt_m, laenge_m, grad, kmh, wirkung_alt, wirkung}] der ersetzten Übergänge."""
    bank = np.asarray(bank, float)
    n = len(bank)
    breit = np.broadcast_to(np.asarray(halbe_breite, float), (n,))
    # Schnell fertig, wenn selbst Höchsttempo nirgends über die Grenze kommt (der Editor rechnet bei jeder Mausbewegung neu)
    if n < 16 or not np.ptp(bank) or float(np.abs(wirkung(bank, V_MAX, breit, ds)).max()) <= grenze:
        return bank, []
    alle = [r for r in _uebergaenge(bank) if abs(np.degrees(r[2])) >= MIN_GRAD]
    if not alle:
        return bank, []
    v = tempo(kappa, ds)
    stoss = np.abs(wirkung(bank, v, breit, ds))
    rand = int(round(2 * GLAETTUNG_M / ds))
    neu, ersetzt = bank.copy(), []
    for q, (a, m, _d) in enumerate(alle):
        e = a + m
        nah = np.arange(a - rand, e + rand + 1) % n
        if float(stoss[nah].max()) <= grenze:
            continue
        b0, b1 = float(bank[a % n]), float(bank[e % n])
        vor_, nach_ = alle[q - 1], alle[(q + 1) % len(alle)]
        frei_vor = (a - vor_[0] - vor_[1]) % n if len(alle) > 1 else n - m              # Stationen bis zum Nachbarübergang
        frei_nach = (nach_[0] - e) % n if len(alle) > 1 else n - m
        hub = float(breit[nah].max()) * abs(np.tan(b1) - np.tan(b0))
        for _ in range(3):                                                             # weiter vorn ist das Auto schneller: Länge nachziehen
            vm = float(v[nah].max())
            mehr = max(int(np.ceil(vm * np.sqrt(4.0 * hub / ziel) / ds)) - m, 0)
            if b0 * b1 < 0:                                                            # Seitenwechsel: beide Enden sind geneigt
                vor, nach = min(mehr // 2, frei_vor // 4), min(mehr - mehr // 2, frei_nach // 4)
            elif abs(b1) > abs(b0):
                vor, nach = min(mehr, frei_vor // 2), 0
            else:
                vor, nach = 0, min(mehr, frei_nach // 2)
            nah = np.arange(a - vor, e + nach + 1) % n
        u = np.arange(len(nah)) / (len(nah) - 1)
        neu[nah] = b0 + (b1 - b0) * np.where(u < 0.5, 2.0 * u ** 2, 1.0 - 2.0 * (1.0 - u) ** 2)
        ersetzt.append((a, m, nah, vm, b1 - b0))
    danach = np.abs(wirkung(neu, v, breit, ds))
    return neu, [{"von_s": round(float(nah[0] * ds), 1), "bis_s": round(float(nah[-1] * ds), 1), "laenge_alt_m": round(m * ds, 1),
                  "laenge_m": round((len(nah) - 1) * ds, 1), "grad": round(float(np.degrees(d)), 1), "kmh": int(round(vm * 3.6)),
                  "wirkung_alt": round(float(stoss[np.arange(a - rand, a + m + rand + 1) % n].max()), 1),
                  "wirkung": round(float(danach[np.r_[nah, (nah[0] - np.arange(rand)) % n, (nah[-1] + np.arange(rand)) % n]].max()), 1)}
                 for a, m, nah, vm, d in ersetzt]
