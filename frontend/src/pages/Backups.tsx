import { useState } from "react";
import { api, apiUrl, Job } from "../lib/api";
import { useApp, usePoll } from "../lib/app";
import { bytes, dateTime } from "../lib/format";
import { Badge, Button, Card, confirmAction, Empty, Field, inputCls, Modal, Notice, PageHeader, Table } from "../components/ui";

interface B { id: number; filename: string; kind: string; origin: string; world: string | null; size: number; created_at: number; verify_ok: number | null; verified_at: number | null; exists: boolean; note: string | null }

export default function Backups() {
  const { t, fail, toast, track } = useApp();
  const { data, reload } = usePoll<{ backups: B[]; dir: string; mode: string }>("/backups", 10000);
  const [kind, setKind] = useState("full");
  const [restore, setRestore] = useState<B | null>(null);
  const [opts, setOpts] = useState({ world: true, config: false, plugins: false });

  async function create() {
    try { track(await api<Job>("/backups", { body: { kind } }), reload); toast("info", "Backup gestartet"); } catch (e) { fail(e); }
  }
  async function verify(b: B) {
    try { const r = await api<{ ok: boolean; message: string }>(`/backups/${b.id}/verify`, { method: "POST" }); toast(r.ok ? "ok" : "err", r.message); reload(); } catch (e) { fail(e); }
  }
  async function doRestore() {
    if (!restore) return;
    const ok = await confirmAction(<>{t("Backup")} <b>{restore.filename}</b> {t("wiederherstellen? Der Server wird gestoppt, vorher entsteht eine Sicherheitskopie des aktuellen Zustands.")}</>, { typeToConfirm: "WIEDERHERSTELLEN", label: t("Wiederherstellen") });
    if (!ok) return;
    try { track(await api<Job>(`/backups/${restore.id}/restore`, { body: { ...opts, confirm: true } }), reload); setRestore(null); } catch (e) { fail(e); }
  }
  if (!data) return null;
  return (
    <div className="space-y-3">
      <PageHeader title={t("Backups")}>
        <select className={`${inputCls} w-auto`} value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="full">{t("Vollständig (Welt + Konfiguration + Plugins lt. Einstellung)")}</option><option value="world">{t("Nur Welt")}</option><option value="config">{t("Nur Konfiguration")}</option><option value="plugins">{t("Nur Plugins")}</option>
        </select>
        <Button variant="primary" onClick={create}>{t("Backup erstellen")}</Button>
      </PageHeader>
      <Notice>{t("Verzeichnis:")} <code>{data.dir}</code> · {t("Modus:")} <b>{t({ stop: "Server wird für konsistente Backups kurz gestoppt", live: "Live (kann inkonsistent sein!)", skip: "Nur bei gestopptem Server" }[data.mode] ?? "")}</b></Notice>
      <Card>
        {data.backups.length === 0 ? <Empty /> : (
          <Table head={["Datei", "Art", "Quelle", "Größe", "Erstellt", "Integrität", ""]}>
            {data.backups.map((b) => (
              <tr key={b.id}>
                <td className="px-2 py-2 font-mono text-xs">{b.filename}{b.note && <div className="font-sans text-neutral-500">{b.note}</div>}</td>
                <td className="px-2">{b.kind}{b.world ? ` (${b.world})` : ""}</td><td className="px-2"><Badge color={b.origin === "manual" ? "blue" : "gray"}>{b.origin}</Badge></td>
                <td className="px-2">{bytes(b.size)}</td><td className="px-2">{dateTime(b.created_at)}</td>
                <td className="px-2">{!b.exists ? <Badge color="red">{t("Datei fehlt")}</Badge> : b.verify_ok === 1 ? <Badge color="green">OK</Badge> : b.verify_ok === 0 ? <Badge color="red">{t("Defekt")}</Badge> : "–"}</td>
                <td className="space-x-1 whitespace-nowrap px-2 text-right">
                  <Button onClick={() => verify(b)} disabled={!b.exists}>{t("Prüfen")}</Button>
                  <a href={apiUrl(`/backups/${b.id}/download`)}><Button disabled={!b.exists}>{t("Herunterladen")}</Button></a>
                  <Button onClick={() => { setOpts({ world: b.kind !== "config" && b.kind !== "plugins", config: b.kind === "config", plugins: b.kind === "plugins" }); setRestore(b); }} disabled={!b.exists}>{t("Wiederherstellen")}</Button>
                  <Button variant="danger" onClick={async () => { if (await confirmAction(t("Backup {f} endgültig löschen?", { f: b.filename }))) { try { await api(`/backups/${b.id}`, { method: "DELETE" }); reload(); } catch (e) { fail(e); } } }}>{t("Löschen")}</Button>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      {restore && (
        <Modal title="Wiederherstellen" onClose={() => setRestore(null)}>
          <div className="space-y-2 text-sm">
            <label className="flex gap-2"><input type="checkbox" checked={opts.world} onChange={(e) => setOpts({ ...opts, world: e.target.checked })} />{t("Spielwelt")}</label>
            <label className="flex gap-2"><input type="checkbox" checked={opts.config} onChange={(e) => setOpts({ ...opts, config: e.target.checked })} />{t("Konfiguration (server.properties, whitelist, blacklist)")}</label>
            <label className="flex gap-2"><input type="checkbox" checked={opts.plugins} onChange={(e) => setOpts({ ...opts, plugins: e.target.checked })} />{t("Plugins")}</label>
            <Notice kind="warn">{t("Der laufende Server wird beendet, eine Sicherheitskopie erstellt und danach – falls er lief – wieder gestartet.")}</Notice>
            <Field label=""><span /></Field>
            <div className="flex justify-end"><Button variant="danger" onClick={doRestore}>{t("Weiter")}</Button></div>
          </div>
        </Modal>
      )}
    </div>
  );
}
