/** Deutsche Quelltexte dienen als Schlüssel; für Englisch gibt es ein Wörterbuch, fehlende Einträge bleiben deutsch. */
export type Lang = "de" | "en";

import { EN_BACKEND } from "./i18n.backend";
import { EN_PAGES } from "./i18n.pages";

const EN: Record<string, string> = {
  ...EN_BACKEND,
  ...EN_PAGES,
  Dashboard: "Dashboard", Konsole: "Console", Spieler: "Players", Konfiguration: "Configuration", Welten: "Worlds", Backups: "Backups",
  Updates: "Updates", Zeitplaner: "Scheduler", Dateien: "Files", Plugins: "Plugins", Benutzer: "Users", Einstellungen: "Settings",
  Protokoll: "Audit log", Konto: "Account", Abmelden: "Sign out", "Menü einklappen": "Collapse menu", "Mein Konto": "My account", "oder": "or", "Mit Discord anmelden": "Sign in with Discord", "Mit Discord verknüpfen": "Link with Discord",
  "Discord-Konto verknüpft.": "Discord account linked.", "Verknüpft": "Linked", "Verknüpfung entfernt": "Link removed", "Verknüpfung entfernen": "Remove link",
  "Discord getrennt": "Discord unlinked", "Discord trennen": "Unlink Discord",
  "Verknüpfe dein Discord-Konto, um dich künftig mit einem Klick anzumelden. Deine Rechte bleiben die dieses Panel-Kontos.": "Link your Discord account to sign in with one click in the future. Your permissions stay those of this panel account.",
  "Die Discord-Anmeldung ist nicht eingerichtet (RWP_DISCORD_CLIENT_ID/-SECRET in der .env, siehe README).": "Discord sign-in is not set up (RWP_DISCORD_CLIENT_ID/-SECRET in the .env, see the README).",
  "Dieses Discord-Konto ist mit keinem Panel-Konto verknüpft. Melde dich mit Benutzername und Passwort an und verknüpfe es unter „Konto“.": "This Discord account is not linked to any panel account. Sign in with your user name and password and link it under “Account”.",
  "Dieses Panel-Konto ist gesperrt.": "This panel account is disabled.",
  "Die Discord-Anmeldung ist abgelaufen oder ungültig. Bitte erneut versuchen.": "The Discord sign-in expired or is invalid. Please try again.",
  "Die Discord-Anmeldung ist fehlgeschlagen. Bitte erneut versuchen.": "The Discord sign-in failed. Please try again.",
  "Die Discord-Anmeldung wurde abgebrochen.": "The Discord sign-in was cancelled.",
  "Dieses Discord-Konto ist bereits mit einem anderen Panel-Konto verknüpft.": "This Discord account is already linked to another panel account.", "Hellen Modus aktivieren": "Switch to light mode", "Dunklen Modus aktivieren": "Switch to dark mode", "Menü ausklappen": "Expand menu", Anmelden: "Sign in", Benutzername: "Username", Passwort: "Password",
  "Server starten": "Start server", "Server stoppen": "Stop server", "Server neu starten": "Restart server",
  "Kontrolliert herunterfahren": "Controlled shutdown", "Prozess beenden": "Kill process", Abbrechen: "Cancel", Bestätigen: "Confirm",
  Speichern: "Save", Löschen: "Delete", Umbenennen: "Rename", Herunterladen: "Download", Hochladen: "Upload", Aktualisieren: "Refresh",
  Suchen: "Search", Name: "Name", Größe: "Size", Geändert: "Modified", Aktionen: "Actions", Status: "Status", Online: "Online",
  Offline: "Offline", Startet: "Starting", Stoppt: "Stopping", Servername: "Server name", Spielversion: "Game version", Spielwelt: "World",
  Laufzeit: "Uptime", Ports: "Ports", "Gesamtes System": "Whole system", Gameserver: "Game server", Prozessor: "CPU",
  Arbeitsspeicher: "RAM", Festplatte: "Disk", "Letztes Backup": "Last backup", "Verfügbares Update": "Available update", Verlauf: "History",
  Nachricht: "Message", Senden: "Send", Fehler: "Errors", Warnungen: "Warnings", Alle: "All", "Automatisch scrollen": "Auto-scroll",
  Pausieren: "Pause", Fortsetzen: "Resume", Logdateien: "Log files", "Konsole herunterladen": "Download console", Verbunden: "Connected",
  "Verbinde neu…": "Reconnecting…", Kicken: "Kick", Bannen: "Ban", Entbannen: "Unban", "Admin vergeben": "Grant admin",
  "Admin entziehen": "Revoke admin", Whitelist: "Whitelist", Blacklist: "Blacklist", Berechtigungsgruppen: "Permission groups",
  Expertenmodus: "Expert mode", Allgemein: "General", Aktiv: "Active", Aktivieren: "Activate", Deaktivieren: "Disable", Erstellen: "Create",
  Importieren: "Import", Exportieren: "Export", Kopieren: "Copy", Wiederherstellen: "Restore", Prüfen: "Verify", Aufgaben: "Tasks",
  "Nächste Ausführung": "Next run", Wiederkehrend: "Recurring", Einmalig: "Once", Wochentage: "Weekdays", Uhrzeit: "Time", Rolle: "Role",
  Besitzer: "Owner", Moderator: "Moderator", Beobachter: "Observer", "Zwei-Faktor-Authentifizierung": "Two-factor authentication",
  "Passwort ändern": "Change password", Schließen: "Close", Ja: "Yes", Nein: "No", "Keine Einträge": "No entries", Sprache: "Language",
  "Nicht unterstützt": "Not supported", Entpacken: "Extract", "ZIP erstellen": "Create ZIP", Bearbeiten: "Edit", Entfernen: "Remove",
  Zeitzone: "Time zone", "Update prüfen": "Check for updates", "Update installieren": "Install update",
  "Dateien validieren": "Validate files", Installiert: "Installed",
};

/** Übersetzt einen deutschen Quelltext. `{name}`-Platzhalter werden mit `vars` gefüllt (auch im deutschen Text). */
export function translate(lang: Lang, text: string, vars?: Record<string, string | number>): string {
  const out = lang === "en" ? EN[text] ?? text : text;
  return vars ? out.replace(/\{(\w+)\}/g, (m, k: string) => (k in vars ? String(vars[k]) : m)) : out;
}

export const getLang = (): Lang => (localStorage.getItem("rwp-lang") === "en" ? "en" : "de");
