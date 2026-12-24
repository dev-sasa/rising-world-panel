"""Bekannte server.properties-Schlüssel (Quelle: Beispieldatei Rising World Unity 0.6.x, siehe
docs/RISING_WORLD_NOTES.md). Unbekannte Schlüssel bleiben erhalten und sind im Expertenmodus editierbar."""
from __future__ import annotations

from typing import Any

CATEGORIES = [
    ("general", "Allgemein"), ("network", "Netzwerk"), ("rules", "Spielregeln"), ("world", "Welt"),
    ("survival", "Survival und Kreativmodus"), ("players", "Spieler"), ("admins", "Administratoren"),
    ("permissions", "Berechtigungen"), ("rcon", "RCON"), ("security", "Sicherheit"), ("advanced", "Erweiterte Einstellungen"),
]
CATEGORIES_EN = {
    "general": "General", "network": "Network", "rules": "Game rules", "world": "World", "survival": "Survival & Creative",
    "players": "Players", "admins": "Administrators", "permissions": "Permissions", "rcon": "RCON", "security": "Security",
    "advanced": "Advanced",
}


def _f(key: str, cat: str, kind: str, default: str, desc: str, **kw: Any) -> dict[str, Any]:
    return {"key": key, "category": cat, "kind": kind, "default": default, "description": desc, **kw}


FIELDS: list[dict[str, Any]] = [
    # Allgemein
    _f("Server_Name", "general", "string", "Default Rising World Server", "Name des Servers in der Serverliste."),
    _f("Server_ShortName", "general", "string", "", "Kurzname des Servers (max. 32 Zeichen)."),
    _f("Server_Description", "general", "text", "", "Beschreibung des Servers (max. 4096 Zeichen)."),
    _f("Server_Contact", "general", "string", "", "Kontaktangabe, die Spielern angezeigt wird."),
    _f("Server_CustomHeaderImage", "general", "string", "", "Pfad zu einem Kopfbild für die Serverliste (empfohlen 1024x512)."),
    _f("Server_Framerate", "general", "int", "60", "Ziel-Bildrate der Server-Simulation.", min=1, max=1000),
    _f("Server_Logs", "general", "bool", "True", "Schreibt Logdateien in das Verzeichnis Logs/."),
    _f("Server_DeleteOldLogsDays", "general", "int", "7", "Logdateien älter als X Tage löschen (-1 = alle behalten).", min=-1),
    _f("Server_ClearConsole", "general", "bool", "True", "Konsole beim Start leeren."),
    _f("Server_Input", "general", "bool", "True", "Server nimmt Befehle direkt über die Konsole entgegen (für die Panel-Konsole erforderlich)."),
    _f("Server_ConfigNoComments", "general", "bool", "False", "Beim Schreiben der Konfiguration keine Kommentare erzeugen."),
    _f("Server_RestartEnabled", "general", "bool", "True", "Befehl 'restart' führt einen echten Neustart aus (sonst wird nur beendet)."),
    # Netzwerk
    _f("Server_IP", "network", "string", "", "IP-Adresse, an die der Server gebunden wird (leer = alle)."),
    _f("Server_Port", "network", "int", "4255", "Spielport (TCP und UDP). Der Query-Port ist immer Spielport-1.", min=1, max=65535),
    _f("Server_Visible", "network", "bool", "True", "Server in der öffentlichen Serverliste anzeigen."),
    _f("Server_EnablePortCheck", "network", "bool", "True", "Prüft beim Start, ob die Ports von außen erreichbar sind."),
    _f("Server_SteamReconnectAttempts", "network", "int", "-1", "Wiederverbindungsversuche zu Steam (-1 = unbegrenzt).", min=-1),
    _f("Server_WebserverEnabled", "network", "bool", "True", "Interner Webserver (wird für RCON und Abfragen benötigt)."),
    # Spielregeln
    _f("Settings_PvP", "rules", "bool", "True", "Spieler können sich gegenseitig Schaden zufügen."),
    _f("Settings_PvE", "rules", "bool", "True", "Spieler können Schaden von Gegnern/Tieren nehmen."),
    _f("Settings_PeacefulMode", "rules", "bool", "False", "Friedlicher Modus: keine feindlichen NPCs."),
    _f("Settings_SpawnProtection", "rules", "int", "10", "Schutzzeit (Sekunden) nach dem Spawn.", min=0),
    _f("Settings_GravityAffectsObjects", "rules", "bool", "True", "Objekte werden von der Schwerkraft beeinflusst."),
    _f("Settings_GravityAffectsPlants", "rules", "bool", "True", "Pflanzen werden von der Schwerkraft beeinflusst."),
    _f("Settings_ChatEnabled", "rules", "bool", "True", "Chat aktivieren."),
    _f("Settings_ChatShowEmojis", "rules", "bool", "True", "Emojis im Chat anzeigen."),
    _f("Settings_ShowGeneralMessages", "rules", "bool", "True", "Allgemeine Servernachrichten anzeigen."),
    _f("Settings_ShowRestartReminder", "rules", "bool", "True", "Erinnert Administratoren nach 24 Stunden Laufzeit an einen Neustart."),
    # Welt
    _f("World_Name", "world", "string", "New World", "Name der aktiven Spielwelt (Verzeichnis unter Worlds/). Wird beim ersten Start neu erzeugt, falls nicht vorhanden."),
    _f("World_Seed", "world", "string", "", "Startwert für neue Welten (leer = zufällig). Wirkt nur bei neuen Welten."),
    _f("World_SaveWorld", "world", "bool", "True", "Welt speichern. Bei 'False' gehen Änderungen beim Beenden verloren!"),
    _f("Settings_TimeDuration", "world", "int", "60", "Echtzeitminuten pro Spieltag.", min=1),
    _f("Settings_SkyRotation", "world", "int", "0", "Drehung des Himmels in Grad."),
    _f("Settings_WeatherPreset", "world", "enum", "1", "Wetter-Voreinstellung.", options=[("1", "Standard"), ("2", "Sonnig"), ("3", "Unbeständig"), ("0", "Aus")]),
    _f("Settings_StartWeather", "world", "string", "", "Startwetter (leer = Voreinstellung)."),
    _f("Settings_WeatherDurationFactor", "world", "float", "1", "Faktor für die Dauer von Wetterphasen.", min=0),
    _f("Settings_WaterUpdateInterval", "world", "float", "0.1", "Intervall der Wassersimulation in Sekunden.", min=0),
    _f("Settings_WaterUpdateSyncInterval", "world", "float", "0.5", "Synchronisationsintervall des Wassers zu Clients (Sekunden).", min=0),
    _f("Settings_OverrideDefaultLocationName", "world", "string", "", "Anzeigename der Oberwelt überschreiben."),
    _f("Settings_OverrideUndergroundLocationName", "world", "string", "", "Anzeigename des Untergrunds überschreiben."),
    _f("Settings_OverrideDeepUndergroundLocationName", "world", "string", "", "Anzeigename des tiefen Untergrunds überschreiben."),
    _f("Settings_OverrideHellLocationName", "world", "string", "", "Anzeigename der Hölle überschreiben."),
    _f("Settings_OverrideOrbitLocationName", "world", "string", "", "Anzeigename des Orbits überschreiben."),
    _f("Settings_ShowLocationDuration", "world", "int", "5", "Anzeigedauer des Ortsnamens in Sekunden.", min=0),
    # Survival/Kreativ
    _f("World_GameMode", "survival", "enum", "Survival", "Spielmodus der Welt. Wirkt nur bei neu erstellten Welten.", options=[("Survival", "Survival"), ("Creative", "Kreativ")]),
    _f("Settings_GameMode", "survival", "enum", "0", "Spielmodus (0 = Survival, 1 = Kreativ).", options=[("0", "Survival"), ("1", "Kreativ")]),
    _f("Settings_DeadBodyDespawnTime", "survival", "int", "1800", "Sekunden, bis Leichname verschwinden.", min=0),
    _f("Settings_ItemDespawnTime", "survival", "int", "600", "Sekunden, bis fallengelassene Gegenstände verschwinden.", min=0),
    _f("Settings_SpawnChestItemsOnDestroy", "survival", "bool", "True", "Inhalt zerstörter Kisten fällt auf den Boden."),
    _f("Settings_PackWorldItemStacks", "survival", "bool", "False", "Gegenstände in der Welt zu Stapeln zusammenfassen."),
    _f("Settings_ObjectRecoverTime", "survival", "int", "60", "Zeit (Sekunden), in der entfernte Objekte wiederhergestellt werden können.", min=0),
    _f("Settings_PlayerUndoSteps", "survival", "int", "10", "Anzahl Rückgängig-Schritte pro Spieler.", min=0),
    _f("Settings_PlayerUndoTime", "survival", "int", "300", "Zeitfenster (Sekunden) für Rückgängig.", min=0),
    _f("Settings_CookingDurationFactor", "survival", "float", "1", "Faktor für die Kochdauer.", min=0),
    _f("Settings_OreSmeltingDurationFactor", "survival", "float", "1", "Faktor für die Schmelzdauer von Erzen.", min=0),
    _f("Settings_PlantGrowthDurationFactor", "survival", "float", "1", "Faktor für das Pflanzenwachstum.", min=0),
    _f("Settings_NpcSpawnrateAnimals", "survival", "float", "1", "Spawnrate von Tieren.", min=0),
    _f("Settings_NpcSpawnrateEnemies", "survival", "float", "1", "Spawnrate von Gegnern.", min=0),
    _f("Settings_NpcRespawnCooldown", "survival", "int", "1800", "Sekunden bis zum Respawn von NPCs.", min=0),
    _f("Settings_MaxNpcs", "survival", "int", "-1", "Maximale Anzahl NPCs (-1 = unbegrenzt).", min=-1),
    # Spieler
    _f("Settings_MaxPlayers", "players", "int", "64", "Maximale Spieleranzahl.", min=1, max=1000),
    _f("Server_UseReservedNames", "players", "bool", "False", "Reservierte Namen verwenden."),
    _f("Settings_ShowPlayerConnectMessage", "players", "bool", "True", "Nachricht beim Betreten anzeigen."),
    _f("Settings_ShowPlayerDisconnectMessage", "players", "bool", "True", "Nachricht beim Verlassen anzeigen."),
    _f("Settings_ShowPlayerDeathMessage", "players", "bool", "True", "Todesnachrichten anzeigen."),
    _f("Settings_ShowPlayerDeathMessageReason", "players", "bool", "True", "Todesursache in der Nachricht nennen."),
    _f("Settings_PlayerListShowDistance", "players", "bool", "True", "Entfernung in der Spielerliste anzeigen."),
    _f("Settings_PlayerListShowPermissionGroup", "players", "bool", "True", "Berechtigungsgruppe in der Spielerliste anzeigen."),
    _f("Settings_PlayerListShowPlayTime", "players", "bool", "True", "Spielzeit in der Spielerliste anzeigen."),
    # Administratoren
    _f("Server_Admins", "admins", "list", "", "UIDs der Administratoren, durch Semikolon getrennt."),
    # Berechtigungen
    _f("Permissions_AdminsFullPermissions", "permissions", "bool", "True", "Administratoren besitzen automatisch alle Berechtigungen."),
    _f("Permissions_DefaultNewPlayerPermissionGroup", "permissions", "string", "", "Berechtigungsgruppe, die neue Spieler automatisch erhalten."),
    # RCON
    _f("RCON_Enabled", "rcon", "bool", "False", "RCON aktivieren."),
    _f("RCON_Port", "rcon", "int", "4253", "RCON-Port (TCP).", min=1, max=65535),
    _f("RCON_IP", "rcon", "string", "", "IP, an die RCON gebunden wird (leer = alle)."),
    _f("RCON_Password", "rcon", "password", "", "RCON-Passwort (mindestens 6 Zeichen)."),
    _f("RCON_WhitelistIP", "rcon", "list", "", "Erlaubte IPs für RCON, durch Semikolon getrennt (leer = alle)."),
    _f("RCON_APIOnly", "rcon", "bool", "False", "Deaktiviert das integrierte RCON-Werkzeug (nur für eigene Tools/API)."),
    _f("RCON_Certificate", "rcon", "string", "", "Pfad zu einem Zertifikat (relativ zum Serververzeichnis)."),
    _f("RCON_CertificatePassword", "rcon", "password", "", "Passwort des RCON-Zertifikats."),
    # Sicherheit
    _f("Server_Password", "security", "password", "", "Passwort zum Betreten des Servers (leer = öffentlich)."),
    _f("Server_UseWhitelist", "security", "bool", "False", "Nur Spieler aus der Datei 'whitelist' dürfen beitreten."),
    _f("Server_UseBlacklist", "security", "bool", "False", "Spieler aus der Datei 'blacklist' werden gesperrt."),
    _f("Settings_IllegalStateLimit", "security", "int", "100", "Toleranz für unzulässige Client-Zustände (Anti-Cheat).", min=0),
    # Erweitert
    _f("Plugins_Enabled", "advanced", "bool", "True", "Plugins laden (bei 'False' wird keine Java-VM gestartet)."),
    _f("Plugins_Memory", "advanced", "int", "1024", "Heap-Speicher der Plugin-VM in MB.", min=64),
    _f("Plugins_ErrorThreshold", "advanced", "int", "10", "Fehlerschwelle, ab der ein Plugin deaktiviert wird.", min=0),
    _f("Plugins_VMOptions", "advanced", "string", "", "Zusätzliche Java-VM-Optionen, durch Semikolon getrennt."),
    _f("Database_InMemory", "advanced", "bool", "False", "Weltdatenbank im Arbeitsspeicher halten (schneller, Datenverlust bei Absturz möglich)."),
    _f("Database_InMemoryBackupInterval", "advanced", "int", "60", "Intervall (Sekunden) der Sicherung der In-Memory-Datenbank.", min=1),
    _f("Database_JournalMode", "advanced", "int", "5", "SQLite-Journal-Modus (0-5, 5 = WAL).", min=0, max=5),
    _f("Database_SynchronousMode", "advanced", "int", "1", "SQLite-Synchronisation (0 aus, 1 normal, 2 voll).", min=0, max=2),
    _f("Settings_ChunkLifeSpan", "advanced", "int", "60", "Lebensdauer ungenutzter Chunks im Speicher (Sekunden).", min=0),
    _f("Settings_ChunkWorkerThreads", "advanced", "int", "0", "Worker-Threads für Chunks (0 = automatisch).", min=0),
    _f("Settings_WaterWorkerThreads", "advanced", "int", "0", "Worker-Threads für Wasser (0 = automatisch).", min=0),
    _f("Settings_LogWorldEvents", "advanced", "bool", "True", "Weltereignisse (Bauen/Abbauen) protokollieren."),
    _f("Settings_DeleteWorldEventLogsDays", "advanced", "int", "7", "Weltereignis-Logs älter als X Tage löschen.", min=0),
]
BY_KEY = {f["key"]: f for f in FIELDS}


def validate_value(key: str, value: str) -> str:
    """Validiert einen Wert anhand des Schemas; liefert den zu schreibenden String."""
    spec = BY_KEY.get(key)
    value = "" if value is None else str(value).strip()
    if "\n" in value or "\r" in value:
        raise ValueError(f"{key}: Zeilenumbrüche sind nicht erlaubt")
    if spec is None or value == "":
        return value
    kind = spec["kind"]
    if kind == "bool":
        if value.lower() not in {"true", "false"}:
            raise ValueError(f"{key}: True oder False erwartet")
        return "True" if value.lower() == "true" else "False"
    if kind in {"int", "float"}:
        try:
            num = int(value) if kind == "int" else float(value)
        except ValueError as exc:
            raise ValueError(f"{key}: Zahl erwartet") from exc
        if "min" in spec and num < spec["min"] or "max" in spec and num > spec["max"]:
            raise ValueError(f"{key}: außerhalb des erlaubten Bereichs")
    if kind == "enum" and value not in {o[0] for o in spec["options"]}:
        raise ValueError(f"{key}: ungültige Auswahl")
    if key == "RCON_Password" and 0 < len(value) < 6:
        raise ValueError("RCON_Password: mindestens 6 Zeichen")
    return value
