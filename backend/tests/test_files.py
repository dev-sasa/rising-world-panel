import io
import os
import zipfile

import pytest

from app.paths import PathError, check_name, resolve_within
from tests.conftest import login


def q(root="0", **kw):
    return {"root": root, **kw}


def test_resolve_within_blocks_traversal(tmp_path):
    base = tmp_path / "b"
    base.mkdir()
    for bad in ["../x", "a/../../x", "/etc/passwd", "C:\\Windows", "a\x00b"]:
        with pytest.raises(PathError):
            resolve_within(base, bad)
    assert resolve_within(base, "a/b/c.txt") == (base.resolve() / "a" / "b" / "c.txt")


def test_check_name():
    for bad in ["../x", "a/b", "", ".hidden", "a..b", "x" * 80, "end."]:
        with pytest.raises(PathError):
            check_name(bad)
    assert check_name("My World_1.0") == "My World_1.0"


def test_api_traversal_rejected(client, ctx):
    h = login(client, ctx, "admin")
    assert client.get("/api/files/list", params=q(path="..")).status_code == 400
    assert client.get("/api/files/read", params=q(path="../../etc/passwd")).status_code == 400
    assert client.get("/api/files/read", params=q(path="/etc/passwd")).status_code == 400
    assert client.get("/api/files/list", params={"root": "9", "path": ""}).status_code == 404  # nicht freigegebene Wurzel
    assert client.post("/api/files/delete", json=q(path=""), headers=h).status_code == 400  # Wurzel unantastbar


def test_list_read_write_edit(client, ctx):
    h = login(client, ctx, "admin")
    lst = client.get("/api/files/list", params=q(path="")).json()
    assert {"server.properties", "Worlds"} <= {i["name"] for i in lst["items"]}
    assert client.put("/api/files/write", json=q(path="notes.txt", text="hallo"), headers=h).status_code == 200
    assert client.get("/api/files/read", params=q(path="notes.txt")).json()["text"] == "hallo"
    assert client.post("/api/files/rename", json=q(path="notes.txt", new_name="n2.txt"), headers=h).status_code == 200
    assert client.post("/api/files/mkdir", json=q(path="", name="sub"), headers=h).status_code == 200
    assert client.post("/api/files/delete", json=q(path="n2.txt"), headers=h).status_code == 200


def test_symlink_escape_blocked(client, ctx, paths):
    outside = paths["root"] / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("geheim")
    link = paths["server"] / "lnk"
    try:
        os.symlink(outside, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks nicht verfügbar")
    h = login(client, ctx, "admin")
    assert client.get("/api/files/read", params=q(path="lnk/secret.txt")).status_code == 400
    assert client.get("/api/files/list", params=q(path="lnk")).status_code == 400
    assert client.put("/api/files/write", json=q(path="lnk/new.txt", text="x"), headers=h).status_code == 400
    # Löschen entfernt nur den Link, nie das Ziel
    assert client.post("/api/files/delete", json=q(path="lnk"), headers=h).status_code == 200
    assert (outside / "secret.txt").exists() and not link.exists()


def _zip(entries: dict[str, bytes], symlink: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for n, d in entries.items():
            zf.writestr(n, d)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = (0o120777 << 16)
            zf.writestr(info, "/etc/passwd")
    return buf.getvalue()


def test_zip_slip_rejected_on_unzip(client, ctx, paths):
    h = login(client, ctx, "admin")
    (paths["server"] / "evil.zip").write_bytes(_zip({"../../pwned.txt": b"x"}))
    r = client.post("/api/files/unzip", json=q(path="evil.zip"), headers=h)
    assert r.status_code == 400
    assert not (paths["root"] / "pwned.txt").exists() and not (paths["server"].parent / "pwned.txt").exists()
    assert not (paths["server"] / "evil").exists()  # halb entpackter Zielordner wird entfernt


def test_zip_symlink_and_absolute_rejected(client, ctx, paths):
    h = login(client, ctx, "admin")
    (paths["server"] / "l.zip").write_bytes(_zip({"ok.txt": b"1"}, symlink="link"))
    assert client.post("/api/files/unzip", json=q(path="l.zip"), headers=h).status_code == 400
    (paths["server"] / "a.zip").write_bytes(_zip({"/abs.txt": b"1"}))
    assert client.post("/api/files/unzip", json=q(path="a.zip"), headers=h).status_code == 400


def test_zip_roundtrip(client, ctx, paths):
    h = login(client, ctx, "admin")
    r = client.post("/api/files/zip", json=q(path="", names=["Worlds"], archive="w.zip"), headers=h)
    assert r.status_code == 200
    assert client.post("/api/files/unzip", json=q(path="w.zip"), headers=h).status_code == 200
    assert (paths["server"] / "w" / "Worlds" / "TestWorld" / "world.db").exists()


def test_upload_download(client, ctx, paths):
    h = login(client, ctx, "admin")
    r = client.post("/api/files/upload", data={"root": "0", "path": ""}, files={"file": ("up.txt", b"data")}, headers=h)
    assert r.status_code == 200
    assert client.get("/api/files/download", params=q(path="up.txt")).content == b"data"
    r = client.post("/api/files/upload", data={"root": "0", "path": ""}, files={"file": ("../x.txt", b"d")}, headers=h)
    assert not (paths["root"] / "x.txt").exists()


def test_panel_data_dir_never_shared(client, ctx, paths):
    ctx.settings.update({"file_roots": [str(paths["data"]), str(paths["server"])]})
    login(client, ctx, "admin")
    names = [r["path"] for r in client.get("/api/files/roots").json()]
    assert str(paths["data"].resolve()) not in names
