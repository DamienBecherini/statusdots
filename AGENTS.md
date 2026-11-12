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
- **The interface and the configuration keys are in French.** Explain them in the user's language. The
  parameters of each check are documented at the top of its source file, in `statusdots/modules/<module>/`.

## 1. Find out where you are

- Operating system (Windows, Linux, macOS; WSL counts as Linux) and Python version: 3.11 or later is required.
- Is statusdots already running? `http://127.0.0.1:8300/api/etat` answering means yes: ask whether to replace it,
  or pick another port (`port` in `[service]`).
- Install folder: ask, and default to `~/statusdots`.
- Is this a personal computer (the service shows a tray icon on Windows and runs while the user is logged in) or
  a server (no icon, runs as a system service, may be reached from the network)?

## 2. Install

```
git clone https://github.com/DamienBecherini/statusdots.git
cd statusdots
python -m venv .venv
.venv/bin/pip install .                       # Windows: .venv/Scripts/python -m pip install ".[windows]"
```

## 3. Decide what to watch, with the user

Ask what they want to keep an eye on, and offer what you can see on the machine. Useful read-only probes:

| What | How to look | Check type |
|---|---|---|
| Free space | `df -h` / `Get-Volume`, network shares that are mounted | `espace` |
| Git repositories | `git` folders under the home or project folders (limit the depth) | `git` |
| Backups made by a tool | Duplicati (`%LOCALAPPDATA%\Duplicati`), Veeam Agent, restic or rsync logs, folders where dumps land | `duplicati`, `veeam`, `fraicheur` |
| Files that should stay small or grow slowly | Logs, databases, mail archives the user names | `fichiers` |
| Websites and web services | Ask: their sites, the router, a NAS, self-hosted apps | `http` |
| A Proxmox host, Syncthing | Ask for the address; each needs a read-only API token or key | `proxmox`, `syncthing` |
| Another machine over SSH | Ask; uses the user's existing SSH configuration | `ssh` |
| Windows health | Disk state, Defender, pending reboot (no rights needed) | `windows` |

Start small (a handful of checks the user cares about), it is easy to add more later. Group them in a way that
reads well on the dashboard (`groupe`: « This PC », « Backups », « Websites »…).

## 4. Write `config.toml`

Copy `config.example.toml` to `config.toml` and fill it in. `config.toml` is ignored by git; keep it that way.

- One `[[controle]]` block per check, with `type`, `groupe`, `intervalle` (seconds) and the parameters from the
  check's docstring.
- Secrets as references only (see the ground rules). For a token the user must create (Proxmox, Syncthing,
  Duplicati), give them the steps and the name of the environment variable or file you reference.
- Leave `[service] ecoute` at its default (`127.0.0.1`) unless the user wants to open the dashboard from other
  devices. If they do, read « Signing in from the network » in the README and set up `[auth]` with them: the
  password hash comes from `python -m statusdots --hacher-mot-de-passe`, typed by the user.
- Optional sections, only if the user asks: `[alertes]` (e-mail when a dot turns red; the SMTP password is a
  reference), `[onglet]` (new tab page), `[[service_local]]` (local apps the new tab page can start), `[reseau]
  box` (router that blocks devices at night).

## 5. Start it and check every dot

```
.venv/bin/python -m statusdots --sans-icone        # Windows: .venv/Scripts/python -m statusdots --sans-icone
```

Run it in the background, then read `http://127.0.0.1:8300/api/etat` (JSON: groups, then checks with `etat`,
`valeur` and `detail`). States: `ok` green, `attention` orange, `critique` red, `inconnu` grey.

- A red or grey dot right after the first start is often a configuration mistake (wrong path, missing secret,
  unreachable address): read its `detail` and the log (`%LOCALAPPDATA%\supervision\supervision.log` on Windows,
  `~/.local/state/supervision/supervision.log` on Linux), fix, restart.
- A red dot that reflects reality (a full disk, a failed backup) is the tool doing its job: tell the user, do not
  hide it.
- Then show the user the dashboard, <http://127.0.0.1:8300/>, and stop the background run.

## 6. Start with the system (ask first)

- **Windows, personal computer**: a shortcut in the user's Startup folder (`shell:startup`) that runs
  `.venv\Scripts\pythonw.exe -m statusdots --config <full path>\config.toml`, with the install folder as working
  directory. `pythonw` keeps the console closed; the tray icon appears.
- **Linux, personal computer**: a systemd user unit (`~/.config/systemd/user/statusdots.service`, then
  `systemctl --user enable --now statusdots`). Show the unit before writing it.
- **Linux server**: a system unit with a dedicated user and `StateDirectory=statusdots`. This needs root: give the
  user the unit and the commands.

## 7. Optional extras (ask, and explain what each one needs)

- **Disk health and BitLocker on Windows**: `admin/installer-collecte-admin.ps1`, run once by the user from an
  administrator PowerShell (it creates a scheduled task and may install smartmontools). Read it to them first.
- **New tab page in Firefox**: `firefox/extension/`, which must be signed with the user's own free Mozilla
  add-ons account (README, « New tab page »).

## 8. Hand over

Tell the user, briefly: what is watched and why each dot can turn orange or red, where `config.toml` is, how to
add a check (edit, then « Redémarrer » from the tray icon or restart the service), and where the log is.
