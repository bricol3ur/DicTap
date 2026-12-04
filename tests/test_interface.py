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

import numpy as np  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QLineEdit, QWidget  # noqa: E402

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

    def copy_text(self, text):
        self.copied = text

    def download_model(self, name):
        self.downloading = name

    def cancel_download(self):
        self.downloading = None

    def shutdown(self):
        self.shut_down = True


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

    # --- ligne de rappel (langue · modèle · micro)
    def test_summary_line_shows_language_model_and_mic(self):
        full = self.win.summary_btn._full
        self.assertTrue(full.startswith("Français · "), full)
        self.assertIn(self.settings[self.win.engine.active_model_key()], full)
        self.assertIn(full, self.win.summary_btn.accessibleName())

    def test_summary_line_follows_language_and_mic_changes(self):
        self.win.lang_combo.setCurrentIndex(
            self.win.lang_combo.findData("en"))
        self.assertTrue(self.win.summary_btn._full.startswith("Anglais · "))
        self.win._apply(mic_name="RODE NT-USB")
        self.assertTrue(self.win.summary_btn._full.endswith(" · RODE NT-USB"))

    def test_summary_line_is_a_button_that_opens_settings(self):
        self.assertTrue(self.win.summary_btn.isEnabled())
        self.assertNotEqual(self.win.summary_btn.focusPolicy(), Qt.NoFocus)
        self.assertIn("Réglages", self.win.summary_btn.accessibleDescription())

    def test_summary_opens_reglages_tab_even_if_another_was_last(self):
        d = self.win.settings_dialog
        d.tabs.setCurrentIndex(1)                         # dernier onglet visité : Statistiques
        with mock.patch.object(d, "exec") as run:
            self.win.summary_btn.click()                  # la ligne de rappel : toujours Réglages
            run.assert_called_once()
            self.assertEqual(d.tabs.currentIndex(), 0)
            d.tabs.setCurrentIndex(2)
            self.win.settings_btn.click()                 # le bouton : dernier onglet visité
            self.assertEqual(d.tabs.currentIndex(), 2)

    def test_settings_tab_order_follows_reading_order(self):
        d = self.win.settings_dialog
        d.set_shortcuts(self.win._hotkey_label)
        chain = d.update_tab_order()
        self.assertIs(chain[0], d.tabs.tabBar())
        self.assertIs(chain[-1], d.close_btn)              # « Fermer » en dernier
        self.assertGreater(len(chain), 10)                 # le contenu des onglets est dedans
        pos = {w: i for i, w in enumerate(chain)}
        self.assertLess(pos[self.win.mic_combo], pos[self.win.lang_combo])    # sens de lecture
        self.assertLess(pos[self.win.lang_combo], pos[self.win.stats_reset_btn])   # Réglages avant Statistiques
        self.assertLess(pos[self.win.stats_reset_btn], pos[d.shortcuts])           # puis Raccourcis
        self.assertEqual(len(chain), len(set(chain)))      # aucun doublon

    def test_shortcuts_rebuild_leaves_no_stale_copy_visible(self):
        d = self.win.settings_dialog
        d.set_shortcuts(self.win._hotkey_label)
        d.show()
        old = d._shortcuts_holder
        d.set_shortcuts(self.win._hotkey_label)            # sans repasser par la boucle d'événements
        self.assertIsNot(d._shortcuts_holder, old)
        self.assertIsNone(old.parentWidget())              # l'ancien bloc n'est plus dans l'onglet
        self.assertFalse(old.isVisible())
        page = d._shortcuts_holder.parentWidget()
        holders = [c for c in page.children()
                   if isinstance(c, QWidget) and c.isVisibleTo(page)]
        self.assertEqual(holders, [d._shortcuts_holder])   # une seule copie affichée
        d.hide()

    def test_download_row_progress_percentage_then_success_hides_after_10_s(self):
        self.win._start_download("tiny", "model_cpu")
        self.win._on_download_progress({"model": "tiny", "done_mb": 30, "total_mb": 75})
        for row in self.win.download_rows:
            self.assertEqual(row.pct.text(), "40 %")
            self.assertEqual(row.bar.value(), 40)
            self.assertIn("30 sur 75 Mo", row.text.text())
        self.win._on_download_end({"model": "tiny", "status": "done"})
        for row in self.win.download_rows:
            self.assertEqual(row.pct.text(), "100 %")
            self.assertIn("téléchargé", row.text.text())
            self.assertTrue(row.cancel.isHidden())
            self.assertTrue(row._hide_timer.isActive())
            self.assertEqual(row._hide_timer.interval(), 10_000)
            self.assertTrue(row.dismiss.isHidden())          # le succès n'a pas besoin de bouton
            row._hide_timer.timeout.emit()                   # les 10 s sont écoulées
            self.assertTrue(row.isHidden())

    def test_download_cancel_or_error_stays_until_dismissed(self):
        self.win.show()
        self.win._start_download("tiny", "model_cpu")
        self.win._on_download_end({"model": "tiny", "status": "error", "message": "réseau"})
        row = self.win.download_main_row
        self.assertFalse(row._hide_timer.isActive())         # pas de disparition automatique
        self.assertFalse(row.isHidden())
        self.assertFalse(row.dismiss.isHidden())
        row.dismiss.click()
        for r in self.win.download_rows:
            self.assertTrue(r.isHidden())

    def test_new_download_cancels_pending_auto_hide(self):
        self.win._start_download("tiny", "model_cpu")
        self.win._on_download_end({"model": "tiny", "status": "done"})
        self.win._start_download("base", "model_cpu")
        for row in self.win.download_rows:
            self.assertFalse(row._hide_timer.isActive())
            self.assertFalse(row.isHidden())

    def test_download_main_row_is_on_the_main_page(self):
        self.assertTrue(self.win.content.isAncestorOf(self.win.download_main_row))
        self.assertFalse(self.win.content.isAncestorOf(self.win.download_row))

    # --- zone de notification : fermer la fenêtre garde DicTap actif
    def _fake_tray(self):
        self.win._tray = mock.Mock()
        self.win._tray_pause = mock.Mock()

    def test_close_without_tray_quits(self):
        self.assertIsNone(self.win._tray)                 # écran simulé : pas de zone de notif
        self.assertFalse(self.win._hides_to_tray())

    def test_close_hides_to_tray_and_engine_keeps_running(self):
        self._fake_tray()
        self.win.show()
        self.win.close()
        self.assertTrue(self.win.isHidden())
        self.assertFalse(getattr(self.win.engine, "shut_down", False))
        self.win._tray.showMessage.assert_called_once()    # info la première fois seulement
        self.win.show()
        self.win.close()
        self.win._tray.showMessage.assert_called_once()

    def test_checkbox_off_means_close_quits(self):
        self._fake_tray()
        self.win.tray_check.setChecked(False)
        self.assertFalse(self.settings["close_to_tray"])
        self.assertFalse(self.win._hides_to_tray())

    def test_quit_really_quits(self):
        self._fake_tray()
        with mock.patch.object(interface.QApplication, "quit") as quit_app:
            self.win._quit_app()
        quit_app.assert_called_once()
        self.assertTrue(self.win.engine.shut_down)
        self.win._tray.hide.assert_called()

    def test_tray_settings_default_and_shortcut_listed(self):
        self.assertTrue(self.settings["close_to_tray"])
        rows = dict(interface.shortcut_rows("Verr Maj"))
        self.assertIn("Ctrl+Q", rows)

    def test_status_tooltip_follows_status_in_tray(self):
        self._fake_tray()
        self.win._set_status("ready", "Prêt", "indice")
        self.win._tray.setToolTip.assert_called_with("DicTap — Prêt")

    def test_summary_line_never_widens_the_page(self):
        self.win._apply(mic_name="Un micro au nom vraiment très très long " * 4)
        self.win.show()
        APP.processEvents()
        self.assertEqual(self.win.scroll.horizontalScrollBar().maximum(), 0)
        self.assertTrue(self.win.summary_btn.text().endswith("…"))

    def test_copy_button_uses_engine_not_qt_clipboard(self):
        self.dictate("10:00:00", "bonjour")
        with mock.patch.object(interface.QApplication, "clipboard") as qt_cb:
            self.win._copy_selected()
            qt_cb.assert_not_called()                 # Qt bloquait 5 à 12 s (mesuré)
        self.assertEqual(self.win.engine.copied, "bonjour")

    def test_copy_failure_is_reported(self):
        self.win._handle_event({"type": "copied", "ok": False})
        self.assertIn("Copie impossible", self.win.notice_label.text())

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

    # --- bouton « Vider l'historique »
    def test_clear_button_disabled_until_first_dictation(self):
        self.assertFalse(self.win.clear_btn.isEnabled())
        self.dictate("10:00:00", "bonjour")
        self.assertTrue(self.win.clear_btn.isEnabled())

    def test_clear_history_empties_table_and_detail(self):
        self.dictate("10:00:00", "un")
        self.dictate("10:00:05", "deux")
        self.win.clear_btn.click()
        APP.processEvents()
        self.assertEqual(self.win.history.rowCount(), 0)
        self.assertEqual(self.win.detail.toPlainText(), "")
        self.assertFalse(self.win.clear_btn.isEnabled())
        self.assertIsNone(self.win._selected_text())

    def test_clear_history_announces_and_does_not_touch_clipboard(self):
        self.dictate("10:00:00", "un")
        with mock.patch.object(self.win, "_announce") as announce,                 mock.patch.object(self.win.engine, "copy_text") as copy_text:
            self.win.clear_btn.click()
        announce.assert_called_once_with("Historique vidé")
        copy_text.assert_not_called()                  # le presse-papiers n'est pas touché

    def test_dictation_after_clear_works_and_reenables_button(self):
        self.dictate("10:00:00", "avant")
        self.win.clear_btn.click()
        self.dictate("10:01:00", "après")
        self.assertEqual(self.win.history.rowCount(), 1)
        self.assertEqual(self.win.detail.toPlainText(), "après")
        self.assertTrue(self.win.clear_btn.isEnabled())

    def test_clear_button_has_accessible_name_and_comes_before_copy(self):
        self.assertIn("Vider", self.win.clear_btn.accessibleName())
        layout = self.win.copy_btn.parentWidget().layout()
        idx = lambda w: next(i for i in range(layout.count())
                             if layout.itemAt(i).layout() and
                             layout.itemAt(i).layout().indexOf(w) >= 0)
        row = layout.itemAt(idx(self.win.copy_btn)).layout()
        self.assertLess(row.indexOf(self.win.clear_btn), row.indexOf(self.win.copy_btn))

    def test_clear_with_focus_on_button_moves_focus_to_table(self):
        self.win.show()
        self.dictate("10:00:00", "un")
        self.win.clear_btn.setFocus()
        APP.processEvents()
        if not self.win.clear_btn.hasFocus():
            self.skipTest("fenêtre non active dans cet environnement")
        self.win.clear_btn.click()
        APP.processEvents()
        self.assertTrue(self.win.history.hasFocus())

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


class LevelMeterTests(unittest.TestCase):
    """Égaliseur du micro : animation économe, qui s'arrête au repos."""

    def setUp(self):
        self.meter = interface.LevelMeter()
        self.meter.show()

    def tearDown(self):
        self.meter.close()

    def test_idle_timer_not_running(self):
        self.assertFalse(self.meter._timer.isActive())

    def test_bands_start_animation_then_it_stops_at_rest(self):
        self.meter.setBands([0.8] * interface.LevelMeter.BARS)
        self.assertTrue(self.meter._timer.isActive())
        for _ in range(3):
            self.meter._tick()
        self.assertGreater(self.meter._shown.max(), 0.5)         # monte vite
        self.meter.setBands([0.0] * interface.LevelMeter.BARS)
        for _ in range(400):
            self.meter._tick()
        self.assertFalse(self.meter._timer.isActive())            # plus rien à animer
        self.assertEqual(float(self.meter._shown.max()), 0.0)

    def test_falls_slower_than_it_rises(self):
        self.meter.setBands([1.0] * interface.LevelMeter.BARS)
        self.meter._tick()
        high = float(self.meter._shown[0])
        self.meter.setBands([0.0] * interface.LevelMeter.BARS)
        self.meter._tick()
        self.assertGreater(float(self.meter._shown[0]), 0.5 * high)

    def test_peak_marker_stays_above_bar_then_falls(self):
        self.meter.setBands([1.0] * interface.LevelMeter.BARS)
        for _ in range(3):
            self.meter._tick()
        self.meter.setBands([0.0] * interface.LevelMeter.BARS)
        for _ in range(5):
            self.meter._tick()
        self.assertGreater(float(self.meter._peak[0]), float(self.meter._shown[0]))

    def test_level_only_fallback_and_reset(self):
        self.meter.setValue(60)
        self.assertGreater(self.meter._target.max(), 0.3)
        self.assertEqual(self.meter.value(), 60)
        self.meter.reset()
        self.assertEqual(self.meter.value(), 0)
        self.assertEqual(float(self.meter._target.max()), 0.0)

    def test_wrong_band_count_ignored(self):
        self.meter.setBands([0.5, 0.5])
        self.assertEqual(float(self.meter._target.max()), 0.0)

    def test_paint_does_not_crash(self):
        self.meter.setBands(list(np.linspace(0, 1, interface.LevelMeter.BARS)))
        for _ in range(3):
            self.meter._tick()
        self.meter.grab()

    def test_decorative_for_screen_readers(self):
        self.assertEqual(self.meter.focusPolicy(), Qt.NoFocus)


class BandLevelsTests(unittest.TestCase):
    def test_length_range_and_silence(self):
        import audio
        quiet = audio.band_levels(np.zeros(audio.BLOCK_SIZE, dtype=np.float32))
        self.assertEqual(len(quiet), audio.BAND_COUNT)
        self.assertEqual(float(quiet.max()), 0.0)

    def test_tone_lights_the_right_band(self):
        import audio
        t = np.arange(audio.BLOCK_SIZE) / audio.SAMPLE_RATE
        for freq in (200.0, 1000.0, 4000.0):
            tone = (0.3 * np.sin(2 * np.pi * freq * t)).astype(np.float32)
            levels = audio.band_levels(tone)
            best = int(np.argmax(levels))
            lo, hi = audio._band_edges[best], audio._band_edges[best + 1]
            self.assertLessEqual(lo * 0.8, freq)
            self.assertGreaterEqual(hi * 1.25, freq)
            self.assertGreater(float(levels[best]), 0.5)
            self.assertLessEqual(float(levels.max()), 1.0)
