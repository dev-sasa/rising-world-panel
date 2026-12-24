import pytest

from app.services.properties import Props
from tests.conftest import PROPS, login, wait_job


def test_properties_preserve_comments_unknown_and_crlf():
    p = Props(PROPS.replace("\n", "\r\n"))
    p.set("Server_Name", "Neu")
    p.set("Brand_New", "1")
    out = p.text()
    assert "# eigener Kommentar" in out and "Custom_Unknown_Key=abc" in out
    assert "Server_Name=Neu" in out and out.endswith("Brand_New=1\r\n") and "\r\n" in out and "\n" not in out.replace("\r\n", "")
    with pytest.raises(ValueError):
        p.set("Server_Name", "a\nb")


def test_config_get_put_backup_restart_flag(client, ctx, paths):
    h = login(client, ctx, "admin")
    cfg = client.get("/api/config").json()
    assert any(f["key"] == "Server_Name" and f["value"] == "Test Server" for f in cfg["fields"])
    assert cfg["unknown"] == [{"key": "Custom_Unknown_Key", "value": "abc"}]
    r = client.put("/api/config", json={"values": {"Server_Name": "Anders", "Settings_MaxPlayers": "32"}}, headers=h).json()
    assert set(r["changed"]) == {"Server_Name", "Settings_MaxPlayers"} and r["restart_required"] is False and r["backup"]
    text = (paths["server"] / "server.properties").read_text()
    assert "Server_Name=Anders" in text and "# eigener Kommentar" in text and "Custom_Unknown_Key=abc" in text
    assert (paths["data"] / "config-backups" / r["backup"]).read_text() == PROPS
    ctx.fake.running = True
    r = client.put("/api/config", json={"values": {"Server_Name": "Drei"}}, headers=h).json()
    assert r["restart_required"] is True


def test_config_validation(client, ctx):
    h = login(client, ctx, "admin")
    for bad in ({"Settings_MaxPlayers": "abc"}, {"Server_Port": "70000"}, {"Settings_PvP": "vielleicht"}, {"Unbekannt_X": "1"},
                {"Server_Name": "a\nb"}, {"RCON_Password": "123"}):
        assert client.put("/api/config", json={"values": bad}, headers=h).status_code == 400, bad


def test_config_raw_and_restore(client, ctx, paths):
    h = login(client, ctx, "admin")
    raw = client.get("/api/config/raw").json()["text"]
    assert client.put("/api/config/raw", json={"text": raw + "Extra_Key=1\n"}, headers=h).status_code == 200
    assert "Extra_Key=1" in (paths["server"] / "server.properties").read_text()
    baks = client.get("/api/config/backups").json()
    assert baks and client.post("/api/config/restore", json={"name": baks[0]["name"]}, headers=h).status_code == 200
    assert "Extra_Key" not in (paths["server"] / "server.properties").read_text()
    assert client.post("/api/config/restore", json={"name": "../../etc/passwd"}, headers=h).status_code == 404


def test_start_builds_safe_tmux_command_and_blocks_double_start(client, ctx, paths):
    h = login(client, ctx, "admin")
    job = client.post("/api/server/start", headers=h).json()
    assert wait_job(client, job)["status"] == "done"
    sends = [c[1] for c in ctx.tmux.calls if c[0] == "send"]
    assert sends and sends[0].startswith("cd ") and "LD_LIBRARY_PATH=" in sends[0] and "start.sh" in sends[0]
    assert ctx.settings.get_state("desired_running") is True
    assert client.post("/api/server/start", headers=h).status_code == 409  # Mehrfachstart verhindert
    assert client.get("/api/server/status").json()["pid"] == 4242


def test_start_refused_when_process_exists_even_if_race(ctx):
    ctx.fake.running = True
    import asyncio

    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        asyncio.run(ctx.server.start())
    assert e.value.status_code == 409


def test_stop_uses_shutdown_command(client, ctx):
    h = login(client, ctx, "admin")
    ctx.fake.running = True
    job = client.post("/api/server/stop", headers=h).json()
    assert wait_job(client, job)["status"] == "done"
    assert ("send", "shutdown") in ctx.tmux.calls and ctx.fake.running is False
    assert ctx.settings.get_state("desired_running") is False


def test_console_command_validation(client, ctx):
    h = login(client, ctx, "admin")
    ctx.fake.running = True
    assert client.post("/api/console/command", json={"command": "say hallo"}, headers=h).status_code == 200
    assert ("send", "say hallo") in ctx.tmux.calls
    for bad in ["say a\nshutdown", "", "   ", "x" * 700, "a\x00b", "a\rb"]:
        assert client.post("/api/console/command", json={"command": bad}, headers=h).status_code in {400, 422}, repr(bad)


def test_command_requires_running_server(client, ctx):
    h = login(client, ctx, "admin")
    assert client.post("/api/console/command", json={"command": "say x"}, headers=h).status_code == 409


def test_moderator_limited_commands(client, ctx):
    ctx.fake.running = True
    h = login(client, ctx, "moderator")
    assert client.post("/api/console/command", json={"command": "say hi"}, headers=h).status_code == 200
    assert client.post("/api/console/command", json={"command": "shutdown"}, headers=h).status_code == 403
    assert client.post("/api/console/command", json={"command": "restart"}, headers=h).status_code == 403


def test_no_shell_endpoint_exists(client, ctx):
    h = login(client, ctx, "owner")
    for path in ("/api/shell", "/api/exec", "/api/terminal", "/api/console/exec"):
        assert client.post(path, json={"command": "id"}, headers=h).status_code in {404, 405}


def test_watchdog_restarts_after_crash_with_limit(ctx):
    import asyncio

    ctx.settings.set_state("desired_running", True)
    msg = asyncio.run(ctx.server.watchdog_tick())
    assert msg and "neu gestartet" in msg and ctx.fake.running
    ctx.fake.running = False
    asyncio.run(ctx.server.watchdog_tick()); ctx.fake.running = False
    asyncio.run(ctx.server.watchdog_tick()); ctx.fake.running = False
    assert "aufgegeben" in asyncio.run(ctx.server.watchdog_tick())
    ctx.settings.set_state("desired_running", False)
    assert asyncio.run(ctx.server.watchdog_tick()) is None  # absichtlicher Stopp ≠ Absturz


def test_unreachable_game_server_dashboard(client, ctx, paths):
    login(client, ctx, "observer")
    d = client.get("/api/dashboard").json()
    assert d["status"]["state"] == "offline" and d["server"]["name"] == "Test Server" and d["server"]["max_players"] == 16
    assert d["players_online"] == 0 and d["system"]["disk"]["total"] > 0


def test_settings_validation(client, ctx):
    h = login(client, ctx, "owner")
    assert client.put("/api/settings", json={"values": {"game_port": 99999}}, headers=h).status_code == 400
    assert client.put("/api/settings", json={"values": {"server_dir": "relativ"}}, headers=h).status_code == 400
    assert client.put("/api/settings", json={"values": {"timezone": "Mars/Base"}}, headers=h).status_code == 400
    assert client.put("/api/settings", json={"values": {"tmux_session": "a b;rm"}}, headers=h).status_code == 400
    assert client.put("/api/settings", json={"values": {"unknown": 1}}, headers=h).status_code == 400
    assert client.put("/api/settings", json={"values": {"game_port": 4300}}, headers=h).status_code == 200
    assert client.get("/api/audit").json()["items"]


def test_start_reports_immediate_crash_and_retries_port_in_use(client, ctx, monkeypatch):
    """Beendet sich der Server direkt nach dem Start, wird der Fehler aus der Konsole gemeldet (statt still 'aus' zu bleiben)."""
    import asyncio

    from fastapi import HTTPException

    from app.services.server_control import ServerControl

    calls = {"n": 0, "fresh": False}

    def fake_start(self):
        calls["n"] += 1
        calls["fresh"] = True

    def fake_find():  # Prozess erscheint nach jedem Start einmal, ist dann sofort wieder weg (Absturz)
        if calls["fresh"]:
            calls["fresh"] = False
            return object()
        return None

    monkeypatch.setattr(ServerControl, "_start_blocking", fake_start)
    monkeypatch.setattr(ctx.server, "find_process", fake_find)  # conftest überschreibt find_process auf der Instanz
    monkeypatch.setattr(ServerControl, "_console_since", lambda self, off: "[ERROR] SocketException: Address already in use")
    real_sleep = asyncio.sleep

    async def fast_sleep(_):
        await real_sleep(0)

    monkeypatch.setattr("app.services.server_control.asyncio.sleep", fast_sleep)
    monkeypatch.setattr(ServerControl, "_ports_busy", lambda self: False)
    logs: list[str] = []
    with __import__("pytest").raises(HTTPException) as exc:
        asyncio.run(ctx.server.start(logs.append))
    assert exc.value.status_code == 500 and "Address already in use" in exc.value.detail
    assert calls["n"] == 3 and any("Port ist noch belegt" in m for m in logs)
