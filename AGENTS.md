# Installing statusdots with an AI coding agent

This file is for an AI coding agent (Claude Code, Codex, Cursor…) asked to install and configure statusdots on
the user's machine. The human-facing documentation is [README.md](README.md). Follow the steps in order, and keep
the user in the loop: they know what matters to them, you know how to find it on the machine.

## Before you start: warn the user, get their agreement

Do this before any command on the machine, in the user's language, in a few lines:

- **What an agent implies**: you run commands with the rights of their account, you can make mistakes, and, unless
  your model runs locally, everything you read (file names, paths, command output, file contents) is sent to the
  provider of your model.
- **What you need from them**: the folders that are off limits, whether they have a recent backup, and, on a work
  computer or one that holds other people's data (clients, patients, employees), that they are allowed to do this.
- **The other way**: they can install by hand (README, « Quick start ») or dictate the list of checks, with no audit.

Wait for a clear yes. Without it, do not look at the machine.

## Ground rules

- **Ask before anything that needs a password, administrator rights, a new account or a change to another
  program** (backup tool, router, firewall, browser). Show the exact command and let the user run it if they
  prefer.
- **Never write a secret in a file you create, nor in the conversation.** Configuration values are references:
  `env:NAME`, `file:/path/to/file` or `sops:/path/to/file.env#NAME`. When a check needs an API key or a token,
  tell the user where to create it and where to store it, then write only the reference.
- **Stay out of personal files.** Never open documents, photos, e-mail, browser profiles, password databases, private
  keys or `.env` files. Never list, search or read a folder the user put off limits, and leave it out of every
  recursive command.
- **Discovery is read-only.** List disks, folders and installed programs; do not change them, do not scan the
  network, do not install anything the user has not agreed to.
- **Show the configuration before writing it**, and explain each check in one line.
- **The interface (displayed texts) and the check documentation are in French**; the code, the API, the JSON fields
  and the configuration keys are in English. Explain them in the user's language.
- **Code and APIs are always entirely in English** (identifiers, routes, JSON fields, state values, configuration keys,
  file names, options, comments, commit messages): keep it so when you write a module or change the configuration.

## 1. Find out where you are

- Operating system: Windows, Linux or macOS. Python 3.11 or later is required: `python` on Windows, `python3` on
  Linux and macOS (Debian and Ubuntu have no `python` command, and may lack the `python3-venv` package: installing
  it needs the user's administrator rights).
- **WSL** (Linux inside Windows): install as on Linux, but the browser is on the Windows side. With the default
  NAT networking, `127.0.0.1:<port>` in Windows reaches the service in WSL only if no Windows program already uses
  that port, and you cannot see Windows ports from WSL: ask the user (with the questions of 3c), or pick
  another port (8301, say; check from WSL that nothing answers on it). The Windows drives are visible as
  `/mnt/c`, `/mnt/d`…: worth a `space` dot when no statusdots runs on Windows; `/usr/lib/wsl/drivers` is
  the C: drive again. There is no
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

### 3a. Ask how they want to proceed

Offer two ways, in one short question:

- **« I look around this machine and ask you a few questions, then I propose a list »** (audit, below). Best for
  most people: they rarely think of everything worth watching.
- **« You tell me what to watch »**: skip to 3e with their list, and still mention anything obvious you notice
  while installing (a nearly full disk, no backup at all).

### 3b. Audit the machine (read-only, a few minutes at most)

Read names, sizes, dates and states; never the content of personal files. What you read goes to the provider of
your model (see « Before you start »): look only at what a check needs, and skip the folders that are off limits.
Do not scan the network, do not open other programs' settings beyond reading where they keep their backups.

| What | How to look | Check type |
|---|---|---|
| Disks and mounted network shares, how full | `df -h` / `Get-Volume`, `Get-PSDrive` | `space` |
| Git repositories | `.git` folders under the home and usual project folders (depth 3 at most) | `git` |
| Backup tools (a tool installed but not scheduled here may run from another machine or, in WSL, from Windows: ask) | Duplicati (`%LOCALAPPDATA%\Duplicati`, `~/.config/Duplicati`, `/root/.config/Duplicati` for the Linux service), Veeam Agent, Windows File History, Time Machine (`tmutil latestbackup`), restic, Borg, Déjà Dup, `rsync` or backup scripts in cron, systemd timers or the Task Scheduler | `duplicati`, `veeam`, `freshness` |
| Where backups or dumps land | Folders those tools write to; external disks; `*.bak`, `*.sql.gz`, `*.tar.zst` newest dates | `freshness` |
| Sync tools (not backups) | Syncthing, OneDrive, Nextcloud, Dropbox clients | `syncthing` |
| Containers and virtual machines | Docker, WSL distributions, Hyper-V, VirtualBox | `files` (virtual disk size), `http` |
| Local web services | Ports listening on 127.0.0.1 (`ss -ltn`, `Get-NetTCPConnection -State Listen`) | `http` |
| Other machines the user reaches | Host names in `~/.ssh/config` (names only, never keys) | `ssh` |
| Windows health | Disk state, Defender, pending reboot (no rights needed) | `windows` |

### 3c. Ask a few guided questions

Short, multiple choice when possible, one message:

- Do you have a server at home (Proxmox, a NAS, a Raspberry Pi, another PC)? → `proxmox`, `ssh`, `http`, `syncthing`
- Do you have web hosting or websites (yours, your clients')? → `http` (response, certificate expiry)
- Are your important files backed up somewhere else (NAS, external disk, cloud)? Which ones matter most?
- Other machines to follow (another PC, a family laptop)? → a statusdots there that reports here (`remote`, `heartbeat`)
- Would you like an e-mail when a dot turns red? → `[alerts]`
- A browser new tab page with your links and the dots? → `[tab]`

### 3d. When there is no backup

If the audit finds no backup and the user confirms there is none (or none for the data they care about), say so
plainly, without alarm, and offer a short explanation before going on. Keep it to a few lines:

- **What goes wrong**: a disk that dies (often without warning), a stolen or broken laptop, a ransomware that
  encrypts everything it can reach, a file deleted or overwritten by mistake, a fire or water damage at home.
- **Sync is not backup**: OneDrive, Dropbox or Syncthing copy a deletion or an encryption to every device within
  seconds. A backup keeps older versions.
- **The 3-2-1 rule**: 3 copies of the data that matters (the original and two backups), on 2 different kinds of
  storage (the computer's disk and an external disk or a NAS), 1 of them outside the home (cloud, another place).
  At least one backup should keep history (versions), and be tested by restoring a file once in a while.

Then propose something proportionate, starting with what the system already offers, and let the user choose.
Point out which folders matter most (documents, photos, password database, projects), from what the audit saw.

Recommended tools (open source unless noted). By default, suggest **Kopia**: free, on Windows, macOS and Linux,
with a graphical interface (KopiaUI) and a command line, encryption, deduplication, versions, and destinations
from an external disk to a NAS (SFTP, SMB) or cloud storage (S3, Backblaze B2, Hetzner Storage Box…). Its
repository is self-contained: restoring needs only the repository and the password, from any machine.

| System | To start simply | Off-site copy | Advanced user |
|---|---|---|---|
| Windows | File History to an external disk (built in, not open source), or KopiaUI | KopiaUI, or Duplicati, to cloud storage or a remote NAS | restic |
| macOS | Time Machine (built in, not open source) | KopiaUI, or Vorta (a Borg interface) | restic, Borg |
| Linux desktop | Déjà Dup (GNOME) or Pika Backup (Borg) | Pika Backup or Vorta to a storage box or a remote NAS | restic, Borg with borgmatic |
| Linux server | — | restic, or Borg with borgmatic, run by a timer | same |
| Proxmox | Built-in vzdump backups | Proxmox Backup Server | same |

Say also, when it applies:

- **Timeshift is not a data backup**: it restores the Linux system, not the user's documents.
- **A full system image** (to reinstall everything at once) is a different need: Rescuezilla (open source), or
  Veeam Agent Free (free, not open source).
- **Duplicati** is easy and statusdots watches it, but its local database can need a long repair after a crash
  or a full disk: test a restore now and then. It is a second choice after Kopia.
- statusdots watches Duplicati and Veeam directly; for Kopia, restic or Borg, use `freshness` on the repository
  (age of its newest file) until dedicated checks exist.

Do not install or configure a backup tool in this session unless the user asks; it is their decision, and it may
need administrator rights. Once a backup exists, add the check that watches it (`duplicati`, `veeam`, or
`freshness` on its destination or repository), so that a backup that silently stops turns the dot orange, then red. The
dashboard's « Sauvegardes » view (`backups.toml`) can then show where each piece of data is copied and how
far it is from 3-2-1.

### 3e. Propose, then let the user choose

List what you found and what you propose, one line each: the check, what it watches, why it matters. The user
keeps what they want. Start small (a handful of checks they care about), it is easy to add more later. Group
them in a way that reads well on the dashboard (`group`: « This PC », « Backups », « Websites »…). Two paths on
the same volume (for example `/` and the home) give two identical dots: say so, and keep one unless the user
wants both.

Where each check type is documented (parameters at the top of the file):

| Type | File |
|---|---|
| `space`, `files`, `freshness`, `git`, `ssh` | `statusdots/modules/system/<type>.py` |
| `http` | `statusdots/modules/system/web.py` |
| `duplicati`, `proxmox`, `syncthing`, `veeam` | `statusdots/modules/<type>/check.py` |
| `windows`, `smart`, `bitlocker` | `statusdots/modules/windows/` |
| `selfcheck` (report a remote machine writes about itself) | `statusdots/modules/selfcheck/__init__.py` |
| `remote`, `heartbeat` (dots of another statusdots, heartbeats) | `statusdots/modules/relay/` |

Paths accept `~` and environment variables. For `git`, each root is `path:depth` (`"~/projects:2"`: repositories
up to two levels down; the search does not go inside a repository, so nested ones are not seen), `name` names the
dot, shown as « Dépôts <nom> », and `ignore = ["statusdots"]` leaves out the install folder, itself a clone.

## 4. Write `config.toml`

Copy `config.example.toml` to `config.toml` and fill it in. `config.toml` is ignored by git; keep it that way.

- One `[[check]]` block per check, with `type`, `group`, `interval` (seconds) and the parameters from the
  check's documentation.
- The example enables `[tab]` (the new tab page, at `/tab`): remove that section unless the user wants it.
- Secrets as references only (see the ground rules). For a token the user must create (Proxmox, Syncthing,
  Duplicati), give them the steps and the name of the environment variable or file you reference.
- Leave `[service] listen` at its default (`127.0.0.1`) unless the user wants to open the dashboard from other
  devices. If they do, read « Signing in from the network » in the README and set up `[auth]` with them: the
  password hash comes from `python -m statusdots --hash-password`, typed by the user.
- Optional sections, only if the user asks: `[alerts]` (e-mail when a dot turns red; the SMTP password is a
  reference), `[tab]`, `[[local_service]]` (local apps the new tab page can start), `[network] box` (router that
  blocks devices at night).

## 5. Start it and check every dot

Where things are written: the log and the pointer to the data are in a fixed folder, `%LOCALAPPDATA%\supervision`
on Windows and `~/.local/state/supervision` on Linux, or `$STATE_DIRECTORY` when it is set (systemd sets it; set
it by hand, for example to `$PWD/state`, to keep a trial run inside the install folder). The results and history
go to the same place, unless `[service] data` gives another folder.

Start it in the background, from the install folder:

```
nohup .venv/bin/python -m statusdots --config "$PWD/config.toml" --no-icon > statusdots.out 2>&1 &
# trial run with everything inside the install folder:
#   mkdir -p state && STATE_DIRECTORY="$PWD/state" nohup .venv/bin/python -m statusdots --config "$PWD/config.toml" --no-icon > statusdots.out 2>&1 &
# Windows (PowerShell): Start-Process .venv\Scripts\python.exe -ArgumentList '-m','statusdots','--config',"$PWD\config.toml",'--no-icon' -WindowStyle Hidden
```

Then read `http://127.0.0.1:<port>/api/state` (JSON: groups, then checks with `state`, `value` and `detail`), for
example with `.venv/bin/python -c "import json, urllib.request as u; [print(g['name'], '|', c['title'], '|',
c['state'], '|', c['value']) for g in json.load(u.urlopen('http://127.0.0.1:<port>/api/state'))['groups'] for c in
g['checks']]"`.
States: `ok` green, `warning` orange, `critical` red, `unknown` grey.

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

- **Disk health and BitLocker on Windows**: `admin/install-collect-admin.ps1`, run once by the user from an
  administrator PowerShell (it creates a scheduled task and may install smartmontools). Read it to them first.
- **New tab page in Firefox**: `firefox/extension/`, which must be signed with the user's own free Mozilla
  add-ons account (README, « New tab page »).

## 8. Hand over

Tell the user, briefly: what is watched and why each dot can turn orange or red, where `config.toml` is, how to
add a check (edit, then « Redémarrer la supervision » from the tray icon, or restart the service), and where the
log is.
