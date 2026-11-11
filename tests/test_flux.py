"""Flux d'événements (SSE) : envoi seulement quand le contenu change, ping, sujets, et vrai HTTP (état poussé
après une mesure, réglages d'un onglet poussés aux autres)."""
import http.client
import json
import threading
import time
import unittest

from statusdots.flux import Flux, diffuser

from .outils import CasEssai, appeler, resultat


class Collecteur:
    def __init__(self):
        self.textes = []
        self.cond = threading.Condition()

    def __call__(self, texte):
        with self.cond:
            self.textes.append(texte)
            self.cond.notify_all()

    def attendre(self, n, delai=3):
        with self.cond:
            self.cond.wait_for(lambda: len(self.textes) >= n, delai)
            return list(self.textes)


class TestDiffusion(unittest.TestCase):
    def setUp(self):
        self.contenu = {"a": 1, "maj": 0}
        self.flux = Flux()
        self.flux.sujet("etat", lambda: dict(self.contenu), ignorer=("maj",))
        self.flux.sujet("autre", lambda: {"x": 1})
        self.arret = threading.Event()
        self.recu = Collecteur()
        threading.Thread(target=diffuser, args=(self.flux, ["etat", "autre"], self.recu, self.arret, 0.3),
                         daemon=True).start()
        self.addCleanup(self.arret.set)

    def test_etat_complet_puis_changements_seulement(self):
        t = self.recu.attendre(2)
        self.assertEqual(t[0], "retry: 5000\n\n")
        self.assertIn("id: 1\nevent: etat\ndata: {\"a\":1,\"maj\":0}", t[1])
        self.assertIn("event: autre", t[1])
        self.contenu["maj"] = 99              # champ ignoré : pas un changement
        self.flux.signaler("etat")
        self.contenu["a"] = 2
        time.sleep(0.05)
        self.flux.signaler("etat")
        t = self.recu.attendre(3)
        envois = [x for x in t[2:] if x.startswith("id:")]
        self.assertTrue(envois and "event: etat" in envois[0] and '"a":2' in envois[0])
        self.assertNotIn("event: autre", "".join(envois))

    def test_ping_apres_silence(self):
        t = self.recu.attendre(3)
        self.assertEqual(t[2], ": ping\n\n")

    def test_changement_sans_signal_parti_au_reveil(self):
        self.recu.attendre(2)
        self.contenu["a"] = 5                 # ex. pastille devenue grise en vieillissant
        t = self.recu.attendre(4, 2)
        self.assertTrue(any('"a":5' in x for x in t))


class TestLimite(unittest.TestCase):
    def test_abonnes_limites(self):
        f = Flux()
        for _ in range(20):
            self.assertTrue(f.entrer())
        self.assertFalse(f.entrer())
        f.sortir()
        self.assertTrue(f.entrer())


def lire_messages(reponse, n, delai=5):
    """Lit n messages SSE nommés (en ignorant pings et retry) ; -> [(evenement, donnees)]."""
    fin, messages, ev = time.time() + delai, [], {}
    while len(messages) < n and time.time() < fin:
        ligne = reponse.fp.readline().decode("utf-8").rstrip("\n")
        if ligne.startswith("event: "):
            ev["e"] = ligne[7:]
        elif ligne.startswith("data: "):
            ev["d"] = json.loads(ligne[6:])
        elif ligne == "" and ev:
            messages.append((ev["e"], ev["d"]))
            ev = {}
    return messages


class TestHttp(CasEssai):
    def setUp(self):
        super().setUp()
        self.controle.resultats = [resultat("ok")]
        self.m = self.moteur(self.controle_simple())
        self.m._executer(0)
        self.port = self.servir(self.m, onglet={"fond": "aucun", "dossier_images": str(self.dossier / "images")})

    def ouvrir(self, sujets):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", f"/api/flux?sujets={sujets}")
        r = c.getresponse()
        self.addCleanup(c.close)
        return r

    def test_etat_pousse_apres_une_mesure(self):
        r = self.ouvrir("etat")
        self.assertEqual((r.status, r.getheader("Content-Type")), (200, "text/event-stream; charset=utf-8"))
        ((e, d),) = lire_messages(r, 1)
        self.assertEqual((e, d["global"]), ("etat", "ok"))
        self.controle.resultats = [resultat("critique")]
        self.m._executer(0)                   # signale « etat »
        ((e, d),) = lire_messages(r, 1)
        self.assertEqual((e, d["global"]), ("etat", "critique"))

    def test_reglages_d_un_onglet_pousses_aux_autres(self):
        r = self.ouvrir("onglet")
        ((_, d),) = lire_messages(r, 1)
        d["reglages"]["css"] = ".x { color: red }"
        self.assertEqual(appeler(self.port, "POST", "/api/onglet/reglages", d["reglages"])[0], 200)
        ((e, d),) = lire_messages(r, 1)
        self.assertEqual((e, d["reglages"]["css"]), ("onglet", ".x { color: red }"))

    def test_sujet_inconnu(self):
        self.assertEqual(appeler(self.port, "GET", "/api/flux?sujets=inconnu")[0], 400)

    def test_abonne_parti_libere_sa_place(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", "/api/flux?sujets=etat")
        lire_messages(c.getresponse(), 1)
        self.assertEqual(self.m.flux.abonnes, 1)
        c.close()
        # Les écritures suivantes échouent (la première peut encore passer dans le tampon) : la boucle se termine.
        fin = time.time() + 5
        etats = ["attention", "critique"]
        while self.m.flux.abonnes and time.time() < fin:
            self.controle.resultats = [resultat(etats[0])]
            etats.reverse()
            self.m._executer(0)
            time.sleep(0.1)
        self.assertEqual(self.m.flux.abonnes, 0)


class TestServeurSansOnglet(CasEssai):
    def test_flux_de_l_etat_sur_le_service_du_serveur(self):
        m = self.moteur(self.controle_simple())
        port = self.servir(m)
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("GET", "/api/flux")
        r = c.getresponse()
        ((e, _),) = lire_messages(r, 1)
        c.close()
        self.assertEqual(e, "etat")
        self.assertEqual(appeler(port, "GET", "/api/flux?sujets=onglet")[0], 400)


if __name__ == "__main__":
    unittest.main()
