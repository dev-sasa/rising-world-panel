import io
import tarfile
import time
import zipfile

from app.services import backups
from tests.conftest import login, wait_job


def _world_zip(name="Imported", extra=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(f"{name}/world.db", b"BUILDINGS" * 50)
        zf.writestr(f"{name}/Players/76561198000000001.dat", b"player")
        for k, v in (extra or {}).items():
            zf.writestr(k, v)
    return buf.getvalue()


def test_list_and_active(client, ctx):
    login(client, ctx, "admin")
    d = client.get("/api/worlds").json()
    assert d["active"] == "TestWorld"
    w = {x["name"]: x for x in d["worlds"]}
    assert w["TestWorld"]["active"] and w["TestWorld"]["size"] > 0 and not w["Other"]["active"]


def test_active_world_protected(client, ctx, paths):
    h = login(client, ctx, "admin")
    assert client.request("DELETE", "/api/worlds/TestWorld", json={"confirm": "TestWorld"}, headers=h).status_code == 409
    assert client.post("/api/worlds/TestWorld/rename", json={"new_name": "X"}, headers=h).status_code == 409
    ctx.fake.running = True
    assert client.post("/api/worlds/TestWorld/copy", json={"new_name": "Cp"}, headers=h).json()
    assert client.get("/api/worlds/TestWorld/export").status_code == 409
    assert (paths["server"] / "Worlds" / "TestWorld" / "world.db").exists()


def test_delete_needs_confirmation_and_goes_to_trash(client, ctx, paths):
    h = login(client, ctx, "admin")
    assert client.request("DELETE", "/api/worlds/Other", json={"confirm": "nein"}, headers=h).status_code == 400
    r = client.request("DELETE", "/api/worlds/Other", json={"confirm": "Other"}, headers=h)
    assert r.status_code == 200 and not (paths["server"] / "Worlds" / "Other").exists()
    assert any((paths["backup"] / "trash").iterdir())


def test_rename_copy_activate_export(client, ctx, paths):
    h = login(client, ctx, "admin")
    assert client.post("/api/worlds/Other/rename", json={"new_name": "Renamed"}, headers=h).status_code == 200
    assert client.post("/api/worlds/Renamed/rename", json={"new_name": "../evil"}, headers=h).status_code == 400
    j = client.post("/api/worlds/TestWorld/copy", json={"new_name": "Copy1"}, headers=h).json()
    assert wait_job(client, j)["status"] == "done" and (paths["server"] / "Worlds" / "Copy1" / "world.db").exists()
    r = client.post("/api/worlds/Copy1/activate", headers=h).json()
    assert r["restart_required"] is False and "World_Name=Copy1" in (paths["server"] / "server.properties").read_text()
    z = client.get("/api/worlds/Copy1/export")
    assert z.status_code == 200 and "Copy1/world.db" in zipfile.ZipFile(io.BytesIO(z.content)).namelist()


def test_create_world_sets_properties(client, ctx, paths):
    h = login(client, ctx, "admin")
    r = client.post("/api/worlds", json={"name": "Neu", "game_mode": "Creative", "seed": "42"}, headers=h)
    assert r.status_code == 200
    t = (paths["server"] / "server.properties").read_text()
    assert "World_Name=Neu" in t and "World_GameMode=Creative" in t and "World_Seed=42" in t
    ctx.fake.running = True
    assert client.post("/api/worlds", json={"name": "Neu2", "game_mode": "Survival"}, headers=h).status_code == 409


def test_import_preserves_everything(client, ctx, paths):
    h = login(client, ctx, "admin")
    r = client.post("/api/worlds/import", files={"file": ("save.zip", _world_zip())}, data={"name": ""}, headers=h)
    j = wait_job(client, r.json())
    assert j["status"] == "done", j
    base = paths["server"] / "Worlds" / "Imported"
    assert (base / "world.db").read_bytes() == b"BUILDINGS" * 50 and (base / "Players" / "76561198000000001.dat").exists()
    r = client.post("/api/worlds/import", files={"file": ("save.zip", _world_zip())}, data={"name": ""}, headers=h)
    assert wait_job(client, r.json())["status"] == "failed"  # existierende Welt wird nie überschrieben


def test_import_rejects_malicious(client, ctx, paths):
    h = login(client, ctx, "admin")
    r = client.post("/api/worlds/import", files={"file": ("e.zip", _world_zip(extra={"../../evil.txt": b"x"}))}, data={"name": "Evil"}, headers=h)
    assert wait_job(client, r.json())["status"] == "failed"
    assert not (paths["root"] / "evil.txt").exists() and not (paths["server"] / "Worlds" / "Evil").exists()
    r = client.post("/api/worlds/import", files={"file": ("n.zip", b"kein zip")}, data={"name": "N"}, headers=h)
    assert wait_job(client, r.json())["status"] == "failed"


def _backup(client, h, **body):
    j = wait_job(client, client.post("/api/backups", json=body or {"kind": "full"}, headers=h).json())
    assert j["status"] == "done", j
    return j["result"]


def test_backup_verify_and_download(client, ctx, paths):
    h = login(client, ctx, "admin")
    res = _backup(client, h)
    assert (paths["backup"] / res["filename"]).exists()
    assert client.post(f"/api/backups/{res['id']}/verify", headers=h).json()["ok"] is True
    data = client.get(f"/api/backups/{res['id']}/download").content
    names = tarfile.open(fileobj=io.BytesIO(data)).getnames()
    assert "world/TestWorld/world.db" in names and "config/server.properties" in names and "manifest.json" in names
    assert any(n.startswith("plugins/Hello") for n in names)
    lst = client.get("/api/backups").json()["backups"]
    assert lst[0]["size"] > 0 and lst[0]["created_at"]


def test_backup_integrity_detects_tampering(client, ctx, paths):
    h = login(client, ctx, "admin")
    res = _backup(client, h)
    f = paths["backup"] / res["filename"]
    raw = bytearray(f.read_bytes())
    raw[len(raw) // 2] ^= 0xFF
    f.write_bytes(bytes(raw))
    assert client.post(f"/api/backups/{res['id']}/verify", headers=h).json()["ok"] is False
    r = client.post(f"/api/backups/{res['id']}/restore", json={"confirm": True}, headers=h)
    assert wait_job(client, r.json())["status"] == "failed"
    assert (paths["server"] / "Worlds" / "TestWorld" / "world.db").read_bytes() == b"WORLDDATA" * 100  # unverändert


def test_backup_stops_and_restarts_running_server(client, ctx):
    h = login(client, ctx, "admin")
    ctx.fake.running = True
    j = wait_job(client, client.post("/api/backups", json={"kind": "world"}, headers=h).json())
    assert j["status"] == "done"
    assert ("send", "shutdown") in ctx.tmux.calls and ctx.fake.running is True  # wieder gestartet
    assert any("Stoppe Server" in line for line in j["log"])


def test_backup_skip_mode(client, ctx):
    h = login(client, ctx, "admin")
    ctx.settings.update({"backup_mode": "skip"})
    ctx.fake.running = True
    j = wait_job(client, client.post("/api/backups", json={"kind": "world"}, headers=h).json())
    assert j["status"] == "failed" and ctx.fake.running is True


def test_restore_creates_safety_backup_and_restores(client, ctx, paths):
    h = login(client, ctx, "admin")
    res = _backup(client, h)
    world_db = paths["server"] / "Worlds" / "TestWorld" / "world.db"
    world_db.write_bytes(b"CORRUPTED")
    ctx.fake.running = True
    r = client.post(f"/api/backups/{res['id']}/restore", json={"confirm": True, "world": True, "config": True}, headers=h)
    j = wait_job(client, r.json())
    assert j["status"] == "done", j
    assert world_db.read_bytes() == b"WORLDDATA" * 100
    assert ("send", "shutdown") in ctx.tmux.calls and ctx.fake.running is True
    origins = [b["origin"] for b in client.get("/api/backups").json()["backups"]]
    assert "pre-restore" in origins
    safety = next(b for b in client.get("/api/backups").json()["backups"] if b["origin"] == "pre-restore")
    names = tarfile.open(paths["backup"] / safety["filename"]).getnames()
    assert "world/TestWorld/world.db" in names
    assert client.post(f"/api/backups/{res['id']}/restore", json={"confirm": False}, headers=h).status_code == 400


def test_restore_rejects_malicious_archive(ctx, paths):
    evil = paths["backup"] / "evil.tar.gz"
    paths["backup"].mkdir(exist_ok=True)
    with tarfile.open(evil, "w:gz") as tf:
        data = b"{}"
        mi = tarfile.TarInfo("manifest.json"); mi.size = len(data); tf.addfile(mi, io.BytesIO(data))
        ti = tarfile.TarInfo("world/../../../pwn.txt"); ti.size = 1; tf.addfile(ti, io.BytesIO(b"x"))
    import tempfile
    from pathlib import Path

    import pytest

    from app.paths import PathError
    from app.services import fsutil
    with tarfile.open(evil) as tf, pytest.raises(PathError):
        fsutil.safe_extract_tar(tf, Path(tempfile.mkdtemp()), backups.PREFIXES, 10**6)
    with tarfile.open(evil, "w:gz") as tf:
        li = tarfile.TarInfo("world/link"); li.type = tarfile.SYMTYPE; li.linkname = "/etc/passwd"; tf.addfile(li)
    with tarfile.open(evil) as tf, pytest.raises(PathError):
        fsutil.safe_extract_tar(tf, Path(tempfile.mkdtemp()), backups.PREFIXES, 10**6)


def test_retention_only_removes_automatic(client, ctx, paths):
    h = login(client, ctx, "admin")
    ctx.settings.update({"backup_keep_count": 2, "backup_keep_days": 0})
    for _ in range(2):
        _backup(client, h)
        time.sleep(1.1)
    for i in range(4):
        j = wait_job(client, ctx.run_job("backup", "auto", "t", lambda job: backups.create_backup(ctx, job, origin="auto", kind="config")).to_dict()) \
            if False else None
    import asyncio

    async def mk():
        for _ in range(4):
            job = ctx.jobs.create("backup", "auto", "t")
            await backups.create_backup(ctx, job, origin="auto", kind="config")
            await asyncio.sleep(1.05)
    asyncio.run(mk())
    rows = ctx.db.query("SELECT origin FROM backups")
    assert sum(r["origin"] == "auto" for r in rows) == 2 and sum(r["origin"] == "manual" for r in rows) == 2


def test_separate_backup_dir_configurable(client, ctx, paths, tmp_path):
    h = login(client, ctx, "admin")
    other = tmp_path / "elsewhere"
    ctx.settings.update({"backup_dir": str(other)})
    res = _backup(client, h)
    assert (other / res["filename"]).exists()
