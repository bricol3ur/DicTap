"""Tests des statistiques (nombres seulement, jamais de texte)."""

import datetime as dt
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stats import Stats  # noqa: E402

GPU = {"model": "large-v3-turbo", "device": "cuda", "compute": "int8_float16", "beam": 5}
CPU = {"model": "small", "device": "cpu", "compute": "int8", "beam": 5}
D = dt.date(2026, 12, 1)


def day(n):
    return D + dt.timedelta(days=n)


class TestStats(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "stats.json")
        self.s = Stats(self.path)

    def read(self):
        with open(self.path, encoding="utf-8") as f:
            return f.read()

    def test_totals_wpm_and_days(self):
        self.s.record(30, 15.0, 1.2, 1.4, GPU, today=day(0))
        self.s.record(90, 45.0, 1.3, 1.6, GPU, today=day(0))
        self.s.record(60, 30.0, 1.9, None, CPU, today=day(1))
        snap = self.s.snapshot(today=day(1))
        self.assertEqual((snap["words"], snap["dictations"]), (180, 3))
        self.assertEqual(snap["speech_min"], 1.5)
        self.assertEqual(snap["wpm"], 120)                      # 180 mots / 1,5 min
        self.assertEqual(snap["days"][0], {"date": "2026-12-02", "words": 60,
                                           "dictations": 1, "speech_min": 0.5})
        self.assertEqual(snap["days"][1]["dictations"], 2)

    def test_per_config_averages(self):
        self.s.record(10, 5, 1.0, 1.2, GPU, today=day(0))
        self.s.record(10, 5, 1.4, 1.8, GPU, today=day(0))
        self.s.record(10, 5, 2.0, None, CPU, today=day(0))   # collage non confirmé
        cfg = {c["label"]: c for c in self.s.snapshot(today=day(0))["configs"]}
        gpu = cfg["large-v3-turbo · GPU int8_float16 · beam 5"]
        self.assertEqual((gpu["dictations"], gpu["transcribe_avg_s"],
                          gpu["release_to_paste_avg_s"]), (2, 1.2, 1.5))
        cpu = cfg["small · CPU int8 · beam 5"]
        self.assertIsNone(cpu["release_to_paste_avg_s"])

    def test_streaks(self):
        for n in (0, 1, 2):
            self.s.record(1, 1, 1, 1, CPU, today=day(n))
        self.s.record(1, 1, 1, 1, CPU, today=day(2))          # même jour : inchangé
        snap = self.s.snapshot(today=day(2))
        self.assertEqual((snap["streak_current"], snap["streak_best"]), (3, 3))
        self.assertEqual(self.s.snapshot(today=day(3))["streak_current"], 3)   # hier actif
        self.assertEqual(self.s.snapshot(today=day(4))["streak_current"], 0)   # interrompue
        self.s.record(1, 1, 1, 1, CPU, today=day(5))          # reprise après un trou
        snap = self.s.snapshot(today=day(5))
        self.assertEqual((snap["streak_current"], snap["streak_best"]), (1, 3))

    def test_persistence_and_reset(self):
        self.s.record(5, 2, 1, 1, GPU, today=day(0))
        again = Stats(self.path)
        self.assertTrue(again.load())
        self.assertEqual(again.snapshot(today=day(0))["words"], 5)
        again.reset()
        fresh = Stats(self.path)
        fresh.load()
        snap = fresh.snapshot(today=day(0))
        self.assertEqual((snap["words"], snap["dictations"], snap["days"], snap["configs"]),
                         (0, 0, [], []))

    def test_no_text_ever_stored(self):
        self.s.record(4, 2.0, 1.0, 1.1, GPU, today=day(0))
        raw = self.read()
        data = json.loads(raw)
        # Seules chaînes autorisées : clés, dates, noms de modèle/matériel/précision.
        allowed = {"large-v3-turbo", "cuda", "int8_float16", "2026-12-01"}

        def strings(o):
            if isinstance(o, dict):
                for v in o.values():
                    yield from strings(v)
            elif isinstance(o, list):
                for v in o:
                    yield from strings(v)
            elif isinstance(o, str):
                yield o
        self.assertTrue(set(strings(data)) <= allowed, set(strings(data)) - allowed)
        with self.assertRaises(ValueError):
            self.s.record("une phrase dictée", 1, 1, 1, GPU)

    def test_corrupted_or_invalid_file(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{corrompu")
        s = Stats(self.path)
        self.assertFalse(s.load())
        self.assertEqual(s.snapshot()["words"], 0)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"totals": {"words": -3}}, f)
        self.assertFalse(Stats(self.path).load())

    def test_atomic_write_leaves_no_temp(self):
        self.s.record(1, 1, 1, 1, CPU, today=day(0))
        self.assertEqual([f for f in os.listdir(self.dir) if f.endswith(".tmp")], [])


if __name__ == "__main__":
    unittest.main()
