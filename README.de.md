# Rising World Server Manager

[English](README.md) · **Deutsch**

Selbst gehostetes Webpanel zur Verwaltung eines **Rising World Dedicated Servers** (Unity-Version) unter Debian/Ubuntu.
Backend: Python/FastAPI · Frontend: React + TypeScript + Tailwind · Datenhaltung: SQLite · Konsole: tmux + WebSocket.
Keine Cloud-Dienste, keine kostenpflichtigen Abhängigkeiten.

![Dashboard des Rising World Server Managers](docs/dashboard.png)

## Funktionsumfang

| Bereich | Umfang |
|---|---|
| Dashboard | Status (Online/Offline/Startet/Stoppt/Aktualisiert), Name, Version/Build, IP+Ports, Spieler, Welt, Laufzeit, CPU/RAM/Disk **getrennt für System und Gameserver-Prozess**, Verlaufsdiagramm, letztes Backup, Update-Status |
| Serversteuerung | Start, Stopp (Konsolenbefehl `shutdown`, danach SIGTERM/SIGKILL als Fallback), Neustart, nur-`shutdown`, harter Kill, Schutz vor Mehrfachstart, Crash-Wiederanlauf (max. 3 in 10 min), optionaler Autostart mit dem Panel |
| Live-Konsole | Echter Mitschnitt der tmux-Sitzung per WebSocket, Zeitstempel, Fehler/Warnungen farbig, Auto-Scroll/Pause, Suche/Filter, Befehlshistorie (↑/↓), Download, ältere Logdateien, automatische Wiederverbindung |
| Spieler | Online-/bekannte Spieler (aus Log-Auswertung), Kick, Ban/Unban (Blacklist-Datei), Admin vergeben/entziehen (`Server_Admins`), Whitelist/Blacklist, Server-/Privatnachrichten |
| Konfiguration | Grafischer Editor für `server.properties` mit deutschen Beschreibungen in 11 Kategorien, Expertenmodus (Rohtext), Kommentare und unbekannte Schlüssel bleiben erhalten, automatische Sicherung vor jeder Änderung, Hinweis „Neustart erforderlich“ |
| Welten | Anzeigen, Größe, aktive Welt, neu anlegen, ZIP-Import/-Export, umbenennen, kopieren, wechseln, löschen (→ Papierkorb), Schutz der aktiven Welt bei laufendem Server |
| Backups | Manuell + täglich automatisch, Welt/Konfiguration/Plugins, `tar.gz`, SHA-256-Integritätsprüfung, Download, Wiederherstellung mit Sicherheitskopie, Aufbewahrungsregeln, eigenes Backup-Verzeichnis |
| Updates | SteamCMD (App-ID 339010): Prüfung (Build-ID-Vergleich), Update mit Fortschritt/Log, Backup vorher, kontrollierter Stopp, Wiederstart, Validierung |
| Zeitplaner | Neustart, Backup, Update prüfen/installieren, Servernachricht, Konsolenbefehl; einmalig/wiederkehrend, Wochentage, Zeitzone Europe/Berlin, nächste Ausführung, Verlauf |
| Dateimanager | Nur freigegebene Verzeichnisse; Upload/Download, Ordner, Umbenennen, Textbearbeitung, ZIP/Entpacken, Löschen; Schutz gegen Path-Traversal, ZIP-Slip, Symlink-Umgehung |
| Plugins | Anzeigen, hochladen, aktivieren/deaktivieren, Konfiguration bearbeiten, entfernen, Logs |
| Benutzer & Sicherheit | Rollen Besitzer/Administrator/Moderator/Beobachter, Argon2id, Sitzungen, CSRF, Origin-Prüfung, Brute-Force-Sperre, WebSocket-Authentifizierung, Audit-Log, optional TOTP-2FA, keine Standardpasswörter |

Oberfläche: Deutsch (optional Englisch), Dark Mode (optional Light Mode), responsiv, Bestätigungsdialoge bei kritischen Aktionen.

### Bewusst nicht enthalten / nicht verifizierbar

Das Panel erfindet keine Schnittstellen. Siehe [docs/RISING_WORLD_NOTES.md](docs/RISING_WORLD_NOTES.md):

* **Inventar-, Positions- und Charakterverwaltung** – nur über ein Rising-World-Plugin möglich; nicht enthalten.
* **Berechtigungsgruppen bearbeiten** – keine dokumentierte, sichere Schnittstelle; die Standardgruppe für neue Spieler ist unter *Konfiguration → Berechtigungen* einstellbar.
* **RCON-Befehlskanal** – das Protokoll ist nicht verifiziert. Alle Befehle laufen über die tmux-Konsole; RCON-Einstellungen sind in `server.properties` editierbar.
* **Konsolenbefehle (`kick`, `msg`, `say`, `shutdown`) und Log-Muster der Spielerliste** sind konfigurierbare Vorlagen (*Einstellungen → Konsolenbefehle*) und müssen einmal gegen deinen Server geprüft werden (`help` in der Konsole).

## Installation (Debian/Ubuntu)

Voraussetzungen: systemd, Root-Zugriff für die Installation. Das Panel selbst läuft als normaler Benutzer (Standard `risingworld`) – **nie als root**.
Dieser Benutzer muss mit dem Gameserver identisch sein, weil nur er auf die vorhandene tmux-Sitzung zugreifen kann.

```bash
# 1. Projekt auf den Server kopieren (z. B. per scp/Git) und hineinwechseln
cd RisingWorldPanel
# 2. Installieren (interaktiv; erkennt deine bestehende Installation)
sudo ./install.sh
```

> Meldet die Shell „Permission denied“ (kommt vor, wenn die Dateien über Windows kopiert wurden und das Ausführungsrecht fehlt)?
> Dann `sudo bash install.sh` verwenden oder einmalig `chmod +x *.sh deploy/*.sh` ausführen. Das gilt auch für `update.sh` und `uninstall.sh`.
> Das Installationsskript ist auf Englisch; die übrigen Skripte und die Oberfläche bleiben deutsch bzw. zweisprachig.

Das Skript: prüft das OS → installiert Pakete (`python3-venv`, `tmux`, `lib32gcc-s1` …) → erkennt den bestehenden Server
(`/home/risingworld/server/RisingWorldServer.x64`; **wird nie überschrieben**; optional Neuinstallation nur in ein leeres Verzeichnis) →
baut Python-Umgebung und Frontend → legt Datenbank an → fragt nach Benutzername/Passwort des **Besitzers** (es gibt kein Standardpasswort) →
richtet den systemd-Dienst `rwpanel` ein und zeigt die Adresse an, z. B. `http://192.168.1.10:8080`.

Nicht interaktiv: `sudo ./install.sh --yes`, danach Besitzer anlegen:

```bash
cd /opt/rwpanel/backend
sudo -u risingworld env $(xargs < /opt/rwpanel/.env) /opt/rwpanel/venv/bin/python -m app.cli create-owner
```

### Erste Schritte

1. Anmelden → *Einstellungen*: Pfade, Ports, `tmux`-Sitzung prüfen (Standardwerte: `/home/risingworld/server`, Session `risingworld`, Ports 4255/4254/4253).
2. Läuft der Server bereits in tmux, übernimmt das Panel ihn automatisch (Prozesserkennung über `RisingWorldServer.x64` im Serververzeichnis).
   Der Konsolenmitschnitt beginnt mit dem Panel-Start bzw. dem nächsten Serverstart über das Panel.
3. *Konfiguration*: `Server_Input=True` muss gesetzt sein, damit Konsolenbefehle ankommen.
4. *Einstellungen → Konsolenbefehle*: Befehlsvorlagen und Regex der Spielerliste einmal anhand der echten Konsolenausgabe prüfen.
5. *Backups/Zeitplaner*: tägliches Backup aktivieren (*Einstellungen → Backups*).

### Dienst und Pflege

```bash
systemctl status rwpanel          # Status
journalctl -u rwpanel -f          # Logs
sudo ./update.sh                  # Panel aus dem Quellordner aktualisieren (Daten bleiben)
sudo ./uninstall.sh --keep-data   # Panel entfernen; Gameserver/Backups/Spielstände bleiben immer unangetastet
```

### Konfiguration (`/opt/rwpanel/.env`)

Siehe [.env.example](.env.example): Panel-Port (`RWP_PORT`, Standard 8080), Bind-Adresse, Datenverzeichnis, Cookie-/Proxy-Optionen.
Pfade und Ports des Gameservers sind im Panel selbst konfigurierbar.

### HTTPS / Reverse Proxy (automatisch: `sudo ./deploy/setup-proxy.sh panel.example.com`)

Binde das Panel an `127.0.0.1` und setze Nginx davor – Beispiel mit WebSocket-Unterstützung: [deploy/nginx-rwpanel.conf](deploy/nginx-rwpanel.conf).
Danach in `.env`: `RWP_COOKIE_SECURE=true`, `RWP_TRUST_PROXY=true`, Dienst neu starten.

### Anmeldung mit Discord (optional)

Discord ist ein zusätzlicher Anmeldeweg für **bestehende** Panel-Konten; es werden nie automatisch Konten oder Rechte vergeben.

1. Auf <https://discord.com/developers/applications> eine Anwendung anlegen → **OAuth2**: *Client ID* und *Client Secret* kopieren.
2. Unter **OAuth2 → Redirects** exakt eintragen: `https://panel.example.com/api/auth/discord/callback`
3. In `/opt/rwpanel/.env` setzen (Secret bleibt in der Datei, nicht im Panel):
   ```
   RWP_PUBLIC_URL=https://panel.example.com
   RWP_DISCORD_CLIENT_ID=...
   RWP_DISCORD_CLIENT_SECRET=...
   ```
   Dann `systemctl restart rwpanel`.
4. Im Panel unter **Konto → Discord → „Mit Discord verknüpfen“**. Danach erscheint auf der Anmeldeseite „Mit Discord anmelden“.
   Rechte und Rolle bleiben die des verknüpften Panel-Kontos; der Besitzer kann eine Verknüpfung unter *Benutzer* trennen.
   Dein Discord-Profilbild wird bei jeder Discord-Anmeldung bzw. beim Verknüpfen geholt, lokal unter `<Datenverzeichnis>/avatars/` gespeichert
   und oben rechts statt der Initiale angezeigt (der Browser verbindet sich nicht mit Discord). Wer nur mit Passwort angemeldet ist, sieht das zuletzt gespeicherte Bild.

### Firewall

Spielport `4255` (TCP+UDP) und Query-Port `4254` (TCP) müssen erreichbar sein. RCON (`4253`) und das Panel nur bei Bedarf freigeben – besser per Reverse Proxy mit HTTPS.

## Sicherheitskonzept

* Argon2id-Hashes, Mindestlänge 12 Zeichen, keine Standard-/Hartkodierten Zugangsdaten; Sitzungen serverseitig (Token nur als SHA-256 gespeichert), Cookie `HttpOnly`, `SameSite=Strict`.
* CSRF-Token (Header `X-CSRF-Token`) + Origin-Prüfung für alle ändernden Anfragen; WebSocket nur mit gültiger Sitzung und passendem Origin.
* Brute-Force-Schutz: 5 Fehlversuche je Benutzer **und** je IP → 15 Minuten Sperre; Audit-Log aller Aktionen; optional TOTP-2FA.
* Rollen werden **serverseitig** bei jedem Endpunkt geprüft (Beobachter lesen, Moderatoren verwalten Spieler, Administratoren den Server, Besitzer Benutzer/Einstellungen).
* Konsolenbefehle gehen ausschließlich per `tmux send-keys -l` an den Spielserver (einzeilig, ohne Steuerzeichen, max. 500 Zeichen). Es gibt **keine** Shell/Exec-Funktion. Moderatoren dürfen nur eine konfigurierbare Befehlsliste senden. Subprozesse laufen immer ohne Shell mit Argumentlisten.
* Dateimanager/Plugins/Welten: Pfade werden aufgelöst (`realpath`) und müssen innerhalb der freigegebenen Wurzel liegen; ZIP/TAR-Entpacken lehnt `..`, absolute Pfade, Symlinks, Gerätedateien und Zip-Bomben ab. Das Panel-Datenverzeichnis ist nie freigegeben.
* Löschen verschiebt Welten/Plugins in `<Backup-Verzeichnis>/trash`; Wiederherstellung erzeugt immer vorher eine Sicherheitskopie.
* systemd-Härtung (`NoNewPrivileges`, `ProtectSystem=full`, …); `PrivateTmp` ist absichtlich aus, weil die tmux-Sitzung in `/tmp` liegt.

## Entwicklung und Tests

```bash
# Backend
cd backend && python -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt
pytest                                   # Tests: Auth, Rechte, Dateisicherheit, Server, Welten, Backups, Updates, Zeitplaner, Discord
RWP_DATA_DIR=./data python -m app.cli create-owner && RWP_DATA_DIR=./data python -m app.cli run

# Frontend
cd frontend && npm install
npm run dev        # Entwicklungsserver mit Proxy auf :8080
npm test           # vitest
npm run build      # Typprüfung + Produktions-Build nach frontend/dist
```

Die Tests laufen ohne echten Gameserver (tmux und Serverprozess werden simuliert); die Integration mit echtem tmux/SteamCMD/systemd ist Teil der Installation auf Linux.

Fehlerbehebung: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

## Lizenz

[MIT](LICENSE) – © 2026 Sasa.
