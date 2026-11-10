"""Domaine pur, secrets par référence, plateforme réelle, et absence de données propres à une installation."""
import os
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from statusdots import jetons
from statusdots.actions import Actions
from statusdots.adaptateurs import plateformes
from statusdots.fonds import Fonds
from statusdots.modele import age_max, effectif, transitions
from statusdots.ports import CapaciteAbsente, Plateforme, Secrets
from statusdots.modules.service_local.service import ServiceLocal

from .outils import CasEssai, port_libre

RACINE = Path(__file__).resolve().parent.parent / "statusdots"
MOTIF_PERSONNEL = re.compile(r"192\.168\.\d+\.\d|\bD:[\\/ ]")


class Domaine(unittest.TestCase):
    def test_age_max(self):
        self.assertEqual(age_max({"age_max": 7}), 7)
        self.assertEqual(age_max({"intervalle": 10}), 150)
        self.assertEqual(age_max({}), 1920)

    def test_effectif_recent_inchange(self):
        e = effectif({"etat": "ok", "valeur": "v", "mesure": 100}, 50, 120)
        self.assertEqual((e["etat"], e["valeur"], e["perime"]), ("ok", "v", False))

    def test_effectif_perime(self):
        origine = {"etat": "critique", "valeur": "v", "mesure": 100}
        e = effectif(origine, 50, 151)
        self.assertEqual((e["etat"], e["valeur"], e["perime"]), ("inconnu", "v — donnée périmée", True))
        self.assertEqual(origine["etat"], "critique")

    def test_transitions(self):
        effectifs = {"a": {"etat": "ok"}, "b": {"etat": "critique"}, "c": {"etat": "ok"}}
        self.assertEqual([(c, av) for c, av, _ in transitions(effectifs, {"a": "ok", "b": "ok"})], [("b", "ok"), ("c", None)])


class References(CasEssai):
    def setUp(self):
        super().setUp()
        jetons._cache.clear()
        self.addCleanup(jetons._cache.clear)
        self.sops = mock.patch.object(jetons.subprocess, "run", return_value=mock.Mock(returncode=0, stdout=b"depuis-sops\n"))
        self.run = self.sops.start()
        self.addCleanup(self.sops.stop)

    def test_le_module_respecte_le_port(self):
        self.assertIsInstance(jetons, Secrets)

    def test_env(self):
        with mock.patch.dict(os.environ, {"S_ESSAI": " valeur "}):
            self.assertEqual(jetons.lire("env:S_ESSAI"), "valeur")
        self.assertIsNone(jetons.lire("env:S_ABSENT"))
        self.run.assert_not_called()

    def test_file(self):
        f = self.dossier / "cle.txt"
        f.write_text("du-fichier\n", encoding="utf-8")
        self.assertEqual(jetons.lire(f"file:{f}"), "du-fichier")
        self.assertIsNone(jetons.lire(f"file:{self.dossier / 'absent'}"))

    def test_sops_par_reference(self):
        self.assertEqual(jetons.lire("sops:C:/x/y.env#NOM", {"sops": "mon-sops"}), "depuis-sops")
        args = self.run.call_args.args[0]
        self.assertEqual(args, ["mon-sops", "-d", "--extract", '["NOM"]', "C:/x/y.env"])

    def test_reference_sops_incomplete(self):
        self.assertIsNone(jetons.lire("sops:sans-diese"))
        self.run.assert_not_called()

    def test_nom_simple_garde_l_ancien_ordre(self):
        with mock.patch.dict(os.environ, {"S_ESSAI": "env"}):
            self.assertEqual(jetons.lire("S_ESSAI", {"secrets": "f"}), "env")
        self.run.assert_not_called()
        self.assertEqual(jetons.lire("S_AILLEURS", {"secrets": "f"}), "depuis-sops")
        self.assertIsNone(jetons.lire("S_AILLEURS_2"))

    def test_unsplash_passe_par_jetons(self):
        fonds = Fonds({"unsplash": {"cle": "env:S_UNSPLASH"}}, mock.Mock())
        with mock.patch.dict(os.environ, {"S_UNSPLASH": "cle-essai"}):
            self.assertEqual(fonds._cle_unsplash(), "cle-essai")
        with self.assertRaisesRegex(ValueError, "S_UNSPLASH|introuvable"):
            fonds._cle_unsplash()


class PlateformeFactice:
    def __init__(self, ecouteurs=()):
        self.liste, self.termines, self.taches = list(ecouteurs), [], []

    def ecouteurs(self, port):
        return self.liste

    def terminer_arbre(self, pid):
        self.termines.append(pid)

    def lancer_tache(self, nom):
        self.taches.append(nom)

    def etat_tache(self, nom):
        return {"etat": "Ready", "resultat": 0}


class Utilisation(CasEssai):
    def test_arret_d_un_service_lance_ailleurs(self):
        pf = PlateformeFactice([{"pid": 1234, "adresse": "127.0.0.1", "nom": "x"}])
        s = ServiceLocal({"id": "a", "url": f"http://127.0.0.1:{port_libre()}/", "commande": ["x"], "port": 1}, self.dossier, plateforme=pf)
        self.assertEqual(s.arreter()["etat"], "arrete")
        self.assertEqual(pf.termines, [1234])

    def test_action_sans_capacite_refusee_proprement(self):
        class SansTache(PlateformeFactice):
            def lancer_tache(self, nom):
                raise CapaciteAbsente("Windows seulement")
        m = self.moteur(self.controle_simple(action={"tache": "T", "libelle": "L"}))
        with self.assertRaisesRegex(ValueError, "Windows seulement"):
            Actions(m, plateforme=SansTache()).lancer("T")
        self.assertEqual(m.actions_en_cours, {})


class PlateformeReelle(CasEssai):
    """Sur le système où tournent les tests : Windows, ou POSIX dans le conteneur et WSL."""

    def serveur(self, code):
        port = port_libre()
        p = subprocess.Popen([sys._base_executable, "-c", code.format(port=port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        def fin():
            if p.poll() is None:
                p.kill()
            p.wait(timeout=30)
        self.addCleanup(fin)
        return p, port

    SERVEUR = "import http.server as h; h.HTTPServer(('127.0.0.1', {port}), h.BaseHTTPRequestHandler).serve_forever()"

    def attendre_ecouteur(self, port, pid):
        limite = time.monotonic() + 20
        while time.monotonic() < limite:
            trouves = plateformes.actuelle().ecouteurs(port)
            if any(int(e["pid"]) == pid for e in trouves):
                return trouves
            time.sleep(0.3)
        self.fail("le serveur d'essai n'a pas été trouvé")

    def test_respecte_le_port(self):
        self.assertIsInstance(plateformes.actuelle(), Plateforme)

    def test_port_libre(self):
        self.assertEqual(plateformes.actuelle().ecouteurs(port_libre()), [])

    def test_trouve_et_arrete_avec_les_descendants(self):
        code = ("import subprocess, sys, http.server as h; "
                "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)']); " + self.SERVEUR)
        p, port = self.serveur(code)
        trouves = self.attendre_ecouteur(port, p.pid)
        self.assertEqual(trouves[0]["adresse"], "127.0.0.1")
        self.assertIn("python", trouves[0]["nom"].lower())
        plateformes.actuelle().terminer_arbre(p.pid)
        p.wait(timeout=30)
        limite = time.monotonic() + 15
        while plateformes.actuelle().ecouteurs(port) and time.monotonic() < limite:
            time.sleep(0.3)
        self.assertEqual(plateformes.actuelle().ecouteurs(port), [])


class SansDonneesPersonnelles(unittest.TestCase):
    def test_code_et_pages(self):
        trouves = []
        for f in RACINE.rglob("*"):
            if f.suffix not in {".py", ".js", ".html", ".css"} or "vendor" in f.parts:
                continue
            for n, ligne in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                if MOTIF_PERSONNEL.search(ligne):
                    trouves.append(f"{f.relative_to(RACINE)}:{n}: {ligne.strip()[:100]}")
        self.assertEqual(trouves, [])
