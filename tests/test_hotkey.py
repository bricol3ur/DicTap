"""
Tests de l'automate des gestes (hotkey.HotkeyFSM) et du thread du listener.
Aucun hook clavier réel n'est installé.

Lancer :  py -m unittest discover -s tests -v
"""

import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hotkey import (Action, State, HotkeyFSM, HotkeyListener,  # noqa: E402
                    ESC_SCAN_CODE, key_label, is_risky_key)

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
        class Ev:
            event_type = "down"
            scan_code = 58
        t0 = time.perf_counter()
        result = self.listener._on_hotkey(Ev())
        elapsed = time.perf_counter() - t0
        self.assertFalse(result)            # False = touche neutralisée
        self.assertLess(elapsed, 0.01)      # rend la main immédiatement


if __name__ == "__main__":
    unittest.main()
