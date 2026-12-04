"""
Tests de l'automate des gestes (hotkey.HotkeyFSM), du thread du listener,
du classement des touches et de la surveillance des lecteurs d'écran.
Aucun hook clavier réel n'est installé, sauf le test opt-in (F24) :
  set DICTAP_HOOK_TESTS=1
  .venv\\Scripts\\python.exe -m unittest tests.test_hotkey -v

Lancer :  .venv\\Scripts\\python.exe -m unittest discover -s tests -v
"""

import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hotkey import (Action, State, HotkeyFSM, HotkeyListener,  # noqa: E402
                    ScreenReaderWatch, classify_key, ESC_SCAN_CODE, key_label,
                    is_risky_key)

HOLD = 0.20
WINDOW = 0.35
MAX = 600.0
OTHER_KEY = 30   # « a » / « q »


def make_fsm():
    return HotkeyFSM(HOLD, WINDOW, MAX)


def run_until(fsm, t_end, step=0.01, t_start=0.0):
    """Simule les appels périodiques à tick() entre t_start et t_end."""
    actions = []
    t = t_start
    while t <= t_end + 1e-9:
        actions += fsm.tick(t)
        t += step
    return actions


class TestPushToTalk(unittest.TestCase):

    def test_hold_starts_then_release_stops(self):
        fsm = make_fsm()
        self.assertEqual(fsm.key_down(0.0), [])
        self.assertEqual(fsm.state, State.ARMING)
        self.assertEqual(fsm.tick(0.19), [])
        self.assertEqual(fsm.tick(0.20), [Action.START_PTT])
        self.assertEqual(fsm.state, State.PTT)
        self.assertEqual(fsm.key_up(2.0), [Action.STOP])
        self.assertEqual(fsm.state, State.IDLE)

    def test_next_deadline_while_arming(self):
        fsm = make_fsm()
        fsm.key_down(1.0)
        self.assertAlmostEqual(fsm.next_deadline(), 1.0 + HOLD)
        fsm.key_up(1.05)
        self.assertIsNone(fsm.next_deadline())

    def test_autorepeat_ignored(self):
        fsm = make_fsm()
        fsm.key_down(0.0)
        fsm.tick(0.25)
        for t in (0.5, 0.53, 0.56):          # répétitions Windows
            self.assertEqual(fsm.key_down(t), [])
        self.assertEqual(fsm.state, State.PTT)
        self.assertEqual(fsm.key_up(1.0), [Action.STOP])

    def test_other_key_during_arming_cancels_silently(self):
        fsm = make_fsm()
        fsm.key_down(0.0)
        self.assertEqual(fsm.other_key_down(0.05, OTHER_KEY), [])
        self.assertEqual(run_until(fsm, 1.0), [])     # pas de démarrage
        self.assertEqual(fsm.key_up(1.0), [])
        self.assertEqual(fsm.state, State.IDLE)

    def test_other_key_during_ptt_does_not_stop(self):
        fsm = make_fsm()
        fsm.key_down(0.0)
        fsm.tick(0.2)
        self.assertEqual(fsm.other_key_down(0.5, OTHER_KEY), [])
        self.assertEqual(fsm.state, State.PTT)

    def test_escape_during_ptt_cancels_and_release_is_silent(self):
        fsm = make_fsm()
        fsm.key_down(0.0)
        fsm.tick(0.2)
        self.assertEqual(fsm.other_key_down(0.8, ESC_SCAN_CODE), [Action.CANCEL])
        self.assertEqual(fsm.state, State.WAIT_RELEASE)
        self.assertEqual(fsm.key_up(1.0), [])
        self.assertEqual(fsm.state, State.IDLE)

    def test_release_after_ptt_is_not_first_tap(self):
        fsm = make_fsm()
        fsm.key_down(0.0)
        fsm.tick(0.2)
        fsm.key_up(1.0)
        # Appui rapide juste après : ne doit PAS lancer le mains libres
        self.assertEqual(fsm.key_down(1.1), [])
        self.assertEqual(fsm.state, State.ARMING)


class TestTaps(unittest.TestCase):

    def test_single_short_tap_does_nothing(self):
        fsm = make_fsm()
        fsm.key_down(0.0)
        self.assertEqual(fsm.key_up(0.08), [])
        self.assertEqual(run_until(fsm, 2.0, t_start=0.08), [])
        self.assertEqual(fsm.state, State.IDLE)

    def test_double_tap_starts_handsfree(self):
        fsm = make_fsm()
        fsm.key_down(0.0)
        fsm.key_up(0.08)
        self.assertEqual(fsm.key_down(0.30), [Action.START_HANDSFREE])
        self.assertEqual(fsm.state, State.HANDSFREE)
        # Le relâchement du 2e appui ne stoppe pas
        self.assertEqual(fsm.key_up(0.38), [])
        self.assertEqual(fsm.state, State.HANDSFREE)

    def test_double_tap_window_boundary(self):
        fsm = make_fsm()
        fsm.key_down(0.0)
        fsm.key_up(0.10)
        self.assertEqual(fsm.key_down(0.10 + WINDOW), [Action.START_HANDSFREE])

    def test_taps_too_far_apart(self):
        fsm = make_fsm()
        fsm.key_down(0.0)
        fsm.key_up(0.10)
        self.assertEqual(fsm.key_down(0.10 + WINDOW + 0.01), [])
        self.assertEqual(fsm.state, State.ARMING)

    def test_typing_between_taps_breaks_double_tap(self):
        fsm = make_fsm()
        fsm.key_down(0.0)
        fsm.key_up(0.08)
        fsm.other_key_down(0.15, OTHER_KEY)
        self.assertEqual(fsm.key_down(0.25), [])
        self.assertEqual(fsm.state, State.ARMING)

    def test_long_first_press_is_not_a_tap(self):
        # 1er appui long (=> PTT), puis appui rapide : pas de mains libres
        fsm = make_fsm()
        fsm.key_down(0.0)
        fsm.tick(0.2)
        fsm.key_up(0.5)
        self.assertEqual(fsm.key_down(0.6), [])


class TestHandsFree(unittest.TestCase):

    def start_handsfree(self, fsm):
        fsm.key_down(0.0)
        fsm.key_up(0.08)
        fsm.key_down(0.25)
        fsm.key_up(0.32)
        self.assertEqual(fsm.state, State.HANDSFREE)

    def test_single_press_stops(self):
        fsm = make_fsm()
        self.start_handsfree(fsm)
        self.assertEqual(fsm.tick(30.0), [])
        self.assertEqual(fsm.key_down(30.0), [Action.STOP])
        self.assertEqual(fsm.key_up(30.1), [])
        self.assertEqual(fsm.state, State.IDLE)

    def test_stop_press_is_not_first_tap(self):
        fsm = make_fsm()
        self.start_handsfree(fsm)
        fsm.key_down(30.0)
        fsm.key_up(30.08)
        # Un appui juste après l'arrêt ne relance pas le mains libres
        self.assertEqual(fsm.key_down(30.2), [])
        self.assertEqual(fsm.state, State.ARMING)

    def test_other_keys_do_not_stop(self):
        fsm = make_fsm()
        self.start_handsfree(fsm)
        self.assertEqual(fsm.other_key_down(5.0, OTHER_KEY), [])
        self.assertEqual(fsm.state, State.HANDSFREE)

    def test_escape_cancels(self):
        fsm = make_fsm()
        self.start_handsfree(fsm)
        self.assertEqual(fsm.other_key_down(5.0, ESC_SCAN_CODE), [Action.CANCEL])
        self.assertEqual(fsm.state, State.IDLE)

    def test_max_duration_auto_stop(self):
        fsm = make_fsm()
        self.start_handsfree(fsm)
        self.assertAlmostEqual(fsm.next_deadline(), 0.25 + MAX)
        self.assertEqual(fsm.tick(0.25 + MAX - 0.01), [])
        self.assertEqual(fsm.tick(0.25 + MAX), [Action.STOP])
        self.assertEqual(fsm.state, State.IDLE)


class TestMaxDurationPushToTalk(unittest.TestCase):

    def test_ptt_auto_stop_and_release_ignored(self):
        fsm = make_fsm()
        fsm.key_down(0.0)
        fsm.tick(0.2)                                  # PTT démarré à 0.2
        self.assertAlmostEqual(fsm.next_deadline(), 0.2 + MAX)
        self.assertEqual(fsm.tick(0.2 + MAX - 0.01), [])
        self.assertEqual(fsm.tick(0.2 + MAX), [Action.STOP])
        self.assertEqual(fsm.state, State.WAIT_RELEASE)   # touche toujours enfoncée
        self.assertEqual(fsm.key_up(0.2 + MAX + 5), [])   # relâchement ignoré
        self.assertEqual(fsm.state, State.IDLE)


class TestReset(unittest.TestCase):

    def test_reset_while_recording_cancels(self):
        fsm = make_fsm()
        fsm.key_down(0.0)
        fsm.tick(0.2)
        self.assertEqual(fsm.reset(), [Action.CANCEL])
        self.assertEqual(fsm.state, State.IDLE)

    def test_reset_idle_no_action(self):
        self.assertEqual(make_fsm().reset(), [])

    def test_key_up_without_down_ignored(self):
        fsm = make_fsm()
        self.assertEqual(fsm.key_up(1.0), [])
        self.assertEqual(fsm.state, State.IDLE)

    def test_set_timings(self):
        fsm = make_fsm()
        fsm.set_timings(0.5, 0.6, 20)
        fsm.key_down(0.0)
        self.assertEqual(fsm.tick(0.4), [])
        self.assertEqual(fsm.tick(0.5), [Action.START_PTT])


class TestLabels(unittest.TestCase):

    def test_labels(self):
        self.assertEqual(key_label(58), "Verr Maj")
        self.assertEqual(key_label(66), "F8")
        self.assertEqual(key_label(16, "a"), "A")
        self.assertEqual(key_label(999), "Touche n°999")

    def test_risky(self):
        self.assertTrue(is_risky_key(29))
        self.assertFalse(is_risky_key(58))


class TestListenerThread(unittest.TestCase):
    """Fait tourner la boucle du listener avec de faux événements (sans hook)."""

    def setUp(self):
        self.actions = []
        self.done = threading.Event()
        fsm = HotkeyFSM(0.05, 0.30, 600)
        self.listener = HotkeyListener(58, True, fsm, self._on_action)
        self.thread = threading.Thread(target=self.listener._loop, daemon=True)
        self.thread.start()

    def tearDown(self):
        from hotkey import _STOP
        self.listener._events.put(_STOP)
        self.thread.join(timeout=2)
        self.assertFalse(self.thread.is_alive())

    def _on_action(self, action, t):
        self.assertIsInstance(t, float)
        self.actions.append(action)
        if action in (Action.STOP, Action.CANCEL):
            self.done.set()

    def put(self, kind, value):
        self.listener._events.put((kind, value, time.monotonic()))

    def test_hold_fires_on_deadline_without_new_event(self):
        self.put("hotkey", "down")
        time.sleep(0.15)                    # aucun événement : le timeout doit déclencher
        self.assertEqual(self.actions, [Action.START_PTT])
        self.put("hotkey", "up")
        self.assertTrue(self.done.wait(1))
        self.assertEqual(self.actions, [Action.START_PTT, Action.STOP])

    def test_stop_while_recording_emits_cancel(self):
        from hotkey import _STOP
        self.put("hotkey", "down")
        time.sleep(0.15)
        self.listener._events.put(_STOP)
        self.thread.join(timeout=2)
        self.assertEqual(self.actions, [Action.START_PTT, Action.CANCEL])
        # tearDown renvoie _STOP : le thread est déjà terminé, sans effet
        self.listener._events = type(self.listener._events)()

    def test_reset_clears_state_without_action(self):
        self.put("hotkey", "down")
        time.sleep(0.15)                    # PTT démarré
        self.assertEqual(self.actions, [Action.START_PTT])
        self.listener.reset()
        time.sleep(0.1)
        self.assertEqual(self.listener.fsm.state, State.IDLE)
        self.put("hotkey", "up")            # relâchement après reset : rien
        time.sleep(0.1)
        self.assertEqual(self.actions, [Action.START_PTT])

    def test_hook_callback_suppresses_and_only_enqueues(self):
        self.listener._shift_down = lambda: False
        t0 = time.perf_counter()
        result = self.listener._on_key_event(WM_KEYDOWN, 58, 0x14, 0)
        elapsed = time.perf_counter() - t0
        self.assertTrue(result)             # True = touche neutralisée (bloquée)
        self.assertLess(elapsed, 0.01)      # rend la main immédiatement


WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x0100, 0x0101, 0x0104, 0x0105


class TestShiftBypassAndCapsReset(unittest.TestCase):
    """Maj + Verr Maj = fonction normale ; LED éteinte au premier démarrage."""

    def setUp(self):
        from hotkey import HotkeyListener, HotkeyFSM
        self.listener = HotkeyListener(58, True, HotkeyFSM(), lambda a, t: None)
        self.shift = False
        self.listener._shift_down = lambda: self.shift

    def test_plain_press_is_blocked_and_queued(self):
        self.assertTrue(self.listener._on_key_event(WM_KEYDOWN, 58, 0x14, 0))
        self.assertTrue(self.listener._on_key_event(WM_KEYUP, 58, 0x14, 0x80))
        self.assertEqual(self.listener._events.qsize(), 2)

    def test_shift_press_passes_to_windows_and_is_not_a_dictation(self):
        self.shift = True
        self.assertFalse(self.listener._on_key_event(WM_KEYDOWN, 58, 0x14, 0))
        self.assertFalse(self.listener._on_key_event(WM_KEYUP, 58, 0x14, 0x80))
        self.assertEqual(self.listener._events.qsize(), 0)

    def test_up_follows_down_even_if_shift_released_first(self):
        self.shift = True
        self.listener._on_key_event(WM_KEYDOWN, 58, 0x14, 0)
        self.shift = False                                   # Maj relâchée avant Verr Maj
        self.assertFalse(self.listener._on_key_event(WM_KEYUP, 58, 0x14, 0x80))
        self.assertEqual(self.listener._events.qsize(), 0)
        self.assertTrue(self.listener._on_key_event(WM_KEYDOWN, 58, 0x14, 0))   # normal ensuite

    def test_other_keys_unaffected_by_shift(self):
        self.shift = True
        self.assertFalse(self.listener._on_key_event(WM_KEYDOWN, 30, 0x41, 0))
        self.assertEqual(self.listener._events.qsize(), 1)   # compté comme « autre touche »

    def test_caps_lock_reset_once_only_for_caps_hotkey(self):
        import hotkey
        calls = []
        hotkey._caps_checked = False
        self.assertTrue(hotkey.reset_caps_lock_once(58, lambda: True, lambda: calls.append(1)))
        self.assertEqual(calls, [1])
        self.assertFalse(hotkey.reset_caps_lock_once(58, lambda: True, lambda: calls.append(2)))
        hotkey._caps_checked = False
        self.assertFalse(hotkey.reset_caps_lock_once(70, lambda: True, lambda: calls.append(3)))
        hotkey._caps_checked = False
        self.assertFalse(hotkey.reset_caps_lock_once(58, lambda: False, lambda: calls.append(4)))
        self.assertEqual(calls, [1])
        hotkey._caps_checked = True


class TestClassifyKey(unittest.TestCase):
    """Palier A3 : mêmes règles que la bibliothèque keyboard utilisée avant."""

    def test_hotkey_down_up_blocked_when_suppressed(self):
        self.assertEqual(classify_key(WM_KEYDOWN, 58, 0x14, 0, 58, True),
                         (("hotkey", "down"), True))
        self.assertEqual(classify_key(WM_KEYUP, 58, 0x14, 0x80, 58, True),
                         (("hotkey", "up"), True))

    def test_hotkey_passes_when_not_suppressed(self):
        self.assertEqual(classify_key(WM_KEYDOWN, 58, 0x14, 0, 58, False),
                         (("hotkey", "down"), False))

    def test_other_keys_never_blocked(self):
        self.assertEqual(classify_key(WM_KEYDOWN, 1, 0x1B, 0, 58, True), (("other", 1), False))
        self.assertEqual(classify_key(WM_SYSKEYDOWN, 15, 0x09, 0, 58, True),
                         (("other", 15), False))
        self.assertEqual(classify_key(WM_KEYUP, 1, 0x1B, 0x80, 58, True), (None, False))

    def test_scan_code_zero_uses_negative_vk(self):
        self.assertEqual(classify_key(WM_KEYDOWN, 0, 0x41, 0x10, 58, True),
                         (("other", -0x41), False))

    def test_unicode_packets_and_fake_alt_ignored(self):
        self.assertEqual(classify_key(WM_KEYDOWN, 0, 0xE7, 0x10, 58, True), (None, False))
        self.assertEqual(classify_key(WM_KEYDOWN, 56, 0x12, 0x30, 58, True), (None, False))


class TestScreenReaderWatch(unittest.TestCase):
    """Palier A3 : réinstallation 3 s et 10 s après l'apparition d'un lecteur d'écran."""

    def setUp(self):
        self.w = ScreenReaderWatch(on_due=lambda: None)

    def test_nothing_without_screen_reader(self):
        for t in range(0, 30, 2):
            self.assertFalse(self.w.step(t, [(4, "explorer.exe"), (8, "sublime_text.exe")]))

    def test_new_nvda_triggers_twice(self):
        procs = [(4, "explorer.exe")]
        self.assertFalse(self.w.step(0, procs))
        procs = procs + [(50, "nvda.exe")]
        due = [t for t in range(2, 30, 2) if self.w.step(t, procs)]
        self.assertEqual(due, [6, 12])          # 2 + 3 s -> 6 ; 2 + 10 s -> 12

    def test_narrator_and_jaws_watched(self):
        for name in ("narrator.exe", "jfw.exe"):
            w = ScreenReaderWatch(on_due=lambda: None)
            w.step(0, [])
            due = [t for t in range(1, 15) if w.step(t, [(9, name)])]
            self.assertEqual(due, [4, 11], name)

    def test_already_running_at_start_is_handled(self):
        due = [t for t in range(0, 15) if self.w.step(t, [(50, "nvda.exe")])]
        self.assertEqual(due, [3, 10])

    def test_restart_of_nvda_is_new_process(self):
        self.w.step(0, [(50, "nvda.exe")])
        for t in range(1, 20):
            self.w.step(t, [(50, "nvda.exe")])
        self.assertFalse(self.w.step(20, []))               # NVDA quitté
        due = [t for t in range(21, 40) if self.w.step(t, [(77, "nvda.exe")])]
        self.assertEqual(due, [24, 31])

    def test_thread_calls_on_due(self):
        called = threading.Event()
        w = ScreenReaderWatch(on_due=called.set, list_procs=lambda: [(1, "nvda.exe")],
                              interval_s=0.02, delays_s=(0.05,))
        w.start()
        try:
            self.assertTrue(called.wait(2))
        finally:
            w.stop()


@unittest.skipUnless(os.environ.get("DICTAP_HOOK_TESTS") == "1",
                     "vrais hooks Windows : set DICTAP_HOOK_TESTS=1")
class TestRealReinstall(unittest.TestCase):
    """
    Reproduit le problème NVDA sans NVDA, avec F24 (aucun effet dans les
    applications, et bloquée par dictap) : un hook « étranger » installé APRÈS
    dictap voit la touche ; après reinstall(), il ne la voit plus.
    """

    F24 = 118

    def setUp(self):
        import keyboard
        from winhook import KeyboardHook
        self.keyboard = keyboard
        self.actions = []
        self.listener = HotkeyListener(self.F24, True, HotkeyFSM(0.05, 0.30, 600),
                                       lambda a, t: self.actions.append(a))
        self.listener.start()
        self.addCleanup(self.listener.stop)
        self.foreign_seen = []

        def foreign(msg, scan, vk, flags):
            if scan == self.F24 and msg == WM_KEYDOWN:
                self.foreign_seen.append(scan)
            return False                                # laisse toujours passer
        self.foreign = KeyboardHook(foreign, name="foreign-hook")
        self.foreign.start()
        self.addCleanup(self.foreign.stop)

    def hold_f24(self):
        self.actions.clear()
        self.foreign_seen.clear()
        self.keyboard.press(self.F24)
        time.sleep(0.15)
        self.keyboard.release(self.F24)
        end = time.monotonic() + 1.0
        while time.monotonic() < end and Action.STOP not in self.actions:
            time.sleep(0.02)

    def test_reinstall_puts_dictap_back_first(self):
        self.hold_f24()
        self.assertEqual(self.actions, [Action.START_PTT, Action.STOP])
        self.assertTrue(self.foreign_seen, "le hook étranger, installé après, voit F24")

        self.listener.reinstall()
        end = time.monotonic() + 1.0
        while time.monotonic() < end and self.listener._hook.installs < 2:
            time.sleep(0.02)
        self.assertEqual(self.listener._hook.installs, 2)

        self.hold_f24()
        self.assertEqual(self.actions, [Action.START_PTT, Action.STOP])   # pas de doublon
        self.assertEqual(self.foreign_seen, [], "après reinstall, dictap passe devant")


if __name__ == "__main__":
    unittest.main()
