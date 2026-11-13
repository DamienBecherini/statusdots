# Contrat « service local »

Un service local est un programme à part (dans le langage de son choix) que la page Nouvel onglet lance, arrête et ouvre. C'est lui qui sait s'il travaille. Il ne dépend pas de la supervision, et fonctionne sans elle.

## Côté supervision

```toml
[[service_local]]
id = "mon-service"
nom = "Mon service"
commande = ["mon-programme", "serve"]   # seules les commandes déclarées ici peuvent être lancées
dossier = "/chemin/du/programme"
port = 4500                             # sert aussi à arrêter un serveur lancé dans un terminal
url = "http://127.0.0.1:4500/"          # bouton « Ouvrir »
sante = "http://127.0.0.1:4500/api/sante"
```

Donner `sante` est nécessaire avec l'arrêt sur inactivité : sans elle, la supervision interrogerait `url`, et le service compterait cette visite comme une activité.

## Réponse de santé

`GET` sur l'adresse `sante`, code 200, objet JSON :

```json
{
  "etat": "pret",
  "contrat": 1,
  "service": "mon-service",
  "version": "1.2.0",
  "occupe": true,
  "activite": "lot 3/22",
  "reste_travail_s": 720,
  "inactivite": { "delai_s": 3600, "restant_s": null }
}
```

| Champ | Obligatoire | Sens |
|---|---|---|
| `etat` | oui | `pret`, ou `chargement` tant que le service ne peut pas encore servir |
| `contrat` | oui | Version du contrat : 1 |
| `service` | oui | Nom du service |
| `version` | non | Version du programme |
| `occupe` | oui | `true` tant qu'un travail avance sans l'utilisateur |
| `activite` | non | Texte court affiché par le module, par exemple `lot 3/22` |
| `reste_travail_s` | non | Secondes estimées avant la fin du travail, `null` si le service ne sait pas l'estimer |
| `inactivite.delai_s` | oui | Délai d'arrêt en secondes, 0 si le service ne s'arrête jamais seul |
| `inactivite.restant_s` | oui | Secondes avant l'arrêt, `null` si aucun décompte ne court |

Un service sans `contrat` reste accepté : toute réponse 2xx vaut « prêt », sans notion d'occupation.

## Règles d'inactivité

1. Une action de l'utilisateur relance le délai : requête d'écriture, chargement de la page, donnée demandée à la main.
2. Ne comptent pas : le contrôle de santé et les interrogations régulières d'un onglet resté ouvert. Chaque service liste les siennes.
3. Un travail qui avance bloque l'arrêt, et le délai part de la fin du travail.
4. Attendre l'utilisateur (pause, relecture) n'est pas être occupé, à condition que le travail puisse reprendre après un arrêt.
5. À l'expiration, le service s'arrête proprement et sort avec le code 0. Tout autre code s'affiche « Erreur », avec la fin du journal.
6. Un délai de 0 désactive l'arrêt automatique. La surveillance vérifie au moins toutes les 30 secondes.

Si l'utilisateur demande l'arrêt d'un service occupé, le module lui demande confirmation.

## Implémentation de référence

À copier dans le service, sans dépendance. `occupe` est une fonction du service, `delai_s` aussi (pour qu'un changement de réglage s'applique aussitôt) :

```python
import time

class Veille:
    def __init__(self, delai_s, occupe, horloge=time.monotonic):
        self.delai_s, self.occupe, self.horloge = delai_s, occupe, horloge
        self.derniere = horloge()

    def signaler(self):
        self.derniere = self.horloge()

    def expiree(self) -> bool:
        if self.occupe():
            self.signaler()              # le délai court à partir de la fin du travail
            return False
        delai = self.delai_s()
        return delai > 0 and self.horloge() - self.derniere >= delai

    def restant_s(self):
        delai = self.delai_s()
        if delai <= 0 or self.occupe():
            return None
        return max(0.0, delai - (self.horloge() - self.derniere))
```

## Vérifier un service

```
python -m statusdots.verifier_service http://127.0.0.1:4500/api/sante
```

Le programme contrôle la forme de la réponse, puis vérifie que le contrôle de santé ne relance pas le délai.
