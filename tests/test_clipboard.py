"""
Tests du collage par rendu différé (clipboard_win) sur le VRAI presse-papiers.

Ils ne s'exécutent que si DICTAP_CLIPBOARD_TESTS=1 (pour ne jamais toucher au
presse-papiers lors d'un lancement ordinaire de la suite). Le contenu texte
de l'utilisateur est sauvegardé puis remis ; si le presse-papiers contient
autre chose que du texte (image, fichiers), les tests sont ignorés.

Lancer :  set DICTAP_CLIPBOARD_TESTS=1 && .venv\\Scripts\\python.exe -m unittest tests.test_clipboard -v
"""

import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import clipboard_win as cw  # noqa: E402

ENABLED = os.environ.get("DICTAP_CLIPBOARD_TESTS") == "1"
_saved = {}


def setUpModule():
    if not ENABLED:
        raise unittest.SkipTest("DICTAP_CLIPBOARD_TESTS=1 non défini : presse-papiers non touché")
    kind = cw.clipboard_kind()
    if kind == "other":
        raise unittest.SkipTest("Presse-papiers non textuel : tests ignorés, rien n'est modifié")
    _saved["kind"], _saved["text"] = kind, cw.read_text()
    _saved["other"] = cw.DelayedClipboard()          # joue « une autre application »


def tearDownModule():
    other = _saved.get("other")
    if other is None:
        return
    if _saved["kind"] == "text" and _saved["text"] is not None:
        other._call(lambda: other._write(_saved["text"], delayed=False))
    other.close()


def other_app_copies(text):
    other = _saved["other"]
    other._call(lambda: other._write(text, delayed=False))


def other_app_puts_image_only():
    other = _saved["other"]
    fmt = cw.user32.RegisterClipboardFormatW("DictapTestNonText")

    def write():
        other._job = None
        assert cw._open_clipboard(other.hwnd)
        try:
            cw.user32.EmptyClipboard()
            cw._set_data(fmt, b"\x01\x02\x03\x04")
        finally:
            cw.user32.CloseClipboard()
    other._call(write)


class TestDelayedPaste(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.cb = cw.DelayedClipboard()

    @classmethod
    def tearDownClass(cls):
        cls.cb.close()

    def target_reading_after(self, delay_s, got, before_read=None):
        """send_keys simulé : une « application cible » lit après delay_s."""
        def send_keys():
            def read():
                time.sleep(delay_s)
                if before_read:
                    before_read()
                got["text"] = cw.read_text()
            threading.Thread(target=read, daemon=True).start()
        return send_keys

    def test_late_readers_get_the_dictation_then_restore(self):
        for delay in (0.05, 1.0, 2.5):
            with self.subTest(delay=delay):
                other_app_copies("ANCIEN TEXTE")
                got = {}
                res = self.cb.paste("NOUVELLE DICTÉE", self.target_reading_after(delay, got),
                                    restore=True, timeout=3.0)
                self.assertEqual(got.get("text"), "NOUVELLE DICTÉE")    # plus jamais l'ancien
                self.assertTrue(res.rendered)
                self.assertAlmostEqual(res.render_delay_ms / 1000, delay, delta=0.3)
                self.assertTrue(res.restored)
                self.assertEqual(cw.read_text(), "ANCIEN TEXTE")

    def test_no_read_means_no_restore_and_text_stays_available(self):
        other_app_copies("ANCIEN TEXTE")
        res = self.cb.paste("DICTÉE NON LUE", lambda: None, restore=True, timeout=1.0)
        self.assertFalse(res.rendered)
        self.assertFalse(res.restored)
        self.assertEqual(cw.read_text(), "DICTÉE NON LUE")   # Ctrl+V manuel possible

    def test_other_app_copies_before_read(self):
        other_app_copies("ANCIEN TEXTE")
        res = self.cb.paste("DICTÉE", lambda: threading.Timer(0.2, other_app_copies,
                                                              ["COPIE D'UNE AUTRE APP"]).start(),
                            restore=True, timeout=1.0)
        self.assertTrue(res.lost)
        self.assertFalse(res.restored)
        self.assertEqual(cw.read_text(), "COPIE D'UNE AUTRE APP")

    def test_other_app_copies_during_grace(self):
        other_app_copies("ANCIEN TEXTE")
        got = {}

        def send_keys():
            def run():
                time.sleep(0.05)
                got["text"] = cw.read_text()
                time.sleep(0.1)                       # pendant la marge de 300 ms
                other_app_copies("COPIE PENDANT LA MARGE")
            threading.Thread(target=run, daemon=True).start()
        res = self.cb.paste("DICTÉE", send_keys, restore=True, timeout=2.0, grace=0.3)
        self.assertEqual(got["text"], "DICTÉE")
        self.assertTrue(res.lost)
        self.assertFalse(res.restored)
        self.assertEqual(cw.read_text(), "COPIE PENDANT LA MARGE")

    def test_restore_disabled(self):
        other_app_copies("ANCIEN TEXTE")
        got = {}
        res = self.cb.paste("DICTÉE", self.target_reading_after(0.05, got), restore=False)
        self.assertTrue(res.rendered)
        self.assertFalse(res.restored)
        self.assertEqual(cw.read_text(), "DICTÉE")

    def test_previous_non_text_is_not_restored(self):
        other_app_puts_image_only()
        got = {}
        res = self.cb.paste("DICTÉE", self.target_reading_after(0.05, got), restore=True)
        self.assertEqual(res.previous_kind, "other")
        self.assertTrue(res.rendered)
        self.assertFalse(res.restored)
        self.assertEqual(cw.read_text(), "DICTÉE")

    def test_privacy_formats_present(self):
        ids = cw.privacy_format_ids()
        seen = {}

        def send_keys():
            seen["formats"] = cw.available_formats()
        other_app_copies("ANCIEN TEXTE")
        self.cb.paste("DICTÉE", send_keys, restore=False, timeout=0.2)
        for name, fid in ids.items():
            self.assertIn(fid, seen["formats"], name)
        self.assertIn(cw.CF_UNICODETEXT, seen["formats"])

    def test_close_renders_pending_text(self):
        cb = cw.DelayedClipboard()
        cb.paste("PROMISE AVANT FERMETURE", lambda: None, restore=True, timeout=0.3)
        cb.close()
        self.assertEqual(cw.read_text(), "PROMISE AVANT FERMETURE")


if __name__ == "__main__":
    unittest.main()
