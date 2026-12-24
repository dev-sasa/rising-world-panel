"""Kommandozeile: Besitzer anlegen, Passwort zurücksetzen, Panel starten.

  python -m app.cli create-owner [--username NAME]
  python -m app.cli reset-password --username NAME
  python -m app.cli configure KEY=JSON [KEY=JSON ...]
  python -m app.cli run
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys

from .auth_service import create_user, set_password
from .config import load_env
from .context import Context
from .version import __version__


def _ask_password() -> str:
    if pw := os.environ.get("RWP_INITIAL_PASSWORD"):  # nur für nicht-interaktive Installation
        return pw
    while True:
        a = getpass.getpass("Passwort (min. 12 Zeichen): ")
        if a != getpass.getpass("Passwort wiederholen: "):
            print("Passwörter stimmen nicht überein.")
            continue
        return a


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="rwpanel")
    ap.add_argument("--version", action="version", version=f"rwpanel {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-owner")
    c.add_argument("--username", default=None)
    r = sub.add_parser("reset-password")
    r.add_argument("--username", required=True)
    cf = sub.add_parser("configure", help="Panel-Einstellungen setzen, z. B. server_dir='\"/srv/rw\"' (Werte als JSON)")
    cf.add_argument("pairs", nargs="+")
    sub.add_parser("has-owner")
    sub.add_parser("run")
    args = ap.parse_args(argv)

    if args.cmd == "run":
        import uvicorn

        env = load_env()
        uvicorn.run("app.main:create_app", factory=True, host=env.host, port=env.port, proxy_headers=env.trust_proxy,
                    forwarded_allow_ips="127.0.0.1" if env.trust_proxy else None, log_level="info")
        return 0

    ctx = Context(load_env())
    try:
        if args.cmd == "has-owner":
            print("yes" if ctx.db.one("SELECT 1 AS x FROM users WHERE role='owner' AND disabled=0") else "no")
        elif args.cmd == "configure":
            import json

            values = {}
            for pair in args.pairs:
                key, _, raw = pair.partition("=")
                values[key] = json.loads(raw)
            ctx.settings.update(values)
            print("Einstellungen gespeichert:", ", ".join(values))
        elif args.cmd == "create-owner":
            username = args.username or input("Benutzername des Besitzers: ").strip()
            create_user(ctx, username, _ask_password(), "owner")
            print(f"Besitzer '{username}' angelegt.")
        else:
            row = ctx.db.one("SELECT id FROM users WHERE username=?", (args.username,))
            if not row:
                print("Benutzer nicht gefunden.", file=sys.stderr)
                return 1
            set_password(ctx, row["id"], _ask_password())
            print("Passwort geändert, alle Sitzungen beendet.")
    except ValueError as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1
    finally:
        ctx.db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
