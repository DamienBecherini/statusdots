# Écrire un module

[English](../modules.md) · **Français** · [README](../../README.fr.md)

Un module est un dossier, placé dans `statusdots/modules/` ou dans un dossier listé par la configuration :

```toml
[modules]
paths = ["/chemin/vers/mes-modules"]
```

```
mes-modules/disque_usb/
  module.toml
  __init__.py
```

`module.toml` :

```toml
id = "disque_usb"
name = "Disque USB"
api = 1
checks = ["disque_usb"]          # types utilisables dans [[check]]
platforms = ["windows", "linux"]  # facultatif : windows, linux, macos
data_files = ["disque_usb.json"]  # facultatif : fichiers gardés dans le dossier de données, déplacés avec lui
```

`__init__.py` :

```python
from types import SimpleNamespace

from statusdots.model import Unavailable, Result


def check(p, ctx):
    if not ctx.platform.listeners(p["port"]):
        raise Unavailable("service arrêté")
    return [Result("disque_usb/principal", "Disque USB", "ok", "branché")]


def create(ctx):
    return {"checks": {"disque_usb": SimpleNamespace(check=check)}}
```

`ctx` donne : `id`, `config` (la section de la configuration au nom du module), `folder` (données), `engine`, `secrets` (`ctx.secrets.read("env:NOM", p)`), `platform` et `log`.

`create` peut aussi renvoyer :

- `routes` : liste de `statusdots.registry.Route(method, path, function, prefix=False, public=False)`. `function(request)` renvoie le corps JSON, ou `(code, body)` ; `request` a `method`, `path`, `params`, `headers` et `body(maximum=4096)`. Une route reste derrière le contrôle Host et Origin et l'identification, sauf `public=True`, à réserver à une route protégée par un jeton.
- `start` : fonction sans argument, appelée une fois le service lancé. Les threads et processus se lancent ici, pas dans `create`.
- `stop` : `function(restarting)`, appelée à l'arrêt du service.

Partie dans la page « Nouvel onglet » : un `page.js` et, si besoin, un `page.css` dans le dossier du module. Avec `page = true` dans `module.toml`, le module est actif dès que la page existe.

```js
Tab.module({
  type: "exemple", name: "Exemple", sizes: [12, 40], fallback: { size: 20, settings: {} },
  render(el, settings) { el.textContent = "Bonjour"; },
  settings(module) { return ""; },                  // HTML du panneau de réglages (facultatif)
  input(target, module) {},                         // champ modifié (facultatif)
  actions: { name(button, module) {} },             // boutons data-action (facultatif)
  load() {}, ready() {},                            // avant et après le premier affichage (facultatif)
  resize: ".liste",                                 // taille réglable aux poignées (facultatif)
});
```

Avec `resize`, le module se règle comme la supervision : verrou ouvert, poignée du milieu du bord droit pour la largeur, poignées du milieu des bords haut et bas pour la hauteur maximale de l'élément désigné (rendu par `render`), qui défile au-delà ; double-clic sur une poignée : automatique. Les valeurs vont dans les réglages du module (`width`, `height_max`).

Un type dont le module est absent garde sa place et ses réglages : il n'est simplement pas affiché.

Un contrôle qui reprend les pastilles d'un autre service déclare `RELAYS = True` : ses résultats ne sont pas renvoyés au serveur dans le résumé du poste.

Un module n'est importé que si un contrôle de la configuration utilise un de ses types, si la configuration a une section à son nom, ou s'il a une partie dans la page « Nouvel onglet » (`page = true`) et que cette page existe. S'il ne se charge pas, s'il vise une autre `api` ou un autre système, ses contrôles donnent une pastille grise avec la raison ; le service et les autres modules continuent.

Un contrôle qui lève `Unavailable` garde ses dernières valeurs, qui deviennent grises en vieillissant.

Le code (identifiants, routes, champs JSON, clés de configuration, commentaires) est en anglais ; l'interface de statusdots, donc les textes affichés par ses propres modules, reste en français pour l'instant.
