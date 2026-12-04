# DicTap — développement

Cette page s'adresse à celles et ceux qui veulent lancer DicTap depuis le code source, le
modifier ou fabriquer l'exécutable. Pour l'utiliser simplement, télécharge l'archive dans les
[Releases](https://github.com/bricol3ur/DicTap/releases) (voir le [README](../README.md)).

## Lancer depuis le code source

Pré-requis : Windows 10/11, **Python 3.14** avec le lanceur `py`
(https://www.python.org/downloads/windows/), un micro. Carte graphique NVIDIA facultative.

1. Double-clique sur **`installer.bat`** : il crée un environnement virtuel `.venv` dans le
   dossier du projet et y installe les dépendances (versions exactes dans
   `requirements-lock.txt`, dont cuBLAS pour la carte graphique, environ 915 Mo). Rien n'est
   installé dans le Python global. Connexion Internet nécessaire.
2. Double-clique sur **`lancer.bat`** (ou **`lancer_debug.bat`** pour voir la console).
   Mode console sans interface : `.venv\Scripts\python.exe dictap.py`.

## Tests

- Tous les tests : `.venv\Scripts\python.exe -m unittest discover -s tests -v`
- Tests du vrai presse-papiers (sauvegardé puis remis) :
  `set DICTAP_CLIPBOARD_TESTS=1` puis `.venv\Scripts\python.exe -m unittest tests.test_clipboard -v`
- Tests des vrais hooks clavier/souris (appuis de Maj et de F24 injectés) :
  `set DICTAP_HOOK_TESTS=1` puis
  `.venv\Scripts\python.exe -m unittest tests.test_inputwatch tests.test_hotkey -v`

## Architecture

Le moteur (`dictap.py`) ne dépend d'aucune bibliothèque graphique ; l'interface lit sa file
d'événements.

| Fichier | Rôle |
|---|---|
| `interface.py` | Interface PySide6 (Qt 6) |
| `dictap.py` | Moteur : touche, micro, transcription, collage, statistiques |
| `hotkey.py` | Automate des gestes, écoute de la touche, surveillance des lecteurs d'écran |
| `winhook.py` | Hooks clavier Windows réinstallables, liste des processus |
| `audio.py` | Micros, enregistrement, niveau, test |
| `gpu.py` | Carte graphique : DLL NVIDIA, détection |
| `models.py` | Modèles : cache, tailles, téléchargement annulable |
| `clipboard_win.py` | Collage par rendu différé, exclusion Win+V / cloud |
| `inputwatch.py` | Espace entre deux dictées : compteur de touches et de clics |
| `stats.py` | Statistiques (nombres seulement) |
| `settings.py` | Réglages (`config.json`), écriture atomique |
| `logsetup.py` | Journal (`dictap.log`) |
| `keycap.py` | Touche de clavier dessinée (phrase d'aide et touche animée), sans animation si Windows les désactive |
| `av_shim.py` | Remplace PyAV (FFmpeg, GPL) dans l'exécutable : DicTap n'en a pas besoin |
| `tests/` | Tests unitaires |
| `packaging/` | Fichiers livrés avec l'exécutable (raccourci Bureau, `DicTap.nfo`) |
| `licenses/` | Textes de licences et notices des composants tiers |

## Fabriquer l'exécutable

`build_exe.bat` (après `installer.bat`) génère `dist\DicTap\DicTap.exe` en mode **dossier**
(`--onedir`) : les DLL Qt restent des fichiers séparés et remplaçables (LGPL v3). Le dossier
entier est à distribuer : il contient `licenses\`, `LICENSE` et `DicTap.nfo`. L'archive publiée
dans les Releases est un zip de ce dossier.

## Licences

DicTap est sous licence **MIT** (`LICENSE`). Les composants tiers gardent leur licence :
voir [`licenses/THIRD_PARTY_NOTICES.md`](../licenses/THIRD_PARTY_NOTICES.md). Les bibliothèques
NVIDIA cuBLAS et NVRTC sont redistribuées selon l'annexe A du contrat CUDA
(`licenses/NVIDIA-CUDA-EULA.txt`). PyAV/FFmpeg (GPL) n'est pas inclus dans l'exécutable.
