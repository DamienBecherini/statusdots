"""Moteur : états, péremption, sources indisponibles, changements, persistance, résumé envoyé au serveur."""
import json

from statusdots.modele import Indisponible, pire, selon_seuils
from statusdots.modules.relais.postes import Postes

from .outils import CasEssai, resultat


class Regles(CasEssai):
    def test_le_pire_etat_l_emporte(self):
        self.assertEqual(pire(["ok", "inconnu"]), "inconnu")
        self.assertEqual(pire(["attention", "critique", "ok"]), "critique")
        self.assertEqual(pire([]), "inconnu")

    def test_seuils(self):
        self.assertEqual(selon_seuils(1, 2, 3), "ok")
        self.assertEqual(selon_seuils(2, 2, 3), "attention")
        self.assertEqual(selon_seuils(3, 2, 3), "critique")
        self.assertEqual(selon_seuils(99, None, None), "ok")


class Execution(CasEssai):
    def test_resultat_range_dans_son_groupe(self):
        self.controle.resultats = [resultat("attention")]
        m = self.moteur(self.controle_simple())
        m._executer(0)
        e = m.etat()
        self.assertEqual(e["global"], "attention")
        self.assertEqual([g["nom"] for g in e["groupes"]], ["Groupe"])
        self.assertEqual(e["groupes"][0]["controles"][0]["cle"], "essai/un")

    def test_ordre_des_groupes_de_la_configuration(self):
        self.controle.resultats = [resultat()]
        self.autre_controle.resultats = [resultat(cle="autre/un")]
        m = self.moteur(self.controle_simple(groupe="B"), {"type": "autre", "groupe": "A", "intervalle": 10},
                        service={"groupes": ["A", "B"]})
        m._executer(0)
        m._executer(1)
        self.assertEqual([g["nom"] for g in m.etat()["groupes"]], ["A", "B"])

    def test_controle_inactif_ni_lance_ni_affiche(self):
        m = self.moteur(self.controle_simple(actif=False))
        self.assertEqual(m.controles, [])

    def test_donnee_trop_vieille_passe_en_inconnu(self):
        self.controle.resultats = [resultat("ok")]
        m = self.moteur(self.controle_simple())  # âge maximal par défaut : 3 × 10 + 120 s
        m._executer(0)
        m.resultats["essai/un"]["mesure"] -= 151
        c = m.etat()["groupes"][0]["controles"][0]
        self.assertEqual(c["etat"], "inconnu")
        self.assertTrue(c["perime"])
        self.assertIn("périmée", c["valeur"])

    def test_age_max_de_la_configuration(self):
        self.controle.resultats = [resultat("ok")]
        m = self.moteur(self.controle_simple(age_max=1000))
        m._executer(0)
        m.resultats["essai/un"]["mesure"] -= 500
        self.assertEqual(m.etat()["groupes"][0]["controles"][0]["etat"], "ok")

    def test_source_indisponible_garde_les_dernieres_valeurs(self):
        self.controle.resultats = [resultat("ok", valeur="avant")]
        m = self.moteur(self.controle_simple())
        m._executer(0)
        self.controle.erreur = Indisponible("source coupée")
        m._executer(0)
        c = m.etat()["groupes"][0]["controles"][0]
        self.assertEqual((c["etat"], c["valeur"], c["note"]), ("ok", "avant", "source coupée"))

    def test_premiere_mesure_indisponible_donne_inconnu(self):
        self.controle.erreur = Indisponible("source coupée")
        m = self.moteur(self.controle_simple())
        m._executer(0)
        self.assertEqual(m.etat()["global"], "inconnu")

    def test_controle_casse_n_arrete_pas_le_moteur(self):
        self.controle.erreur = RuntimeError("bogue")
        m = self.moteur(self.controle_simple())
        m._executer(0)
        c = m.etat()["groupes"][0]["controles"][0]
        self.assertEqual(c["etat"], "inconnu")
        self.assertIn("bogue", c["valeur"])
        self.assertNotIn(0, m.en_cours)


class Changements(CasEssai):
    def setUp(self):
        super().setUp()
        self.m = self.moteur(self.controle_simple())
        self.recus = []
        self.m.ecouteurs.append(lambda cle, ancien, e: self.recus.append((cle, ancien, e["etat"])))

    def mesurer(self, etat):
        self.controle.resultats = [resultat(etat)]
        self.m._executer(0)
        self.m._detecter_changements()

    def test_ecouteur_appele_une_fois_par_changement(self):
        self.mesurer("ok")
        self.mesurer("ok")
        self.mesurer("critique")
        self.mesurer("critique")
        self.assertEqual(self.recus, [("essai/un", None, "ok"), ("essai/un", "ok", "critique")])

    def test_historique_du_plus_recent_au_plus_ancien(self):
        self.mesurer("ok")
        self.mesurer("critique")
        h = self.m.historique("essai/un")
        self.assertEqual([(x["de"], x["a"]) for x in h], [("ok", "critique"), (None, "ok")])
        self.assertEqual(self.m.historique("autre/cle"), [])

    def test_ecouteur_casse_n_empeche_pas_les_suivants(self):
        def casse(*_):
            raise RuntimeError("bogue")
        self.m.ecouteurs.insert(0, casse)
        self.mesurer("ok")
        self.assertEqual(len(self.recus), 1)


class Persistance(CasEssai):
    def test_resultats_relus_au_demarrage(self):
        self.controle.resultats = [resultat("attention")]
        c = self.controle_simple()
        self.moteur(c)._executer(0)
        self.assertEqual(self.moteur(c).etat()["global"], "attention")

    def test_configuration_changee_ecarte_les_anciens_resultats(self):
        self.controle.resultats = [resultat("attention")]
        self.moteur(self.controle_simple())._executer(0)
        m = self.moteur({"type": "autre", "groupe": "A", "intervalle": 10})
        self.assertEqual(m.resultats, {})


class Relais(CasEssai):
    def test_resume_sans_les_controles_qui_ne_previennent_pas(self):
        self.controle.resultats = [resultat("critique", detail="x" * 2000)]
        self.autre_controle.resultats = [resultat("critique", cle="autre/un")]
        m = self.moteur(self.controle_simple(), {"type": "autre", "groupe": "A", "intervalle": 10, "alerte": False})
        m._executer(0)
        m._executer(1)
        r = m.resume_local()
        self.assertEqual((r["global"], r["nombre"]), ("critique", 1))
        self.assertEqual(r["problemes"][0]["titre"], "Un")
        self.assertEqual(len(r["problemes"][0]["detail"]), 1200)

    def test_battement_enregistre_et_controle_relance(self):
        m = self.moteur(self.controle_simple(type="autre"))
        m.prochain[0] = 9e12
        m.controles[0]["type"] = "battement"
        postes = Postes(m)
        postes.recevoir("poste", {"global": "ok"})
        self.assertEqual(postes.battements["poste"]["resume"], {"global": "ok"})
        self.assertEqual(Postes(m).battements["poste"]["resume"], {"global": "ok"})
        self.assertEqual(m.prochain[0], 0.0)
        relu = json.loads((self.dossier / "battements.json").read_text(encoding="utf-8"))
        self.assertIn("poste", relu)
