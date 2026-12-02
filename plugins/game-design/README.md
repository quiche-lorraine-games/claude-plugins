# game-design

Plugin Claude Code qui fournit un référentiel de **game design général**, en français, pour que les agents s'en servent comme référence quand ils conçoivent, implémentent ou critiquent une mécanique, un système, un niveau, une interface ou un playtest.

Le plugin contient :
- **le skill `game-design:referentiel`** : une table de routage « tâche → fiche » et une quarantaine de fiches, dont 8 fiches genres, 5 gabarits, un glossaire et une bibliographie ;
- **le skill `game-design:pret-playtest`** : valide qu'un jeu Godot 4 est prêt pour un playtest. Un script audite le projet sans le modifier, l'agent confirme en lisant le code et en interrogeant Playtrail, puis rend un verdict (prêt, prêt avec réserves, pas prêt) avec la liste de ce qu'un humain doit encore vérifier. Il couvre aussi les exigences du studio : intro, menu principal, menu pause et kit Godot (`addons/qlg_kit`) ;
- **un hook de démarrage** qui rappelle à l'agent, en une phrase, que le référentiel existe et quand le charger.

Chaque fiche suit le même format : résumé, situations où la consulter, règles concrètes et valeurs de départ, pièges, checklist, pistes d'implémentation, liens et sources.

## Installation

```bash
claude plugin marketplace add quiche-lorraine-games/claude-plugins
claude plugin install game-design@quiche-lorraine-games
```

Voir le [README de la marketplace](../../README.md) pour les sessions cloud et les mises à jour.

## Utilisation

Une fois le plugin installé, rien à faire : le hook de démarrage signale le référentiel à l'agent, qui charge le skill quand la tâche porte sur le jeu. On peut aussi le demander explicitement avec `/game-design:referentiel`.

Pour savoir si un build peut partir en playtest, demander « c'est prêt pour un playtest ? » ou lancer `/game-design:pret-playtest`. Le script se lance aussi seul, depuis la racine du jeu :

```bash
python3 ~/.claude/plugins/marketplaces/quiche-lorraine-games/plugins/game-design/skills/pret-playtest/scripts/audit.py . --distance
```

Options : `--distance` (testeurs sans toi), `--generique` (jeu hors du studio : sans intro, menus ni kit), `--kit <dossier>` (compare `addons/qlg_kit` à une copie du dépôt `godot-kit`), `--version-kit` et `--version-playtrail` (dernières versions, pour signaler une copie en retard), `--json`. Au-delà du minimum de la fiche, il regarde aussi les options de base (volume, plein écran), la CI du commit du build et la signature des exécutables Windows et macOS (alerte SmartScreen ou Gatekeeper chez les testeurs à distance). Il ne lit que GDScript et les scènes ; Unity et Unreal se vérifient avec la checklist de la fiche « Rendre un jeu playtestable ».

Pour un projet où le référentiel doit être systématiquement consulté, ajouter au `CLAUDE.md` du jeu :

```markdown
## Référentiel game design
Avant de concevoir ou d'implémenter une mécanique, un système, un niveau ou une
interface, charge le skill `game-design:referentiel` et applique la fiche
pertinente. Les décisions de ce projet (GDD, piliers, code existant) priment
sur le référentiel.
```

## Contenu

```
skills/referentiel/
  SKILL.md        règles d'usage et table de routage
  fondamentaux/   boucles de gameplay, cadres théoriques (MDA, flow, SDT…), principes de conception,
                  profils de joueurs
  ressenti/       game feel et juice, contrôles et mouvement, caméra
  systemes/       combat, IA ennemie, progression, économie, équilibrage et difficulté,
                  aléatoire et génération procédurale, multijoueur
  contenu/        level design, narration, onboarding et tutoriels
  interface/      UI/UX et HUD, audio, accessibilité
  genres/         plateforme, shooter, roguelike, puzzle, RPG, stratégie, survie-crafting, deckbuilder
  production/     processus et prototypage, rendre un jeu playtestable, playtest et métriques,
                  gabarits (GDD, fiche mécanique, persona, plan et rapport de playtest)
  glossaire.md    vocabulaire du game design
  sources.md      livres, talks et articles de référence
skills/pret-playtest/
  SKILL.md        déroulé de la validation, critères, exigences du studio, Playtrail, verdict
  scripts/audit.py  audit d'un projet Godot 4 (bibliothèque standard de Python 3)
tests/
  test_audit.py   tests du script : python3 -m unittest discover -s plugins/game-design/tests
hooks/
  hooks.json      hook SessionStart
  rappel.md       rappel injecté au démarrage (à garder court)
```

La fiche [game feel et juice](skills/referentiel/ressenti/game-feel-juice.md) contient des pistes d'implémentation spécifiques à Unreal Engine 5 ; les autres fiches sont agnostiques du moteur, avec des notes UE5, Godot ou Unity quand c'est utile.

## Contribuer

Voir [CONTRIBUER.md](CONTRIBUER.md).
