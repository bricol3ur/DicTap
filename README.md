# dictap — Dictée push-to-talk locale pour Windows

Maintiens **Verr Maj (Caps Lock)** pour enregistrer, relâche pour coller le texte
transcrit dans n'importe quel champ de saisie. Whisper tourne 100 % en local sur
ta machine : **rien n'est envoyé vers un serveur**, c'est gratuit et illimité.

Une petite **interface graphique** sombre et épurée pilote tout : statut en
temps réel, bouton Démarrer/Arrêter, dernière transcription visible, réglages
rapides (modèle, langue, bip).

Pendant l'exécution, le comportement par défaut de Verr Maj (bascule majuscules)
est **désactivé** : la touche sert uniquement à dicter. À l'arrêt du script,
elle retrouve son rôle normal. Pour taper en majuscules, utilise Shift.

---

## Installation rapide (3 étapes)

### Étape 1 — Récupérer le dossier

Télécharge `dictap.zip` et extrais-le où tu veux (Bureau, Documents…).
Tu obtiens un dossier `dictap/` contenant tous les fichiers.

### Étape 2 — Installer Python + les dépendances

1. Installe **Python 3.10+** depuis https://www.python.org/downloads/windows/
   ⚠ Pendant l'installation, coche **« Add Python to PATH »**.
2. Dans le dossier `dictap/`, **double-clique sur `installer.bat`**.
   Il installe toutes les dépendances (faster-whisper, customtkinter, etc.).

### Étape 3 — Lancer

**Double-clique sur `lancer.bat`** → la fenêtre `dictap` s'ouvre.

Au premier lancement, le modèle Whisper (~488 Mo pour `small`) se télécharge
**une seule fois** puis est mis en cache. La fenêtre affiche « Chargement… »
pendant ce téléchargement.

---

## Générer un exécutable `.exe` (sans Python)

Si tu veux un seul fichier `dictap.exe` que tu peux copier/coller sur une clé USB
et lancer sans avoir Python installé :

1. Fais d'abord l'**Installation rapide** ci-dessus (étapes 1, 2, 3).
2. Dans le dossier `dictap/`, **double-clique sur `build_exe.bat`**.
   Il installe PyInstaller puis construit l'exécutable (1-3 minutes).
3. Récupère `dist/dictap.exe` — c'est ton exécutable standalone.

Tu peux alors :
- Copier `dictap.exe` où tu veux (Bureau, dossier de démarrage, etc.).
- Supprimer le reste du dossier si tu n'en as plus besoin.
- Le modèle Whisper sera téléchargé au premier lancement de `dictap.exe`
  (dans `C:\Users\<toi>\.cache\huggingface\`).

Note : le `.exe` fait ~150-200 Mo car il contient Python + toutes les libs.

---

## Pourquoi il n'y a pas d'URL

dictap est une **application desktop**, pas un site web. Il te faut soit Python
+ `lancer.bat`, soit le `.exe`. Un navigateur ne peut pas capturer le micro en
background ni intercepter Verr Maj au niveau système.

---

## En cas de problème

- **`lancer.bat` ne fait rien** : utilise `lancer_debug.bat` à la place, qui
  garde la console visible pour voir l'erreur.
- **« ModuleNotFoundError »** : relance `installer.bat`.
- **« pyinstaller » non reconnu** : le `build_exe.bat` l'installe
  automatiquement, mais si ça échoue, lance `pip install pyinstaller` à la main
  puis relance `build_exe.bat`.
- **L'antivirus bloque `dictap.exe`** : c'est un faux positif fréquent avec
  PyInstaller. Ajoute une exception ou utilise plutôt `lancer.bat`.

## 1. Pré-requis

- **Python 3.10 ou plus récent** (3.11 / 3.12 OK)
- ~500 Mo d'espace disque (modèle Whisper)
- Un micro qui fonctionne

## 2. Installation (détails)

```cmd
pip install -r requirements.txt
```

Cela installe :
- `faster-whisper` — moteur Whisper optimisé (CPU ou GPU)
- `keyboard` — blocage système de Verr Maj + simulation Ctrl+V
- `sounddevice` — capture du micro
- `numpy` — gestion des buffers audio
- `pyperclip` — presse-papiers
- `customtkinter` — interface graphique moderne (sombre)

## 3. Lancement

### Interface graphique (recommandé)

- **Double-clic** sur `lancer.bat` → la fenêtre `dictap` s'ouvre, sans console.
- Ou en console : `python interface.py`

En cas de problème, utilise `lancer_debug.bat` qui garde la console visible
pour voir les erreurs.

### En ligne de commande (sans GUI)

```cmd
python dictap.py
```

Au premier lancement, le modèle Whisper (~488 Mo pour `small`) se télécharge
**une seule fois** puis est mis en cache pour les prochaines fois. La fenêtre
affichera « Chargement… » pendant ce téléchargement.

## 4. Utilisation

1. Dans la fenêtre dictap, clique sur **Démarrer la dictée** (le point passe au
   vert « Prêt » une fois le modèle chargé).
2. Place le curseur dans n'importe quel champ (Word, navigateur, mail, Slack…).
3. **Maintiens Verr Maj** enfoncée pendant ~0,15 s → un bip aigu signale le début.
4. Parle normalement.
5. **Relâche Verr Maj** → bip grave, puis le texte est collé dans le champ focalisé.

Tu peux **réduire la fenêtre** pendant la dictée : les raccourcis clavier
continuent de fonctionner globalement. La fenêtre sert juste de tableau de bord
pour afficher le statut et la dernière transcription.

Si tu appuies sur une autre touche pendant la phase d'armement (les 0,15 premières
secondes), la dictée est annulée : c'était un appui accidentel sur Verr Maj.

Pour **arrêter** : clique sur « Arrêter » dans la fenêtre, ou ferme-la. Verr Maj
retrouve alors immédiatement son comportement normal (bascule majuscules).

## 5. Configuration

### Via l'interface graphique

Les réglages suivants sont modifiables directement dans la fenêtre :

- **Modèle** : `tiny`, `base`, `small`, `medium`, `large-v3`. Le changement
  recharge le modèle en arrière-plan (la fenêtre affiche « Chargement… »).
- **Langue** : Français, Anglais, Espagnol, Allemand, Italien, Portugais, Auto.
- **Bip sonore** : active/désactive les bips début/fin.

### Via le code (`dictap.py`, dictionnaire `DEFAULT_CONFIG`)

Pour les réglages avancés (touche, seuil, device GPU…), édite `dictap.py` en
haut du fichier, section `DEFAULT_CONFIG` :

| Clé | Défaut | À quoi ça sert |
|---|---|---|
| `hotkey` | `'caps lock'` | Touche de déclenchement. Ex : `'shift'`, `'alt'`, `'f8'`. |
| `suppress_hotkey` | `True` | Si `False`, la touche conserve aussi son comportement normal. |
| `hold_threshold` | `0.15` | Délai d'armement en secondes. |
| `model_size` | `"small"` | `"base"` plus léger, `"medium"` meilleure qualité FR, `"large-v3"` top mais lent. |
| `language` | `"fr"` | `None` pour détection auto, ou `"en"`, `"es"`, etc. |
| `device` | `"cpu"` | `"cuda"` si tu as un GPU NVIDIA (transcription ~10× plus rapide). |
| `compute_type` | `"int8"` | `"float16"` si tu utilises CUDA. |
| `beep_on_record` | `True` | `False` pour couper les bips. |

## 6. Astuces

- **Qualité française** : si tu trouves le `small` moyen sur le français, passe à
  `medium` dans le menu déroulant. C'est plus lent sur CPU mais nettement meilleur.
- **GPU NVIDIA** : édite `dictap.py` et mets `"device": "cuda"` et
  `"compute_type": "float16"` dans `DEFAULT_CONFIG`. Sur un RTX 3060+, la
  transcription devient quasi instantanée.
- **Démarrage au boot** : crée un raccourci vers `lancer.bat` et place-le dans
  `shell:startup` (Win+R → `shell:startup`).
- **Fenêtre toujours visible** : tu peux réduire la fenêtre dictap, les
  raccourcis clavier continuent de marcher dans toutes tes apps. La fenêtre
  sert juste de tableau de bord.

## 7. Dépannage

- **« ModuleNotFoundError »** : tu as oublié `pip install -r requirements.txt`,
  ou Python n'est pas dans le PATH.
- **La fenêtre ne s'ouvre pas** : utilise `lancer_debug.bat` à la place pour
  voir l'erreur dans la console. Une boîte de dialogue d'erreur devrait aussi
  apparaître automatiquement.
- **Pas de bip / pas de son** : `winsound` ne fonctionne qu'en console Windows
  classique. Inoffensif, l'app marche quand même.
- **Le collage ne se fait pas** : vérifie que le champ cible accepte le collage
  (Ctrl+V). Certaines apps (jeux, terminal admin) bloquent la simulation
  clavier ; dans ce cas le texte reste dans le presse-papiers, fais Ctrl+V
  manuellement.
- **L'app ne capte pas les touches dans une fenêtre administrateur** :
  relance `lancer.bat` en tant qu'administrateur (clic droit → Exécuter en tant
  qu'administrateur). La bibliothèque `keyboard` ne peut pas écouter une fenêtre
  élevée depuis un processus non élevé (sécurité Windows).
- **Verr Maj reste bloqué en majuscules après arrêt brutal** : si tu fermes la
  fenêtre brutalement (Task Manager), le hook n'a pas le temps de se désinstaller.
  Appuie une fois sur Verr Maj pour remettre l'état à zéro.
- **Conflit avec une autre app** : si tu utilises aussi Wispr Flow, Superwhisper
  ou autre chose qui écoute Verr Maj, désactive-les.

## 8. Limites connues

- **Verr Maj est neutralisé tant que dictap tourne** : tu ne peux plus taper en
  majuscules avec Verr Maj. Utilise Shift. Si ça te gêne, mets
  `"suppress_hotkey": False` dans `DEFAULT_CONFIG` (mais alors chaque dictée
  basculera aussi l'état majuscules — peu recommandé).
- Aucune reformulation LLM : le texte est la **transcription brute** de Whisper,
  sans reformulation style « email pro » ni ponctuation retravaillée. C'est le
  compromis du 100 % local. Pour ajouter un LLM local de raffinement, voir la
  section « Pour aller plus loin » ci-dessous.

## 9. Pour aller plus loin (reformulation LLM locale)

Si tu veux reproduire la « magie » de Flow (texte propre, ponctuation, ton) en
restant local :

1. Installe **Ollama** (https://ollama.com) puis :
   ```cmd
   ollama pull llama3.1:8b
   ```
2. Ajoute à `dictap.py` après la transcription, avant le collage :
   ```python
   import requests
   resp = requests.post(
       "http://localhost:11434/api/generate",
       json={
           "model": "llama3.1:8b",
           "prompt": (
               "Reformule ce qui suit en français, corrige la ponctuation, "
               "les fautes, et les hésitations, sans changer le sens. "
               "Réponds uniquement avec le texte corrigé.\n\n" + text
           ),
           "stream": False,
       },
       timeout=15,
   )
   text = resp.json()["response"].strip() or text
   ```
3. Ajoute `requests` à `requirements.txt`.

Tu obtiens alors un mini-Flow local et gratuit.

---

## Liste des fichiers

| Fichier | Rôle |
|---|---|
| [dictap.py](dictap.py) | Moteur de dictée (peut s'utiliser seul en CLI) |
| [interface.py](interface.py) | Interface graphique CustomTkinter |
| [requirements.txt](requirements.txt) | Dépendances Python |
| [installer.bat](installer.bat) | Installe les dépendances (double-clic) |
| [lancer.bat](lancer.bat) | Lance la GUI sans console (double-clic) |
| [lancer_debug.bat](lancer_debug.bat) | Lance la GUI avec console (pour dépanner) |
| [build_exe.bat](build_exe.bat) | Génère `dist/dictap.exe` standalone |
| [dictap.ico](dictap.ico) | Icône de l'application |
| [aperçu.png](aperçu.png) | Aperçu visuel de l'interface |
| [README.md](README.md) | Ce fichier |
