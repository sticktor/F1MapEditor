"""Unabhängige Teilaufgaben auf mehrere Kerne verteilen (26.10.2026).

Der Werkzeugkasten rechnet in reinem Python; ein Prozess nutzt nur einen Kern. Hier laufen unabhängige
Teilaufgaben (KI-Ressourcen, Verweise je Ressource) in Arbeitsprozessen und zstd-Kompression in Threads
(``zstandard`` gibt dabei die GIL frei). Ergebnisse kommen immer in Auftragsreihenfolge zurück, die
Ausgabe bleibt bitgleich zum Lauf in einem Prozess.

Steuerung: Umgebungsvariable ``EGO_PROZESSE`` (Zahl; ``1`` = alles in einem Prozess). Standard: alle
logischen Kerne, höchstens 61 (Grenze von Windows für Prozess-Pools). ``EGO_PARALLEL_ZEITEN=1`` schreibt je
Aufruf Wandzeit, Summe und längsten Auftrag nach stderr (Messung, siehe docs/bau_laufzeit.md).

Die Arbeitsgruppe kommt seit 22.12.2026 ohne ``ProcessPoolExecutor`` aus (Anwendermeldung „racing line never comes
to an end“, Mapeditor/docs/fahrlinie_haenger.md). Der gab jedem Prozess die gemeinsamen Daten (≈ 1 MB) über die
Start-Pipe mit. Starb oder hing einer beim Start, etwa weil der Speicher nicht reichte, schrieb der Elternprozess
endlos in eine volle Pipe, deren Leseende er selbst offen hielt. Jetzt meldet sich jeder Prozess erst, dann bekommt er
Daten und Aufträge: Wer nie bereit wird, hält niemanden auf, und was fehlt, rechnet der Elternprozess selbst.
Außerdem rechnet OpenBLAS in den Arbeitsprozessen mit einem Thread; sonst reserviert jeder Prozess Speicher für alle
Kerne (Fahrlinie auf 24 Kernen: 18,8 GB).

Arbeitsprozesse werden unter Windows neu gestartet. Sie führen das Hauptskript nicht erneut aus (beim Start ist
es verborgen, ``_hauptskript_verbergen``); die Arbeitsfunktionen stehen in Modulen. So laufen auch Skripte ohne
``if __name__ == "__main__":`` nicht 24-mal. Eingefrorene Programme (PyInstaller) rufen zu Beginn
``multiprocessing.freeze_support()`` auf.
"""

import contextlib
import functools
import importlib.machinery
import multiprocessing
import os
import pickle
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import connection
from multiprocessing.reduction import ForkingPickler

WINDOWS_GRENZE = 61
#: Ist so lange (s) kein einziger Arbeitsprozess bereit, rechnet der Elternprozess allein. Üblich sind 0,2–2 s, langsame
#: Rechner und Virenscanner brauchen länger. Laufende Aufträge haben keine Zeitgrenze.
START_GRENZE_S = 60.0
#: Rechenbibliotheken (numpy) in den Arbeitsprozessen mit einem Thread: ein Prozess je Kern genügt
BLAS_VARIABLEN = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")
_GEMEINSAM = None


def anzahl(auftraege=None) -> int:
    """Zahl der Arbeiter: ``EGO_PROZESSE`` bzw. alle Kerne, nie mehr als Aufträge."""
    try:
        n = int(os.environ.get("EGO_PROZESSE") or 0) or (os.cpu_count() or 1)
    except ValueError:
        n = os.cpu_count() or 1
    n = max(1, min(n, WINDOWS_GRENZE))
    if auftraege is not None:
        n = min(n, max(1, auftraege))
    return n


def gemeinsam():
    """Die an ``abbilden`` übergebenen gemeinsamen Daten (im Arbeitsprozess und beim seriellen Lauf)."""
    return _GEMEINSAM


def _start(daten):
    global _GEMEINSAM
    _GEMEINSAM = daten


def _mit_eltern_enden(eltern):
    eltern.join()
    os._exit(0)


class ArbeiterSpur(Exception):
    """Ursache (``__cause__``) einer Ausnahme aus einem Arbeitsprozess: der Aufrufstapel dort als Text."""


def _arbeiten(verbindung):
    """Arbeitsprozess: sich melden („da“), gemeinsame Daten laden („bereit“), dann Aufträge rechnen.

    Er endet mit dem Elternprozess: Wird der hart beendet (z. B. Abbruch einer Vorschau im Editor), blieben die
    Arbeiter sonst verwaist. Bei Speichermangel endet er ohne Antwort; den Auftrag rechnet dann der Elternprozess."""
    eltern = multiprocessing.parent_process()
    if eltern is not None:
        threading.Thread(target=_mit_eltern_enden, args=(eltern,), daemon=True).start()
    try:
        verbindung.send(("da", None, None))
        daten, _ = pickle.loads(verbindung.recv_bytes())     # mit der Funktion: ihr Modul lädt vor dem ersten Auftrag
        _start(daten)
        verbindung.send(("bereit", None, None))
        while True:
            nr, funktion, teil = pickle.loads(verbindung.recv_bytes())
            verbindung.send_bytes(_antwort(nr, funktion, teil))
    except (EOFError, OSError, MemoryError, KeyboardInterrupt):
        os._exit(1)


def _antwort(nr, funktion, teil):
    """Gepackte Antwort: „ergebnis“, „fehler“ (Ausnahme und Aufrufstapel) oder „selbst“, wenn sich die Ausnahme nicht
    übertragen lässt – dann rechnet der Elternprozess den Teil und bekommt sie im Original."""
    try:
        return ForkingPickler.dumps(("ergebnis", nr, [funktion(a) for a in teil]))
    except MemoryError:
        raise
    except Exception as fehler:  # noqa: BLE001  kommt unverändert beim Aufrufer an
        spur = traceback.format_exc()
        try:
            paket = ForkingPickler.dumps(("fehler", nr, (fehler, spur)))
            pickle.loads(paket)                              # manche Ausnahmen lassen sich packen, aber nicht laden
            return paket
        except Exception:  # noqa: BLE001
            return ForkingPickler.dumps(("selbst", nr, None))


@contextlib.contextmanager
def _hauptskript_verbergen():
    """Während Arbeitsprozesse starten: Hauptmodul als ``….__main__`` ausgeben. ``multiprocessing.spawn`` lädt
    es dann im Arbeitsprozess nicht (sonst liefe ein ungeschütztes Skript dort komplett noch einmal)."""
    haupt = sys.modules.get("__main__")
    if haupt is None or getattr(sys, "frozen", False):
        yield
        return
    alt = haupt.__dict__.get("__spec__")
    haupt.__spec__ = importlib.machinery.ModuleSpec("ego_parallel_hauptskript.__main__", None)
    try:
        yield
    finally:
        haupt.__spec__ = alt


@contextlib.contextmanager
def _arbeiter_umgebung():
    """Während Arbeitsprozesse starten: Umgebung mit einem BLAS-Thread, die sie erben. Der Elternprozess rechnet
    weiter wie bisher (sein numpy ist schon geladen)."""
    alt = {name: os.environ.get(name) for name in BLAS_VARIABLEN}
    os.environ.update(dict.fromkeys(BLAS_VARIABLEN, "1"))
    try:
        yield
    finally:
        for name, wert in alt.items():
            if wert is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = wert


def _gemessen(funktion, auftrag):
    t = time.perf_counter()
    return funktion(auftrag), time.perf_counter() - t


def _seriell(funktion, auftraege, daten):
    alt = _GEMEINSAM
    _start(daten)
    try:
        return [funktion(a) for a in auftraege]
    finally:
        _start(alt)


class _Arbeiter:
    """Ein Arbeitsprozess aus Sicht des Elternprozesses. ``zustand``: startet → laedt → frei ⇄ rechnet; am Ende tot."""

    def __init__(self):
        self.prozess = self.verbindung = self.teil = self.startfehler = None
        self.zustand, self.verworfen, self.schloss = "startet", False, threading.Lock()
        # eigener Thread: Process.start schreibt in die Start-Pipe und kann an einem gestorbenen Prozess hängen bleiben
        self.starter = threading.Thread(target=self._starten, daemon=True)
        self.starter.start()

    def _starten(self):
        try:
            verbindung, kind = multiprocessing.Pipe()
            try:
                prozess = multiprocessing.Process(target=_arbeiten, args=(kind,), daemon=True)
                prozess.start()
            finally:
                kind.close()
        except Exception as fehler:  # noqa: BLE001  z. B. OSError 1455 (Auslagerungsdatei zu klein), Virenschutz
            self.startfehler, self.zustand = fehler, "tot"
            return
        with self.schloss:
            self.prozess, self.verbindung = prozess, verbindung
            if self.verworfen:
                prozess.kill()

    def senden(self, paket) -> bool:
        try:
            self.verbindung.send_bytes(paket)
            return True
        except OSError:
            self.beenden()
            return False

    def empfangen(self):
        """Nachricht (Art, Nummer des Teils, Inhalt) oder None, wenn der Prozess gestorben ist."""
        try:
            return self.verbindung.recv()
        except Exception:  # noqa: BLE001  Pipe zu oder Antwort unlesbar: Teil wird im Elternprozess gerechnet
            self.beenden()
            return None

    def beenden(self):
        """Hart beenden; ein Arbeitsprozess hält nichts, was zu sichern wäre."""
        with self.schloss:
            self.verworfen, self.zustand = True, "tot"
            if self.prozess is not None:
                self.prozess.kill()


class Arbeitsgruppe:
    """Arbeitsprozesse für mehrere ``abbilden``-Aufrufe mit denselben gemeinsamen Daten (Start nur einmal).

    ``with Arbeitsgruppe(daten) as g: g.abbilden(funktion, auftraege)``. ``funktion`` steht auf Modulebene
    (der Arbeitsprozess importiert sie); ``daten`` gehen einmal je Arbeitsprozess hinüber und sind dort mit
    ``gemeinsam()`` lesbar, sie dürfen nicht verändert werden. Ausnahmen der Funktion kommen unverändert an.
    Ohne nutzbare Arbeitsprozesse (``EGO_PROZESSE=1``, schon im Arbeitsprozess, keiner wird bereit) läuft
    alles in diesem Prozess. Fällt einer unterwegs aus, rechnet dieser Prozess dessen Teil."""

    def __init__(self, daten=None, prozesse=None):
        self.daten, self.n = daten, min(prozesse or anzahl(), anzahl())
        self.arbeiter, self.paket, self.verteilt = [], None, False

    def __enter__(self):
        self.verteilt = self.n >= 2 and multiprocessing.parent_process() is None
        return self

    def __exit__(self, *exc):
        self._beenden()

    def _beenden(self):
        arbeiter, self.arbeiter, self.paket = self.arbeiter, [], None
        for a in arbeiter:
            a.beenden()
        frist = time.monotonic() + 5.0
        for a in arbeiter:
            if a.prozess is not None:
                a.prozess.join(max(0.0, frist - time.monotonic()))
                a.verbindung.close()

    @staticmethod
    def _melden(grund):
        print("Hinweis: Arbeitsprozesse nicht verfügbar (%s), rechne in einem Prozess." % grund, file=sys.stderr)

    def abbilden(self, funktion, auftraege, teile_je_prozess=8, aufwand=None, fortschritt=None):
        """Ergebnisliste in Auftragsreihenfolge. ``aufwand`` (je Auftrag eine Zahl): teure Aufträge zuerst
        verteilen, damit am Ende kein langer Auftrag allein läuft; die Ergebnisreihenfolge bleibt. ``fortschritt(anteil)``
        (0 bis 1) kommt in diesem Prozess, sobald ein Teil fertig ist (Mapeditor: Balken beim Einlesen des Katalogs)."""
        auftraege = list(auftraege)
        if aufwand is not None and self.verteilt:
            folge = sorted(range(len(auftraege)), key=lambda i: -aufwand[i])
            sortiert = self.abbilden(funktion, [auftraege[i] for i in folge], teile_je_prozess, fortschritt=fortschritt)
            ergebnisse = [None] * len(auftraege)
            for i, e in zip(folge, sortiert):
                ergebnisse[i] = e
            return ergebnisse
        if os.environ.get("EGO_PARALLEL_ZEITEN") == "1":
            t = time.perf_counter()
            paare = self._abbilden(functools.partial(_gemessen, funktion), auftraege, teile_je_prozess, fortschritt)
            dauer = [d for _, d in paare]
            print("Parallel %s: %d Aufträge, %d Prozesse, Wand %.2f s, Summe %.2f s, längster %.2f s"
                  % (funktion.__name__, len(auftraege), self.n if self.verteilt else 1, time.perf_counter() - t,
                     sum(dauer), max(dauer, default=0.0)), file=sys.stderr)
            return [e for e, _ in paare]
        return self._abbilden(funktion, auftraege, teile_je_prozess, fortschritt)

    def _abbilden(self, funktion, auftraege, teile_je_prozess, fortschritt=None):
        if not self.verteilt or len(auftraege) < 2:
            return _seriell(funktion, auftraege, self.daten)
        groesse = max(1, len(auftraege) // (self.n * teile_je_prozess))
        teile = [auftraege[i:i + groesse] for i in range(0, len(auftraege), groesse)]
        try:
            with _hauptskript_verbergen(), _arbeiter_umgebung():
                try:
                    ergebnisse = self._verteilen(funktion, teile, fortschritt)
                finally:
                    # Umgebung und Hauptskript erst zurücksetzen, wenn alle Starts abgesetzt sind. Ein Start, der an
                    # einem gestorbenen Prozess hängt, hält hier höchstens 2 s auf
                    frist = time.monotonic() + 2.0
                    for a in self.arbeiter:
                        a.starter.join(max(0.0, frist - time.monotonic()))
        except BaseException:
            self._beenden()                          # angefangene Aufträge nicht weiterrechnen
            raise
        return [e for liste in ergebnisse for e in liste]

    def _verteilen(self, funktion, teile, fortschritt=None):
        """Ergebnisliste je Teil. Einen Teil bekommt nur, wer frei ist. Den Teil eines ausgefallenen Arbeiters und
        alles, wofür keiner bereit wird, rechnet am Ende dieser Prozess. Wirft wie der serielle Lauf die Ausnahme des
        vordersten Auftrags; Teile dahinter werden nicht mehr ausgegeben."""
        if self.paket is None:
            self.paket = ForkingPickler.dumps((self.daten, funktion))
        while len(self.arbeiter) < min(self.n, len(teile)):      # ausgefallene zählen mit, kein neuer Versuch
            self.arbeiter.append(_Arbeiter())
        ergebnisse, naechster, grenze, ausnahme = {}, 0, len(teile), None
        zuletzt_aktiv = time.monotonic()
        while True:
            for a in self.arbeiter:
                if a.zustand == "frei" and naechster < grenze and a.senden(
                        ForkingPickler.dumps((naechster, funktion, teile[naechster]))):
                    a.teil, a.zustand, naechster = naechster, "rechnet", naechster + 1
            rechnend = [a for a in self.arbeiter if a.zustand == "rechnet" and a.teil < grenze]
            if rechnend:
                zuletzt_aktiv = time.monotonic()
            elif naechster >= grenze or not self._noch_warten(zuletzt_aktiv):
                break
            for a in self._mit_nachricht():
                art, nr, inhalt = a.empfangen() or ("tot", None, None)
                if art == "da":
                    a.zustand = "laedt"
                    a.senden(self.paket)
                elif art in ("bereit", "selbst"):
                    a.zustand = "frei"
                elif art == "ergebnis":
                    ergebnisse[nr], a.zustand = inhalt, "frei"
                    if fortschritt is not None:
                        fortschritt(len(ergebnisse) / len(teile))
                elif art == "fehler":
                    a.zustand = "frei"
                    if nr < grenze:
                        grenze, (ausnahme, spur) = nr, inhalt
                        ausnahme.__cause__ = ArbeiterSpur("\n" + spur)
        for i in range(grenze):
            if i not in ergebnisse:
                ergebnisse[i] = _seriell(funktion, teile[i], self.daten)
        if ausnahme is not None:
            raise ausnahme
        return [ergebnisse[i] for i in range(len(teile))]

    def _noch_warten(self, zuletzt_aktiv):
        """Kein Arbeiter rechnet, aber es gibt Arbeit: noch auf startende warten? Sonst Hinweis, und auch die
        folgenden Aufrufe dieser Gruppe laufen in diesem Prozess."""
        startend = [a for a in self.arbeiter if a.zustand in ("startet", "laedt", "frei")]
        if startend and time.monotonic() - zuletzt_aktiv < START_GRENZE_S:
            return True
        self._melden("keiner in %.0f s bereit" % START_GRENZE_S if startend else
                     next((a.startfehler for a in self.arbeiter if a.startfehler), "alle beendet"))
        self.verteilt = False
        return False

    def _mit_nachricht(self):
        """Wartet kurz und gibt die Arbeiter zurück, die etwas geschickt haben oder deren Pipe zu ist. Vor dem „da“
        meldet die Pipe das Ende eines Prozesses nicht zuverlässig, deshalb werden startende einzeln geprüft."""
        startend = [a for a in self.arbeiter if a.zustand == "startet"]
        pipes = {a.verbindung: a for a in self.arbeiter if a.zustand != "tot" and a.verbindung is not None}
        pause = 0.02 if any(a.verbindung is None for a in startend) else 0.2 if startend else 5.0
        if not pipes:
            time.sleep(pause)
            return []
        bereit = connection.wait(list(pipes), pause)
        for a in startend:
            if a.verbindung in pipes and a.verbindung not in bereit and not a.prozess.is_alive():
                a.beenden()
        return [pipes[v] for v in bereit]


def abbilden(funktion, auftraege, daten=None, prozesse=None, aufwand=None, fortschritt=None):
    """``funktion(auftrag)`` für alle Aufträge in Arbeitsprozessen (einmalige ``Arbeitsgruppe``);
    Ergebnisliste in Auftragsreihenfolge."""
    auftraege = list(auftraege)
    with Arbeitsgruppe(daten, min(prozesse or anzahl(), anzahl(len(auftraege)))) as gruppe:
        return gruppe.abbilden(funktion, auftraege, aufwand=aufwand, fortschritt=fortschritt)


def prozess_kennung(_=None) -> int:
    """Prozessnummer des Arbeiters (für Selbsttests, z. B. im Rauchtest der EXE)."""
    return os.getpid()


def threads(funktion, auftraege):
    """``funktion(auftrag)`` in Threads (für Arbeit, die die GIL freigibt, z. B. zstd); Reihenfolge bleibt."""
    auftraege = list(auftraege)
    n = anzahl(len(auftraege))
    if n < 2:
        return [funktion(a) for a in auftraege]
    with ThreadPoolExecutor(n) as pool:
        return list(pool.map(funktion, auftraege))
