# Installing statusdots with an AI coding agent

This file is for an AI coding agent (Claude Code, Codex, Cursor…) asked to install and configure statusdots on
the user's machine. The human-facing documentation is [README.md](README.md). Follow the steps in order, and keep
the user in the loop: they know what matters to them, you know how to find it on the machine.

## Ground rules

- **Ask before anything that needs a password, administrator rights, a new account or a change to another
  program** (backup tool, router, firewall, browser). Show the exact command and let the user run it if they
  prefer.
- **Never write a secret in a file you create, nor in the conversation.** Configuration values are references:
  `env:NAME`, `file:/path/to/file` or `sops:/path/to/file.env#NAME`. When a check needs an API key or a token,
  tell the user where to create it and where to store it, then write only the reference.
- **Discovery is read-only.** List disks, folders and installed programs; do not change them, do not scan the
  network, do not install anything the user has not agreed to.
- **Show the configuration before writing it**, and explain each check in one line.
- **The interface, the configuration keys and the check documentation are in French.** Explain them in the
  user's language.

## 1. Find out where you are

- Operating system: Windows, Linux or macOS. Python 3.11 or later is required: `python` on Windows, `python3` on
  Linux and macOS (Debian and Ubuntu have no `python` command, and may lack the `python3-venv` package: installing
  it needs the user's administrator rights).
- **WSL** (Linux inside Windows): install as on Linux, but the browser is on the Windows side. With the default
  NAT networking, `127.0.0.1:<port>` in Windows reaches the service in WSL only if no Windows program already uses
  that port, and you cannot see Windows ports from WSL: ask the user, or pick another port (8301, say;
  check from WSL that nothing answers on it). There is no
  tray icon in WSL.
- The port: 8300 by default. If something answers on `http://127.0.0.1:8300/` (another statusdots, another
  program), ask whether to replace it or pick another port (`port` in `[service]`). Use the chosen port everywhere
  below.
- Install folder: ask, and default to `~/statusdots`.
- Is this a personal computer (on Windows, a tray icon; runs while the user is logged in) or a server (no icon,
  runs as a system service, may be reached from the network)?

## 2. Install

```
git clone https://github.com/DamienBecherini/statusdots.git <install folder>
cd <install folder>
python3 -m venv .venv                         # Windows: python -m venv .venv
.venv/bin/pip install .                       # Windows: .venv/Scripts/python -m pip install ".[windows]"
```

`pip install .` copies the code into the virtual environment: after a `git pull`, run it again.

## 3. Decide what to watch, with the user

Ask what they want to keep an eye on, and offer what you can see on the machine. Useful read-only probes:

| What | How to look | Check type |
|---|---|---|
| Free space | `df -h` / `Get-Volume`, network shares that are mounted | `espace` |
| Git repositories | `.git` folders under the home or project folders (limit the depth) | `git` |
| Backups made by a tool | Duplicati (`%LOCALAPPDATA%\Duplicati`), Veeam Agent, restic or rsync logs, folders where dumps land | `duplicati`, `veeam`, `fraicheur` |
| Files that should stay small or grow slowly | Logs, databases, virtual disks the user names | `fichiers` |
| Websites and web services | Ask: their sites, the router, a NAS, self-hosted apps | `http` |
| A Proxmox host, Syncthing | Ask for the address; each needs a read-only API token or key | `proxmox`, `syncthing` |
| Another machine over SSH | Ask; uses the user's existing SSH configuration | `ssh` |
| Windows health | Disk state, Defender, pending reboot (no rights needed) | `windows` |

Start small (a handful of checks the user cares about), it is easy to add more later. Group them in a way that
reads well on the dashboard (`groupe`: « This PC », « Backups », « Websites »…). Two paths on the same volume (for
example `/` and the home) give two identical dots: say so, and keep one unless the user wants both.

Where each check type is documented (parameters at the top of the file):

| Type | File |
|---|---|
| `espace`, `fichiers`, `fraicheur`, `git`, `ssh` | `statusdots/modules/systeme/<type>.py` |
| `http` | `statusdots/modules/systeme/web.py` |
| `duplicati`, `proxmox`, `syncthing`, `veeam` | `statusdots/modules/<type>/controle.py` |
| `windows`, `smart`, `bitlocker` | `statusdots/modules/windows/` |
| `distant`, `battement` (dots of another statusdots, heartbeats) | `statusdots/modules/relais/` |

Paths accept `~` and environment variables. For `git`, each root is `path:depth` (`"~/projects:2"`: repositories
up to two levels down), and `nom` names the dot, shown as « Dépôts <nom> ».

## 4. Write `config.toml`

Copy `config.example.toml` to `config.toml` and fill it in. `config.toml` is ignored by git; keep it that way.

- One `[[controle]]` block per check, with `type`, `groupe`, `intervalle` (seconds) and the parameters from the
  check's documentation.
- The example enables `[onglet]` (the new tab page, at `/onglet`): remove that section unless the user wants it.
- Secrets as references only (see the ground rules). For a token the user must create (Proxmox, Syncthing,
  Duplicati), give them the steps and the name of the environment variable or file you reference.
- Leave `[service] ecoute` at its default (`127.0.0.1`) unless the user wants to open the dashboard from other
  devices. If they do, read « Signing in from the network » in the README and set up `[auth]` with them: the
  password hash comes from `python -m statusdots --hacher-mot-de-passe`, typed by the user.
- Optional sections, only if the user asks: `[alertes]` (e-mail when a dot turns red; the SMTP password is a
  reference), `[onglet]`, `[[service_local]]` (local apps the new tab page can start), `[reseau] box` (router that
  blocks devices at night).

## 5. Start it and check every dot

Where things are written: the log and the pointer to the data are in a fixed folder, `%LOCALAPPDATA%\supervision`
on Windows and `~/.local/state/supervision` on Linux, or `$STATE_DIRECTORY` when it is set (systemd sets it; set
it by hand, for example to `$PWD/state`, to keep a trial run inside the install folder). The results and history
go to the same place, unless `[service] donnees` gives another folder.

Start it in the background, from the install folder:

```
nohup .venv/bin/python -m statusdots --config "$PWD/config.toml" --sans-icone > statusdots.out 2>&1 &
# Windows (PowerShell): Start-Process .venv\Scripts\python.exe -ArgumentList '-m','statusdots','--config',"$PWD\config.toml",'--sans-icone' -WindowStyle Hidden
```

Then read `http://127.0.0.1:<port>/api/etat` (JSON: groups, then checks with `etat`, `valeur` and `detail`).
States: `ok` green, `attention` orange, `critique` red, `inconnu` grey.

- A red or grey dot right after the first start is often a configuration mistake (wrong path, missing secret,
  unreachable address): read its `detail` and the log (`supervision.log` in the folder above), fix, restart.
- A red dot that reflects reality (a full disk, a failed backup) is the tool doing its job: tell the user, do not
  hide it.
- Show the user the dashboard, `http://127.0.0.1:<port>/`, then stop your background run. Stop only that process:
  on Linux, `pkill -f "[p]ython -m statusdots --config $PWD/config.toml"` (the brackets keep `pkill` from matching
  the shell that runs it); on Windows, find it with `Get-CimInstance Win32_Process` filtered on its command line
  and stop it by its `ProcessId`.

## 6. Start with the system (ask first)

- **Windows, personal computer**: a shortcut in the user's Startup folder (`shell:startup`) that runs
  `.venv\Scripts\pythonw.exe -m statusdots --config <full path>\config.toml`, with the install folder as working
  directory. `pythonw` keeps the console closed; the tray icon appears.
- **Linux or WSL, personal computer**: a systemd user unit (`~/.config/systemd/user/statusdots.service`, then
  `systemctl --user enable --now statusdots`). Show the unit before writing it. In WSL, systemd must be enabled
  in the distribution, and the service only runs while WSL does.
- **Linux server**: a system unit with a dedicated user and `StateDirectory=statusdots`. This needs root: give the
  user the unit and the commands.

## 7. Optional extras (ask, and explain what each one needs)

- **Disk health and BitLocker on Windows**: `admin/installer-collecte-admin.ps1`, run once by the user from an
  administrator PowerShell (it creates a scheduled task and may install smartmontools). Read it to them first.
- **New tab page in Firefox**: `firefox/extension/`, which must be signed with the user's own free Mozilla
  add-ons account (README, « New tab page »).

## 8. Hand over

Tell the user, briefly: what is watched and why each dot can turn orange or red, where `config.toml` is, how to
add a check (edit, then « Redémarrer la supervision » from the tray icon, or restart the service), and where the
log is.
