"""
Tests du moteur avec des modèles factices (aucun GPU, micro, hook ni réseau).
Lancer :  .venv\\Scripts\\python.exe -m unittest discover -s tests -v
"""

import logging
import os
import queue
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dictap  # noqa: E402
from dictap import DictapEngine  # noqa: E402
from hotkey import Action  # noqa: E402
from settings import Settings  # noqa: E402

SECRET = "phrase secrète à ne jamais journaliser"


class FakeModel:
    def __init__(self, device, text=SECRET, fail=None):
        self.device, self.text, self.fail = device, text, fail
        self.calls = 0

    def transcribe(self, audio, **kw):
        self.calls += 1
        if self.fail:
            raise self.fail
        seg = SimpleNamespace(text=self.text, temperature=0.0, avg_logprob=-0.1,
                              compression_ratio=1.2, no_speech_prob=0.01)
        return iter([seg]), SimpleNamespace(duration=len(audio) / 16000)


def make_engine(device="auto", cuda_count=1, cached=True, factory=None):
    tmp = tempfile.mkdtemp()
    s = Settings(os.path.join(tmp, "config.json"))
    s.update(device=device)
    patches = [
        mock.patch("gpu.cuda_device_count", return_value=cuda_count),
        mock.patch("gpu.gpu_name", return_value="GPU de test"),
        mock.patch("gpu.setup_cuda_dll_paths", return_value=[]),
        mock.patch("models.is_cached", return_value=cached),
        mock.patch("dictap._play_sound"),          # aucun son réel pendant les tests
    ]
    for p in patches:
        p.start()
    eng = DictapEngine(s)
    eng._create_model = factory or (lambda dev, name, comp: FakeModel(dev))
    eng._paste = lambda text: time.monotonic()
    return eng, patches


def drain(eng):
    out = []
    while True:
        try:
            out.append(eng.events.get_nowait())
        except queue.Empty:
            return out


class EngineTestCase(unittest.TestCase):
    def tearDown(self):
        for p in getattr(self, "patches", []):
            p.stop()


class TestDeviceSelection(EngineTestCase):

    def test_gpu_used_when_available(self):
        eng, self.patches = make_engine()
        eng._load_target()
        self.assertEqual(eng._model_desc,
                         {"device": "cuda", "model": "large-v3-turbo", "compute": "int8_float16"})
        dev = [e for e in drain(eng) if e["type"] == "device"][0]
        self.assertEqual((dev["device"], dev["gpu_name"], dev["reason"]),
                         ("cuda", "GPU de test", None))

    def test_no_gpu_falls_back_to_cpu_small(self):
        eng, self.patches = make_engine(cuda_count=0)
        eng._load_target()
        self.assertEqual(eng._model_desc,
                         {"device": "cpu", "model": "small", "compute": "int8"})
        dev = [e for e in drain(eng) if e["type"] == "device"][0]
        self.assertIn("aucune carte graphique", dev["reason"])

    def test_forced_cpu(self):
        eng, self.patches = make_engine(device="cpu")
        eng._load_target()
        self.assertEqual(eng._model_desc["device"], "cpu")
        dev = [e for e in drain(eng) if e["type"] == "device"][0]
        self.assertIsNone(dev["reason"])

    def test_cuda_failure_at_load_falls_back(self):
        def factory(dev, name, comp):
            if dev == "cuda":
                raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
            return FakeModel(dev)
        eng, self.patches = make_engine(factory=factory)
        with self.assertLogs("dictap.engine", level="ERROR"):
            eng._load_target()
        self.assertEqual(eng._model_desc["device"], "cpu")
        self.assertEqual(eng._model_desc["model"], "small")
        evs = drain(eng)
        warn = [e for e in evs if e["type"] == "warning"][0]["message"]
        self.assertIn("cuBLAS", warn)
        self.assertIn("processeur", warn)
        self.assertIn("cuBLAS", [e for e in evs if e["type"] == "device"][0]["reason"])

    def test_changing_device_setting_retries_gpu(self):
        eng, self.patches = make_engine()
        eng._gpu_failed_reason = "ancienne panne"
        with mock.patch.object(eng, "_request_load") as req:
            eng.settings.update(device="cuda")
            eng._do_apply_config({"device"})
        self.assertIsNone(eng._gpu_failed_reason)
        req.assert_called_once()

    def test_missing_model_reported(self):
        eng, self.patches = make_engine(cached=False)
        eng._load_target()
        self.assertIsNone(eng._model)
        ev = [e for e in drain(eng) if e["type"] == "model_missing"][0]
        self.assertEqual((ev["model"], ev["size_mb"]), ("large-v3-turbo", 1622))


class TestKeyDuringLoading(EngineTestCase):

    def test_warm_up_runs_before_model_is_published_with_real_settings(self):
        seen = []

        def factory(dev, name, comp):
            model = FakeModel(dev)
            real = model.transcribe

            def spy(audio, **kw):
                seen.append(kw)
                return real(audio, **kw)
            model.transcribe = spy
            return model
        eng, self.patches = make_engine(factory=factory)
        eng.settings.update(beam_size=3, language="en")
        eng._load_target()
        self.assertGreaterEqual(len(seen), 2)
        self.assertTrue(all(kw["beam_size"] == 3 and kw["language"] == "en" for kw in seen))
        self.assertTrue(any(kw["vad_filter"] for kw in seen))       # détecteur de voix préchauffé
        self.assertIsNotNone(eng._model)

    def test_warm_up_failure_never_blocks_loading(self):
        calls = []

        def factory(dev, name, comp):
            model = FakeModel(dev)
            model.transcribe = lambda audio, **kw: calls.append(1) or (_ for _ in ()).throw(
                RuntimeError("préchauffage cassé"))
            return model
        eng, self.patches = make_engine(device="cpu", factory=factory)
        eng._load_target()
        self.assertTrue(calls)
        self.assertIsNotNone(eng._model)                            # chargé malgré l'échec

    def test_start_ignored_while_loading(self):
        release = threading.Event()

        def slow_factory(dev, name, comp):
            release.wait(5)
            return FakeModel(dev)
        eng, self.patches = make_engine(factory=slow_factory)
        eng._listener = mock.Mock()
        eng._request_load()
        self.assertTrue(eng.loading)
        with mock.patch.object(eng, "_start_recording") as start:
            eng._do_action(Action.START_HANDSFREE, time.monotonic())
            start.assert_not_called()
        eng._listener.reset.assert_called()
        msgs = [e["message"] for e in drain(eng) if e["type"] == "warning"]
        self.assertTrue(any("touche ignorée" in m for m in msgs))
        release.set()
        self.assertTrue(eng._wait_loaded(5))
        self.assertFalse(eng.loading)
        with mock.patch.object(eng, "_start_recording") as start:
            eng._do_action(Action.START_PTT, time.monotonic())
            start.assert_called_once_with("ptt")

    def test_reload_requested_during_load_runs_again(self):
        gate = threading.Event()
        loaded = []

        def factory(dev, name, comp):
            gate.wait(5)
            loaded.append(name)
            return FakeModel(dev)
        eng, self.patches = make_engine(factory=factory)
        eng._request_load()
        eng.settings.update(model_gpu="small")
        eng._request_load()                # pendant le 1er chargement
        gate.set()
        self.assertTrue(eng._wait_loaded(5))
        self.assertEqual(loaded, ["large-v3-turbo", "small"])
        self.assertEqual(eng._model_desc["model"], "small")


class TestTranscription(EngineTestCase):

    def _job(self, eng):
        samples = np.zeros(32000, dtype=np.float32)
        t = time.monotonic()
        return samples, eng._model, dict(eng._model_desc), "fr", 5, {"release": t, "stopped": t}

    def test_transcript_event_and_log_without_text(self):
        eng, self.patches = make_engine()
        eng._load_target(); drain(eng)
        with self.assertLogs("dictap.engine", level="INFO") as logs:
            eng._transcribe_and_paste(*self._job(eng))
        ev = [e for e in drain(eng) if e["type"] == "transcript"][0]
        self.assertEqual(ev["text"], SECRET + ".")          # point final ajouté
        self.assertEqual(ev["words"], len(SECRET.split()))
        self.assertEqual(ev["config"], {"model": "large-v3-turbo", "device": "cuda",
                                        "compute": "int8_float16", "beam": 5})
        self.assertIsNotNone(ev["release_to_paste_s"])
        joined = "\n".join(logs.output)
        self.assertNotIn("secrète", joined)                 # jamais le texte
        self.assertIn("température max 0.0", joined)
        self.assertIn("logprob min -0.1", joined)
        self.assertIn("CPU système", joined)

    def test_cuda_error_during_dictation_retranscribes_on_cpu(self):
        gpu_model = FakeModel("cuda", fail=RuntimeError("CUDA failed with error out of memory"))

        def factory(dev, name, comp):
            return gpu_model if dev == "cuda" else FakeModel("cpu", text="texte du repli")
        eng, self.patches = make_engine(factory=factory)
        eng._load_target(); drain(eng)
        job = self._job(eng)
        with self.assertLogs("dictap.engine", level="ERROR"):
            eng._transcribe_and_paste(*job)
        evs = drain(eng)
        tr = [e for e in evs if e["type"] == "transcript"]
        self.assertEqual(len(tr), 1)
        self.assertEqual(tr[0]["text"], "texte du repli.")      # point final ajouté
        self.assertEqual(tr[0]["config"]["device"], "cpu")
        self.assertTrue(any("retranscrite" in e["message"] for e in evs if e["type"] == "warning"))
        self.assertEqual(eng._model_desc["device"], "cpu")

    def test_non_cuda_error_is_not_swallowed(self):
        eng, self.patches = make_engine(
            factory=lambda d, n, c: FakeModel(d, fail=ValueError("mauvais audio")))
        eng._load_target(); drain(eng)
        with self.assertRaises(ValueError):
            eng._transcribe_and_paste(*self._job(eng))


class FakeWatch:
    """Compteur d'activité factice (aucun hook)."""

    def __init__(self):
        self.count = 0
        self.own = False

    def own_input(self):
        watch = self

        class Ctx:
            def __enter__(self):
                watch.own = True

            def __exit__(self, *exc):
                watch.own = False
        return Ctx()


class TestSpaceBetweenDictations(EngineTestCase):
    """Palier A2 : espace devant une dictée qui suit directement la précédente."""

    def setUp(self):
        self.eng, self.patches = make_engine()
        self.eng._watch = FakeWatch()
        self.pasted, self.own_during_paste = [], []
        self.confirm = True

        def paste(text):
            self.pasted.append(text)
            self.own_during_paste.append(getattr(self.eng._watch, "own", None))
            return time.monotonic() if self.confirm else None
        self.eng._paste = paste
        self.target = (1, 2)
        p = mock.patch("inputwatch.focus_target", side_effect=lambda: self.target)
        p.start()
        self.patches.append(p)

    def dictate(self, text, language="fr"):
        return self.eng._paste_dictation(text, language)

    def test_second_dictation_gets_a_space(self):
        self.dictate("Ah.")
        self.dictate("Deux.")
        self.assertEqual(self.pasted, ["Ah.", " Deux."])
        self.assertEqual(self.own_during_paste, [True, True])   # Ctrl+V de dictap ignoré

    def test_history_and_stats_keep_text_without_space(self):
        eng = self.eng
        eng._load_target(); drain(eng)
        t = time.monotonic()
        job = (np.zeros(32000, dtype=np.float32), eng._model, dict(eng._model_desc), "fr", 5,
               {"release": t, "stopped": t})
        eng._transcribe_and_paste(*job)
        eng._transcribe_and_paste(*job)
        self.assertEqual(self.pasted, [SECRET + ".", " " + SECRET + "."])
        texts = [e["text"] for e in drain(eng) if e["type"] == "transcript"]
        self.assertEqual(texts, [SECRET + ".", SECRET + "."])

    def test_no_space_after_key_or_click(self):
        self.dictate("Un.")
        self.eng._watch.count += 1                  # Entrée, flèche, clic...
        self.dictate("Deux.")
        self.assertEqual(self.pasted, ["Un.", "Deux."])

    def test_no_space_in_another_window(self):
        self.dictate("Un.")
        self.target = (1, 3)
        self.dictate("Deux.")
        self.assertEqual(self.pasted[1], "Deux.")

    def test_no_space_when_disabled(self):
        self.eng.settings.update(space_between_dictations=False)
        self.dictate("Un.")
        self.dictate("Deux.")
        self.assertEqual(self.pasted[1], "Deux.")

    def test_no_space_for_japanese(self):
        self.dictate("こんにちは。", "ja")
        self.dictate("ありがとう。", "ja")
        self.assertEqual(self.pasted[1], "ありがとう。")

    def test_no_space_after_unconfirmed_paste(self):
        self.confirm = False
        self.dictate("Un.")
        self.confirm = True
        self.dictate("Deux.")
        self.assertEqual(self.pasted[1], "Deux.")

    def test_no_space_without_watch(self):
        self.eng._watch = None
        self.dictate("Un.")
        self.dictate("Deux.")
        self.assertEqual(self.pasted, ["Un.", "Deux."])

    def test_space_logged_without_text(self):
        self.dictate("Un.")
        with self.assertLogs("dictap.engine", level="INFO") as logs:
            self.dictate("Deux.")
        joined = "\n".join(logs.output)
        self.assertIn("Espace ajouté", joined)
        self.assertNotIn("Deux", joined)


class TestFinalPeriod(EngineTestCase):
    """Point final ajouté quand Whisper l'oublie."""

    def test_added_after_letter_or_digit(self):
        self.assertEqual(dictap.ensure_final_period("Premier essai", "fr"), "Premier essai.")
        self.assertEqual(dictap.ensure_final_period("Il en reste 3", "fr"), "Il en reste 3.")
        self.assertEqual(dictap.ensure_final_period("Café", None), "Café.")

    def test_existing_punctuation_untouched(self):
        for text in ("Deuxième essai.", "Ça va ?", "Oui !", "Et puis…", "Voici :",
                     "Il a dit « oui »", "(entre parenthèses)", 'Il a dit "oui"'):
            self.assertEqual(dictap.ensure_final_period(text, "fr"), text)

    def test_languages_without_spaces_untouched(self):
        self.assertEqual(dictap.ensure_final_period("ありがとう", "ja"), "ありがとう")
        self.assertEqual(dictap.ensure_final_period("谢谢", "zh"), "谢谢")

    def test_with_space_between_dictations(self):
        texts = iter(["", "", "Premier essai", "Deuxième essai."])   # 2 premiers : préchauffage

        def factory(dev, name, comp):
            model = FakeModel(dev)
            model.transcribe = lambda audio, **kw: (
                iter([SimpleNamespace(text=next(texts), temperature=0.0, avg_logprob=-0.1,
                                      compression_ratio=1.2, no_speech_prob=0.01)]), None)
            return model
        eng, self.patches = make_engine(factory=factory)
        eng._load_target(); drain(eng)
        eng._watch = FakeWatch()
        pasted = []
        eng._paste = lambda text: pasted.append(text) or time.monotonic()
        p = mock.patch("inputwatch.focus_target", return_value=(1, 2))
        p.start()
        self.patches.append(p)
        t = time.monotonic()
        job = (np.zeros(32000, dtype=np.float32), eng._model, dict(eng._model_desc), "fr", 5,
               {"release": t, "stopped": t})
        with self.assertLogs("dictap.engine", level="INFO") as logs:
            eng._transcribe_and_paste(*job)
            eng._transcribe_and_paste(*job)
        self.assertEqual("".join(pasted), "Premier essai. Deuxième essai.")
        joined = "\n".join(logs.output)
        self.assertIn("Point final ajouté", joined)
        self.assertNotIn("essai", joined)                  # jamais le texte


class TestCopyText(unittest.TestCase):
    def test_copy_goes_through_owner_window_and_reports(self):
        eng, patches = make_engine()
        eng._clipboard = mock.Mock()
        eng.copy_text("bonjour")
        for _ in range(100):
            if not eng.events.empty():
                break
            time.sleep(0.01)
        eng._clipboard.copy_text.assert_called_once_with("bonjour")
        evs = []
        while not eng.events.empty():
            evs.append(eng.events.get())
        self.assertIn({"type": "copied", "ok": True}, evs)

    def test_copy_failure_reports_not_ok(self):
        eng, patches = make_engine()
        eng._clipboard = mock.Mock()
        eng._clipboard.copy_text.side_effect = OSError("occupé")
        with self.assertLogs("dictap.engine", level="ERROR"):
            eng.copy_text("x")
            for _ in range(100):
                if not eng.events.empty():
                    break
                time.sleep(0.01)
        evs = []
        while not eng.events.empty():
            evs.append(eng.events.get())
        self.assertIn({"type": "copied", "ok": False}, evs)


class TestBeep(unittest.TestCase):
    """Bip joué par la sortie audio avec 250 ms de silence devant (veille Bluetooth)."""

    def test_samples_start_with_silence_then_tone(self):
        rate = 48000
        s = dictap.beep_samples(880, 80, rate)
        self.assertEqual(s.dtype, np.float32)
        lead = int(rate * 0.25)
        self.assertEqual(len(s), lead + int(rate * 0.080))
        self.assertTrue(np.all(s[:lead] == 0))                   # 250 ms de silence
        self.assertGreater(np.abs(s[lead:]).max(), 0.2)          # puis le son
        self.assertLessEqual(np.abs(s).max(), dictap.BEEP_VOLUME + 1e-6)
        self.assertLess(abs(s[lead]), 0.01)                      # fondus : pas de clic
        self.assertLess(abs(s[-1]), 0.01)

    def test_error_sound_is_two_low_tones_with_a_gap(self):
        rate = 48000
        s = dictap.tone_samples(dictap.SOUNDS["error"], rate)
        lead, n = int(rate * 0.25), int(rate * 0.070)
        self.assertEqual(len(s), lead + 3 * n)
        self.assertGreater(np.abs(s[lead:lead + n]).max(), 0.2)          # 1er ton
        self.assertTrue(np.all(s[lead + n:lead + 2 * n] == 0))           # silence
        self.assertGreater(np.abs(s[lead + 2 * n:]).max(), 0.2)          # 2e ton
        self.assertEqual(dictap.SOUNDS["error"][0][0], 250)
        self.assertNotEqual(dictap.SOUNDS["error"], dictap.SOUNDS["cancel"])

    def _fake_sd(self, streams):
        """Faux module sounddevice : chaque OutputStream() prend le suivant de `streams`."""
        fake = mock.Mock()
        fake.query_devices.return_value = {"default_samplerate": 48000.0}
        fake.OutputStream.side_effect = list(streams)
        return fake

    def test_stream_kept_open_between_sounds(self):
        dictap.close_sound_stream()
        stream = mock.Mock()
        fake = self._fake_sd([stream])
        with mock.patch.dict("sys.modules", {"sounddevice": fake}),                 mock.patch("dictap._start_sound_keepalive") as keep:
            dictap._play_sounddevice(dictap.SOUNDS["pasted"])
            dictap._play_sounddevice(dictap.SOUNDS["start"])
            keep.assert_called_once()                                # un seul fil de silence
            self.assertEqual(fake.OutputStream.call_count, 1)        # ouvert une seule fois
            stream.start.assert_called_once()
            self.assertEqual(stream.write.call_count, 4)             # son + silence final, x2
            dictap.close_sound_stream()
        stream.close.assert_called_once()

    def test_stream_reopened_once_after_failure(self):
        dictap.close_sound_stream()
        bad, good = mock.Mock(), mock.Mock()
        bad.write.side_effect = OSError("périphérique changé")
        fake = self._fake_sd([bad, good])
        with mock.patch.dict("sys.modules", {"sounddevice": fake}),                 mock.patch("dictap._start_sound_keepalive"):
            dictap._play_sounddevice(dictap.SOUNDS["pasted"])
            bad.close.assert_called_once()
            self.assertEqual(good.write.call_count, 2)
            dictap.close_sound_stream()

    def test_stream_failure_twice_raises_for_winsound_fallback(self):
        dictap.close_sound_stream()
        streams = [mock.Mock(), mock.Mock()]
        for s in streams:
            s.write.side_effect = OSError("pas de sortie")
        fake = self._fake_sd(streams)
        with mock.patch.dict("sys.modules", {"sounddevice": fake}),                 mock.patch("dictap._start_sound_keepalive"):
            with self.assertRaises(OSError):
                dictap._play_sounddevice(dictap.SOUNDS["pasted"])
        dictap.close_sound_stream()

    def test_keepalive_closes_stream_after_idle_unless_busy(self):
        dictap.close_sound_stream()
        stream = mock.Mock()
        fake = self._fake_sd([stream])
        busy = [True]
        with mock.patch.dict("sys.modules", {"sounddevice": fake}),                 mock.patch("dictap._start_sound_keepalive"),                 mock.patch("dictap._sound_busy", lambda: busy[0]),                 mock.patch("dictap.SOUND_IDLE_CLOSE_S", 0.0),                 mock.patch("dictap.SOUND_KEEPALIVE_S", 0.001):
            dictap._play_sounddevice(dictap.SOUNDS["pasted"])
            t = threading.Thread(target=dictap._sound_keepalive, args=(stream, 48000))
            t.start(); time.sleep(0.05)
            self.assertTrue(t.is_alive())                       # dictée en cours : reste ouvert
            busy[0] = False
            t.join(2)
            self.assertFalse(t.is_alive())
        stream.close.assert_called_once()

    def run_sound(self, name):
        done = threading.Event()
        real_thread = threading.Thread

        def thread(*a, **kw):                  # exécute le son, puis signale la fin
            target = kw["target"]

            def wrapped():
                target()
                done.set()
            kw["target"] = wrapped
            return real_thread(*a, **kw)
        with mock.patch("dictap.threading.Thread", side_effect=thread):
            dictap._play_sound(name)
        self.assertTrue(done.wait(2))

    def test_sounddevice_used_first(self):
        with mock.patch("dictap._play_sounddevice") as sd_play, \
                mock.patch("dictap._play_winsound") as ws_play:
            self.run_sound("start")
        sd_play.assert_called_once_with(((880, 80),))
        ws_play.assert_not_called()

    def test_fallback_to_winsound_with_log(self):
        dictap._beep_fallback_logged = False
        with mock.patch("dictap._play_sounddevice", side_effect=OSError("pas de sortie")), \
                mock.patch("dictap._play_winsound") as ws_play, \
                self.assertLogs("dictap.engine", level="WARNING") as logs:
            self.run_sound("error")
        ws_play.assert_called_once_with(dictap.SOUNDS["error"])
        self.assertIn("repli sur winsound.Beep", "\n".join(logs.output))


class TestSoundLogic(EngineTestCase):
    """Quand chaque son est joué (maintien, mains libres, collage, Échap, erreurs)."""

    def setUp(self):
        self.eng, self.patches = make_engine()
        self.eng._load_target(); drain(self.eng)
        p = mock.patch("dictap._play_sound")
        self.play = p.start()
        self.patches.append(p)
        p = mock.patch("audio.resolve_device", return_value=None)
        p.start()
        self.patches.append(p)
        self.eng._recorder = mock.Mock(is_active=False, peak=0.1)

    def sounds(self):
        return [c.args[0] for c in self.play.call_args_list]

    def job(self, model=None):
        t = time.monotonic()
        return (np.zeros(32000, dtype=np.float32), model or self.eng._model,
                dict(self.eng._model_desc), "fr", 5, {"release": t, "stopped": t})

    def test_hold_mode_has_no_start_sound(self):
        self.eng._start_recording("ptt")
        self.assertEqual(self.sounds(), [])

    def test_handsfree_mode_has_start_sound(self):
        self.eng._start_recording("handsfree")
        self.assertEqual(self.sounds(), ["start"])

    def test_no_sound_on_release(self):
        self.eng._recorder.is_active = True
        self.eng._recorder.stop.return_value = np.zeros(32000, dtype=np.float32)
        self.eng._stop_recording(time.monotonic())
        self.assertEqual(self.sounds(), [])

    def test_too_short_press_is_silent(self):
        self.eng._recorder.is_active = True
        self.eng._recorder.stop.return_value = np.zeros(1600, dtype=np.float32)   # 0,1 s
        self.eng._stop_recording(time.monotonic())
        self.assertEqual(self.sounds(), [])

    def test_confirmation_when_text_is_read(self):
        self.eng._transcribe_and_paste(*self.job())
        self.assertEqual(self.sounds(), ["pasted"])

    def test_error_when_paste_not_confirmed_or_impossible(self):
        self.eng._paste = lambda text: None
        self.eng._transcribe_and_paste(*self.job())
        self.assertEqual(self.sounds(), ["error"])

    def test_error_when_nothing_understood(self):
        self.eng._transcribe_and_paste(*self.job(FakeModel("cuda", text="")))
        self.assertEqual(self.sounds(), ["error"])

    def test_error_when_transcription_fails(self):
        self.eng._busy_transcribing = 1
        self.eng._tjobs.put(self.job(FakeModel("cpu", fail=ValueError("mauvais audio"))))
        self.eng._tjobs.put(None)
        with self.assertLogs("dictap.engine", level="ERROR"):
            self.eng._transcribe_loop()
        self.assertEqual(self.sounds(), ["error"])

    def test_error_when_key_pressed_without_model(self):
        self.eng._model = None
        self.eng._do_action(Action.START_PTT, time.monotonic())
        self.assertEqual(self.sounds(), ["error"])

    def test_escape_cancel_sound(self):
        self.eng._recorder.is_active = True
        self.eng._cancel_recording()
        self.assertEqual(self.sounds(), ["cancel"])

    def test_checkbox_off_means_silence(self):
        self.eng.settings.update(beep=False)
        self.eng._start_recording("handsfree")
        self.eng._transcribe_and_paste(*self.job())
        self.eng._paste = lambda text: None
        self.eng._transcribe_and_paste(*self.job())
        self.assertEqual(self.sounds(), [])


class TestCpuLoad(unittest.TestCase):
    def test_cpu_busy_percent(self):
        self.assertEqual(dictap._cpu_busy_percent((0, 0, 0), (50, 100, 100)), 75.0)
        self.assertIsNone(dictap._cpu_busy_percent(None, (1, 2, 3)))
        self.assertIsNotNone(dictap._system_times())


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    unittest.main()
