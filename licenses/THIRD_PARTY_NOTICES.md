# Composants tiers de DicTap

DicTap lui-même est publié sous licence MIT (voir `LICENSE`). Il embarque ou utilise les
composants ci-dessous, chacun sous sa propre licence. *Liste établie le 4 décembre 2026 à
partir des métadonnées des paquets installés ; à revérifier à chaque mise à jour.*

| Composant | Version | Licence | Rôle |
|---|---|---|---|
| faster-whisper | 1.2.1 | MIT | Transcription |
| CTranslate2 | 4.9.1 | MIT | Moteur d'inférence |
| Modèles Whisper (OpenAI), conversion Systran | — | MIT | Modèles téléchargés au premier lancement |
| Silero VAD | — | MIT | Détection de la voix (fichier livré avec faster-whisper) |
| ONNX Runtime | 1.32.0 | MIT | Exécute Silero VAD |
| PySide6 / Qt 6 | 6.12.1 | LGPL-3.0 (voir `LGPL-3.0.txt`, `NOTICE-Qt-PySide6.txt`) | Interface |
| NumPy | 2.5.2 | BSD-3-Clause (et licences compatibles) | Calcul |
| sounddevice (PortAudio) | 0.5.6 | MIT | Micro et sons |
| keyboard | 0.13.5 | MIT | Écoute de la touche, envoi de Ctrl+V |
| huggingface_hub | 2.5.0 | Apache-2.0 | Téléchargement des modèles |
| tokenizers | 0.23.3 | Apache-2.0 | Texte |
| tqdm, PyYAML, filelock, fsspec, packaging | — | MIT / MPL-2.0 / BSD / Apache-2.0 | Dépendances |
| PyInstaller | 6.22.3 | GPLv2+ avec exception pour les programmes générés | Construction de l'exécutable |
| **NVIDIA cuBLAS et NVRTC** | 12.9 | **Licence NVIDIA CUDA (EULA)** — voir `NVIDIA-CUDA-EULA.txt` | Calcul sur carte graphique NVIDIA |

## NVIDIA CUDA

Les bibliothèques cuBLAS (`cublas64_12.dll`, `cublasLt64_12.dll`) et NVRTC
(`nvrtc64_*.dll`, `nvrtc-builtins64_*.dll`) sont des composants redistribuables de la
NVIDIA CUDA Toolkit (Annexe A du contrat), livrés ici sans modification, uniquement pour
être utilisés par DicTap. Ils restent soumis au contrat de licence NVIDIA
(`NVIDIA-CUDA-EULA.txt`), qui s'impose aussi à l'utilisateur : en particulier, ne pas
copier, vendre, louer ni sous-licencier ces bibliothèques, et ne pas les décompiler. Les
notices de code tiers incluses dans cuBLAS figurent à la fin de ce contrat.

## FFmpeg (PyAV) : non inclus

faster-whisper dépend du paquet PyAV (FFmpeg), qui embarque des bibliothèques sous licence GPL
(libx264, libx265). DicTap n'en a pas besoin (il transcrit directement le micro) : l'exécutable
l'exclut et le remplace par un module vide (`av_shim.py`). Aucune bibliothèque FFmpeg n'est donc
livrée.
