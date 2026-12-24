#!/usr/bin/env bash
# Self-heal: files copied from Windows may have CRLF line endings; fix them and restart this script. #
if grep -q $'\r' "$0" 2>/dev/null; then sed -i 's/\r$//' "$0" && exec bash "$0" "$@"; fi #
# Entfernt das Panel. Der Rising-World-Server, SteamCMD und deine Spielstände bleiben IMMER unberührt.
# Aufruf: sudo ./uninstall.sh [--keep-data | --purge-data]
set -euo pipefail
INSTALL_DIR="${INSTALL_DIR:-/opt/rwpanel}"
[[ $EUID -eq 0 ]] || { echo "Bitte mit sudo starten." >&2; exit 1; }
MODE="${1:-}"
DATA_DIR=""
[[ -f "$INSTALL_DIR/.env" ]] && DATA_DIR="$(grep -E '^RWP_DATA_DIR=' "$INSTALL_DIR/.env" | cut -d= -f2-)"

if [[ -z "$MODE" ]]; then
  read -r -p "Panel-Daten (Benutzer, Einstellungen, Zeitpläne, Konsolenmitschnitt in ${DATA_DIR:-?}) behalten? [J/n]: " a || true
  [[ "${a,,}" == "n" ]] && MODE="--purge-data" || MODE="--keep-data"
fi
read -r -p "Panel ($INSTALL_DIR) wirklich deinstallieren? [j/N]: " c || true
[[ "${c,,}" == "j" || "${c,,}" == "y" ]] || { echo "Abgebrochen."; exit 0; }

systemctl disable --now rwpanel.service 2>/dev/null || true
rm -f /etc/systemd/system/rwpanel.service
systemctl daemon-reload
rm -rf "$INSTALL_DIR"
if [[ "$MODE" == "--purge-data" && -n "$DATA_DIR" && "$DATA_DIR" != "/" ]]; then
  rm -rf "$DATA_DIR"; echo "Daten gelöscht: $DATA_DIR"
else
  echo "Daten behalten: ${DATA_DIR:-<unbekannt>}"
fi
echo "✔ Panel entfernt. Gameserver, SteamCMD und Backup-Verzeichnis wurden nicht verändert."
