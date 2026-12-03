"""
winhook.py - hooks bas niveau Windows (ctypes) et liste des processus.

KeyboardHook est RÉINSTALLABLE : Windows appelle en premier le hook installé le
plus récemment. Un lecteur d'écran (NVDA…) démarré après dictap passe donc
devant lui et voit la touche de dictée avant qu'elle soit neutralisée.
Réinstaller le hook remet dictap en tête de chaîne (palier A3).

La bibliothèque `keyboard` ne le permet pas : elle installe un seul hook par
processus et n'en garde pas le handle (impossible à retirer).
"""

import ctypes
import logging
import threading
from ctypes import wintypes

log = logging.getLogger(__name__)

# Instances propres : les signatures posées ailleurs sur windll.user32
# (bibliothèque keyboard, clipboard_win) ne doivent pas interférer.
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x0100, 0x0101, 0x0104, 0x0105
WM_QUIT, WM_APP = 0x0012, 0x8000
LLKHF_INJECTED = 0x10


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


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]


def _sig(fn, args, res):
    fn.argtypes, fn.restype = args, res


_sig(user32.SetWindowsHookExW, [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD],
     wintypes.HHOOK)
_sig(user32.CallNextHookEx, [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM],
     LRESULT)
_sig(user32.UnhookWindowsHookEx, [wintypes.HHOOK], wintypes.BOOL)
_sig(user32.GetMessageW, [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT,
                          wintypes.UINT], wintypes.BOOL)
_sig(user32.PostThreadMessageW, [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM,
                                 wintypes.LPARAM], wintypes.BOOL)
_sig(user32.GetForegroundWindow, [], wintypes.HWND)
_sig(user32.GetWindowThreadProcessId, [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)],
     wintypes.DWORD)
_sig(user32.GetGUIThreadInfo, [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)], wintypes.BOOL)
_sig(kernel32.GetModuleHandleW, [wintypes.LPCWSTR], wintypes.HMODULE)
_sig(kernel32.GetCurrentThreadId, [], wintypes.DWORD)
_sig(kernel32.CreateToolhelp32Snapshot, [wintypes.DWORD, wintypes.DWORD], wintypes.HANDLE)
_sig(kernel32.Process32FirstW, [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)], wintypes.BOOL)
_sig(kernel32.Process32NextW, [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)], wintypes.BOOL)
_sig(kernel32.CloseHandle, [wintypes.HANDLE], wintypes.BOOL)

TH32CS_SNAPPROCESS = 0x2
INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value


def list_processes():
    """[(pid, nom de l'exécutable en minuscules)] des processus en cours."""
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        raise OSError(ctypes.get_last_error(), "CreateToolhelp32Snapshot")
    try:
        entry = PROCESSENTRY32W(dwSize=ctypes.sizeof(PROCESSENTRY32W))
        out = []
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            out.append((entry.th32ProcessID, entry.szExeFile.lower()))
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
        return out
    finally:
        kernel32.CloseHandle(snap)


class KeyboardHook:
    """
    Hook clavier bas niveau dans un thread dédié, réinstallable à chaud.

    handler(msg, scan_code, vk, flags) -> True pour BLOQUER l'événement.
    Il est appelé dans le thread du hook : il doit rendre la main tout de suite
    (Windows retire sans prévenir un hook trop lent).

    reinstall() installe un NOUVEAU hook (en tête de chaîne) avant de retirer
    l'ancien : aucun trou. Pendant ce court recouvrement, l'ancien hook ne
    traite plus rien (numéro de génération) : pas d'événement en double.
    """

    def __init__(self, handler, name="keyboard-hook"):
        self.handler = handler
        self.name = name
        self._thread = None
        self._thread_id = None
        self._ready = threading.Event()
        self._error = None
        self._gen = 0
        self._hook = None
        self._procs = {}               # génération -> callback (gardé en vie)
        self.installs = 0              # nombre d'installations (journal, tests)

    def start(self, timeout=3.0):
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name=self.name, daemon=True)
        self._thread.start()
        if not self._ready.wait(timeout):
            raise RuntimeError("hook clavier : démarrage trop long")
        if self._error:
            self._thread = None
            raise RuntimeError(self._error)

    def reinstall(self):
        """Remet le hook en tête de chaîne (depuis n'importe quel thread)."""
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_APP, 0, 0)

    def stop(self, timeout=2.0):
        thread = self._thread
        if thread is None:
            return
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if thread is not threading.current_thread():
            thread.join(timeout)
        self._thread = None

    # ---------- Thread du hook
    def _make_proc(self, gen):
        def proc(code, wparam, lparam):
            if code == 0 and gen == self._gen:
                k = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                try:
                    if self.handler(wparam, k.scanCode, k.vkCode, k.flags):
                        return 1
                except Exception:
                    log.exception("Erreur dans le hook clavier")
            return user32.CallNextHookEx(None, code, wparam, lparam)
        return HOOKPROC(proc)

    def _install(self):
        gen = self._gen + 1
        proc = self._make_proc(gen)
        hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, proc,
                                        kernel32.GetModuleHandleW(None), 0)
        if not hook:
            return False
        old_hook, old_gen = self._hook, self._gen
        self._procs[gen] = proc
        self._hook, self._gen = hook, gen     # le nouveau traite, l'ancien laisse passer
        if old_hook:
            user32.UnhookWindowsHookEx(old_hook)
            self._procs.pop(old_gen, None)
        self.installs += 1
        return True

    def _run(self):
        self._thread_id = kernel32.GetCurrentThreadId()
        if not self._install():
            self._error = f"installation du hook impossible (erreur {ctypes.get_last_error()})"
            self._ready.set()
            return
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_APP:
                if self._install():
                    log.info("Hook clavier réinstallé (en tête de chaîne).")
                else:
                    log.warning("Réinstallation du hook clavier impossible (erreur %s) : "
                                "l'ancien reste actif.", ctypes.get_last_error())
        if self._hook:
            user32.UnhookWindowsHookEx(self._hook)
            self._hook = None
