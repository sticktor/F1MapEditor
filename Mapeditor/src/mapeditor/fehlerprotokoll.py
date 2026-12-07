"""Fehler- und Absturzprotokoll (2.12.2026, nach einem Absturz ohne jede Spur): ``%LOCALAPPDATA%\\Mapeditor\\protokoll``.

* ``absturz.log``: je Sitzung eine Startzeile (Zeit, Version, Prozess, EXE oder Quelltext) und beim normalen Beenden
  eine Endzeile. Bei einem nativen Absturz (Zugriffsverletzung in Qt o. Ä.) schreibt ``faulthandler`` den Python-Stapel
  aller Threads dazu. Start ohne Ende und ohne Stapel heißt: der Prozess wurde von außen beendet.
* ``fehler.log``: unbehandelte Python-Fehler mit Traceback – auch aus Slots und Ereignis-Handlern (PySide meldet sie über
  ``sys.excepthook``) und aus Threads – sowie kritische Qt-Meldungen. In der EXE gibt es keine Konsole, ohne dieses
  Protokoll gingen sie verloren.

Beide Dateien bleiben unter 1 MB (beim Start wird die ältere Hälfte abgeschnitten). Nur der Editor selbst schreibt
hierher, nicht seine Arbeitsprozesse.
"""

from __future__ import annotations

import atexit
import datetime
import faulthandler
import os
import sys
import threading
import traceback
from pathlib import Path

GRENZE = 1_000_000
_absturz = None          # offen halten: faulthandler schreibt beim Absturz in diese Datei


def ordner() -> Path:
    basis = os.environ.get("LOCALAPPDATA") or str(Path.home())
    pfad = Path(basis) / "Mapeditor" / "protokoll"
    pfad.mkdir(parents=True, exist_ok=True)
    return pfad


def _jetzt():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _kuerzen(pfad: Path, grenze=GRENZE):
    try:
        if pfad.stat().st_size > grenze:
            pfad.write_bytes(pfad.read_bytes()[-(grenze // 2):])
    except OSError:
        pass


def schreiben(text: str):
    """Einen Eintrag mit Zeitstempel an ``fehler.log`` hängen (nie selbst eine Ausnahme werfen)."""
    try:
        with open(ordner() / "fehler.log", "a", encoding="utf-8") as datei:
            datei.write(f"\n[{_jetzt()}] {text.rstrip()}\n")
    except OSError:
        pass


def _python_fehler(art, wert, tb, alt):
    schreiben("Unbehandelter Python-Fehler:\n" + "".join(traceback.format_exception(art, wert, tb)))
    if alt is not None and sys.stderr is not None:       # Konsole (Quelltext): wie bisher auch ausgeben
        try:
            alt(art, wert, tb)
        except Exception:  # noqa: BLE001
            pass


def _qt_meldungen():
    """Kritische und fatale Qt-Meldungen mitschreiben; alles wird wie bisher auf der Konsole ausgegeben."""
    try:
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler
    except ImportError:
        return

    def handler(art, kontext, text):
        if art in (QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            schreiben(f"Qt ({art.name}): {text}")
        if sys.stderr is not None:
            try:
                sys.stderr.write(text + "\n")
            except Exception:  # noqa: BLE001
                pass
    qInstallMessageHandler(handler)


def einschalten(version: str = "") -> Path | None:
    """Protokoll für diese Editor-Sitzung einschalten; gibt den Protokollordner zurück (None, wenn er fehlt)."""
    global _absturz
    try:
        pfad = ordner()
    except OSError:
        return None
    for name in ("absturz.log", "fehler.log"):
        _kuerzen(pfad / name)
    art = "EXE" if getattr(sys, "frozen", False) else "Quelltext"
    try:
        _absturz = open(pfad / "absturz.log", "a", encoding="utf-8")
        _absturz.write(f"\n=== Start {_jetzt()} · Mapeditor {version} · PID {os.getpid()} · {art}\n")
        _absturz.flush()
        faulthandler.enable(file=_absturz, all_threads=True)
    except OSError:
        _absturz = None
    alt = sys.excepthook
    sys.excepthook = lambda a, w, t: _python_fehler(a, w, t, alt)
    threading.excepthook = lambda args: schreiben(
        f"Fehler im Thread {getattr(args.thread, 'name', '?')}:\n"
        + "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
    _qt_meldungen()
    atexit.register(_ende)
    return pfad


def _ende():
    if _absturz is not None and not _absturz.closed:
        try:
            _absturz.write(f"=== Ende {_jetzt()} · normal beendet\n")
            _absturz.flush()
        except OSError:
            pass
