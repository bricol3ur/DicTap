"""Remplacement de PyAV (av_shim) : exécutable sans FFmpeg GPL."""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import av_shim  # noqa: E402


class AvShimTests(unittest.TestCase):
    def test_noop_when_real_av_present(self):
        with mock.patch.dict(sys.modules):
            sys.modules.pop("av", None)
            with mock.patch("importlib.util.find_spec", return_value=object()):
                self.assertFalse(av_shim.install())
            self.assertNotIn("av", sys.modules)

    def test_installs_stub_when_av_absent_and_import_succeeds(self):
        with mock.patch.dict(sys.modules):
            sys.modules.pop("av", None)
            with mock.patch("importlib.util.find_spec", return_value=None):
                self.assertTrue(av_shim.install())
            import av                                   # `import av` réussit
            self.assertIs(av, sys.modules["av"])
            with self.assertRaises(AttributeError) as ctx:
                av.open                                   # tout usage est refusé, avec explication
            self.assertIn("PyAV n'est pas inclus", str(ctx.exception))
            self.assertFalse(hasattr(av, "__wrapped__"))  # introspection normale (inspect, PySide)

    def test_noop_if_already_in_modules(self):
        with mock.patch.dict(sys.modules, {"av": object()}):
            self.assertFalse(av_shim.install())


if __name__ == "__main__":
    unittest.main()
