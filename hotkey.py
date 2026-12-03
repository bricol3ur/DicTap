"""
hotkey.py - détection de la touche de dictée.

Trois parties :
  1. HotkeyFSM      : automate pur (aucune dépendance clavier/audio/Tk), piloté
                      par des horodatages fournis de l'extérieur -> testable.
  2. HotkeyListener : branche l'automate sur la librairie `keyboard`.
                      Le hook système ne fait QUE déposer l'événement dans une
                      file et rendre la main (Windows retire silencieusement un
                      hook bas niveau trop lent : doc LowLevelKeyboardProc,
                      LowLevelHooksTimeout). Un thread dédié consomme la file.
  3. capture_next_key : attend le prochain appui pour choisir une nouvelle touche.

La touche est identifiée par son SCAN CODE (position physique), jamais par son
nom : sur Windows français, `keyboard` nomme Verr Maj « verr.maj » et non
« caps lock » (cause du bug P1).

Gestes :
  - Appui maintenu >= hold_threshold          -> push-to-talk (relâcher = stop)
  - Deux appuis courts en < double_tap_window -> mains libres (appui = stop)
  - Échap pendant un enregistrement           -> annulation (rien n'est collé)
  - Autre touche pendant l'armement           -> appui accidentel, ignoré
"""

import enum
import logging
import queue
import threading
import time

log = logging.getLogger(__name__)

ESC_SCAN_CODE = 1

# Noms lisibles pour les touches courantes (scan codes « set 1 » Windows).
KNOWN_KEY_LABELS = {
    58: "Verr Maj", 70: "Arrêt défil", 69: "Verr Num / Pause",
    59: "F1", 60: "F2", 61: "F3", 62: "F4", 63: "F5", 64: "F6",
    65: "F7", 66: "F8", 67: "F9", 68: "F10", 87: "F11", 88: "F12",
    100: "F13", 101: "F14", 102: "F15", 103: "F16", 104: "F17",
    105: "F18", 106: "F19", 107: "F20", 108: "F21", 109: "F22",
    110: "F23", 118: "F24",
    41: "Touche ²", 57: "Espace", 15: "Tab", 28: "Entrée",
    29: "Ctrl", 42: "Maj gauche", 54: "Maj droite", 56: "Alt / Alt Gr",
    91: "Windows gauche", 92: "Windows droite", 93: "Menu",
}

# Touches déconseillées comme touche de dictée (modificateurs / usage courant).
RISKY_SCAN_CODES = {15, 28, 29, 42, 54, 56, 57, 91, 92}


def key_label(scan_code, fallback_name=None):
    """Nom lisible d'une touche à partir de son scan code."""
    if scan_code in KNOWN_KEY_LABELS:
        return KNOWN_KEY_LABELS[scan_code]
    if fallback_name:
        name = str(fallback_name)
        return name.upper() if len(name) == 1 else name.capitalize()
    return f"Touche n°{scan_code}"


def is_risky_key(scan_code):
    return scan_code in RISKY_SCAN_CODES


# ======================================================================
#  1. Automate
# ======================================================================
class Action(enum.Enum):
    START_PTT = "start_ptt"              # démarrer l'enregistrement (maintien)
    START_HANDSFREE = "start_handsfree"  # démarrer l'enregistrement (mains libres)
    STOP = "stop"                        # arrêter et transcrire
    CANCEL = "cancel"                    # arrêter sans transcrire


class State(enum.Enum):
    IDLE = "idle"
    ARMING = "arming"              # touche enfoncée, seuil pas encore atteint
    PTT = "ptt"                    # enregistrement, touche maintenue
    HANDSFREE = "handsfree"        # enregistrement mains libres
    WAIT_RELEASE = "wait_release"  # on attend le relâchement, sans effet


class HotkeyFSM:
    """
    Automate des gestes. Chaque méthode reçoit l'instant `t` (secondes,
    horloge monotone) et retourne la liste des Actions à exécuter.
    Non thread-safe : appelé depuis un seul thread (celui du listener).
    """

    def __init__(self, hold_threshold_s=0.20, double_tap_window_s=0.35,
                 max_recording_s=600.0):
        self.set_timings(hold_threshold_s, double_tap_window_s, max_recording_s)
        self.state = State.IDLE
        self._key_down = False
        self._down_at = None
        self._last_tap_up_at = None
        self._rec_started_at = None

    def set_timings(self, hold_threshold_s, double_tap_window_s, max_recording_s):
        self.hold_threshold_s = float(hold_threshold_s)
        self.double_tap_window_s = float(double_tap_window_s)
        self.max_recording_s = float(max_recording_s)   # maintien ET mains libres

    @property
    def is_recording(self):
        return self.state in (State.PTT, State.HANDSFREE)

    # ---------- Entrées ----------
    def key_down(self, t):
        if self._key_down:
            return []                    # répétition automatique Windows
        self._key_down = True

        if self.state == State.IDLE:
            if (self._last_tap_up_at is not None
                    and t - self._last_tap_up_at <= self.double_tap_window_s):
                self._last_tap_up_at = None
                self.state = State.HANDSFREE
                self._rec_started_at = t
                return [Action.START_HANDSFREE]
            self._last_tap_up_at = None
            self.state = State.ARMING
            self._down_at = t
            return []

        if self.state == State.HANDSFREE:
            # Appui simple pendant le mains libres -> stop. Le relâchement
            # qui suit ne doit rien déclencher.
            self.state = State.WAIT_RELEASE
            return [Action.STOP]

        return []

    def key_up(self, t):
        if not self._key_down:
            return []
        self._key_down = False

        if self.state == State.ARMING:
            if t - self._down_at < self.hold_threshold_s:
                self._last_tap_up_at = t      # appui court : 1er appui possible
            self.state = State.IDLE
            return []

        if self.state == State.PTT:
            self.state = State.IDLE
            return [Action.STOP]

        if self.state == State.WAIT_RELEASE:
            self.state = State.IDLE
            return []

        # HANDSFREE : relâchement du 2e appui qui a lancé le mode -> ignoré.
        return []

    def other_key_down(self, t, scan_code):
        is_escape = scan_code == ESC_SCAN_CODE

        if self.state == State.IDLE:
            self._last_tap_up_at = None       # frappe entre deux appuis : pas de double appui
            return []

        if self.state == State.ARMING:
            # Combinaison ou appui accidentel : on n'enregistre pas.
            self.state = State.WAIT_RELEASE
            return []

        if self.is_recording and is_escape:
            self.state = State.WAIT_RELEASE if self._key_down else State.IDLE
            self._rec_started_at = None
            return [Action.CANCEL]

        return []

    def tick(self, t):
        """À appeler régulièrement (au plus tard à next_deadline())."""
        if self.state == State.ARMING and t - self._down_at >= self.hold_threshold_s:
            self.state = State.PTT
            self._rec_started_at = t
            return [Action.START_PTT]

        if self.is_recording and t - self._rec_started_at >= self.max_recording_s:
            log.info("Durée max d'enregistrement atteinte (%.0f s, %s) : arrêt auto.",
                     self.max_recording_s, self.state.value)
            # En maintien, la touche est encore enfoncée : son relâchement sera ignoré.
            self.state = State.WAIT_RELEASE if self._key_down else State.IDLE
            return [Action.STOP]

        return []

    def next_deadline(self):
        """Prochain instant où tick() peut produire une action (ou None)."""
        if self.state == State.ARMING:
            return self._down_at + self.hold_threshold_s
        if self.is_recording:
            return self._rec_started_at + self.max_recording_s
        return None

    def reset(self):
        """Remise à zéro (pause, changement de touche). CANCEL si on enregistrait."""
        actions = [Action.CANCEL] if self.is_recording else []
        self.state = State.IDLE
        self._key_down = False
        self._down_at = None
        self._last_tap_up_at = None
        self._rec_started_at = None
        return actions


# ======================================================================
#  2. Listener (branchement sur la librairie keyboard)
# ======================================================================
_STOP = object()


class HotkeyListener:
    """
    Installe les hooks clavier et fait tourner l'automate dans un thread dédié.
    `on_action(action, t)` est appelé depuis ce thread (t = instant monotone de
    l'événement déclencheur) : il doit rendre la main vite (le moteur dépose
    lui-même le travail dans sa propre file).
    """

    def __init__(self, scan_code, suppress, fsm, on_action):
        self.scan_code = int(scan_code)
        self.suppress = bool(suppress)
        self.fsm = fsm
        self.on_action = on_action
        self._events = queue.Queue()
        self._hooks = []
        self._thread = None
        self._running = False

    # ---------- Hooks (thread système : uniquement mettre en file) ----------
    def _on_hotkey(self, event):
        self._events.put(("hotkey", event.event_type, time.monotonic()))
        return not self.suppress     # False = touche neutralisée

    def _on_any(self, event):
        if event.scan_code != self.scan_code and event.event_type == "down":
            self._events.put(("other", event.scan_code, time.monotonic()))

    # ---------- Cycle de vie ----------
    def start(self):
        if self._running:
            return
        import keyboard
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="hotkey-fsm", daemon=True)
        self._thread.start()
        try:
            self._hooks.append(keyboard.hook(self._on_any, suppress=False))
            self._hooks.append(
                keyboard.hook_key(self.scan_code, self._on_hotkey, suppress=self.suppress))
        except Exception:
            self.stop()
            raise
        log.info("Hook clavier installé (scan code %d, neutralisée=%s).",
                 self.scan_code, self.suppress)

    def stop(self):
        """Retire les hooks. Si un enregistrement était en cours, CANCEL est émis."""
        if not self._running:
            return
        import keyboard
        self._running = False
        for remove in self._hooks:
            try:
                keyboard.unhook(remove)
            except Exception:
                log.exception("Échec du retrait d'un hook clavier")
        self._hooks = []
        self._events.put(_STOP)
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=2)
        self._thread = None
        log.info("Hook clavier retiré.")

    def reset(self):
        """Remet l'automate à zéro (depuis n'importe quel thread), sans émettre d'action."""
        self._events.put(("reset", None, time.monotonic()))

    # ---------- Thread automate ----------
    def _loop(self):
        while True:
            deadline = self.fsm.next_deadline()
            timeout = None if deadline is None else max(0.0, deadline - time.monotonic())
            try:
                item = self._events.get(timeout=timeout)
            except queue.Empty:
                item = None
            if item is _STOP:
                now = time.monotonic()
                for action in self.fsm.reset():
                    self._dispatch(action, now)
                return

            if item is not None:
                kind, value, t = item
                if kind == "reset":
                    self.fsm.reset()
                    actions = []
                elif kind == "hotkey":
                    actions = (self.fsm.key_down(t) if value == "down"
                               else self.fsm.key_up(t))
                else:
                    actions = self.fsm.other_key_down(t, value)
                for action in actions:
                    self._dispatch(action, t)

            now = time.monotonic()
            for action in self.fsm.tick(now):
                self._dispatch(action, now)

    def _dispatch(self, action, t):
        try:
            self.on_action(action, t)
        except Exception:
            log.exception("Erreur pendant le traitement de l'action %s", action)


# ======================================================================
#  3. Capture d'une nouvelle touche
# ======================================================================
def capture_next_key(timeout_s=10.0):
    """
    Attend le prochain appui (bloquant : à appeler hors du thread Tk).
    Retourne (scan_code, label) ou None si Échap / délai dépassé.
    La touche capturée est neutralisée pour ne pas agir dans l'app active.
    """
    import keyboard

    captured = {}
    got_down = threading.Event()
    got_up = threading.Event()

    def on_event(event):
        if "scan" not in captured:
            if event.event_type == "down":
                captured["scan"] = event.scan_code
                captured["name"] = event.name
                got_down.set()
                return False
            return True
        if event.scan_code == captured["scan"]:
            if event.event_type == "up":
                got_up.set()
            return False
        return True

    remove = keyboard.hook(on_event, suppress=True)
    try:
        if not got_down.wait(timeout_s):
            return None
        got_up.wait(1.0)
    finally:
        keyboard.unhook(remove)

    scan = captured["scan"]
    if scan == ESC_SCAN_CODE:
        return None
    return scan, key_label(scan, captured.get("name"))
