"""Kurvenanfang und -ende der KI (``corner_start_lines``, ``corner_end_lines``) wie bei den Spielstrecken (26.12.2026).

Gemessen an 318 Kurven der 28 Spielstrecken (``ergebnisse/ki_schnelle_kurven.md``):

- Eine Kurve beginnt, wo das Einlenken anfängt: Der Radius ist dort im Median 9- bis 13-mal so groß wie an der engsten Stelle, bis zur ersten
  Bremslinie sind es 49–66 m und mindestens drei, im Median fünf Tore.
- Ende und nächster Anfang liegen nie auf demselben Tor, und jede Kurve hat mindestens eine Bremslinie.

Die KI rechnet die Querkraft beim Bremsen erst ab dem Kurvenanfang ein (83 Bremsvorgänge: Mit dieser Annahme streut das Bremsgesetz 9 statt
11 %). Der Generator setzt den Anfang erst dort, wo die Fahrbahn selbst schon stark gekrümmt ist, im Median 13–36 m zu spät: Die KI bremste dort
zu spät und wurde weit. ``anfaenge_setzen`` läuft, wenn Kurven und Bremslinien feststehen, und verschiebt nur Kurvenlinien.

``boxenkurven_verknuepfen`` setzt ``pair_id``: In allen 33 Paaren der Spielstrecken verlaufen die beiden Kurven nebeneinander (dieselbe Kurve, einmal auf
der Strecke, einmal in der Boxenein- oder -ausfahrt). Bis zum 26.12.2026 zeigte unsere Ausfahrtskurve auf die erste Kurve hinter der Einmündung.
"""

import numpy as np

#: Das Einlenken beginnt, wo die Krümmung in Kurvenrichtung diesen Anteil der stärksten erreicht
EINLENKEN_ANTEIL = 0.25
#: Folgen zwei Kurven derselben Richtung aufeinander, beginnt die zweite an der schwächsten Krümmung dazwischen: Sinkt sie rückwärts unter SENKE der
#: stärksten und nimmt um WIEDER_ENGER wieder zu, gehört das zur Kurve davor. Die KI richtet ihr Tempo nach der engsten Stelle der ganzen Kurve
#: (LongBoy 3.631 m, 26.12.2026: 116 statt 137 km/h). Von 318 Kurven der Spielstrecken ist nur eine vor der Bremslinie enger als danach
SENKE, WIEDER_ENGER = 0.9, 0.05
#: So viele Tore liegen mindestens zwischen Kurvenanfang und erster Bremslinie (10-%-Quantil der Spielstrecken)
MIN_TORE_VOR_BREMSLINIE = 3
#: … und so viele zwischen der letzten Bremslinie und dem Kurvenende, auch wenn gleich die nächste Kurve folgt (5-%-Quantil: 3–4)
MIN_TORE_NACH_BREMSLINIE = 3
#: So weit wird höchstens zurückgegangen (m; 90 % der Spielstrecken bleiben darunter)
HOECHSTENS_M = 160.0


#: Zwei Kurven verlaufen nebeneinander, wenn sie sich auf diesem Anteil der kürzeren überdecken
NEBENEINANDER_ANTEIL = 0.5


def _haupttore(ai):
    tore = sorted((g for g in ai["gates"] if "pit" not in g["name"]), key=lambda g: int(g["id"]))
    P = np.array([g["position"] for g in tore], float)[:, [0, 2]]
    vor, nach = np.roll(P, 1, 0) - P, np.roll(P, -1, 0) - P
    k = -2.0 * (vor[:, 0] * nach[:, 1] - vor[:, 1] * nach[:, 0]) / np.maximum(
        np.hypot(*vor.T) * np.hypot(*nach.T) * np.hypot(*(vor - nach).T), 1e-9)
    k = (np.roll(k, 1) + 2.0 * k + np.roll(k, -1)) / 4.0
    return [int(g["id"]) for g in tore], k, np.hypot(*nach.T)


def anfaenge_setzen(ai, nur=None) -> dict:
    """Verschiebt die Kurvenanfänge der Hauptroute zum Beginn des Einlenkens und trennt Ende und nächsten Anfang um ein Tor.
    ``nur``: Tornummern der Anfänge, die verschoben werden dürfen (umgebautes Original: nur seine neuen Kurven), None: alle.
    Rückgabe fürs Protokoll: Zahl der Kurven, verschobene Anfänge und Enden, größter Weg (m)."""
    ids, k, weg = _haupttore(ai)
    n, nr = len(ids), {g: i for i, g in enumerate(ids)}
    starts = sorted((l for l in ai.get("corner_start_lines", []) if int(l["gate_id"]) in nr), key=lambda l: nr[int(l["gate_id"])])
    enden = [l for l in ai.get("corner_end_lines", []) if int(l["gate_id"]) in nr]
    brems = sorted(nr[int(l["gate_id"])] for l in ai.get("brake_lines", []) if int(l["gate_id"]) in nr)
    aus = {"kurven": len(starts), "anfaenge": 0, "enden": 0, "groesster_weg_m": 0.0}
    if not starts or len(enden) != len(starts):
        return aus
    kurven, frei = [], list(enden)
    for l in starts:                                       # Ende: das nächste nach dem Anfang, nie dasselbe Tor
        a = nr[int(l["gate_id"])]
        e = min(frei, key=lambda x: (nr[int(x["gate_id"])] - a - 1) % n)
        frei.remove(e)
        lang = (nr[int(e["gate_id"])] - a) % n
        innen = [(a + j) % n for j in range(lang + 1)]
        linien = [i for i in innen if i in brems]
        kurven.append({"start": l, "ende": e, "a": a, "e": a + lang, "b": [a + (i - a) % n for i in linien],
                       "darf": nur is None or ids[a] in nur})
    seite = [np.sign(sum(k[j % n] for j in range(kv["a"], kv["e"] + 1))) for kv in kurven]
    for i, kv in enumerate(kurven if len(kurven) > 1 else []):       # Bremslinie auf dem gemeinsamen Tor zweier Kurven: gehört nur zu einer
        nach, um = kurven[(i + 1) % len(kurven)], n if i + 1 == len(kurven) else 0
        for t in sorted(set(kv["b"]) & {b + um for b in nach["b"]}):
            zur_naechsten = len(kv["b"]) > 1 and (len(nach["b"]) == 1 or np.sign(k[t % n]) == seite[(i + 1) % len(kurven)] != seite[i])
            if zur_naechsten:
                kv["b"].remove(t)
            else:
                nach["b"].remove(t - um)
    def enger(kv, von):                                    # Stück vor der ersten Bremslinie enger als die Kurve selbst?
        return bool(kv["b"]) and max((abs(k[i % n]) for i in range(von, kv["b"][0])), default=0.0) > (1.0 + WIEDER_ENGER) * kv["stark"]
    for i, kv in enumerate(kurven):                        # Beginn des Einlenkens, zurück von der ersten Bremslinie
        b = kv["b"][0] if kv["b"] else kv["a"] + int(np.argmax([abs(k[j % n]) for j in range(kv["a"], kv["e"] + 1)]))
        richtung = np.sign(k[b % n]) or 1.0
        stark = max(k[j % n] * richtung for j in range(b, min(b + 5, kv["e"]) + 1))
        j, tief, strecke, davor = b, b, 0.0, False
        while strecke < HOECHSTENS_M and k[(j - 1) % n] * richtung > EINLENKEN_ANTEIL * stark:
            j -= 1
            strecke += weg[j % n]
            if k[j % n] * richtung <= k[tief % n] * richtung:
                tief = j
            elif k[tief % n] * richtung < SENKE * stark and k[j % n] * richtung > k[tief % n] * richtung + WIEDER_ENGER * stark:
                davor = True                               # das ist schon die Kurve davor
                break
        anfang = tief if davor else j - 1 if strecke < HOECHSTENS_M else j
        kv["stark"], kv["neu"] = stark, min(kv["a"], anfang)
        if davor and enger(kv, kv["neu"]):
            kv["neu"] = anfang                             # der bisherige Anfang liegt noch in der Kurve davor
        if kv["b"] and not enger(kv, b - MIN_TORE_VOR_BREMSLINIE):
            kv["neu"] = min(kv["neu"], b - MIN_TORE_VOR_BREMSLINIE)
        if not kv["darf"]:
            kv["neu"] = kv["a"]
    for i, kv in enumerate(kurven):                        # nicht in die Kurve davor hinein: deren Ende rückt vor, bis hinter ihre letzte Linie
        davor = kurven[i - 1]
        um = n if i == 0 else 0
        e = davor["e"] - um
        frueh = (davor["b"][-1] if davor["b"] else davor["a"]) - um
        frueh += min(MIN_TORE_NACH_BREMSLINIE, max((kv["b"][0] - 2 if kv["b"] else kv["e"] - 1) - frueh, 1))      # Platz für die eigene Kurve
        if len(kurven) > 1 and kv["darf"] and kv["neu"] <= e + 1:
            while enger(kv, kv["neu"]) and kv["neu"] < kv["b"][0] - 1:
                kv["neu"] += 1                             # der engere Ausgang der Kurve davor gehört zu ihr
            if davor["darf"] and kv["neu"] > e + 1:
                e = kv["neu"] - 1
                davor["e"] = e + um
        if len(kurven) > 1 and kv["neu"] <= e and (kv["darf"] or davor["darf"]):
            e_neu = max(min(e, kv["neu"] - 1), min(frueh, e)) if davor["darf"] else e
            if kv["darf"]:
                kv["neu"] = max(kv["neu"], e_neu + 1)
            davor["e"] = e_neu + um
    for kv in kurven:
        b = kv["b"][0] if kv["b"] else kv["e"]
        neu = min(kv["neu"], b)                            # nie hinter der ersten Bremslinie
        if neu != kv["a"]:
            aus["anfaenge"] += 1
            aus["groesster_weg_m"] = max(aus["groesster_weg_m"], float(sum(weg[j % n] for j in range(min(neu, kv["a"]), max(neu, kv["a"])))))
            kv["start"]["gate_id"] = ids[neu % n]
        if ids[kv["e"] % n] != int(kv["ende"]["gate_id"]):
            aus["enden"] += 1
            kv["ende"]["gate_id"] = ids[kv["e"] % n]
    aus["groesster_weg_m"] = round(aus["groesster_weg_m"], 1)
    return aus


def nebeneinander(ai) -> list:
    """Kurven der Boxenroute und Hauptkurven, die sich überdecken: [(Eintrag Boxenkurve, Eintrag Hauptkurve, Anteil der kürzeren)]."""
    ids, _k, _weg = _haupttore(ai)
    n, nr = len(ids), {g: i for i, g in enumerate(ids)}
    ort = {int(g["id"]): np.asarray(g["position"], float)[[0, 2]] for g in ai["gates"]}
    P = np.array([ort[g] for g in ids])
    neben = lambda g: int(np.argmin(np.hypot(*(P - ort[g]).T)))                                  # noqa: E731
    starts, enden = ai.get("corner_start_lines", []), ai.get("corner_end_lines", [])
    haupt_enden = [nr[int(l["gate_id"])] for l in enden if int(l["gate_id"]) in nr]
    box_enden = sorted(int(l["gate_id"]) for l in enden if int(l["gate_id"]) not in nr)
    haupt = []
    for l in starts:
        if int(l["gate_id"]) in nr and haupt_enden:
            a = nr[int(l["gate_id"])]
            haupt.append((l, a, a + min((e - a - 1) % n + 1 for e in haupt_enden)))
    aus = []
    for l in starts:
        g = int(l["gate_id"])
        e = next((x for x in box_enden if x > g), None)
        if g in nr or e is None:
            continue
        u = neben(g)
        v = u + (neben(e) - u) % n
        for h, a, b in haupt:
            gemeinsam = max(min(v, b + d) - max(u, a + d) for d in (-n, 0, n))
            if gemeinsam > 0:
                aus.append((l, h, gemeinsam / max(min(v - u, b - a), 1)))
    return aus


def boxenkurven_verknuepfen(ai) -> list:
    """``pair_id`` in beiden Richtungen für die erste und letzte Boxenkurve (Ein- und Ausfahrt), wenn eine Hauptkurve daneben verläuft.
    Rückgabe: [(Tor Box, Tor Haupt)]."""
    for l in ai.get("corner_start_lines", []):
        l.pop("pair_id", None)
    paare, alle = [], nebeneinander(ai)
    boxenroute = {int(g["id"]) for g in ai["gates"] if "pit" in g["name"]}
    kurven = [int(l["gate_id"]) for l in ai.get("corner_start_lines", []) if int(l["gate_id"]) in boxenroute]
    for box, haupt, anteil in sorted(alle, key=lambda x: -x[2]):
        if anteil >= NEBENEINANDER_ANTEIL and int(box["gate_id"]) in (min(kurven), max(kurven)) and "pair_id" not in haupt \
                and "pair_id" not in box:
            box["pair_id"], haupt["pair_id"] = int(haupt["gate_id"]), int(box["gate_id"])
            paare.append((int(box["gate_id"]), int(haupt["gate_id"])))
    return paare
