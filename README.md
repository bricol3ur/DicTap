# dictap — dictée locale pour Windows

Maintiens **Verr Maj** pour parler, relâche : le texte est transcrit puis collé
dans l'application active. La transcription (Whisper, via faster-whisper) tourne
**entièrement sur ton PC** : ni l'audio ni le texte ne sont envoyés.

## Gestes

| Geste | Effet |
|---|---|
| **Maintenir** la touche (≥ 0,20 s) | Enregistre tant que la touche est enfoncée, transcrit au relâchement |
| **Double appui** (deux appuis courts en < 0,35 s) | Mode **mains libres** : enregistre sans tenir la touche |
| Un appui pendant le mains libres | Arrête et transcrit |
| **Échap** pendant un enregistrement | Annule (rien n'est collé) |
| Appui court isolé, ou autre touche pendant l'armement | Ignoré (appui accidentel) |
| **Alt+P** dans la fenêtre | Pause / Reprendre |

Pendant la pause, la touche retrouve sa fonction normale. Le mode mains libres
s'arrête tout seul après 10 minutes (réglable).

La touche est configurable (bouton « Changer la touche… »), utile si une autre
app (ex. Wispr Flow) utilise déjà Verr Maj. Elle est identifiée par sa position
physique (scan code), donc indépendante de la langue du clavier.

## Installation

Pré-requis : Windows 10/11, **Python 3.14** installé avec le lanceur `py`
(https://www.python.org/downloads/windows/), un micro.

1. Double-clique sur **`installer.bat`**. Il crée un environnement virtuel
   `.venv` dans le dossier du projet et y installe les dépendances
   (versions exactes : `requirements-lock.txt`). Rien n'est installé dans le
   Python global. Une connexion Internet est nécessaire.
2. Double-clique sur **`lancer.bat`**. La dictée s'active automatiquement dès
   que le modèle est chargé (statut « Prêt »).

Au premier lancement d'un modèle absent, celui-ci est téléchargé une seule fois
dans `%USERPROFILE%\.cache\huggingface\hub` (« small » : 484 Mo). Ensuite, dictap
ne se connecte plus à Internet.

## Interface

- **Statut** : chargement, prêt, écoute, transcription, pause, erreur (texte +
  symbole + couleur), recopié dans le titre de la fenêtre. Jauge du micro pendant
  l'enregistrement. Bouton Pause / Reprendre.
- **Dernières dictées** : heure + texte, en mémoire seulement (effacées à la
  fermeture). Entrée, Ctrl+C ou le bouton « Copier » copie la dictée sélectionnée.
- **Réglages** (mémorisés) : micro + « Tester le micro (3 s) », touche de dictée,
  neutralisation de la touche, modèle, langue, bip, restauration du
  presse-papiers, délais, bouton « Ouvrir le dossier des journaux ».

### Choisir le modèle

| Modèle | Taille | Usage |
|---|---|---|
| tiny | ~75 Mo | très rapide, précision faible |
| base | ~145 Mo | rapide, phrases simples |
| **small** | 484 Mo | bon compromis (défaut) |
| medium | ~1,5 Go | nettement meilleur en français, plus lent |
| large-v3 | ~3,1 Go | le plus précis, le plus lent |

(Tailles approximatives sauf « small », mesurée.)

### Accessibilité

- Tout se fait au clavier : Tab / Maj+Tab, Entrée, Espace, flèches ; focus
  visible (bordure jaune clair) ; raccourcis Alt+M (micro), Alt+D (modèle),
  Alt+L (langue), Alt+P (pause).
- Les commandes sont exposées aux lecteurs d'écran (UI Automation) avec un rôle
  et un nom (vérifié par lecture UI Automation) ; les changements de statut sont
  envoyés au lecteur d'écran sous forme d'annonces (lecture par NVDA à confirmer).
- Contrastes WCAG AA (texte ≥ 4,5:1, bordures et focus ≥ 3:1).
- La fenêtre s'adapte à l'écran et défile si besoin (zoom Windows 125-150 %).

La palette actuelle est **provisoire**.

## Fichiers de données

Dans `%LOCALAPPDATA%\dictap\` :
- `config.json` : réglages ;
- `dictap.log` : journal (rotation 1 Mo × 3). **Le texte dicté n'y est jamais
  écrit**, seulement des durées, longueurs et états.

## Presse-papiers

Pour coller, dictap place le texte dans le presse-papiers puis envoie Ctrl+V.
Par défaut, l'ancien contenu **texte** est ensuite restauré (désactivable).
Un contenu non textuel (image, fichiers) ne peut pas être restauré.

## Dépannage

- **Rien ne se passe** : lance `lancer_debug.bat` (console visible) et ouvre le
  journal (bouton « Ouvrir le dossier des journaux »).
- **Le micro ne capte rien** : « Tester le micro (3 s) » en parlant ; vérifie
  Paramètres Windows > Confidentialité > Microphone.
- **Pas de collage dans une app lancée en administrateur** : Windows empêche une
  app normale d'envoyer des touches à une app élevée. Lance dictap en
  administrateur, ou colle à la main (le texte est dans le presse-papiers).
- **Conflit avec une autre app sur Verr Maj** : change la touche dans les réglages.
- Mode console sans interface : `.venv\Scripts\python.exe dictap.py`.

## Développement

- Tests : `.venv\Scripts\python.exe -m unittest discover -s tests -v`
- Architecture : le moteur (`dictap.py`) ne dépend d'aucune bibliothèque
  graphique ; l'interface lit sa file d'événements.

| Fichier | Rôle |
|---|---|
| `interface.py` | Interface PySide6 (Qt 6) |
| `dictap.py` | Moteur : touche, micro, transcription, collage |
| `hotkey.py` | Automate des gestes + hook clavier par scan code |
| `audio.py` | Micros, enregistrement, niveau, test |
| `settings.py` | Réglages (`config.json`) |
| `logsetup.py` | Journal (`dictap.log`) |
| `tests/` | Tests unitaires |
| `installer.bat` / `lancer.bat` / `lancer_debug.bat` | Installation et lancement |
| `build_exe.bat` | Génère `dist\dictap\` (mode dossier, non testé) |
| `licenses/` | Textes LGPL/GPL v3 et avis Qt / PySide6 |

## Exécutable

`build_exe.bat` génère `dist\dictap\dictap.exe` en mode **dossier** (`--onedir`) :
les DLL Qt restent des fichiers séparés et remplaçables, comme le demande la
licence LGPL v3 de Qt / PySide6. Distribue le dossier entier, qui contient
`licenses\`. Cette génération n'a pas encore été testée.

## Licences

- Qt 6 / PySide6 : LGPL-3.0 (voir `licenses/`).
- faster-whisper, CTranslate2 et les autres dépendances : voir leurs paquets.
