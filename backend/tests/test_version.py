import json
import re
from pathlib import Path

from app.version import __version__
from tests.conftest import login

ROOT = Path(__file__).resolve().parents[2]


def test_version_is_semver():
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)


def test_version_matches_frontend_package():
    pkg = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    assert pkg["version"] == __version__


def test_version_only_for_logged_in_users(client, ctx):
    assert "version" not in client.get("/api/health").json()
    assert client.get("/api/auth/me").status_code == 401
    login(client, ctx)
    assert client.get("/api/auth/me").json()["version"] == __version__
