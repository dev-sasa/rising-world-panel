import asyncio
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from app.services import players, scheduler, updates
from app.services.logwatch import clean_line, level_of
from tests.conftest import login, wait_job

BERLIN = ZoneInfo("Europe/Berlin")


def ts(y, mo, d, h, mi):
    return datetime(y, mo, d, h, mi, tzinfo=BERLIN).timestamp()


def test_next_run_recurring_weekdays():
    task = {"kind": "recurring", "weekdays": [0, 3], "time_of_day": "04:00", "last_run": None}
    # Mi 2026-12-23 12:00 → nächster Donnerstag 04:00
    assert scheduler.compute_next(task, BERLIN, ts(2026, 12, 23, 12, 0)) == ts(2026, 12, 24, 4, 0)
    # Mo vor 04:00 → am selben Tag
    assert scheduler.compute_next(task, BERLIN, ts(2026, 12, 21, 3, 0)) == ts(2026, 12, 21, 4, 0)
    # Mo nach 04:00 → Donnerstag
    assert scheduler.compute_next(task, BERLIN, ts(2026, 12, 21, 5, 0)) == ts(2026, 12, 24, 4, 0)


def test_next_run_dst_berlin():
    task = {"kind": "recurring", "weekdays": list(range(7)), "time_of_day": "03:00", "last_run": None}
    n = scheduler.compute_next(task, BERLIN, ts(2026, 3, 28, 12, 0))  # Sommerzeit beginnt 29.03.
    assert datetime.fromtimestamp(n, BERLIN).strftime("%Y-%m-%d %H:%M %z") == "2026-03-29 03:00 +0200"


def test_next_run_once():
    t = {"kind": "once", "run_at": "2030-01-01T10:30", "last_run": None}
    assert scheduler.compute_next(t, BERLIN, 0) == ts(2030, 1, 1, 10, 30)
    assert scheduler.compute_next({**t, "last_run": 1}, BERLIN, 0) is None
    assert scheduler.compute_next({**t, "run_at": "2000-01-01T10:30"}, BERLIN, time.time()) is None


def test_task_api_and_run(client, ctx):
    h = login(client, ctx, "admin")
    ctx.fake.running = True
    body = {"name": "Nachricht", "type": "message", "kind": "recurring", "time_of_day": "18:30", "weekdays": [0, 2, 4],
            "payload": {"message": "Neustart gleich"}}
    tid = client.post("/api/tasks", json=body, headers=h).json()["id"]
    t = client.get("/api/tasks").json()["tasks"][0]
    assert t["next_run"] and t["timezone"] if False else t["next_run"]
    assert client.get("/api/tasks").json()["timezone"] == "Europe/Berlin"
    r = client.post(f"/api/tasks/{tid}/run", headers=h).json()
    assert r["status"] == "ok" and ("send", "say Neustart gleich") in ctx.tmux.calls
    runs = client.get(f"/api/tasks/{tid}/runs").json()
    assert runs[0]["status"] == "ok"
    for bad in ({**body, "weekdays": []}, {**body, "time_of_day": "25:00"}, {**body, "type": "rm -rf"},
                {**body, "type": "command", "payload": {"command": "a\nb"}}, {**body, "kind": "once", "run_at": "gestern"}):
        assert client.post("/api/tasks", json=bad, headers=h).status_code == 400, bad
    assert client.delete(f"/api/tasks/{tid}", headers=h).status_code == 200


def test_task_restart_and_busy_skip(client, ctx):
    h = login(client, ctx, "admin")
    tid = client.post("/api/tasks", json={"name": "R", "type": "restart", "kind": "once", "run_at": "2099-01-01T00:00"}, headers=h).json()["id"]
    ctx.fake.running = True
    r = client.post(f"/api/tasks/{tid}/run", headers=h).json(); assert r["status"] == "ok", r
    ctx.ops.current = "Backup"
    assert client.post(f"/api/tasks/{tid}/run", headers=h).json()["status"] == "skipped"


def test_vdf_and_remote_build():
    out = 'junk\n"339010"\n{\n\t"common" { "name" "Rising World" }\n\t"depots"\n\t{\n\t\t"branches"\n\t\t{\n\t\t\t"public" { "buildid" "555" "timeupdated" "1" }\n\t\t\t"unity" { "buildid" "777" }\n\t\t}\n\t}\n}\n'
    assert updates.remote_buildid_from_output(out, 339010, "") == "555"
    assert updates.remote_buildid_from_output(out, 339010, "unity") == "777"
    assert updates.remote_buildid_from_output("nichts", 339010, "") is None
    d = updates.parse_vdf('"AppState" { "appid" "339010" "buildid" "555" "UserConfig" { "BetaKey" "unity" } }')
    assert d["AppState"]["UserConfig"]["BetaKey"] == "unity"


def test_update_status_and_missing_steamcmd(client, ctx, paths):
    h = login(client, ctx, "admin")
    (paths["server"] / "steamapps").mkdir()
    (paths["server"] / "steamapps" / "appmanifest_339010.acf").write_text('"AppState" { "buildid" "100" }')
    s = client.get("/api/updates").json()
    assert s["installed"]["buildid"] == "100" and s["steamcmd_found"] is False and s["app_id"] == 339010
    assert client.post("/api/updates/check", headers=h).status_code == 400  # verständliche Fehlermeldung
    j = wait_job(client, client.post("/api/updates/install", json={}, headers=h).json())
    assert j["status"] == "failed" and "SteamCMD" in j["error"]


def test_update_flow_with_fake_steamcmd(client, ctx, paths, monkeypatch):
    h = login(client, ctx, "admin")
    (paths["root"] / "steamcmd.sh").write_text("x")
    calls = []

    def fake_run(c, job, validate, logfile):
        calls.append(validate)
        job.progress = 50.0
        logfile.parent.mkdir(parents=True, exist_ok=True)
        logfile.write_text("Update state (0x61) downloading, progress: 50.00\n")
        return 0

    monkeypatch.setattr(updates, "_run_steamcmd", fake_run)
    monkeypatch.setattr(updates, "check_remote", lambda c: {"installed": "1", "remote": "1", "available": False})
    ctx.fake.running = True
    j = wait_job(client, client.post("/api/updates/install", json={"validate_files": True}, headers=h).json())
    assert j["status"] == "done", j
    assert calls == [True] and ctx.fake.running is True  # wieder gestartet, weil er zuvor lief
    assert ("send", "shutdown") in ctx.tmux.calls
    assert any(b["origin"] == "pre-update" for b in client.get("/api/backups").json()["backups"])
    assert client.get("/api/updates").json()["logs"]


def test_player_log_tracking_and_lists(client, ctx, paths):
    h = login(client, ctx, "moderator")
    ctx.fake.running = True
    # Zeilenformat wie im echten Rising-World-Log
    for u, c, n in (("76561198000000001", 0, "Alice"), ("76561198000000002", 1, "Bob")):
        players.process_line(ctx, f"[19:58:03] PlayerAuthRequestReceived ({n}, {u}, 203.0.113.7)")
        players.process_line(ctx, f"[19:58:03] Client {c} ({u}) fully authenticated!")
        players.process_line(ctx, f"19:58:18:494 - PLAYER CONNECT: {n} (ID: {c})")
    players.process_line(ctx, "END STEAM AUTH: 76561198000000002")
    lst = {p["name"]: p for p in client.get("/api/players").json()["players"]}
    assert lst["Alice"]["online"] and not lst["Bob"]["online"] and lst["Bob"]["total_seconds"] >= 0
    r = client.post("/api/players/ban", json={"uid": "76561198000000001", "reason": "test"}, headers=h).json()
    assert r["added"] and r["kicked"] and r["warnings"]
    assert "76561198000000001" in (paths["server"] / "blacklist").read_text()
    assert client.get("/api/players/lists/blacklist").json()["entries"] == ["76561198000000001"]
    assert client.post("/api/players/unban", json={"uid": "76561198000000001"}, headers=h).json()["removed"]
    assert client.post("/api/players/lists/whitelist", json={"entry": "a\nb"}, headers=h).status_code == 400
    assert client.post("/api/players/admin/grant", json={"uid": "76561198000000001"}, headers=h).status_code == 403  # Moderator darf nicht


def test_admin_grant_revoke_and_kick_template(client, ctx, paths):
    h = login(client, ctx, "admin")
    ctx.fake.running = True
    r = client.post("/api/players/admin/grant", json={"uid": "76561198000000009"}, headers=h).json()
    assert r["changed"] and r["restart_required"]
    assert "Server_Admins=76561198000000009" in (paths["server"] / "server.properties").read_text()
    assert client.post("/api/players/admin/revoke", json={"uid": "76561198000000009"}, headers=h).json()["changed"]
    assert client.post("/api/players/admin/grant", json={"uid": "abc"}, headers=h).status_code == 400
    client.post("/api/players/kick", json={"name": "Eve\nshutdown", "reason": "r"}, headers=h)
    assert all("\n" not in c[1] for c in ctx.tmux.calls if c[0] == "send")
    assert client.get("/api/players/groups").json()["supported"] is False


def test_logwatch_ansi_and_levels(ctx):
    assert clean_line("\x1b[31mERROR\x1b[0m boom\r") == "ERROR boom"
    assert level_of("java.lang.Exception: x") == "error" and level_of("WARNING: low") == "warn" and level_of("ok") == "info"
    ctx.console_log().parent.mkdir(parents=True, exist_ok=True)
    ctx.console_log().write_text("alt\n")
    ctx.logwatch.read_new()  # priming
    with open(ctx.console_log(), "a") as f:
        f.write("Dedicated server is ready!\nhalbe zei")
    got = ctx.logwatch.read_new()
    assert [e["text"] for e in got] == ["Dedicated server is ready!"]
    ctx.fake.running = True
    ctx.logwatch.handle(got)
    assert ctx.server.status()["state"] == "online"


def test_console_history_and_logs(client, ctx, paths):
    login(client, ctx, "moderator")
    (paths["server"] / "Logs" / "log1.txt").write_text("zeile1\nzeile2\n")
    assert client.get("/api/console/logs").json()[0]["name"] == "log1.txt"
    assert client.get("/api/console/logs/log1.txt").text.startswith("zeile1")
    assert client.get("/api/console/logs/..%2Fserver.properties").status_code in {400, 404}
    assert client.get("/api/console/logs/log1.txt/download").status_code == 200


def test_plugins(client, ctx, paths):
    import io
    import zipfile

    h = login(client, ctx, "admin")
    pl = client.get("/api/plugins").json()["plugins"]
    assert pl == [{**pl[0], "name": "Hello", "enabled": True, "type": "Java"}]
    assert client.post("/api/plugins/Hello/disable", headers=h).status_code == 200
    assert (paths["server"] / "plugins_disabled" / "Hello").is_dir() and not (paths["server"] / "plugins" / "Hello").exists()
    assert client.post("/api/plugins/Hello/enable", headers=h).status_code == 200
    assert client.get("/api/plugins/Hello/files").json() == ["config.xml"]
    assert client.put("/api/plugins/Hello/file", json={"path": "config.xml", "text": "<n/>"}, headers=h).status_code == 200
    assert client.get("/api/plugins/Hello/file", params={"path": "../../server.properties"}).status_code == 400
    assert client.get("/api/plugins/Hello/file", params={"path": "Hello.jar"}).status_code == 400
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("NewPlug/NewPlug.lua", "print(1)")
    assert client.post("/api/plugins/upload", files={"file": ("NewPlug.zip", buf.getvalue())}, headers=h).json()["name"] == "NewPlug"
    assert client.post("/api/plugins/upload", files={"file": ("NewPlug.zip", buf.getvalue())}, headers=h).status_code == 409
    assert client.delete("/api/plugins/NewPlug", headers=h).status_code == 200
    assert client.post("/api/plugins/..%2Fx/enable", headers=h).status_code in {400, 404}


def test_file_permissions_of_panel_data(ctx):
    import os
    import stat
    if os.name == "nt":
        return
    assert stat.S_IMODE((ctx.env.data_dir / "panel.db").stat().st_mode) == 0o600
    assert stat.S_IMODE(ctx.env.data_dir.stat().st_mode) == 0o700


def test_player_tracking_real_log_lines_and_resync(client, ctx, paths):
    login(client, ctx, "moderator")
    ctx.fake.running = True
    lines = [
        "[19:58:03] ::::SERVER: CLIENT 1 CONNECTED (203.0.113.7)",
        "[19:58:03] PlayerAuthRequestReceived (Alice ᰔᩚ, 76561198000000123, 203.0.113.7)",
        "[19:58:03] Client 1 (76561198000000123) fully authenticated!",
        "19:58:18:494 - PLAYER CONNECT: Aliceᰔᩚ (ID: 1)",
        "[19:58:32] PlayerAuthRequestReceived (Alice ᰔᩚ, 76561198000000123, 203.0.113.7)",  # erneute Auth: bleibt eine Sitzung
        "[19:58:32] Client 1 (76561198000000123) fully authenticated!",
    ]
    for ln in lines:
        players.process_line(ctx, ln)
    lst = client.get("/api/players").json()["players"]
    assert [(p["name"], p["online"]) for p in lst] == [("Aliceᰔᩚ", True)]
    assert players.online_count(ctx) == 1
    players.process_line(ctx, "END STEAM AUTH: 76561198000000123")
    assert players.online_count(ctx) == 0
    # Panel-Neustart bei laufendem Server: Liste wird aus dem aktuellen Spiellog rekonstruiert
    logs = paths["server"] / "Logs"
    logs.mkdir(exist_ok=True)
    (logs / "2026-12-22-21-14-47.log").write_text("\n".join(lines[1:3] + ["noise"]) + "\n", encoding="utf-8")
    ctx.db.execute("DELETE FROM players")
    players._state(ctx)["synced"] = False
    assert players.online_count(ctx) == 1


def test_steam_avatar_proxy_cache_and_fallback(client, ctx, monkeypatch):
    from app.services import avatars

    login(client, ctx, "observer")
    uid = "76561198000000001"
    calls = {"n": 0}
    jpg = b"\xff\xd8\xff\xe0" + b"x" * 50

    def fake_download(u):
        calls["n"] += 1
        return (jpg, "jpg") if u == uid else None

    monkeypatch.setattr(avatars, "download", fake_download)
    r = client.get(f"/api/players/{uid}/avatar")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content == jpg
    assert client.get(f"/api/players/{uid}/avatar").status_code == 200 and calls["n"] == 1  # aus dem Cache
    assert client.get("/api/players/76561198000000002/avatar").status_code == 404  # kein öffentliches Bild
    assert client.get("/api/players/76561198000000002/avatar").status_code == 404 and calls["n"] == 2  # negativ gecacht
    assert client.get("/api/players/abc/avatar").status_code == 404  # ungültige ID wird nie weitergereicht
    assert calls["n"] == 2
    client.cookies.clear()
    assert client.get(f"/api/players/{uid}/avatar").status_code == 401  # nur angemeldet


def test_steam_avatar_parsing_and_host_check(monkeypatch):
    from app.services import avatars

    page = b'<profile><avatarMedium><![CDATA[https://avatars.steamstatic.com/abc_medium.jpg]]></avatarMedium></profile>'
    seen = []

    def fake_get(url, limit):
        seen.append(url)
        return (page, "") if "steamcommunity" in url else (b"\xff\xd8abc", "image/jpeg")

    monkeypatch.setattr(avatars, "_get", fake_get)
    assert avatars.download("76561198000000001") == (b"\xff\xd8abc", "jpg")
    assert seen[1] == "https://avatars.steamstatic.com/abc_medium.jpg"
    evil = page.replace(b"avatars.steamstatic.com", b"evil.example.com")
    monkeypatch.setattr(avatars, "_get", lambda url, limit: (evil, ""))
    assert avatars.download("76561198000000001") is None  # fremder Host wird nicht abgerufen
    assert not avatars._host_ok("http://avatars.steamstatic.com/x.jpg") and not avatars._host_ok("https://steamstatic.com.evil.com/x.jpg")


def test_playtime_from_log_timestamps_and_running_session(client, ctx, paths):
    import datetime
    import time as _t

    login(client, ctx, "moderator")
    ctx.fake.running = True
    logs = paths["server"] / "Logs"
    logs.mkdir(exist_ok=True)
    today = datetime.date.today() - datetime.timedelta(days=1)
    name = f"{today:%Y-%m-%d}-09-00-00.log"
    (logs / name).write_text("\n".join([
        "[09:10:00] PlayerAuthRequestReceived (Anna, 76561198000000002, 1.2.3.4)",
        "[09:10:00] Client 1 (76561198000000002) fully authenticated!",
        "[09:40:00] PlayerAuthRequestReceived (Ben, 76561198000000003, 1.2.3.5)",
        "[09:40:00] Client 2 (76561198000000003) fully authenticated!",
        "[10:10:00] ...",
        "END STEAM AUTH: 76561198000000003",
    ]) + "\n", encoding="utf-8")
    players._state(ctx)["synced"] = False
    lst = {p["name"]: p for p in client.get("/api/players").json()["players"]}
    assert lst["Ben"]["total_seconds"] == 30 * 60 and not lst["Ben"]["online"]  # 09:40 → 10:10
    anna = lst["Anna"]
    assert anna["online"] and anna["connected_seconds"] >= 20 * 3600  # seit gestern 09:10, nicht seit "jetzt"
    assert anna["total_seconds"] >= anna["connected_seconds"] - 5  # laufende Sitzung zählt zur Spielzeit


def test_playtime_sums_all_logs_and_closes_sessions_at_file_end(client, ctx, paths):
    import datetime

    login(client, ctx, "moderator")
    ctx.fake.running = True
    logs = paths["server"] / "Logs"
    logs.mkdir(exist_ok=True)
    d1 = datetime.date.today() - datetime.timedelta(days=2)
    d2 = datetime.date.today() - datetime.timedelta(days=1)
    # Datei 1: Sitzung 1 h mit Austritt, danach Sitzung 30 min, Server endet ohne Austritt
    (logs / f"{d1:%Y-%m-%d}-08-00-00.log").write_text("\n".join([
        "[08:00:00] PlayerAuthRequestReceived (Alice, 76561198000000123, 1.1.1.1)",
        "[08:00:00] Client 0 (76561198000000123) fully authenticated!",
        "[09:00:00] x", "END STEAM AUTH: 76561198000000123",
        "[10:00:00] PlayerAuthRequestReceived (Alice, 76561198000000123, 1.1.1.1)",
        "[10:00:00] Client 0 (76561198000000123) fully authenticated!",
        "[10:30:00] Server beendet",
    ]) + "\n", encoding="utf-8")
    # Datei 2 (aktuell): neue Sitzung läuft
    (logs / f"{d2:%Y-%m-%d}-12-00-00.log").write_text("\n".join([
        "[12:00:00] PlayerAuthRequestReceived (Alice, 76561198000000123, 1.1.1.1)",
        "[12:00:00] Client 0 (76561198000000123) fully authenticated!",
    ]) + "\n", encoding="utf-8")
    players._state(ctx)["synced"] = False
    k = client.get("/api/players").json()["players"][0]
    assert k["online"] and k["connected_seconds"] >= 20 * 3600
    # 1 h + 30 min aus Datei 1 + laufende Sitzung seit gestern 12:00
    assert k["total_seconds"] >= 90 * 60 + k["connected_seconds"] - 5
    # erneuter Abgleich zählt nichts doppelt
    players._state(ctx)["synced"] = False
    k2 = client.get("/api/players").json()["players"][0]
    assert abs(k2["total_seconds"] - k["total_seconds"]) < 10


def test_playtime_from_game_player_db_readonly(client, ctx, paths):
    import sqlite3

    login(client, ctx, "moderator")
    ctx.fake.running = True
    db = paths["server"] / "Worlds" / "TestWorld" / "Player.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE `player` (`id` INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, `uid` VARCHAR(64), `name` VARCHAR(32), `playtime` BIGINT, `firstseen` BIGINT, `lastseen` BIGINT, `permissiongroup` VARCHAR(32))")
    con.executemany("INSERT INTO player(uid,name,playtime,firstseen,lastseen,permissiongroup) VALUES(?,?,?,?,?,?)", [
        ("76561198000000123", "Alice", 81153, 1797624327, 1798043023, ""),
        ("76561198000000456", "Carol", 19353, 1797624358, 1797974231, ""),
    ])
    con.commit()
    con.close()
    before = db.read_bytes()
    players.process_line(ctx, "[10:00:00] PlayerAuthRequestReceived (Alice, 76561198000000123, 1.1.1.1)")
    players.process_line(ctx, "[10:00:00] Client 0 (76561198000000123) fully authenticated!")
    lst = {p["name"]: p for p in client.get("/api/players").json()["players"]}
    assert lst["Alice"]["online"] and 81153 <= lst["Alice"]["total_seconds"] < 81153 + 30 and lst["Alice"]["playtime_source"] == "game"
    assert lst["Carol"]["total_seconds"] == 19353 and not lst["Carol"]["online"]  # bekannter Offline-Spieler aus der Spiel-DB
    assert db.read_bytes() == before  # nur gelesen
    # Funktion abschaltbar → Werte aus den Logs
    ctx.settings.update({"read_game_db": False})
    ctx._gamedb_cache = None
    lst = {p["name"]: p for p in client.get("/api/players").json()["players"]}
    assert lst["Alice"]["playtime_source"] == "log" and "Carol" not in lst
    # defekte/fehlende Datei → kein Fehler, Fallback
    ctx.settings.update({"read_game_db": True})
    db.write_bytes(b"kein sqlite")
    ctx._gamedb_cache = None
    assert client.get("/api/players").status_code == 200
