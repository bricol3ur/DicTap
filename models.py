"""
models.py - modèles Whisper : présence dans le cache, taille, téléchargement.

Téléchargement :
  - dans un SOUS-PROCESSUS (un thread Python ne peut pas être interrompu ;
    un processus peut être arrêté proprement -> bouton Annuler) ;
  - HF_HUB_DISABLE_XET=1 dans ce sous-processus uniquement : avec hf-xet, le
    fichier .incomplete reste à 0 octet jusqu'à la fin (vérifié le
    2026-12-03), alors qu'en HTTP classique il grossit au fil de l'eau ;
  - progression = taille des fichiers du modèle sur le disque / taille
    totale annoncée par Hugging Face ;
  - annulation : arrêt du processus + suppression des fichiers partiels.

Ce module n'importe rien de lourd au chargement (il est ré-importé par le
sous-processus).
"""

import fnmatch
import logging
import multiprocessing
import os
import threading
import time
from pathlib import Path

import av_shim

av_shim.install()      # faster_whisper.utils importe « av » : voir av_shim.py

log = logging.getLogger(__name__)

# Taille de model.bin + fichiers annexes, en Mo (10^6 octets).
MODEL_SIZE_MB = {"tiny": 75, "base": 148, "small": 486, "medium": 1530,
                 "large-v3-turbo": 1622, "large-v3": 3090}
MEASURED_SIZES = {"base", "small", "medium", "large-v3-turbo"}   # mesurées sur ce PC

ALLOW_PATTERNS = ["config.json", "preprocessor_config.json", "model.bin",
                  "tokenizer.json", "vocabulary.*"]               # comme faster-whisper


def repo_id(name):
    try:
        from faster_whisper.utils import _MODELS
        return _MODELS.get(name, name)
    except Exception:
        return f"Systran/faster-whisper-{name}"


def is_cached(name):
    """True si le modèle est complet dans le cache local (aucun accès réseau)."""
    try:
        from faster_whisper.utils import download_model
        download_model(name, local_files_only=True)
        return True
    except Exception:
        return False


def hub_cache_dir():
    from huggingface_hub import constants
    return Path(constants.HF_HUB_CACHE)


def repo_cache_dir(name):
    return hub_cache_dir() / ("models--" + repo_id(name).replace("/", "--"))


def _allowed(filename):
    return any(fnmatch.fnmatch(filename, p) for p in ALLOW_PATTERNS)


def _dir_size(path):
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


# ----------------------------------------------------------------------
#  Sous-processus
# ----------------------------------------------------------------------
def _download_main(name, conn):
    import sys
    # Avant l'import de huggingface_hub (constantes lues à l'import)
    os.environ["HF_HUB_DISABLE_XET"] = "1"
    os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
    os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
    # Sous pythonw, stdout/stderr valent None : toute écriture planterait.
    if sys.stdout is None or sys.stderr is None:
        devnull = open(os.devnull, "w", encoding="utf-8")
        sys.stdout = sys.stdout or devnull
        sys.stderr = sys.stderr or devnull
    try:
        import huggingface_hub
        repo = repo_id(name)
        info = huggingface_hub.HfApi().model_info(repo, files_metadata=True)
        total = sum(s.size or 0 for s in info.siblings if _allowed(s.rfilename))
        conn.send(("total", total))
        huggingface_hub.snapshot_download(repo, allow_patterns=ALLOW_PATTERNS)
        conn.send(("done", None))
    except BaseException as exc:      # noqa: BLE001 - tout remonter au parent
        try:
            conn.send(("error", f"{type(exc).__name__}: {exc}"))
        except Exception:
            pass


class ModelDownloader:
    """
    Télécharge un modèle sans bloquer. Callbacks appelés depuis un thread de fond :
        on_progress(done_bytes, total_bytes)
        on_finished(status, message)   status = "done" | "cancelled" | "error"
    """

    def __init__(self, name, on_progress, on_finished):
        self.name = name
        self.on_progress = on_progress
        self.on_finished = on_finished
        self._proc = None
        self._conn = None
        self._cancelled = threading.Event()
        self._thread = None

    @property
    def active(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        ctx = multiprocessing.get_context("spawn")
        parent, child = ctx.Pipe(duplex=False)
        self._conn = parent
        self._proc = ctx.Process(target=_download_main, args=(self.name, child),
                                 name=f"download-{self.name}", daemon=True)
        self._existed = repo_cache_dir(self.name).exists()
        self._baseline = _dir_size(repo_cache_dir(self.name))
        self._proc.start()
        child.close()
        self._thread = threading.Thread(target=self._monitor, name="download-monitor",
                                        daemon=True)
        self._thread.start()
        log.info("Téléchargement du modèle %s démarré (%s)", self.name, repo_id(self.name))

    def cancel(self):
        self._cancelled.set()
        if self._proc is not None and self._proc.is_alive():
            self._proc.terminate()

    def _monitor(self):
        total = None
        status, message = "error", "Le téléchargement s'est arrêté sans réponse."
        try:
            while True:
                if self._cancelled.is_set():
                    status, message = "cancelled", None
                    break
                if self._conn.poll(0.5):
                    try:
                        kind, value = self._conn.recv()
                    except EOFError:
                        break
                    if kind == "total":
                        total = value
                    elif kind == "done":
                        status, message = "done", None
                        break
                    elif kind == "error":
                        status, message = "error", value
                        break
                elif not self._proc.is_alive():
                    break
                if total:
                    done = max(0, _dir_size(repo_cache_dir(self.name)) - self._baseline)
                    self._safe(self.on_progress, min(done, total), total)
        finally:
            if self._cancelled.is_set() and status != "done":
                status, message = "cancelled", None    # l'arrêt du processus ferme le canal
            if self._proc.is_alive():
                self._proc.terminate()
            self._proc.join(5)
            if status != "done":
                self._cleanup_partial()
            if status == "done" and total:
                self._safe(self.on_progress, total, total)
            log.info("Téléchargement du modèle %s : %s%s", self.name, status,
                     f" ({message})" if message else "")
            self._safe(self.on_finished, status, message)

    def _cleanup_partial(self):
        repo_dir = repo_cache_dir(self.name)
        if not self._existed and repo_dir.exists():
            import shutil
            shutil.rmtree(repo_dir, ignore_errors=True)       # dossier créé par nous
            log.info("Dossier du modèle partiel supprimé : %s", repo_dir)
            return
        blobs = repo_dir / "blobs"
        removed = 0
        if blobs.is_dir():
            for f in blobs.glob("*.incomplete"):
                try:
                    f.unlink()
                    removed += 1
                except OSError:
                    log.warning("Fichier partiel non supprimé : %s", f)
        log.info("Fichiers partiels supprimés : %d", removed)

    @staticmethod
    def _safe(fn, *args):
        try:
            fn(*args)
        except Exception:
            log.exception("Erreur dans un callback de téléchargement")
