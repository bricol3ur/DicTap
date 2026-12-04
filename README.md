# DicTap — dictée vocale locale pour Windows

**Maintiens la touche Verr Maj, parle, relâche : ton texte est transcrit puis collé dans
l'application où tu écris.** Gratuit, sans publicité, sans compte, **100 % sur ton ordinateur** :
ni ta voix ni ton texte ne partent sur Internet. Licence MIT. **Version bêta.**

*(Le dessin ci-dessous est purement décoratif : un lecteur d'écran peut passer directement au
sommaire.)*

```text
 ____  _      _____
|  _ \(_) ___|_   _|_ _ _ __
| | | | |/ __| | |/ _` | '_ \
| |_| | | (__  | | (_| | |_) |
|____/|_|\___| |_|\__,_| .__/
                       |_|
    dictée vocale 100 % locale
```

## Sommaire

1. [Télécharger et installer](#télécharger-et-installer)
2. [Premier lancement](#premier-lancement)
3. [Dicter : les gestes](#dicter--les-gestes)
4. [Réglages](#réglages)
5. [Accessibilité](#accessibilité)
6. [Vie privée](#vie-privée)
7. [Un problème ?](#un-problème-)
8. [Désinstaller](#désinstaller)
9. [Pour aller plus loin](#pour-aller-plus-loin)

## Télécharger et installer

Il faut **Windows 10 ou 11** et un micro. Une carte graphique NVIDIA accélère beaucoup la dictée,
mais elle est facultative.

**1. Télécharge l'archive.** Sur la page des
[**Releases**](https://github.com/bricol3ur/DicTap/releases/latest), prends le fichier
`DicTap-beta-….zip` (environ 700 Mo) dans la liste « Assets ».

**2. Vérifie-la (facultatif mais recommandé).** Dans PowerShell, dans le dossier du téléchargement :

```powershell
Get-FileHash .\DicTap-beta-2026-12-04.zip -Algorithm SHA256
```

Le résultat doit être identique à la somme SHA-256 affichée dans la description de la release.

**3. Extrais-la.** Clic droit sur le zip, « Extraire tout », dans un dossier simple (par exemple
`Documents`). Ne lance pas DicTap depuis l'intérieur du zip. Le dossier fait environ 1,2 Go.

**4. Lance `DicTap.exe`**, dans le dossier `DicTap` extrait.

Facultatif : double-clique sur `Creer un raccourci sur le Bureau.bat` (dans le même dossier) pour
créer un raccourci sur le Bureau.

### Windows ou mon antivirus m'avertit

C'est normal, et voici pourquoi : DicTap surveille **une seule touche du clavier** (Verr Maj, ou
celle que tu choisis) pour savoir quand tu parles, comme tout logiciel de dictée. Comme il n'est pas
signé par un éditeur reconnu par Microsoft, Windows SmartScreen peut afficher
« Windows a protégé votre PC » :

1. Choisis **« Informations complémentaires »**.
2. Puis **« Exécuter quand même »**.

DicTap n'enregistre pas ce que tu tapes. Le code source est ici, ouvert : tu peux le lire.

## Premier lancement

Au tout premier lancement, DicTap télécharge le **modèle de reconnaissance vocale** (Whisper). Il
choisit celui qui convient à ton ordinateur : environ 0,5 Go sur processeur, environ 1,6 Go avec
une carte NVIDIA. Une barre de progression (de 0 à 100 %) s'affiche, annoncée par les lecteurs
d'écran, et tu peux annuler. **Il faut Internet pour ce téléchargement, une seule fois** : ensuite
DicTap ne se connecte plus.

Quand le statut indique **« Prêt »**, tu peux dicter.

## Dicter : les gestes

1. Place le curseur là où tu veux écrire (éditeur de texte, traitement de texte, messagerie,
   navigateur…).
2. **Maintiens Verr Maj**, parle, puis **relâche** : le texte apparaît.

Dans la fenêtre de DicTap, une petite **touche de clavier dessinée** (à droite du statut, et dans la
phrase d'aide) montre la touche de dictée : elle s'enfonce et sa LED s'allume pendant que tu parles, puis elle se relâche.
Si tu changes de touche dans les réglages, le dessin affiche la nouvelle.

| Geste | Effet |
|---|---|
| **Maintenir** Verr Maj, parler, relâcher | Le texte est transcrit puis collé |
| **Double appui** sur Verr Maj | Mode **mains libres** : parle sans tenir la touche, un appui pour terminer |
| **Échap** pendant l'enregistrement | Annule : rien n'est collé |
| **Maj + Verr Maj** | Ta vraie touche Verr Maj (verrouiller les majuscules) |
| **Alt+P** | Mettre en pause ou reprendre DicTap |
| **Ctrl+virgule** | Ouvrir les paramètres (réglages, statistiques, raccourcis) |
| **Ctrl+Q** | Quitter DicTap |

Quelques précisions utiles :

- **Fermer la fenêtre ne quitte pas DicTap** : il reste actif près de l'horloge (icône de
  notification). Pour le quitter vraiment : Ctrl+Q, ou clic droit sur l'icône.
- **Des bips** confirment les étapes : un bip aigu au début en mains libres, un bip quand le texte
  est collé, un bip grave si tu annules, un double bip grave en cas d'erreur. Ils se règlent dans les
  paramètres.
- **Deux dictées à la suite** sont séparées par une espace, et un point final est ajouté si
  Whisper l'a oublié.
- **Traduction express (astuce)** : dans les paramètres, choisis une autre langue que la tienne (par exemple Allemand), puis dicte en français : le texte sort souvent déjà traduit. C'est un effet observé du modèle Whisper, **sans garantie** : relis toujours le résultat.
- **Si le collage n'est pas confirmé** par l'application, la dictée reste disponible : fais Ctrl+V.
- Les **dernières dictées** sont listées dans la fenêtre (en mémoire seulement). Entrée ou « Copier »
  copie celle qui est sélectionnée, « Vider l'historique » les efface.

## Réglages

Ouvre-les avec **Ctrl+virgule** ou le bouton « Paramètres ». Tu y trouves trois onglets
(change d'onglet avec les flèches) :

- **Réglages** : micro (avec un test de 3 secondes), touche de dictée, calcul (carte graphique ou
  processeur), modèle, langue, bips, presse-papiers.
- **Statistiques** : mots dictés, vitesse, temps de parole, série de jours. Uniquement des nombres,
  jamais de texte.
- **Raccourcis** : la liste de tous les raccourcis clavier.

**Changer de touche** : utile si une autre application utilise déjà Verr Maj. La touche choisie est
reconnue par sa position sur le clavier, quelle que soit la langue du clavier.

**Langues** : français, anglais, espagnol, allemand, italien, portugais, et une détection
automatique (un peu plus lente). D'autres langues viendront.

## Accessibilité

DicTap est conçu pour être utilisable sans souris et avec un lecteur d'écran.

- Tout se fait **au clavier**, avec un focus bien visible et un ordre de tabulation logique.
- Testé avec **NVDA**. Narrateur et JAWS sont pris en compte par conception, mais pas encore testés :
  **les retours de personnes qui les utilisent sont particulièrement bienvenus.**
- Les changements d'état (« Prêt », « Enregistrement », « Texte collé », téléchargement…) sont
  annoncés aux lecteurs d'écran. Les messages de réussite disparaissent d'eux-mêmes, les erreurs
  restent affichées jusqu'à ce que tu les masques.
- Si un lecteur d'écran est lancé *après* DicTap, DicTap reprend la priorité sur la touche pour que
  le lecteur d'écran n'annonce pas « verrouillage majuscule » en boucle.
- Contrastes conformes WCAG AA ; la fenêtre s'adapte à l'écran.
- Le bloc « Trucs et astuces » montre une astuce à la fois et change toutes les 12 secondes. Les boutons « Précédente », « Suivante » et « Pause » le commandent au clavier ; le défilement s'arrête tout seul pendant que la souris ou le focus est sur le bloc, et rien n'est annoncé par les lecteurs d'écran sans que tu aies navigué toi-même.
- La touche dessinée est un décor : le nom de la touche est toujours aussi écrit en texte, et son
  animation (moins de 0,2 s) disparaît si tu as désactivé les animations de Windows
  (Paramètres > Accessibilité > Effets visuels).

## Vie privée

- La transcription se fait **sur ton ordinateur**. Aucune donnée vocale ni aucun texte n'est envoyé.
- L'audio reste en mémoire et n'est **jamais écrit sur le disque**.
- DicTap demande à Windows de ne **pas** garder les dictées collées dans l'historique du presse-papiers
  (Win+V) ni dans le presse-papiers synchronisé. Vérifié sur Windows 11 : tes autres copies
  apparaissent dans Win+V, pas les dictées. Dis-nous si tu en vois apparaître chez toi. Le bouton
  « Copier », lui, place bien le texte dans le presse-papiers (donc dans Win+V).
- L'historique des dictées n'existe qu'à l'écran et disparaît quand tu quittes DicTap.
- Sur le disque, dans `%LOCALAPPDATA%\dictap\` : tes réglages, des statistiques (des nombres) et un
  journal technique. **Le texte dicté n'y figure jamais.**
- Seule connexion réseau : le téléchargement du modèle, au premier lancement ou quand tu en changes.

## Un problème ?

| Symptôme | Que faire |
|---|---|
| Rien ne se passe quand je maintiens la touche | Vérifie que le statut est « Prêt » et que DicTap n'est pas en pause (Alt+P) |
| Le texte n'est pas collé dans une application | Si cette application est lancée **en administrateur**, Windows empêche l'envoi : lance-la normalement |
| « Collage non confirmé » | La dictée est dans le presse-papiers : fais Ctrl+V |
| Le micro ne capte rien | « Tester le micro (3 s) » dans les réglages ; vérifie Paramètres Windows > Confidentialité > Microphone |
| Une autre application utilise déjà Verr Maj | Change la touche de DicTap dans les réglages |
| La première dictée est lente | Normal : le modèle se charge. Les suivantes sont rapides |

**Signaler un bug ou donner ton avis** : ouvre une
[« issue »](https://github.com/bricol3ur/DicTap/issues/new/choose) (un modèle te guide). Dis ta version
de Windows, ta carte graphique si tu la connais, l'application où tu dictes, ce que tu as fait, ce
qui s'est passé et ce que tu attendais. Joins le journal si tu veux
(`%LOCALAPPDATA%\dictap\dictap.log`) : il ne contient pas ce que tu as dicté. Aucune inscription
autre qu'un compte GitHub n'est nécessaire.

## Désinstaller

DicTap n'installe rien dans Windows. Quitte-le (Ctrl+Q), puis supprime :

1. son dossier (`DicTap`, celui que tu as extrait) et le raccourci du Bureau ;
2. facultatif, ses données : `%LOCALAPPDATA%\dictap\` ;
3. facultatif, les modèles téléchargés : `C:\Users\<ton nom>\.cache\huggingface\`.

## Pour aller plus loin

- [Référence détaillée](docs/REFERENCE.md) : tous les gestes, les sons, la carte graphique, les
  modèles, le presse-papiers, les données.
- [Développement](docs/DEVELOPPEMENT.md) : lancer depuis le code source, les tests, l'architecture,
  fabriquer l'exécutable.
- [Fiche de l'application](FICHE_APPLICATION.md) et [feuille de route](BACKLOG.md).
- [Licences des composants tiers](licenses/THIRD_PARTY_NOTICES.md).

DicTap repose sur [faster-whisper](https://github.com/SYSTRAN/faster-whisper) et les modèles
[Whisper](https://github.com/openai/whisper) d'OpenAI, sur CTranslate2, Qt / PySide6 et, pour la
carte graphique, NVIDIA CUDA. Merci à leurs auteurs, et aux testeurs.

**Licence : [MIT](LICENSE)** — © 2026 Bricol3ur, créateur de DicTap.
