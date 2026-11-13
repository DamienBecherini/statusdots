# Contrat « service local »

Un service local est un programme à part (dans le langage de son choix) que la page Nouvel onglet lance, arrête et ouvre. C'est lui qui sait s'il travaille. Il ne dépend pas de la supervision, et fonctionne sans elle.

Version actuelle : **contrat 2** (`GET /api/health`, champs en anglais). Le contrat 1 (`GET /api/sante`, champs en français) est déprécié : statusdots le lit encore, le temps que chaque service passe au contrat 2 ; il sera retiré ensuite (voir la fin de ce document).

## Côté supervision

```toml
[[local_service]]
id = "mon-service"
name = "Mon service"
command = ["mon-programme", "serve"]   # seules les commandes déclarées ici peuvent être lancées
cwd = "/chemin/du/programme"
port = 4500                            # sert aussi à arrêter un serveur lancé dans un terminal
url = "http://127.0.0.1:4500/"         # bouton « Ouvrir »
health = "http://127.0.0.1:4500/api/health"   # par défaut : /api/health sur l'hôte et le port de `url`
```

L'adresse de santé ne doit pas compter comme une activité pour l'arrêt sur inactivité : c'est pourquoi elle est distincte de `url`.

## Réponse de santé

`GET` sur l'adresse `health`, code 200, objet JSON :

```json
{
  "state": "ready",
  "contract": 2,
  "service": "mon-service",
  "version": "1.2.0",
  "busy": true,
  "activity": "lot 3/22",
  "remaining_work_s": 720,
  "idle": { "timeout_s": 3600, "remaining_s": null }
}
```

| Champ | Obligatoire | Sens |
|---|---|---|
| `state` | oui | `ready`, ou `loading` tant que le service ne peut pas encore servir |
| `contract` | oui | Version du contrat : 2 |
| `service` | oui | Nom du service |
| `version` | non | Version du programme |
| `busy` | oui | `true` tant qu'un travail avance sans l'utilisateur |
| `activity` | non | Texte court affiché par le module, par exemple `lot 3/22` |
| `remaining_work_s` | non | Secondes estimées avant la fin du travail, `null` si le service ne sait pas l'estimer |
| `idle.timeout_s` | oui | Délai d'arrêt en secondes, 0 si le service ne s'arrête jamais seul |
| `idle.remaining_s` | oui | Secondes avant l'arrêt, `null` si aucun décompte ne court |

Un service sans `contract` reste accepté : toute réponse 2xx vaut « prêt », sans notion d'occupation.

## Règles d'inactivité

1. Une action de l'utilisateur relance le délai : requête d'écriture, chargement de la page, donnée demandée à la main.
2. Ne comptent pas : le contrôle de santé et les interrogations régulières d'un onglet resté ouvert. Chaque service liste les siennes.
3. Un travail qui avance bloque l'arrêt, et le délai part de la fin du travail.
4. Attendre l'utilisateur (pause, relecture) n'est pas être occupé, à condition que le travail puisse reprendre après un arrêt.
5. À l'expiration, le service s'arrête proprement et sort avec le code 0. Tout autre code s'affiche « Erreur », avec la fin du journal.
6. Un délai de 0 désactive l'arrêt automatique. La surveillance vérifie au moins toutes les 30 secondes.

Si l'utilisateur demande l'arrêt d'un service occupé, le module lui demande confirmation.

## Implémentation de référence

À copier dans le service, sans dépendance. `busy` est une fonction du service, `timeout_s` aussi (pour qu'un changement de réglage s'applique aussitôt) :

```python
import time

class IdleTimer:
    def __init__(self, timeout_s, busy, clock=time.monotonic):
        self.timeout_s, self.busy, self.clock = timeout_s, busy, clock
        self.last = clock()

    def touch(self):
        self.last = self.clock()

    def expired(self) -> bool:
        if self.busy():
            self.touch()                 # the delay runs from the end of the work
            return False
        timeout = self.timeout_s()
        return timeout > 0 and self.clock() - self.last >= timeout

    def remaining_s(self):
        timeout = self.timeout_s()
        if timeout <= 0 or self.busy():
            return None
        return max(0.0, timeout - (self.clock() - self.last))
```

## Vérifier un service

```
python -m statusdots.check_service http://127.0.0.1:4500/api/health
```

Le programme contrôle la forme de la réponse, puis vérifie que le contrôle de santé ne relance pas le délai.

## Contrat 1 (déprécié)

Jusqu'à la fin de la transition, statusdots accepte encore :

- la table `[[service_local]]` avec `nom`, `commande`, `dossier`, `sante` (adresse de santé par défaut : `/api/sante`) ;
- la réponse du contrat 1, reconnue à son champ `etat` (ou `contrat`) et traduite champ par champ :

| Contrat 1 | Contrat 2 |
|---|---|
| `etat` : `pret` / `chargement` | `state` : `ready` / `loading` |
| `contrat` : 1 | `contract` : 2 |
| `occupe` | `busy` |
| `activite` | `activity` |
| `reste_travail_s` | `remaining_work_s` |
| `inactivite.delai_s` / `.restant_s` | `idle.timeout_s` / `.remaining_s` |

Un service qui passe au contrat 2 change en même temps sa ligne `health` (`/api/health`) dans la configuration.
