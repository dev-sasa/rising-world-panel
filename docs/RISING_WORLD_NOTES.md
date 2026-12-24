# Rising World – verified facts and open points

Research status: sample `server.properties` file (version 0.6.7.2, xgamingserver.com), the Pterodactyl/Pelican egg "Rising World Unity"
(github.com/pelican-eggs) and its README. No official wiki page on console commands/RCON was found.

## Verified

* SteamCMD app ID **339010**; the egg installs with `-beta unity` (as of 2022). By default the panel uses the public branch
  and allows a branch to be set in *Settings → steam_branch* (e.g. `unity`).
* Start file `./RisingWorldServer.x64`, `LD_LIBRARY_PATH` points to `linux64` in the server directory. Ready message: **"Dedicated server is ready!"**.
* Ports: game port (`Server_Port`, default 4255, TCP+UDP), query port = game port − 1 (TCP), RCON 4253 (TCP).
* Configuration: `server.properties` with the prefixes `Server_`, `World_`, `Settings_`, `Database_`, `RCON_`, `Plugins_`, `Permissions_`.
  Active world: `World_Name`; game mode `World_GameMode` (new worlds only). All known keys are stored in
  `backend/app/services/property_schema.py` with a German description; unknown keys are preserved.
* `Server_UseWhitelist` / `Server_UseBlacklist` use the files `whitelist` / `blacklist` in the server directory.
* `Server_Admins`: UIDs (SteamID64), separated by semicolons. `Server_Input=True`: the console accepts input.
* Server console command `restart` (with `Server_RestartEnabled=True`).

## Not verified → configurable or not implemented

| Topic | Handling |
|---|---|
| Commands `shutdown`, `kick`, `msg`, `say` | Taken from the task specification (`shutdown`) or assumed; can be changed as templates in *Settings → console commands*. Check with `help` in the console. If `shutdown` fails, the panel terminates the process via SIGTERM after the timeout. |
| Log format for player join/leave | The patterns (`log_regex_auth`, `log_regex_authok`, `log_regex_connect`, `log_regex_leave`) come from real logs of a Rising World server (join: `PlayerAuthRequestReceived` + `fully authenticated`, leave: `END STEAM AUTH`). The leave pattern was only derived from the log history. The player list is purely a log evaluation. |
| RCON protocol | Not verified → no RCON client in the panel. Settings (`RCON_*`) are editable. |
| Plugin directory structure | Assumption: `plugins/<Name>/…` (Java/Lua/JS). Disabled plugins are stored in `plugins_disabled/`. Both paths are configurable. |
| Permission groups | No documented interface → not editable (only the `Permissions_*` settings). |
| Inventory/position/character | Requires a Rising World plugin. Not included; the world database is never modified by the panel. |
| Consistent live backups | No verified mechanism → default mode `stop` (the server is stopped briefly). `live` is marked as unsafe. |
| Player data on import | The ZIP contents are adopted unchanged as the world directory (including player data, buildings, terrain). Whether the world is loaded from `Worlds/<Name>/` is determined by `World_Name`. |
| New world | The server creates it on first start from `World_Name`/`World_GameMode`/`World_Seed`; the panel only sets these values. |
