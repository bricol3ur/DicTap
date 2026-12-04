"""
clipboard_win.py - collage fiable par « rendu différé » du presse-papiers Windows.

Problème corrigé (point 2, mécanisme reproduit le 2026-12-03) : l'ancienne
méthode remettait l'ancien presse-papiers 400 ms après Ctrl+V ; une
application qui lisait plus tard collait l'ANCIEN texte.

Méthode (API Win32 documentée : SetClipboardData avec un handle NULL) :
  1. dictap devient propriétaire du presse-papiers et annonce du texte
     SANS le fournir (rendu différé) ;
  2. Ctrl+V est envoyé ;
  3. quand une application lit le texte, Windows envoie WM_RENDERFORMAT à
     dictap, qui fournit le texte à cet instant précis -> on SAIT quand la
     cible a lu ;
  4. ensuite seulement (+ marge), l'ancien contenu texte est restauré ;
  5. si personne ne lit en 3 s : pas de restauration, la dictée reste
     disponible (Ctrl+V manuel) ;
  6. si une autre application copie entre-temps (WM_DESTROYCLIPBOARD) :
     pas de restauration (on n'écrase pas sa copie).

Confidentialité : formats documentés par Microsoft ajoutés à chaque écriture
(« Clipboard formats » > cloud clipboard and clipboard history) :
  - ExcludeClipboardContentFromMonitorProcessing : ignoré par l'historique,
    le cloud et les autres moniteurs de presse-papiers ;
  - CanIncludeInClipboardHistory = 0 ; CanUploadToCloudClipboard = 0.

Le texte n'est jamais journalisé.
"""

import ctypes
import itertools
import logging
import threading
import time
from ctypes import wintypes

log = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
HGLOBAL = ctypes.c_void_p
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                             wintypes.LPARAM)

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_RENDERFORMAT = 0x0305
WM_RENDERALLFORMATS = 0x0306
WM_DESTROYCLIPBOARD = 0x0307
WM_APP_CMD = 0x8000 + 1          # WM_APP + 1
HWND_MESSAGE = wintypes.HWND(-3)

PRIVACY_FORMATS = ("ExcludeClipboardContentFromMonitorProcessing",
                   "CanIncludeInClipboardHistory", "CanUploadToCloudClipboard")


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]


def _sig(fn, argtypes, restype):
    fn.argtypes, fn.restype = argtypes, restype


_sig(user32.RegisterClassW, [ctypes.POINTER(WNDCLASSW)], wintypes.ATOM)
_sig(user32.UnregisterClassW, [wintypes.LPCWSTR, wintypes.HINSTANCE], wintypes.BOOL)
_sig(user32.CreateWindowExW, [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
                              wintypes.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                              ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                              wintypes.HINSTANCE, wintypes.LPVOID], wintypes.HWND)
_sig(user32.DefWindowProcW, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM],
     LRESULT)
_sig(user32.GetMessageW, [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT,
                          wintypes.UINT], wintypes.BOOL)
_sig(user32.TranslateMessage, [ctypes.POINTER(wintypes.MSG)], wintypes.BOOL)
_sig(user32.DispatchMessageW, [ctypes.POINTER(wintypes.MSG)], LRESULT)
_sig(user32.SendMessageW, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM],
     LRESULT)
_sig(user32.PostMessageW, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM],
     wintypes.BOOL)
_sig(user32.DestroyWindow, [wintypes.HWND], wintypes.BOOL)
_sig(user32.PostQuitMessage, [ctypes.c_int], None)
_sig(user32.OpenClipboard, [wintypes.HWND], wintypes.BOOL)
_sig(user32.CloseClipboard, [], wintypes.BOOL)
_sig(user32.EmptyClipboard, [], wintypes.BOOL)
_sig(user32.SetClipboardData, [wintypes.UINT, wintypes.HANDLE], wintypes.HANDLE)
_sig(user32.GetClipboardData, [wintypes.UINT], wintypes.HANDLE)
_sig(user32.IsClipboardFormatAvailable, [wintypes.UINT], wintypes.BOOL)
_sig(user32.CountClipboardFormats, [], ctypes.c_int)
_sig(user32.EnumClipboardFormats, [wintypes.UINT], wintypes.UINT)
_sig(user32.RegisterClipboardFormatW, [wintypes.LPCWSTR], wintypes.UINT)
_sig(user32.GetClipboardOwner, [], wintypes.HWND)
_sig(user32.GetOpenClipboardWindow, [], wintypes.HWND)
_sig(user32.GetForegroundWindow, [], wintypes.HWND)
_sig(user32.GetWindowThreadProcessId, [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)],
     wintypes.DWORD)
_sig(kernel32.GlobalAlloc, [wintypes.UINT, ctypes.c_size_t], HGLOBAL)
_sig(kernel32.GlobalLock, [HGLOBAL], ctypes.c_void_p)
_sig(kernel32.GlobalUnlock, [HGLOBAL], wintypes.BOOL)
_sig(kernel32.GlobalFree, [HGLOBAL], HGLOBAL)
_sig(kernel32.GetModuleHandleW, [wintypes.LPCWSTR], wintypes.HMODULE)


# ----------------------------------------------------------------------
#  Fonctions de bas niveau
# ----------------------------------------------------------------------
def _open_clipboard(hwnd=None, timeout=1.0):
    """OpenClipboard avec nouvelles tentatives (une autre app peut l'occuper)."""
    end = time.monotonic() + timeout
    while True:
        if user32.OpenClipboard(hwnd):
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(0.01)


def _alloc(data: bytes):
    h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not h:
        raise MemoryError("GlobalAlloc a échoué")
    p = kernel32.GlobalLock(h)
    ctypes.memmove(p, data, len(data))
    kernel32.GlobalUnlock(h)
    return h


def _set_data(fmt, data: bytes):
    h = _alloc(data)
    if not user32.SetClipboardData(fmt, h):
        kernel32.GlobalFree(h)
        raise OSError(f"SetClipboardData({fmt}) a échoué ({ctypes.get_last_error()})")


def _text_bytes(text):
    return (text + "\0").encode("utf-16-le")


def _pid_of(hwnd):
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value or None


def privacy_format_ids():
    return {name: user32.RegisterClipboardFormatW(name) for name in PRIVACY_FORMATS}


def clipboard_kind():
    """'empty', 'text' ou 'other' (image, fichiers... sans texte)."""
    if user32.CountClipboardFormats() == 0:
        return "empty"
    return "text" if user32.IsClipboardFormatAvailable(CF_UNICODETEXT) else "other"


def read_text(timeout=1.0):
    """Texte du presse-papiers, ou None (pas de texte / presse-papiers occupé)."""
    if not _open_clipboard(None, timeout):
        return None
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return None
        p = kernel32.GlobalLock(h)
        if not p:
            return None
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


def available_formats():
    """Identifiants des formats présents (sans lire les données)."""
    if not _open_clipboard(None):
        return []
    try:
        out, fmt = [], 0
        while True:
            fmt = user32.EnumClipboardFormats(fmt)
            if not fmt:
                return out
            out.append(fmt)
    finally:
        user32.CloseClipboard()


# ----------------------------------------------------------------------
#  Propriétaire du presse-papiers (fenêtre invisible + thread dédié)
# ----------------------------------------------------------------------
class _Job:
    def __init__(self, text):
        self.text = text
        self.rendered = threading.Event()
        self.lost = threading.Event()
        self.t_render = None
        self.reader_pid = None


class PasteResult:
    def __init__(self):
        self.rendered = False          # la cible a lu le texte
        self.t_sent = None             # instant (monotone) de l'envoi de Ctrl+V
        self.t_render = None           # instant de la lecture par la cible
        self.render_delay_ms = None
        self.reader_is_foreground = None
        self.previous_kind = None      # 'empty' | 'text' | 'other'
        self.restored = False
        self.lost = False              # une autre application a copié entre-temps

    def summary(self):
        return (f"lu={self.rendered} délai={self.render_delay_ms} ms "
                f"lecteur=app active:{self.reader_is_foreground} "
                f"ancien={self.previous_kind} restauré={self.restored} "
                f"remplacé par une autre app={self.lost}")


class DelayedClipboard:
    """Une instance par processus suffit. Méthodes publiques thread-safe."""

    _counter = itertools.count()

    def __init__(self):
        self._job = None
        self._cmd = None
        self._cmd_result = None
        self._lock = threading.Lock()          # un collage à la fois
        self._ready = threading.Event()
        self._formats = privacy_format_ids()
        self._class_name = f"dictap_clipboard_{next(self._counter)}"
        self._wndproc_ref = WNDPROC(self._wndproc)     # garder une référence vivante
        self.hwnd = None
        self._thread = threading.Thread(target=self._thread_main, name="clipboard-owner",
                                        daemon=True)
        self._thread.start()
        if not self._ready.wait(5) or not self.hwnd:
            raise OSError("Fenêtre du presse-papiers non créée")

    # ---------- thread propriétaire ----------
    def _thread_main(self):
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.lpszClassName = self._class_name
        if not user32.RegisterClassW(ctypes.byref(wc)):
            log.error("RegisterClassW a échoué (%d)", ctypes.get_last_error())
            self._ready.set()
            return
        self.hwnd = user32.CreateWindowExW(0, self._class_name, "dictap clipboard", 0,
                                           0, 0, 0, 0, HWND_MESSAGE, None, hinst, None)
        self._ready.set()
        if not self.hwnd:
            log.error("CreateWindowExW a échoué (%d)", ctypes.get_last_error())
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        user32.UnregisterClassW(self._class_name, hinst)

    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_RENDERFORMAT:
                self._on_render(wparam)
                return 0
            if msg == WM_RENDERALLFORMATS:
                self._on_render_all()
                return 0
            if msg == WM_DESTROYCLIPBOARD:
                job = self._job
                if job is not None:
                    job.lost.set()
                return 0
            if msg == WM_APP_CMD:
                fn, self._cmd = self._cmd, None
                try:
                    self._cmd_result = (True, fn())
                except Exception as exc:          # renvoyé à l'appelant
                    self._cmd_result = (False, exc)
                return 0
            if msg == WM_CLOSE:
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
        except Exception:
            log.exception("Erreur dans la fenêtre du presse-papiers (message %#x)", msg)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _on_render(self, fmt):
        job = self._job
        if job is None or fmt != CF_UNICODETEXT:
            return
        _set_data(CF_UNICODETEXT, _text_bytes(job.text))   # presse-papiers déjà ouvert
        job.t_render = time.monotonic()
        job.reader_pid = _pid_of(user32.GetOpenClipboardWindow())
        job.rendered.set()

    def _on_render_all(self):
        """Fermeture de dictap alors qu'un texte promis n'a pas été lu : le fournir."""
        job = self._job
        if job is None or job.rendered.is_set():
            return
        if not _open_clipboard(self.hwnd):
            return
        try:
            if user32.GetClipboardOwner() == self.hwnd:
                _set_data(CF_UNICODETEXT, _text_bytes(job.text))
        finally:
            user32.CloseClipboard()

    def _call(self, fn):
        """Exécute fn dans le thread propriétaire (synchrone)."""
        self._cmd = fn
        user32.SendMessageW(self.hwnd, WM_APP_CMD, 0, 0)
        ok, value = self._cmd_result
        self._cmd_result = None
        if not ok:
            raise value
        return value

    def _write(self, text, delayed, job=None, privacy=True):
        """Dans le thread propriétaire : vide, écrit (différé ou non) + formats de confidentialité."""
        self._job = None                       # notre propre EmptyClipboard ne compte pas
        if not _open_clipboard(self.hwnd):
            raise OSError("Presse-papiers occupé par une autre application")
        try:
            if not user32.EmptyClipboard():
                raise OSError(f"EmptyClipboard a échoué ({ctypes.get_last_error()})")
            if delayed:
                user32.SetClipboardData(CF_UNICODETEXT, None)
            else:
                _set_data(CF_UNICODETEXT, _text_bytes(text))
            if privacy:
                zero = (0).to_bytes(4, "little")
                for fid in self._formats.values():
                    _set_data(fid, zero)
        finally:
            user32.CloseClipboard()
        self._job = job

    # ---------- API ----------
    def copy_text(self, text):
        """
        Copie volontaire (bouton « Copier ») : texte ordinaire, visible dans l'historique
        Win+V. Passe par la fenêtre propriétaire : le presse-papiers de Qt se bloquait
        plusieurs secondes quand cette fenêtre le possédait déjà (même processus).
        """
        with self._lock:                       # jamais au milieu d'un collage
            self._call(lambda: self._write(text, delayed=False, privacy=False))

    def paste(self, text, send_keys, restore=True, timeout=3.0, grace=0.3,
              on_rendered=None):
        """
        Annonce `text` en rendu différé, appelle send_keys() (Ctrl+V), attend
        la lecture par la cible, puis restaure l'ancien texte si demandé.
        `on_rendered` (facultatif) est appelé dès la lecture, avant la marge.
        """
        with self._lock:
            res = PasteResult()
            res.previous_kind = clipboard_kind()
            previous = read_text() if (restore and res.previous_kind == "text") else None
            target_pid = _pid_of(user32.GetForegroundWindow())

            job = _Job(text)
            self._call(lambda: self._write(None, delayed=True, job=job))
            send_keys()
            res.t_sent = time.monotonic()

            end = res.t_sent + timeout
            while time.monotonic() < end and not job.rendered.is_set() and not job.lost.is_set():
                job.rendered.wait(0.01)
            res.rendered = job.rendered.is_set()
            res.lost = job.lost.is_set()
            if res.rendered:
                res.t_render = job.t_render
                res.render_delay_ms = round((job.t_render - res.t_sent) * 1000)
                res.reader_is_foreground = (None if not job.reader_pid or not target_pid
                                            else job.reader_pid == target_pid)
                if on_rendered is not None:
                    try:
                        on_rendered()
                    except Exception:
                        log.exception("Rappel on_rendered en erreur")
                time.sleep(grace)
                res.lost = res.lost or job.lost.is_set()
                if (restore and previous is not None and not res.lost
                        and user32.GetClipboardOwner() == self.hwnd):
                    self._call(lambda: self._write(previous, delayed=False))
                    res.restored = True
            log.info("Collage : %s", res.summary())
            return res

    def close(self):
        if self.hwnd and self._thread.is_alive():
            user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)
            self._thread.join(3)
