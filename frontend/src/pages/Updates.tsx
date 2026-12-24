import { useState } from "react";
import { api, Job } from "../lib/api";
import { useApp, usePoll } from "../lib/app";
import { dateTime } from "../lib/format";
import { Badge, Button, Card, confirmAction, Notice, PageHeader } from "../components/ui";

interface U {
  installed: { buildid: string | null; branch: string | null };
  check: { checked_at: number; installed: string | null; remote: string | null; available: boolean; error: string | null } | null;
  logs: string[]; steamcmd_found: boolean; app_id: number; branch: string;
}

export default function Updates() {
  const { t, fail, toast, track } = useApp();
  const { data, reload } = usePoll<U>("/updates");
  const [busy, setBusy] = useState(false);
  const [log, setLog] = useState<{ name: string; text: string } | null>(null);

  async function check() {
    setBusy(true);
    try { await api("/updates/check", { method: "POST" }); toast("ok", "Prüfung abgeschlossen"); reload(); } catch (e) { fail(e); } finally { setBusy(false); }
  }
  async function install(validate: boolean) {
    const msg = validate ? "Serverdateien über SteamCMD validieren? Der Server wird dafür gestoppt." : "Update installieren? Ablauf: Backup → Server stoppen → SteamCMD → Server starten (falls er lief).";
    if (!(await confirmAction(msg, { danger: false, label: validate ? t("Dateien validieren") : t("Update installieren") }))) return;
    try { track(await api<Job>("/updates/install", { body: { validate_files: validate } }), reload); } catch (e) { fail(e); }
  }
  async function showLog(name: string) {
    try { setLog({ name, text: await api<string>(`/updates/logs/${name}`) }); } catch (e) { fail(e); }
  }
  if (!data) return null;
  return (
    <div className="space-y-3">
      <PageHeader title={t("Updates")}>
        <Button busy={busy} onClick={check} disabled={!data.steamcmd_found}>{t("Update prüfen")}</Button>
        <Button variant="primary" onClick={() => install(false)} disabled={!data.steamcmd_found}>{t("Update installieren")}</Button>
        <Button onClick={() => install(true)} disabled={!data.steamcmd_found}>{t("Dateien validieren")}</Button>
      </PageHeader>
      {!data.steamcmd_found && <Notice kind="error">{t("SteamCMD wurde nicht gefunden. Pfad unter Einstellungen → Pfade prüfen.")}</Notice>}
      <Card title="Status">
        <dl className="grid gap-2 text-sm sm:grid-cols-2">
          <div><dt className="text-neutral-500">{t("App-ID / Branch")}</dt><dd>{data.app_id} / {data.branch}</dd></div>
          <div><dt className="text-neutral-500">{t("Installiert")}</dt><dd>Build {data.installed.buildid ?? "unbekannt"} ({data.installed.branch ?? "–"})</dd></div>
          <div><dt className="text-neutral-500">{t("Verfügbar")}</dt><dd>{data.check ? (data.check.error ? <Badge color="red">{data.check.error}</Badge> : <>Build {data.check.remote} {data.check.available ? <Badge color="yellow">{t("Update verfügbar")}</Badge> : <Badge color="green">{t("Aktuell")}</Badge>}</>) : t("Noch nicht geprüft")}</dd></div>
          <div><dt className="text-neutral-500">{t("Letzte Prüfung")}</dt><dd>{dateTime(data.check?.checked_at)}</dd></div>
        </dl>
        <p className="mt-3 text-xs text-neutral-500">{t("Fortschritt und Protokoll des laufenden Updates erscheinen unten im Aufgaben-Fenster. Automatische Updates und Backup-vor-Update lassen sich unter Einstellungen → Updates konfigurieren.")}</p>
      </Card>
      <Card title="Update-Logs">
        {data.logs.length === 0 ? <p className="text-sm text-neutral-500">{t("Noch keine Updates ausgeführt.")}</p> : (
          <ul className="space-y-1 text-sm">{data.logs.slice(0, 15).map((l) => <li key={l}><button className="underline" onClick={() => showLog(l)}>{l}</button></li>)}</ul>
        )}
        {log && <pre className="mt-3 max-h-[50vh] overflow-auto whitespace-pre-wrap rounded bg-black p-2 text-xs text-neutral-200">{log.text}</pre>}
      </Card>
    </div>
  );
}
