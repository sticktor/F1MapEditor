"""Absturz- und Fehlerprotokoll (2.12.2026): jede Sitzung hinterlässt eine Spur – Start/Ende, Python-Fehler aus Slots,
nativer Absturz mit Python-Stapel. Geprüft in eigenen Prozessen (der Testprozess selbst bleibt unberührt)."""

import os
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"

VORSPANN = """
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from mapeditor import fehlerprotokoll
fehlerprotokoll.einschalten("9.9.9")
"""


def lauf(tmp_path, code):
    env = dict(os.environ, LOCALAPPDATA=str(tmp_path), PYTHONPATH=str(SRC), QT_QPA_PLATFORM="offscreen")
    env.pop("PYTHONFAULTHANDLER", None)
    r = subprocess.run([sys.executable, "-c", VORSPANN + code], env=env, capture_output=True, timeout=60)
    ordner = tmp_path / "Mapeditor" / "protokoll"
    lesen = lambda name: (ordner / name).read_text(encoding="utf-8") if (ordner / name).exists() else ""   # noqa: E731
    return r, lesen("absturz.log"), lesen("fehler.log")


def test_normales_ende_und_fehler_aus_einem_slot(tmp_path):
    r, absturz, fehler = lauf(tmp_path, """
from PySide6.QtCore import QCoreApplication, QTimer
app = QCoreApplication([])
def kaputt():
    raise ValueError("Fehler im Slot 42")
QTimer.singleShot(10, kaputt)
QTimer.singleShot(100, app.quit)
app.exec()
""")
    assert r.returncode == 0, r.stderr
    assert "=== Start" in absturz and "Mapeditor 9.9.9" in absturz and "=== Ende" in absturz
    assert "Unbehandelter Python-Fehler" in fehler and "ValueError: Fehler im Slot 42" in fehler and "kaputt" in fehler


def test_nativer_absturz_hinterlaesst_den_stapel(tmp_path):
    r, absturz, _ = lauf(tmp_path, """
import faulthandler
def tief_drinnen():
    faulthandler._sigsegv()
tief_drinnen()
""")
    assert r.returncode != 0
    assert "=== Start" in absturz and "=== Ende" not in absturz
    assert "tief_drinnen" in absturz and ("access violation" in absturz or "Segmentation fault" in absturz)


def test_protokoll_bleibt_klein(tmp_path):
    ordner = tmp_path / "Mapeditor" / "protokoll"
    ordner.mkdir(parents=True)
    (ordner / "fehler.log").write_bytes(b"x" * 1_200_000)
    r, _, fehler = lauf(tmp_path, "pass\n")
    assert r.returncode == 0 and (ordner / "fehler.log").stat().st_size <= 600_000
