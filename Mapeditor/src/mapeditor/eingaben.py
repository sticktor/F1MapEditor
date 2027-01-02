"""Auswahllisten, Zahlenfelder und Regler, die das Mausrad nicht im Vorbeirollen verstellt (2.1.2027).

Qt ändert eine Auswahlliste oder ein Zahlenfeld, sobald man das Rad darüber dreht, auch ohne Klick. Wer die rechte Spalte rollte, machte so aus
Gras eine Wüste, ohne es zu merken (zweiter Erstnutzer-Test, Befund 4). Hier rollt das Rad die Spalte weiter: Eine Auswahlliste ändert es nie
(die aufgeklappte Liste rollt wie gewohnt), Zahlenfelder und Regler nur, wenn man sie vorher angeklickt hat.

Die Klassen heißen wie die von Qt, damit ein Modul nur den Import tauscht. Oberflächen nehmen sie immer von hier, außer für Leisten, die nicht rollen
(Regler der 3D-Ansicht).
"""

from PySide6 import QtWidgets
from PySide6.QtCore import Qt


class QComboBox(QtWidgets.QComboBox):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setFocusPolicy(Qt.StrongFocus)          # sonst nähme schon das Rad den Fokus

    def wheelEvent(self, event):
        event.ignore()                               # geht an die Spalte darunter


class _RadNachKlick:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setFocusPolicy(Qt.StrongFocus)

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class QSpinBox(_RadNachKlick, QtWidgets.QSpinBox):
    pass


class QDoubleSpinBox(_RadNachKlick, QtWidgets.QDoubleSpinBox):
    pass


class QSlider(_RadNachKlick, QtWidgets.QSlider):
    pass
