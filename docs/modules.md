# Écrire un module

Un module est un dossier, placé dans `statusdots/modules/` ou dans un dossier listé par la configuration :

```toml
[modules]
chemins = ["/chemin/vers/mes-modules"]
```

```
mes-modules/disque_usb/
  module.toml
  __init__.py
```

`module.toml` :

```toml
id = "disque_usb"
nom = "Disque USB"
api = 1
controles = ["disque_usb"]          # types utilisables dans [[controle]]
plateformes = ["windows", "linux"]  # facultatif : windows, linux, macos
```

`__init__.py` :

```python
from types import SimpleNamespace

from statusdots.modele import Indisponible, Resultat


def controler(p, ctx):
    if not ctx.plateforme.ecouteurs(p["port"]):
        raise Indisponible("service arrêté")
    return [Resultat("disque_usb/principal", "Disque USB", "ok", "branché")]


def creer(ctx):
    return {"controles": {"disque_usb": SimpleNamespace(controler=controler)}}
```

`ctx` donne : `id`, `config` (la section de la configuration au nom du module), `dossier` (données), `moteur`, `secrets` (`ctx.secrets.lire("env:NOM", p)`), `plateforme` et `journal`.

`creer` peut aussi renvoyer :

- `routes` : liste de `statusdots.registre.Route(methode, chemin, fonction, prefixe=False, public=False)`. `fonction(requete)` renvoie le corps JSON, ou `(code, corps)` ; `requete` a `methode`, `chemin`, `parametres`, `entetes` et `corps(maximum=4096)`. Une route reste derrière le contrôle Host et Origin, sauf `public=True`, à réserver à une route protégée par un jeton.
- `demarrer` : fonction sans argument, appelée une fois le service lancé. Les threads et processus se lancent ici, pas dans `creer`.
- `arreter` : `fonction(redemarrage)`, appelée à l'arrêt du service.

Partie dans la page « Nouvel onglet » : un `page.js` et, si besoin, un `page.css` dans le dossier du module. Avec `page = true` dans `module.toml`, le module est actif dès que la page existe.

```js
Onglet.module({
  type: "exemple", nom: "Exemple", tailles: [12, 40], defaut: { taille: 20, reglages: {} },
  rendre(el, reglages) { el.textContent = "Bonjour"; },
  reglages(module) { return ""; },                  // HTML du panneau de réglages (facultatif)
  saisie(cible, module) {},                         // champ modifié (facultatif)
  actions: { nom(bouton, module) {} },              // boutons data-action (facultatif)
  charger() {}, pret() {},                          // avant et après le premier affichage (facultatif)
});
```

Un type dont le module est absent garde sa place et ses réglages : il n'est simplement pas affiché.

Un contrôle qui reprend les pastilles d'un autre service déclare `RELAIE = True` : ses résultats ne sont pas renvoyés au serveur dans le résumé du poste.

Un module n'est importé que si un contrôle de la configuration utilise un de ses types, ou si la configuration a une section à son nom. S'il ne se charge pas, s'il vise une autre `api` ou un autre système, ses contrôles donnent une pastille grise avec la raison ; le service et les autres modules continuent.

Un contrôle qui lève `Indisponible` garde ses dernières valeurs, qui deviennent grises en vieillissant.
