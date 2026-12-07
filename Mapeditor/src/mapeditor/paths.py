"""Schreibziele vor jeder Editor-Mutation prüfen (auch aufgelöste Verknüpfungen)."""

import os
from pathlib import Path
import sys
import tempfile

from .i18n import tr


def writable_path(value):
    path = Path(value).expanduser().resolve()
    parts = [p.casefold() for p in path.parts]
    if any(parts[i:i + 3] == ["steamapps", "common", "f1 25"] for i in range(len(parts))):
        raise ValueError(tr("The game folder is write-protected. Choose your own output folder."))
    protected = [(Path.home() / "Downloads").resolve(),
                 Path(__file__).resolve().parents[2] / "dist" / "Mapeditor"]
    if getattr(sys, "frozen", False):
        protected.append(Path(sys.executable).resolve().parent)
    for root in protected:
        if path == root or root in path.parents:
            raise ValueError(tr("Write-protected folder: {root}. Please save outside it.", root=root))
    return path


def werkzeug_arbeitsordner():
    """Beschreibbarer Arbeitsordner für Werkzeugaufrufe ohne eigenen Bauordner (LOCALAPPDATA/Mapeditor/werkzeug)."""
    basis = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    return writable_path(Path(basis) / "Mapeditor" / "werkzeug")
