from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import auth_service
from app.main import create_app

PROPS = """# Rising World - Beispiel
## SERVER ##
Server_Name=Test Server
Server_Port=4255
Server_Admins=
Server_UseBlacklist=False
# eigener Kommentar
Custom_Unknown_Key=abc
Settings_MaxPlayers=16
World_Name=TestWorld
World_GameMode=Survival
RCON_Enabled=False
"""


class FakeProc:
    pid = 4242

    def wait(self, timeout=None): return 0
    def send_signal(self, sig): pass
    def kill(self): pass
    def children(self, recursive=False): return []

    def create_time(self) -> float:
        return time.time() - 1000


class FakeTmux:
    def __init__(self, server: "FakeServer") -> None:
        self.server, self.calls, self.session = server, [], False

    def available(self): return True
    def has_session(self, name): return self.session
    def new_session(self, name, cwd): self.session = True; self.calls.append(("new", name, cwd))
    def pipe_to_file(self, name, path): self.calls.append(("pipe", name))
    def capture(self, name, lines=500): return ""
    def kill_session(self, name): self.session = False

    def send_line(self, name, text):
        self.calls.append(("send", text))
        if text == "shutdown":
            self.server.running = False
        elif text.startswith("cd "):
            self.server.running = True


class FakeServer:
    running = False


@pytest.fixture
def paths(tmp_path: Path):
    server = tmp_path / "server"
    (server / "Worlds" / "TestWorld").mkdir(parents=True)
    (server / "Worlds" / "TestWorld" / "world.db").write_bytes(b"WORLDDATA" * 100)
    (server / "Worlds" / "Other").mkdir()
    (server / "Worlds" / "Other" / "x.db").write_bytes(b"x")
    (server / "server.properties").write_text(PROPS)
    (server / "start.sh").write_text("#!/bin/bash\n")
    (server / "plugins" / "Hello").mkdir(parents=True)
    (server / "plugins" / "Hello" / "Hello.jar").write_bytes(b"jar")
    (server / "plugins" / "Hello" / "config.xml").write_text("<c/>")
    (server / "Logs").mkdir()
    return {"root": tmp_path, "server": server, "backup": tmp_path / "backups", "data": tmp_path / "data"}


@pytest.fixture
def app(paths, monkeypatch):
    monkeypatch.setenv("RWP_DATA_DIR", str(paths["data"]))
    monkeypatch.setenv("RWP_DISABLE_BACKGROUND", "1")
    from app.services.server_control import ServerControl
    monkeypatch.setattr(ServerControl, "WATCH_TICKS", 1)
    monkeypatch.setenv("RWP_FRONTEND_DIR", str(paths["root"] / "nofrontend"))
    app = create_app()
    ctx = app.state.ctx
    fake = FakeServer()
    ctx.tmux = FakeTmux(fake)
    ctx.fake = fake
    ctx.server.find_process = lambda: FakeProc() if fake.running else None  # type: ignore[method-assign]
    ctx.settings.update({
        "server_dir": str(paths["server"]), "backup_dir": str(paths["backup"]), "file_roots": [str(paths["server"])],
        "steamcmd_path": str(paths["root"] / "steamcmd.sh"), "stop_timeout_seconds": 10,
    })
    return app


@pytest.fixture
def ctx(app):
    return app.state.ctx


@pytest.fixture
def client(app):
    with TestClient(app, base_url="http://testserver") as c:
        yield c


PASSWORD = "correct-horse-battery"


def login(client: TestClient, ctx, role: str = "owner", username: str | None = None) -> dict:
    username = username or f"{role}user"
    if not ctx.db.one("SELECT id FROM users WHERE username=?", (username,)):
        auth_service.create_user(ctx, username, PASSWORD, role)
    r = client.post("/api/auth/login", json={"username": username, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"X-CSRF-Token": r.json()["csrf"]}


def wait_job(client: TestClient, job: dict, timeout: float = 20) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        j = client.get(f"/api/jobs/{job['id']}").json()
        if j["status"] in {"done", "failed"}:
            return j
        time.sleep(0.05)
    raise AssertionError("Job-Timeout")
