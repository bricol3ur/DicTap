"""
av_shim.py - remplace le paquet « av » (PyAV) quand il n'est pas livré.

faster-whisper fait `import av` en tête de faster_whisper/audio.py, mais n'en a besoin que
pour DÉCODER UN FICHIER audio. DicTap lui passe toujours un tableau numérique déjà prêt :
`av` n'est donc jamais utilisé. Or PyAV embarque FFmpeg avec des bibliothèques GPL (x264,
x265) : l'exécutable DicTap l'exclut (build_exe.bat, --exclude-module av) pour rester
sous licence MIT, et ce module fournit un « av » minimal qui laisse `import av` réussir.
Si quelqu'un tente quand même de décoder un fichier, il obtient un message explicite.

À appeler AVANT tout import de faster_whisper. Sans effet si le vrai `av` est installé.
"""

import importlib.util
import sys
import types


def install():
    """Installe le module `av` de remplacement si le vrai est absent. Retourne True si installé."""
    if "av" in sys.modules:
        return False
    try:
        if importlib.util.find_spec("av") is not None:
            return False                       # vrai PyAV présent (environnement de développement)
    except (ImportError, ValueError):
        pass
    stub = types.ModuleType("av")
    stub.__doc__ = "Remplacement minimal de PyAV (voir av_shim.py)."

    def _missing(name):
        if name.startswith("__"):              # introspection de Python (inspect, PySide...) :
            raise AttributeError(name)         # comportement normal d'un module sans cet attribut
        raise AttributeError(
            f"av.{name} : PyAV n'est pas inclus dans DicTap (décodage de fichiers audio non "
            "pris en charge ; DicTap transcrit directement le micro).")
    stub.__getattr__ = _missing
    sys.modules["av"] = stub
    return True
