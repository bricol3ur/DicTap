"""
logsetup.py - journal de dictap (%LOCALAPPDATA%\\dictap\\dictap.log).

  - Rotation : 1 Mo x 3 fichiers, UTF-8.
  - Toutes les exceptions non attrapées sont journalisées avec leur traceback :
    thread principal (sys.excepthook), threads de fond (threading.excepthook)
    et callbacks Tk (install_tk_exception_hook).
  - En mode console (lancer_debug.bat), les messages s'affichent aussi à l'écran.
    Sous pythonw, sys.stderr vaut None : seul le fichier est utilisé.

Règle de confidentialité : le TEXTE dicté n'est jamais journalisé
(uniquement durées, longueurs, états).
"""

import logging
import platform
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from settings import app_data_dir

LOG_FILENAME = "dictap.log"
_FORMAT = "%(asctime)s %(levelname)-7s [%(threadName)s] %(name)s: %(message)s"

log = logging.getLogger("dictap")


def setup_logging(log_dir=None, level=logging.INFO):
    """Configure le journal. Idempotent. Retourne le chemin du fichier."""
    log_dir = Path(log_dir) if log_dir else app_data_dir()
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / LOG_FILENAME

    root = logging.getLogger()
    root.setLevel(level)
    if not any(getattr(h, "_dictap", False) for h in root.handlers):
        file_handler = RotatingFileHandler(
            path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        file_handler.setFormatter(logging.Formatter(_FORMAT))
        file_handler._dictap = True
        root.addHandler(file_handler)

        if sys.stderr is not None:   # console disponible (pas pythonw)
            console = logging.StreamHandler(sys.stderr)
            console.setFormatter(logging.Formatter(_FORMAT))
            console._dictap = True
            root.addHandler(console)

    _install_exception_hooks()
    log.info("=== Démarrage dictap | Python %s | %s | %s",
             platform.python_version(), sys.executable, platform.platform())
    return path


def _install_exception_hooks():
    def excepthook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        log.critical("Exception non attrapée", exc_info=(exc_type, exc, tb))

    def thread_excepthook(args):
        if args.exc_type is SystemExit:
            return
        name = args.thread.name if args.thread else "?"
        log.critical("Exception non attrapée dans le thread %s", name,
                     exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = excepthook
    threading.excepthook = thread_excepthook


def install_tk_exception_hook(tk_root, on_error=None):
    """Journalise les exceptions levées dans les callbacks Tk (boutons, after...)."""
    def report(exc_type, exc, tb):
        log.error("Exception dans un callback Tk", exc_info=(exc_type, exc, tb))
        if on_error is not None:
            try:
                on_error(exc)
            except Exception:
                log.exception("Échec de l'affichage de l'erreur")
    tk_root.report_callback_exception = report
