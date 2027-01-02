"""Start: python -m mapeditor [Projektordner oder Definitions-JSON]."""

import argparse
import sys


def main(argv=None):
    # Der Werkzeugkasten startet paket_tool selbst mit sys.executable + Skriptpfad.
    # Auch dieser Aufruf muss im eingefrorenen Interpreter zum CLI werden.
    from pathlib import Path
    cli_args = list(sys.argv[1:] if argv is None else argv)
    allowed = {"neue_strecke_tool.py", "paket_tool.py", "erp_tool.py", "strecke_tool.py", "injektor_tool.py"}
    if cli_args and (cli_args[0] == "--werkzeug-cli" or
                     (getattr(sys, "frozen", False) and Path(cli_args[0]).name in allowed)):
        from .adapter import toolkit_path, run_tool_cli
        if cli_args[0] == "--werkzeug-cli":
            cli_args.pop(0)
        root = toolkit_path(Path(cli_args[0]).parent if cli_args and Path(cli_args[0]).is_absolute() else None)
        if not cli_args or cli_args[0] not in allowed and Path(cli_args[0]).resolve().parent != root:
            raise ValueError("Only the bundled toolkit CLIs are allowed.")
        script = root / Path(cli_args[0]).name
        if script.name not in allowed:
            raise ValueError("Unknown toolkit CLI.")
        return run_tool_cli(root, script.name, cli_args[1:])
    if "--vorschau-arbeiter" in sys.argv:
        from .adapter import worker_main
        return worker_main()
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QMessageBox
    from .project import Project
    from .window import MainWindow

    parser = argparse.ArgumentParser(description="Mapeditor · design and check tracks", add_help=False)
    parser.add_argument("-h", "--help", action="help", help="show this help and exit")
    parser._positionals.title = "positional arguments"
    parser._optionals.title = "options"
    parser.add_argument("projekt", nargs="?", help="project folder, manifest or definition JSON")
    parser.add_argument("--sprache", choices=["en", "de", "ko"],
                        help="interface language for this start (en/de/ko); otherwise the saved choice (View → Language), "
                             "on the very first start the language of Windows, otherwise English")
    args = parser.parse_args(argv)
    # Absturz- und Fehlerprotokoll (2.12.2026): in der EXE gibt es keine Konsole, Fehler gingen sonst spurlos verloren
    from . import __version__, fehlerprotokoll
    fehlerprotokoll.einschalten(__version__)
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Mapeditor")
    app.setOrganizationName("Mapeditor")
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("mapeditor.ico"))))
    if sys.platform == "win32":
        try:   # eigene Taskleistengruppe mit eigenem Symbol (sonst Python-Symbol beim Start aus dem Quelltext)
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Mapeditor.Mapeditor")
        except (AttributeError, OSError):
            pass
    from . import ansicht
    from .i18n import setze_sprache, tr
    allererster = ansicht.first_start()
    erste_sprache = None if args.sprache else ansicht.first_language()     # nur beim allerersten Start
    if allererster:
        ansicht.prepare_first_start(__version__)
    setze_sprache(args.sprache or erste_sprache or ansicht.load_language())     # setzt auch QLocale (Zahlen, Eingabefelder)
    from . import spielordner
    spielordner.anwenden()          # gemerkter Spielordner → EGO_SPIELORDNER für alle Arbeitsprozesse
    start = args.projekt
    if not start and ansicht.load_state().get("letztes_projekt"):
        start = next((p for p in ansicht.recent_projects() if Path(p).exists()), None)
    try:
        project = Project.open(start) if start else Project()
        window = MainWindow(project)
    except (ValueError, OSError, TypeError, KeyError) as error:
        QMessageBox.critical(None, tr("Project could not be opened"), str(error))
        return 1
    window.restore_window()
    window.show()
    if erste_sprache not in (None, "en"):
        window.show_first_language()
    # Release Notes nach einem Update, dann (einmal am Tag) nach einer neuen Version suchen (aktualisierung_ui)
    # Davor: Arbeit anbieten, die ein Absturz oder Stromausfall liegen ließ (eine Frage nach der anderen)
    from PySide6.QtCore import QTimer
    from . import aktualisierung_ui

    def nach_dem_start():
        window.offer_lost_work()
        QTimer.singleShot(800, lambda: aktualisierung_ui.beim_start(window))
    QTimer.singleShot(0, nach_dem_start)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
