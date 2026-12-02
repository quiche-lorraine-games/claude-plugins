#!/usr/bin/env python3
"""Audit d'un projet Godot 4 avant un playtest (voir SKILL.md).

Lit project.godot, export_presets.cfg, override.cfg et le code du jeu, sans rien
modifier ni lancer, et classe chaque critère du minimum playtestable :
OK, ÉCHEC, ATTENTION, À VÉRIFIER (à la main) ou INFO.

Bibliothèque standard de Python 3 uniquement.

Codes de sortie : 0 aucun échec, 1 au moins un échec, 2 projet introuvable.
"""

import argparse
import json
import os
import re
import subprocess
import sys

OK, ECHEC, ATTENTION, A_VERIFIER, INFO = "OK", "ECHEC", "ATTENTION", "A_VERIFIER", "INFO"
LIBELLES = {OK: "OK", ECHEC: "ÉCHEC", ATTENTION: "ATTENTION", A_VERIFIER: "À VÉRIFIER", INFO: "INFO"}

CRITERES = {
    "1": "Build exporté, lancé sur une autre machine",
    "2": "Parcours jouable du début à la fin",
    "3": "Fin explicite, hors périmètre inaccessible",
    "4": "Version affichée à l'écran",
    "5": "Contrôles indiqués et fonctionnels (AZERTY, QWERTY, manette)",
    "6": "Aucun outil ni raccourci de debug accessible",
    "7": "Départ nouveau joueur, sauvegarde réinitialisable",
    "8": "Pause et sortie propres",
    "9": "Moyen de récupérer les retours",
    "10": "Accord des testeurs externes",
    "11": "Instructions d'une page (à distance)",
    "12": "Logs écrits sur disque (à distance)",
    "13": "Installation testée par quelqu'un d'extérieur (à distance)",
    "O": "Options de base : volumes, plein écran",
    "C": "CI verte sur le commit du build",
    "S1": "Studio : intro du studio au lancement",
    "S2": "Studio : menu principal",
    "S3": "Studio : menu pause",
    "K": "Studio : kit Godot (addons/qlg_kit)",
    "P": "Playtrail",
}
KIT = "addons/qlg_kit"
KIT_PLUGIN = "res://addons/qlg_kit/plugin.cfg"
KIT_GARDE = "res://addons/qlg_kit/runtime/shutdown_guard.gd"

# Dossiers jamais parcourus ; addons/ est du code tiers, lu à part.
DOSSIERS_IGNORES = {".godot", ".git", ".import", "addons", "node_modules", "__pycache__", "test", "tests"}
FICHIER_TEST = re.compile(r"(^test_.*|.*_test)\.gd$")
TAILLE_MAX = 2 * 1024 * 1024

# Feature tags fournis par Godot : un has_feature() sur l'un d'eux n'a pas
# besoin d'être déclaré dans un préréglage d'export.
FEATURES_STANDARD = {
    "editor", "editor_hint", "editor_runtime", "template", "debug", "release",
    "template_debug", "template_release", "double", "single", "64", "32",
    "x86_64", "x86_32", "x86", "arm64", "arm32", "arm", "rv64", "riscv",
    "ppc64", "ppc32", "ppc", "wasm64", "wasm32", "wasm", "mobile", "pc", "web",
    "web_android", "web_ios", "web_linuxbsd", "web_macos", "web_windows",
    "nothreads", "threads", "etc", "etc2", "s3tc", "astc", "bptc", "movie",
    "shader_baker", "android", "ios", "linux", "linuxbsd", "bsd", "freebsd",
    "netbsd", "openbsd", "macos", "windows", "visionos", "dedicated_server",
    "system_fonts", "console",
}

DEBUG_NOM = re.compile(
    r"debug|cheat|god_?mode|noclip|no_clip|console|skip_level|level_skip|"
    r"teleport|invincib|^dev_|_dev$", re.IGNORECASE)
FIN_NOM = re.compile(r"(^|[_\-/])(fin|end|ending|merci|thanks?|credits?|outro|playtest)([_\-.]|$)",
                     re.IGNORECASE)
TOUCHE_SCRIPT = re.compile(r"(?<!physical_)keycode\s*==\s*KEY_[A-Z0-9]\b|"
                           r"(?<!physical_)is_key_pressed\(\s*KEY_[A-Z0-9]\b|"
                           r"(?<!physical_)is_key_label_pressed\(\s*KEY_[A-Z0-9]\b")
TOUCHE_F = re.compile(r"(?:keycode\s*==\s*|is_(?:physical_)?key(?:_label)?_pressed\(\s*|"
                      r"\"keycode\":\s*)KEY_F[0-9]{1,2}\b")
ACTION_APPELEE = re.compile(r"is_action(?:_just)?_(?:pressed|released)\(\s*[&]?\"([^\"]+)\"")
HAS_FEATURE = re.compile(r"OS\.has_feature\(\s*\"([^\"]+)\"\s*\)")
GARDE = re.compile(r"OS\.is_debug_build\(\)|OS\.has_feature\(")
ECRITURE_USER = re.compile(r"FileAccess\.open(?:_encrypted(?:_with_pass)?|_compressed)?\([^)]*WRITE|"
                           r"\.save\(|ResourceSaver\.save\(|store_(?:var|string|line|buffer)\(")
EFFACEMENT_USER = re.compile(r"DirAccess\.remove_absolute\(|\.remove\(\s*\"user://|"
                             r"OS\.move_to_trash\(")
LIGNE_CMD = re.compile(r"OS\.get_cmdline_(?:user_)?args\(\)")
PAUSE = re.compile(r"\bpaused\s*=")
QUITTER = re.compile(r"\.quit\(")
LIEN_WEB = re.compile(r"OS\.shell_open\(\s*\"https?://")
VERSION_LUE = re.compile(r"application/config/version|QlgBuildInfo\.(?:label|version)\(")
KIT_APPLY = re.compile(r"QlgBuildInfo\.apply\(")
KIT_INTRO = re.compile(r"QlgStudioIntro\b")
KIT_TOUCHES = re.compile(r"\.define\(\s*&?\"(\w+)\"\s*,\s*\[[^\]]*\]\s*(,\s*(true|false))?")
MENU_PRINCIPAL = re.compile(r"main_?menu|menu_?principal|title_?screen|ecran_?titre|(^|/)(title|titre|menu)$",
                            re.IGNORECASE)
MENU_PAUSE = re.compile(r"pause", re.IGNORECASE)
VOLUME = re.compile(r"set_bus_volume_(?:db|linear)\(|bind_bus\(")
PLEIN_ECRAN = re.compile(r"window_set_mode\(|WINDOW_MODE_(?:EXCLUSIVE_)?FULLSCREEN|QlgGraphics\.new\(|"
                         r"apply_fullscreen\(")
KIT_ACTION = re.compile(r"godot-kit/\.github/actions/([\w-]+)@v?([\w.\-]+)")


# --- Lecture des fichiers de configuration de Godot ---------------------------------

def _equilibre(texte):
    """Vrai si les guillemets, parenthèses, crochets et accolades sont refermés."""
    profondeur, dans_chaine, echappe = 0, False, False
    for c in texte:
        if dans_chaine:
            if echappe:
                echappe = False
            elif c == "\\":
                echappe = True
            elif c == '"':
                dans_chaine = False
        elif c == '"':
            dans_chaine = True
        elif c in "([{":
            profondeur += 1
        elif c in ")]}":
            profondeur -= 1
    return profondeur <= 0 and not dans_chaine


def lire_cfg(chemin):
    """Lit un fichier au format de project.godot : {section: {clé: valeur brute}}.

    Les clés hors section vont dans la section "". Une valeur sur plusieurs
    lignes (dictionnaire d'une action, tableau) est recollée.
    """
    sections = {"": {}}
    courante = ""
    with open(chemin, encoding="utf-8", errors="replace") as f:
        lignes = f.read().splitlines()
    i = 0
    while i < len(lignes):
        ligne = lignes[i].strip()
        i += 1
        if not ligne or ligne.startswith(";") or ligne.startswith("#"):
            continue
        if ligne.startswith("[") and ligne.endswith("]") and "=" not in ligne:
            courante = ligne[1:-1].strip()
            sections.setdefault(courante, {})
            continue
        if "=" not in ligne:
            continue
        cle, valeur = ligne.split("=", 1)
        while not _equilibre(valeur) and i < len(lignes):
            valeur += "\n" + lignes[i]
            i += 1
        sections[courante][cle.strip()] = valeur.strip()
    return sections


def chaine(valeur):
    """Valeur d'une chaîne Godot ("..."), sinon la valeur brute ; None reste None."""
    if valeur is None:
        return None
    v = valeur.strip()
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        return bytes(v[1:-1], "utf-8").decode("unicode_escape").encode("latin-1").decode("utf-8") \
            if "\\" in v else v[1:-1]
    return v


def chaines_de(valeur):
    """Les chaînes d'un PackedStringArray(...) ou d'un tableau."""
    if not valeur:
        return []
    return re.findall(r'"((?:[^"\\]|\\.)*)"', valeur)


def reglage(cfg, chemin_complet, defaut=None):
    """project.godot range « application/config/name » sous [application] config/name."""
    section, _, cle = chemin_complet.partition("/")
    return cfg.get(section, {}).get(cle, defaut)


def vrai(valeur):
    return valeur is not None and valeur.strip().lower() == "true"


# --- Code du jeu ----------------------------------------------------------------------

class Code:
    """Les scripts et scènes du jeu, lus une fois : sans addons/ (code tiers), sans les tests
    (dossiers test/ et tests/, fichiers test_*.gd et *_test.gd), sans les dossiers qui ont un
    .gdignore (Godot ne les importe pas)."""

    def __init__(self, racine):
        self.racine = racine
        self.fichiers = {}  # chemin relatif -> texte
        for dossier, sous, noms in os.walk(racine):
            sous[:] = sorted(d for d in sous if d not in DOSSIERS_IGNORES and not d.startswith(".")
                             and not os.path.exists(os.path.join(dossier, d, ".gdignore")))
            for nom in sorted(noms):
                if not nom.endswith((".gd", ".tscn")) or FICHIER_TEST.match(nom):
                    continue
                chemin = os.path.join(dossier, nom)
                try:
                    if os.path.getsize(chemin) > TAILLE_MAX:
                        continue
                    with open(chemin, encoding="utf-8", errors="replace") as f:
                        self.fichiers[os.path.relpath(chemin, racine).replace(os.sep, "/")] = f.read()
                except OSError:
                    continue

    def chercher(self, motif):
        """{fichier: [(numéro de ligne, ligne)]} pour un motif compilé."""
        trouves = {}
        for rel, texte in self.fichiers.items():
            for n, ligne in enumerate(texte.splitlines(), 1):
                if motif.search(ligne) and not ligne.lstrip().startswith("#"):
                    trouves.setdefault(rel, []).append((n, ligne.strip()))
        return trouves

    def fichiers_avec(self, motif):
        return sorted(rel for rel, texte in self.fichiers.items() if motif.search(texte))


def lister(trouves, limite=8):
    """Lignes de détail « fichier:ligne  code » pour un résultat de Code.chercher."""
    details = []
    for rel in sorted(trouves):
        for n, ligne in trouves[rel]:
            details.append(f"{rel}:{n}  {ligne[:120]}")
    if len(details) > limite:
        reste = len(details) - limite
        details = details[:limite] + [f"… et {reste} autre(s)"]
    return details


# --- Événements des actions -----------------------------------------------------------

def evenements(valeur_action):
    """Les objets InputEvent d'une action de [input], sous forme de dictionnaires."""
    resultat = []
    for m in re.finditer(r"Object\((InputEvent\w+),(.*?)\)(?=\s*[,\]])", valeur_action, re.S):
        champs = dict(re.findall(r'"(\w+)":\s*("[^"]*"|[^,]+)', m.group(2)))
        champs = {k: v.strip() for k, v in champs.items()}
        champs["type"] = m.group(1)
        resultat.append(champs)
    return resultat


def _entier(valeur, defaut=0):
    try:
        return int(valeur)
    except (TypeError, ValueError):
        return defaut


def touche_dependante_disposition(ev):
    """Caractère de la touche si l'événement dépend de la disposition du clavier."""
    if ev["type"] != "InputEventKey":
        return None
    if _entier(ev.get("physical_keycode")) != 0:
        return None
    code = _entier(ev.get("keycode")) or _entier(ev.get("key_label"))
    if 33 <= code <= 126:  # caractère imprimable : lettre, chiffre, ponctuation
        return chr(code)
    return None


# --- Audit ----------------------------------------------------------------------------

class Audit:
    def __init__(self, racine, distance=False, studio=True, kit_reference=None, derniere_kit=None,
                 derniere_playtrail=None):
        self.racine = os.path.abspath(racine)
        self.distance = distance
        self.studio = studio
        self.kit_reference = kit_reference
        if not derniere_kit and kit_reference:
            derniere_kit = lire_texte(os.path.join(kit_reference, KIT, "VERSION")).strip() or None
        self.derniere_kit = derniere_kit
        self.derniere_playtrail = derniere_playtrail
        self.resultats = []
        self.projet = lire_cfg(os.path.join(self.racine, "project.godot"))
        chemin_presets = os.path.join(self.racine, "export_presets.cfg")
        self.presets_cfg = lire_cfg(chemin_presets) if os.path.isfile(chemin_presets) else None
        chemin_override = os.path.join(self.racine, "override.cfg")
        self.override = lire_cfg(chemin_override) if os.path.isfile(chemin_override) else None
        self.code = Code(self.racine)
        self.playtrail_dossier = os.path.join(self.racine, "addons", "playtrail")

    def ajouter(self, critere, statut, message, details=None):
        self.resultats.append({"critere": critere, "titre": CRITERES[critere], "statut": statut,
                               "message": message, "details": details or []})

    # Informations générales

    def nom(self):
        return chaine(reglage(self.projet, "application/config/name")) or os.path.basename(self.racine)

    def version_godot(self):
        for f in chaines_de(reglage(self.projet, "application/config/features")):
            if re.fullmatch(r"\d+\.\d+", f):
                return f
        return None

    def presets(self):
        if not self.presets_cfg:
            return []
        resultat = []
        for section, valeurs in self.presets_cfg.items():
            if re.fullmatch(r"preset\.\d+", section):
                resultat.append({
                    "nom": chaine(valeurs.get("name")) or section,
                    "plateforme": chaine(valeurs.get("platform")) or "?",
                    "chemin": chaine(valeurs.get("export_path")) or "",
                    "options": self.presets_cfg.get(section + ".options", {}),
                    "features": [x.strip() for x in (chaine(valeurs.get("custom_features")) or "").split(",")
                                 if x.strip()],
                })
        return resultat

    def actions(self):
        return {nom: evenements(valeur) for nom, valeur in self.projet.get("input", {}).items()}

    def autoloads(self):
        """Les autoloads, dans leur ordre de chargement."""
        return {nom: chaine(v).lstrip("*") for nom, v in self.projet.get("autoload", {}).items()}

    def texte_res(self, chemin_res):
        """Texte d'un fichier res:// ; pour une scène, aussi celui de ses scripts."""
        if not chemin_res or not chemin_res.startswith("res://"):
            return ""
        chemin = os.path.join(self.racine, chemin_res[len("res://"):])
        try:
            with open(chemin, encoding="utf-8", errors="replace") as f:
                texte = f.read()
        except OSError:
            return ""
        if chemin.endswith(".tscn"):
            for script in re.findall(r'type="Script"[^\]]*path="(res://[^"]+\.gd)"', texte):
                texte += "\n" + self.texte_res(script)
        return texte

    def kit_present(self):
        return os.path.isfile(os.path.join(self.racine, KIT, "VERSION")) or \
            os.path.isfile(os.path.join(self.racine, KIT, "plugin.cfg"))

    def kit_version_par_tag(self):
        """Vrai si le jeu prend sa version du tag git par QlgBuildInfo.apply()."""
        return self.kit_present() and bool(self.code.fichiers_avec(KIT_APPLY))

    # Critères

    def scene_principale(self):
        scene = chaine(reglage(self.projet, "application/run/main_scene"))
        if not scene:
            self.ajouter("2", ECHEC, "Aucune scène principale (application/run/main_scene) : "
                                     "le build exporté ne démarre sur rien.")
            return
        if scene.startswith("res://"):
            if not os.path.isfile(os.path.join(self.racine, scene[len("res://"):])):
                self.ajouter("2", ECHEC, f"La scène principale {scene} n'existe pas.")
                return
        elif scene.startswith("uid://"):
            trouvee = [rel for rel, t in self.code.fichiers.items()
                       if rel.endswith(".tscn") and f'uid="{scene}"' in t.split("\n", 1)[0]]
            if trouvee:
                scene = f"{scene} ({trouvee[0]})"
        self.ajouter("2", A_VERIFIER,
                     f"Scène principale : {scene}. Joue le parcours testé en entier sur le build exporté, "
                     "sans crash ni blocage : aucun outil ne le vérifie à ta place.")

    def export(self):
        presets = self.presets()
        if self.presets_cfg is None:
            self.ajouter("1", ECHEC, "Pas d'export_presets.cfg : aucun préréglage d'export. "
                                     "Crée-en un (Projet > Exporter) pour la plateforme des testeurs.")
            return
        if not presets:
            self.ajouter("1", ECHEC, "export_presets.cfg ne contient aucun préréglage.")
            return
        details = []
        sans_chemin = []
        for p in presets:
            features = f", features : {', '.join(p['features'])}" if p["features"] else ""
            details.append(f"« {p['nom']} » ({p['plateforme']}) → {p['chemin'] or '(pas de chemin)'}{features}")
            if not p["chemin"]:
                sans_chemin.append(p["nom"])
        if sans_chemin:
            self.ajouter("1", ATTENTION, "Préréglage(s) sans chemin d'export : "
                         + ", ".join(f"« {n} »" for n in sans_chemin)
                         + ". L'export en ligne de commande demande un chemin.", details)
        else:
            self.ajouter("1", A_VERIFIER, f"{len(presets)} préréglage(s) d'export. Exporte en release "
                         "et lance le build sur une machine qui n'a pas servi au développement.", details)

        # Feature tags testés par le code mais déclarés nulle part
        declarees = {f for p in presets for f in p["features"]}
        utilisees = {}
        for rel, lignes in self.code.chercher(HAS_FEATURE).items():
            for _, ligne in lignes:
                for f in HAS_FEATURE.findall(ligne):
                    utilisees.setdefault(f, set()).add(rel)
        orphelines = {f: fs for f, fs in utilisees.items()
                      if f not in declarees and f not in FEATURES_STANDARD and not re.fullmatch(r"[\d.]+", f)}
        if orphelines:
            self.ajouter("1", ATTENTION, "Le code teste des feature tags qu'aucun préréglage ne déclare : "
                         + ", ".join(f"« {f} »" for f in sorted(orphelines))
                         + ". Dans le build exporté, ces tests sont toujours faux.",
                         [f"{f} : {', '.join(sorted(fs))}" for f, fs in sorted(orphelines.items())])

    def fin(self):
        candidats = [rel for rel in self.code.fichiers if FIN_NOM.search(os.path.splitext(rel)[0])]
        if candidats:
            self.ajouter("3", A_VERIFIER, "Écran de fin possible : vérifie qu'il termine le parcours testé "
                         "(« Fin du playtest, merci ») et que la suite est inaccessible.", sorted(candidats)[:8])
        else:
            self.ajouter("3", A_VERIFIER, "Aucun script ni scène ne ressemble à un écran de fin "
                         "(fin, end, merci, credits, playtest). Vérifie qu'il en existe un.")

    def version(self):
        version = chaine(reglage(self.projet, "application/config/version"))
        if self.kit_version_par_tag():
            self.ajouter("4", A_VERIFIER, "Version tirée du tag git par QlgBuildInfo : "
                         + version_kit(self.racine) + ". Vérifie qu'elle s'affiche à l'écran "
                         "(QlgBuildInfo.label()).", lister(self.code.chercher(VERSION_LUE), 4))
        elif not version:
            self.ajouter("4", ECHEC, "application/config/version est vide : aucun retour ne pourra être "
                         "relié à un build. Renseigne-la (Projet > Paramètres > Application > Config).")
        else:
            lue = self.code.chercher(VERSION_LUE)
            if lue:
                self.ajouter("4", A_VERIFIER, f"Version {version}, lue par le jeu : vérifie qu'elle s'affiche "
                             "à l'écran (menu pause ou coin de l'écran).", lister(lue, 4))
            else:
                self.ajouter("4", ATTENTION, f"Version {version}, mais le code du jeu ne la lit nulle part "
                             "(ProjectSettings.get_setting(\"application/config/version\")) : "
                             "elle n'est sans doute pas affichée.")
        etat = git(self.racine, "status", "--porcelain", "--", ".")
        if etat is None:
            return
        description = git(self.racine, "describe", "--tags", "--always", "--dirty")
        if etat.strip():
            n = len(etat.strip().splitlines())
            self.ajouter("4", ATTENTION, f"{n} fichier(s) modifié(s) ou non suivi(s) dans git : un build fait "
                         "maintenant ne correspondrait à aucun commit. Commite avant d'exporter.",
                         [f"git describe : {description.strip()}"] if description else [])
        elif description:
            self.ajouter("4", INFO, f"Dépôt git propre, commit {description.strip()}.")

    def controles(self):
        actions = self.actions()
        # Les actions redéfinies par QlgKeys.define() du kit : par position, sauf « false » explicite.
        par_kit = set()
        for rel, texte in self.code.fichiers.items():
            for m in KIT_TOUCHES.finditer(texte):
                if m.group(3) != "false":
                    par_kit.add(m.group(1))
        dependantes = []
        manette = []
        for nom, evs in sorted(actions.items()):
            for ev in evs:
                c = touche_dependante_disposition(ev)
                if c and nom not in par_kit:
                    dependantes.append(f"{nom} : touche « {c} » par caractère, pas par position physique")
                if ev["type"].startswith("InputEventJoypad"):
                    manette.append(nom)
        if dependantes:
            self.ajouter("5", ATTENTION, f"{len(dependantes)} touche(s) liée(s) au caractère : sur un clavier "
                         "d'une autre disposition (AZERTY, QWERTY), elles changent de place. Dans la carte des "
                         "entrées, choisis « Physical Keycode » pour les déplacements et actions à la main gauche.",
                         dependantes[:12])
        codees = self.code.chercher(TOUCHE_SCRIPT)
        if codees:
            self.ajouter("5", ATTENTION, "Touches codées en dur dans les scripts, par caractère : à remplacer "
                         "par des actions de la carte des entrées, ou par physical_keycode.", lister(codees))
        if actions and not manette:
            self.ajouter("5", INFO, "Aucune action n'a d'événement manette : si des testeurs jouent à la "
                         "manette, ajoute-les.")
        elif manette:
            self.ajouter("5", INFO, f"{len(set(manette))} action(s) jouable(s) à la manette.")
        self.ajouter("5", A_VERIFIER, "Vérifie que les contrôles sont indiqués (à l'écran ou sur une fiche) et "
                     "essaie-les en AZERTY, en QWERTY et avec la manette prévue.")

    def debug(self):
        trouves = []
        for nom, evs in sorted(self.actions().items()):
            if DEBUG_NOM.search(nom):
                touches = [e for e in evs if e["type"] == "InputEventKey"]
                trouves.append(("action", nom, f"action « {nom} » ({len(touches)} touche(s))"))
        for nom, chemin in sorted(self.autoloads().items()):
            if DEBUG_NOM.search(nom) or DEBUG_NOM.search(os.path.basename(chemin)):
                trouves.append(("autoload", chemin, f"autoload « {nom} » ({chemin}), chargé dans tous les builds"))
        noms_debug = {n for t, n, _ in trouves if t == "action"}

        non_gardes, gardes = [], []
        for rel, texte in sorted(self.code.fichiers.items()):
            if not rel.endswith(".gd"):
                continue
            lignes = []
            for n, ligne in enumerate(texte.splitlines(), 1):
                actions = set(ACTION_APPELEE.findall(ligne))
                f_keys = TOUCHE_F.findall(ligne)
                if (actions & noms_debug) or f_keys:
                    lignes.append(f"{rel}:{n}  {ligne.strip()[:120]}")
            if DEBUG_NOM.search(os.path.basename(rel)) and not lignes:
                lignes.append(f"{rel} (nom de fichier)")
            if lignes:
                (gardes if GARDE.search(texte) else non_gardes).extend(lignes)

        details = [d for _, _, d in trouves]
        autoload_debug = [n for t, n, _ in trouves if t == "autoload"]
        if non_gardes or autoload_debug:
            self.ajouter("6", ATTENTION, "Raccourcis ou outils de debug que rien ne retire du build de playtest. "
                         "Entoure-les de OS.is_debug_build() (et exporte en release) ou d'un feature tag "
                         "absent du préréglage de playtest.", details + non_gardes[:10])
        elif gardes or trouves:
            self.ajouter("6", INFO, "Outils de debug protégés par OS.is_debug_build() ou OS.has_feature() : "
                         "exporte en release, avec un préréglage qui n'a pas la feature de debug.",
                         details + gardes[:10])
        else:
            self.ajouter("6", OK, "Aucun raccourci de debug détecté (actions, autoloads, touches F1-F12). "
                         "Ce contrôle ne voit que les noms usuels : vérifie aussi en jeu.")

    def sauvegarde(self):
        ecrit = [rel for rel, t in self.code.fichiers.items()
                 if rel.endswith(".gd") and (("user://" in t and ECRITURE_USER.search(t))
                                             or re.search(r"^extends\s+QlgSettings\b", t, re.M))]
        if not ecrit:
            self.ajouter("7", OK, "Le jeu n'écrit rien dans user:// : chaque lancement part de zéro.")
            return
        par_option = [rel for rel, t in self.code.fichiers.items()
                      if LIGNE_CMD.search(t) and re.search(r"reset|r[ée]initialis|efface|wipe|clear", t, re.I)]
        effacement = [rel for rel, t in self.code.fichiers.items() if EFFACEMENT_USER.search(t)]
        if par_option:
            self.ajouter("7", OK, "Le jeu garde des données d'un lancement à l'autre (sauvegarde, réglages), et une option de ligne de commande semble "
                         "les réinitialiser : vérifie-la entre deux testeurs.", sorted(ecrit)[:5] + sorted(par_option)[:3])
        elif effacement:
            self.ajouter("7", A_VERIFIER, "Le jeu garde des données d'un lancement à l'autre (sauvegarde, réglages) et sait effacer des fichiers : vérifie "
                         "qu'on peut repartir de zéro entre deux testeurs (menu, option).",
                         sorted(ecrit)[:5] + sorted(effacement)[:3])
        else:
            self.ajouter("7", ATTENTION, "Le jeu garde des données d'un lancement à l'autre (sauvegarde, réglages), et rien ne semble les remettre à zéro : "
                         "le testeur suivant héritera de la progression et des réglages du précédent. Ajoute une option "
                         "(par exemple --reset-profile) ou efface le dossier user:// entre deux testeurs.",
                         sorted(ecrit)[:8])

    def pause_sortie(self):
        pause = self.code.chercher(PAUSE)
        quitter = self.code.chercher(QUITTER)
        mode = _entier(chaine(reglage(self.projet, "display/window/size/mode")))
        plein_ecran = mode in (3, 4)
        if not pause:
            self.ajouter("8", ATTENTION, "Aucune pause trouvée (get_tree().paused = …) : le testeur ne pourra "
                         "pas interrompre la partie.")
        if not quitter and plein_ecran:
            self.ajouter("8", ATTENTION, "Jeu en plein écran sans get_tree().quit() : le testeur ne pourra "
                         "quitter qu'avec Alt+F4.")
        elif not quitter:
            self.ajouter("8", INFO, "Aucun get_tree().quit() : on ne quitte qu'en fermant la fenêtre.")
        if pause or quitter:
            trouve = " et ".join(x for x, ok in (("pause", pause), ("sortie", quitter)) if ok)
            self.ajouter("8", A_VERIFIER, f"Trouvé : {trouve}. Vérifie en jeu que le testeur peut "
                         "interrompre et quitter sans perdre la partie.", lister(pause, 3) + lister(quitter, 3))

    def retours(self, playtrail_actif):
        if playtrail_actif:
            self.ajouter("9", OK, "Playtrail est configuré : F8 (action playtrail_feedback) ouvre le "
                         "formulaire de retour, avec capture et position. Prépare aussi le questionnaire "
                         "ou la grille d'observation.")
            return
        liens = self.code.chercher(LIEN_WEB)
        if liens:
            self.ajouter("9", A_VERIFIER, "Lien web ouvert par le jeu : vérifie que c'est le questionnaire "
                         "et qu'il s'ouvre depuis l'écran de fin.", lister(liens, 4))
        else:
            self.ajouter("9", A_VERIFIER, "Rien dans le jeu ne recueille les retours : prépare un questionnaire "
                         "(lien sur l'écran de fin) ou une grille d'observation.")

    def accord(self):
        self.ajouter("10", A_VERIFIER, "Testeurs externes : recueille leur accord sur ce qui est enregistré "
                     "(vidéo, voix, données), et celui des parents pour un mineur.")

    def distance_manuel(self):
        self.ajouter("11", A_VERIFIER, "Rédige une page d'instructions : installer, lancer, contrôles, durée, "
                     "où envoyer ses retours, qui contacter, où sont les logs.")
        self.ajouter("13", A_VERIFIER, "Fais installer le build par quelqu'un d'extérieur à l'équipe, depuis "
                     "le canal de distribution réel.")

    def logs(self):
        debug = self.projet.get("debug", {})
        pc = debug.get("file_logging/enable_file_logging.pc")
        general = debug.get("file_logging/enable_file_logging")
        actif = vrai(pc) if pc is not None else (True if general is None else vrai(general))
        chemin = chaine(debug.get("file_logging/log_path")) or "user://logs/godot.log"
        if not actif:
            statut = ECHEC if self.distance else ATTENTION
            self.ajouter("12", statut, "Les logs sur disque sont désactivés "
                         "(debug/file_logging/enable_file_logging.pc) : un crash chez un testeur restera "
                         "inexpliqué. Réactive-les.")
            return
        self.ajouter("12", OK if self.distance else INFO, f"Logs écrits dans {chemin}. À indiquer dans les "
                     "instructions :", self.chemins_user(chemin))

    def chemins_user(self, chemin):
        rel = chemin[len("user://"):] if chemin.startswith("user://") else None
        if rel is None:
            return [chemin]
        perso = vrai(reglage(self.projet, "application/config/use_custom_user_dir"))
        nom_perso = chaine(reglage(self.projet, "application/config/custom_user_dir_name"))
        if perso and nom_perso:
            base = {"Windows": f"%APPDATA%\\{nom_perso}", "macOS": f"~/Library/Application Support/{nom_perso}",
                    "Linux": f"~/.local/share/{nom_perso}"}
        else:
            n = self.nom()
            base = {"Windows": f"%APPDATA%\\Godot\\app_userdata\\{n}",
                    "macOS": f"~/Library/Application Support/Godot/app_userdata/{n}",
                    "Linux": f"~/.local/share/godot/app_userdata/{n}"}
        lignes = []
        for systeme, b in base.items():
            if systeme == "Windows":
                lignes.append(f"{systeme} : {b}\\" + rel.replace("/", "\\"))
            else:
                lignes.append(f"{systeme} : {b}/{rel}")
        return lignes

    def workflows(self):
        dossier = os.path.join(self.racine, ".github", "workflows")
        if not os.path.isdir(dossier):
            return {}
        return {nom: lire_texte(os.path.join(dossier, nom)) for nom in sorted(os.listdir(dossier))
                if nom.endswith((".yml", ".yaml"))}

    def options(self):
        volume = self.code.fichiers_avec(VOLUME)
        plein_ecran = self.code.fichiers_avec(PLEIN_ECRAN)
        if not volume:
            self.ajouter("O", ATTENTION, "Aucun réglage de volume (AudioServer.set_bus_volume_db, ou bind_bus du "
                         "kit) : un testeur gêné par le son ne peut que couper tout son ordinateur.")
        if not plein_ecran:
            self.ajouter("O", ATTENTION, "Aucun passage plein écran ou fenêtré (DisplayServer.window_set_mode, ou "
                         "QlgGraphics du kit).")
        if volume and plein_ecran:
            self.ajouter("O", A_VERIFIER, "Volume et plein écran trouvés : vérifie qu'ils sont dans les options, "
                         "et gardés d'un lancement à l'autre.", sorted(set(volume + plein_ecran))[:6])

    def ci(self):
        workflows = self.workflows()
        commit = (git(self.racine, "rev-parse", "--short", "HEAD") or "").strip()
        if not workflows:
            self.ajouter("C", INFO, "Pas de CI (.github/workflows) : lance les tests du jeu à la main sur le "
                         "commit du build" + (f" ({commit})." if commit else "."))
            return
        details = []
        for nom, texte in workflows.items():
            tests = "test-headless" in texte or re.search(r"godot[^\n]*(--script|-s )|gut_cmdln|godot_test\.sh",
                                                         texte)
            details.append(f"{nom}{' : lance des tests' if tests else ''}")
        self.ajouter("C", A_VERIFIER, "Vérifie que la CI est verte sur le commit du build"
                     + (f" ({commit})" if commit else "") + " : un test rouge sur ce commit se retrouvera "
                     "chez les testeurs.", details)

    def signature(self):
        for p in self.presets():
            o = p["options"]
            if p["plateforme"] == "Windows Desktop" and not vrai(o.get("codesign/enable")):
                self.ajouter("13", ATTENTION, f"« {p['nom']} » : l'exécutable n'est pas signé. Téléchargé avec "
                             "un navigateur, Windows SmartScreen le bloque (« Windows a protégé votre "
                             "ordinateur »). Dis dans les instructions de cliquer sur « Informations "
                             "complémentaires » puis « Exécuter quand même », ou distribue par Steam.")
            if p["plateforme"] == "macOS" and _entier(chaine(o.get("notarization/notarization"))) == 0:
                self.ajouter("13", ATTENTION, f"« {p['nom']} » : l'application n'est pas notarisée. "
                             "Téléchargée, macOS (Gatekeeper) refuse de l'ouvrir. Dis dans les instructions d'aller "
                             "dans Réglages Système > Confidentialité et sécurité > « Ouvrir quand même », ou "
                             "distribue par Steam.")

    # Exigences du studio Quiche Lorraine Games

    def intro_studio(self):
        if not self.kit_present():
            self.ajouter("S1", ATTENTION, "Pas d'intro du studio : elle vient du kit (QlgStudioIntro), "
                         "absent de ce projet.")
            return
        utilise = self.code.chercher(KIT_INTRO)
        if utilise:
            self.ajouter("S1", A_VERIFIER, "QlgStudioIntro est utilisée : vérifie au lancement du build qu'elle "
                         "joue avant le menu, avec le son, et qu'une touche la passe.", lister(utilise, 3))
        else:
            self.ajouter("S1", ATTENTION, "Le kit est là, mais QlgStudioIntro n'est utilisée nulle part : "
                         "joue-la au lancement, avant le menu principal (README du kit, § 9).")

    def menus(self):
        sans_ext = {rel: os.path.splitext(rel)[0] for rel in self.code.fichiers}
        principal = sorted(rel for rel, base in sans_ext.items()
                           if MENU_PRINCIPAL.search(os.path.basename(base)) or MENU_PRINCIPAL.search(base))
        if principal:
            self.ajouter("S2", A_VERIFIER, "Menu principal trouvé : vérifie qu'il s'ouvre après l'intro, "
                         "lance la partie et permet de quitter.", principal[:6])
        else:
            self.ajouter("S2", ATTENTION, "Aucune scène ni script de menu principal (main_menu, menu_principal, "
                         "title_screen, titre) : le jeu démarre directement dans la partie.")
        pause = sorted(rel for rel, base in sans_ext.items() if MENU_PAUSE.search(os.path.basename(base)))
        if pause:
            self.ajouter("S3", A_VERIFIER, "Menu pause trouvé : vérifie qu'il met le jeu en pause, reprend, "
                         "affiche la version et permet de quitter.", pause[:6])
        elif self.code.chercher(PAUSE):
            self.ajouter("S3", ATTENTION, "Le jeu se met en pause, mais aucune scène ni script ne ressemble à "
                         "un menu pause (nom contenant « pause »).")
        else:
            self.ajouter("S3", ATTENTION, "Aucun menu pause.")

    def kit(self):
        if not self.kit_present():
            self.ajouter("K", ATTENTION, "Le kit Godot du studio n'est pas intégré : copie addons/qlg_kit avec "
                         "tools/sync_kit.sh du dépôt godot-kit, au tag voulu.")
            return
        version = lire_texte(os.path.join(self.racine, KIT, "VERSION")).strip() or "?"
        details = [f"kit {version}"]
        if self.derniere_kit and comparer_versions(version, self.derniere_kit) < 0:
            self.ajouter("K", ATTENTION, f"Le jeu a le kit {version}, la dernière version est la "
                         f"{self.derniere_kit} : monte de version (tools/sync_kit.sh du kit, et le tag dans les "
                         "uses: de la CI), ou garde celle-ci en connaissance de cause.")
        if self.kit_reference:
            self.comparer_kit(version)
        actives = chaines_de(reglage(self.projet, "editor_plugins/enabled"))
        if KIT_PLUGIN not in actives:
            self.ajouter("K", ATTENTION, "Le plugin du kit n'est pas activé : la version du build n'est pas "
                         "écrite dans le .pck à l'export (QlgBuildInfo).")
        autoloads = self.autoloads()
        if KIT_GARDE not in autoloads.values():
            self.ajouter("K", ATTENTION, "Pas d'autoload QlgShutdownGuard : le jeu peut planter à la fermeture "
                         "sous Windows (README du kit, § 5).")
        # QlgBuildInfo.apply() dans un autoload chargé avant Playtrail
        noms = list(autoloads)
        avec_apply = [n for n in noms if KIT_APPLY.search(self.texte_res(autoloads[n]))]
        if not self.code.fichiers_avec(KIT_APPLY):
            self.ajouter("K", ATTENTION, "QlgBuildInfo.apply() n'est appelé nulle part : la version du build "
                         "reste celle de project.godot, écrite à la main.")
        elif "Playtrail" in autoloads:
            if not avec_apply:
                self.ajouter("K", ATTENTION, "QlgBuildInfo.apply() n'est dans aucun autoload : Playtrail lit la "
                             "version avant qu'elle soit posée. Appelle-le dans le premier autoload.")
            elif noms.index(avec_apply[0]) > noms.index("Playtrail"):
                self.ajouter("K", ATTENTION, f"QlgBuildInfo.apply() est dans l'autoload « {avec_apply[0]} », "
                             "chargé après Playtrail : remonte-le avant Playtrail dans la liste des autoloads.")
        actions = {}  # action du kit -> tags référencés
        for nom, texte in self.workflows().items():
            for action, tag in KIT_ACTION.findall(texte):
                actions.setdefault(action, set()).add(tag)
        tags = sorted({t for ts in actions.values() for t in ts})
        if tags and version != "?" and any(t != version for t in tags):
            self.ajouter("K", ATTENTION, f"La CI référence le kit {', '.join('v' + t for t in tags)}, mais la "
                         f"copie du jeu est en {version} : l'action check-kit échouera. Aligne les deux.")
        if not actions:
            details.append("CI : aucun workflow n'utilise les actions du kit")
        else:
            details.append("CI : actions du kit " + ", ".join(sorted(actions)))
            if "check-kit" not in actions:
                details.append("check-kit absente : rien ne vérifie que la copie du kit n'a pas divergé")
        self.ajouter("K", INFO, "Kit intégré.", details)

    def comparer_kit(self, version):
        reference = os.path.join(self.kit_reference, KIT)
        if not os.path.isdir(reference):
            self.ajouter("K", INFO, f"Pas de {KIT} dans {self.kit_reference} : copie non comparée.")
            return
        v_ref = lire_texte(os.path.join(reference, "VERSION")).strip()
        if v_ref and v_ref != version:
            self.ajouter("K", INFO, f"Copie non comparée : le jeu a le kit {version}, la référence est en {v_ref}.")
            return
        locale = os.path.join(self.racine, KIT)
        differents = []
        for dossier, sous, noms in os.walk(reference):
            sous[:] = [d for d in sous if not d.startswith(".") and d != "__pycache__"]
            for nom in noms:
                if nom.endswith((".import", ".uid", ".pyc")):
                    continue
                a = os.path.join(dossier, nom)
                rel = os.path.relpath(a, reference)
                b = os.path.join(locale, rel)
                if not os.path.isfile(b) or lire_octets(a) != lire_octets(b):
                    differents.append(rel.replace(os.sep, "/"))
        if differents:
            self.ajouter("K", ATTENTION, f"La copie du kit {version} diffère de la référence : on ne modifie "
                         "jamais addons/qlg_kit dans un jeu (l'action check-kit échouera).", sorted(differents)[:10])
        else:
            self.ajouter("K", OK, f"Copie du kit {version} identique à la référence.")

    def playtrail(self):
        """Vérifie l'intégration du SDK Playtrail ; renvoie vrai s'il est configuré pour envoyer."""
        autoload = self.autoloads().get("Playtrail")
        present = os.path.isdir(self.playtrail_dossier) or autoload or "playtrail" in self.projet
        if not present:
            self.ajouter("P", INFO, "Playtrail n'est pas intégré : la section Playtrail du skill ne s'applique pas.")
            return False
        actif = True
        cfg_plugin = os.path.join(self.playtrail_dossier, "plugin.cfg")
        version_sdk = None
        if os.path.isfile(cfg_plugin):
            version_sdk = chaine(lire_cfg(cfg_plugin).get("plugin", {}).get("version"))
            if self.derniere_playtrail and comparer_versions(version_sdk or "0", self.derniere_playtrail) < 0:
                self.ajouter("P", ATTENTION, f"Le SDK Playtrail du jeu est en {version_sdk}, la dernière version est "
                             f"la {self.derniere_playtrail} : remplace addons/playtrail/ (CHANGELOG du SDK), ou "
                             "garde celle-ci en connaissance de cause.")
        else:
            self.ajouter("P", ECHEC, "addons/playtrail/ est absent alors que le projet y fait référence.")
            actif = False
        actives = chaines_de(reglage(self.projet, "editor_plugins/enabled"))
        if os.path.isfile(cfg_plugin) and "res://addons/playtrail/plugin.cfg" not in actives:
            self.ajouter("P", ATTENTION, "Le plugin Playtrail n'est pas activé (Projet > Paramètres > Plugins).")
        if not autoload:
            self.ajouter("P", ECHEC, "Pas d'autoload Playtrail : le SDK ne tourne pas. Active le plugin.")
            actif = False

        def lire(cle):
            dans_projet = chaine(self.projet.get("playtrail", {}).get(cle)) or ""
            dans_override = chaine((self.override or {}).get("playtrail", {}).get(cle)) or ""
            return (dans_override or dans_projet).strip(), bool(dans_override) and not dans_projet

        url, url_override = lire("api_url")
        cle, cle_override = lire("ingestion_key")
        if not url:
            self.ajouter("P", ECHEC, "playtrail/api_url est vide : le SDK est inactif et n'enverra rien.")
            actif = False
        elif re.match(r"http://(localhost|127\.0\.0\.1|\[::1\])([:/]|$)", url):
            self.ajouter("P", ECHEC if self.distance else ATTENTION,
                         f"playtrail/api_url pointe vers la machine elle-même ({url}) : les sessions des "
                         "testeurs sur une autre machine n'arriveront pas.")
        elif not url.startswith("https://"):
            self.ajouter("P", ECHEC, f"playtrail/api_url n'est pas en https ({url}) : le SDK reste inactif.")
            actif = False
        if not cle:
            self.ajouter("P", ECHEC, "playtrail/ingestion_key est vide : le SDK est inactif et n'enverra rien.")
            actif = False
        elif not cle.startswith("pt_ingest_"):
            self.ajouter("P", ATTENTION, "playtrail/ingestion_key ne commence pas par pt_ingest_ : "
                         "vérifie que c'est bien une clé d'ingestion.")
        if url_override or cle_override:
            self.ajouter("P", ATTENTION, "L'adresse ou la clé ne vient que d'override.cfg (réglage local, en "
                         "général ignoré par git) : vérifie qu'elle est bien dans le build exporté, sinon le "
                         "SDK y est inactif.")
        version = chaine(reglage(self.projet, "application/config/version"))
        commit = chaine(self.projet.get("playtrail", {}).get("build_commit"))
        details = [f"SDK {version_sdk or '?'}, Godot {self.version_godot() or '?'}",
                   f"api_url : {url or '(vide)'}",
                   f"clé : {cle[:18] + '…' if cle else '(vide)'}",
                   "build : " + ("tag git, par QlgBuildInfo" if self.kit_version_par_tag() else
                                 (version or "(vide)") + (f" ({commit})" if commit else ""))]
        g = self.version_godot()
        if g and tuple(map(int, g.split("."))) < (4, 6):
            self.ajouter("P", ATTENTION, f"Le projet vise Godot {g} ; le SDK Playtrail est fait pour 4.6 et 4.7.")
        if actif:
            self.ajouter("P", A_VERIFIER, "SDK configuré. Compare le début de la clé et le build avec la "
                         "plateforme (list_ingestion_keys, list_builds, list_playtests).", details)
        else:
            self.ajouter("P", INFO, "État de l'intégration :", details)
        return actif

    def lancer(self):
        self.scene_principale()
        self.export()
        self.fin()
        self.version()
        self.controles()
        self.debug()
        self.sauvegarde()
        self.pause_sortie()
        playtrail_actif = self.playtrail()
        self.retours(playtrail_actif)
        self.accord()
        self.logs()
        self.options()
        self.ci()
        if self.distance:
            self.distance_manuel()
            self.signature()
        if self.studio:
            self.intro_studio()
            self.menus()
            self.kit()
        ordre = list(CRITERES)
        self.resultats.sort(key=lambda r: ordre.index(r["critere"]))
        return self.resultats


def comparer_versions(a, b):
    """-1, 0 ou 1 en comparant les nombres de deux versions (« 0.8.1 » < « 0.9.0 »)."""
    def nombres(v):
        return [int(x) for x in re.findall(r"\d+", v.split("-")[0].split("+")[0])] or [0]
    x, y = nombres(a), nombres(b)
    n = max(len(x), len(y))
    x, y = x + [0] * (n - len(x)), y + [0] * (n - len(y))
    return (x > y) - (x < y)


def lire_texte(chemin):
    try:
        with open(chemin, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def lire_octets(chemin):
    try:
        with open(chemin, "rb") as f:
            return f.read()
    except OSError:
        return None


def version_kit(racine):
    """Le nom que QlgBuildInfo donnera au build, d'après git (comme QlgBuildInfo.from_git)."""
    decrit = git(racine, "describe", "--tags", "--match", "v[0-9]*.[0-9]*.[0-9]*", "--long",
                 "--abbrev=7", "--dirty")
    m = re.match(r"^v?(.+)-([0-9]+)-g[0-9a-f]+(-dirty)?$", (decrit or "").strip())
    if m:
        base, distance, modifie = m.group(1), int(m.group(2)), bool(m.group(3))
        if distance == 0 and not modifie:
            canal = next((c for c in ("alpha", "beta", "rc") if f"-{c}." in base), "release")
            return f"tag v{base}, canal {canal}"
        return f"{base}+{distance}, canal dev (pas exactement sur le tag v{base})"
    if (git(racine, "rev-parse", "--is-shallow-repository") or "").strip() == "true":
        return ("nom du build inconnu ici, car le clone est partiel et ne voit pas les tags "
                "(git fetch --tags --unshallow)")
    nombre = (git(racine, "rev-list", "--count", "HEAD") or "?").strip()
    return (f"aucun tag v*.*.* : le build s'appellera 0.0.0+{nombre}, canal dev (aussi dans Playtrail). "
            "Pour un playtest, une release (release-please) donne un nom lisible")


def git(racine, *args):
    try:
        r = subprocess.run(["git", "-C", racine, *args], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def resume(resultats):
    compte = {s: 0 for s in LIBELLES}
    for r in resultats:
        compte[r["statut"]] += 1
    if compte[ECHEC]:
        verdict = "PAS PRÊT"
    elif compte[ATTENTION]:
        verdict = "PRÊT AVEC RÉSERVES AU MIEUX"
    else:
        verdict = "PRÊT SI LES VÉRIFICATIONS À LA MAIN PASSENT"
    return compte, verdict


def afficher(audit, resultats):
    print(f"Projet : {audit.nom()} ({audit.racine})")
    print(f"Godot : {audit.version_godot() or '?'} ; testeurs {'à distance' if audit.distance else 'sur place'}")
    print()
    for r in resultats:
        print(f"[{LIBELLES[r['statut']]}] {r['critere']}. {r['titre']}")
        print(f"    {r['message']}")
        for d in r["details"]:
            print(f"      - {d}")
    compte, verdict = resume(resultats)
    print()
    print("Bilan : " + ", ".join(f"{n} {LIBELLES[s]}" for s, n in compte.items() if n))
    print(f"Verdict automatique : {verdict}. Le verdict final demande les vérifications à la main.")


def main(argv=None):
    p = argparse.ArgumentParser(description="Audit d'un projet Godot 4 avant un playtest (voir SKILL.md).")
    p.add_argument("projet", nargs="?", default=".", help="dossier qui contient project.godot (défaut : .)")
    p.add_argument("--distance", action="store_true",
                   help="les testeurs jouent à distance, sans toi (critères 11 à 13)")
    p.add_argument("--generique", action="store_true",
                   help="sans les exigences du studio (intro, menus, kit) : jeu hors Quiche Lorraine Games")
    p.add_argument("--kit", metavar="DOSSIER",
                   help="copie du dépôt godot-kit, au tag voulu, pour comparer addons/qlg_kit")
    p.add_argument("--version-kit", metavar="X.Y.Z", help="dernière version du kit (sinon : celle de --kit)")
    p.add_argument("--version-playtrail", metavar="X.Y.Z", help="dernière version du SDK Playtrail")
    p.add_argument("--json", action="store_true", help="sortie JSON")
    args = p.parse_args(argv)

    racine = args.projet
    if os.path.basename(racine) == "project.godot":
        racine = os.path.dirname(racine) or "."
    if not os.path.isfile(os.path.join(racine, "project.godot")):
        print(f"Pas de project.godot dans {os.path.abspath(racine)}. Donne la racine du projet Godot.",
              file=sys.stderr)
        return 2

    audit = Audit(racine, distance=args.distance, studio=not args.generique, kit_reference=args.kit,
                  derniere_kit=args.version_kit, derniere_playtrail=args.version_playtrail)
    resultats = audit.lancer()
    if args.json:
        compte, verdict = resume(resultats)
        print(json.dumps({"projet": audit.nom(), "racine": audit.racine, "godot": audit.version_godot(),
                          "distance": audit.distance, "verifications": resultats,
                          "bilan": {LIBELLES[s]: n for s, n in compte.items()}, "verdict": verdict},
                         ensure_ascii=False, indent=2))
    else:
        afficher(audit, resultats)
    return 1 if any(r["statut"] == ECHEC for r in resultats) else 0


if __name__ == "__main__":
    sys.exit(main())
