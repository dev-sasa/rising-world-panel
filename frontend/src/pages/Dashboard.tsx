import { useState } from "react";
import { Play, Power, RotateCw, Skull, Square } from "lucide-react";
import { api, hasRole, Job } from "../lib/api";
import { useApp, usePoll } from "../lib/app";
import { bytes, dateTime, duration } from "../lib/format";
import { Badge, Button, Card, confirmAction, LineChart, Meter, Notice, PageHeader } from "../components/ui";

interface Dash {
  status: { state: string; pid: number | null; uptime: number | null; tmux_session: boolean };
  operation: string | null;
  server: { name: string | null; world: string | null; max_players: number | null; ip: string; version: string | null; buildid: string | null; branch: string | null;
    ports: { game: number; query: number; rcon: number; rcon_enabled: boolean }; config_found: boolean };
  players_online: number;
  ports_reachable: { query: boolean };
  system: { cpu: number; ram_percent: number; ram_used: number; ram_total: number; cpus: number; disk: { total: number; used: number; percent: number; path: string } };
  process: { pid: number; cpu: number; ram: number; ram_percent: number; threads: number } | null;
  last_backup: { ts: number; file: string; origin: string } | null;
  update: { available: boolean | null; installed: string | null; remote: string | null; checked_at: number | null };
  tmux_available: boolean;
}
interface Sample { ts: number; sys_cpu: number; sys_ram: number; proc_cpu: number | null; proc_ram: number | null }

const STATE: Record<string, { label: string; color: "green" | "red" | "yellow" | "blue" }> = {
  online: { label: "Online", color: "green" }, offline: { label: "Offline", color: "red" }, starting: { label: "Startet", color: "yellow" },
  stopping: { label: "Stoppt", color: "yellow" }, updating: { label: "Aktualisiert", color: "blue" },
};

export default function Dashboard() {
  const { t, me, track, fail } = useApp();
  const { data: d, error, reload } = usePoll<Dash>("/dashboard", 3000);
  const { data: hist } = usePoll<Sample[]>("/metrics/history", 15000, { minutes: 60 });
  const [busy, setBusy] = useState("");
  const canControl = hasRole(me?.role, "admin");

  async function act(action: string, msg: string, danger = true) {
    if (!(await confirmAction(msg, { danger, label: t("Bestätigen") }))) return;
    setBusy(action);
    try {
      track(await api<Job>(`/server/${action}`, { method: "POST" }), reload);
    } catch (e) {
      fail(e);
    } finally {
      setBusy("");
    }
  }

  if (error && !d) return <Notice kind="error">{error}</Notice>;
  if (!d) return null;
  const st = STATE[d.status.state] ?? STATE.offline;
  const on = d.status.state !== "offline";
  return (
    <div className="space-y-4">
      <PageHeader title="Dashboard">
        {canControl && (
          <>
            <Button variant="primary" disabled={on || !!d.operation} busy={busy === "start"} onClick={() => act("start", "Server jetzt starten?", false)}><Play className="h-4 w-4" />{t("Server starten")}</Button>
            <Button disabled={!on} busy={busy === "restart"} onClick={() => act("restart", "Server neu starten? Verbundene Spieler werden getrennt.")}><RotateCw className="h-4 w-4" />{t("Server neu starten")}</Button>
            <Button disabled={!on} busy={busy === "stop"} onClick={() => act("stop", "Server kontrolliert stoppen (Konsolenbefehl 'shutdown', danach ggf. SIGTERM)?")}><Square className="h-4 w-4" />{t("Server stoppen")}</Button>
            <Button disabled={!on} busy={busy === "shutdown"} onClick={() => act("shutdown", "Nur den Konsolenbefehl 'shutdown' senden?")}><Power className="h-4 w-4" />{t("Kontrolliert herunterfahren")}</Button>
            <Button variant="danger" disabled={!on} busy={busy === "kill"} onClick={() => act("kill", "Prozess HART beenden? Nicht gespeicherte Weltdaten können verloren gehen!")}><Skull className="h-4 w-4" />{t("Prozess beenden")}</Button>
          </>
        )}
      </PageHeader>
      {!d.tmux_available && <Notice kind="error">{t("tmux ist auf diesem System nicht installiert – Serversteuerung und Konsole funktionieren nicht (apt install tmux).")}</Notice>}
      {!d.server.config_found && <Notice kind="warn">{t("server.properties wurde nicht gefunden. Pfade unter „Einstellungen“ prüfen.")}</Notice>}
      {d.operation && <Notice>{t("Laufende Operation:")} {d.operation}</Notice>}
      {d.update.available && <Notice kind="warn">{t("Server-Update verfügbar (Build {a} → {b}).", { a: String(d.update.installed ?? ""), b: String(d.update.remote ?? "") })} <a className="underline" href="#updates">{t("Zu den Updates")}</a></Notice>}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card title={t("Status")}>
          <Badge color={st.color}>{t(st.label)}</Badge>
          <p className="mt-2 text-sm">{t("Laufzeit")}: {duration(d.status.uptime)}</p>
          <p className="text-xs text-neutral-500">PID {d.status.pid ?? "–"} · tmux {d.status.tmux_session ? "✔" : "✖"}</p>
        </Card>
        <Card title={t("Servername")}>
          <p className="truncate text-lg font-semibold">{d.server.name ?? "–"}</p>
          <p className="text-sm text-neutral-500">{t("Spielversion")}: {d.server.version ?? `Build ${d.server.buildid ?? "–"}`}</p>
          <p className="text-xs text-neutral-500">{t("Spielwelt")}: {d.server.world ?? "–"}</p>
        </Card>
        <Card title="Netzwerk">
          <p className="font-mono text-sm">{d.server.ip}</p>
          <p className="text-xs text-neutral-500">{t("Spiel")} {d.server.ports.game} TCP/UDP · Query {d.server.ports.query} {d.ports_reachable.query ? "✔" : "✖"} · RCON {d.server.ports.rcon} {d.server.ports.rcon_enabled ? t("(an)") : t("(aus)")}</p>
        </Card>
        <Card title={t("Spieler")}>
          <p className="text-3xl font-bold">{d.players_online}<span className="text-lg text-neutral-500"> / {d.server.max_players ?? "?"}</span></p>
          <p className="text-xs text-neutral-500">{t("aus Log-Auswertung")}</p>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title={`${t("Gesamtes System")} (${d.system.cpus} CPUs)`}>
          <div className="space-y-3">
            <Meter label={t("Prozessor")} value={d.system.cpu} />
            <Meter label={t("Arbeitsspeicher")} value={d.system.ram_percent} detail={`(${bytes(d.system.ram_used)} / ${bytes(d.system.ram_total)})`} />
            <Meter label={`${t("Festplatte")} ${d.system.disk.path}`} value={d.system.disk.percent} detail={`(${bytes(d.system.disk.used)} / ${bytes(d.system.disk.total)})`} />
          </div>
        </Card>
        <Card title={t("Gameserver")}>
          {d.process ? (
            <div className="space-y-3">
              <Meter label={t("Prozessor")} value={d.process.cpu} detail={t("(Anteil an Gesamtleistung)")} />
              <Meter label={t("Arbeitsspeicher")} value={d.process.ram_percent} detail={`(${bytes(d.process.ram)})`} />
              <p className="text-xs text-neutral-500">{d.process.threads} Threads</p>
            </div>
          ) : <p className="py-6 text-center text-sm text-neutral-500">{t("Serverprozess läuft nicht.")}</p>}
        </Card>
      </div>

      <Card title={`${t("Verlauf")} (60 min)`}>
        {hist && hist.length > 1 ? (
          <LineChart series={[
            { name: "System CPU", color: "#60a5fa", points: hist.map((h) => h.sys_cpu) },
            { name: "System RAM", color: "#a78bfa", points: hist.map((h) => h.sys_ram) },
            { name: "Server CPU", color: "#22c55e", points: hist.map((h) => h.proc_cpu) },
            { name: "Server RAM", color: "#facc15", points: hist.map((h) => h.proc_ram) },
          ]} />
        ) : <p className="py-6 text-center text-sm text-neutral-500">{t("Noch nicht genug Messwerte (alle 15 s).")}</p>}
      </Card>

      <div className="grid gap-4 sm:grid-cols-2">
        <Card title={t("Letztes Backup")}>
          {d.last_backup ? <p className="text-sm">{dateTime(d.last_backup.ts)} <span className="text-neutral-500">({d.last_backup.origin})</span></p> : <p className="text-sm text-neutral-500">{t("Noch kein Backup erstellt.")}</p>}
        </Card>
        <Card title={t("Verfügbares Update")}>
          <p className="text-sm">{d.update.checked_at ? (d.update.available ? t("Ja – Build {b}", { b: String(d.update.remote ?? "") }) : t("Aktuell")) : t("Noch nicht geprüft")}</p>
          {d.update.checked_at && <p className="text-xs text-neutral-500">{t("Geprüft:")} {dateTime(d.update.checked_at)}</p>}
        </Card>
      </div>
    </div>
  );
}
