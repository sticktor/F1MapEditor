"""Lange Aufgaben eines Arbeitsprozesses mit Wartefenster (23.12.2026, Import aus Assetto Corsa).

``run_task`` blockiert bis zur Antwort. Das ist bei ein, zwei Sekunden in Ordnung; das Entpacken eines Archivs und die Übernahme
einer Kulisse dauern aber bis zu Minuten, und Windows zeigte dann „keine Rückmeldung“. ``ausfuehren`` rechnet in einem
Thread, das Fenster zeigt Text und verstrichene Zeit und lässt sich abbrechen.
"""

from __future__ import annotations

import threading
import time

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtWidgets import QProgressDialog

from .i18n import tr
from .ux import zahl

#: Kürzere Aufgaben zeigen kein Fenster (ms)
ANZEIGE_AB_MS = 700


def ausfuehren(parent, titel, text, aufgabe):
    """``aufgabe(abbruch)`` in einem Thread ausführen und solange warten; ``abbruch`` ist ein ``threading.Event``.

    Rückgabe: das Ergebnis; Ausnahmen der Aufgabe kommen beim Aufrufer an (nach *Cancel* ``adapter.Abgebrochen``)."""
    abbruch, ergebnis = threading.Event(), {}

    def lauf():
        try:
            ergebnis["wert"] = aufgabe(abbruch)
        except BaseException as fehler:          # noqa: BLE001  kommt unten beim Aufrufer an
            ergebnis["fehler"] = fehler

    faden = threading.Thread(target=lauf, daemon=True)
    fenster = QProgressDialog(text, tr("Cancel"), 0, 0, parent)
    fenster.setWindowTitle(titel)
    fenster.setWindowModality(Qt.WindowModal if parent is not None else Qt.ApplicationModal)
    fenster.setMinimumDuration(ANZEIGE_AB_MS)
    fenster.setMinimumWidth(420)
    fenster.setAutoClose(False)
    fenster.setAutoReset(False)
    fenster.canceled.connect(abbruch.set)
    schleife, start = QEventLoop(), time.monotonic()

    def nachsehen():
        if not faden.is_alive():
            schleife.quit()
            return
        sekunden = int(time.monotonic() - start)
        if abbruch.is_set():
            fenster.setLabelText(tr("Cancelling …"))
        elif sekunden >= 2:
            fenster.setLabelText(text + "\n" + tr("{sekunden} s", sekunden=zahl(sekunden, 0)))
        fenster.setValue(0)                     # hält die Anzeige am Leben und zeigt das Fenster nach ANZEIGE_AB_MS

    uhr = QTimer()
    uhr.timeout.connect(nachsehen)
    uhr.start(150)
    faden.start()
    try:
        schleife.exec()
    finally:
        uhr.stop()
        fenster.canceled.disconnect()
        fenster.close()
        fenster.deleteLater()
    faden.join()
    if "fehler" in ergebnis:
        raise ergebnis["fehler"]
    return ergebnis["wert"]
