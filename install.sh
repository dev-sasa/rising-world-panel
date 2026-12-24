#!/usr/bin/env bash
# Self-heal: files copied from Windows may have CRLF line endings; fix them and restart this script. #
if grep -q $'\r' "$0" 2>/dev/null; then sed -i 's/\r$//' "$0" && exec bash "$0" "$@"; fi #
# Installer for the Rising World Server Manager (Debian/Ubuntu).
# Usage:  sudo ./install.sh            (interactive)
#         sudo ./install.sh --yes      (use defaults; create the owner account afterwards with create-owner)
# An existing game server installation is NEVER overwritten or deleted.
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ASSUME_YES=0
[[ "${1:-}" == "--yes" ]] && ASSUME_YES=1

c_ok() { printf '\033[32m✔ %s\033[0m\n' "$*"; }
c_warn() { printf '\033[33m! %s\033[0m\n' "$*"; }
c_err() { printf '\033[31m✖ %s\033[0m\n' "$*" >&2; }
die() { c_err "$*"; exit 1; }

ask() { # ask "Question" "Default" -> answer in $REPLY_VAL
  if [[ $ASSUME_YES -eq 1 ]]; then REPLY_VAL="$2"; return; fi
  read -r -p "$1 [$2]: " REPLY_VAL || true
  REPLY_VAL="${REPLY_VAL:-$2}"
}
confirm() { # confirm "Question" (default: no)
  [[ $ASSUME_YES -eq 1 ]] && return 1
  read -r -p "$1 [y/N]: " a || true
  [[ "${a,,}" == "y" || "${a,,}" == "yes" ]]
}

# 1. Check operating system and privileges ---------------------------------------------------
[[ $EUID -eq 0 ]] || die "Please run with sudo/root (only the installation needs root; the panel itself will NOT run as root)."
[[ -r /etc/os-release ]] || die "Cannot detect the operating system."
. /etc/os-release
case "${ID:-}" in
  debian|ubuntu) c_ok "Operating system: ${PRETTY_NAME:-$ID}" ;;
  *) case "${ID_LIKE:-}" in *debian*|*ubuntu*) c_warn "Derived distribution (${PRETTY_NAME:-}) - not officially tested." ;; *) die "Only Debian and Ubuntu are supported (found: ${ID:-unknown})." ;; esac ;;
esac
command -v systemctl >/dev/null || die "systemd is required."

# 2. Ask for configuration --------------------------------------------------------------------
ask "Linux user that runs the panel AND the game server (not root)" "risingworld"; RW_USER="$REPLY_VAL"
[[ "$RW_USER" != "root" ]] || die "The user must not be root."
[[ "$RW_USER" =~ ^[a-z_][a-z0-9_-]{0,31}$ ]] || die "Invalid user name."
if ! id "$RW_USER" >/dev/null 2>&1; then
  if confirm "User '$RW_USER' does not exist. Create it?"; then useradd -m -s /bin/bash "$RW_USER"; c_ok "User $RW_USER created"; else die "Cannot continue without this user."; fi
fi
RW_GROUP="$(id -gn "$RW_USER")"
RW_HOME="$(getent passwd "$RW_USER" | cut -d: -f6)"
ask "Game server directory" "$RW_HOME/server"; SERVER_DIR="$REPLY_VAL"
ask "SteamCMD script" "$RW_HOME/steamcmd/steamcmd.sh"; STEAMCMD="$REPLY_VAL"
ask "Backup directory" "$RW_HOME/backups"; BACKUP_DIR="$REPLY_VAL"
ask "Panel installation directory" "/opt/rwpanel"; INSTALL_DIR="$REPLY_VAL"
ask "Panel data directory" "/var/lib/rwpanel"; DATA_DIR="$REPLY_VAL"
ask "Panel port" "8080"; PANEL_PORT="$REPLY_VAL"
[[ "$PANEL_PORT" =~ ^[0-9]+$ && "$PANEL_PORT" -ge 1 && "$PANEL_PORT" -le 65535 ]] || die "Invalid port."
ask "Bind the panel to all network interfaces? (0.0.0.0 = yes, 127.0.0.1 = local only / reverse proxy)" "0.0.0.0"; BIND="$REPLY_VAL"
ask "tmux session name" "risingworld"; TMUX_SESSION="$REPLY_VAL"
for d in "$INSTALL_DIR" "$DATA_DIR"; do [[ "$d" == /* && "$d" != "/" ]] || die "Path must be absolute: $d"; done
[[ "$(readlink -f "$INSTALL_DIR")" != "$(readlink -f "$SRC_DIR")" ]] || die "The installation directory must not be the source folder ($SRC_DIR) - use e.g. /opt/rwpanel."

# 3. Packages ---------------------------------------------------------------------------------
echo "Installing packages ..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
PKGS=(python3 python3-venv python3-pip tmux curl ca-certificates tar unzip rsync)
apt-get install -y -qq "${PKGS[@]}" >/dev/null
# 32-bit library for SteamCMD (package name varies)
apt-get install -y -qq lib32gcc-s1 >/dev/null 2>&1 || apt-get install -y -qq lib32gcc1 >/dev/null 2>&1 || c_warn "Could not install lib32gcc (you may need 'dpkg --add-architecture i386') - SteamCMD requires it."
PYV="$(python3 -c 'import sys;print("%d%02d"%sys.version_info[:2])')"
[[ "$PYV" -ge 309 ]] || die "Python 3.9 or newer is required (found: $(python3 --version))."
c_ok "Packages installed"

# 4. Detect an existing Rising World installation ---------------------------------------------
INSTALL_GAME=0
if [[ -x "$SERVER_DIR/RisingWorldServer.x64" || -f "$SERVER_DIR/RisingWorldServer.x64" ]]; then
  c_ok "Existing Rising World installation found: $SERVER_DIR (will not be modified)"
  [[ -f "$SERVER_DIR/server.properties" ]] || c_warn "server.properties is missing - it will be created on the first server start."
else
  c_warn "No Rising World installation found in $SERVER_DIR."
  if [[ -e "$SERVER_DIR" && -n "$(ls -A "$SERVER_DIR" 2>/dev/null)" ]]; then
    c_warn "The directory is not empty - it will NOT be touched. Skipping the fresh installation."
  elif confirm "Install a new Rising World server to $SERVER_DIR using SteamCMD?"; then INSTALL_GAME=1; fi
fi

if [[ $INSTALL_GAME -eq 1 ]]; then
  if [[ ! -f "$STEAMCMD" ]]; then
    STEAM_DIR="$(dirname "$STEAMCMD")"
    sudo -u "$RW_USER" mkdir -p "$STEAM_DIR"
    echo "Downloading SteamCMD ..."
    sudo -u "$RW_USER" bash -c "curl -fsSL https://steamcdn-a.akamaihd.net/client/installer/steamcmd_linux.tar.gz | tar -xz -C '$STEAM_DIR'"
  fi
  sudo -u "$RW_USER" mkdir -p "$SERVER_DIR"
  echo "Installing Rising World (app ID 339010) - this may take a while ..."
  sudo -u "$RW_USER" "$STEAMCMD" +force_install_dir "$SERVER_DIR" +login anonymous +app_update 339010 validate +quit \
    || die "SteamCMD installation failed."
  [[ -f "$SERVER_DIR/start.sh" ]] || {
    printf '#!/bin/bash\ncd "$(dirname "$0")"\nexport LD_LIBRARY_PATH="$PWD/linux64:$PWD:${LD_LIBRARY_PATH:-}"\nexec ./RisingWorldServer.x64\n' | sudo -u "$RW_USER" tee "$SERVER_DIR/start.sh" >/dev/null
    chmod +x "$SERVER_DIR/start.sh"; }
  c_ok "Game server installed"
fi

# 5. Panel files, Python environment, frontend ------------------------------------------------
echo "Installing the panel to $INSTALL_DIR ..."
mkdir -p "$INSTALL_DIR" "$DATA_DIR"
rsync -a --delete --exclude '__pycache__' --exclude 'tests' "$SRC_DIR/backend/" "$INSTALL_DIR/backend/"
mkdir -p "$INSTALL_DIR/frontend"
NODE_OK=0
if command -v node >/dev/null && command -v npm >/dev/null && [[ "$(node -p 'process.versions.node.split(".")[0]')" -ge 18 ]]; then NODE_OK=1; fi
if [[ $NODE_OK -eq 0 ]] && confirm "Node.js >= 18 is missing. Install it from the distribution packages (needed to build the frontend)?"; then
  apt-get install -y -qq nodejs npm >/dev/null 2>&1 || true
  command -v node >/dev/null && [[ "$(node -p 'process.versions.node.split(".")[0]')" -ge 18 ]] && NODE_OK=1
fi
if [[ $NODE_OK -eq 1 ]]; then
  echo "Building the frontend ..."
  BUILD_TMP="$(mktemp -d)"
  rsync -a --exclude node_modules --exclude dist "$SRC_DIR/frontend/" "$BUILD_TMP/"
  (cd "$BUILD_TMP" && npm ci --no-audit --no-fund --silent 2>/dev/null || npm install --no-audit --no-fund --silent) && (cd "$BUILD_TMP" && npx vite build >/dev/null)
  rsync -a --delete "$BUILD_TMP/dist/" "$INSTALL_DIR/frontend/dist/"
  rm -rf "$BUILD_TMP"
  c_ok "Frontend built"
elif [[ -f "$SRC_DIR/frontend/dist/index.html" ]]; then
  rsync -a --delete "$SRC_DIR/frontend/dist/" "$INSTALL_DIR/frontend/dist/"
  c_warn "Node.js is not available - using the prebuilt frontend (frontend/dist)."
else
  die "Neither Node.js (>=18) nor a prebuilt frontend/dist is available."
fi

python3 -m venv "$INSTALL_DIR/venv"
"$INSTALL_DIR/venv/bin/pip" install -q --upgrade pip
"$INSTALL_DIR/venv/bin/pip" install -q -r "$INSTALL_DIR/backend/requirements.txt"
c_ok "Python environment ready"

# 6. Configuration (.env), permissions --------------------------------------------------------
[[ -f "$INSTALL_DIR/.env" && ! -s "$INSTALL_DIR/.env" ]] && rm -f "$INSTALL_DIR/.env"   # empty leftover from an aborted run
if [[ -f "$INSTALL_DIR/.env" ]]; then
  c_warn "Existing $INSTALL_DIR/.env is left unchanged."
else
  # Independent of .env.example (hidden files are easily lost when copying/unpacking)
  cat > "$INSTALL_DIR/.env" <<ENVEOF
# Rising World Server Manager - see .env.example in the source folder for explanations
RWP_HOST=$BIND
RWP_PORT=$PANEL_PORT
RWP_DATA_DIR=$DATA_DIR
RWP_COOKIE_SECURE=false
RWP_TRUST_PROXY=false
RWP_ALLOWED_ORIGINS=
RWP_SESSION_HOURS=12
RWP_PUBLIC_URL=
RWP_DISCORD_CLIENT_ID=
RWP_DISCORD_CLIENT_SECRET=
ENVEOF
fi
mkdir -p "$BACKUP_DIR"
chown -R "$RW_USER:$RW_GROUP" "$INSTALL_DIR" "$DATA_DIR" "$BACKUP_DIR"
chmod 600 "$INSTALL_DIR/.env"
chmod 700 "$DATA_DIR"

# 7. Database, settings, owner ----------------------------------------------------------------
run_cli() { (cd "$INSTALL_DIR/backend" && sudo -u "$RW_USER" env $(grep -v '^#' "$INSTALL_DIR/.env" | grep -v '^$' | xargs) "$INSTALL_DIR/venv/bin/python" -m app.cli "$@"); }
if [[ ! -f "$DATA_DIR/panel.db" ]]; then
  run_cli configure "server_dir=\"$SERVER_DIR\"" "steamcmd_path=\"$STEAMCMD\"" "backup_dir=\"$BACKUP_DIR\"" "file_roots=[\"$SERVER_DIR\"]" \
    "tmux_session=\"$TMUX_SESSION\"" "ld_library_path=\"$SERVER_DIR/linux64:$SERVER_DIR\"" >/dev/null
  c_ok "Database initialized and paths saved"
else
  c_warn "Existing panel database is left unchanged (see the panel for its settings)."
fi
HAS_OWNER="$(run_cli has-owner 2>/dev/null || echo no)"
if [[ "$HAS_OWNER" != "yes" ]]; then
  if [[ -t 0 && $ASSUME_YES -eq 0 ]]; then
    echo "Create the owner account (there is no default password - you choose it now):"
    run_cli create-owner || c_warn "Creating the account failed. Later: cd $INSTALL_DIR/backend && sudo -u $RW_USER $INSTALL_DIR/venv/bin/python -m app.cli create-owner"
  else
    c_warn "Create the owner account manually:  cd $INSTALL_DIR/backend && sudo -u $RW_USER env \$(cat $INSTALL_DIR/.env | xargs) $INSTALL_DIR/venv/bin/python -m app.cli create-owner"
  fi
fi

# 8. systemd ----------------------------------------------------------------------------------
sed -e "s|@RW_USER@|$RW_USER|g" -e "s|@RW_GROUP@|$RW_GROUP|g" -e "s|@INSTALL_DIR@|$INSTALL_DIR|g" \
  "$SRC_DIR/deploy/rwpanel.service" > /etc/systemd/system/rwpanel.service
systemctl daemon-reload
systemctl enable rwpanel.service
systemctl restart rwpanel.service   # restart instead of start: an old process that is still running would otherwise keep running
sleep 2
systemctl is-active --quiet rwpanel.service && c_ok "Service rwpanel is running" || { c_err "The service does not start - see: journalctl -u rwpanel -n 50"; exit 1; }

# 9. Summary ----------------------------------------------------------------------------------
IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo
c_ok "Installation complete."
echo "  Panel:         http://${IP:-<server-ip>}:$PANEL_PORT   (bound to $BIND)"
echo "  Service:       systemctl status rwpanel   |   Logs: journalctl -u rwpanel -f"
echo "  Configuration: $INSTALL_DIR/.env   |   Data: $DATA_DIR"
echo "  For HTTPS: see deploy/nginx-rwpanel.conf and README.md (reverse proxy)."
echo "  Note: with bind address 0.0.0.0 the panel is reachable unencrypted without HTTPS - for internet access always use a reverse proxy with HTTPS."
