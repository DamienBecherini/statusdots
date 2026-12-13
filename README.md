<div align="center">

# statusdots

**Green, orange, red or grey dots for everything you need to keep an eye on, plus a modular new-tab page.**

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org)
[![No dependencies](https://img.shields.io/badge/dependencies-standard%20library%20only-2EA043)](pyproject.toml)
[![Windows | Linux](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-0A7EA4)](#quick-start)
[![JSON API](https://img.shields.io/badge/API-JSON%20%2B%20SSE-BC52EE)](docs)
[![Firefox new tab](https://img.shields.io/badge/Firefox-new%20tab-FF7139?logo=firefoxbrowser&logoColor=white)](firefox)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**English** · [Français](README.fr.md)

</div>

---

Green, orange, red or grey dots for your backups, disks, git repositories, servers and websites, with a modular browser new-tab page. A local service runs the checks and publishes a web page and a JSON API. Everything else only reads what it publishes.

> The interface is in French for now; the code, the API and the configuration keys are in English.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/dashboard-dark.png">
  <img src="docs/images/dashboard-light.png" alt="Dashboard: the dots to look at first, then one frame per machine or topic">
</picture>

## What it does

- **Silence is not success.** Each result has a maximum age. Past it, the dot turns grey, so a check that stopped running cannot stay green.
- **Read-only checks.** A check never changes what it looks at. Only actions that you declare in the configuration can start something.
- **Modules.** Each check or new-tab block is a folder you can add, remove or write yourself.
- **Several machines.** A service can relay the dots of another one and receive heartbeats, and it can send an e-mail when a dot turns red.
- **Windows or Linux.** Windows adds a tray icon (dashboard, restart, notifications). On Linux it runs as a plain service.
- **Known problems can be muted.** A muted dot keeps its color but no longer counts or alerts (see below).
- **No secret in the configuration.** Values are references to an environment variable, a file or a [sops](https://github.com/getsops/sops) entry.

Available checks:

| Type | What it looks at | Systems |
|---|---|---|
| `space` | Free space of volumes and network shares | all |
| `files`, `freshness` | Size of files that grow, age of the latest file | all |
| `http` | Response code, time, expected text, certificate expiry | all |
| `git` | Unpushed commits and uncommitted changes | all |
| `ssh` | Disk and file measures on a remote machine | all |
| `selfcheck` | Report a remote machine writes about itself, read over SSH: one dot per point | all |
| `proxmox`, `syncthing` | Nodes, guests, disks; folders and devices | all |
| `remote`, `heartbeat` | Dots of another service; heartbeats of a machine | all |
| `duplicati` | Backup jobs (last run, result, service running) | all |
| `veeam` | Backup jobs | Windows |
| `windows`, `smart`, `bitlocker` | Disk state, Defender, pending reboot; SMART details; encryption | Windows |

The parameters of each check are described at the top of its source file, in `statusdots/modules/`.

## Screenshots

**New tab page**: links, weather, tasks, local applications to start, and the dots, over an Unsplash photo with
its credit.

[![New tab page](docs/images/new-tab.png)](docs/images/new-tab.png)

<details>
<summary>Arranging the page: modules unlocked, settings of a module open</summary>

[![New tab page, modules unlocked, settings of a module open](docs/images/new-tab-settings.png)](docs/images/new-tab-settings.png)

</details>

> The « IA locale » block (start a local LLM, GPU temperature, engine choice) is not in this repository yet: it
> is still tied to one machine and needs to become configurable first. It will come later.

| Diagram of the machines | Backups and the 3-2-1 rule | On a phone |
|---|---|---|
| [![Diagram view](docs/images/schema-dark.png)](docs/images/schema-dark.png) | [![Backups view](docs/images/backups-light.png)](docs/images/backups-light.png) | <img src="docs/images/phone-dark.png" alt="Dashboard on a phone" width="220"> |

These come from a demo with made-up data, which you can run without any machine to check:
`python docs/demo/launch.py`, then open <http://127.0.0.1:8399/>. It uses a temporary folder and leaves a running
statusdots and its data alone. With `UNSPLASH_ACCESS_KEY` set, the new tab page shows an Unsplash photo; without
it, a plain background. `python docs/demo/screenshots.py` retakes the screenshots with a headless Chrome or Edge.

## Quick start

> [!WARNING]
> **Before you let an AI agent work on your computer**
>
> - **It acts with the rights of your account**: it can read, change and delete your files. "Read-only" in
>   AGENTS.md is an instruction given to the agent, not a technical barrier. An agent can make mistakes, or be misled
>   by a text it reads.
> - **What it reads leaves your machine**: unless the model runs locally, file names, paths, command output and the
>   content of the files it opens are sent to the provider of the model, under that provider's terms. Folder and file
>   names alone can reveal personal data (health, family, clients).
> - **Before you start**: make sure you have a backup, keep the agent's permission prompts on, read each command
>   before you accept it, and do not run the agent as administrator or root. Tell it which folders are off limits, and
>   block them in its settings if it allows that.
> - **Work computer, or other people's data** (clients, patients, employees): check first that you are allowed to do
>   this (employer, professional secrecy, GDPR).
> - **You can do without an agent**: the installation by hand, below, uses no AI, and statusdots itself contains none.
>
> The agent, its permissions and what you accept are your choice and your responsibility. statusdots is provided
> "as is", without warranty or liability, under the terms of the [MIT license](LICENSE).

**With an AI coding agent.** Open Claude Code, Codex, Cursor or another agent on the machine to watch, and paste:

```
Install and configure statusdots from https://github.com/DamienBecherini/statusdots on this machine.
Follow its AGENTS.md. Ask me before anything that needs a password or administrator rights.
Do not open my personal files, and ask me which folders are off limits before you look at the machine.
```

It starts with the same warning and waits for your agreement. Then it offers to audit the machine (disks,
repositories, backup and sync tools, local services; read-only) and to ask you a few questions (home server,
websites, other machines), or simply to follow your own list. It proposes the checks, writes the configuration with
you, then checks every dot. If nothing backs up your data, it explains the risks and the 3-2-1 rule, and suggests a
simple way to start. [AGENTS.md](AGENTS.md) is the procedure it follows.

**Or by hand.** You need Python 3.11 or later.

```
git clone https://github.com/DamienBecherini/statusdots.git
cd statusdots
python3 -m venv .venv                         # Windows: python -m venv .venv
.venv/bin/pip install .                       # Windows: .venv/Scripts/python -m pip install ".[windows]"
cp config.example.toml config.toml            # Windows: copy config.example.toml config.toml
.venv/bin/python -m statusdots                # Windows: .venv/Scripts/python -m statusdots
```

Open <http://127.0.0.1:8300/> for the dashboard and <http://127.0.0.1:8300/tab> for the new tab page. Add `--no-icon` on Windows to run without the tray icon, and `--config path/to/file.toml` to use another configuration.

The service listens on `127.0.0.1` only and checks the `Host` header. Requests that programs of the machine itself send to `127.0.0.1` or `localhost` are always accepted, but not those relayed by a reverse proxy running on it (see below).

## Signing in from the network

If you set `listen` to listen on the network, browsers must sign in. Choose how in the `[auth]` section:

| `mode` | When to use it | What you need |
|---|---|---|
| `builtin` (default) | Access by IP address or local name, no extra software | A password hash (below). The service shows its own sign-in page and keeps a signed session cookie. |
| `proxy` | You already run a reverse proxy with single sign-on (Caddy, nginx or Traefik with Authelia, Authentik…) | The proxy's addresses in `proxies`. The user name is read from `Remote-User`, and only when the request comes from one of those addresses. |
| `none` | A network you fully trust | Nothing. A warning is logged when the service listens on the network. |

```toml
[auth]
mode = "builtin"
password = "file:/etc/statusdots/password-hash"   # a reference to the HASH, never the password
# user = "admin"
# duration_session = 168          # hours
# secure_cookie = true            # when the service is only reached over HTTPS
```

Create the hash with `python -m statusdots --hash-password` (the password is typed twice and not shown), then store it in the file or secret the reference points to. After five failed attempts in ten minutes, an address is blocked for fifteen minutes. Changing the password ends every open session.

```toml
[auth]
mode = "proxy"
proxies = ["192.0.2.10"]      # addresses or networks (CIDR) of your proxies
# header = "Remote-User"
```

With `proxy`, make the service reachable only through the proxy (firewall, or `listen` on an address the proxy alone can reach): anything else is refused. Add the public name to `hosts` (for example `hosts = ["status.example.org"]`).

On a phone, the dashboard can be added to the home screen as an application (Chrome: ⋮ › Add to home screen › Install). Its manifest and its two icons are the only files served without identification, in every mode, because a browser fetches them without the session; with a proxy, let these three paths through without sign-in too: `/static/manifest.webmanifest`, `/static/icon-192.png`, `/static/icon-512.png`.

**Reverse proxy on the same machine.** The requests it relays come from `127.0.0.1` too. statusdots does not take them for local requests when they carry the public name in `Host`, or a header that proxies add (`X-Forwarded-For`, `Forwarded`, `Via`…). Caddy, Traefik and Apache do one or the other by default; with nginx, add `proxy_set_header Host $host;` and `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`. In `proxy` mode with the proxy on the same machine, put `127.0.0.1` in `proxies`: the requests from that address then always need `Remote-User`, and local programs use the token.

Programs that send the shared token (`Authorization: Bearer`, the `token` of `[service]`) are accepted in every mode: this is how a PC reports to a server.

Which name and certificate to use is up to your installation, not to statusdots:

- **IP address**: nothing to set up, but plain HTTP (or a self-signed certificate) and no single sign-on.
- **Local names and a local certificate authority** (local DNS, Caddy `tls internal`): single sign-on and passkeys work, and the root certificate is installed once on each device.
- **A public domain name with Let's Encrypt** (DNS-01 challenge, the addresses can stay private): nothing to install on devices. A free option is a subdomain from [deSEC](https://desec.io/), supported by Caddy.

## Where things are stored

The log and the pointer to the data folder are in `%LOCALAPPDATA%\supervision` on Windows and in `$STATE_DIRECTORY` or `~/.local/state/supervision` on Linux. Results, history and page settings are in the same place by default; `data` in `[service]` gives another folder, and on Windows the new tab page can move them.

## Muting a dot

For a known problem left as it is on purpose (a client's site waiting for its owner, a machine switched off for a while), a dot can be muted. It keeps its real color, with a crossed speaker after its name, but it no longer counts in the state of its group or in the global state, and it sends no alert: no e-mail, no Windows notification, nothing sent to the server. Muted dots are listed apart under the items to watch.

- **Mute**: open the detail of the dot and click « Mettre en sourdine ». There is no shortcut on the row, so a dot cannot be muted by a stray click. A reason and a last day can then be set in the same detail.
- **Unmute**: click the crossed speaker of the row, or « Réactiver les alertes » in the detail.
- **Automatic end**: by default, a mute ends when the dot turns green again, so the next outage alerts as usual. A mute with a last day ends the day after.
- **Several dots**: a pattern with `*` mutes several dots at once, by key or by `group/name` (`Sites web/*`). It does not end when one of them turns green.
- **Relayed dots**: muting a dot relayed from the server mutes it on the server, where its e-mails are sent.

Mutes are kept in `mutes.json` in the data folder; each change is written in the history of the dot.

## Command line

A running service can be driven from the command line. This is the easiest way for a script or an AI agent:

```
python -m statusdots state                    # dots that are not green, and muted ones (--all: every dot)
python -m statusdots mute cool-planet --reason "waiting for the owner" [--until 2026-12-31] [--keep]
python -m statusdots mute "Sites web/*" --until 2026-12-15
python -m statusdots unmute cool-planet
python -m statusdots mutes                    # muted dots
```

A dot is named by its key, its name, or a part of it that designates only one dot. When several dots match, they are listed and nothing is changed. `--json` gives the raw answer. The command talks to `http://127.0.0.1:8300` (`--url`, `STATUSDOTS_URL`, or the port of `--config`). From the same machine, no token is needed. From elsewhere, put the service token in `STATUSDOTS_TOKEN`. The same operations exist in the API: `GET /api/mutes`, `POST /api/mutes`, `POST /api/mutes/remove`.

## Blocked by your router

Some routers answer in place of a site when parental control or access hours block the device. List what identifies yours, and the dot says "bloqué par la box" instead of "unreachable":

```toml
[network]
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

The `/tab` page has clock, weather, links, tasks, connection, status dots and background photos, arranged by drag and drop. Click the gear icon to change it. A `[[local_service]]` entry adds a block that starts, stops and opens a local application. The contract such an application can follow is in [docs/local-service.md](docs/local-service.md) (health contract 2, `GET /api/health`).

To open it in each new Firefox tab with an empty address bar, use `firefox/extension/`. It is published as source only, and Firefox requires a signature, which is free with a [Mozilla add-ons](https://addons.mozilla.org/developers/) account:

```
cd firefox
WEB_EXT_API_KEY=... WEB_EXT_API_SECRET=... npx web-ext@8 sign --channel=unlisted --source-dir extension --artifacts-dir signe
```

Then drag the signed `.xpi` into Firefox. If the extension ID is rejected as already used, change it in `manifest.json`.

## Administrator data on Windows

Windows gives disk health (SMART) and BitLocker state only to administrators. `admin/install-collect-admin.ps1` creates a scheduled task that writes them to `C:\ProgramData\supervision\admin.json`, which the service reads without special rights. It installs smartmontools with winget if needed. Read it first, then run it once from an administrator PowerShell:

```
powershell -ExecutionPolicy Bypass -File .\admin\install-collect-admin.ps1
```

`admin/install-task-veeam.ps1` adds the scheduled task behind a "back up now" button for Veeam Agent.

## Writing a module

A module is a folder with a `module.toml` and an `__init__.py`, and optionally a `page.js` and a `page.css` for the new tab page. List your folders in `[modules] paths`. See [docs/modules.md](docs/modules.md).

## Tests

```
python -m unittest discover -s tests -t .
```

The tests use only the standard library.

## License

[MIT](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md).
