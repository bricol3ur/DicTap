# DicTap — fiche de l'application

*Mise à jour le 4 décembre 2026. Version : pré-bêta (usage personnel, bêta aux amis visée vers le 8 décembre).*

## En une phrase

DicTap est une application de **dictée vocale pour Windows** : on maintient une touche
(Verr Maj par défaut), on parle, on relâche, et le texte est transcrit puis collé dans
l'application active. La transcription est faite par **Whisper, entièrement sur le PC** :
ni l'audio ni le texte ne quittent la machine.

## Pour qui

- Quiconque veut dicter dans n'importe quelle application (éditeur, traitement de texte,
  messagerie, navigateur).
- Conçue **accessible dès le départ** : tout se fait au clavier, compatible avec NVDA,
  Narrateur et JAWS.

## Fonctions

### Dictée

| Geste | Effet |
|---|---|
| **Maintenir** la touche (≥ 0,20 s) | Enregistre tant qu'elle est enfoncée, transcrit au relâchement |
| **Double appui** (< 0,35 s) | Mode **mains libres** : parle sans tenir la touche |
| Un appui pendant le mains libres | Termine et transcrit |
| **Maj + la touche** | Fonction normale de la touche (avec Verr Maj : verrouille les majuscules), aucune dictée |
| **Échap** pendant un enregistrement | Annule, rien n'est collé |
| **Alt+P** | Pause / reprise (la touche retrouve sa fonction normale en pause) |
| **Ctrl+virgule** | Ouvre les Paramètres |
| **Ctrl+Q** | Quitte DicTap (fermer la fenêtre le garde actif près de l'horloge) |

- Durée maximale d'un enregistrement : 10 minutes (réglable), en maintien comme en mains libres.
- Touche configurable (utile si une autre application, par exemple Wispr Flow, utilise déjà Verr Maj).
- Un appui accidentel trop court est ignoré.
- Si la touche de dictée est Verr Maj et qu'elle est allumée au lancement, DicTap la déverrouille (il neutralise cette touche).

### Transcription locale

- Moteur : **faster-whisper** (Whisper) sur la **carte graphique NVIDIA** si elle fonctionne,
  sinon sur le processeur, avec repli automatique (y compris pendant une dictée).
- Modèles : tiny, base, small, medium, **large-v3-turbo** (défaut sur GPU), large-v3.
  Téléchargement avec progression et annulation, dictée possible pendant le téléchargement.
- Mesures sur GTX 1660 SUPER : environ 1,2 s par dictée en large-v3-turbo sur GPU,
  environ 1,9 s en small sur processeur.
- Langues : français, anglais, espagnol, allemand, italien, portugais, détection automatique
  (les 100 langues de Whisper sont prévues, voir le backlog).

### Collage intelligent

- **Rendu différé du presse-papiers** : le texte est fourni au moment exact où l'application
  le lit. Plus de risque de coller un ancien contenu.
- L'ancien contenu texte du presse-papiers est restauré (désactivable).
- Dictées exclues de l'historique Win+V et du presse-papiers cloud.
- **Espace automatique** entre deux dictées consécutives au même endroit (jamais en début
  de ligne, ni après une frappe ou un clic, ni pour les langues écrites sans espaces).
- **Point final** ajouté quand Whisper l'oublie.

### Sons (case « Bip »)

| Moment | Son |
|---|---|
| Début en mains libres | bip aigu |
| Début en maintien | aucun (il tomberait sur la parole) |
| Texte collé (lu par l'application) | bip de confirmation, dès la lecture |
| Échap | bip grave |
| Erreur (rien compris, transcription impossible, collage non confirmé, micro inaccessible…) | double bip grave |

Les sons passent par un flux audio gardé ouvert, alimenté en silence : une enceinte
Bluetooth ne se rendort pas entre le début et la fin d'une dictée.

### Interface

- **Fenêtre principale** : statut (texte, symbole, couleur, recopié dans le titre),
  ligne de rappel « Langue · modèle · micro » (un clic ouvre les Paramètres),
  **égaliseur du micro** (24 barres spectrales, pics qui retombent, animation économe),
  bouton Pause, historique des dernières dictées (en mémoire seulement, copie par
  Entrée ou Ctrl+C).
- **Paramètres** (bouton « ⚙ Paramètres » ou Ctrl+virgule), trois onglets :
  - **Réglages** : micro et test de 3 s, touche, calcul, modèle, langue, bip,
    presse-papiers, espace entre dictées, délais, dossier des journaux ;
  - **Statistiques** : mots dictés, dictées, vitesse (mots/min), temps de parole,
    série de jours consécutifs, détail par configuration et sur 14 jours,
    remise à zéro confirmée. **Uniquement des nombres, jamais de texte** ;
  - **Raccourcis** : liste claire des gestes et raccourcis, lisible par NVDA.
- **Zone de notification** (près de l'horloge) : icône avec menu (Afficher, Pause, Paramètres, Quitter) et info-bulle du statut. Fermer la fenêtre garde DicTap actif (case dans les Réglages pour changer ce comportement). Une seule instance : relancer DicTap réveille la fenêtre existante.
- Fenêtre stable : aucune barre de défilement parasite quand le texte du statut change.

### Accessibilité

- Tout au clavier, focus visible, noms et descriptions pour les lecteurs d'écran.
- Surveillance de NVDA / Narrateur / JAWS : si l'un d'eux démarre après DicTap, DicTap
  remet son écoute de la touche en priorité, ce qui évite les annonces parasites.
  Validé en réel avec NVDA (lancé après, redémarré, aucune annonce de statut en arrière-plan).
- Contrastes WCAG AA, zooms 100 / 125 / 150 % vérifiés.

### Confidentialité

- Tout est local ; après le premier téléchargement du modèle, **aucune connexion Internet**.
- L'audio reste en mémoire, jamais écrit sur disque.
- Le journal `dictap.log` ne contient **jamais le texte dicté** (vérifié le 4 décembre 2026
  sur le code et sur 2 682 lignes de journal réel).
- Les statistiques ne contiennent que des nombres et des dates.

## Données et fichiers

Dans `%LOCALAPPDATA%\dictap\` : `config.json` (réglages), `stats.json` (statistiques),
`dictap.log` (journal tournant, 1 Mo × 3).

| Fichier | Rôle |
|---|---|
| `interface.py` | Interface PySide6 (Qt 6) |
| `dictap.py` | Moteur : touche, micro, transcription, collage, sons |
| `hotkey.py`, `winhook.py` | Gestes, hook clavier réinstallable, surveillance des lecteurs d'écran |
| `audio.py` | Micros, enregistrement, niveau, spectre |
| `gpu.py`, `models.py` | Carte graphique, modèles (cache, téléchargement) |
| `clipboard_win.py` | Collage par rendu différé |
| `inputwatch.py` | Compteur de touches et de clics (espace entre dictées) |
| `stats.py`, `settings.py` | Statistiques, réglages |

## Environnement technique

Windows 10/11, Python 3.14 (venv `.venv`), PySide6, faster-whisper, sounddevice,
cuBLAS 12 pour la carte graphique. Environ 138 tests unitaires, plus des tests opt-in du vrai
presse-papiers et des vrais hooks clavier.

## Limites connues

- Pas de collage dans une application lancée en administrateur (limite de Windows).
- Pas d'espace automatique après un texte tapé à la main.
- Une phrase dictée en plusieurs morceaux reçoit un point à la fin de chaque morceau.
- Palette et style provisoires (direction artistique à venir).
- Licence de redistribution des DLL NVIDIA à vérifier avant toute publication de l'exécutable.

Voir `BACKLOG.md` pour ce qui reste à faire et `README.md` pour l'installation et le dépannage.
