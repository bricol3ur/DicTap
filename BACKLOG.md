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
   - [ ] **FFmpeg / PyAV** : le paquet `av` (requis par faster-whisper, jamais utilisé par DicTap)
         embarque des DLL FFmpeg dont libx264 et libx265 (GPL). Avant la publication publique :
         soit exclure `av` et le remplacer par un module vide (à tester : la dictée doit rester
         intacte), soit publier les notices et l'offre de sources.
   - [ ] Fichier `LICENSE` (MIT) : nom du titulaire du copyright à confirmer.
3. **Publication bêta**
   - [ ] D'abord à des amis (visée vers le 8 décembre), puis sur GitHub.
   - [ ] README en français, licence, note d'accessibilité et de confidentialité, version « bêta ».
   - [ ] Décider de la réécriture de l'historique git avant publication (dépôt privé pour l'instant).

## Tests réels restants (étape 5)

- [ ] Collage dans de vraies applications, dont une lente (navigateur, Electron).
- [ ] **Win+V** : vérifier que la dictée n'apparaît pas dans l'historique du presse-papiers.
- [ ] Changement de modèle réel (téléchargement + annulation), touche pendant le chargement.
- [ ] Statistiques sur de vraies dictées.
- [ ] Écart de durée non expliqué : medium sur processeur, environ 10 s en usage réel contre 5,4 s au banc.

## Fait récemment (validé en réel)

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

- Ctrl+Tab / Ctrl+Maj+Tab pour changer d'onglet dans les Paramètres (standard Windows), si un testeur le demande.
- Orange d'avertissement (message rare) qui peut encore agrandir la page : réserver sa place si gênant.
- Retour sur la fenêtre stable : surveiller les changements de police ou de zoom Windows.
