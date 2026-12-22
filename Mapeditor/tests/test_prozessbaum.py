"""Hintergrundprozesse des Editors: Abbruch beendet den ganzen Prozessbaum, Hinweise zerstören die Antwort nicht.

Anwendermeldung zu 1.2.0 (docs/fahrlinie_haenger.md): Jede Layoutänderung bricht den laufenden Fahrlinienlauf ab; dabei
blieben Arbeitsprozesse mit je rund 0,8 GB übrig."""

import json
import os
import sys

import pytest
from PySide6.QtTest import QTest

from mapeditor import adapter
from mapeditor.adapter import ProcessJob
from test_adapter import wait_until

KIND = """import pathlib,sys,time
p=pathlib.Path(sys.argv[1])
while True:
    p.write_text(str(time.time_ns()))
    time.sleep(.02)
"""
nur_windows = pytest.mark.skipif(os.name != "nt", reason="Prozessgruppen gibt es nur unter Windows")


def eltern(tmp_path, danach):
    """Prozess, der ein Kind mit Lebenszeichen startet und dann ``danach`` ausführt."""
    kind, leben, skript = tmp_path / "kind.py", tmp_path / "leben", tmp_path / "eltern.py"
    kind.write_text(KIND, encoding="utf-8")
    skript.write_text("import pathlib,subprocess,sys,time\n"
                      "subprocess.Popen([sys.executable,'-B',sys.argv[1],sys.argv[2]],stdout=subprocess.DEVNULL,"
                      "stderr=subprocess.DEVNULL)\n"
                      "while not pathlib.Path(sys.argv[2]).exists(): time.sleep(.01)\n" + danach, encoding="utf-8")
    return [sys.executable, "-B", str(skript), str(kind), str(leben)], leben


def steht_still(datei):
    QTest.qWait(100)
    stand = datei.read_bytes()
    QTest.qWait(200)
    return datei.read_bytes() == stand


@nur_windows
def test_abbruch_beendet_auch_kindprozesse(app, tmp_path):
    befehl, leben = eltern(tmp_path, "time.sleep(30)\n")
    job, done = ProcessJob(), []
    job.done.connect(lambda code, text: done.append(code))
    job.start(befehl)
    wait_until(leben.exists)
    job.cancel()
    wait_until(lambda: bool(done))
    assert done == [-2]
    assert steht_still(leben)


@nur_windows
def test_ende_laesst_keine_kindprozesse_uebrig(app, tmp_path):
    befehl, leben = eltern(tmp_path, "print('fertig')\n")
    job, done = ProcessJob(), []
    job.done.connect(lambda code, text: done.append((code, text.strip())))
    job.start(befehl)
    wait_until(lambda: bool(done))
    assert done == [(0, "fertig")]
    assert steht_still(leben)


@nur_windows
def test_fremde_programme_bleiben_ausserhalb(app):
    """Swofty startet das Spiel; es darf nicht mit dem Launcher enden."""
    job, done = ProcessJob(), []
    job.done.connect(lambda code, text: done.append(code))
    job.start([os.environ["COMSPEC"], "/c", "echo", "x"])
    wait_until(lambda: bool(done))
    assert done == [0] and job.group is None


def test_hinweise_auf_stderr_lassen_die_antwort_lesbar(app, tmp_path, monkeypatch):
    skript = tmp_path / "arbeiter.py"
    skript.write_text("import json,sys\nprint('Hinweis: Arbeitsprozesse nicht verfügbar',file=sys.stderr,flush=True)\n"
                      "sys.stdout.write(json.dumps({'ok':1}))\n", encoding="utf-8")
    befehl = [sys.executable, "-B", str(skript)]
    monkeypatch.setattr(adapter, "worker_command", lambda: befehl)
    job, done = ProcessJob(), []
    job.done.connect(lambda code, text: done.append((code, text)))
    job.start(befehl)
    wait_until(lambda: bool(done))
    assert done[0][0] == 0 and json.loads(done[0][1]) == {"ok": 1}
    assert "Arbeitsprozesse nicht verfügbar" in job.diagnose


def test_absturz_des_arbeiters_nennt_die_ursache(app, tmp_path, monkeypatch):
    skript = tmp_path / "arbeiter.py"
    skript.write_text("raise SystemExit('Speicher reicht nicht')\n", encoding="utf-8")
    befehl = [sys.executable, "-B", str(skript)]
    monkeypatch.setattr(adapter, "worker_command", lambda: befehl)
    job, done = ProcessJob(), []
    job.done.connect(lambda code, text: done.append((code, text)))
    job.start(befehl)
    wait_until(lambda: bool(done))
    assert done[0][0] == 1 and "Speicher reicht nicht" in done[0][1]
