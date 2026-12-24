import pytest
from starlette.websockets import WebSocketDisconnect

from app import security
from tests.conftest import PASSWORD, login


def test_argon2id_and_policy():
    h = security.hash_password(PASSWORD)
    assert h.startswith("$argon2id$")
    assert security.verify_password(h, PASSWORD)
    assert not security.verify_password(h, "wrong")
    with pytest.raises(ValueError):
        security.check_password_policy("short")
    with pytest.raises(ValueError):
        security.check_password_policy("aaaaaaaaaaaaaaaa")


def test_totp_rfc6238_vector():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert security.totp_at(secret, 59) == "287082"
    assert security.verify_totp(secret, "287082", for_time=59)
    assert not security.verify_totp(secret, "000000", for_time=59)


def test_no_default_users(client):
    assert client.post("/api/auth/login", json={"username": "admin", "password": "admin"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "owner", "password": "changeme"}).status_code == 401


def test_requires_login(client):
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/server/status").status_code == 401


def test_login_logout_and_cookie_flags(client, ctx):
    login(client, ctx)
    cookie = client.cookies.get("rwp_session")
    assert cookie
    assert client.get("/api/auth/me").json()["role"] == "owner"
    h = {"X-CSRF-Token": client.get("/api/auth/me").json()["csrf"]}
    assert client.post("/api/auth/logout", headers=h).status_code == 200
    client.cookies.set("rwp_session", cookie)
    assert client.get("/api/auth/me").status_code == 401  # Sitzung serverseitig ungültig


def test_csrf_enforced(client, ctx):
    login(client, ctx)
    assert client.post("/api/console/command", json={"command": "say hi"}).status_code == 403
    assert client.post("/api/console/command", json={"command": "say hi"}, headers={"X-CSRF-Token": "falsch"}).status_code == 403


def test_origin_check(client, ctx):
    h = login(client, ctx)
    r = client.post("/api/console/command", json={"command": "say hi"}, headers={**h, "Origin": "https://evil.example"})
    assert r.status_code == 403
    r = client.post("/api/auth/login", json={"username": "x", "password": "y"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_bruteforce_lockout(client, ctx):
    login(client, ctx, "owner", "victim")
    client.cookies.clear()
    for _ in range(5):
        assert client.post("/api/auth/login", json={"username": "victim", "password": "nope"}).status_code == 401
    r = client.post("/api/auth/login", json={"username": "victim", "password": PASSWORD})
    assert r.status_code == 429 and "Retry-After" in r.headers  # auch das richtige Passwort wird jetzt abgewiesen


def test_roles_enforced_server_side(client, ctx):
    h = login(client, ctx, "observer")
    assert client.get("/api/dashboard").status_code == 200
    assert client.post("/api/server/start", headers=h).status_code == 403
    assert client.get("/api/config").status_code == 403
    assert client.post("/api/console/command", json={"command": "say x"}, headers=h).status_code == 403
    assert client.get("/api/users").status_code == 403
    client.cookies.clear()
    h = login(client, ctx, "moderator")
    assert client.get("/api/files/roots").status_code == 403
    assert client.get("/api/backups").status_code == 403
    client.cookies.clear()
    h = login(client, ctx, "admin")
    assert client.get("/api/config").status_code == 200
    assert client.get("/api/users").status_code == 403  # nur Besitzer
    assert client.put("/api/settings", json={"values": {}}, headers=h).status_code == 403


def test_owner_cannot_remove_last_owner(client, ctx):
    h = login(client, ctx, "owner")
    uid = client.get("/api/auth/me") and ctx.db.one("SELECT id FROM users WHERE username='owneruser'")["id"]
    assert client.patch(f"/api/users/{uid}", json={"role": "admin"}, headers=h).status_code == 409
    assert client.delete(f"/api/users/{uid}", headers=h).status_code == 409


def test_password_change_kills_sessions(client, ctx):
    h = login(client, ctx)
    r = client.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": "another-long-password"}, headers=h)
    assert r.status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_2fa_flow(client, ctx):
    h = login(client, ctx)
    secret = client.post("/api/auth/2fa/setup", headers=h).json()["secret"]
    assert client.post("/api/auth/2fa/enable", json={"code": "000000"}, headers=h).status_code == 400
    assert client.post("/api/auth/2fa/enable", json={"code": security.totp_at(secret)}, headers=h).status_code == 200
    client.cookies.clear()
    r = client.post("/api/auth/login", json={"username": "owneruser", "password": PASSWORD})
    assert r.status_code == 401 and r.headers.get("X-2FA-Required") == "1"
    r = client.post("/api/auth/login", json={"username": "owneruser", "password": PASSWORD, "totp": security.totp_at(secret)})
    assert r.status_code == 200


def test_websocket_auth(client, ctx):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/ws/console"):
            pass
    login(client, ctx, "observer")
    with client.websocket_connect("/api/ws/console") as ws:
        assert ws.receive_json()["type"] == "snapshot"
    with pytest.raises(WebSocketDisconnect):  # fremder Origin wird abgewiesen
        with client.websocket_connect("/api/ws/console", headers={"Origin": "https://evil.example"}):
            pass


def test_security_headers(client):
    r = client.get("/api/health")
    assert r.headers["X-Frame-Options"] == "DENY" and "default-src 'self'" in r.headers["Content-Security-Policy"]
