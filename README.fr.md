# statusdots

Des pastilles vertes, orange, rouges ou grises pour vos sauvegardes, disques, dépôts git, serveurs et sites web, avec une page « Nouvel onglet » modulaire. Un service local fait les contrôles et publie une page web et une API JSON. Tout le reste se contente de lire ce qu'il publie.

[English version](README.md)

## Ce que ça fait

- **Le silence n'est pas un succès.** Chaque résultat a un âge maximal. Au-delà, la pastille passe au gris : un contrôle qui ne tourne plus ne peut pas rester vert.
- **Des contrôles en lecture seule.** Un contrôle ne modifie jamais ce qu'il observe. Seules les actions déclarées dans la configuration peuvent lancer quelque chose.
- **Des modules.** Chaque contrôle ou bloc de la page est un dossier que l'on peut ajouter, retirer ou écrire soi-même.
- **Plusieurs machines.** Un service peut reprendre les pastilles d'un autre, recevoir des signes de vie et envoyer un e-mail quand une pastille passe au rouge.
- **Windows ou Linux.** Windows ajoute une icône de barre des tâches et un widget de bureau. Sous Linux, c'est un simple service.
- **Aucun secret dans la configuration.** Les valeurs sont des références vers une variable d'environnement, un fichier ou une entrée [sops](https://github.com/getsops/sops).

Contrôles disponibles :

| Type | Ce qui est observé | Systèmes |
|---|---|---|
| `espace` | Espace libre des volumes et partages réseau | tous |
| `fichiers`, `fraicheur` | Taille de fichiers qui grossissent, âge du plus récent | tous |
| `http` | Code de réponse, temps, texte attendu, expiration du certificat | tous |
| `git` | Commits non poussés et modifications non commitées | tous |
| `ssh` | Mesures de disques et de fichiers sur une machine distante | tous |
| `proxmox`, `syncthing` | Nœuds, invités, disques ; dossiers et appareils | tous |
| `distant`, `battement` | Pastilles d'un autre service ; signes de vie d'une machine | tous |
| `duplicati`, `veeam` | Travaux de sauvegarde | Windows |
| `windows`, `smart`, `bitlocker` | État des disques, Defender, redémarrage en attente ; détail SMART ; chiffrement | Windows |

Les paramètres de chaque contrôle sont décrits en tête de son fichier source, dans `statusdots/modules/`.

## Démarrage rapide

Il faut Python 3.11 ou plus récent.

```
git clone https://github.com/DamienBecherini/statusdots.git
cd statusdots
python -m venv .venv
.venv/bin/pip install .                       # Windows : .venv/Scripts/python -m pip install ".[windows]"
cp config.example.toml config.toml            # Windows : copy config.example.toml config.toml
.venv/bin/python -m statusdots                # Windows : .venv/Scripts/python -m statusdots
```

Ouvrez <http://127.0.0.1:8300/> pour le tableau de bord et <http://127.0.0.1:8300/onglet> pour la page « Nouvel onglet ». Ajoutez `--sans-icone` sous Windows pour ne pas avoir d'icône, et `--config chemin/fichier.toml` pour utiliser une autre configuration.

Le service écoute sur `127.0.0.1` seulement et vérifie l'en-tête `Host`. Si vous réglez `ecoute` pour écouter sur le réseau, n'importe qui sur ce réseau peut lire l'état sans s'identifier : réservez cela à un réseau de confiance.

## Où sont les fichiers

Le journal et l'indication du dossier de données sont dans `%LOCALAPPDATA%\supervision` sous Windows, et dans `$STATE_DIRECTORY` ou `~/.local/state/supervision` sous Linux. Les résultats, l'historique et les réglages de la page sont au même endroit par défaut. Sous Windows, la page « Nouvel onglet » permet de les déplacer.

## Bloqué par votre box

Certaines box répondent à la place d'un site quand le contrôle parental ou les horaires d'accès bloquent l'appareil. Indiquez ce qui identifie la vôtre, et la pastille dira « bloqué par la box » au lieu d'« injoignable » :

```toml
[reseau]
box = ["box.example", "192.0.2.1"]   # un nom présent dans son certificat, ou son adresse IP
```

Il n'y a pas de valeur par défaut, car chaque box est différente. Pour trouver un nom, ouvrez un site HTTPS bloqué et lisez le certificat. Si vous surveillez la box par un nom local, utilisez son adresse IP ou ajoutez ce nom à la liste.

## Secrets

Partout où un contrôle ou une section demande un secret, indiquez une référence :

| Référence | Source |
|---|---|
| `env:NOM` | Variable d'environnement |
| `file:/chemin/du/fichier` | Contenu d'un fichier |
| `sops:/chemin/du/fichier.env#NOM` | Une entrée d'un fichier chiffré par sops |

## Page « Nouvel onglet »

La page `/onglet` propose heure, météo, liens, tâches, connexion, pastilles et photos de fond, disposés par glisser-déposer. La roue crantée donne accès aux réglages. Une entrée `[[service_local]]` ajoute un bloc qui lance, arrête et ouvre une application locale. Le contrat que cette application peut suivre est décrit dans [docs/service-local.md](docs/service-local.md).

Pour l'ouvrir à chaque nouvel onglet de Firefox avec une barre d'adresse vide, utilisez `firefox/extension/`. Elle est publiée en source seule, et Firefox exige une signature, gratuite avec un compte [Mozilla add-ons](https://addons.mozilla.org/developers/) :

```
cd firefox
WEB_EXT_API_KEY=... WEB_EXT_API_SECRET=... npx web-ext@8 sign --channel=unlisted --source-dir extension --artifacts-dir signe
```

Glissez ensuite le `.xpi` signé dans Firefox. Si l'identifiant de l'extension est refusé car déjà utilisé, changez-le dans `manifest.json`.

## Données administrateur sous Windows

Windows ne donne la santé des disques (SMART) et l'état BitLocker qu'aux administrateurs. `admin/installer-collecte-admin.ps1` crée une tâche planifiée qui les écrit dans `C:\ProgramData\supervision\admin.json`, que le service lit sans droits particuliers. Il installe smartmontools par winget si besoin. Lisez-le d'abord, puis lancez-le une fois dans un PowerShell administrateur :

```
powershell -ExecutionPolicy Bypass -File .\admin\installer-collecte-admin.ps1
```

`admin/installer-tache-veeam.ps1` ajoute la tâche planifiée utilisée par un bouton « sauvegarder maintenant » pour Veeam Agent.

## Écrire un module

Un module est un dossier avec un `module.toml` et un `__init__.py`, et si besoin un `page.js` et un `page.css` pour la page « Nouvel onglet ». Listez vos dossiers dans `[modules] chemins`. Voir [docs/modules.md](docs/modules.md).

## Tests

```
python -m unittest discover -s tests -t .
```

Les tests n'utilisent que la bibliothèque standard.

## Licence

[MIT](LICENSE). Voir les [mentions des tiers](THIRD_PARTY_NOTICES.md).
