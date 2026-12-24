import dataclasses
from urllib.parse import parse_qs, urlparse

import pytest

from app.routers import discord_auth
from app.services import discord
from tests.conftest import PASSWORD, login


@pytest.fixture
def dctx(ctx, monkeypatch):
    ctx.env = dataclasses.replace(ctx.env, discord_client_id="123", discord_client_secret="sek", public_url="https://panel.example.com")
    calls = {}

    def fake_fetch(cid, secret, code, redirect):
        calls["args"] = (cid, secret, code, redirect)
        if code == "bad":
            raise discord.DiscordError("kaputt")
        return {"id": calls.get("uid", "111222333444555666"), "name": "Tester"}

    monkeypatch.setattr(discord_auth.discord, "fetch_user", fake_fetch)
    ctx.calls = calls
    return ctx


def start(client, path="/api/auth/discord/login"):
    r = client.get(path, follow_redirects=False)
    assert r.status_code == 302
    loc = urlparse(r.headers["location"])
    q = parse_qs(loc.query)
    return r, loc, q


def test_not_configured(client):
    assert client.get("/api/auth/config").json() == {"discord": False}
    assert client.get("/api/auth/discord/login", follow_redirects=False).status_code == 404


def test_authorize_url_and_state_cookie(client, dctx):
    assert client.get("/api/auth/config").json() == {"discord": True}
    r, loc, q = start(client)
    assert loc.netloc == "discord.com" and q["client_id"] == ["123"] and q["scope"] == ["identify"]
    assert q["redirect_uri"] == ["https://panel.example.com/api/auth/discord/callback"]
    assert "samesite=lax" in r.headers["set-cookie"].lower() and "httponly" in r.headers["set-cookie"].lower()


def test_callback_rejects_bad_or_missing_state(client, dctx):
    r, _, q = start(client)
    state = q["state"][0]
    assert "discord=state" in client.get("/api/auth/discord/callback", params={"code": "c", "state": "falsch"}).text
    client.cookies.clear()  # Cookie fehlt → abgelehnt (CSRF/Login-Fixation)
    assert "discord=state" in client.get("/api/auth/discord/callback", params={"code": "c", "state": state}).text
    assert not client.cookies.get("rwp_session")


def test_unlinked_discord_account_cannot_login(client, dctx):
    _, _, q = start(client)
    t = client.get("/api/auth/discord/callback", params={"code": "c", "state": q["state"][0]}).text
    assert "discord=unlinked" in t and not client.cookies.get("rwp_session")
    assert client.get("/api/auth/me").status_code == 401
    assert not dctx.db.query("SELECT * FROM users")  # kein Konto wurde automatisch angelegt


def test_link_then_login_with_discord(client, dctx):
    login(client, dctx, "moderator", "modi")
    _, _, q = start(client, "/api/auth/discord/link")
    t = client.get("/api/auth/discord/callback", params={"code": "c", "state": q["state"][0]}).text
    assert "discord=linked" in t
    me = client.get("/api/auth/me").json()
    assert me["discord_name"] == "Tester" and me["discord_available"] is True
    # state ist einmalig verwendbar
    assert "discord=state" in client.get("/api/auth/discord/callback", params={"code": "c", "state": q["state"][0]}).text

    client.cookies.clear()
    _, _, q = start(client)
    r = client.get("/api/auth/discord/callback", params={"code": "c", "state": q["state"][0]})
    assert r.status_code == 200 and "discord=ok" in r.text and 'http-equiv="refresh"' in r.text
    me = client.get("/api/auth/me").json()
    assert me["username"] == "modi" and me["role"] == "moderator"  # Rechte = die des verknüpften Kontos
    assert dctx.calls["args"][3] == "https://panel.example.com/api/auth/discord/callback"


def test_same_discord_cannot_link_to_two_accounts(client, dctx):
    login(client, dctx, "admin", "user_a1")
    _, _, q = start(client, "/api/auth/discord/link")
    client.get("/api/auth/discord/callback", params={"code": "c", "state": q["state"][0]})
    client.cookies.clear()
    login(client, dctx, "observer", "user_a2")
    _, _, q = start(client, "/api/auth/discord/link")
    assert "discord=conflict" in client.get("/api/auth/discord/callback", params={"code": "c", "state": q["state"][0]}).text


def test_disabled_user_blocked_and_error_paths(client, dctx):
    h = login(client, dctx, "owner", "boss")
    login(client, dctx, "observer", "obs")
    _, _, q = start(client, "/api/auth/discord/link")
    client.get("/api/auth/discord/callback", params={"code": "c", "state": q["state"][0]})
    client.cookies.clear()
    h = login(client, dctx, "owner", "boss")
    uid = dctx.db.one("SELECT id FROM users WHERE username='obs'")["id"]
    assert client.patch(f"/api/users/{uid}", json={"disabled": True}, headers=h).status_code == 200
    client.cookies.clear()
    _, _, q = start(client)
    assert "discord=disabled" in client.get("/api/auth/discord/callback", params={"code": "c", "state": q["state"][0]}).text
    _, _, q = start(client)
    assert "discord=failed" in client.get("/api/auth/discord/callback", params={"code": "bad", "state": q["state"][0]}).text
    _, _, q = start(client)
    assert "discord=cancelled" in client.get("/api/auth/discord/callback", params={"error": "access_denied", "state": q["state"][0]}).text
    assert not client.cookies.get("rwp_session")


def test_unlink(client, dctx):
    h = login(client, dctx, "admin", "user_a3")
    _, _, q = start(client, "/api/auth/discord/link")
    client.get("/api/auth/discord/callback", params={"code": "c", "state": q["state"][0]})
    assert client.post("/api/auth/discord/unlink").status_code == 403  # CSRF-Schutz
    assert client.post("/api/auth/discord/unlink", headers=h).status_code == 200
    assert client.get("/api/auth/me").json()["discord_name"] is None


def test_link_requires_login(client, dctx):
    assert client.get("/api/auth/discord/link", follow_redirects=False).status_code == 401


def test_password_login_still_works(client, dctx):
    login(client, dctx, "owner", "pwuser")
    client.cookies.clear()
    assert client.post("/api/auth/login", json={"username": "pwuser", "password": PASSWORD}).status_code == 200


PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 32
HASH = "a" * 32


def _link(client, dctx, user="modi", role="moderator", extra=None):
    h = login(client, dctx, role, user)
    _, _, q = start(client, "/api/auth/discord/link")
    assert "discord=linked" in client.get("/api/auth/discord/callback", params={"code": "c", "state": q["state"][0]}).text
    return h


def test_avatar_is_stored_locally_and_served(client, dctx, monkeypatch):
    orig = discord_auth.discord.fetch_user
    monkeypatch.setattr(discord_auth.discord, "fetch_user", lambda *a: {**orig(*a), "avatar": HASH})
    monkeypatch.setattr(discord_auth.discord, "download_avatar", lambda uid, h: PNG if h == HASH else None)
    _link(client, dctx)
    me = client.get("/api/auth/me").json()
    assert me["avatar"] == HASH
    r = client.get("/api/auth/avatar")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content == PNG
    assert "private" in r.headers["cache-control"]


def test_avatar_requires_login_and_missing_is_404(client, dctx):
    assert client.get("/api/auth/avatar").status_code == 401
    _link(client, dctx)  # Discord liefert hier kein Bild
    assert client.get("/api/auth/me").json()["avatar"] is None
    assert client.get("/api/auth/avatar").status_code == 404


def test_avatar_download_failure_does_not_break_login(client, dctx, monkeypatch):
    orig = discord_auth.discord.fetch_user
    monkeypatch.setattr(discord_auth.discord, "fetch_user", lambda *a: {**orig(*a), "avatar": HASH})
    monkeypatch.setattr(discord_auth.discord, "download_avatar", lambda uid, h: None)
    _link(client, dctx)
    client.cookies.clear()
    _, _, q = start(client)
    assert "discord=ok" in client.get("/api/auth/discord/callback", params={"code": "c", "state": q["state"][0]}).text
    assert client.get("/api/auth/me").json()["avatar"] is None


def test_unlink_removes_avatar(client, dctx, monkeypatch):
    orig = discord_auth.discord.fetch_user
    monkeypatch.setattr(discord_auth.discord, "fetch_user", lambda *a: {**orig(*a), "avatar": HASH})
    monkeypatch.setattr(discord_auth.discord, "download_avatar", lambda uid, h: PNG)
    h = _link(client, dctx, "admin_a", "admin")
    assert client.get("/api/auth/avatar").status_code == 200
    assert client.post("/api/auth/discord/unlink", headers=h).status_code == 200
    assert client.get("/api/auth/avatar").status_code == 404
    assert client.get("/api/auth/me").json()["avatar"] is None


def test_download_avatar_validates_input(monkeypatch):
    import io

    assert discord.download_avatar("abc", HASH) is None  # keine gültige ID
    assert discord.download_avatar("123", "../../etc/passwd") is None  # kein gültiger Hash
    assert discord.download_avatar("123", "") is None

    class Resp(io.BytesIO):
        def __init__(self, data, url):
            super().__init__(data)
            self._url = url

        def geturl(self):
            return self._url

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(data, url="https://cdn.discordapp.com/avatars/123/x.png"):
        monkeypatch.setattr(discord.urllib.request, "urlopen", lambda req, timeout=0: Resp(data, url))

    fake(PNG)
    assert discord.download_avatar("123", HASH) == PNG
    fake(b"GIF89a....")  # kein PNG
    assert discord.download_avatar("123", HASH) is None
    fake(PNG, "https://evil.example/x.png")  # Weiterleitung auf fremden Host
    assert discord.download_avatar("123", HASH) is None
    fake(b"\x89PNG\r\n\x1a\n" + b"x" * (discord.AVATAR_MAX_BYTES + 10))  # zu groß
    assert discord.download_avatar("123", HASH) is None


def test_password_login_response_contains_avatar(client, dctx, monkeypatch):
    orig = discord_auth.discord.fetch_user
    monkeypatch.setattr(discord_auth.discord, "fetch_user", lambda *a: {**orig(*a), "avatar": HASH})
    monkeypatch.setattr(discord_auth.discord, "download_avatar", lambda uid, h: PNG)
    _link(client, dctx)
    client.cookies.clear()
    r = client.post("/api/auth/login", json={"username": "modi", "password": PASSWORD})
    assert r.status_code == 200 and r.json()["avatar"] == HASH and r.json()["discord_available"] is True
