# DicTap — dictée locale pour Windows

**Maintiens Verr Maj, parle, relâche : ton texte est transcrit puis collé dans l'application
active.** La transcription (Whisper, via faster-whisper) tourne **entièrement sur ton PC** : ni
l'audio ni le texte ne sont envoyés. L'audio reste en mémoire et n'est jamais écrit sur le
disque. Gratuit, sans publicité, sans compte, licence MIT. **Version bêta.**

*(Le dessin qui suit est purement décoratif : un lecteur d'écran peut passer directement à la
section « En bref ».)*

```text
 ____  _      _____
|  _ \(_) ___|_   _|_ _ _ __
| | | | |/ __| | |/ _` | '_ \
| |_| | | (__  | | (_| | |_) |
|____/|_|\___| |_|\__,_| .__/
                       |_|
    dictée vocale 100 % locale
```

## En bref

- **Dicter partout** : éditeur, traitement de texte, messagerie, navigateur.
- **Deux gestes** : maintenir la touche (relâcher = transcrire) ou double appui pour le mode
  mains libres. Échap annule. Maj + Verr Maj garde ta vraie touche Verr Maj.
- **Rapide** : environ 1,2 s par dictée sur carte graphique NVIDIA, environ 1,9 s sur
  processeur (mesures sur un PC modeste).
- **Accessible** : tout au clavier, focus visible, compatible lecteurs d'écran (testé avec NVDA ;
  Narrateur et JAWS sont pris en compte par conception, tests à venir).
- **Privé** : aucune connexion Internet après le téléchargement du modèle ; le journal ne contient
  jamais le texte dicté.
- **Discret** : icône près de l'horloge, fermer la fenêtre garde la dictée active, Ctrl+Q quitte.

> **Windows SmartScreen ou ton antivirus peut réagir** à DicTap : il écoute une touche du
> clavier pour fonctionner, comme tout logiciel de dictée. Le code source est libre (MIT) et la
> somme de contrôle (SHA-256) de chaque archive est publiée avec elle.

Voir aussi `FICHE_APPLICATION.md` (fiche complète) et `BACKLOG.md` (ce qui reste à faire).

## Gestes

| Geste | Effet |
|---|---|
| **Maintenir** la touche (≥ 0,20 s) | Enregistre tant que la touche est enfoncée, transcrit au relâchement |
| **Double appui** (deux appuis courts en < 0,35 s) | Mode **mains libres** : enregistre sans tenir la touche |
| Un appui pendant le mains libres | Arrête et transcrit |
| **Maj + la touche** | Fonction normale de la touche (avec Verr Maj : verrouille les majuscules), aucune dictée |
| **Échap** pendant un enregistrement | Annule (rien n'est collé) |
| Appui court isolé, ou autre touche pendant l'armement | Ignoré (appui accidentel) |
| Touche pendant le chargement d'un modèle | Ignorée, avec un message |
| **Alt+P** dans la fenêtre | Pause / Reprendre |
| **Ctrl+Q** dans la fenêtre | Quitter DicTap (fermer la fenêtre le garde actif près de l'horloge) |

### Sons (case « Bip »)

| Moment | Son |
|---|---|
| Début d'enregistrement en **mains libres** | bip aigu |
| Début d'enregistrement en **maintien** | aucun (il tomberait sur la parole) |
| **Texte collé** (lu par l'application) | bip de confirmation |
| Échap | bip grave |
| Erreur : rien compris, transcription impossible, collage non confirmé ou impossible, micro inaccessible, aucun modèle chargé | double bip grave |

Les sons sont joués sur la sortie audio par défaut de Windows, précédés de
0,25 s de silence : sans cela, une enceinte Bluetooth en veille avale les sons
courts. Un appui trop court (accidentel) reste silencieux.

Pendant la pause, la touche retrouve sa fonction normale. Tout enregistrement
(maintien ou mains libres) s'arrête tout seul après 10 minutes (réglable).

La touche est configurable (« Changer la touche… »), utile si une autre app
(ex. Wispr Flow) utilise déjà Verr Maj. Elle est identifiée par sa position
physique (scan code), donc indépendante de la langue du clavier.

## Installation

Pré-requis : Windows 10/11, **Python 3.14** avec le lanceur `py`
(https://www.python.org/downloads/windows/), un micro. Carte graphique NVIDIA
facultative (beaucoup plus rapide).

1. Double-clique sur **`installer.bat`** : il crée un environnement virtuel
   `.venv` dans le dossier du projet et y installe les dépendances (versions
   exactes : `requirements-lock.txt`, dont cuBLAS pour le GPU, environ 915 Mo).
   Rien n'est installé dans le Python global. Connexion Internet nécessaire.
2. Double-clique sur **`lancer.bat`**. La dictée s'active dès que le modèle est
   chargé (statut « Prêt »).

## Carte graphique ou processeur

| Réglage « Calcul » | Comportement |
|---|---|
| **Automatique** (défaut) | Carte graphique NVIDIA si elle fonctionne, sinon processeur |
| Carte graphique (GPU) | Idem, mais choix explicite |
| Processeur (CPU) | Toujours le processeur |

- Sur carte graphique : modèle **large-v3-turbo**, précision `int8_float16`,
  beam 5 (environ 1,2 s par dictée, mesuré sur GTX 1660 SUPER).
- Repli sur processeur : modèle **small**, `int8`, beam 5 (environ 1,9 s).
- Au chargement, une vraie transcription de test vérifie la carte graphique.
  En cas d'échec (pilote, mémoire, bibliothèque manquante), dictap passe sur le
  processeur et affiche la raison. Si la carte échoue en pleine dictée, la même
  dictée est retranscrite sur le processeur.
- Chaque matériel garde son propre modèle.

### Choisir le modèle

La liste ne change **rien** tant que tu ne valides pas (Entrée ou clic). Une
confirmation est ensuite demandée :
- modèle déjà présent : « Charger » (la dictée est indisponible quelques
  secondes) ;
- modèle absent : « Télécharger » ; barre de progression, bouton « Annuler le
  téléchargement » ; tu peux continuer à dicter pendant le téléchargement.

| Modèle | Taille | Usage |
|---|---|---|
| tiny | ~75 Mo | très rapide, précision faible |
| base | 148 Mo | rapide, phrases simples |
| small | 486 Mo | bon compromis sur processeur |
| medium | 1,5 Go | meilleur en français, lent sur processeur |
| **large-v3-turbo** | 1,6 Go | très précis, rapide sur carte graphique |
| large-v3 | ~3,1 Go | le plus précis, le plus lent |

Après le premier téléchargement, dictap ne se connecte plus à Internet.

## Collage et presse-papiers

dictap utilise le **rendu différé** du presse-papiers Windows : il fournit le
texte **au moment exact où l'application active le lit**, puis remet l'ancien
contenu texte (désactivable). Conséquences :
- plus de risque de coller un ancien texte, même dans une application lente ;
- si rien n'est lu en 3 s, l'ancien contenu n'est pas restauré et la dictée
  reste disponible (Ctrl+V) ;
- si une autre application copie entre-temps, sa copie est conservée ;
- un ancien contenu non textuel (image, fichiers) n'est pas restauré.

Les dictées sont marquées pour être **exclues de l'historique Win+V et du
presse-papiers cloud** (formats Microsoft dédiés).

## Interface

- **Statut** (texte + symbole + couleur), recopié dans le titre de la fenêtre ;
  jauge du micro ; bouton Pause / Reprendre (focus initial).
- **Dernières dictées** : heure + texte, en mémoire seulement. Entrée, Ctrl+C
  ou « Copier » copie la dictée sélectionnée. Chaque nouvelle dictée est
  sélectionnée et affichée automatiquement, sans prendre le focus ni passer
  dictap au premier plan (le collage reste dans l'application active) ;
  « Texte collé » n'est annoncé que si la fenêtre dictap est active.
- **Espace entre deux dictées** (case cochée par défaut) : une dictée qui suit
  directement la précédente, au même endroit, est précédée d'un espace. Aucun
  espace si une touche a été appuyée ou un clic fait entre les deux (le curseur
  a pu bouger : jamais d'espace en début de ligne), ni pour les langues écrites
  sans espaces (japonais, chinois, thaï…). Pour le savoir, dictap compte les
  appuis de touche et de bouton de souris : un simple compteur, sans touche ni
  position, jamais journalisé.
- **Point final** : si Whisper l'oublie (fréquent sur une phrase courte), un
  point est ajouté quand la dictée finit par une lettre ou un chiffre (rien
  pour les langues écrites sans espaces). Limite connue : une phrase dictée en
  plusieurs morceaux reçoit un point à la fin de chaque morceau. Une case pour
  désactiver ce comportement pourra venir après la bêta si les testeurs la
  demandent.
- **Réglages** (enregistrés immédiatement, « ✓ Enregistré ») : micro + test 3 s,
  touche, calcul, modèle, langue, bip, presse-papiers, délais, dossier des
  journaux.
- **Statistiques** : mots dictés, dictées, vitesse moyenne (mots par minute),
  temps de parole, série de jours consécutifs et record ; par configuration
  (dictées, temps moyen de transcription, délai moyen entre le relâchement de
  la touche et le collage réel) ; 14 derniers jours. « Remettre à zéro » avec
  confirmation. **Uniquement des nombres : jamais de texte.**

### Accessibilité

- Tout au clavier : Tab / Maj+Tab, Entrée, Espace, flèches ; focus visible
  (bordure jaune clair) ; Alt+M (micro), Alt+C (calcul), Alt+D (modèle),
  Alt+L (langue), Alt+P (pause).
- La molette ne modifie jamais une liste ou un champ qui n'a pas le focus.
- **Lecteurs d'écran** (NVDA, Narrateur, JAWS) : quand l'un d'eux démarre après
  dictap, dictap remet son écoute de la touche en priorité 3 puis 10 secondes
  plus tard. Sans cela, le lecteur d'écran verrait la touche avant dictap et
  annoncerait en boucle « verrouillage majuscule » pendant la dictée. Dans les
  premières secondes après le lancement du lecteur d'écran, l'annonce peut
  encore se produire.
- Commandes exposées aux lecteurs d'écran (UI Automation) avec rôle et nom ;
  changements de statut annoncés ; confirmations par boîtes de dialogue
  natives (« Annuler » par défaut).
- Contrastes WCAG AA ; la fenêtre s'adapte à l'écran et défile si besoin.

Palette et style **provisoires** (la direction artistique viendra plus tard).

## Fichiers de données

Dans `%LOCALAPPDATA%\dictap\` :
- `config.json` : réglages ;
- `stats.json` : statistiques (nombres et dates seulement) ;
- `dictap.log` : journal (rotation 1 Mo × 3). Le texte dicté n'y est jamais
  écrit ; pour chaque dictée : modèle, matériel, durées, température,
  confiance, charge du processeur, délai de lecture par l'application cible.

## Dépannage

- **Rien ne se passe** : lance `lancer_debug.bat` et ouvre le journal (bouton
  « Ouvrir le dossier des journaux »).
- **Le micro ne capte rien** : « Tester le micro (3 s) » en parlant ; vérifie
  Paramètres Windows > Confidentialité > Microphone.
- **« Collage non confirmé »** : l'application n'a pas lu le presse-papiers ;
  la dictée y est, fais Ctrl+V.
- **Pas de collage dans une app lancée en administrateur** : Windows empêche une
  app normale d'envoyer des touches à une app élevée.
- **Conflit sur Verr Maj** avec une autre app : change la touche.
- Mode console sans interface : `.venv\Scripts\python.exe dictap.py`.

## Développement

- Tests : `.venv\Scripts\python.exe -m unittest discover -s tests -v`
- Tests du vrai presse-papiers (sauvegardé puis remis) :
  `set DICTAP_CLIPBOARD_TESTS=1` puis `.venv\Scripts\python.exe -m unittest tests.test_clipboard -v`
- Tests des vrais hooks clavier/souris (appuis de Maj et de F24 injectés) :
  `set DICTAP_HOOK_TESTS=1` puis
  `.venv\Scripts\python.exe -m unittest tests.test_inputwatch tests.test_hotkey -v`
- Architecture : le moteur (`dictap.py`) ne dépend d'aucune bibliothèque
  graphique ; l'interface lit sa file d'événements.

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
| `tests/` | Tests unitaires |
| `installer.bat` / `lancer.bat` / `lancer_debug.bat` | Installation et lancement |
| `build_exe.bat` | Génère `dist\dictap\` (mode dossier, non testé) |
| `licenses/` | Textes LGPL/GPL v3 et avis Qt / PySide6 |

## Exécutable

`build_exe.bat` génère `dist\dictap\dictap.exe` en mode **dossier** (`--onedir`) :
les DLL Qt restent des fichiers séparés et remplaçables (LGPL v3). Distribue le
dossier entier (il contient `licenses\`). Non testé à ce jour.
**À vérifier avant toute distribution : la licence de redistribution des DLL
NVIDIA (cuBLAS).**

## Licences

- Qt 6 / PySide6 : LGPL-3.0 (voir `licenses/`).
- NVIDIA cuBLAS : licence NVIDIA (redistribution à vérifier).
- faster-whisper, CTranslate2 et les autres dépendances : voir leurs paquets.
