<div align="center">

# statusdots

**Des pastilles vertes, orange, rouges ou grises pour tout ce qu'il faut surveiller, et une page « Nouvel onglet » modulaire.**

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org)
[![No dependencies](https://img.shields.io/badge/dependencies-standard%20library%20only-2EA043)](pyproject.toml)
[![Windows | Linux](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-0A7EA4)](#démarrage-rapide)
[![JSON API](https://img.shields.io/badge/API-JSON%20%2B%20SSE-BC52EE)](docs)
[![Firefox new tab](https://img.shields.io/badge/Firefox-new%20tab-FF7139?logo=firefoxbrowser&logoColor=white)](firefox)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Français** · [English](README.md)

</div>

---

Des pastilles vertes, orange, rouges ou grises pour vos sauvegardes, disques, dépôts git, serveurs et sites web, avec une page « Nouvel onglet » modulaire. Un service local fait les contrôles et publie une page web et une API JSON. Tout le reste se contente de lire ce qu'il publie.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/dashboard-dark.png">
  <img src="docs/images/dashboard-light.png" alt="Tableau de bord : les points à regarder en tête, puis un cadre par machine ou par sujet">
</picture>

## Ce que ça fait

- **Le silence n'est pas un succès.** Chaque résultat a un âge maximal. Au-delà, la pastille passe au gris : un contrôle qui ne tourne plus ne peut pas rester vert.
- **Des contrôles en lecture seule.** Un contrôle ne modifie jamais ce qu'il observe. Seules les actions déclarées dans la configuration peuvent lancer quelque chose.
- **Des modules.** Chaque contrôle ou bloc de la page est un dossier que l'on peut ajouter, retirer ou écrire soi-même.
- **Plusieurs machines.** Un service peut reprendre les pastilles d'un autre, recevoir des signes de vie et envoyer un e-mail quand une pastille passe au rouge.
- **Windows ou Linux.** Windows ajoute une icône dans la barre des tâches (tableau de bord, redémarrage, notifications). Sous Linux, c'est un simple service.
- **Des problèmes connus mis en sourdine.** Une pastille en sourdine garde sa couleur, mais ne compte plus et n'alerte plus (voir plus bas).
- **Aucun secret dans la configuration.** Les valeurs sont des références vers une variable d'environnement, un fichier ou une entrée [sops](https://github.com/getsops/sops).

Contrôles disponibles :

| Type | Ce qui est observé | Systèmes |
|---|---|---|
| `space` | Espace libre des volumes et partages réseau | tous |
| `files`, `freshness` | Taille de fichiers qui grossissent, âge du plus récent | tous |
| `http` | Code de réponse, temps, texte attendu, expiration du certificat | tous |
| `git` | Commits non poussés et modifications non commitées | tous |
| `ssh` | Mesures de disques et de fichiers sur une machine distante | tous |
| `selfcheck` | État qu'une machine distante dresse d'elle-même, lu par SSH : une pastille par point | tous |
| `proxmox`, `syncthing` | Nœuds, invités, disques ; dossiers et appareils | tous |
| `remote`, `heartbeat` | Pastilles d'un autre service ; signes de vie d'une machine | tous |
| `duplicati` | Travaux de sauvegarde (dernière exécution, résultat, service en marche) | tous |
| `veeam` | Travaux de sauvegarde | Windows |
| `windows`, `smart`, `bitlocker` | État des disques, Defender, redémarrage en attente ; détail SMART ; chiffrement | Windows |

Les paramètres de chaque contrôle sont décrits en tête de son fichier source, dans `statusdots/modules/`.

## Captures d'écran

**Page « Nouvel onglet »** : liens, météo, tâches, applications locales à lancer et pastilles, sur une photo
Unsplash avec son crédit.

[![Page Nouvel onglet](docs/images/new-tab.png)](docs/images/new-tab.png)

<details>
<summary>Disposer la page : modules déverrouillés, réglages d'un module ouverts</summary>

[![Page Nouvel onglet, modules déverrouillés, réglages d'un module ouverts](docs/images/new-tab-settings.png)](docs/images/new-tab-settings.png)

</details>

> Le bloc « IA locale » (lancer une IA locale, température de la carte graphique, choix du moteur) n'est pas
> encore dans ce dépôt : il dépend encore d'une machine précise et doit d'abord devenir configurable. Il
> arrivera plus tard.

| Schéma des machines | Sauvegardes et règle 3-2-1 | Sur téléphone |
|---|---|---|
| [![Vue Schéma](docs/images/schema-dark.png)](docs/images/schema-dark.png) | [![Vue Sauvegardes](docs/images/backups-light.png)](docs/images/backups-light.png) | <img src="docs/images/phone-dark.png" alt="Tableau de bord sur téléphone" width="220"> |

Elles viennent d'une démonstration aux données inventées, à lancer sans aucune machine à surveiller :
`python docs/demo/launch.py`, puis <http://127.0.0.1:8399/>. Elle travaille dans un dossier temporaire et ne touche
ni à un statusdots en marche ni à ses données. Avec `UNSPLASH_ACCESS_KEY` défini, la page « Nouvel onglet » montre
une photo Unsplash ; sans, un fond uni. `python docs/demo/screenshots.py` refait les captures avec un Chrome ou un Edge
sans fenêtre.

## Démarrage rapide

> [!WARNING]
> **Avant de laisser un agent IA travailler sur votre ordinateur**
>
> - **Il agit avec les droits de votre compte** : il peut lire, modifier et supprimer vos fichiers. La « lecture
>   seule » d'AGENTS.md est une consigne donnée à l'agent, pas une barrière technique. Un agent peut se tromper, ou
>   être trompé par un texte qu'il lit.
> - **Ce qu'il lit quitte votre machine** : sauf si le modèle tourne en local, les noms de fichiers, les chemins, le
>   résultat des commandes et le contenu des fichiers qu'il ouvre sont envoyés au fournisseur du modèle, selon les
>   conditions de ce fournisseur. Les noms de dossiers et de fichiers suffisent parfois à révéler des données
>   personnelles (santé, famille, clients).
> - **Avant de commencer** : vérifiez que vous avez une sauvegarde, gardez les demandes d'autorisation de l'agent
>   activées, lisez chaque commande avant de l'accepter, et ne lancez pas l'agent en administrateur ou en root.
>   Indiquez-lui les dossiers interdits, et bloquez-les dans ses réglages s'il le permet.
> - **Ordinateur professionnel, ou données d'autres personnes** (clients, patients, salariés) : vérifiez d'abord que
>   vous en avez le droit (employeur, secret professionnel, RGPD).
> - **Vous pouvez vous passer d'agent** : l'installation à la main, plus bas, n'utilise pas d'IA, et statusdots
>   lui-même n'en contient pas.
>
> Le choix de l'agent, ses autorisations et ce que vous acceptez relèvent de votre responsabilité. statusdots est
> fourni « en l'état », sans garantie ni responsabilité, selon les termes de la [licence MIT](LICENSE).

**Avec un agent IA de programmation.** Ouvrez Claude Code, Codex, Cursor ou un autre agent sur la machine à
surveiller, et collez :

```
Installe et configure statusdots depuis https://github.com/DamienBecherini/statusdots sur cette machine.
Suis son AGENTS.md. Demande-moi avant tout ce qui demande un mot de passe ou des droits administrateur.
N'ouvre pas mes fichiers personnels, et demande-moi quels dossiers sont interdits avant d'examiner la machine.
```

Il commence par la même mise en garde et attend votre accord. Il propose ensuite d'examiner la machine (disques,
dépôts, outils de sauvegarde et de synchronisation, services locaux ; en lecture seule) et de vous poser quelques
questions (serveur à la maison, sites web, autres machines), ou de suivre simplement votre propre liste. Il propose
les contrôles, écrit la configuration avec vous, puis vérifie chaque pastille. Si rien ne sauvegarde vos données,
il explique les risques et la règle 3-2-1, et suggère une façon simple de commencer. [AGENTS.md](AGENTS.md) est la
procédure qu'il suit (en anglais).

**Ou à la main.** Il faut Python 3.11 ou plus récent.

```
git clone https://github.com/DamienBecherini/statusdots.git
cd statusdots
python3 -m venv .venv                         # Windows: python -m venv .venv
.venv/bin/pip install .                       # Windows : .venv/Scripts/python -m pip install ".[windows]"
cp config.example.toml config.toml            # Windows : copy config.example.toml config.toml
.venv/bin/python -m statusdots                # Windows : .venv/Scripts/python -m statusdots
```

Ouvrez <http://127.0.0.1:8300/> pour le tableau de bord et <http://127.0.0.1:8300/tab> pour la page « Nouvel onglet ». Ajoutez `--no-icon` sous Windows pour ne pas avoir d'icône, et `--config chemin/fichier.toml` pour utiliser une autre configuration.

Le service écoute sur `127.0.0.1` seulement et vérifie l'en-tête `Host`. Les requêtes que les programmes de la machine elle-même envoient à `127.0.0.1` ou `localhost` sont toujours acceptées, mais pas celles que relaie un mandataire installé dessus (voir plus bas).

## Se connecter depuis le réseau

Si vous réglez `listen` pour écouter sur le réseau, les navigateurs doivent s'identifier. Choisissez comment dans la section `[auth]` :

| `mode` | Quand l'utiliser | Ce qu'il faut |
|---|---|---|
| `builtin` (par défaut) | Accès par adresse IP ou nom local, sans autre logiciel | Une empreinte de mot de passe (ci-dessous). Le service affiche sa propre page de connexion et garde un cookie de session signé. |
| `proxy` | Vous avez déjà un mandataire avec connexion unique (Caddy, nginx ou Traefik avec Authelia, Authentik…) | Les adresses du mandataire dans `proxies`. Le nom d'utilisateur est lu dans `Remote-User`, et seulement si la requête vient de l'une de ces adresses. |
| `none` | Un réseau de confiance totale | Rien. Un avertissement est journalisé si le service écoute sur le réseau. |

```toml
[auth]
mode = "builtin"
password = "file:/etc/statusdots/empreinte-mdp"   # référence vers l'EMPREINTE, jamais le mot de passe
# user = "admin"
# duration_session = 168          # heures
# secure_cookie = true            # si le service n'est joint qu'en HTTPS
```

Créez l'empreinte avec `python -m statusdots --hash-password` (mot de passe saisi deux fois, sans s'afficher), puis rangez-la dans le fichier ou le secret désigné par la référence. Après cinq échecs en dix minutes, une adresse est bloquée quinze minutes. Changer le mot de passe ferme toutes les sessions ouvertes.

```toml
[auth]
mode = "proxy"
proxies = ["192.0.2.10"]      # adresses ou réseaux (CIDR) de vos mandataires
# header = "Remote-User"
```

En mode `proxy`, ne rendez le service joignable que par le mandataire (pare-feu, ou `listen` sur une adresse que lui seul atteint) : tout le reste est refusé. Ajoutez le nom public dans `hosts` (par exemple `hosts = ["etat.exemple.org"]`).

Sur un téléphone, le tableau de bord peut s'ajouter à l'écran d'accueil comme une application (Chrome : ⋮ › Ajouter à l'écran d'accueil › Installer). Son manifeste et ses deux icônes sont les seuls fichiers servis sans identification, dans tous les modes, parce qu'un navigateur les demande sans la session ; avec un mandataire, laissez aussi passer ces trois chemins sans connexion : `/static/manifest.webmanifest`, `/static/icon-192.png`, `/static/icon-512.png`.

**Mandataire sur la même machine.** Les requêtes qu'il relaie viennent elles aussi de `127.0.0.1`. statusdots ne les prend pas pour des requêtes locales quand elles portent le nom public dans `Host`, ou un en-tête qu'ajoutent les mandataires (`X-Forwarded-For`, `Forwarded`, `Via`…). Caddy, Traefik et Apache font l'un ou l'autre par défaut ; avec nginx, ajoutez `proxy_set_header Host $host;` et `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`. En mode `proxy` avec le mandataire sur la même machine, mettez `127.0.0.1` dans `proxies` : les requêtes de cette adresse demandent alors toujours `Remote-User`, et les programmes locaux utilisent le jeton.

Les programmes qui envoient le jeton partagé (`Authorization: Bearer`, le `token` de `[service]`) sont acceptés dans tous les modes : c'est ainsi qu'un PC rend compte à un serveur.

Le nom et le certificat relèvent de votre installation, pas de statusdots :

- **Adresse IP** : rien à installer, mais HTTP en clair (ou certificat auto-signé) et pas de connexion unique.
- **Noms locaux et autorité de certification locale** (DNS local, Caddy `tls internal`) : connexion unique et clés d'accès fonctionnent ; le certificat racine s'installe une fois sur chaque appareil.
- **Nom de domaine public et Let's Encrypt** (validation DNS-01, les adresses peuvent rester privées) : rien à installer sur les appareils. Option gratuite : un sous-domaine de [deSEC](https://desec.io/), pris en charge par Caddy.

## Où sont les fichiers

Le journal et l'indication du dossier de données sont dans `%LOCALAPPDATA%\supervision` sous Windows, et dans `$STATE_DIRECTORY` ou `~/.local/state/supervision` sous Linux. Les résultats, l'historique et les réglages de la page sont au même endroit par défaut ; `data` dans `[service]` donne un autre dossier, et sous Windows la page « Nouvel onglet » permet de les déplacer.

## Mettre une pastille en sourdine

Pour un problème connu et laissé tel quel volontairement (le site d'un client en attente de son propriétaire, une machine éteinte pour un temps), on peut mettre une pastille en sourdine. Elle garde sa vraie couleur, avec un haut-parleur barré après son nom, mais elle ne compte plus dans l'état de son groupe ni dans l'état global, et elle n'envoie plus d'alerte : ni e-mail, ni notification Windows, ni état envoyé au serveur. Les pastilles en sourdine sont listées à part, sous les points à regarder.

- **Mettre en sourdine** : ouvrir le détail de la pastille et cliquer sur « Mettre en sourdine ». Il n'y a pas de raccourci sur la ligne : un clic de travers ne peut pas faire taire une pastille. Une raison et un dernier jour se règlent ensuite dans le même détail.
- **Retirer la sourdine** : cliquer sur le haut-parleur barré de la ligne, ou sur « Réactiver les alertes » dans le détail.
- **Fin automatique** : par défaut, la sourdine se lève quand la pastille repasse au vert, pour que la panne suivante alerte normalement. Une sourdine avec un dernier jour prend fin le lendemain.
- **Plusieurs pastilles** : un motif avec `*` en met plusieurs en sourdine d'un coup, par clé ou par `groupe/nom` (`Sites web/*`). Il ne se lève pas quand l'une d'elles repasse au vert.
- **Pastilles relayées** : mettre en sourdine une pastille relayée depuis le serveur la met en sourdine sur le serveur, d'où partent ses e-mails.

Les sourdines sont gardées dans `mutes.json`, dans le dossier de données ; chaque changement est noté dans l'historique de la pastille.

## Ligne de commande

Un service en marche se pilote en ligne de commande. C'est le plus simple pour un script ou un agent IA :

```
python -m statusdots state                    # pastilles qui ne sont pas vertes, et celles en sourdine (--all : toutes)
python -m statusdots mute cool-planet --reason "en attente du propriétaire" [--until 2026-12-31] [--keep]
python -m statusdots mute "Sites web/*" --until 2026-12-15
python -m statusdots unmute cool-planet
python -m statusdots mutes                    # pastilles en sourdine
```

Une pastille se désigne par sa clé, son nom, ou une partie de son nom qui n'en désigne qu'une. Si plusieurs pastilles correspondent, elles sont listées et rien n'est changé. `--json` donne la réponse brute. La commande s'adresse à `http://127.0.0.1:8300` (`--url`, `STATUSDOTS_URL`, ou le port de `--config`). Depuis la même machine, aucun jeton n'est nécessaire. Depuis ailleurs, mettre le jeton du service dans `STATUSDOTS_TOKEN`. Les mêmes opérations existent dans l'API : `GET /api/mutes`, `POST /api/mutes`, `POST /api/mutes/remove`.

## Bloqué par votre box

Certaines box répondent à la place d'un site quand le contrôle parental ou les horaires d'accès bloquent l'appareil. Indiquez ce qui identifie la vôtre, et la pastille dira « bloqué par la box » au lieu d'« injoignable » :

```toml
[network]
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

La page `/tab` propose heure, météo, liens, tâches, connexion, pastilles et photos de fond, disposés par glisser-déposer. La roue crantée donne accès aux réglages. Une entrée `[[local_service]]` ajoute un bloc qui lance, arrête et ouvre une application locale. Le contrat que cette application peut suivre est décrit dans [docs/fr/local-service.md](docs/fr/local-service.md) (contrat de santé 2, `GET /api/health`).

Pour l'ouvrir à chaque nouvel onglet de Firefox avec une barre d'adresse vide, utilisez `firefox/extension/`. Elle est publiée en source seule, et Firefox exige une signature, gratuite avec un compte [Mozilla add-ons](https://addons.mozilla.org/developers/) :

```
cd firefox
WEB_EXT_API_KEY=... WEB_EXT_API_SECRET=... npx web-ext@8 sign --channel=unlisted --source-dir extension --artifacts-dir signe
```

Glissez ensuite le `.xpi` signé dans Firefox. Si l'identifiant de l'extension est refusé car déjà utilisé, changez-le dans `manifest.json`.

## Données administrateur sous Windows

Windows ne donne la santé des disques (SMART) et l'état BitLocker qu'aux administrateurs. `admin/install-collect-admin.ps1` crée une tâche planifiée qui les écrit dans `C:\ProgramData\supervision\admin.json`, que le service lit sans droits particuliers. Il installe smartmontools par winget si besoin. Lisez-le d'abord, puis lancez-le une fois dans un PowerShell administrateur :

```
powershell -ExecutionPolicy Bypass -File .\admin\install-collect-admin.ps1
```

`admin/install-task-veeam.ps1` ajoute la tâche planifiée utilisée par un bouton « sauvegarder maintenant » pour Veeam Agent.

## Écrire un module

Un module est un dossier avec un `module.toml` et un `__init__.py`, et si besoin un `page.js` et un `page.css` pour la page « Nouvel onglet ». Listez vos dossiers dans `[modules] paths`. Voir [docs/fr/modules.md](docs/fr/modules.md).

## Tests

```
python -m unittest discover -s tests -t .
```

Les tests n'utilisent que la bibliothèque standard.

## Licence

[MIT](LICENSE). Voir les [mentions des tiers](THIRD_PARTY_NOTICES.md).
