"""
gpu.py - détection du GPU NVIDIA pour ctranslate2 / faster-whisper.

  - setup_cuda_dll_paths() : rend trouvables les DLL cuBLAS / NVRTC installées
    dans le venv par les paquets pip nvidia-* (sans elles, le modèle se charge
    sur le GPU mais la transcription échoue : « cublas64_12.dll is not found »,
    vérifié le 2026-12-02).
  - cuda_device_count() / gpu_name() : informations, sans exception.
  - is_cuda_error(exc) : reconnaît une erreur venant de CUDA (repli CPU).

Le test décisif (charger + transcrire 1 s) est fait par le moteur.
"""

import logging
import os
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)

_NVIDIA_SUBDIRS = ("cublas", "cuda_nvrtc", "cudnn", "cuda_runtime")
_dll_handles = []      # garder les handles vivants (os.add_dll_directory)
_CUDA_MARKERS = ("cuda", "cublas", "cudnn", "nvrtc", "gpu", "out of memory")


def _nvidia_root():
    for base in [Path(sys.prefix) / "Lib" / "site-packages", *map(Path, sys.path)]:
        root = base / "nvidia"
        if root.is_dir():
            return root
    return None


def setup_cuda_dll_paths():
    """Ajoute les dossiers bin des paquets nvidia-* au chemin des DLL. Idempotent."""
    if _dll_handles:
        return [h.path for h in _dll_handles]
    root = _nvidia_root()
    added = []
    if root is None:
        log.info("Aucun paquet nvidia-* dans l'environnement (GPU sans cuBLAS).")
        return added
    for sub in _NVIDIA_SUBDIRS:
        bin_dir = root / sub / "bin"
        if bin_dir.is_dir():
            try:
                _dll_handles.append(os.add_dll_directory(str(bin_dir)))
            except OSError:
                log.exception("add_dll_directory impossible : %s", bin_dir)
                continue
            # ctranslate2 charge cuBLAS à la demande : le PATH sert de second filet.
            os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")
            added.append(str(bin_dir))
    log.info("Dossiers DLL NVIDIA ajoutés : %s", added or "aucun")
    return added


def cuda_device_count():
    try:
        import ctranslate2
        return int(ctranslate2.get_cuda_device_count())
    except Exception:
        log.exception("Détection CUDA impossible")
        return 0


def gpu_name():
    """Nom du premier GPU NVIDIA (via nvidia-smi, sans fenêtre console), ou None."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        name = out.stdout.strip().splitlines()[0].strip() if out.returncode == 0 else ""
        return name or None
    except Exception:
        return None


def is_cuda_error(exc):
    text = f"{type(exc).__name__} {exc}".lower()
    return any(m in text for m in _CUDA_MARKERS)
