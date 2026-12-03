"""
Tests de l'espace automatique entre deux dictées (palier A2).
Lancer :  .venv\\Scripts\\python.exe -m unittest discover -s tests -v

Le test des vrais hooks Windows (opt-in) envoie deux appuis de Maj injectés :
  set DICTAP_HOOK_TESTS=1
  .venv\\Scripts\\python.exe -m unittest tests.test_inputwatch -v
"""

import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import inputwatch  # noqa: E402
from inputwatch import (LLKHF_INJECTED, WM_KEYDOWN, WM_SYSKEYDOWN,  # noqa: E402
                        counts_key, counts_mouse, needs_leading_space)

TARGET = (100, 200)
OTHER = (100, 300)
LAST = (TARGET, 7, False)        # dernier collage confirmé : cible, compteur, fin blanche
HOTKEY = 58                      # Verr Maj


class TestDecision(unittest.TestCase):

    def test_follows_previous_dictation(self):
        self.assertTrue(needs_leading_space(True, "fr", LAST, TARGET, 7))

    def test_first_dictation(self):
        self.assertFalse(needs_leading_space(True, "fr", None, TARGET, 7))

    def test_key_or_click_since_last_paste(self):
        self.assertFalse(needs_leading_space(True, "fr", LAST, TARGET, 8))

    def test_other_window_or_field(self):
        self.assertFalse(needs_leading_space(True, "fr", LAST, OTHER, 7))
        self.assertFalse(needs_leading_space(True, "fr", LAST, (999, 200), 7))

    def test_previous_ended_with_blank(self):
        self.assertFalse(needs_leading_space(True, "fr", (TARGET, 7, True), TARGET, 7))

    def test_languages_without_spaces(self):
        for lang in ("ja", "zh", "yue", "th", "lo", "km", "my", "bo"):
            self.assertFalse(needs_leading_space(True, lang, LAST, TARGET, 7), lang)

    def test_other_languages_and_auto_detection(self):
        for lang in ("en", "ar", None):
            self.assertTrue(needs_leading_space(True, lang, LAST, TARGET, 7), lang)

    def test_disabled(self):
        self.assertFalse(needs_leading_space(False, "fr", LAST, TARGET, 7))

    def test_unknown_target_or_no_watch(self):
        self.assertFalse(needs_leading_space(True, "fr", LAST, None, 7))
        self.assertFalse(needs_leading_space(True, "fr", LAST, TARGET, None))


class TestFilters(unittest.TestCase):

    def test_real_key_counts(self):
        self.assertTrue(counts_key(WM_KEYDOWN, 28, 0, HOTKEY, own_input=False))      # Entrée
        self.assertTrue(counts_key(WM_SYSKEYDOWN, 15, 0, HOTKEY, own_input=False))   # Alt+Tab
        self.assertTrue(counts_key(WM_KEYDOWN, 28, 0, HOTKEY, own_input=True))       # vraie touche

    def test_key_release_ignored(self):
        self.assertFalse(counts_key(0x0101, 28, 0, HOTKEY, own_input=False))

    def test_hotkey_ignored(self):
        self.assertFalse(counts_key(WM_KEYDOWN, HOTKEY, 0, HOTKEY, own_input=False))

    def test_dictap_ctrl_v_ignored(self):
        self.assertFalse(counts_key(WM_KEYDOWN, 47, LLKHF_INJECTED, HOTKEY, own_input=True))

    def test_injected_by_another_app_counts(self):
        self.assertTrue(counts_key(WM_KEYDOWN, 47, LLKHF_INJECTED, HOTKEY, own_input=False))

    def test_mouse(self):
        for msg in (0x0201, 0x0204, 0x0207, 0x020B):        # appuis de bouton
            self.assertTrue(counts_mouse(msg))
        for msg in (0x0200, 0x020A, 0x020E, 0x0202):        # mouvement, molettes, relâchement
            self.assertFalse(counts_mouse(msg))


class TestFocusTarget(unittest.TestCase):
    def test_returns_window_and_field(self):
        target = inputwatch.focus_target()        # lecture seule
        if target is not None:
            self.assertEqual(len(target), 2)
            self.assertTrue(all(isinstance(x, int) for x in target))


@unittest.skipUnless(os.environ.get("DICTAP_HOOK_TESTS") == "1",
                     "vrais hooks Windows : set DICTAP_HOOK_TESTS=1")
class TestRealHooks(unittest.TestCase):
    """
    Même chemin que le collage : keyboard.send (touches injectées). On regarde
    l'appui de Maj injecté LUI-MÊME (compté ou non), pas le compteur global :
    de vraies frappes au même moment sont comptées, et c'est normal.
    """

    SHIFT = 42

    def setUp(self):
        import ctypes
        import keyboard
        self.keyboard = keyboard
        self.injected_shift = []                  # True = compté, False = ignoré

        test = self

        class Recording(inputwatch.ActivityWatch):
            def _on_key(self, code, wparam, lparam):
                k = ctypes.cast(lparam, ctypes.POINTER(inputwatch.KBDLLHOOKSTRUCT)).contents
                mine = (code == 0 and wparam == WM_KEYDOWN and k.scanCode == test.SHIFT
                        and k.flags & LLKHF_INJECTED)
                before = self.count
                result = super()._on_key(code, wparam, lparam)
                if mine:
                    test.injected_shift.append(self.count != before)
                return result

        self.watch = Recording(HOTKEY)
        self.watch.start()
        self.addCleanup(self.watch.stop)

    def wait_seen(self, timeout=1.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end and not self.injected_shift:
            time.sleep(0.02)
        return self.injected_shift

    def test_own_injected_key_is_ignored(self):
        with self.watch.own_input():
            self.keyboard.send("shift")
            seen = self.wait_seen()               # vu par le hook pendant le collage
        self.assertEqual(seen, [False])

    def test_injected_key_outside_paste_counts(self):
        self.keyboard.send("shift")
        self.assertEqual(self.wait_seen(), [True])


if __name__ == "__main__":
    unittest.main()
