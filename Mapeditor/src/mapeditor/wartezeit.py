"""Restzeit langer Hintergrundläufe (zweiter Erstnutzer-Test, Befund 12: Fahrlinie und Katalog liefen über eine Minute ohne Anzeige).

Der Katalog meldet seinen Anteil selbst (``adapter.FORTSCHRITT``). Die Fahrlinie kann das nicht, sie wird aus den letzten Läufen auf diesem
Rechner geschätzt: gemerkt wird die Dauer je Kilometer Strecke.
"""

from __future__ import annotations

import math

from .i18n import tr

#: Gewicht des neuesten Laufs in der gemerkten Dauer
GEWICHT = 0.6


def uhr(sekunden) -> str:
    """„0:07“, „1:23“."""
    minuten, rest = divmod(max(0, int(round(float(sekunden)))), 60)
    return f"{minuten}:{rest:02d}"


def _speicher():
    from .ansicht import settings
    return settings()


def merken(name, dauer_s, umfang):
    """Dauer eines fertigen Laufs merken; ``umfang`` ist die Bezugsgröße (Kilometer)."""
    if dauer_s <= 0 or umfang <= 0:
        return
    neu, alt = float(dauer_s) / float(umfang), _je_einheit(name)
    _speicher().setValue(f"dauer/{name}", neu if alt is None else GEWICHT * neu + (1 - GEWICHT) * alt)


def _je_einheit(name):
    try:
        wert = float(_speicher().value(f"dauer/{name}"))
    except (TypeError, ValueError):
        return None
    return wert if math.isfinite(wert) and wert > 0 else None


def schaetzen(name, umfang):
    """Erwartete Gesamtdauer in Sekunden oder None, solange noch kein Lauf gemerkt ist."""
    je = _je_einheit(name)
    return je * float(umfang) if je is not None and umfang > 0 else None


def anteil(dauer_s, gesamt_s) -> float:
    """Füllung des Balkens (0 bis 1): bis 90 % nach der Schätzung, danach immer langsamer, voll erst am Ende."""
    a = float(dauer_s) / max(float(gesamt_s), 1e-6)
    return a if a <= 0.9 else 0.9 + 0.09 * (1.0 - math.exp(-(a - 0.9) / 0.4))


def zusatz(dauer_s, gesamt_s) -> str:
    """Zusatz hinter „Calculating racing line …“: Restzeit, sonst die verstrichene Zeit."""
    if gesamt_s is None:
        return tr("{zeit} (usually 10 to 50 seconds)", zeit=uhr(dauer_s)) if dauer_s < 50 else uhr(dauer_s)
    rest = gesamt_s - dauer_s
    if rest >= 3:
        return tr("about {zeit} left", zeit=uhr(5 * math.ceil(rest / 5.0) if rest > 10 else math.ceil(rest)))
    return tr("almost done") if rest > -max(5.0, 0.25 * gesamt_s) else tr("{zeit}, longer than last time", zeit=uhr(dauer_s))
