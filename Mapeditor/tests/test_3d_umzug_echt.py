"""3D-Ansicht zwischen Bereich „3D“ und eigenem Fenster mit echter Grafik (2.1.2027).

Die übrigen Tests laufen ohne Bildschirm, dort zeichnet Qt Quick 3D nichts, und genau beim Zeichnen stürzte es ab (zweiter Erstnutzer-Test,
Befund 1). Dieser Test startet den Editor auf einem eigenen, unsichtbaren Windows-Desktop mit Direct3D; auf dem Bildschirm ist nichts zu sehen."""
import os
import sys
from pathlib import Path

import pytest

HIER = Path(__file__).resolve().parent
pytestmark = pytest.mark.skipif(sys.platform != "win32" or not (HIER / "fernbedienung" / "aufsicht.py").is_file(),
                                reason="braucht Windows und tests/fernbedienung")


def umzug(quelle, arbeit, sekunden=150):
    """(Rückgabewert, Protokoll) des Ablaufs ``umzug_3d.py`` mit dem Editor aus ``quelle``."""
    sys.path.insert(0, str(HIER / "fernbedienung"))
    try:
        import aufsicht
    finally:
        sys.path.pop(0)
    from test_ansicht3d import _oval_szene
    _oval_szene(arbeit)
    name = f"MapeditorUmzug{os.getpid()}"
    desktop = aufsicht.desktop_anlegen(name)
    prozess, _pid = aufsicht.starten([sys.executable, "-B", "-X", "utf8", HIER / "fernbedienung" / "umzug_3d.py", quelle, arbeit], arbeit, name)
    code = aufsicht.warten(prozess, sekunden)
    del desktop
    return code, (arbeit / "umzug.txt").read_text(encoding="utf-8", errors="replace") if (arbeit / "umzug.txt").exists() else ""


def test_3d_ansicht_wechselt_den_ort_ohne_absturz(tmp_path):
    pytest.importorskip("PySide6.QtQuick3D")
    code, text = umzug(HIER.parent / "src", tmp_path)
    assert code == 0 and text.rstrip().endswith("fertig"), text[-3000:]
