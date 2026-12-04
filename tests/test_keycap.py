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
        self.assertGreater(keycap.key_size(self.font, "Verr Maj").height(),
                           keycap.inline_size(self.font, "Verr Maj").height())
        self.assertGreater(keycap.key_size(self.font, "Ctrl droite").width(),
                           keycap.key_size(self.font, "F").width())

    def test_pressed_key_looks_different_from_released_key(self):
        key = keycap.KeyCapWidget("Verr Maj")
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
        self.assertEqual(keycap.KeyCapWidget("Verr Maj").focusPolicy(), Qt.NoFocus)


class KeyCapAnimationTests(unittest.TestCase):
    def setUp(self):
        self.key = keycap.KeyCapWidget("Verr Maj")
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
        self.assertLess(self.key._anim.duration(), 250)                          # brève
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
        self.key.set_text("Ctrl droite")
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
    """Bloc « Trucs et astuces »."""

    def test_tips_group_is_named_and_green_bold_in_stylesheet(self):
        box = self.win.tips_label.parentWidget()
        self.assertEqual(box.title(), "Trucs et astuces")
        self.assertEqual(box.objectName(), "tips")
        self.assertIn(f"QGroupBox#tips::title {{ color: {interface.GREEN}; font-weight: 700; }}",
                      interface.QSS)

    def test_tips_cover_translation_accessibility_and_use_current_key(self):
        text = self.win.tips_label.accessibleName()
        self.assertIn("Traduction express", text)
        self.assertIn("sans garantie", text)
        self.assertIn("NVDA", text)
        self.assertIn(f"Double appui sur {self.label}", text)
        self.assertNotIn("{key}", text)

    def test_tips_follow_key_change(self):
        self.event("hotkey", scan_code=100, label="F24")
        text = self.win.tips_label.accessibleName()
        self.assertIn("Double appui sur F24", text)
        self.assertNotIn(self.label, text)

    def test_tips_label_has_no_focus_and_is_static(self):
        self.assertEqual(self.win.tips_label.focusPolicy(), Qt.NoFocus)
        self.assertNotIn("<img", self.win.tips_label.text())
