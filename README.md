# Rising World Server Manager

**English** · [Deutsch](README.de.md)

A self-hosted web panel for managing a **Rising World Dedicated Server** (Unity version) on Debian/Ubuntu.
Backend: Python/FastAPI · Frontend: React + TypeScript + Tailwind · Storage: SQLite · Console: tmux + WebSocket.
No cloud services, no paid dependencies.

![Dashboard of the Rising World Server Manager](docs/dashboard.png)

## Features

| Area | What it does |
|---|---|
| Dashboard | Status (online/offline/starting/stopping/updating), name, version/build, IP + ports, players, world, uptime, CPU/RAM/disk **shown separately for the whole system and the game server process**, history chart, last backup, update status |
| Server control | Start, stop (console command `shutdown`, then SIGTERM/SIGKILL as a fallback), restart, `shutdown` only, hard kill, protection against double starts, crash restart (max. 3 in 10 min), optional autostart with the panel |
| Live console | Real capture of the tmux session over WebSocket, timestamps, errors/warnings in colour, auto-scroll/pause, search/filter, command history (↑/↓), download, older log files, automatic reconnect |
| Players | Online/known players (derived from the logs), kick, ban/unban (blacklist file), grant/revoke admin (`Server_Admins`), whitelist/blacklist, server/private messages |
| Configuration | Graphical editor for `server.properties` with descriptions in 11 categories, expert mode (raw text), comments and unknown keys are preserved, automatic backup before every change, "restart required" hint |
| Worlds | List, size, active world, create, ZIP import/export, rename, copy, switch, delete (→ trash), protection of the active world while the server runs |
| Backups | Manual + daily automatic, world/configuration/plugins, `tar.gz`, SHA-256 integrity check, download, restore with a safety copy, retention rules, separate backup directory |
| Updates | SteamCMD (app ID 339010): check (build ID comparison), update with progress/log, backup first, controlled stop, restart, validation |
| Scheduler | Restart, backup, check/install update, server message, console command; one-time/recurring, weekdays, time zone Europe/Berlin, next run, history |
| File manager | Approved directories only; upload/download, folders, rename, text editing, ZIP/extract, delete; protection against path traversal, ZIP slip and symlink bypasses |
| Plugins | List, upload, enable/disable, edit configuration, remove, logs |
| Users & security | Roles owner/administrator/moderator/observer, Argon2id, sessions, CSRF, origin check, brute-force lockout, WebSocket authentication, audit log, optional TOTP 2FA, Discord login, no default passwords |

User interface: German and English (switchable), dark mode (light mode optional), responsive, confirmation dialogs for critical actions.

### Deliberately not included / not verifiable

The panel does not invent interfaces. See [docs/RISING_WORLD_NOTES.md](docs/RISING_WORLD_NOTES.md):

* **Inventory, position and character management** – only possible through a Rising World plugin; not included.
* **Editing permission groups** – there is no documented, safe interface; the default group for new players can be set under *Configuration → Permissions*.
* **RCON command channel** – the protocol is not verified. All commands go through the tmux console; the RCON settings can be edited in `server.properties`.
* **Console commands (`kick`, `msg`, `say`, `shutdown`) and the log patterns of the player list** are configurable templates (*Settings → Console commands*) and must be checked once against your server (`help` in the console).

## Installation (Debian/Ubuntu)

Requirements: systemd and root access for the installation. The panel itself runs as a normal user (default `risingworld`) – **never as root**.
This user must be the same user that runs the game server, because only that user can access the existing tmux session.

```bash
# 1. Copy the project to the server (e.g. via scp/Git) and change into it
cd RisingWorldPanel
# 2. Install (interactive; detects your existing installation)
sudo ./install.sh
```

> If the shell reports "Permission denied" (this happens when the files were copied via Windows and the execute bit is missing),
> use `sudo bash install.sh` or run `chmod +x *.sh deploy/*.sh` once. The same applies to `update.sh` and `uninstall.sh`.
> `install.sh` is in English; the other helper scripts (`update.sh`, `uninstall.sh`, `deploy/setup-proxy.sh`) still print German messages.

The script: checks the OS → installs packages (`python3-venv`, `tmux`, `lib32gcc-s1` …) → detects the existing server
(`/home/risingworld/server/RisingWorldServer.x64`; **never overwritten**; optional fresh install only into an empty directory) →
builds the Python environment and the frontend → creates the database → asks for the **owner's** user name/password (there is no default password) →
sets up the `rwpanel` systemd service and prints the address, e.g. `http://192.168.1.10:8080`.

Non-interactive: `sudo ./install.sh --yes`, then create the owner:

```bash
cd /opt/rwpanel/backend
sudo -u risingworld env $(xargs < /opt/rwpanel/.env) /opt/rwpanel/venv/bin/python -m app.cli create-owner
```

### First steps

1. Sign in → *Settings*: check paths, ports and the `tmux` session (defaults: `/home/risingworld/server`, session `risingworld`, ports 4255/4254/4253).
2. If the server already runs in tmux, the panel adopts it automatically (process detection via `RisingWorldServer.x64` in the server directory).
   The console capture starts with the panel start or the next server start through the panel.
3. *Configuration*: `Server_Input=True` must be set so that console commands arrive.
4. *Settings → Console commands*: check the command templates and the player list regex once against the real console output.
5. *Backups/Scheduler*: enable the daily backup (*Settings → Backups*).

### Service and maintenance

```bash
systemctl status rwpanel          # status
journalctl -u rwpanel -f          # logs
sudo ./update.sh                  # update the panel from the source folder (data is kept)
sudo ./uninstall.sh --keep-data   # remove the panel; game server, backups and saved worlds are never touched
```

### Configuration (`/opt/rwpanel/.env`)

See [.env.example](.env.example): panel port (`RWP_PORT`, default 8080), bind address, data directory, cookie/proxy options.
The game server's paths and ports are configurable in the panel itself.

### HTTPS / reverse proxy (automatic: `sudo ./deploy/setup-proxy.sh panel.example.com`)

Bind the panel to `127.0.0.1` and put Nginx in front of it – example with WebSocket support: [deploy/nginx-rwpanel.conf](deploy/nginx-rwpanel.conf).
Then set `RWP_COOKIE_SECURE=true` and `RWP_TRUST_PROXY=true` in `.env` and restart the service.

### Discord login (optional)

Discord is an additional way to sign in to **existing** panel accounts; accounts or permissions are never created automatically.

1. Create an application at <https://discord.com/developers/applications> → **OAuth2**: copy the *Client ID* and *Client Secret*.
2. Under **OAuth2 → Redirects**, add exactly: `https://panel.example.com/api/auth/discord/callback`
3. Set these in `/opt/rwpanel/.env` (the secret stays in that file, not in the panel):
   ```
   RWP_PUBLIC_URL=https://panel.example.com
   RWP_DISCORD_CLIENT_ID=...
   RWP_DISCORD_CLIENT_SECRET=...
   ```
   Then run `systemctl restart rwpanel`.
4. In the panel go to **Account → Discord → "Link with Discord"**. After that the sign-in page shows "Sign in with Discord".
   Permissions and role stay those of the linked panel account; the owner can remove a link under *Users*.
   Your Discord profile picture is fetched on every Discord sign-in (and when linking), stored locally in `<data directory>/avatars/`
   and shown in the top right instead of your initial (the browser never connects to Discord). If you sign in with a password only, you see the last stored picture.

### Firewall

The game port `4255` (TCP+UDP) and the query port `4254` (TCP) must be reachable. Only open RCON (`4253`) and the panel if you need to – preferably through a reverse proxy with HTTPS.

## Security concept

* Argon2id hashes, minimum length of 12 characters, no default or hard-coded credentials; sessions are kept server-side (token stored only as SHA-256), cookie `HttpOnly`, `SameSite=Strict`.
* CSRF token (header `X-CSRF-Token`) + origin check for all state-changing requests; WebSocket only with a valid session and a matching origin.
* Brute-force protection: 5 failed attempts per user **and** per IP → 15-minute lockout; audit log of all actions; optional TOTP 2FA.
* Roles are checked **server-side** on every endpoint (observers read, moderators manage players, administrators the server, the owner users/settings).
* Console commands reach the game server exclusively via `tmux send-keys -l` (single line, no control characters, max. 500 characters). There is **no** shell/exec feature. Moderators can only send a configurable list of commands. Subprocesses always run without a shell, with argument lists.
* File manager/plugins/worlds: paths are resolved (`realpath`) and must lie inside the approved root; ZIP/TAR extraction rejects `..`, absolute paths, symlinks, device files and zip bombs. The panel's data directory is never approved.
* Deleting moves worlds/plugins to `<backup directory>/trash`; a restore always creates a safety copy first.
* systemd hardening (`NoNewPrivileges`, `ProtectSystem=full`, …); `PrivateTmp` is deliberately off because the tmux session lives in `/tmp`.

## Development and tests

```bash
# Backend
cd backend && python -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt
pytest                                   # tests: auth, permissions, file safety, server, worlds, backups, updates, scheduler, Discord
RWP_DATA_DIR=./data python -m app.cli create-owner && RWP_DATA_DIR=./data python -m app.cli run

# Frontend
cd frontend && npm install
npm run dev        # development server with proxy to :8080
npm test           # vitest
npm run build      # type check + production build into frontend/dist
```

The tests run without a real game server (tmux and the server process are simulated); the integration with real tmux/SteamCMD/systemd is part of the installation on Linux.

Troubleshooting: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

## License

[MIT](LICENSE) – © 2026 Sasa.
