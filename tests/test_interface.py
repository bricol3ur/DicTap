"""
Tests de l'interface (sans écran : plateforme Qt « offscreen », faux moteur,
aucun micro, GPU, hook ni réseau).
Lancer :  .venv\\Scripts\\python.exe -m unittest discover -s tests -v
"""

import os
import queue
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QLineEdit  # noqa: E402

import interface  # noqa: E402
from settings import Settings  # noqa: E402

APP = QApplication.instance() or QApplication([])


class FakeStats:
    def snapshot(self):
        return {"words": 0, "dictations": 0, "wpm": 0, "speech_min": 0,
                "streak_current": 0, "streak_best": 0, "configs": [], "days": []}


class FakeEngine:
    """Juste ce que la fenêtre principale lit à la construction."""

    def __init__(self, settings=None):
        self.events = queue.Queue()
        self.stats = FakeStats()
        self.settings = settings

    def set_config(self, **changes):
        self.settings.update(**changes)

    def active_model_key(self):
        return "model_gpu"

    def model_info(self, name):
        return {"size_mb": 100, "measured": True, "cached": True}

    def shutdown(self):
        pass


class HistorySelectionTests(unittest.TestCase):
    """Palier A : chaque nouvelle dictée est sélectionnée, visible et affichée."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = Settings(os.path.join(self.tmp.name, "config.json"))
        patches = [mock.patch.object(interface.audio, "default_input_name", return_value=None),
                   mock.patch.object(interface.audio, "list_input_devices", return_value=[])]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.win = interface.MainWindow(FakeEngine(self.settings), self.settings,
                                        os.path.join(self.tmp.name, "dictap.log"))

    def tearDown(self):
        self.win.close()
        self.win.deleteLater()
        APP.processEvents()
        self.tmp.cleanup()

    # --- outils
    def dictate(self, when, text):
        self.win._handle_event({"type": "transcript", "time": when, "text": text})
        APP.processEvents()

    def selected_rows(self):
        return [i.row() for i in self.win.history.selectionModel().selectedRows()]

    def row_text(self, row):
        return self.win.history.item(row, 1).data(Qt.UserRole)

    # --- tests
    def test_new_dictation_replaces_old_selection(self):
        self.dictate("15:24:00", "premier")
        self.dictate("15:25:24", "deuxième")
        self.win.history.selectRow(1)                 # l'utilisateur choisit « premier »
        APP.processEvents()
        self.assertEqual(self.win.detail.toPlainText(), "premier")

        self.dictate("15:26:28", "nouvelle dictée")
        self.assertEqual(self.selected_rows(), [0])
        self.assertEqual(self.row_text(0), "nouvelle dictée")
        self.assertEqual(self.win.detail.toPlainText(), "nouvelle dictée")
        self.assertEqual(self.win.history.currentRow(), 0)

    def test_first_dictation_without_selection(self):
        self.dictate("10:00:00", "bonjour")
        self.assertEqual(self.selected_rows(), [0])
        self.assertEqual(self.win.detail.toPlainText(), "bonjour")

    def test_full_history_keeps_newest_selected(self):
        size = self.settings["history_size"]
        for i in range(size + 5):
            self.dictate(f"10:00:{i:02d}", f"dictée {i}")
        self.assertEqual(self.win.history.rowCount(), size)
        self.assertEqual(self.selected_rows(), [0])
        self.assertEqual(self.win.detail.toPlainText(), f"dictée {size + 4}")

    def test_multiline_text_shown_in_full(self):
        self.dictate("11:00:00", "ligne un\nligne deux")
        self.assertEqual(self.win.detail.toPlainText(), "ligne un\nligne deux")

    def test_no_focus_steal_and_no_raise(self):
        self.win.show()
        other = QLineEdit()                           # « l'application active »
        other.show()
        other.activateWindow()
        other.setFocus()
        APP.processEvents()
        focus_before, active_before = APP.focusWidget(), APP.activeWindow()

        spies = {name: mock.MagicMock() for name in ("activateWindow", "raise_", "setFocus")}
        with mock.patch.object(self.win, "activateWindow", spies["activateWindow"]), \
                mock.patch.object(self.win, "raise_", spies["raise_"]), \
                mock.patch.object(self.win.history, "setFocus", spies["setFocus"]):
            self.dictate("12:00:00", "texte")

        for name, spy in spies.items():
            self.assertFalse(spy.called, f"{name} ne doit jamais être appelé")
        self.assertIs(APP.focusWidget(), focus_before)
        self.assertIs(APP.activeWindow(), active_before)
        self.assertFalse(self.win.isActiveWindow())
        self.assertEqual(self.selected_rows(), [0])  # la sélection a bien suivi
        other.close()

    def test_no_announcement_in_background(self):
        with mock.patch.object(self.win, "isActiveWindow", return_value=False), \
                mock.patch.object(self.win, "_announce") as announce:
            self.dictate("13:00:00", "texte")
        self.assertNotIn(mock.call("Texte collé"), announce.call_args_list)

    def test_announcement_when_active(self):
        with mock.patch.object(self.win, "isActiveWindow", return_value=True), \
                mock.patch.object(self.win, "_announce") as announce:
            self.dictate("13:00:00", "texte")
        announce.assert_any_call("Texte collé")

    # --- palier A2 : case « Ajouter un espace entre deux dictées »
    def test_space_checkbox_checked_by_default(self):
        self.assertTrue(self.win.space_check.isChecked())
        self.assertEqual(self.win.space_check.accessibleName(),
                         "Ajouter un espace entre deux dictées")

    def test_space_checkbox_saves_setting(self):
        self.win.space_check.setChecked(False)
        APP.processEvents()
        self.assertFalse(self.settings["space_between_dictations"])
        reloaded = Settings(self.settings.path)
        reloaded.load()
        self.assertFalse(reloaded["space_between_dictations"])


if __name__ == "__main__":
    unittest.main()
