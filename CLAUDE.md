# claude-plugins — instructions pour travailler sur ce repo

Ce repo est la **marketplace de plugins Claude Code** `quiche-lorraine-games`. Chaque plugin vit dans son propre dossier sous `plugins/`. Il ne contient pas de code de jeu.

## Structure

```
.claude-plugin/marketplace.json   liste des plugins de la marketplace
plugins/<plugin>/
  .claude-plugin/plugin.json      manifeste du plugin
  skills/<skill>/SKILL.md         skills du plugin (fichiers de support dans le même dossier)
  hooks/hooks.json                hooks du plugin (optionnel)
  README.md                       présentation et usage du plugin
README.md                         présentation de la marketplace, installation, mises à jour
```

Plugins actuels :
- `plugins/game-design/` : référentiel de game design. Pour modifier ses fiches, suivre [plugins/game-design/CONTRIBUER.md](plugins/game-design/CONTRIBUER.md). Skill `pret-playtest` : validation d'un jeu Godot avant un playtest, avec le script `skills/pret-playtest/scripts/audit.py` (bibliothèque standard uniquement) ; tests : `python3 -m unittest discover -s plugins/game-design/tests`. Ses critères suivent la fiche `production/rendre-un-jeu-playtestable.md` : en changeant l'une, mettre l'autre à jour.
- `plugins/tripo/` : toute l'API Tripo 3D (génération, traitement, animation de modèles) et import dans Godot. Script `skills/generer/scripts/tripo.py` (bibliothèque standard uniquement) ; tests : `python3 -m unittest discover -s plugins/tripo/tests`.
- `plugins/elevenlabs/` : l'API ElevenLabs pour l'audio d'un jeu (voix, dialogues, bruitages, musique, transcription) et import dans Godot. Script `skills/audio/scripts/elevenlabs.py` (bibliothèque standard uniquement) ; tests : `python3 -m unittest discover -s plugins/elevenlabs/tests`.
- `plugins/steam/` : Steam pour un jeu Godot. Skill `boutique` : référentiel de préparation de la sortie, tiré de la documentation Steamworks. Skill `godotsteam` : intégration de Steamworks avec GodotSteam, avec un autoload `gabarits/steamworks.gd`. Chaque fiche date son relevé et cite ses pages : en la modifiant, relire les sources et mettre la date à jour.
- `plugins/uthana/` : l'API Uthana (animation de personnages : texte, vidéo, locomotion, rigging, retargeting) et import dans Godot. Script `skills/animer/scripts/uthana.py` (bibliothèque standard uniquement) ; tests : `python3 -m unittest discover -s plugins/uthana/tests`.

## Règles

- Un plugin n'installe que le contenu de son dossier : tout fichier dont un skill a besoin doit être dans le dossier du plugin, et de préférence dans le dossier du skill. Les liens relatifs d'un skill ne sortent jamais de son dossier.
- Un `SKILL.md` reste sous 500 lignes, et sa `description` fait au plus 1 024 caractères (claude.ai la coupe au-delà, et `claude plugin validate` le signale).
- Pas de champ `version` dans les manifestes : les utilisateurs suivent les commits de la branche par défaut.
- Un hook `SessionStart` s'exécute dans chaque session où le plugin est activé : son texte doit rester très court.

## Ajouter un plugin

1. Créer `plugins/<nom>/.claude-plugin/plugin.json` (au minimum `name`, plus `description`, `author`, `repository`).
2. Ajouter ses composants (`skills/`, `hooks/`, `agents/`…) à la racine du dossier du plugin, pas dans `.claude-plugin/`.
3. Ajouter une entrée dans `.claude-plugin/marketplace.json` avec `"source": "./plugins/<nom>"`.
4. Ajouter le plugin au tableau du [README.md](README.md) et lui écrire son propre `README.md`.

## Vérifier avant de pousser

```bash
claude plugin validate .
claude plugin validate plugins/<nom>
```

Puis vérifier que tous les liens relatifs des fichiers Markdown pointent vers des fichiers existants. Pour un test réel : `claude plugin marketplace add ./`, `claude plugin install <nom>@quiche-lorraine-games`, une session dans un dossier vierge, puis désinstaller.
