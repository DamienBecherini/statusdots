"""Interfaces (ports) entre le cœur et ce qui varie selon l'installation.

Un port n'est créé qu'à partir de deux usages réels. Les autres arriveront avec les étapes du découpage.
"""
from typing import Protocol, runtime_checkable


class CapabilityMissing(ValueError):
    """Le système ne sait pas faire cette opération (ex. tâche planifiée hors Windows). Message affiché tel quel."""


@runtime_checkable
class Check(Protocol):
    """Mesure d'un module. Lève `Indisponible` si la source n'est pas consultable maintenant : le moteur garde alors
    les dernières valeurs, qui vieilliront. `ctx` : registre.Contexte."""

    def check(self, params: dict, ctx) -> list: ...


@runtime_checkable
class Secrets(Protocol):
    """Lecture d'un secret par son nom ou sa référence (env:, file:, sops:). Le module jetons.py est l'adaptateur."""

    def read(self, name: str, p: dict | None = None) -> str | None: ...


@runtime_checkable
class Platform(Protocol):
    """Ce qui dépend du système. Une opération impossible ici lève CapaciteAbsente."""

    def listeners(self, port: int) -> list[dict]:
        """Processus qui écoutent sur le port : [{"pid", "adresse", "nom"}]."""

    def finish_tree(self, pid: int) -> None:
        """Arrête un processus et ses descendants."""

    def choose_folder(self, initial: str = "") -> str | None:
        """Sélecteur de dossier ; None si annulé."""

    def open_folder(self, path) -> None: ...

    def trash(self, paths: list[str]) -> None:
        """Met des fichiers à la corbeille ; OSError ou CapaciteAbsente s'ils n'y sont pas allés."""

    def launch_task(self, name: str) -> None: ...

    def state_task(self, name: str) -> dict:
        """{"etat" ("Running" pendant l'exécution), "resultat" (code de la dernière exécution)}."""


@runtime_checkable
class ServiceManaged(Protocol):
    """Programme lancé, arrêté et suivi depuis la page. `etat`, `demarrer` et `arreter` renvoient le même dictionnaire :
    {"id", "nom", "etat" (arrete | demarrage | pret | erreur), "url", "message", "journal", "occupe", "activite",
    "reste_travail_s", "inactivite"}."""

    id: str

    def state(self) -> dict: ...

    def start(self) -> dict: ...

    def stop(self) -> dict: ...
