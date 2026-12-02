"""Tests de skills/pret-playtest/scripts/audit.py sur des projets Godot fictifs.

Lancer depuis la racine du repo :
    python3 -m unittest discover -s plugins/game-design/tests -v
"""

import importlib.util
import io
import json
import os
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from contextlib import redirect_stderr, redirect_stdout

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(ICI, "..", "skills", "pret-playtest", "scripts", "audit.py")

_spec = importlib.util.spec_from_file_location("audit", SCRIPT)
audit = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(audit)

# Événements tels que Godot les écrit dans project.godot
TOUCHE_PHYSIQUE = ('Object(InputEventKey,"resource_local_to_scene":false,"resource_name":"","device":-1,'
                   '"window_id":0,"alt_pressed":false,"shift_pressed":false,"ctrl_pressed":false,'
                   '"meta_pressed":false,"pressed":false,"keycode":0,"physical_keycode":{code},"key_label":0,'
                   '"unicode":0,"location":0,"echo":false,"script":null)')
TOUCHE_CARACTERE = ('Object(InputEventKey,"resource_local_to_scene":false,"resource_name":"","device":-1,'
                    '"window_id":0,"alt_pressed":false,"shift_pressed":false,"ctrl_pressed":false,'
                    '"meta_pressed":false,"pressed":false,"keycode":{code},"physical_keycode":0,"key_label":0,'
                    '"unicode":0,"location":0,"echo":false,"script":null)')
BOUTON_MANETTE = ('Object(InputEventJoypadButton,"resource_local_to_scene":false,"resource_name":"",'
                  '"device":-1,"button_index":0,"pressure":0.0,"pressed":true,"script":null)')


def action(*evenements):
    return '{\n"deadzone": 0.2,\n"events": [' + ", ".join(evenements) + "\n]\n}"


class Projet:
    """Un projet Godot écrit dans un dossier temporaire."""

    def __init__(self, test):
        self.racine = tempfile.mkdtemp(prefix="audit-")
        test.addCleanup(shutil.rmtree, self.racine, True)

    def ecrire(self, rel, contenu):
        chemin = os.path.join(self.racine, rel)
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        with open(chemin, "w", encoding="utf-8") as f:
            f.write(textwrap.dedent(contenu).lstrip("\n") if isinstance(contenu, str) else contenu)
        return chemin

    def lire(self, rel):
        with open(os.path.join(self.racine, rel), encoding="utf-8") as f:
            return f.read()

    def projet(self, application="", autres=""):
        self.ecrire("project.godot", "; Engine configuration file.\n\nconfig_version=5\n\n[application]\n\n"
                    'config/name="Test"\nconfig/features=PackedStringArray("4.7", "Forward Plus")\n'
                    + application + "\n" + autres)

    def lancer(self, *options):
        a = audit.Audit(self.racine, distance="--distance" in options, studio="--generique" not in options,
                        kit_reference=next((o[6:] for o in options if o.startswith("--kit=")), None))
        return a.lancer()


def trouver(resultats, critere, statut=None):
    return [r for r in resultats if r["critere"] == critere and (statut is None or r["statut"] == statut)]


def projet_complet(test):
    """Un jeu du studio prêt pour un playtest, autant que le script peut le voir."""
    p = Projet(test)
    p.projet(
        'config/version="0.3.0"\nrun/main_scene="res://scenes/main_menu.tscn"\n',
        "[autoload]\n\n"
        'Boot="*res://scripts/boot.gd"\n'
        'QlgShutdownGuard="*res://addons/qlg_kit/runtime/shutdown_guard.gd"\n'
        'Playtrail="*res://addons/playtrail/playtrail.gd"\n\n'
        "[editor_plugins]\n\n"
        'enabled=PackedStringArray("res://addons/qlg_kit/plugin.cfg", "res://addons/playtrail/plugin.cfg")\n\n'
        "[input]\n\n"
        "move_left=" + action(TOUCHE_PHYSIQUE.format(code=65), BOUTON_MANETTE) + "\n"
        "pause=" + action(TOUCHE_PHYSIQUE.format(code=4194305)) + "\n\n"
        "[playtrail]\n\n"
        'api_url="https://playtrail.example.com"\ningestion_key="pt_ingest_0926b94d00000000"\n')
    p.ecrire("export_presets.cfg", """
        [preset.0]

        name="Windows"
        platform="Windows Desktop"
        runnable=true
        custom_features="playtest"
        export_path="build/windows/test.exe"

        [preset.0.options]

        binary_format/architecture="x86_64"
        codesign/enable=true
        """)
    p.ecrire("scripts/options.gd", """
        extends Node

        func appliquer(volume: float, plein_ecran: bool) -> void:
        \tAudioServer.set_bus_volume_db(0, linear_to_db(volume))
        \tDisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_FULLSCREEN if plein_ecran
        \t\telse DisplayServer.WINDOW_MODE_WINDOWED)
        """)
    p.ecrire(".github/workflows/ci.yml", """
        jobs:
          tests:
            steps:
              - uses: quiche-lorraine-games/godot-kit/.github/actions/check-kit@v0.9.0
              - uses: quiche-lorraine-games/godot-kit/.github/actions/test-headless@v0.9.0
        """)
    p.ecrire("addons/qlg_kit/VERSION", "0.9.0\n")
    p.ecrire("addons/qlg_kit/plugin.cfg", '[plugin]\n\nname="QLG Kit"\nversion="0.9.0"\nscript="plugin.gd"\n')
    p.ecrire("addons/qlg_kit/runtime/shutdown_guard.gd", "extends Node\n")
    p.ecrire("addons/playtrail/plugin.cfg", '[plugin]\n\nname="Playtrail"\nversion="0.12.0"\n')
    p.ecrire("addons/playtrail/playtrail.gd", "extends Node\n")
    p.ecrire("scripts/boot.gd", "extends Node\n\nfunc _init() -> void:\n\tQlgBuildInfo.apply()\n")
    p.ecrire("scenes/main_menu.tscn", '[gd_scene format=3 uid="uid://menu123"]\n\n[node name="Menu" type="Control"]\n')
    p.ecrire("scripts/main_menu.gd", """
        extends Control

        func _ready() -> void:
        \tvar intro := QlgStudioIntro.new()
        \tadd_child(intro)
        \tawait intro.finished
        \t$Version.text = QlgBuildInfo.label()

        func _on_quit_pressed() -> void:
        \tget_tree().quit()
        """)
    p.ecrire("scripts/pause_menu.gd", """
        extends Control

        func _unhandled_input(event: InputEvent) -> void:
        \tif event.is_action_pressed("pause"):
        \t\tget_tree().paused = not get_tree().paused
        """)
    p.ecrire("scripts/ui/end_screen.gd", "extends Control\n")
    return p


class LectureCfg(unittest.TestCase):
    def test_action_sur_plusieurs_lignes_et_commentaires(self):
        p = Projet(self)
        p.projet("", "[input]\n\n; un commentaire\njump=" + action(TOUCHE_PHYSIQUE.format(code=32)) + "\n"
                 "fire=" + action(TOUCHE_CARACTERE.format(code=70), BOUTON_MANETTE) + "\n")
        cfg = audit.lire_cfg(os.path.join(p.racine, "project.godot"))
        self.assertEqual(set(cfg["input"]), {"jump", "fire"})
        evs = audit.evenements(cfg["input"]["fire"])
        self.assertEqual([e["type"] for e in evs], ["InputEventKey", "InputEventJoypadButton"])
        self.assertEqual(audit.touche_dependante_disposition(evs[0]), "F")
        self.assertIsNone(audit.touche_dependante_disposition(audit.evenements(cfg["input"]["jump"])[0]))

    def test_chaines(self):
        self.assertEqual(audit.chaine('"Mon jeu"'), "Mon jeu")
        self.assertEqual(audit.chaine('"Gâteau \\"spécial\\""'), 'Gâteau "spécial"')
        self.assertEqual(audit.chaines_de('PackedStringArray("4.7", "Forward Plus")'), ["4.7", "Forward Plus"])
        self.assertEqual(audit.reglage({"application": {"config/name": '"X"'}}, "application/config/name"), '"X"')


class ProjetVide(unittest.TestCase):
    def test_echecs_bloquants(self):
        p = Projet(self)
        p.projet()
        r = p.lancer("--generique")
        self.assertTrue(trouver(r, "1", audit.ECHEC), "pas d'export")
        self.assertTrue(trouver(r, "2", audit.ECHEC), "pas de scène principale")
        self.assertTrue(trouver(r, "4", audit.ECHEC), "pas de version")
        self.assertFalse(trouver(r, "S1") or trouver(r, "K"), "--generique retire le studio")
        self.assertEqual(trouver(r, "P")[0]["statut"], audit.INFO)

    def test_code_de_sortie_et_json(self):
        p = Projet(self)
        p.projet()
        sortie = io.StringIO()
        with redirect_stdout(sortie):
            code = audit.main([p.racine, "--json"])
        self.assertEqual(code, 1)
        donnees = json.loads(sortie.getvalue())
        self.assertEqual(donnees["projet"], "Test")
        self.assertEqual(donnees["verdict"], "PAS PRÊT")
        self.assertIn("ÉCHEC", donnees["bilan"])

    def test_projet_introuvable(self):
        dossier = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, dossier, True)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(audit.main([dossier]), 2)


class JeuDuStudio(unittest.TestCase):
    def test_jeu_complet_sans_echec_ni_attention(self):
        p = projet_complet(self)
        r = p.lancer("--distance")
        problemes = [x for x in r if x["statut"] in (audit.ECHEC, audit.ATTENTION)]
        self.assertEqual(problemes, [], json.dumps(problemes, ensure_ascii=False, indent=1))
        self.assertTrue(trouver(r, "9", audit.OK), "Playtrail recueille les retours")
        self.assertTrue(trouver(r, "12", audit.OK))
        self.assertTrue(trouver(r, "11") and trouver(r, "13"), "critères à distance présents")

    def test_scene_principale_par_uid(self):
        p = projet_complet(self)
        texte = p.lire("project.godot")
        p.ecrire("project.godot", texte.replace("res://scenes/main_menu.tscn", "uid://menu123"))
        self.assertIn("scenes/main_menu.tscn", trouver(p.lancer(), "2")[0]["message"])

    def test_sans_intro_menus_ni_kit(self):
        p = Projet(self)
        p.projet('config/version="1.0"\n')
        r = p.lancer()
        for critere in ("S1", "S2", "S3", "K"):
            self.assertTrue(trouver(r, critere, audit.ATTENTION), critere)

    def test_apply_apres_playtrail(self):
        p = projet_complet(self)
        texte = p.lire("project.godot")
        boot = 'Boot="*res://scripts/boot.gd"\n'
        playtrail = 'Playtrail="*res://addons/playtrail/playtrail.gd"\n'
        p.ecrire("project.godot", texte.replace(boot, "").replace(playtrail, playtrail + boot))
        messages = " ".join(x["message"] for x in trouver(p.lancer(), "K", audit.ATTENTION))
        self.assertIn("après Playtrail", messages)

    def test_garde_et_plugin_du_kit_manquants(self):
        p = projet_complet(self)
        texte = p.lire("project.godot")
        texte = texte.replace('QlgShutdownGuard="*res://addons/qlg_kit/runtime/shutdown_guard.gd"\n', "")
        texte = texte.replace('"res://addons/qlg_kit/plugin.cfg", ', "")
        p.ecrire("project.godot", texte)
        messages = " ".join(x["message"] for x in trouver(p.lancer(), "K", audit.ATTENTION))
        self.assertIn("QlgShutdownGuard", messages)
        self.assertIn("plugin du kit", messages)

    def test_comparaison_avec_le_kit_de_reference(self):
        p = projet_complet(self)
        reference = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, reference, True)
        shutil.copytree(os.path.join(p.racine, "addons", "qlg_kit"), os.path.join(reference, "addons", "qlg_kit"))
        self.assertTrue(trouver(p.lancer("--kit=" + reference), "K", audit.OK))
        p.ecrire("addons/qlg_kit/runtime/shutdown_guard.gd", "extends Node\n# retouché\n")
        r = trouver(p.lancer("--kit=" + reference), "K", audit.ATTENTION)
        self.assertEqual(r[0]["details"], ["runtime/shutdown_guard.gd"])


class Controles(unittest.TestCase):
    def test_touches_par_caractere_et_kit(self):
        p = Projet(self)
        p.projet('config/version="1"\n',
                 "[input]\n\nup=" + action(TOUCHE_CARACTERE.format(code=87)) + "\n"
                 "map=" + action(TOUCHE_CARACTERE.format(code=77)) + "\n"
                 "left=" + action(TOUCHE_CARACTERE.format(code=65)) + "\n")
        p.ecrire("scripts/settings.gd", """
            extends QlgSettings

            func _ready() -> void:
            \tkeys.define(&"up", [KEY_W])
            \tkeys.define(&"map", [KEY_M], false)
            """)
        p.ecrire("scripts/player.gd", "func _input(e):\n\tif e.keycode == KEY_P:\n\t\tpass\n"
                 "\tif Input.is_physical_key_pressed(KEY_Q):\n\t\tpass\n")
        r = p.lancer("--generique")
        attention = trouver(r, "5", audit.ATTENTION)
        dependantes = attention[0]["details"]
        self.assertTrue(any(d.startswith("map ") for d in dependantes), dependantes)
        self.assertTrue(any(d.startswith("left ") for d in dependantes), dependantes)
        self.assertFalse(any(d.startswith("up ") for d in dependantes), "QlgKeys la définit par position")
        codees = attention[1]["details"]
        self.assertEqual(len(codees), 1)
        self.assertIn("KEY_P", codees[0])
        self.assertTrue(trouver(r, "5", audit.INFO), "pas de manette")


class Debug(unittest.TestCase):
    def test_raccourci_non_protege(self):
        p = Projet(self)
        p.projet('config/version="1"\n', "[input]\n\ndebug_skip_level=" + action(TOUCHE_PHYSIQUE.format(code=75)) + "\n")
        p.ecrire("scripts/game.gd", 'func _input(e):\n\tif e.is_action_pressed("debug_skip_level"):\n\t\tpass\n'
                 "\tif e.physical_keycode == KEY_F5:\n\t\tpass\n")
        r = trouver(p.lancer("--generique"), "6")[0]
        self.assertEqual(r["statut"], audit.ATTENTION)
        self.assertEqual(sum("scripts/game.gd" in d for d in r["details"]), 2)

    def test_raccourci_protege_et_touche_reservee(self):
        p = Projet(self)
        p.projet('config/version="1"\n')
        p.ecrire("scripts/game.gd", "func _input(e):\n\tif OS.is_debug_build() and e.keycode == KEY_F5:\n\t\tpass\n")
        p.ecrire("scripts/settings.gd", "func _ready():\n\tkeys.reserved.append(KEY_F8)\n")
        r = trouver(p.lancer("--generique"), "6")[0]
        self.assertEqual(r["statut"], audit.INFO)
        self.assertEqual(len(r["details"]), 1)

    def test_autoload_de_debug(self):
        p = Projet(self)
        p.projet('config/version="1"\n', '[autoload]\n\nDebugConsole="*res://scripts/debug_console.gd"\n')
        p.ecrire("scripts/debug_console.gd", "extends Node\n")
        self.assertTrue(trouver(p.lancer("--generique"), "6", audit.ATTENTION))

    def test_les_tests_sont_ignores(self):
        p = Projet(self)
        p.projet('config/version="1"\n')
        p.ecrire("tests/debug_test.gd", "func t(e):\n\tif e.keycode == KEY_F1:\n\t\tpass\n")
        p.ecrire("scripts/player_test.gd", "func t(e):\n\tif e.keycode == KEY_F1:\n\t\tpass\n")
        p.ecrire("outils/.gdignore", "")
        p.ecrire("outils/cheat.gd", "func t(e):\n\tif e.keycode == KEY_F1:\n\t\tpass\n")
        self.assertTrue(trouver(p.lancer("--generique"), "6", audit.OK))


class SauvegardePauseFeatures(unittest.TestCase):
    def test_sauvegarde_sans_remise_a_zero(self):
        p = Projet(self)
        p.projet('config/version="1"\n')
        p.ecrire("scripts/save.gd", 'func save():\n\tvar f := FileAccess.open("user://save.json", FileAccess.WRITE)\n')
        self.assertTrue(trouver(p.lancer("--generique"), "7", audit.ATTENTION))
        p.ecrire("scripts/boot.gd", 'func _ready():\n\tif "--reset-profile" in OS.get_cmdline_user_args():\n\t\tpass\n')
        self.assertTrue(trouver(p.lancer("--generique"), "7", audit.OK))

    def test_plein_ecran_sans_sortie(self):
        p = Projet(self)
        p.projet('config/version="1"\n', "[display]\n\nwindow/size/mode=3\n")
        messages = " ".join(x["message"] for x in trouver(p.lancer("--generique"), "8", audit.ATTENTION))
        self.assertIn("Alt+F4", messages)
        self.assertIn("Aucune pause", messages)

    def test_feature_tag_non_declare(self):
        p = projet_complet(self)
        p.ecrire("scripts/cheats.gd", 'func _ready():\n\tif OS.has_feature("dev_tools") or OS.has_feature("windows"):\n\t\tpass\n')
        r = trouver(p.lancer(), "1", audit.ATTENTION)
        self.assertIn("dev_tools", r[0]["message"])
        self.assertNotIn("windows", r[0]["message"])


class OptionsCiSignature(unittest.TestCase):
    def test_options_absentes(self):
        p = Projet(self)
        p.projet('config/version="1"\n')
        self.assertEqual(len(trouver(p.lancer("--generique"), "O", audit.ATTENTION)), 2)

    def test_options_du_kit(self):
        p = Projet(self)
        p.projet('config/version="1"\n')
        p.ecrire("scripts/settings.gd", 'extends QlgSettings\nvar graphics := QlgGraphics.new(self)\n'
                 'func _ready():\n\tbind_bus("audio", "master", &"Master")\n')
        self.assertTrue(trouver(p.lancer("--generique"), "O", audit.A_VERIFIER))

    def test_ci(self):
        p = Projet(self)
        p.projet('config/version="1"\n')
        self.assertTrue(trouver(p.lancer("--generique"), "C", audit.INFO))
        r = trouver(projet_complet(self).lancer(), "C", audit.A_VERIFIER)
        self.assertEqual(r[0]["details"], ["ci.yml : lance des tests"])

    def test_tag_du_kit_dans_la_ci_different(self):
        p = projet_complet(self)
        p.ecrire(".github/workflows/ci.yml", "- uses: quiche-lorraine-games/godot-kit/.github/actions/check-kit@v0.8.1\n")
        messages = " ".join(x["message"] for x in trouver(p.lancer(), "K", audit.ATTENTION))
        self.assertIn("v0.8.1", messages)

    def test_versions_en_retard(self):
        p = projet_complet(self)
        a = audit.Audit(p.racine, derniere_kit="0.10.0", derniere_playtrail="0.12.1")
        r = a.lancer()
        self.assertIn("0.10.0", trouver(r, "K", audit.ATTENTION)[0]["message"])
        self.assertIn("0.12.1", trouver(r, "P", audit.ATTENTION)[0]["message"])
        a = audit.Audit(p.racine, derniere_kit="0.9.0", derniere_playtrail="0.12.0")
        r = a.lancer()
        self.assertFalse(trouver(r, "K", audit.ATTENTION) or trouver(r, "P", audit.ATTENTION))

    def test_comparer_versions(self):
        self.assertEqual(audit.comparer_versions("0.8.1", "0.9.0"), -1)
        self.assertEqual(audit.comparer_versions("0.10.0", "0.9.0"), 1)
        self.assertEqual(audit.comparer_versions("1.0", "1.0.0"), 0)

    def test_signature_seulement_a_distance(self):
        p = projet_complet(self)
        p.ecrire("export_presets.cfg", """
            [preset.0]

            name="Windows"
            platform="Windows Desktop"
            export_path="build/w/jeu.exe"

            [preset.0.options]

            codesign/enable=false

            [preset.1]

            name="Mac"
            platform="macOS"
            export_path="build/m/jeu.zip"

            [preset.1.options]

            notarization/notarization=0
            """)
        messages = " ".join(x["message"] for x in trouver(p.lancer("--distance"), "13", audit.ATTENTION))
        self.assertIn("SmartScreen", messages)
        self.assertIn("Gatekeeper", messages)
        self.assertFalse(trouver(p.lancer(), "13"))


class Logs(unittest.TestCase):
    def test_logs_desactives(self):
        p = Projet(self)
        p.projet('config/version="1"\n', "[debug]\n\nfile_logging/enable_file_logging.pc=false\n")
        self.assertTrue(trouver(p.lancer("--generique", "--distance"), "12", audit.ECHEC))
        self.assertTrue(trouver(p.lancer("--generique"), "12", audit.ATTENTION))

    def test_dossier_utilisateur_personnalise(self):
        p = Projet(self)
        p.projet('config/version="1"\nconfig/use_custom_user_dir=true\nconfig/custom_user_dir_name="MonJeu"\n')
        details = trouver(p.lancer("--generique"), "12")[0]["details"]
        self.assertIn("Windows : %APPDATA%\\MonJeu\\logs\\godot.log", details)
        self.assertIn("Linux : ~/.local/share/MonJeu/logs/godot.log", details)


class Playtrail(unittest.TestCase):
    def regler(self, p, url, cle="pt_ingest_abcdef0123456789"):
        texte = p.lire("project.godot")
        texte = texte.replace('api_url="https://playtrail.example.com"', f'api_url="{url}"')
        texte = texte.replace('ingestion_key="pt_ingest_0926b94d00000000"', f'ingestion_key="{cle}"')
        p.ecrire("project.godot", texte)

    def test_localhost_a_distance(self):
        p = projet_complet(self)
        self.regler(p, "http://127.0.0.1:8000")
        self.assertTrue(trouver(p.lancer("--distance"), "P", audit.ECHEC))
        self.assertTrue(trouver(p.lancer(), "P", audit.ATTENTION))

    def test_http_distant_et_cle_vide(self):
        p = projet_complet(self)
        self.regler(p, "http://playtrail.example.com", "")
        r = p.lancer()
        self.assertEqual(len(trouver(r, "P", audit.ECHEC)), 2)
        self.assertFalse(trouver(r, "9", audit.OK), "SDK inactif : pas de retours par F8")

    def test_reglages_seulement_dans_override(self):
        p = projet_complet(self)
        self.regler(p, "", "")
        p.ecrire("override.cfg", '[playtrail]\n\napi_url="https://playtrail.example.com"\n'
                 'ingestion_key="pt_ingest_abcdef0123456789"\n')
        r = p.lancer()
        self.assertFalse(trouver(r, "P", audit.ECHEC))
        self.assertIn("override.cfg", trouver(r, "P", audit.ATTENTION)[0]["message"])

    def test_cle_tronquee_dans_le_rapport(self):
        p = projet_complet(self)
        details = trouver(p.lancer(), "P", audit.A_VERIFIER)[0]["details"]
        self.assertIn("clé : pt_ingest_0926b94d…", details)
        self.assertNotIn("00000000", " ".join(details))


@unittest.skipUnless(shutil.which("git"), "git absent")
class Git(unittest.TestCase):
    def git(self, racine, *args):
        subprocess.run(["git", "-C", racine, *args], check=True, capture_output=True,
                       env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})

    def test_version_du_kit_selon_le_tag(self):
        p = projet_complet(self)
        self.git(p.racine, "init", "-q")
        self.git(p.racine, "add", ".")
        self.git(p.racine, "commit", "-qm", "un")
        self.assertIn("0.0.0+1, canal dev", trouver(p.lancer(), "4", audit.A_VERIFIER)[0]["message"])
        self.git(p.racine, "tag", "v0.4.0-beta.2")
        self.assertIn("tag v0.4.0-beta.2, canal beta", trouver(p.lancer(), "4", audit.A_VERIFIER)[0]["message"])
        p.ecrire("scripts/nouveau.gd", "extends Node\n")
        r = p.lancer()
        self.assertTrue(trouver(r, "4", audit.ATTENTION), "fichier non suivi")
        self.git(p.racine, "add", ".")
        self.git(p.racine, "commit", "-qm", "deux")
        self.assertIn("0.4.0-beta.2+1, canal dev", trouver(p.lancer(), "4", audit.A_VERIFIER)[0]["message"])


if __name__ == "__main__":
    unittest.main()
