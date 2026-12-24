import { useRef, useState } from "react";
import { api } from "../lib/api";
import { useApp, usePoll } from "../lib/app";
import { bytes } from "../lib/format";
import { Badge, Button, Card, confirmAction, Empty, inputCls, Modal, Notice, PageHeader, Table } from "../components/ui";

interface P { name: string; enabled: boolean; type: string; size: number }

export default function Plugins() {
  const { t, fail, toast } = useApp();
  const { data, reload } = usePoll<{ plugins: P[]; server_running: boolean; dir: string; note: string }>("/plugins");
  const up = useRef<HTMLInputElement>(null);
  const [cfg, setCfg] = useState<{ name: string; files: string[]; file: string; text: string } | null>(null);
  const [logs, setLogs] = useState<{ name: string; lines: string[] } | null>(null);

  const act = async (fn: () => Promise<unknown>, ok: string) => { try { await fn(); toast("ok", ok); reload(); } catch (e) { fail(e); } };
  async function upload(f?: File) {
    if (!f) return;
    const form = new FormData(); form.append("file", f);
    await act(() => api("/plugins/upload", { form }), "Plugin installiert");
    if (up.current) up.current.value = "";
  }
  async function openCfg(name: string) {
    try {
      const files = await api<string[]>(`/plugins/${encodeURIComponent(name)}/files`);
      if (!files.length) return toast("info", "Keine bearbeitbaren Konfigurationsdateien gefunden.");
      const r = await api<{ text: string }>(`/plugins/${encodeURIComponent(name)}/file`, { params: { path: files[0] } });
      setCfg({ name, files, file: files[0], text: r.text });
    } catch (e) { fail(e); }
  }
  async function pick(file: string) {
    if (!cfg) return;
    try { const r = await api<{ text: string }>(`/plugins/${encodeURIComponent(cfg.name)}/file`, { params: { path: file } }); setCfg({ ...cfg, file, text: r.text }); } catch (e) { fail(e); }
  }
  if (!data) return null;
  return (
    <div className="space-y-3">
      <PageHeader title={t("Plugins")}>
        <Button variant="primary" onClick={() => up.current?.click()}>{t("Plugin hochladen")}</Button>
        <input ref={up} type="file" accept=".zip,.jar,.lua,.js" hidden onChange={(e) => upload(e.target.files?.[0])} />
      </PageHeader>
      <Notice kind="warn">{t(data.note)} {t("Verzeichnis:")} <code>{data.dir}</code>. {t("Die Plugin-Verzeichnisstruktur ist nicht offiziell verifiziert: jedes Unterverzeichnis gilt als Plugin; deaktivierte Plugins werden in ein separates Verzeichnis verschoben.")}</Notice>
      <Card>
        {data.plugins.length === 0 ? <Empty>{t("Keine Plugins installiert.")}</Empty> : (
          <Table head={["Name", "Typ", "Größe", "Status", ""]}>
            {data.plugins.map((p) => (
              <tr key={p.name}>
                <td className="px-2 py-2 font-medium">{p.name}</td><td className="px-2">{p.type}</td><td className="px-2">{bytes(p.size)}</td>
                <td className="px-2"><Badge color={p.enabled ? "green" : "gray"}>{p.enabled ? "Aktiv" : "Deaktiviert"}</Badge></td>
                <td className="space-x-1 whitespace-nowrap px-2 text-right">
                  <Button onClick={() => act(() => api(`/plugins/${encodeURIComponent(p.name)}/${p.enabled ? "disable" : "enable"}`, { method: "POST" }), p.enabled ? "Deaktiviert (Neustart nötig)" : "Aktiviert (Neustart nötig)")}>{p.enabled ? t("Deaktivieren") : t("Aktivieren")}</Button>
                  <Button onClick={() => openCfg(p.name)}>Konfiguration</Button>
                  <Button onClick={async () => { try { const r = await api<{ lines: string[] }>(`/plugins/${encodeURIComponent(p.name)}/logs`); setLogs({ name: p.name, lines: r.lines }); } catch (e) { fail(e); } }}>Logs</Button>
                  <Button variant="danger" onClick={async () => { if (await confirmAction(t("Plugin „{n}“ entfernen? Es wird in den Papierkorb des Backup-Verzeichnisses verschoben.", { n: p.name }))) act(() => api(`/plugins/${encodeURIComponent(p.name)}`, { method: "DELETE" }), "Entfernt"); }}>{t("Entfernen")}</Button>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      {cfg && (
        <Modal title={t("Konfiguration: {n}", { n: cfg.name })} onClose={() => setCfg(null)} wide>
          <select className={`${inputCls} mb-2`} value={cfg.file} onChange={(e) => pick(e.target.value)}>{cfg.files.map((f) => <option key={f}>{f}</option>)}</select>
          <textarea className={`${inputCls} h-[50vh] font-mono text-xs`} spellCheck={false} value={cfg.text} onChange={(e) => setCfg({ ...cfg, text: e.target.value })} />
          <div className="mt-3 flex justify-end"><Button variant="primary" onClick={() => act(() => api(`/plugins/${encodeURIComponent(cfg.name)}/file`, { method: "PUT", body: { path: cfg.file, text: cfg.text } }), "Gespeichert (Sicherung .bak angelegt)")}>{t("Speichern")}</Button></div>
        </Modal>
      )}
      {logs && <Modal title={t("Logs: {n}", { n: logs.name })} onClose={() => setLogs(null)} wide><pre className="max-h-[60vh] overflow-auto whitespace-pre-wrap rounded bg-black p-2 text-xs text-neutral-200">{logs.lines.join("\n") || t("Keine Logzeilen mit diesem Pluginnamen gefunden.")}</pre></Modal>}
    </div>
  );
}
