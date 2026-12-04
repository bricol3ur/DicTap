"""Touche de clavier dessinée (keycap.py) et son intégration à la fenêtre principale."""

import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import interface  # noqa: E402
import keycap  # noqa: E402
from settings import Settings  # noqa: E402
from tests.test_interface import FakeEngine  # noqa: E402

APP = QApplication.instance() or QApplication([])


class KeyCapDrawingTests(unittest.TestCase):
    def setUp(self):
        self.font = QFont("Segoe UI")
        self.font.setPointSize(13)

    def test_wider_name_gives_wider_key_and_minimum_is_not_tiny(self):
        small = keycap.inline_size(self.font, "F")
        wide = keycap.inline_size(self.font, "Ctrl droite")
        self.assertGreater(wide.width(), small.width())
        self.assertGreaterEqual(small.width(), small.height() * 0.9)   # jamais plus étroite que haute

    def test_very_long_name_is_elided_in_drawing(self):
        shown, *_ = keycap.inline_geometry(self.font, "Une touche au nom absurdement long " * 3)
        self.assertTrue(shown.endswith("…"))

    def test_pixmap_is_hidpi_and_img_html_is_well_formed(self):
        pm, size = keycap.keycap_pixmap(self.font, "Verr Maj", dpr=2.0)
        self.assertEqual(pm.devicePixelRatio(), 2.0)
        self.assertEqual(pm.width(), size.width() * 2)
        name = 'A"B<'
        tag = keycap.keycap_img_html(self.font, name, 1.0)
        expected = keycap.inline_size(self.font, name)
        self.assertTrue(tag.startswith('<img src="data:image/png;base64,'))
        self.assertIn(f'width="{expected.width()}" height="{expected.height()}"', tag)
        self.assertIn('alt="A&quot;B&lt;"', tag)                       # texte alternatif échappé

    def test_key_is_bigger_than_inline_outline_and_grows_with_name(self):
        self.assertGreater(keycap.KeycapWidget("Verr Maj").sizeHint().height(),
                           keycap.inline_size(self.font, "Verr Maj").height())
        self.assertGreater(keycap.KeycapWidget("Ctrl droite").sizeHint().width(),
                           keycap.KeycapWidget("F").sizeHint().width())

    def test_very_long_key_name_stays_a_reasonable_width(self):
        wide = keycap.KeycapWidget("Une touche au nom absurdement long " * 3).sizeHint().width()
        self.assertLess(wide, keycap.MAX_TEXT_PX + 80)

    def test_led_lights_up_when_pressed(self):
        key = keycap.KeycapWidget("Verr Maj")
        key.show()
        APP.processEvents()
        def brightest(img):                       # le point le plus clair de la zone de la LED
            return max(img.pixelColor(x, y).lightness() for x in range(20, 32) for y in range(22, 38))
        centre = brightest
        off = centre(key.grab().toImage())
        key.set_pressed(True, animate=False)
        APP.processEvents()
        self.assertGreater(centre(key.grab().toImage()), off + 100)   # LED blanche allumée
        key.close()

    def test_pressed_key_looks_different_from_released_key(self):
        key = keycap.KeycapWidget("Verr Maj")
        key.show()
        APP.processEvents()
        released = key.grab().toImage()
        with mock.patch.object(keycap, "reduce_motion", return_value=True):
            key.set_pressed(True)
        APP.processEvents()
        pressed = key.grab().toImage()
        self.assertNotEqual(released, pressed)
        key.close()

    def test_widget_never_takes_focus(self):
        self.assertEqual(keycap.KeycapWidget("Verr Maj").focusPolicy(), Qt.NoFocus)


class KeyCapAnimationTests(unittest.TestCase):
    def setUp(self):
        self.key = keycap.KeycapWidget("Verr Maj")
        self.key.show()
        APP.processEvents()
        patch = mock.patch.object(keycap, "reduce_motion", return_value=False)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self.key.close)

    def test_press_and_release_animate_then_settle(self):
        self.key.set_pressed(True)
        self.assertTrue(self.key.is_pressed())
        self.assertEqual(self.key._anim.state(), self.key._anim.State.Running)   # animée
        self.key.skip_animation()
        self.assertEqual(self.key.progress(), 1.0)
        self.key.set_pressed(False)
        self.assertEqual(self.key._anim.state(), self.key._anim.State.Running)
        self.assertLessEqual(self.key._anim.duration(), 100)                          # brève
        self.key.skip_animation()
        self.assertEqual(self.key.progress(), 0.0)

    def test_instant_when_windows_animations_are_off(self):
        with mock.patch.object(keycap, "reduce_motion", return_value=True):
            self.key.set_pressed(True)
        self.assertEqual(self.key.progress(), 1.0)
        self.assertNotEqual(self.key._anim.state(), self.key._anim.State.Running)

    def test_same_state_does_nothing(self):
        self.key.set_pressed(False)
        self.assertNotEqual(self.key._anim.state(), self.key._anim.State.Running)

    def test_set_text_resizes_key(self):
        before = self.key.width()
        self.key.set_key_name("Ctrl droite")
        self.assertGreater(self.key.width(), before)


class _WindowCase(unittest.TestCase):
    """Mise en place commune : fenêtre principale avec faux moteur (sans test propre)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = Settings(os.path.join(self.tmp.name, "config.json"))
        for p in (mock.patch.object(interface.audio, "default_input_name", return_value=None),
                  mock.patch.object(interface.audio, "list_input_devices", return_value=[]),
                  mock.patch.object(keycap, "reduce_motion", return_value=True)):
            p.start()
            self.addCleanup(p.stop)
        self.win = interface.MainWindow(FakeEngine(self.settings), self.settings,
                                        os.path.join(self.tmp.name, "dictap.log"))
        self.label = self.settings["hotkey_label"]

    def tearDown(self):
        self.win.close()
        self.win.deleteLater()
        APP.processEvents()
        self.tmp.cleanup()

    def event(self, kind, **kw):
        self.win._handle_event({"type": kind, **kw})
        APP.processEvents()


class MainWindowKeyHintTests(_WindowCase):
    def test_ready_hint_draws_the_key_and_keeps_full_text_for_screen_readers(self):
        self.event("ready")
        self.assertEqual(self.win.hint_label.textFormat(), Qt.RichText)
        self.assertIn("<img", self.win.hint_label.text())
        self.assertIn(f"Maintiens {self.label} pour parler", self.win.hint_label.accessibleName())

    def test_keycap_pressed_while_listening_then_released(self):
        self.event("ready")
        self.assertFalse(self.win.keycap.is_pressed())
        self.event("recording", mode="hold")
        self.assertTrue(self.win.keycap.is_pressed())
        self.assertIn(f"Relâche {self.label} pour transcrire", self.win.hint_label.accessibleName())
        self.event("transcribing", duration=1.2)
        self.assertFalse(self.win.keycap.is_pressed())

    def test_keycap_pressed_in_hands_free_mode_too(self):
        self.event("recording", mode="handsfree")
        self.assertTrue(self.win.keycap.is_pressed())
        self.assertIn(f"Appuie une fois sur {self.label}", self.win.hint_label.accessibleName())

    def test_keycap_released_on_pause_cancel_and_error(self):
        for kind, extra in (("paused", {}), ("error", {"message": "x"})):
            self.event("recording", mode="hold")
            self.event(kind, **extra)
            self.assertFalse(self.win.keycap.is_pressed(), kind)

    def test_key_change_updates_drawing_and_sentence(self):
        self.event("ready")
        self.event("hotkey", scan_code=100, label="F24")
        self.assertEqual(self.win.keycap.text(), "F24")
        self.assertIn("Maintiens F24 pour parler", self.win.hint_label.accessibleName())
        self.assertNotIn(self.label, self.win.hint_label.accessibleName())

    def test_key_change_while_paused_keeps_pause_sentence(self):
        self.event("paused")
        self.event("hotkey", scan_code=100, label="F24")
        self.assertIn("F24 a retrouvé sa fonction normale", self.win.hint_label.accessibleName())

    def test_very_long_key_name_falls_back_to_plain_text(self):
        self.event("hotkey", scan_code=100, label="Une touche au nom vraiment trop long")
        self.assertEqual(self.win.hint_label.textFormat(), Qt.PlainText)
        self.assertIn("Maintiens Une touche au nom vraiment trop long pour parler",
                      self.win.hint_label.text())

    def test_hint_without_key_is_plain_text(self):
        self.event("loading", model="small", device="cpu", size_mb=486)
        self.assertEqual(self.win.hint_label.textFormat(), Qt.PlainText)
        self.assertNotIn("<img", self.win.hint_label.text())

    def test_pause_button_description_is_plain_text_with_key_name(self):
        self.event("ready")
        desc = self.win.pause_btn.accessibleDescription()
        self.assertIn(f"Maintiens {self.label} pour parler", desc)
        self.assertNotIn("<img", desc)

    def test_keycap_is_not_in_tab_order(self):
        self.assertEqual(self.win.keycap.focusPolicy(), Qt.NoFocus)


if __name__ == "__main__":
    unittest.main()


class TipsTests(_WindowCase):
    """« Trucs et astuces » : sous les raccourcis, dans Paramètres, toutes affichées."""

    def setUp(self):
        super().setUp()
        self.dlg = self.win.settings_dialog

    def test_main_window_has_no_tips_block(self):
        self.assertFalse(hasattr(self.win, "tip_label"))
        self.assertFalse(any(g.title() == "Trucs et astuces"
                             for g in self.win.content.findChildren(interface.QGroupBox)))

    def test_group_is_below_shortcuts_in_same_tab_and_green_bold(self):
        self.dlg.tabs.setCurrentIndex(self.dlg.tabs.count() - 1)
        self.dlg.resize(700, 800)
        self.dlg.show()
        APP.processEvents()
        box = self.dlg.tips_box
        self.assertEqual(box.title(), "Trucs et astuces")
        self.assertIs(box.parentWidget(), self.dlg.shortcuts.parentWidget().parentWidget())
        self.assertGreater(box.mapTo(box.parentWidget(), box.rect().topLeft()).y(),
                           self.dlg.shortcuts.mapTo(box.parentWidget(), self.dlg.shortcuts.rect().topLeft()).y())
        self.assertIn(f"QGroupBox#tips::title {{ color: {interface.GREEN}; font-weight: 700; }}",
                      interface.QSS)
        self.dlg.close()

    def test_all_tips_are_listed_at_once_with_current_key(self):
        text = self.dlg.tips_label.accessibleName()
        for tip in interface.TIPS:
            self.assertIn(tip.replace("{key}", self.label), text)
        self.assertNotIn("{key}", text)
        self.assertEqual(self.dlg.tips_label.text().count("<li>"), len(interface.TIPS))

    def test_tips_follow_key_change(self):
        self.event("hotkey", scan_code=100, label="F24")
        self.assertIn("F24", self.dlg.tips_label.accessibleName())
        self.assertNotIn(self.label + " :", self.dlg.tips_label.accessibleName())

    def test_translation_and_accessibility_tips_exist_with_caveats(self):
        text = " ".join(interface.TIPS)
        self.assertIn("Traduction express", text)
        self.assertIn("sans garantie", text)
        self.assertIn("NVDA", text)

    def test_text_has_no_focus_so_tab_order_is_unchanged(self):
        self.assertEqual(self.dlg.tips_label.focusPolicy(), Qt.NoFocus)


class HistoryHeightTests(_WindowCase):
    def test_history_shows_five_rows_at_rest_and_can_shrink_to_two(self):
        h = self.win.history
        rows = lambda n: h.horizontalHeader().sizeHint().height() + n * h.verticalHeader().defaultSectionSize()
        self.assertGreaterEqual(h.sizeHint().height(), rows(5))
        self.assertLess(h.sizeHint().height(), rows(6))
        self.assertGreaterEqual(h.minimumSizeHint().height(), rows(2))
        self.assertLess(h.minimumSizeHint().height(), rows(3))

    def test_window_height_leaves_no_idle_space_below_history(self):
        self.win._fit_to_screen()
        self.win.show()
        APP.processEvents()
        h = self.win.history
        shown = h.viewport().height() // h.verticalHeader().defaultSectionSize()
        screen_ok = self.win.height() < (self.win.screen() or interface.QApplication.primaryScreen()).availableGeometry().height() - 48
        if screen_ok:                         # écran assez grand pour ne pas être borné
            self.assertIn(shown, (5, 6))

    def test_keycap_is_left_of_status(self):
        self.win.resize(660, 900)
        self.win.show()
        APP.processEvents()
        self.assertLess(self.win.keycap.geometry().x(), self.win.status_label.geometry().x())
