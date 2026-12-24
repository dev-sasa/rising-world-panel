# Troubleshooting

**Panel does not start**: `journalctl -u rwpanel -n 100`. Common causes: port in use (change `RWP_PORT`), `.env` not readable (permissions 600, owner = service user), `RWP_DATA_DIR` not writable.

**Cannot sign in / "Too many failed attempts"**: wait 15 minutes or reset the password via the CLI (this does not lift a lockout, but it ends all sessions):
`cd /opt/rwpanel/backend && sudo -u risingworld env $(xargs < /opt/rwpanel/.env) /opt/rwpanel/venv/bin/python -m app.cli reset-password --username NAME`.
To lift the lockout immediately: stop the service, `sqlite3 /var/lib/rwpanel/panel.db "DELETE FROM login_attempts;"`, start the service.
Behind a proxy, all requests appear to come from the same IP if `RWP_TRUST_PROXY=true` is missing.

**"Invalid origin" / 403 behind a reverse proxy**: the proxy must pass `Host` through (`proxy_set_header Host $host;`) or you must set `RWP_ALLOWED_ORIGINS=https://panel.example.com`.

**Dashboard shows "tmux not installed"**: `sudo apt install tmux`.

**Server does not start via the panel**: Is the panel running as the **same Linux user** as the game server? (`ps -o user= -C systemd`; tmux sockets are per user.) Then run `tmux attach -t risingworld` and read the error message. Check `start.sh`, the execute permissions of `RisingWorldServer.x64`, and `LD_LIBRARY_PATH` (Settings → Server).

**Status stays "Starting"**: the panel is waiting for the ready message (`ready_marker`, default "Dedicated server is ready"). After 3 minutes of runtime the server is considered online anyway. Adjust `ready_marker` if the message reads differently.

**Console stays empty**: the capture is created via `tmux pipe-pane` when the panel starts or the server starts. If the server runs in a different tmux session, correct the name under Settings → `tmux_session` and restart the server once via the panel. Check the panel service logs.

**Commands do not arrive**: is `Server_Input=True` set in `server.properties`? Check the command syntax in `tmux attach`; adjust the templates (`cmd_say`, `cmd_kick`, `cmd_pm`, `shutdown_command`) in the settings.

**Player list empty**: adjust the regexes `log_regex_auth`, `log_regex_authok`, `log_regex_connect`, `log_regex_leave` to the real log format (copy an example line from the console and test it against the regex).

**Stop takes long / is forced**: increase `stop_timeout_seconds` (default 90 s); large worlds take longer to save.

**Backup "Not enough disk space"**: move the backup directory to a larger disk (Settings → `backup_dir`), lower the retention rules, empty `trash/` (deleted worlds/plugins are stored there).

**Update fails**: view the update log (Updates → Update logs). SteamCMD needs `lib32gcc-s1`. Check the path `steamcmd_path`. "Could not read build ID": the SteamCMD output was incomplete during the check → try again.

**File manager shows "not allowed"**: only directories listed in `file_roots` are visible; the panel data directory is never exposed.

**Permission errors**: the panel user needs write access to the server directory, the backup directory and the data directory (`chown -R risingworld: …`).

**Configuration backups**: `/var/lib/rwpanel/config-backups/` (also available in the panel under Configuration → Expert mode).
