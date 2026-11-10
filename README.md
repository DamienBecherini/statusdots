# statusdots

Green, orange, red or grey dots for your backups, disks, git repositories, servers and websites, with a modular browser new-tab page. A local service runs the checks and publishes a web page and a JSON API. Everything else only reads what it publishes.

[Version française](README.fr.md)

> The interface and the configuration keys are in French for now. The example configuration below is commented in English.

## What it does

- **Silence is not success.** Each result has a maximum age. Past it, the dot turns grey, so a check that stopped running cannot stay green.
- **Read-only checks.** A check never changes what it looks at. Only actions that you declare in the configuration can start something.
- **Modules.** Each check or new-tab block is a folder you can add, remove or write yourself.
- **Several machines.** A service can relay the dots of another one and receive heartbeats, and it can send an e-mail when a dot turns red.
- **Windows or Linux.** Windows adds a tray icon and a desktop widget. On Linux it runs as a plain service.
- **No secret in the configuration.** Values are references to an environment variable, a file or a [sops](https://github.com/getsops/sops) entry.

Available checks:

| Type | What it looks at | Systems |
|---|---|---|
| `espace` | Free space of volumes and network shares | all |
| `fichiers`, `fraicheur` | Size of files that grow, age of the latest file | all |
| `http` | Response code, time, expected text, certificate expiry | all |
| `git` | Unpushed commits and uncommitted changes | all |
| `ssh` | Disk and file measures on a remote machine | all |
| `proxmox`, `syncthing` | Nodes, guests, disks; folders and devices | all |
| `distant`, `battement` | Dots of another service; heartbeats of a machine | all |
| `duplicati`, `veeam` | Backup jobs | Windows |
| `windows`, `smart`, `bitlocker` | Disk state, Defender, pending reboot; SMART details; encryption | Windows |

The parameters of each check are described at the top of its source file, in `statusdots/modules/`.

## Quick start

You need Python 3.11 or later.

```
git clone https://github.com/DamienBecherini/statusdots.git
cd statusdots
python -m venv .venv
.venv/bin/pip install .                       # Windows: .venv/Scripts/python -m pip install ".[windows]"
cp config.example.toml config.toml            # Windows: copy config.example.toml config.toml
.venv/bin/python -m statusdots                # Windows: .venv/Scripts/python -m statusdots
```

Open <http://127.0.0.1:8300/> for the dashboard and <http://127.0.0.1:8300/onglet> for the new tab page. Add `--sans-icone` on Windows to run without the tray icon, and `--config path/to/file.toml` to use another configuration.

The service listens on `127.0.0.1` only and checks the `Host` header. If you set `ecoute` to listen on the network, anyone on it can read the state without authentication, so keep it on a network you trust.

## Where things are stored

The log and the pointer to the data folder are in `%LOCALAPPDATA%\supervision` on Windows and in `$STATE_DIRECTORY` or `~/.local/state/supervision` on Linux. Results, history and page settings are in the same place by default. On Windows, the new tab page can move them.

## Blocked by your router

Some routers answer in place of a site when parental control or access hours block the device. List what identifies yours, and the dot says "bloqué par la box" instead of "unreachable":

```toml
[reseau]
box = ["router.example", "192.0.2.1"]   # a name found in its certificate, or its IP address
```

There is no default, because each router differs. To find a name, open a blocked HTTPS site and read the certificate. If you monitor the router by a local name, use its IP address or add that name to the list.

## Secrets

Wherever a check or a section needs a secret, give a reference:

| Reference | Source |
|---|---|
| `env:NAME` | Environment variable |
| `file:/path/to/file` | Content of a file |
| `sops:/path/to/file.env#NAME` | One entry of a sops-encrypted file |

## New tab page

The `/onglet` page has clock, weather, links, tasks, connection, status dots and background photos, arranged by drag and drop. Click the gear icon to change it. A `[[service_local]]` entry adds a block that starts, stops and opens a local application. The contract such an application can follow is in [docs/service-local.md](docs/service-local.md) (in French).

To open it in each new Firefox tab with an empty address bar, use `firefox/extension/`. It is published as source only, and Firefox requires a signature, which is free with a [Mozilla add-ons](https://addons.mozilla.org/developers/) account:

```
cd firefox
WEB_EXT_API_KEY=... WEB_EXT_API_SECRET=... npx web-ext@8 sign --channel=unlisted --source-dir extension --artifacts-dir signe
```

Then drag the signed `.xpi` into Firefox. If the extension ID is rejected as already used, change it in `manifest.json`.

## Administrator data on Windows

Windows gives disk health (SMART) and BitLocker state only to administrators. `admin/installer-collecte-admin.ps1` creates a scheduled task that writes them to `C:\ProgramData\supervision\admin.json`, which the service reads without special rights. It installs smartmontools with winget if needed. Read it first, then run it once from an administrator PowerShell:

```
powershell -ExecutionPolicy Bypass -File .\admin\installer-collecte-admin.ps1
```

`admin/installer-tache-veeam.ps1` adds the scheduled task behind a "back up now" button for Veeam Agent.

## Writing a module

A module is a folder with a `module.toml` and an `__init__.py`, and optionally a `page.js` and a `page.css` for the new tab page. List your folders in `[modules] chemins`. See [docs/modules.md](docs/modules.md) (in French).

## Tests

```
python -m unittest discover -s tests -t .
```

The tests use only the standard library.

## License

[MIT](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md).
