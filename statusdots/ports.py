"""Interfaces (ports) entre le cœur et ce qui varie selon l'installation.

Un port n'est créé qu'à partir de deux usages réels. Les autres arriveront avec les étapes du découpage.
"""
from typing import Protocol, runtime_checkable


class CapaciteAbsente(ValueError):
    """Le système ne sait pas faire cette opération (ex. tâche planifiée hors Windows). Message affiché tel quel."""


@runtime_checkable
class Controle(Protocol):
    """Mesure d'un module. Lève `Indisponible` si la source n'est pas consultable maintenant : le moteur garde alors
    les dernières valeurs, qui vieilliront. `ctx` : registre.Contexte."""

    def controler(self, parametres: dict, ctx) -> list: ...


@runtime_checkable
class Secrets(Protocol):
    """Lecture d'un secret par son nom ou sa référence (env:, file:, sops:). Le module jetons.py est l'adaptateur."""

    def lire(self, nom: str, p: dict | None = None) -> str | None: ...


@runtime_checkable
class Plateforme(Protocol):
    """Ce qui dépend du système. Une opération impossible ici lève CapaciteAbsente."""

    def ecouteurs(self, port: int) -> list[dict]:
        """Processus qui écoutent sur le port : [{"pid", "adresse", "nom"}]."""

    def terminer_arbre(self, pid: int) -> None:
        """Arrête un processus et ses descendants."""

    def choisir_dossier(self, depart: str = "") -> str | None:
        """Sélecteur de dossier ; None si annulé."""

    def ouvrir_dossier(self, chemin) -> None: ...

    def corbeille(self, chemins: list[str]) -> None:
        """Met des fichiers à la corbeille ; OSError ou CapaciteAbsente s'ils n'y sont pas allés."""

    def lancer_tache(self, nom: str) -> None: ...

    def etat_tache(self, nom: str) -> dict:
        """{"etat" ("Running" pendant l'exécution), "resultat" (code de la dernière exécution)}."""


@runtime_checkable
class ServiceGere(Protocol):
    """Programme lancé, arrêté et suivi depuis la page. `etat`, `demarrer` et `arreter` renvoient le même dictionnaire :
    {"id", "nom", "etat" (arrete | demarrage | pret | erreur), "url", "message", "journal", "occupe", "activite",
    "reste_travail_s", "inactivite"}."""

    id: str

    def etat(self) -> dict: ...

    def demarrer(self) -> dict: ...

    def arreter(self) -> dict: ...
