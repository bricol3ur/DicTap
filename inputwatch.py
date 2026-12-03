"""
Espace automatique entre deux dictées (palier A2).

Un espace est ajouté devant une dictée seulement si elle suit directement la
précédente, au même endroit : même fenêtre, même champ, et AUCUNE touche ni
clic depuis le collage précédent (sinon le curseur a pu bouger : jamais
d'espace en début de ligne).

ActivityWatch installe deux hooks bas niveau (clavier + souris) qui ne font
qu'incrémenter un compteur : aucune touche, aucune position, rien n'est gardé
ni journalisé. Les événements sont toujours transmis (rien n'est bloqué).
Le Ctrl+V envoyé par dictap est marqué « injecté » par Windows : il est ignoré
pendant le collage de dictap (own_input). Hors de ce moment, une touche injectée
par une autre application compte comme une activité (cas le plus sûr).
"""

import ctypes
import logging
import threading
from contextlib import contextmanager
from ctypes import wintypes

log = logging.getLogger("dictap.inputwatch")

# Langues écrites sans espaces entre les mots : jamais d'espace ajouté.
NO_SPACE_LANGUAGES = frozenset({"ja", "zh", "yue", "th", "lo", "km", "my", "bo"})

# Messages Windows
WM_KEYDOWN, WM_SYSKEYDOWN = 0x0100, 0x0104
MOUSE_BUTTON_DOWN = frozenset({0x0201, 0x0204, 0x0207, 0x020B})   # gauche, droit, milieu, X
WM_QUIT = 0x0012
WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
LLKHF_INJECTED = 0x10


# ----------------------------------------------------------------------
#  Règle de décision (pure, testable sans Windows)
# ----------------------------------------------------------------------
def needs_leading_space(enabled, language, last, target, activity):
    """
    last : (cible, compteur, finissait_par_un_blanc) du dernier collage CONFIRMÉ,
           ou None.
    target : (fenêtre, champ) actuels, ou None si inconnus.
    activity : valeur actuelle du compteur, ou None si la surveillance ne tourne pas.
    """
    if not enabled or last is None or target is None or activity is None:
        return False
    if language in NO_SPACE_LANGUAGES:
        return False
    last_target, last_activity, ended_blank = last
    return target == last_target and activity == last_activity and not ended_blank


def counts_key(msg, scan_code, flags, hotkey_scan, own_input):
    """Un appui de touche compte-t-il comme activité ?"""
    if msg not in (WM_KEYDOWN, WM_SYSKEYDOWN):
        return False                        # relâchements ignorés
    if scan_code == hotkey_scan:
        return False                        # la touche de dictée elle-même
    if own_input and flags & LLKHF_INJECTED:
        return False                        # le Ctrl+V de dictap
    return True


def counts_mouse(msg):
    """Seuls les appuis de bouton comptent (ni mouvement, ni molette)."""
    return msg in MOUSE_BUTTON_DOWN


# ----------------------------------------------------------------------
#  Windows
# ----------------------------------------------------------------------
# Instances propres : les signatures posées ailleurs sur windll.user32
# (bibliothèque keyboard, clipboard_win) ne doivent pas interférer.
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("hwndActive", wintypes.HWND), ("hwndFocus", wintypes.HWND),
                ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND),
                ("rcCaret", wintypes.RECT)]


_user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE,
                                      wintypes.DWORD]
_user32.SetWindowsHookExW.restype = wintypes.HHOOK
_user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM,
                                   wintypes.LPARAM]
_user32.CallNextHookEx.restype = LRESULT
_user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
_user32.UnhookWindowsHookEx.restype = wintypes.BOOL
_user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                wintypes.UINT, wintypes.UINT]
_user32.GetMessageW.restype = wintypes.BOOL
_user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM,
                                       wintypes.LPARAM]
_user32.PostThreadMessageW.restype = wintypes.BOOL
_user32.GetForegroundWindow.argtypes = []
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD
_user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]
_user32.GetGUIThreadInfo.restype = wintypes.BOOL
_kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
_kernel32.GetModuleHandleW.restype = wintypes.HMODULE
_kernel32.GetCurrentThreadId.argtypes = []
_kernel32.GetCurrentThreadId.restype = wintypes.DWORD


def focus_target():
    """(fenêtre au premier plan, champ qui a le focus clavier), ou None."""
    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return None
    tid = _user32.GetWindowThreadProcessId(hwnd, None)
    info = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
    focus = info.hwndFocus if tid and _user32.GetGUIThreadInfo(tid, ctypes.byref(info)) else None
    return (int(hwnd), int(focus or 0))


class ActivityWatch:
    """Compteur d'appuis de touche et de clics réels, pour toute la session Windows."""

    def __init__(self, hotkey_scan):
        self.hotkey_scan = hotkey_scan      # modifiable à chaud (changement de touche)
        self._count = 0
        self._own_input = False
        self._thread = None
        self._thread_id = None
        self._ready = threading.Event()
        self._error = None
        # Références gardées : le ramasse-miettes ne doit pas libérer les callbacks.
        self._kb_proc = HOOKPROC(self._on_key)
        self._mouse_proc = HOOKPROC(self._on_mouse)

    @property
    def count(self):
        return self._count

    @contextmanager
    def own_input(self):
        """Pendant ce bloc, les touches injectées (le Ctrl+V de dictap) sont ignorées."""
        self._own_input = True
        try:
            yield
        finally:
            self._own_input = False

    # ---------- Hooks (le plus court possible : Windows retire un hook trop lent)
    def _on_key(self, code, wparam, lparam):
        if code == 0:
            k = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            if counts_key(wparam, k.scanCode, k.flags, self.hotkey_scan, self._own_input):
                self._count += 1
        return _user32.CallNextHookEx(None, code, wparam, lparam)

    def _on_mouse(self, code, wparam, lparam):
        if code == 0 and counts_mouse(wparam):
            self._count += 1
        return _user32.CallNextHookEx(None, code, wparam, lparam)

    # ---------- Cycle de vie
    def start(self, timeout=3.0):
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="activity-watch", daemon=True)
        self._thread.start()
        if not self._ready.wait(timeout):
            raise RuntimeError("surveillance clavier/souris : démarrage trop long")
        if self._error:
            self._thread = None
            raise RuntimeError(self._error)

    def _run(self):
        self._thread_id = _kernel32.GetCurrentThreadId()
        module = _kernel32.GetModuleHandleW(None)
        kb = _user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kb_proc, module, 0)
        mouse = _user32.SetWindowsHookExW(WH_MOUSE_LL, self._mouse_proc, module, 0)
        if not kb or not mouse:
            self._error = f"installation des hooks impossible (erreur {ctypes.get_last_error()})"
            for h in (kb, mouse):
                if h:
                    _user32.UnhookWindowsHookEx(h)
            self._ready.set()
            return
        self._ready.set()
        msg = wintypes.MSG()
        while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        _user32.UnhookWindowsHookEx(kb)
        _user32.UnhookWindowsHookEx(mouse)

    def stop(self, timeout=2.0):
        thread = self._thread
        if thread is None:
            return
        if self._thread_id:
            _user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        thread.join(timeout)
        self._thread = None
