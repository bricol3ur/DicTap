# DicTap — backlog

*Mise à jour le 4 décembre 2026. Règle : plus d'ajout de fonctions avant la bêta. Pour chaque étape :
plan validé, application, tests, commit, test réel guidé une action à la fois.*

## En cours

- [ ] **Renommage « DicTap »** dans les titres, étiquettes et boîtes de dialogue : fait dans
      le code, à vérifier au lancement. Les noms de fichiers, de modules et le dossier
      de données `%LOCALAPPDATA%\dictap\` restent inchangés (pour ne pas perdre les réglages).

## Avant la bêta (ordre prévu)

1. **B allégé : terminé ou presque**
   - [x] Bouton « Paramètres » (Ctrl+virgule), fenêtre à onglets Réglages / Statistiques / Raccourcis.
   - [x] Molette stricte : abandonnée, devenue inutile une fois les réglages hors de la page principale.
   - [x] Égaliseur du micro.
   - [x] Vérification qu'aucun texte dicté n'est écrit dans le journal.
   - [ ] Ligne de rappel (voir « En cours »).
2. **C : exécutable**
   - [x] `.exe` sans terminal (C1, testé en réel le 4 décembre 2026).
   - [x] Icône près de l'horloge, fermeture qui laisse tourner la dictée, instance unique, script de raccourci Bureau (C2) : écrit, à valider en réel avec le nouvel exe.
   - [x] Modèle téléchargé au premier lancement avec progression (C3, testé en réel).
   - [x] Journal du premier lancement vérifié (aucune erreur, aucun texte dicté).
   - [x] `build_exe.bat` testé.
   - [x] **Licence NVIDIA vérifiée (4 décembre 2026)** : cuBLAS et NVRTC sont redistribuables
         (Annexe A du contrat CUDA), sous conditions ; texte du contrat et notices ajoutés dans
         `licenses/` (`NVIDIA-CUDA-EULA.txt`, `THIRD_PARTY_NOTICES.md`). Lecture du texte, pas un avis juridique.
   - [x] **FFmpeg / PyAV** exclu de l'exécutable et remplacé par `av_shim.py` (sans bibliothèques GPL) : à valider en réel avec le nouvel exe.
   - [x] Fichier `LICENSE` (MIT, « Bricol3ur, créateur de DicTap »).
3. **Publication bêta : faite le 4 décembre 2026**
   - [x] Release publique (pré-release) : https://github.com/bricol3ur/DicTap/releases/tag/v0.1.0-beta
         — zip 738 985 784 octets, SHA-256 `1412cff3…7540` vérifié par GitHub.
   - [x] README en français, licence MIT, note d'accessibilité et de confidentialité, version « bêta ».
   - [x] Historique git réécrit et nettoyé avant publication.
   - [x] Bug « page Raccourcis doublée pendant le chargement du modèle » corrigé (e4d9dff), zip refait.
   - [ ] Recueillir les retours des amis testeurs (issues GitHub), JAWS / Narrateur en particulier.
   - [ ] Optionnel : déplacer le tag `v0.1.0-beta` sur le dernier commit (les archives « Source code »
         auto-générées montrent encore l'ancien commit 8279fa2).

## Tests réels restants (étape 5)

- [ ] Collage dans de vraies applications, dont une lente (navigateur, Electron).
- [x] **Win+V** : vérifié le 4 décembre 2026 (Windows 11, historique activé) : les autres copies apparaissent, aucune dictée DicTap.
- [ ] Changement de modèle réel (téléchargement + annulation), touche pendant le chargement.
- [ ] Statistiques sur de vraies dictées.
- [ ] Écart de durée non expliqué : medium sur processeur, environ 10 s en usage réel contre 5,4 s au banc.

## Fait récemment (validé en réel)

- 4 décembre 2026 : bêta publiée sur GitHub ; préchauffage du modèle (la première dictée ne paie plus
  l'initialisation) ; touche animée rétro ; astuces dans Paramètres > Raccourcis ; correctif de la page
  Raccourcis doublée pendant le chargement (test de non-régression ajouté).
- Paliers A, A2, A3 : sélection de la dictée sans vol de focus, espace entre dictées, point final,
  hook clavier réinstallable, surveillance des lecteurs d'écran.
- Sons : flux audio gardé ouvert avec silence continu, bip de début avant l'ouverture du micro,
  bip de collage dès la lecture par la cible. Quatre étapes de test réel validées.
- NVDA : lancé après DicTap, redémarré, aucune annonce de statut en arrière-plan.
- Paramètres à onglets, fenêtre sans barres parasites, égaliseur du micro.

## Après la bêta

- **Palier D : langues.** Les 100 langues de Whisper avec recherche par saisie ; « Français » puis
  « Détection automatique (plus lente, environ +1,3 s) » en tête ; langues sans espaces
  (ja, zh, yue, th, lo, km, my, bo) : segments recollés sans espace, statistiques en caractères/min.
  Tests réels : collage de textes préparés (arabe de droite à gauche compris), puis dictée
  depuis une source audio.
- **Palier E : dictionnaire personnel** (initial_prompt / hotwords, table de remplacements,
  proposition d'ajout après correction dans l'historique).
- **Mode traduction** : transcrire en français puis traduire localement. Opus-MT privilégié
  (CC-BY 4.0, redistribuable) ; NLLB-200 à écarter pour une version publique (licence non commerciale) ;
  la dépendance `sentencepiece` demandera un accord explicite.
- Historique : bouton « Effacer l'historique », effacement automatique, bouton « Écouter ».
- Lecture du caractère avant le curseur par UI Automation (espace après un texte tapé à la main).
- Case pour désactiver le point final, si les testeurs la demandent.
- Premier lancement : si un lecteur d'écran est détecté, proposer une touche qui n'est pas une bascule
  et prévenir si Verr Maj est la touche NVDA.
- Mini-widget flottant (fenêtre sans bordure, toujours au premier plan, sans prise de focus).
- Mode prise de notes de visio (loopback WASAPI + micro).
- Transcription des autres personnes ; version mobile.
- **Direction artistique** : palette et style actuels provisoires. Réglage fin possible de l'égaliseur
  (couleurs, sensibilité).

## Idées à trier

- Surveiller les autres endroits où un widget est remplacé avec `replaceWidget` : il ne masque pas
  l'ancien (cause du bug des Raccourcis). Aujourd'hui seul `set_shortcuts` le fait.
- Un script de publication (build, zip, SHA-256, mise à jour des textes) éviterait les étapes à la main.

- Ctrl+Tab / Ctrl+Maj+Tab pour changer d'onglet dans les Paramètres (standard Windows), si un testeur le demande.
- Orange d'avertissement (message rare) qui peut encore agrandir la page : réserver sa place si gênant.
- Retour sur la fenêtre stable : surveiller les changements de police ou de zoom Windows.
