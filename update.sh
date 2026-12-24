#!/usr/bin/env bash
# Self-heal: files copied from Windows may have CRLF line endings; fix them and restart this script. #
if grep -q $'\r' "$0" 2>/dev/null; then sed -i 's/\r$//' "$0" && exec bash "$0" "$@"; fi #
# Aktualisiert das Panel aus diesem Quellordner (z. B. nach "git pull" oder dem Entpacken einer neuen Version).
# Daten (.env, Datenbank, Backups) und der Gameserver werden nicht angefasst.
set -euo pipefail
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="${INSTALL_DIR:-/opt/rwpanel}"
[[ $EUID -eq 0 ]] || { echo "Bitte mit sudo starten." >&2; exit 1; }
[[ -f "$INSTALL_DIR/.env" ]] || { echo "Keine Installation in $INSTALL_DIR gefunden (INSTALL_DIR=... setzen)." >&2; exit 1; }
set -a; . "$INSTALL_DIR/.env"; set +a
RW_USER="$(stat -c %U "$INSTALL_DIR/.env")"

OLD_VER="$(grep -oP '__version__ = "\K[^"]+' "$INSTALL_DIR/backend/app/version.py" 2>/dev/null || echo unbekannt)"
NEW_VER="$(grep -oP '__version__ = "\K[^"]+' "$SRC_DIR/backend/app/version.py" 2>/dev/null || echo unbekannt)"
echo "Panel-Version: $OLD_VER → $NEW_VER"
echo "Sichere Panel-Datenbank ..."
STAMP="$(date +%Y%m%d-%H%M%S)"
if [[ -f "$RWP_DATA_DIR/panel.db" ]]; then
  cp -a "$RWP_DATA_DIR/panel.db" "$RWP_DATA_DIR/panel.db.pre-update-$STAMP"
  ls -1t "$RWP_DATA_DIR"/panel.db.pre-update-* 2>/dev/null | tail -n +6 | xargs -r rm -f
fi

echo "Kopiere neue Programmdateien ..."
rsync -a --delete --exclude '__pycache__' --exclude 'tests' "$SRC_DIR/backend/" "$INSTALL_DIR/backend/"
if command -v node >/dev/null && command -v npm >/dev/null && [[ "$(node -p 'process.versions.node.split(".")[0]')" -ge 18 ]]; then
  T="$(mktemp -d)"; rsync -a --exclude node_modules --exclude dist "$SRC_DIR/frontend/" "$T/"
  (cd "$T" && (npm ci --no-audit --no-fund --silent || npm install --no-audit --no-fund --silent) && npx vite build >/dev/null)
  rsync -a --delete "$T/dist/" "$INSTALL_DIR/frontend/dist/"; rm -rf "$T"
elif [[ -f "$SRC_DIR/frontend/dist/index.html" ]]; then
  rsync -a --delete "$SRC_DIR/frontend/dist/" "$INSTALL_DIR/frontend/dist/"
else
  echo "Weder Node.js noch vorgebautes frontend/dist vorhanden." >&2; exit 1
fi
"$INSTALL_DIR/venv/bin/pip" install -q -r "$INSTALL_DIR/backend/requirements.txt"
chown -R "$RW_USER": "$INSTALL_DIR"
# Ältere Installationen: sicherstellen, dass ein Panel-Neustart den Gameserver (tmux) nicht mitbeendet
UNIT=/etc/systemd/system/rwpanel.service
if [[ -f "$UNIT" ]] && ! grep -q '^KillMode=' "$UNIT"; then
  sed -i '/^Restart=on-failure/a KillMode=process' "$UNIT"
  echo "✔ systemd-Dienst angepasst (KillMode=process): Gameserver läuft bei Panel-Neustarts weiter."
fi
systemctl daemon-reload
systemctl restart rwpanel.service
sleep 2
systemctl is-active --quiet rwpanel.service && echo "✔ Panel aktualisiert und neu gestartet (Version $NEW_VER)." || { echo "✖ Dienst startet nicht: journalctl -u rwpanel -n 50" >&2; exit 1; }
