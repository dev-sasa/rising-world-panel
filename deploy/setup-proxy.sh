#!/usr/bin/env bash
# Self-heal: files copied from Windows may have CRLF line endings; fix them and restart this script. #
if grep -q $'\r' "$0" 2>/dev/null; then sed -i 's/\r$//' "$0" && exec bash "$0" "$@"; fi #
# Richtet Nginx als HTTPS-Reverse-Proxy für das Panel ein (Let's Encrypt).
# Aufruf:  sudo ./deploy/setup-proxy.sh panel.example.com        (deine Domain angeben; Pflicht)
# Voraussetzung: Der DNS-A-Eintrag der Domain zeigt auf diesen Server, Ports 80 und 443 sind erreichbar.
set -euo pipefail

DOMAIN="${1:-}"
[[ -n "$DOMAIN" ]] || { echo "Bitte die Domain angeben, z. B.: sudo ./deploy/setup-proxy.sh panel.example.com" >&2; exit 1; }
INSTALL_DIR="${INSTALL_DIR:-/opt/rwpanel}"
ENV_FILE="$INSTALL_DIR/.env"
[[ $EUID -eq 0 ]] || { echo "Bitte mit root/sudo starten." >&2; exit 1; }
[[ -f "$ENV_FILE" ]] || { echo "$ENV_FILE nicht gefunden – zuerst install.sh ausführen." >&2; exit 1; }
[[ "$DOMAIN" =~ ^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]] || { echo "Ungültige Domain: $DOMAIN" >&2; exit 1; }
PORT="$(grep -E '^RWP_PORT=' "$ENV_FILE" | cut -d= -f2-)"; PORT="${PORT:-8080}"

ok() { printf '\033[32m✔ %s\033[0m\n' "$*"; }
warn() { printf '\033[33m! %s\033[0m\n' "$*"; }

# 1. DNS prüfen (nur Warnung) ---------------------------------------------------------------
MYIP="$(curl -4 -s --max-time 8 https://ifconfig.me 2>/dev/null || hostname -I | awk '{print $1}')"
DNSIP="$(getent ahostsv4 "$DOMAIN" | awk 'NR==1{print $1}' || true)"
if [[ -z "$DNSIP" ]]; then warn "Die Domain $DOMAIN löst noch nicht auf. Lege beim Domain-Anbieter einen A-Eintrag auf $MYIP an.";
elif [[ "$DNSIP" != "$MYIP" ]]; then warn "DNS zeigt auf $DNSIP, dieser Server hat $MYIP. Das Zertifikat schlägt fehl, solange das nicht übereinstimmt.";
else ok "DNS: $DOMAIN → $DNSIP"; fi
read -r -p "Trotzdem fortfahren? [J/n]: " a || true
[[ "${a,,}" == "n" ]] && exit 1
read -r -p "E-Mail für Let's Encrypt (Ablauf-Warnungen; leer = ohne E-Mail): " EMAIL || true

# 2. Pakete ----------------------------------------------------------------------------------------
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq nginx certbot python3-certbot-nginx >/dev/null
ok "nginx und certbot installiert"

# 3. Nginx-Konfiguration (zunächst HTTP; certbot ergänzt HTTPS und die Weiterleitung) -------------
CONF="/etc/nginx/sites-available/rwpanel.conf"
cat > "$CONF" <<NGINX
# Rising World Panel – erzeugt von setup-proxy.sh
map \$http_upgrade \$rwp_connection_upgrade {
    default upgrade;
    ''      close;
}

server {
    listen 80;
    listen [::]:80;
    server_name $DOMAIN;

    # Weltimporte/Uploads (muss zu "max_upload_mb" im Panel passen)
    client_max_body_size 2100m;
    proxy_request_buffering off;

    add_header X-Content-Type-Options nosniff always;

    location / {
        proxy_pass http://127.0.0.1:$PORT;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$remote_addr;
        proxy_set_header X-Forwarded-Proto \$scheme;
        # WebSocket für die Live-Konsole
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection \$rwp_connection_upgrade;
        proxy_read_timeout 3600s;
        proxy_send_timeout 3600s;
    }
}
NGINX
ln -sf "$CONF" /etc/nginx/sites-enabled/rwpanel.conf
nginx -t
systemctl enable nginx >/dev/null 2>&1 || true
systemctl reload nginx 2>/dev/null || systemctl restart nginx
ok "Nginx-Proxy für $DOMAIN eingerichtet"

# 4. Firewall (nur wenn ufw aktiv) ---------------------------------------------------------------------
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null; ok "ufw: 80/443 erlaubt"; fi

# 5. Zertifikat -------------------------------------------------------------------------------------------
CB=(certbot --nginx -d "$DOMAIN" --agree-tos --redirect --non-interactive)
if [[ -n "${EMAIL:-}" ]]; then CB+=(-m "$EMAIL"); else CB+=(--register-unsafely-without-email); fi
if "${CB[@]}"; then
  ok "HTTPS-Zertifikat installiert (Erneuerung erfolgt automatisch über certbot.timer)"
  # HSTS ergänzen (erst nach erfolgreichem HTTPS)
  if ! grep -q Strict-Transport-Security "$CONF"; then
    sed -i '0,/listen 443 ssl/s//add_header Strict-Transport-Security "max-age=31536000" always;\n    listen 443 ssl/' "$CONF" || true
    nginx -t >/dev/null 2>&1 && systemctl reload nginx || true
  fi
  SCHEME=https; SECURE=true
else
  warn "Zertifikat konnte nicht ausgestellt werden (DNS/Port 80 prüfen). Der Proxy läuft vorerst nur mit HTTP."
  SCHEME=http; SECURE=false
fi

# 6. Panel auf Proxy-Betrieb umstellen ---------------------------------------------------------------------
setkv() { grep -q "^$1=" "$ENV_FILE" && sed -i "s|^$1=.*|$1=$2|" "$ENV_FILE" || echo "$1=$2" >> "$ENV_FILE"; }
setkv RWP_HOST 127.0.0.1                 # Panel nur noch lokal – von außen nur über den Proxy erreichbar
setkv RWP_TRUST_PROXY true
setkv RWP_COOKIE_SECURE "$SECURE"
setkv RWP_ALLOWED_ORIGINS "$SCHEME://$DOMAIN"
setkv RWP_PUBLIC_URL "$SCHEME://$DOMAIN"
systemctl restart rwpanel
sleep 3
curl -s "http://127.0.0.1:$PORT/api/health" | grep -q '"ok":true' && ok "Panel läuft (nur lokal gebunden)" || warn "Panel antwortet nicht – journalctl -u rwpanel -n 50"

echo
ok "Fertig: $SCHEME://$DOMAIN"
echo "  Port $PORT ist jetzt nicht mehr von außen erreichbar (gewollt). Falls du ihn in einer Firewall freigegeben hast, kannst du ihn wieder schließen."
