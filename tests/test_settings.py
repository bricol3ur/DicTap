"""Tests des réglages : validation, migration, écriture atomique."""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from settings import DEFAULTS, Settings, atomic_write_json, validate  # noqa: E402


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class TestSettings(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "config.json")

    def write(self, data):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def test_defaults_decided(self):
        self.assertEqual((DEFAULTS["device"], DEFAULTS["model_gpu"], DEFAULTS["model_cpu"],
                          DEFAULTS["beam_size"], DEFAULTS["max_recording_s"]),
                         ("auto", "large-v3-turbo", "small", 5, 600))

    def test_migration_schema_1(self):
        self.write({"schema_version": 1, "handsfree_max_s": 300, "model_size": "tiny",
                    "beep": False})
        s = Settings(self.path)
        with self.assertLogs("settings", level="INFO"):
            self.assertEqual(s.load(), [])
        self.assertEqual(s["max_recording_s"], 300)        # renommé, valeur gardée
        self.assertEqual(s["model_cpu"], "small")           # ancien modèle ignoré
        self.assertEqual(s["model_gpu"], "large-v3-turbo")
        self.assertFalse(s["beep"])

    def test_invalid_values_rejected(self):
        values, rejected = validate({"device": "tpu", "beam_size": 0, "model_gpu": "huge",
                                     "inconnu": 1})
        self.assertEqual(sorted(rejected), ["beam_size", "device", "inconnu", "model_gpu"])
        self.assertEqual(values["device"], "auto")
        s = Settings(self.path)
        with self.assertRaises(ValueError):
            s.update(device="tpu")

    def test_atomic_write_leaves_no_temp(self):
        s = Settings(self.path)
        s.update(device="cpu")
        self.assertEqual(read_json(self.path)["device"], "cpu")
        self.assertEqual(read_json(self.path)["schema_version"], 2)
        self.assertEqual([f for f in os.listdir(self.dir) if f.endswith(".tmp")], [])

    def test_atomic_write_failure_keeps_old_file(self):
        atomic_write_json(self.path, {"a": 1})
        with self.assertRaises(TypeError):
            atomic_write_json(self.path, {"a": object()})   # non sérialisable
        self.assertEqual(read_json(self.path), {"a": 1})
        self.assertEqual([f for f in os.listdir(self.dir) if f.endswith(".tmp")], [])


if __name__ == "__main__":
    unittest.main()
