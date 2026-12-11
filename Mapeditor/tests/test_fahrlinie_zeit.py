"""Fahrlinienlauf mit Zeitgrenze (Forum 11.12.2026: „calculating without finishing, even left it for 2 hours“).

Der Hinweis zeigt die Laufzeit; nach ``ANALYSE_GRENZE_S`` bricht der Editor ab, meldet es, schreibt einen Eintrag ins
Fehlerprotokoll und startet denselben Stand nicht von selbst neu (erst nach einer Änderung oder mit „Check“)."""

from PySide6.QtWidgets import QApplication

from conftest import EXAMPLES
from mapeditor import window as fenster
from mapeditor.project import Project
from mapeditor.window import MainWindow


def test_fahrlinie_bricht_nach_der_grenze_ab(app, example_preview, monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))            # Fehlerprotokoll in den Testordner
    w = MainWindow(Project.open(EXAMPLES / "teststrecke.json"), auto_preview=False)
    try:
        w.install_preview(example_preview)
        w.check_cache.clear()
        w.request_analysis()
        assert w.analysis_job is not None and w.analysis_uhr.isActive()
        monkeypatch.setattr(fenster, "ANALYSE_GRENZE_S", 0)
        w._analysis_tick()
        QApplication.processEvents()
        assert w.analysis_job is None and not w.analysis_uhr.isActive()
        assert "0" in w.map.analysis_note                                  # „… nach 0 Minuten abgebrochen“
        assert w._analysis_abgebrochen == w.current_key()
        w.request_analysis()                                               # gleicher Stand: kein Neustart von selbst
        assert w.analysis_job is None
        log = (tmp_path / "Mapeditor" / "protokoll" / "fehler.log").read_text(encoding="utf-8")
        assert "abgebrochen" in log and "Punkte" in log
        w.request_analysis(force=True)                                     # „Check“ startet ihn wieder
        assert w.analysis_job is not None
    finally:
        w._stop_analysis()
        w.document.undo.setClean()
        w.close()
